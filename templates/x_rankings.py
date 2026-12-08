#!/usr/bin/env python3
"""X のランキング投稿に使うランキングを、サイトのデータだけから作る。

数値(高さ・階数・竣工年)は記事の front matter と site/src/data/buildings-registry.json の値をそのまま使う
(サイトの getBuildingRows と同じく「レジストリ ∪ 記事」。記事の値が優先)。創作・補正はしない。

出力: templates/rankings/latest.json
  ランキングごとに、順位・建物名(日英)・エリア(日英)・高さ・階数・竣工年を持つ。
  画像づくり(templates/ranking_images.py)と投稿文づくりの両方がこのファイルを読む。

使い方: python3 templates/x_rankings.py   (結果の一覧も表示する。公開前に目で確認すること)
"""
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site" / "src"
OUT = Path(__file__).resolve().parent / "rankings" / "latest.json"

# 同じ建物が別の slug で2本ある組(2026-12 に目で確認)。キーの slug をランキングから除き、値の slug を残す。
# 記事そのものの統合は別作業(サイトの重複記事の整理)。
DUPLICATES = {
    "rinku-gate-tower": "sis-rinku-tower",
    "jr-central-towers": "nagoya-jrg-central-towers",
    "dentsu-shiodome": "dentsu-headquarters",
    "shibuya-scramble-square-east": "shibuya-scramble-square",
    "nomura-shinjuku-building": "shinjuku-nomura-building",
    "tokyo-garden-terrace-kioi-cho": "tokyo-garden-terrace-kioicho",
    "prince-gallery-tokyo-kioicho": "tokyo-garden-terrace-kioicho",
    "nagoya-mode-gakuen-spiral-towers": "mode-gakuen-spiral-towers",
    "sumitomo-fudosan-shinjuku-grand-tower": "sumitomo-shinjuku-grand-tower",
    "sendai-ss30": "ss30-sendai",
    "tenjin-business-center-fukuoka": "tenjin-business-center",
    "harumi-island-triton-square": "harumi-triton-square",
    "elza-tower-55": "elsa-tower-55",
    "obp-crystal-tower": "crystal-tower-osaka",
    "yokohama-city-hall": "yokohama-new-city-hall",
    "the-kitahama": "the-kitahama-osaka",
    "keio-plaza-hotel": "keio-plaza-hotel-tokyo",
    "kanden-building": "kanden-building-nakanoshima",
    "chubu-electric-mirai-tower": "nagoya-tv-tower",
    "gran-tokyo-towers": "grantokyo-north-tower",
    "brillia-tower-ikebukuro": "toshima-ecomuse-town",
    "harumi-flag": "harumi-flag-sky-duo",
    "tokyo-big-site": "tokyo-big-sight",
}

# 展望タワー・電波塔(ビルではない塔)。データ上は office になっているものもあるので slug で指定する。
TOWERS = {
    "tokyo-skytree", "tokyo-tower", "fukuoka-tower", "nagoya-tv-tower", "sapporo-tv-tower",
    "kyoto-tower", "kobe-port-tower", "yokohama-marine-tower", "tsutenkaku", "mito-arts-tower",
}


def front_matter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    data = {}
    for line in (m.group(1) if m else "").splitlines():
        mm = re.match(r"^(\w+):\s*(.*)$", line)
        if not mm:
            continue
        k, v = mm.group(1), mm.group(2).strip()
        if len(v) >= 2 and v[0] == v[-1] == '"':
            v = v[1:-1]
        elif re.fullmatch(r"-?\d+(\.\d+)?", v):
            v = float(v) if "." in v else int(v)
        data[k] = v
    return data


def building_rows() -> list:
    reg = json.loads((SITE / "data" / "buildings-registry.json").read_text(encoding="utf-8"))["buildings"]
    rows = {r["slug"]: {**r, "hasArticle": False} for r in reg}
    en = {p.stem: front_matter(p) for p in (SITE / "content" / "buildings-en").glob("*.md")}
    for p in (SITE / "content" / "buildings").glob("*.md"):
        d, base, e = front_matter(p), rows.get(p.stem, {}), en.get(p.stem, {})
        rows[p.stem] = {
            **base,
            "slug": p.stem,
            "title": d.get("title"),
            "title_en": e.get("title") or base.get("title_en"),
            "area": d.get("area") or base.get("area"),
            "area_en": e.get("area") or base.get("area_en"),
            "buildingType": d.get("buildingType") or base.get("buildingType"),
            "completedYear": d.get("completedYear", base.get("completedYear")),
            "heightM": d.get("heightM", base.get("heightM")),
            "floorsAbove": d.get("floorsAbove", base.get("floorsAbove")),
            "heroImage": d.get("heroImage"),
            "hasArticle": True,
        }
    return list(rows.values())


def ranked(items: list, key) -> list:
    """同じ値は同順位(1, 2, 2, 4 …)。"""
    out, prev, rank = [], object(), 0
    for i, r in enumerate(items, 1):
        if key(r) != prev:
            rank, prev = i, key(r)
        out.append((rank, r))
    return out


def entry(rank: int, r: dict) -> dict:
    return {
        "rank": rank,
        "slug": r["slug"],
        "hasArticle": r["hasArticle"],
        "title_ja": r["title"],
        "title_en": r.get("title_en") or r["title"],
        "area_ja": r.get("area") or "",
        "area_en": r.get("area_en") or r.get("area") or "",
        "heightM": r.get("heightM"),
        "floors": r.get("floorsAbove"),
        "year": r.get("completedYear"),
        "heroImage": r.get("heroImage"),
    }


def main() -> int:
    rows = [r for r in building_rows() if r["slug"] not in DUPLICATES and r.get("buildingType") != "bridge" and r.get("heightM")]
    # ビル: 塔を除き、竣工年のある(=完成している)もの
    buildings = [r for r in rows if r["slug"] not in TOWERS and r.get("completedYear")]
    by_height = lambda rs: sorted(rs, key=lambda r: -r["heightM"])  # noqa: E731

    rankings = [
        {
            "id": "r1-height", "order": "countdown", "unit": "height",
            "title_ja": "日本の超高層ビル 高さランキング TOP20", "title_en": "Japan's 20 tallest skyscrapers",
            "items": ranked(by_height(buildings)[:20], lambda r: r["heightM"]),
        },
        {
            "id": "r2-residence", "order": "top", "unit": "height",
            "title_ja": "タワーマンション 高さランキング TOP20", "title_en": "Japan's 20 tallest residential towers",
            "items": ranked(by_height([r for r in buildings if r.get("buildingType") == "residence"])[:20], lambda r: r["heightM"]),
        },
        {
            "id": "r3-floors", "order": "top", "unit": "floors",
            "title_ja": "ビルの階数ランキング TOP20", "title_en": "Japan's buildings with the most floors",
            "items": ranked(sorted([r for r in buildings if r.get("floorsAbove")], key=lambda r: (-r["floorsAbove"], -r["heightM"]))[:20], lambda r: r["floorsAbove"]),
        },
        {
            "id": "r4-2020s", "order": "top", "unit": "height",
            "title_ja": "2020年代に完成した超高層ビル 高さTOP20", "title_en": "The 20 tallest buildings completed in the 2020s",
            "items": ranked(by_height([r for r in buildings if r["completedYear"] >= 2020])[:20], lambda r: r["heightM"]),
        },
        {
            "id": "r5-towers", "order": "top", "unit": "height",
            "title_ja": "展望タワー・電波塔 高さランキング TOP10", "title_en": "Japan's observation and broadcast towers by height",
            "items": ranked(by_height([r for r in rows if r["slug"] in TOWERS])[:10], lambda r: r["heightM"]),
        },
    ]
    out = []
    for rk in rankings:
        items = [entry(rank, r) for rank, r in rk["items"]]
        out.append({**{k: v for k, v in rk.items() if k != "items"}, "entries": items})
        print(f"== {rk['id']} {rk['title_ja']}")
        for e in items:
            print(f"  {e['rank']:2d}  {e['heightM']}m  {e['floors']}F  {e['year']}  {e['title_ja']} / {e['title_en']}  ({e['area_ja']})")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\n書き出し: {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
