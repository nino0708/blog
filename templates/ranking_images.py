#!/usr/bin/env python3
"""X のランキング投稿に添付する画像を作る(1順位 = 1枚、1080×1350)。

建物の写真(Wikimedia Commons)から背景を消して建物だけを切り抜き、順位・名前・高さを添えた1枚にする。
入力は templates/x_rankings.py が書き出した templates/rankings/latest.json。
数値はその JSON の値(= サイトのデータ)だけを使う。

2段階で動く(GitHub Actions では cut を8並列で動かし、最後に compose):
  cut --shard i/n   建物ごとに写真の候補を最大5枚集め、それぞれ背景を消して点数を付け、いちばん良いものを残す
  compose           残した切り抜きから投稿用の画像・確認シート・出典一覧を作る

写真の候補:
  - 記事の heroImage(front matter、無ければ公開中の記事ページ)
  - Commons の検索(英語名・日本語名)。ファイル名に建物名が入っているものだけ。内観・眺望・工事中・夜景・空撮などは除く
  - templates/rankings/photo-picks.json で建物ごとに写真を指定・探し直しの検索語を足せる(人が見て決めたもの)
  - templates/rankings/redo.txt があれば、そこに書いた建物だけ切り抜き直す(ほかは reuse-run.txt の回の結果を使う。一時的なファイルなので用が済んだら消す)
  使ってはいけない写真(generator/data/hero-image-block.json の files)は使わない。

切り抜きの点数(高いほど良い): 背景除去のあと最大のまとまりだけを残し、
  写真の縦に対する高さ・外形をどれだけ埋めているか(クレーンや街灯は低い)・左右や上の端で切れていないか、で決める。

写真の作者とライセンスは Commons の API から取り、画像の下端と credits.md に書く(CC BY / BY-SA の表示義務)。
切り抜きは「変更」にあたるので、表示に「背景を除去」と明記する。

出力(out/ 以下。リポジトリには入れない):
  out/<ランキングid>/<ja|en>/01.jpg …   添付する順に番号を振る(countdown は最下位→1位)
  out/<ランキングid>/credits.md          写真の出典一覧
  out/_sheets/<ランキングid>-<ja|en>.jpg 一覧で確認するための縮小シート
  out/_candidates/<slug>.jpg             候補ごとの切り抜きと点数(写真を指定し直すときに見る)
  out/report.md                          建物ごとに選ばれた写真と点数

Wikimedia に届かない環境(Claude Code のセッション)では動かないので、GitHub Actions の
「ランキング画像づくり」(.github/workflows/ranking-images.yml)で動かす。
依存: pillow, numpy, scipy, rembg(背景除去。既定モデル birefnet-general。環境変数 REMBG_MODEL で変更可)
"""
import argparse
import hashlib
import html
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RANKINGS = Path(__file__).resolve().parent / "rankings" / "latest.json"
PICKS = Path(__file__).resolve().parent / "rankings" / "photo-picks.json"
OUT = Path(os.environ.get("OUT_DIR", ROOT / "out"))
CACHE = Path(os.environ.get("CACHE_DIR", ROOT / ".cache" / "ranking-images"))
SITE = "https://builtjapan.com"
API = "https://commons.wikimedia.org/w/api.php"
UA = "BuiltJapanRankingImages/1.0 (+https://builtjapan.com/)"
FONT = os.environ.get("FONT", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")
FONT_REG = os.environ.get("FONT_REGULAR", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
DELAY = float(os.environ.get("DELAY", "1.0"))
MAX_CANDIDATES = int(os.environ.get("MAX_CANDIDATES", "8"))

W, H = 1080, 1350
BG = (242, 241, 237)
INK = (23, 24, 27)
MUTED = (95, 99, 106)
ACCENT = (217, 65, 43)
LINE = (190, 186, 178)

# ファイル名にこれらが入る写真は候補にしない(建物の外観の全体ではない)
EXCLUDE = re.compile(
    r"(?<![a-z])(?:interior|inside|lobby|entrance|atrium|observ\w*|deck|construction|map|logo|plan|floor|model|"
    r"sign|aerial|panorama|skyline|night|shop|restaurant|garden|terrace|plaque|organ|yokocho|"
    r"views?|with|and|from|seen|near|behind|between|across|along|over|beside|vs)(?![a-z])|"
    r"夜景|内部|ロビー|工事|建設中|展望|ビュー|から|越し|付近|眺め|俯瞰|空撮",
    re.I,
)
# 英語名のうち建物を見分けるのに役立たない語
GENERIC = {"the", "tower", "towers", "building", "bldg", "bldg.", "hills", "center", "centre", "city", "park",
           "of", "and", "no.", "no", "1", "tokyo", "osaka", "japan", "main", "office"}


# ---------------------------------------------------------------- 取得
def get(url: str, timeout: int = 60) -> bytes:
    for attempt in range(5):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < 4:
                time.sleep(15 * (attempt + 1))
                continue
            raise


def api(params: dict) -> dict:
    data = json.loads(get(f"{API}?{urllib.parse.urlencode({'format': 'json', **params})}"))
    time.sleep(DELAY)
    return data


def commons_file(url: str) -> str | None:
    """upload.wikimedia.org の URL からファイル名を取り出す(thumb でも原寸でも)。"""
    m = re.search(r"/wikipedia/commons/(?:thumb/)?[0-9a-f]/[0-9a-f]{2}/([^/?]+)", url or "")
    return urllib.parse.unquote(m.group(1)).replace(" ", "_") if m else None


def live_hero(slug: str) -> str | None:
    """公開中の記事ページのヒーロー画像(本番ビルドで自動補完された写真を含む)。"""
    try:
        page = get(f"{SITE}/buildings/{slug}/").decode("utf-8")
    except Exception:
        return None
    m = re.search(r'<figure class="hero-figure"[^>]*>\s*<img[^>]*src="([^"]+)"', page)
    return m.group(1).replace("&amp;", "&") if m else None


def strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s or ""))).strip()


def norm(s: str) -> str:
    return re.sub(r"[\s_\-・･()（）.,'’]", "", s or "").lower()


def name_ok(fname: str, e: dict) -> bool:
    """ファイル名に、その建物の名前(日本語名、または英語名の見分けに効く語)が入っているか。"""
    f = norm(fname)
    ja = norm(re.sub(r"（.*?）|\(.*?\)", "", e["title_ja"]))
    if ja and ja in f:
        return True
    words = [w for w in re.split(r"[\s()（）]+", e["title_en"].lower()) if w and w not in GENERIC]
    need = words[:3]
    return bool(need) and all(norm(w) in f for w in need)


def excluded(fname: str, e: dict) -> bool:
    """内観・眺望・工事中などの写真か。建物名そのもの(Kachidoki View Tower など)は判定から外す。"""
    f = fname
    for part in sorted([re.sub(r"（.*?）|\(.*?\)", "", e["title_ja"]), e["title_ja"], e["title_en"], *e["title_en"].split()], key=len, reverse=True):
        if part.strip():
            f = re.sub(re.escape(part.strip()).replace("\\ ", "[ _]"), " ", f, flags=re.I)
    return bool(EXCLUDE.search(f))


def blocked_files() -> set:
    p = ROOT / "generator" / "data" / "hero-image-block.json"
    try:
        return {f.replace(" ", "_") for f in json.loads(p.read_text(encoding="utf-8")).get("files", [])}
    except FileNotFoundError:
        return set()


def impurity(fname: str, e: dict) -> int:
    """ファイル名から建物名・撮影日・番号を除いた残りの文字数。少ないほど、その建物が主役の写真。"""
    f = norm(re.sub(r"\.(jpe?g|png)$", "", fname, flags=re.I))
    for part in [re.sub(r"（.*?）|\(.*?\)", "", e["title_ja"]), *e["title_en"].split()]:
        f = f.replace(norm(part), "")
    f = re.sub(r"(img|dsc|dscf|dsc_|p|dk|r)?\d+|cropped|panoramio|jpn|edit\w*|hdr|tokyo|osaka|japan|東京|大阪", "", f)
    return len(f)


def candidates(e: dict, picks: dict, blocked: set) -> tuple[list[str], int]:
    """写真の候補(Commons のファイル名)と、試す枚数。

    photo-picks.json の指定:
      "ファイル名"   その写真だけを使う / "none" 写真なし
      {"queries": [...], "exclude": "正規表現", "max": 12}
                     検索語を足して探し直す(ファイル名に建物名が無くてもよい。exclude に当たるものは除く)
    """
    pick = picks.get(e["slug"])
    if isinstance(pick, str):
        return ([] if pick == "none" else [pick.removeprefix("File:").replace(" ", "_")]), 1
    custom = pick if isinstance(pick, dict) else None
    extra = re.compile(custom["exclude"], re.I) if custom and custom.get("exclude") else None
    names = []
    hero = e.get("heroImage") or (live_hero(e["slug"]) if e.get("hasArticle") else None)
    if commons_file(hero) and not excluded(commons_file(hero), e) and not (extra and extra.search(commons_file(hero))):
        names.append(commons_file(hero))
    ja = re.sub(r"（.*?）|\(.*?\)", "", e["title_ja"]).strip()
    queries = custom["queries"] if custom else [f'intitle:"{e["title_en"]}"', f'intitle:"{ja}"', e["title_en"]]
    for q in queries:
        res = api({"action": "query", "list": "search", "srnamespace": "6", "srlimit": "50", "srsearch": q})
        for hit in res.get("query", {}).get("search", []):
            name = hit["title"].removeprefix("File:").replace(" ", "_")
            if not re.search(r"\.(jpe?g|png)$", name, re.I) or excluded(name, e) or (extra and extra.search(name)):
                continue
            if custom or name_ok(name, e):
                names.append(name)
    out = []
    for n in names:
        if n not in out and n not in blocked:
            out.append(n)
    hero_name = out[0] if out and commons_file(hero) == out[0] else None
    rest = sorted((n for n in out if n != hero_name), key=lambda n: impurity(n, e))
    limit = int(custom.get("max", 12)) if custom else MAX_CANDIDATES
    return ([hero_name] if hero_name else []) + rest[: limit * 2], limit


def file_infos(names: list[str], limit: int = MAX_CANDIDATES) -> list[dict]:
    """ファイルの URL(幅1600まで)・大きさ・作者・ライセンス。縦長で大きいものを先に並べる。"""
    if not names:
        return []
    res = api({"action": "query", "titles": "|".join(f"File:{n}" for n in names[:50]), "prop": "imageinfo",
               "iiprop": "url|size|extmetadata", "iiurlwidth": "1600"})
    infos = []
    for page in res.get("query", {}).get("pages", {}).values():
        ii = (page.get("imageinfo") or [{}])[0]
        if not ii.get("url"):
            continue
        meta = ii.get("extmetadata", {})
        infos.append({
            "file": page["title"].removeprefix("File:").replace(" ", "_"),
            "url": ii.get("thumburl") or ii["url"],
            "page": ii.get("descriptionurl"),
            "w": ii.get("width", 0), "h": ii.get("height", 0),
            "artist": strip_html(meta.get("Artist", {}).get("value", "")) or "unknown",
            "license": strip_html(meta.get("LicenseShortName", {}).get("value", "")) or "see source",
        })
    order = {n: i for i, n in enumerate(names)}
    # 候補リストの順(記事の写真 → 建物が主役らしい順)を保ち、小さすぎる写真は後ろへ
    infos.sort(key=lambda i: (min(i["w"], i["h"]) < 600, order.get(i["file"], 999)))
    return infos[:limit]


# ---------------------------------------------------------------- 切り抜き
_session = None


def remove_bg(img: Image.Image) -> Image.Image:
    global _session
    from rembg import new_session, remove  # 重いので必要になってから読む
    if _session is None:
        _session = new_session(os.environ.get("REMBG_MODEL", "birefnet-general"))
    return remove(img, session=_session, post_process_mask=True).convert("RGBA")


def keep_largest(rgba: Image.Image) -> tuple[Image.Image, dict]:
    """最大のまとまりだけを残して切り詰め、出来の指標を返す。"""
    from scipy import ndimage
    a = np.asarray(rgba)[:, :, 3].astype(np.float32)
    solid = a > 128
    h, w = solid.shape
    lab, n = ndimage.label(solid)
    if n == 0:  # 何も残らなかった
        return rgba, {"coverage": 0.0, "share": 0.0, "fill": 0.0, "height": 0.0, "aspect": 0.0, "edge": "", "score": 0.0}
    sizes = ndimage.sum(solid, lab, range(1, n + 1))
    big = int(np.argmax(sizes)) + 1
    keep = ndimage.binary_dilation(lab == big, iterations=3)
    arr = np.asarray(rgba).copy()
    arr[:, :, 3] = (a * keep).astype(np.uint8)
    ys, xs = np.nonzero(lab == big)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    x0, x1, y0, y1 = int(x0), int(x1), int(y0), int(y1)
    area = float(sizes[big - 1])
    m = {
        "coverage": round(area / (h * w), 3),
        "share": round(area / float(solid.sum()), 3),          # 最大のまとまりが全体に占める割合
        "fill": round(area / ((x1 - x0) * (y1 - y0)), 3),     # 外形をどれだけ埋めているか(クレーン・街灯は低い)
        "height": round((y1 - y0) / h, 3),                    # 写真の縦に対する高さ
        "aspect": round((y1 - y0) / max(1, x1 - x0), 2),
        "edge": "".join(s for s, c in (("L", x0 <= w * 0.01), ("R", x1 >= w * 0.99), ("T", y0 <= h * 0.01)) if c),
    }
    s = 0.0
    if m["coverage"] >= 0.03 and m["fill"] >= 0.35:
        s = min(1.0, m["height"] / 0.6) * m["share"] * m["fill"] ** 0.5 * min(1.0, m["aspect"] / 1.2)
        s *= 0.5 if ("L" in m["edge"] or "R" in m["edge"]) else 1.0
        s *= 0.4 if "T" in m["edge"] else 1.0
        s *= 0.7 if m["coverage"] > 0.6 else 1.0
    m["score"] = round(float(s), 3)
    return Image.fromarray(arr, "RGBA").crop((x0, y0, x1, y1)), m


def cut_slug(e: dict, picks: dict, blocked: set) -> dict:
    """1棟ぶん: 候補を集めて切り抜き、いちばん点数の高いものを CACHE に残す。"""
    slug = e["slug"]
    names, limit = candidates(e, picks, blocked)
    infos = file_infos(names, limit)
    tried = []
    for info in infos:
        try:
            src = Image.open(io.BytesIO(get(info["url"]))).convert("RGB")
            time.sleep(DELAY)
            cut, m = keep_largest(remove_bg(src))
        except Exception as ex:  # 1枚の失敗で止めない
            print(f"    ! {info['file']}: {type(ex).__name__}: {ex}")
            continue
        key = hashlib.md5(info["file"].encode()).hexdigest()[:10]
        cut.save(CACHE / f"{slug}.{key}.png")
        tried.append({**info, **m, "key": key})
        print(f"    {m['score']:.2f}  {info['file']}  {m}")
    tried.sort(key=lambda t: -t["score"])
    pinned = isinstance(picks.get(slug), str)  # 人が写真を指定したときは点数にかかわらず使う
    best = tried[0] if tried and (tried[0]["score"] > 0 or pinned) else None
    meta = {"slug": slug, "best": best, "tried": tried}
    (CACHE / f"{slug}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


# ---------------------------------------------------------------- 描画
def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT if bold else FONT_REG, size, index=0)


def wrap(draw: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    """幅に収まるように折り返す。空白の位置で折り、1語で入りきらないときだけ文字の途中で折る。"""
    lines, cur = [], ""
    for word in text.split(" "):
        nxt = f"{cur} {word}" if cur else word
        if draw.textlength(nxt, font=f) <= width:
            cur = nxt
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in word:  # 1語が幅を超える(日本語の長い名前など)
            if draw.textlength(cur + ch, font=f) <= width:
                cur += ch
            else:
                lines.append(cur)
                cur = ch
    if cur:
        lines.append(cur)
    return lines


def fmt_num(v) -> str:
    return f"{v:g}" if isinstance(v, float) else str(v)


def stat_lines(e: dict, unit: str, lang: str) -> list[str]:
    h, f, y = e.get("heightM"), e.get("floors"), e.get("year")
    if lang == "ja":
        bits = [f"地上{f}階" if f else None, f"高さ{fmt_num(h)}m" if h else None] if unit == "floors" else \
               [f"高さ{fmt_num(h)}m" if h else None, f"地上{f}階" if f else None]
        bits.append(f"{y}年完成" if y else None)
        return ["・".join(b for b in bits if b), e["area_ja"]]
    bits = [f"{f} floors" if f else None, f"{fmt_num(h)} m" if h else None] if unit == "floors" else \
           [f"{fmt_num(h)} m" if h else None, f"{f} floors" if f else None]
    bits.append(f"completed {y}" if y else None)
    return [" · ".join(b for b in bits if b), e["area_en"]]


def compose(rk: dict, e: dict, lang: str, cut: Image.Image | None, credit: dict | None) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    L, R = 64, W - 64

    # 上: ランキング名(小さく)
    d.text((L, 52), rk["title_ja"] if lang == "ja" else rk["title_en"], font=font(26, False), fill=MUTED)

    # 順位(大きく、朱)
    rank = str(e["rank"])
    f_rank = font(150)
    y = 92
    if lang == "ja":
        d.text((L - 6, y), rank, font=f_rank, fill=ACCENT)
        rw = d.textlength(rank, font=f_rank)
        d.text((L + rw + 4, y + 82), "位", font=font(56), fill=ACCENT)
    else:
        d.text((L, y + 60), "No.", font=font(48), fill=ACCENT)
        d.text((L + 96, y), rank, font=f_rank, fill=ACCENT)

    # 建物名(長ければ文字を小さくして2行まで)
    name = e["title_ja"] if lang == "ja" else e["title_en"]
    for size in (60, 52, 44, 38):
        f_name = font(size)
        lines = wrap(d, name, f_name, R - L)
        if len(lines) <= 2:
            break
    ny = 290
    for line in lines[:2]:
        d.text((L, ny), line, font=f_name, fill=INK)
        ny += int(size * 1.22)

    # 数値(1行目)とエリア(2行目)
    s1, s2 = stat_lines(e, rk["unit"], lang)
    d.text((L, ny + 8), s1, font=font(36), fill=INK)
    d.text((L, ny + 58), s2, font=font(28, False), fill=MUTED)
    top = ny + 120

    # 建物(切り抜き)。地面の線に下端をそろえて、余白いっぱいに置く
    ground = H - 118
    d.line((L, ground, R, ground), fill=LINE, width=2)
    if cut is not None:
        box_w, box_h = R - L, ground - top
        s = min(box_w / cut.width, box_h / cut.height)
        cw, ch = max(1, int(cut.width * s)), max(1, int(cut.height * s))
        c = cut.resize((cw, ch), Image.LANCZOS)
        img.paste(c, ((W - cw) // 2, ground - ch), c)
    else:
        msg = "写真なし" if lang == "ja" else "No photo"
        d.text((W // 2, (top + ground) // 2), msg, font=font(30, False), fill=MUTED, anchor="mm")

    # 下: サイト名と写真の出典
    d.text((L, H - 92), "Built Japan", font=font(30), fill=INK)
    d.text((L, H - 54), "builtjapan.com", font=font(22, False), fill=MUTED)
    if credit:
        note = "背景を除去" if lang == "ja" else "background removed"
        text = f"Photo: {credit['artist']} / {credit['license']} (Wikimedia Commons, {note})"
        f_c = font(18, False)
        lines = wrap(d, text, f_c, 640)[:3]
        cy = H - 92
        for line in lines:
            d.text((R, cy), line, font=f_c, fill=MUTED, anchor="ra")
            cy += 24
    return img


def sheet(paths: list[Path], dest: Path) -> None:
    thumbs = [Image.open(p).resize((216, 270)) for p in paths]
    cols = 5
    rows = (len(thumbs) + cols - 1) // cols
    s = Image.new("RGB", (cols * 216, rows * 270), (255, 255, 255))
    for i, t in enumerate(thumbs):
        s.paste(t, ((i % cols) * 216, (i // cols) * 270))
    dest.parent.mkdir(parents=True, exist_ok=True)
    s.save(dest, quality=85)


def candidate_sheet(meta: dict, title: str, dest: Path) -> None:
    """候補ごとの切り抜きを並べた確認用の1枚(点数とファイル名つき)。"""
    tried = meta["tried"]
    cw, ch = 260, 360
    s = Image.new("RGB", (max(1, len(tried)) * cw, ch + 40), (255, 255, 255))
    d = ImageDraw.Draw(s)
    d.text((6, 4), f"{title} ({meta['slug']})", font=font(16), fill=INK)
    for i, t in enumerate(tried):
        p = CACHE / f"{meta['slug']}.{t['key']}.png"
        if p.exists():
            c = Image.open(p)
            c.thumbnail((cw - 10, ch - 60))
            bg = Image.new("RGB", (cw - 10, ch - 60), (225, 225, 225))
            bg.paste(c, ((bg.width - c.width) // 2, bg.height - c.height), c)
            s.paste(bg, (i * cw + 5, 30))
        mark = "★" if meta["best"] and t["key"] == meta["best"]["key"] else ""
        d.text((i * cw + 6, ch - 24), f"{mark}{t.get('score', 0):.2f} fill{t.get('fill', 0)} h{t.get('height', 0)} {t.get('edge', '')}", font=font(13, False), fill=INK)
        d.text((i * cw + 6, ch - 4), t["file"][:34], font=font(12, False), fill=MUTED)
    dest.parent.mkdir(parents=True, exist_ok=True)
    s.save(dest, quality=82)


def load_rankings() -> list:
    rankings = json.loads(RANKINGS.read_text(encoding="utf-8"))
    only = set(filter(None, os.environ.get("ONLY", "").split(",")))
    return [rk for rk in rankings if not only or rk["id"] in only]


def unique_entries(rankings: list) -> list:
    seen, out = set(), []
    for rk in rankings:
        for e in rk["entries"]:
            if e["slug"] not in seen:
                seen.add(e["slug"])
                out.append(e)
    return out


def cmd_cut(shard: str) -> int:
    i, n = (int(x) for x in shard.split("/"))
    picks = json.loads(PICKS.read_text(encoding="utf-8")) if PICKS.exists() else {}
    blocked = blocked_files()
    CACHE.mkdir(parents=True, exist_ok=True)
    entries = unique_entries(load_rankings())
    redo = Path(__file__).resolve().parent / "rankings" / "redo.txt"
    if redo.exists():  # 前回の結果を使い回し、ここに書いた建物だけ切り抜き直す
        only = {l.strip() for l in redo.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}
        entries = [e for e in entries if e["slug"] in only]
    mine = [e for k, e in enumerate(entries) if k % n == i]
    print(f"cut: {len(mine)} / {len(entries)} 棟 (shard {shard})")
    for e in mine:
        print(f"  {e['slug']}")
        try:
            cut_slug(e, picks, blocked)
        except Exception as ex:  # 1棟の失敗で全体を止めない
            print(f"  ! {e['slug']}: {type(ex).__name__}: {ex}")
            (CACHE / f"{e['slug']}.json").write_text(json.dumps({"slug": e["slug"], "best": None, "tried": []}), encoding="utf-8")
    return 0


def cmd_compose() -> int:
    rankings = load_rankings()
    metas = {}
    for e in unique_entries(rankings):
        p = CACHE / f"{e['slug']}.json"
        metas[e["slug"]] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"slug": e["slug"], "best": None, "tried": []}
        candidate_sheet(metas[e["slug"]], e["title_ja"], OUT / "_candidates" / f"{e['slug']}.jpg")
        (OUT / "_candidates" / f"{e['slug']}.json").write_text(json.dumps(
            [{"file": t["file"], "score": t.get("score", 0)} for t in metas[e["slug"]]["tried"]], ensure_ascii=False, indent=1), encoding="utf-8")

    def cut_of(slug):
        b = metas[slug]["best"]
        p = CACHE / f"{slug}.{b['key']}.png" if b else None
        return Image.open(p).convert("RGBA") if p and p.exists() else None

    for rk in rankings:
        entries = list(reversed(rk["entries"])) if rk["order"] == "countdown" else rk["entries"]
        for lang in ("ja", "en"):
            out_dir = OUT / rk["id"] / lang
            out_dir.mkdir(parents=True, exist_ok=True)
            paths = []
            for k, e in enumerate(entries, 1):
                p = out_dir / f"{k:02d}.jpg"
                compose(rk, e, lang, cut_of(e["slug"]), metas[e["slug"]]["best"]).save(p, quality=90)
                paths.append(p)
            sheet(paths, OUT / "_sheets" / f"{rk['id']}-{lang}.jpg")
        lines = [f"# {rk['title_ja']} 写真の出典", "", "| 画像 | 建物 | 作者 | ライセンス | 出典 |", "|---|---|---|---|---|"]
        for k, e in enumerate(entries, 1):
            c = metas[e["slug"]]["best"]
            lines.append(f"| {k:02d} | {e['title_ja']} | {c['artist'] if c else '-'} | {c['license'] if c else '-'} | {c['page'] if c else '写真なし'} |")
        (OUT / rk["id"] / "credits.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    rep = ["# 選ばれた写真と切り抜きの点数", "",
           "点数 0 は「使える切り抜きが無い」。候補ごとの切り抜きは _candidates/<slug>.jpg で見られる。",
           "写真を指定し直すときは templates/rankings/photo-picks.json に {\"slug\": \"ファイル名\"} を書く。", "",
           "| slug | 建物 | 点数 | 候補数 | 選ばれた写真 |", "|---|---|---|---|---|"]
    for e in unique_entries(rankings):
        m = metas[e["slug"]]
        b = m["best"]
        rep.append(f"| {e['slug']} | {e['title_ja']} | {b['score'] if b else 0} | {len(m['tried'])} | {b['file'] if b else '(なし)'} |")
    (OUT / "report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"完了: {OUT}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cut", help="写真の候補を集めて切り抜く")
    c.add_argument("--shard", default="0/1", help="i/n: 建物を n 個に分けた i 番目だけを処理する")
    sub.add_parser("compose", help="切り抜きから投稿用の画像を作る")
    args = ap.parse_args()
    return cmd_cut(args.shard) if args.cmd == "cut" else cmd_compose()


if __name__ == "__main__":
    sys.exit(main())
