# Built Japan（builtjapan.com）

日本の高層建築・橋・高速道路・交通網を1件ずつ記録する建築情報ブログ。**日本語/英語のマルチランゲージ**（インバウンド観光客向けに英語版も配信）。
**Astro（静的サイト）+ S3/CloudFront 配信 + AWSネイティブCI/CD（CodeBuild）** で構成。記事は毎朝のクラウドルーティン「編集部」（Claude）が日英で追加する。

## アーキテクチャ

```
①記事の追加
  クラウドルーティン「編集部」(毎朝7:00) ─ ネタ帳(templates/article-ideas.json)から選ぶ
                         ├─ Webで事実を裏取りし、テンプレ(templates/building.*.md)から日英の Markdown を書く
                         └─ GitHub(nino0708/blog)に push (JA: buildings/, EN: buildings-en/ など)
                                     │
②ビルド & デプロイ                   ▼
  CodeBuild ─ Astro build ─▶ S3 sync ─▶ CloudFront invalidation
                                     │
③配信                                ▼
  非公開S3(OAC) ◀─ CloudFront(+ACM/独自ドメイン) ◀─ 閲覧者(HTTPS)
```

ポイント:
- **事実とAIの分離**: 竣工年・高さ等の数値は `generator/data/buildings.json`（seed）・記事のfront matter・`site/src/data/buildings-registry.json` にある値だけを使い、創作しない（実在建物の誤情報・ハルシネーション対策）。`verified:false` の記事には「未検証」バッジが付く。
- **多言語(i18n)**: 日本語をルート(`/`)、英語を `/en/` 配下に配信。数値の事実は日本語版が唯一の出典で、英語ページは同一slugのJP記事から数値を補い、言語依存テキスト(タイトル・要約・本文・タグ)だけを英語版に持つ（数値の二重管理を避ける）。UI文言は `site/src/i18n/ui.ts` に集約。
- **SEO**: 各ページに canonical / OGP / Twitterカード / JSON-LD構造化データ、自前 `sitemap.xml`、`robots.txt` を出力。日英の対訳ページは `hreflang`（`ja`/`en`/`x-default`）で相互リンクし、sitemapにも `xhtml:link` で対訳を明示。
- **アフィリエイト**: 記事下に文脈リンク（楽天トラベル/楽天ブックス/Amazon）。ステマ規制対応のPR表記つき。IDは環境変数で注入（公開リポジトリに直書きしない）。
- **CodeCommitは不使用**: AWS CodeCommitは新規顧客の受付を終了しているため、ソースはGitHub、ビルド/デプロイをCodeBuildで回す現実的なAWSネイティブ構成。
- **OAC + CloudFront Function**: S3は完全非公開。`/path/` → `/path/index.html` の書き換えはCloudFront Functionで行う。

## ディレクトリ

```
blog/
├── site/                 # Astro フロントエンド
│   ├── src/content/buildings/      # 日本語記事Markdown（編集部ルーティンがここに追記）
│   ├── src/content/buildings-en/   # 英語記事Markdown（同上・slugはJPと一致）
│   ├── src/i18n/ui.ts    # UI文言辞書・パス変換・spec整形（多言語の中核）
│   ├── src/lib/content.ts # 記事データの入口（日英を同じ形で返す）
│   ├── src/pages/[...lang]/ # 全ページ。日英を1ファイルで生成（/xxx/ と /en/xxx/）
│   └── src/components, layouts, styles
├── generator/            # 記事写真の自動補完・修復と数値seed（Python・標準ライブラリのみ。記事生成Lambdaは廃止）
│   ├── data/buildings.json   # 建物seed（数値の事実の出典）。*_en に英語の固有名詞
│   ├── data/hero-image-block.json # 自動で付けてはいけない写真・記事
│   └── backfill_images.py / repair_images.py / commons.py
├── analytics/            # アクセス集計Lambda(index.py)・画像チェック(image_health.py / people_check.py)
├── reports/              # 分析部・画像監視部の出力（週次アクセスレポートなど）
├── templates/            # 手動で記事を書くときのテンプレ・ネタ帳・X投稿の補助スクリプト
├── .github/workflows/    # PRのビルド検査・画像の監視
├── infra/
│   ├── 01-hosting.yaml   # S3 + CloudFront + (任意)ACM/独自ドメイン
│   └── 02-pipeline.yaml  # CodeBuild
└── buildspec.yml         # CodeBuildのビルド定義
```

> Claude などで変更するときの約束ごと（日英の同期ルールなど）は [CLAUDE.md](CLAUDE.md) にまとめています。

## ローカル開発

```bash
cd site
npm install
npm run dev      # http://localhost:4321
npm run build    # dist/ を生成
npm run check:links  # 内部リンク切れの検査
```

記事を足すときは `templates/README.md` の手順（テンプレから日英2ファイル）に従う。

## デプロイ手順（初回）

### 1. 配信インフラ（独自ドメインを使うなら us-east-1 で）
```bash
aws cloudformation deploy --template-file infra/01-hosting.yaml \
  --stack-name tbb-hosting --region us-east-1 \
  --parameter-overrides DomainName=towers.example.com HostedZoneId=ZXXXX \
  --capabilities CAPABILITY_IAM
# DomainName/HostedZoneId を省くと CloudFront既定ドメイン(HTTP→HTTPS)で起動
```
出力の `SiteBucketName` / `DistributionId` を控える。

### 2. CI/CD スタック
```bash
aws cloudformation deploy --template-file infra/02-pipeline.yaml \
  --stack-name tbb-pipeline \
  --parameter-overrides \
    SiteBucketName=<手順1の出力> DistributionId=<手順1の出力> \
    SiteUrl=https://builtjapan.com \
    GitHubOwner=nino0708 GitHubRepo=blog GitHubBranch=main \
  --capabilities CAPABILITY_IAM
```

### 3. CodeBuildのGitHub連携（1回だけ）
CodeBuildのGitHub webhonkにはアカウント単位の認証が必要:
```bash
aws codebuild import-source-credentials --server-type GITHUB \
  --auth-type PERSONAL_ACCESS_TOKEN --token ghp_...
```

これで「GitHubに記事が push される→CodeBuildがビルド→S3/CloudFrontへ反映」が回る。

## 運用

- **記事を増やす**: ネタ帳（`templates/article-ideas.json`）から選び、`templates/README.md` の手順で日英を書く。毎朝は編集部ルーティンが5本ずつ追加する。
- **事実確認**: `verified:false` の記事は「未検証」バッジ表示。出典で裏取りしたら記事front matterを `true` に。

## 注意・免責

- 実在の建物・**マンション**を扱うため、居住者の個人情報・内部セキュリティ情報・相場/投資助言は扱わない方針（`about` と footer に明記）。
- AIが書いた記事は下書き。公開前提なら `verified` 運用で人の確認を挟むこと。

## コスト感（趣味運用・目安）

S3/CloudFrontは低トラフィックなら月数十円〜。CodeBuildも月数ビルドなら無料枠内に収まりやすい。
