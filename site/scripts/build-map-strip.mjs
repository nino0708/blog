// トップの地図の帯に敷く街路図(public/map-minato.svg)を作る。範囲や縮尺を変えたいときだけ手で実行する。
//   node scripts/build-map-strip.mjs
// 出典: 国土地理院ベクトルタイル「道路中心線」。範囲の値は src/components/MapStrip.astro と揃えること。
import { writeFileSync } from 'node:fs';

const LAT = 35.6655, LNG = 139.752, ZOOM = 14, W = 720, H = 220; // 中心・縮尺・大きさ(px)
const Z = 16; // 道路中心線はズーム16だけで配信されている
const project = (lat, lng, z) => {
  const world = 256 * 2 ** z;
  const s = Math.sin((lat * Math.PI) / 180);
  return [((lng + 180) / 360) * world, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * world];
};
const [cx, cy] = project(LAT, LNG, ZOOM);
const k = 2 ** (Z - ZOOM);
const t = (v) => Math.floor((v * k) / 256);
const major = [], minor = [];
for (let y = t(cy - H / 2); y <= t(cy + H / 2); y++) {
  for (let x = t(cx - W / 2); x <= t(cx + W / 2); x++) {
    const res = await fetch(`https://cyberjapandata.gsi.go.jp/xyz/experimental_rdcl/${Z}/${x}/${y}.geojson`);
    if (res.status === 404) continue; // 海など道路の無いタイル
    if (!res.ok) throw new Error(`${res.status} ${x}/${y}`);
    for (const f of (await res.json()).features) {
      const lines = f.geometry.type === 'LineString' ? [f.geometry.coordinates] : f.geometry.coordinates;
      for (const line of lines) {
        const pts = line.map(([lng, lat]) => {
          const [px, py] = project(lat, lng, ZOOM);
          return [Math.round((px - cx + W / 2) * 2) / 2, Math.round((py - cy + H / 2) * 2) / 2];
        }).filter((p, i, a) => i === 0 || p[0] !== a[i - 1][0] || p[1] !== a[i - 1][1]);
        if (pts.length < 2) continue;
        const wide = /13m-19\.5m|19\.5m以上/.test(f.properties.rnkWidth ?? '') || f.properties.motorway === 1 || /高速|国道/.test(f.properties.rdCtg ?? '');
        (wide ? major : minor).push('M' + pts.map((p) => p.join(' ')).join('L'));
      }
    }
  }
}
if (!minor.length) throw new Error('道路が1本も取れませんでした');
writeFileSync(new URL('../public/map-minato.svg', import.meta.url),
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" fill="none" stroke-linejoin="round"><path stroke="#6d7178" stroke-width=".7" d="${minor.join('')}"/><path stroke="#a4a8ae" stroke-width="1.7" d="${major.join('')}"/></svg>\n`);
console.log(`minor ${minor.length} / major ${major.length}`);
