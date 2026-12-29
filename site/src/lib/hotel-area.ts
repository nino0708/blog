// 記事の地域 → 楽天トラベルの宿一覧ページ。記事下の関連リンクと本文リンク(remark-rakuten-affiliate)が共通で使う。
//
// - 判定には必ず日本語版の area / address を渡す(英語版の表記では引けない。日英で行き先もそろう)。
// - path はすべて実在とページ名を確かめたもの(2026-12-27)。足すときは 200 で返ることと title の地域名を確かめる。
// - 市区が表に無ければ都道府県の一覧へ。複数の都道府県にまたがる橋・路線や、地域が決まらない記事は
//   どこか1か所に決めつけず、全国の一覧(都道府県を選ぶページ)へ向ける。
import type { Lang } from '../i18n/ui';
import { areaLabel, resolveAreas } from './area';

export interface HotelArea {
  url: string;
  /** ホテルリンクの表示に使う地名。全国は null */
  name: Record<Lang, string> | null;
  /** 書籍リンクの検索語と文言に使う地名(都市か都道府県の粒度) */
  region: Record<Lang, string>;
}

const BASE = 'https://travel.rakuten.co.jp/yado/';

const place = (path: string, ja: string, en: string, regionJa = ja, regionEn = en): HotelArea => ({
  url: `${BASE}${path}`,
  name: { ja, en },
  region: { ja: regionJa, en: regionEn },
});

const NATIONWIDE: HotelArea = { url: `${BASE}japan.html`, name: null, region: { ja: '日本', en: 'Japanese' } };

const tokyo = (path: string, ja: string, en: string) => place(`tokyo/${path}`, ja, en, '東京', 'Tokyo');
const TOKYO_23 = tokyo('tokyo.html', '東京', 'Tokyo');
const TOKYO_PREF = tokyo('', '東京都', 'Tokyo');
const TAMA = tokyo('nishi.html', '立川・八王子・吉祥寺', 'Tachikawa, Hachioji & Kichijoji');
const UENO_ASAKUSA = 'I.html';
const NAMBA = place('osaka/D.html', 'なんば・天王寺', 'Namba & Tennoji', '大阪', 'Osaka');
const SAITAMA = place('saitama/saitama.html', '大宮・浦和・川口', 'Omiya, Urawa & Kawaguchi', '埼玉', 'Saitama');
const SENNAN = place('osaka/nanbu.html', '堺・関空・泉佐野', 'the Sakai & Kansai Airport area', '大阪', 'Osaka');

/** 都道府県ごとの「市区 → 一覧ページ」。長い名前から当てるので、市と区を並べて書いてよい。 */
const PLACES: Record<string, Record<string, HotelArea>> = {
  '東京都': {
    '豊島区': tokyo('G.html', '池袋', 'Ikebukuro'),
    '新宿区': tokyo('F.html', '新宿', 'Shinjuku'),
    '渋谷区': tokyo('D.html', '渋谷', 'Shibuya'),
    '台東区': tokyo(UENO_ASAKUSA, '浅草・上野', 'Asakusa / Ueno'),
    '品川区': tokyo('E.html', '品川', 'Shinagawa'),
    '墨田区': tokyo(UENO_ASAKUSA, '浅草・錦糸町', 'Asakusa / Kinshicho'),
    ...Object.fromEntries(
      ['千代田区', '中央区', '港区', '文京区', '江東区', '目黒区', '大田区', '世田谷区', '中野区', '杉並区',
        '北区', '荒川区', '板橋区', '練馬区', '足立区', '葛飾区', '江戸川区'].map((ward) => [ward, TOKYO_23]),
    ),
    ...Object.fromEntries(['立川市', '八王子市', '町田市', '府中市', '武蔵野市'].map((city) => [city, TAMA])),
    ...Object.fromEntries(['調布市', '三鷹市', '西東京市', '多摩市'].map((city) => [city, TOKYO_PREF])),
  },
  '大阪府': {
    '大阪市': place('osaka/shi.html', '大阪市', 'Osaka City', '大阪', 'Osaka'),
    '大阪市北区': place('osaka/B.html', '大阪駅・梅田', 'the Umeda & Osaka Station area', '大阪', 'Osaka'),
    '大阪市浪速区': NAMBA,
    '大阪市天王寺区': NAMBA,
    '大阪市阿倍野区': NAMBA,
    '堺市': SENNAN,
    '泉佐野市': SENNAN,
  },
  '神奈川県': {
    '横浜市': place('kanagawa/yokohama.html', '横浜', 'Yokohama'),
    '川崎市': place('kanagawa/kawasaki.html', '川崎', 'Kawasaki'),
  },
  '愛知県': {
    '名古屋市': place('aichi/nagoyashi.html', '名古屋', 'Nagoya'),
    '名古屋市中村区': place('aichi/A.html', '名古屋駅・伏見', 'the Nagoya Station & Fushimi area', '名古屋', 'Nagoya'),
    '名古屋市中区': place('aichi/B.html', '栄・錦', 'Sakae & Nishiki', '名古屋', 'Nagoya'),
    '常滑市': place('aichi/chita.html', 'セントレア・知多', 'the Centrair & Chita area', '愛知', 'Aichi'),
    '豊田市': place('aichi/mikawa.html', '豊田・岡崎', 'Toyota & Okazaki', '愛知', 'Aichi'),
  },
  '北海道': {
    '札幌市': place('hokkaido/sapporo.html', '札幌', 'Sapporo'),
  },
  '宮城県': {
    '仙台市': place('miyagi/sendai.html', '仙台', 'Sendai'),
  },
  // 楽天には「福岡市」だけの一覧が無く、博多側と天神側に分かれている。ほかの区は県の一覧へ。
  '福岡県': {
    '福岡市博多区': place('fukuoka/fukuoka.html', '博多', 'Hakata', '福岡', 'Fukuoka'),
    '福岡市中央区': place('fukuoka/seibu.html', '天神・中洲', 'Tenjin & Nakasu', '福岡', 'Fukuoka'),
    '北九州市': place('fukuoka/kitakyusyu.html', '北九州', 'Kitakyushu'),
  },
  '兵庫県': {
    '神戸市': place('hyogo/kobe.html', '神戸', 'Kobe'),
    '淡路市': place('hyogo/awaji.html', '淡路島', 'Awaji Island', '兵庫', 'Hyogo'),
  },
  '広島県': {
    '広島市': place('hiroshima/hiroshima.html', '広島', 'Hiroshima'),
    '尾道市': place('hiroshima/fukuyama.html', '福山・尾道・しまなみ海道', 'Fukuyama, Onomichi & the Shimanami Kaido', '広島', 'Hiroshima'),
  },
  '京都府': {
    '京都市': place('kyoto/shi.html', '京都', 'Kyoto'),
  },
  '埼玉県': {
    'さいたま市': SAITAMA,
    '川口市': SAITAMA,
    '所沢市': place('saitama/tokorozawa.html', '所沢', 'Tokorozawa', '埼玉', 'Saitama'),
  },
  '千葉県': {
    '千葉市': place('chiba/chiba.html', '千葉', 'Chiba'),
    '千葉市美浜区': place('chiba/keiyo.html', '幕張・舞浜', 'Makuhari & Maihama', '千葉', 'Chiba'),
    '成田市': place('chiba/narita.html', '成田空港', 'the Narita Airport area', '千葉', 'Chiba'),
  },
  '新潟県': {
    '新潟市': place('niigata/niigata.html', '新潟', 'Niigata'),
  },
  '沖縄県': {
    '那覇市': place('okinawa/nahashi.html', '那覇', 'Naha', '沖縄', 'Okinawa'),
    '宜野湾市': place('okinawa/chubu.html', '宜野湾・北谷', 'Ginowan & Chatan', '沖縄', 'Okinawa'),
  },
};

/** 都道府県の一覧ページ(/yado/<slug>/) */
const PREF_SLUG: Record<string, string> = {
  '北海道': 'hokkaido', '青森県': 'aomori', '岩手県': 'iwate', '宮城県': 'miyagi', '秋田県': 'akita',
  '山形県': 'yamagata', '福島県': 'fukushima', '茨城県': 'ibaraki', '栃木県': 'tochigi', '群馬県': 'gunma',
  '埼玉県': 'saitama', '千葉県': 'chiba', '神奈川県': 'kanagawa', '新潟県': 'niigata', '富山県': 'toyama',
  '石川県': 'ishikawa', '福井県': 'fukui', '山梨県': 'yamanashi', '長野県': 'nagano', '岐阜県': 'gifu',
  '静岡県': 'shizuoka', '愛知県': 'aichi', '三重県': 'mie', '滋賀県': 'shiga', '京都府': 'kyoto',
  '大阪府': 'osaka', '兵庫県': 'hyogo', '奈良県': 'nara', '和歌山県': 'wakayama', '鳥取県': 'tottori',
  '島根県': 'shimane', '岡山県': 'okayama', '広島県': 'hiroshima', '山口県': 'yamaguchi', '徳島県': 'tokushima',
  '香川県': 'kagawa', '愛媛県': 'ehime', '高知県': 'kochi', '福岡県': 'fukuoka', '佐賀県': 'saga',
  '長崎県': 'nagasaki', '熊本県': 'kumamoto', '大分県': 'oita', '宮崎県': 'miyazaki', '鹿児島県': 'kagoshima',
  '沖縄県': 'okinawa',
};

function prefPage(pref: string): HotelArea {
  if (pref === '東京都') return TOKYO_23;
  const slug = PREF_SLUG[pref];
  if (!slug) return NATIONWIDE;
  const en = areaLabel(pref, 'en');
  return place(`${slug}/`, pref, pref === '北海道' ? en : `${en} Prefecture`, pref.replace(/[府県]$/, ''), en);
}

/** area の文字だけでは正しく引けないもの。 */
const OVERRIDES: Record<string, HotelArea> = {
  // 「広島」を含むため広島県と読まれてしまう
  '北広島市': prefPage('北海道'),
  // 東京外環道。都心ではなく東京・埼玉・千葉を通る
  '都心から約15km圏の環状道路': NATIONWIDE,
  // 西九州新幹線。武雄温泉は佐賀県
  '武雄温泉〜長崎': NATIONWIDE,
};

const prefsOf = (text: string) => resolveAreas(text).filter((key) => !key.includes('/'));

/** 住所の都道府県。前橋市大手町のように町名が別の地名と重なるので、都道府県名が書いてあればそれだけを見る。 */
function prefsOfAddress(address: string): string[] {
  const named = ['東京都', ...Object.keys(PREF_SLUG)].filter((pref) => address.includes(pref));
  return named.length ? named : prefsOf(address);
}

/** 日本語版の area(と address)から、宿一覧の行き先を決める。 */
export function resolveHotelArea(area = '', address = ''): HotelArea {
  if (OVERRIDES[area]) return OVERRIDES[area];

  let text = area;
  let prefs = prefsOf(area);
  // 「北区」「府中市」「大崎市」のような area は、別の県の地名と読み違えることがある。住所と県が食い違えば住所を採る。
  // 複数県にまたがる area は、住所が片側の県しか書いていないことがあるので照合しない(全国の一覧へ)。
  if (prefs.length <= 1) {
    const byAddress = prefsOfAddress(address);
    if (byAddress.length && !byAddress.includes(prefs[0])) {
      text = address;
      prefs = byAddress;
    }
  }
  if (prefs.length !== 1) return NATIONWIDE;

  const [pref] = prefs;
  const places = PLACES[pref] ?? {};
  const found = new Set<HotelArea>();
  for (const name of Object.keys(places).sort((a, b) => b.length - a.length)) {
    if (!text.includes(name)) continue;
    text = text.split(name).join(' ');
    found.add(places[name]);
  }
  // 同じ都道府県の中で複数の一覧にまたがるなら、都道府県(東京は23区)の一覧にまとめる
  return found.size === 1 ? [...found][0] : prefPage(pref);
}
