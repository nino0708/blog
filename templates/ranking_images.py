#!/usr/bin/env python3
"""X のランキング投稿に添付する画像を作る(1順位 = 1枚、1080×1350)。

建物の写真(Wikimedia Commons)から背景を消して建物だけを切り抜き、順位・名前・高さを添えた1枚にする。
入力は templates/x_rankings.py が書き出した templates/rankings/latest.json。
数値はその JSON の値(= サイトのデータ)だけを使う。

写真の選び方:
  1. 記事の front matter の heroImage
  2. 無ければ公開中の記事ページ(本番ビルドで自動補完された写真)の heroImage
  使ってはいけない写真(generator/data/hero-image-block.json の files)は使わない。
写真の作者とライセンスは Commons の API から取り、画像の下端と credits.md に書く(CC BY / BY-SA の表示義務)。
切り抜きは「変更」にあたるので、表示に「背景を除去」と明記する。

出力(out/ 以下。リポジトリには入れず GitHub Actions の Artifacts に置く):
  out/<ランキングid>/<ja|en>/01.jpg …   添付する順に番号を振る(countdown は最下位→1位)
  out/<ランキングid>/credits.md          写真の出典一覧
  out/_sheets/<ランキングid>-<ja|en>.jpg 一覧で確認するための縮小シート
  out/report.md                          切り抜きの出来(建物が写真に占める割合など)。目で確認する

Wikimedia に届かない環境(Claude Code のセッション)では動かないので、GitHub Actions の
「ランキング画像づくり」(.github/workflows/ranking-images.yml)で動かす。
依存: pillow, numpy, rembg(背景除去。既定モデル birefnet-general。環境変数 REMBG_MODEL で変更可)
"""
import html
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RANKINGS = Path(__file__).resolve().parent / "rankings" / "latest.json"
OUT = Path(os.environ.get("OUT_DIR", ROOT / "out"))
CACHE = Path(os.environ.get("CACHE_DIR", ROOT / ".cache" / "ranking-images"))
SITE = "https://builtjapan.com"
UA = "BuiltJapanRankingImages/1.0 (+https://builtjapan.com/)"
FONT = os.environ.get("FONT", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")
FONT_REG = os.environ.get("FONT_REGULAR", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
DELAY = float(os.environ.get("DELAY", "1.0"))

W, H = 1080, 1350
BG = (242, 241, 237)
INK = (23, 24, 27)
MUTED = (95, 99, 106)
ACCENT = (217, 65, 43)
LINE = (190, 186, 178)


# ---------------------------------------------------------------- 取得
def get(url: str, timeout: int = 60) -> bytes:
    for attempt in range(4):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < 3:
                time.sleep(10 * (attempt + 1))
                continue
            raise


def commons_file(url: str) -> str | None:
    """upload.wikimedia.org の URL からファイル名を取り出す(thumb でも原寸でも)。"""
    m = re.search(r"/wikipedia/commons/(?:thumb/)?[0-9a-f]/[0-9a-f]{2}/([^/]+)", url)
    return urllib.parse.unquote(m.group(1)) if m else None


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


def commons_info(name: str) -> dict:
    q = urllib.parse.urlencode({
        "action": "query", "format": "json", "titles": f"File:{name}",
        "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": "1600",
    })
    data = json.loads(get(f"https://commons.wikimedia.org/w/api.php?{q}"))
    page = next(iter(data["query"]["pages"].values()))
    ii = (page.get("imageinfo") or [{}])[0]
    meta = ii.get("extmetadata", {})
    return {
        "file": name,
        "url": ii.get("thumburl") or ii.get("url"),
        "page": ii.get("descriptionurl") or f"https://commons.wikimedia.org/wiki/File:{urllib.parse.quote(name)}",
        "artist": strip_html(meta.get("Artist", {}).get("value", "")) or "unknown",
        "license": strip_html(meta.get("LicenseShortName", {}).get("value", "")) or "see source",
    }


def blocked_files() -> set:
    p = ROOT / "generator" / "data" / "hero-image-block.json"
    try:
        return {f for f in json.loads(p.read_text(encoding="utf-8")).get("files", [])}
    except FileNotFoundError:
        return set()


def photo_for(e: dict, blocked: set) -> dict | None:
    url = e.get("heroImage") or (live_hero(e["slug"]) if e.get("hasArticle") else None)
    name = commons_file(url) if url else None
    if not name or name in blocked or name.replace("_", " ") in blocked:
        return None
    info = commons_info(name)
    time.sleep(DELAY)
    if not info.get("url"):
        return None
    cached = CACHE / f"{e['slug']}.src"
    if not cached.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(get(info["url"]))
        time.sleep(DELAY)
    info["bytes"] = cached.read_bytes()
    return info


# ---------------------------------------------------------------- 切り抜き
_session = None


def cutout(slug: str, data: bytes) -> tuple[Image.Image, dict]:
    """背景を消して建物だけにし、写っている範囲で切り詰める。出来の目安(占有率)も返す。"""
    global _session
    out_path = CACHE / f"{slug}.cut.png"
    if out_path.exists():
        img = Image.open(out_path).convert("RGBA")
    else:
        from rembg import new_session, remove  # 重いので必要になってから読む
        if _session is None:
            _session = new_session(os.environ.get("REMBG_MODEL", "birefnet-general"))
        src = Image.open(io.BytesIO(data)).convert("RGB")
        img = remove(src, session=_session, post_process_mask=True).convert("RGBA")
        img.save(out_path)
    a = np.asarray(img)[:, :, 3]
    solid = a > 128
    coverage = float(solid.mean())
    ys, xs = np.nonzero(a > 24)
    if len(xs) == 0:
        return img, {"coverage": 0.0, "touches": ""}
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    h, w = a.shape
    touches = "".join(s for s, cond in (("L", x0 <= 2), ("R", x1 >= w - 2), ("T", y0 <= 2)) if cond)
    return img.crop((x0, y0, x1, y1)), {"coverage": round(coverage, 3), "touches": touches}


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


# ---------------------------------------------------------------- 本体
def main() -> int:
    rankings = json.loads(RANKINGS.read_text(encoding="utf-8"))
    only = set(filter(None, os.environ.get("ONLY", "").split(",")))
    blocked = blocked_files()
    photos, cuts, report = {}, {}, []

    for rk in rankings:
        if only and rk["id"] not in only:
            continue
        for e in rk["entries"]:
            slug = e["slug"]
            if slug in photos:
                continue
            try:
                photos[slug] = photo_for(e, blocked)
            except Exception as ex:  # 1棟の失敗で全体を止めない
                print(f"  ! {slug}: 写真を取れない {type(ex).__name__}: {ex}")
                photos[slug] = None
            if photos[slug]:
                cuts[slug], q = cutout(slug, photos[slug]["bytes"])
                report.append((slug, e["title_ja"], q["coverage"], q["touches"], photos[slug]["file"]))
                print(f"  {slug}: 占有率 {q['coverage']:.2f} {q['touches']}")
            else:
                cuts[slug] = None
                report.append((slug, e["title_ja"], None, "", "(写真なし)"))
                print(f"  {slug}: 写真なし")

    for rk in rankings:
        if only and rk["id"] not in only:
            continue
        entries = list(reversed(rk["entries"])) if rk["order"] == "countdown" else rk["entries"]
        for lang in ("ja", "en"):
            out_dir = OUT / rk["id"] / lang
            out_dir.mkdir(parents=True, exist_ok=True)
            paths = []
            for i, e in enumerate(entries, 1):
                p = out_dir / f"{i:02d}.jpg"
                compose(rk, e, lang, cuts.get(e["slug"]), photos.get(e["slug"])).save(p, quality=90)
                paths.append(p)
            sheet(paths, OUT / "_sheets" / f"{rk['id']}-{lang}.jpg")
        lines = [f"# {rk['title_ja']} 写真の出典", "", "| 画像 | 建物 | 作者 | ライセンス | 出典 |", "|---|---|---|---|---|"]
        for i, e in enumerate(entries, 1):
            c = photos.get(e["slug"])
            lines.append(f"| {i:02d} | {e['title_ja']} | {c['artist'] if c else '-'} | {c['license'] if c else '-'} | {c['page'] if c else '写真なし'} |")
        (OUT / rk["id"] / "credits.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    rep = ["# 切り抜きの出来", "", "占有率 = 切り抜いた建物が元写真に占める割合。極端に小さい(<0.05)・大きい(>0.7)、",
           "または端(L/R/T)に接しているものは、ほかの建物や地面まで残っている可能性があるので目で確認する。", "",
           "| slug | 建物 | 占有率 | 端 | 元写真 |", "|---|---|---|---|---|"]
    rep += [f"| {s} | {t} | {'-' if c is None else c} | {tch} | {f} |" for s, t, c, tch, f in report]
    (OUT / "report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"完了: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
