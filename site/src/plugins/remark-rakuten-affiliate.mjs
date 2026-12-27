// 記事本文(Markdown)中の楽天トラベルへの生リンクを、成果が発生するアフィリリンクに張り替える。
//
// 背景: 各記事の「○○周辺のホテルをお探しなら[楽天トラベル](https://travel.rakuten.co.jp/)」は
// アフィリラップされておらず、クリックされても成果ゼロ＝PRとして機能していなかった。さらに
// 飛び先が楽天トラベルのトップで、宿一覧が出ない。
//
// 対策: 本文リンクを (1)確実に宿が並ぶURLへ向け (2)affiliate.ts と同じ転送形式で
// アフィリIDでラップする。IDはビルド時 env(PUBLIC_RAKUTEN_AFFILIATE_ID)から取得し、リポジトリには
// 埋め込まない。ID未設定なら素のURL(成果なし)にフォールバックする。
// 地域の決まっていないリンク(トップ)と、404になるリンク(/area/... と旧 /yado/tokyo/ikebukuro.html)を、
// その記事の地域の宿一覧(lib/hotel-area.ts。記事下のリンクと同じ)に向ける。ほかのURLは保持する。
//
// このファイルは astro.config.mjs から読まれる。.ts を import しているので、Astro は設定を Vite 経由で読み込む。
// hotel-area.ts を変えたとき、本文リンクに反映するには dev サーバーの再起動が要る。
import fs from 'node:fs';
import { resolveHotelArea } from '../lib/hotel-area';

const RAKUTEN_AFFILIATE_ID = process.env.PUBLIC_RAKUTEN_AFFILIATE_ID ?? '';

// affiliate.ts の wrapRakuten と同一のリンク転送形式。
function wrapRakuten(targetUrl) {
  if (!RAKUTEN_AFFILIATE_ID) return targetUrl;
  const enc = encodeURIComponent(targetUrl);
  return `https://hb.afl.rakuten.co.jp/hgc/${RAKUTEN_AFFILIATE_ID}/?pc=${enc}&m=${enc}`;
}

// 記事の地域の宿一覧。英語記事の area は英語表記なので、日英とも日本語版の front matter から引く。
function hotelUrl(file) {
  const p = (file.path ?? file.history?.[0] ?? '').replaceAll('\\', '/');
  const ja = p.replace(/(\/content\/[^/]+)-en\//, '$1/');
  const source = fs.existsSync(ja) ? fs.readFileSync(ja, 'utf8') : '';
  const frontmatter = source.match(/^---\r?\n([\s\S]*?)\r?\n---/)?.[1] ?? '';
  const field = (key) =>
    frontmatter.match(new RegExp(`^${key}:[ \\t]*(.*)$`, 'm'))?.[1].trim().replace(/^(["'])(.*)\1$/, '$2');
  return resolveHotelArea(field('area'), field('address')).url;
}

// 地域の宿一覧に差し替えるURL(トップ・404になるURL)か。
// 英語トップ(/en/。海外向けサイトへ転送される)と、それ以外の宿一覧や特集ページは記事が選んだ行き先なので保持する。
function needsAreaPage(url) {
  try {
    const { pathname } = new URL(url, 'https://travel.rakuten.co.jp');
    return /^\/(area\/.*|yado\/tokyo\/ikebukuro\.html)?$/.test(pathname);
  } catch (_) {
    return true;
  }
}

// travel.rakuten.co.jp を指すリンクか(スキーム有無・www有無を許容)。
const isRakutenTravel = (url) =>
  typeof url === 'string' && /^(?:https?:)?\/\/(?:www\.)?travel\.rakuten\.co\.jp\b/i.test(url);

function walk(node, visit) {
  if (!node || typeof node !== 'object') return;
  visit(node);
  if (Array.isArray(node.children)) {
    for (const child of node.children) walk(child, visit);
  }
}

export default function remarkRakutenAffiliate() {
  return (tree, file) => {
    walk(tree, (node) => {
      if (node.type !== 'link' || !isRakutenTravel(node.url)) return;
      node.url = wrapRakuten(needsAreaPage(node.url) ? hotelUrl(file) : node.url);
      // mdast→hast へ渡す属性。広告リンクなので nofollow sponsored、別タブで開く。
      node.data = node.data || {};
      node.data.hProperties = {
        ...(node.data.hProperties || {}),
        rel: 'nofollow sponsored noopener',
        target: '_blank',
      };
    });
  };
}
