## 概要
<!-- 何を、なぜ変えたか。1〜3行で。 -->

## 変更内容
<!-- 変えたファイル・ページ・仕組みを箇条書きで。 -->
-

## 確認
<!-- 実行したものにチェック。site-check（GitHub Actions）が build と check:links を自動で実行します。 -->
- [ ] `cd site && npm run build` が通る
- [ ] `npm run check:links` で壊れた内部リンクが 0 件
- [ ] 画面で確認した（ページを変えた場合: 日本語 `/xxx/` と英語 `/en/xxx/` の両方）

## このリポジトリの約束ごと（CLAUDE.md）
<!-- 関係するものだけ確認。関係なければ「該当なし」のままで構いません。 -->
- [ ] 日本語と英語を同期した（ページ・部品・文言・機能。UI文言は `site/src/i18n/ui.ts` の `ja` と `en` の両方）
- [ ] 数値の事実（竣工年・高さ・階数・座標）を創作していない（`generator/data/buildings.json`・記事の front matter・`site/src/data/buildings-registry.json` の値だけ）
- [ ] 既存ページの URL を変えていない（変えた場合は旧 URL に転送ページを置いた）
- [ ] 記事 Markdown の front matter の形を変えていない（変えた場合は `site/src/content/config.ts` と `templates/building.*.md` も合わせた）
- [ ] 固定ページを足した場合、`site/src/lib/nav.ts` と `site/src/pages/sitemap.xml.ts` の `STATIC_PAGES` にも足した

## マージ前の注意
<!-- 本番に影響する点（ビルド設定・AWS・外部サービス・公開 URL）があれば書く。無ければ「なし」。 -->
