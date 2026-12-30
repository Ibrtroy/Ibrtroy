// Screenshot of what the script draws, placed the way TradingView places it (price scale follows candles only).
// Usage: PINETS_HOME=<dir with pinets> node render.mjs candles.csv "2024-11-05T14:00Z"|barCount out.png [Light|Dark] [desktop|phone] [inputsJson]
import { createRequire } from 'node:module';
import { run, readCsv } from './parity_export.mjs';

const [csv, end, out, theme = 'Light', device = 'desktop', inputs = '{}'] = process.argv.slice(2);
if (!out) throw new Error('usage: node render.mjs candles.csv end out.png [Light|Dark] [desktop|phone] [inputsJson]');
const all = readCsv(csv);
const stop = /^\d+$/.test(end) ? Number(end) : all.findIndex(b => b[0] >= Date.parse(end));
const bars = all.slice(Math.max(0, stop - 3000), stop);
const { ctx } = await run(bars, { 'السبريد (بوحدة السعر) | Spread (price units)': 0.16, ...JSON.parse(inputs), 'Debug export': false, 'الثيم | Theme': theme, symbol: 'XAUUSD' });
const live = k => (ctx.plots[k]?.data[0].value ?? []).filter(x => x && !x._deleted);
const [W, H, scale, axis, dx] = device === 'phone' ? [390, 844, 3, 50, 6] : [1400, 720, 2, 62, 6.5];
const margin = 10, pw = W - axis, first = bars.length - (Math.floor(pw / dx) - margin);
const win = bars.slice(first);
let lo = Math.min(...win.map(b => b[3])), hi = Math.max(...win.map(b => b[2]));
[lo, hi] = [lo - (hi - lo) * 0.1, hi + (hi - lo) * 0.1];
const X = i => (i - first + 0.5) * dx, Y = p => (hi - p) / (hi - lo) * (H - 24);
const dark = theme === 'Dark', ink = dark ? '#b2b5be' : '#555b66', up = '#2962ff', down = dark ? '#8b93a7' : '#1c2030';
const SIZE = { tiny: 9, small: 11.5, normal: 14 };
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');
const line = (x1, y1, x2, y2, c, extra = '') => `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${c}" ${extra}/>`;
const text = (x, y, s, size, fill, anchor = 'start', extra = '') => `<text x="${x}" y="${y}" font-size="${size}" fill="${fill}" text-anchor="${anchor}" ${extra}>${esc(s)}</text>`;

let svg = '';
const step = (hi - lo) / 8, mag = 10 ** Math.floor(Math.log10(step)), nice = [1, 2, 5, 10].map(m => m * mag).find(v => v >= step);
for (let p = Math.ceil(lo / nice) * nice; p < hi; p += nice) svg += line(0, Y(p), pw, Y(p), dark ? '#222738' : '#f0f1f4') + text(pw + 5, Y(p) + 4, p.toFixed(1), 10, ink);
for (let i = 0; i < win.length; i += 24) svg += text(X(first + i), H - 8, new Date(win[i][0]).toISOString().slice(11, 16), 10, ink, 'middle');
win.forEach(([, o, h, l, c], k) => {
  const x = X(first + k), col = c >= o ? up : down;
  svg += line(x, Y(h), x, Y(l), col) + `<rect x="${x - dx * 0.35}" y="${Y(Math.max(o, c))}" width="${dx * 0.7}" height="${Math.max(1, Math.abs(Y(o) - Y(c)))}" fill="${col}"/>`;
});
let draw = '';
for (const b of live('__boxes__')) draw += `<rect x="${X(b.left)}" y="${Y(b.top)}" width="${X(b.right) - X(b.left)}" height="${Y(b.bottom) - Y(b.top)}" fill="${b.bgcolor}" stroke="${b.border_color}"/>`;
for (const l of live('__lines__')) draw += line(X(l.x1), Y(l.y1), X(l.x2), Y(l.y2), l.color, l.style === 'style_dotted' ? 'stroke-dasharray="2 3"' : '');
for (const l of live('__labels__')) {
  const f = SIZE[l.size] ?? 11.5, x = X(l.x), bar = bars[l.x];
  if (/arrow/.test(l.style)) {
    const s = l.style.endsWith('up') ? 1 : -1, y = l.yloc === 'bl' ? Y(bar[3]) + 4 : Y(bar[2]) - 4;
    draw += `<path d="M${x} ${y} l-4 ${6 * s} h2.5 v${5 * s} h3 v${-5 * s} h2.5 z" fill="${l.color}"/>`;
  } else if (l.text) {
    const y = Y(l.y);
    const [tx, ty, anchor] = l.style === 'style_label_left' ? [x + 3, y + f * 0.35, 'start'] : l.style === 'style_label_up' ? [x, y + f + 1, 'middle'] : [x, y - 3, 'middle'];
    draw += text(tx, ty, l.text, f, l.textcolor, anchor);
  }
}
const table = live('__tables__')[0];
const rows = (table?.cells ?? []).map(r => r[0]).filter(c => c?.text);
if (rows.length) {
  const w = 205, x = pw - w - 6;
  draw += `<rect x="${x}" y="6" width="${w}" height="${rows.length * 17 + 10}" fill="${table.bgcolor}" stroke="${table.frame_color}"/>`;
  rows.forEach((c, i) => draw += text(x + w - 8, 23 + i * 17, c.text, SIZE[c.text_size] ?? 11.5, c.text_color, 'start', 'direction="rtl"'));
}
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT ?? createRequire(process.cwd() + '/x.js').resolve('playwright'));
const browser = await chromium.launch(), page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: scale });
await page.setContent(`<body style="margin:0"><svg width="${W}" height="${H}" font-family="Arial, 'DejaVu Sans'" style="display:block;background:${dark ? '#131722' : '#fff'}"><defs><clipPath id="p"><rect width="${pw}" height="${H - 24}"/></clipPath></defs>${svg}<g clip-path="url(#p)">${draw}</g></svg>`);
await page.screenshot({ path: out });
await browser.close();
