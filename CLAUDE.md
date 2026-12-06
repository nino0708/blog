# Built Japan（builtjapan.com）

日本の高層建築・橋・高速道路・交通網を1件ずつ記録する日英バイリンガルの静的サイト。
Astro（`site/`）で静的HTMLを作り、CodeBuild が S3 + CloudFront に公開する。記事は毎朝 Lambda（`generator/`）が自動で追加する。

## いちばん大事なルール

1. **日本語と英語は常に同期する。** 日本語版のページ・部品・文言・機能を変えたり足したりしたら、同じ変更を英語版にも同じ構成で入れる。
   - ページは `site/src/pages/[...lang]/` に1ファイルだけ置き、日英を同じコードで生成する（`/xxx/` と `/en/xxx/`）。
   - UI文言は `site/src/i18n/ui.ts` の `ja` と `en` の両方に同じキーで足す。片方だけに足さない。
   - 英語版をまだ作れないページは、`langPaths(['ja'])` のように理由をコメントに書いて日本語だけ生成する（現在はすべてのページが日英そろっている）。
   - 英語記事の本文にある内部リンクは `site/src/plugins/remark-localize-links.mjs` が英語ページへ自動で張り替える（英語版が無いページは日本語のまま）。
2. **数値の事実を創作しない。** 竣工年・高さ・階数・座標などは `generator/data/buildings.json`（seed）と記事の front matter、`site/src/data/buildings-registry.json` にある値だけを使う。
3. **URLを変えない。** 検索エンジンからの流入を守るため、既存ページのパスは変えない。どうしても変えるときは旧URLに転送ページを置く（例: `site/src/pages/[...lang]/page/[page].astro`）。
4. **記事ファイルの形を変えない。** `site/src/content/**` の Markdown は generator が毎日書き込む。front matter のスキーマ（`site/src/content/config.ts`）を変えるときは `generator/` 側も合わせる。

## フォルダ構成（site/src）

| 場所 | 役割 |
|---|---|
| `content/` | 記事 Markdown。`buildings` と `buildings-en` のように日英でコレクションが分かれ、slug が同じものが対訳 |
| `content/config.ts` | 記事の front matter のスキーマ |
| `data/buildings-registry.json` | 全建物マスター（記事が無い「準備中」の建物も含む。座標・市区つき） |
| `lib/content.ts` | **記事データの唯一の入口。** 日英どちらでも同じ形（`BuildingPost` / `CategoryPost`）で返す。ページはコレクションを直接読まずにここを使う |
| `lib/lists.ts` | 記事一覧ページ（ビル・橋・高速道路・交通網・観光）の定義。一覧を増やすときはここに1件足す |
| `lib/buildings.ts` | 図鑑・地図・スタンプ用の「全建物」行（レジストリ ∪ 記事）と距離計算 |
| `lib/category.ts` | カテゴリの表示名・説明文 |
| `lib/nav.ts` | メニュー構成（ヘッダー・フッター・トップが共通で使う）。ページを足したらここにも足す |
| `lib/search.ts` / `scripts/search.ts` | サイト内検索（ビルド時にインデックスJSONを作り、ブラウザで検索） |
| `data/popular.json` | トップの「よく見られている」記事。`reports/analytics-*.md` の人気ページを見て更新する |
| `lib/area.ts` | エリア（都道府県・市区）の正規化と絞り込みチップ |
| `i18n/ui.ts` | UI文言の辞書、`localizePath`、`langPaths` などの日英ヘルパー |
| `pages/[...lang]/` | 全ページ（日英を1ファイルで生成） |
| `pages/sitemap.xml.ts` | sitemap。記事・一覧はデータ層から自動で載る。固定ページを足したら `STATIC_PAGES` にも足す |
| `components/` | 表示部品。`ListView`（一覧）、`BuildingArticle` / `CategoryArticle`（記事詳細）など |
| `styles/global.css` | サイト全体のスタイル。色は冒頭の `:root` のトークンだけで決める（紙の白・墨・朱のアクセント・藍のリンク） |

### ページの書き方

```astro
---
import { langPaths, localizePath, type Lang } from '../../i18n/ui';

// function 宣言で書く(export const のアロー関数だと Astro のコンパイラが次の行まで巻き上げて壊れる)
export function getStaticPaths() {
  return langPaths();
}

const { lang } = Astro.props as { lang: Lang };
---
```

- リンクは `localizePath(lang, '/database/')` のように言語つきで作る。`/en/...` を手書きしない。
- 対訳ページへのリンク（hreflang）は `BaseLayout` の `altPath` に渡す。

## デザインの決まりごと（2026-12 の全面改装で決めた。週次の「デザイン部」もこれに従う）

建築雑誌・建物資料集のような「紙面」にする。テンプレートやAIが作ったサイトに見えるものは足さない。

- **書体**: 英数字は Arial、日本語はゴシック体（Mac・iPhone はヒラギノ角ゴ、Windows は游ゴシック・メイリオ、Android は Noto Sans CJK）。明朝体は使わない。Webフォントは読み込まない。`--font-serif` / `--font-mono` は見出し・数値用の名前として残っているが中身は `--font-sans`（Arial）と同じ。数値は `font-variant-numeric: tabular-nums` で桁をそろえる。
- **区切りは罫線**: 面を箱で囲わない。区画の見出しは上に 2px の太線（`--rule`）、項目の間は 1px の細線（`--line`）。角丸は `--radius`（2px）まで、影は使わない（浮いて出る候補・メニューだけ `--shadow-pop`）。
- **色**: 紙（`--bg`）・墨（`--text`）・藍（`--brand` リンク/選択中）・朱（`--accent` ロゴと「主役」の印だけ）。グラデーション・半透明のガラス・色付きの丸いピル・絵文字・アイコンタイルは使わない。
- **動き**: スクロールでふわっと出る演出・ホバーで浮く演出は入れない。ホバーは色か下線だけ。
- **図は実データから**: 写真が無い建物は高さ・階数から描いた立面図（`components/Elevation.astro`）を出す。グラデーションの代用画像は使わない。数値を図にするときも `buildings-registry.json` / front matter の値だけを使う。
- **一覧は「項目」**: 写真（または立面図）＋太字の見出し＋数値を横に並べ、罫線で区切る。大きなカードを並べない。
- **記事**: タイトル・写真の下を「本文（左）＋資料欄（右: 諸元・高さ比較・目次・スタンプ）」の2列にする。スマホでは資料欄が本文の前。
- 新しい部品の色・線・余白は必ず `global.css` の `:root` のトークンを使う（ダークモードはトークンの差し替えだけで成り立たせる）。

## コマンド

```bash
cd site
npm ci
npm run dev            # http://localhost:4321
npm run build          # dist/ を生成（本番と同じく SITE_URL=https://builtjapan.com を付けると絶対URLが本番になる）
npm run check:links    # dist の内部リンク切れを検査（本番ビルドでは1件でもあると公開が止まる）
```

変更したら必ず `npm run build` と `npm run check:links` を通す。PR では GitHub Actions（`.github/workflows/site-check.yml`）が同じ2つを実行する。

## そのほか

- 記事本文の内部リンクは執筆時に手書きされる。カテゴリ違い（例: 高速道路の記事を `/buildings/` で書く）でリンク切れになりやすい。
- アクセス解析の週次レポートは `reports/analytics-*.md`（分析用 Lambda は `analytics/index.py`）。

## X投稿文の文字数ルール（定期実行「編集部」の手順7に適用。指示文の「各120字前後」より優先する）

X の上限は280カウントで、数え方が言語で違う。英語を「120字前後」で書くとURL込みで上限を超える（実例: 2026-09-25 の英語投稿が286カウントで投稿できなかった）。

- 数え方: 日本語（かな・漢字・全角記号）と絵文字は1文字=2、半角英数字・空白・改行は1文字=1、URLは長さに関係なく1本=23。
- 目安: 日本語版は本文（URL以外）100文字前後、英語版は本文220文字（スペース込み）以内。
- Tempus に登録する前に、10本すべてを `templates/x_post_len.py` で数える（投稿文を `===` だけの行で区切って標準入力に渡す）。260を超えたものは短く書き直し、全件 OK になるまで繰り返す。1本でも NG のまま登録しない。
- 最後の報告に、10本それぞれのカウントを書く。

## Tempus への登録（定期実行「編集部」の手順7-8。手で curl を書かない）

Tempus は `tasks[].notes`（詳細欄）と `clips`（X投稿ボタンが付く投稿文）しか読まない。`body`・`lang`・`scheduled_for` などは黙って捨てられ、詳細もXボタンも無いタスクになる（実例: 2026-10-03 分。途中で会話が要約されて送信の形を忘れ、推測で送っていた）。

- 10本を JSON 配列（`{"n": 1〜5, "lang": "ja"|"en", "name": 建物名, "slug": ..., "text": 投稿文の全文}`、5番目がクイズ枠）に書き、`templates/tempus_x_post.py` で送る。
  - `python3 templates/tempus_x_post.py posts.json --dry-run` で検査（10件そろい・260カウント以下・正しい記事URL）。
  - `TEMPUS_AGENT_KEY=<指示文のキー> python3 templates/tempus_x_post.py posts.json` で登録。title・notes・clips・dedupeKey はスクリプトが組み立てる。
- 終了コード0（`OK: tasks 10 件・clips 10 件を登録`）以外は失敗。報告に出力をそのまま書く。
- `skipped` は同じ日付の dedupeKey で登録済みという意味。成功扱いにしない。

## 記事の写真（自動補完）

- 写真が無い記事には、本番ビルドのたびに `generator/backfill_images.py` が Wikimedia Commons から外観写真を自動で付ける（毎日の修復は `generator/repair_images.py`）。
- 人の顔が写り込んだ写真など、使ってはいけない写真が選ばれたら `generator/data/hero-image-block.json` に足す。`slugs` に入れた記事には自動で写真を付けない。`files` に入れたファイルはどの記事にも使わない。
- 人の写らない写真を手で選んだときは、記事の front matter に `heroImage` などを直接書く（書いてある記事は自動補完が触らない）。
- 公開中の写真に人が写り込んでいないかは、GitHub Actions の「写真の写り込みチェック」（`.github/workflows/people-check.yml`、手動実行）で調べられる。結果の一覧は `reports/people-check-latest.md`。縮小版（赤枠つき）は容量が大きいのでリポジトリに入れず、その実行の Artifacts `people-check-thumbs` からダウンロードする（14日で消える）。機械の判定は誤検知が多いので、縮小版を目で見てから除外リストに足す。
