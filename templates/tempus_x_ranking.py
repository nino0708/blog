#!/usr/bin/env python3
"""Built Japan のランキング投稿(X)を Tempus に登録する。

毎日の記事投稿(tempus_x_post.py・編集部)とは別の枠。dedupeKey を bj-xrank-… にして、
同じ日に両方を登録しても互いに「登録済み(skipped)」にならないようにしている。
Tempus が読むのは tasks[].notes と clips だけなので、送る形はこのスクリプトだけが組み立てる。

入力: JSON 配列のファイル。1件 = 1投稿(ランキングごとに ja と en)。
  [{"id": "r1-height", "lang": "ja", "name": "日本の超高層ビル 高さTOP20",
    "url": "https://builtjapan.com/database/", "images": "r1-height/ja の 01〜20(この順で添付)",
    "text": "投稿文の全文(URL込み)"}, ...]
  images は Tempus の詳細欄に「添付する画像」として書き添える(画像そのものは Tempus に送れない)。

使い方:
  python3 templates/tempus_x_ranking.py posts.json --dry-run
  TEMPUS_AGENT_KEY=... python3 templates/tempus_x_ranking.py posts.json

検査(1つでも NG なら送らずに終了コード1):
  - id と lang の組が重複していない
  - 各投稿が 260 カウント以下(templates/x_post_len.py と同じ数え方)
  - url が builtjapan.com のページで、本文に入っている。英語は /en/ のページ、日本語は /en/ 以外
"""
import argparse
import datetime
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tempus_x_post import AGENT, ENDPOINT, LANG_LABEL  # noqa: E402
from x_post_len import LIMIT, xlen  # noqa: E402


def validate(posts: list) -> list:
    errors, seen = [], set()
    for p in posts:
        tag = f"{p.get('id')}-{p.get('lang')}"
        if (p.get("id"), p.get("lang")) in seen:
            errors.append(f"{tag}: id と lang の組が重複しています")
        seen.add((p.get("id"), p.get("lang")))
        for field in ("id", "lang", "name", "url", "text"):
            if not str(p.get(field, "")).strip():
                errors.append(f"{tag}: {field} が空です")
        if p.get("lang") not in LANG_LABEL:
            errors.append(f"{tag}: lang は ja か en")
        text, url = p.get("text", ""), p.get("url", "")
        n = xlen(text)
        if n > LIMIT:
            errors.append(f"{tag}: {n} カウント(上限 {LIMIT})。短く書き直す")
        if not url.startswith("https://builtjapan.com/"):
            errors.append(f"{tag}: url は https://builtjapan.com/ のページにする")
        elif (p.get("lang") == "en") != url.startswith("https://builtjapan.com/en/"):
            errors.append(f"{tag}: 英語は /en/ のページ、日本語は /en/ 以外のページにする")
        if url and url not in text:
            errors.append(f"{tag}: 本文に {url} がありません")
    return errors


def build_payload(posts: list, today: str) -> dict:
    tasks, clips = [], []
    for p in posts:
        label = LANG_LABEL[p["lang"]]
        key = f"bj-xrank-{today}-{p['id']}-{p['lang']}"
        notes = p["text"].strip()
        if p.get("images"):
            notes += f"\n\n---\n添付する画像: {p['images']}"
        tasks.append({
            "title": f"Built Japan Xランキング投稿({label}) {p['name']}",
            "notes": notes,
            "estimateMin": 10,
            "importance": "mid",
            "dedupeKey": key,
        })
        clips.append({
            "label": f"Built Japan ランキング({label}) {p['name']}",
            "text": p["text"].strip(),
            "url": p["url"],
            "taskDedupeKey": key,
            "dedupeKey": f"bj-xrank-clip-{today}-{p['id']}-{p['lang']}",
        })
    return {"agent": AGENT, "tasks": tasks, "clips": clips}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("posts", help="投稿文の JSON ファイル")
    ap.add_argument("--dry-run", action="store_true", help="検査して送る中身を表示するだけ")
    ap.add_argument("--date", help="dedupeKey に使う日付(既定: 今日の JST)")
    args = ap.parse_args()

    posts = json.loads(Path(args.posts).read_text(encoding="utf-8"))
    for p in posts:
        print(f"{p.get('id')}-{p.get('lang')}  {xlen(p.get('text', '')):3d}  {p.get('name')}")
    errors = validate(posts)
    if errors:
        print("\nNG(送っていません):", *errors, sep="\n  ")
        return 1

    jst = datetime.timezone(datetime.timedelta(hours=9))
    today = args.date or datetime.datetime.now(jst).strftime("%Y-%m-%d")
    payload = build_payload(posts, today)
    if args.dry_run:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    key = os.environ.get("TEMPUS_AGENT_KEY")
    if not key:
        print("TEMPUS_AGENT_KEY が未設定です")
        return 1
    req = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"x-tempus-agent-key": key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            status, body = res.status, res.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read().decode("utf-8")
    print(f"\nHTTP {status}\n{body}")
    if status != 200:
        return 1
    res = json.loads(body)
    inserted, want = res.get("inserted", {}), len(posts)
    if inserted.get("tasks") != want or inserted.get("clips") != want:
        print(f"NG: tasks/clips が {want} 件ずつ登録されていません(skipped は同じ日付で登録済みの印)")
        return 1
    if res.get("warnings"):
        print("warnings あり。報告に書くこと")
    print(f"OK: tasks {want} 件・clips {want} 件を登録")
    return 0


if __name__ == "__main__":
    sys.exit(main())
