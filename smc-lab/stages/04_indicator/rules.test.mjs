// Rule checks on hand-made 5m candles. Run: PINETS_HOME=<dir with pinets> node --test rules.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { run as play } from './parity_export.mjs';

// the tests are written for the lesson pattern, whatever the default is
const run = (bars, inputs = {}) => play(bars, { 'النموذج | Pattern': 'Sweep + Shift + OB', 'الوقف | Stop': 'Zone', ...inputs });

const T0 = Date.UTC(2024, 8, 10, 14, 0); // Tuesday 10:00 New York
const bar = (o, h, l, c) => [o, h, l, c];
const flat = n => Array.from({ length: n }, () => bar(100, 100.5, 99.5, 100));
const stamp = (rows, t0 = T0) => rows.map((r, i) => [t0 + i * 300000, ...r]);
const events = async (rows, t0) => (await run(stamp(rows, t0))).events;
const of = (ev, e, kind) => ev.filter(x => x.e === e && (!kind || x.kind === kind));
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, `${a} != ${b}`);

// swing low 98, then swing high 103, both confirmed
const structure = () => [
  ...flat(20), bar(100, 100.4, 98, 100), ...flat(6),
  bar(100, 103, 99.8, 100), ...flat(6),
];
const SWEEP = bar(99.5, 99.6, 97.5, 99);       // down candle, wick under 98, closes back
const impulse = [
  bar(99, 100, 98.9, 99.9),
  bar(99.9, 102, 99.8, 101.9),
  bar(101.9, 102.8, 101, 102.5),                // leaves the gap 100..101
  bar(102.5, 103.8, 102.4, 103.5),              // closes over 103
];
const AFTER = bar(103.5, 103.9, 102.8, 103.2);  // zones are born on this bar
const setup = (sweep = SWEEP) => [...structure(), sweep, ...impulse, AFTER];
const at = rows => T0 + (rows.length - 1) * 300000;

test('sweep: wick under the swing low with a close back marks the zone', async () => {
  const swept = of(await events(setup()), 'zone', 'OB').at(-1);
  assert.equal(swept.sweep & 1, 1);
  const closedUnder = of(await events(setup(bar(98.5, 98.6, 97.5, 97.8))), 'zone', 'OB').at(-1);
  assert.equal(closedUnder.sweep & 1, 0);
});

test('shift: only a close breaks the pivot, a wick does not', async () => {
  const wick = [...structure(), bar(100, 103.6, 99.8, 102), ...flat(2)];
  assert.equal(of(await events(wick), 'break').filter(b => b.dir === 1).length, 0);
  const rows = setup();
  const up = of(await events(rows), 'break').filter(b => b.dir === 1);
  assert.equal(up.length, 1);
  near(up[0].pivot, 103);
  assert.equal(up[0].time, at(rows) - 300000);
});

test('OB: the last down candle at or before the leg origin, wicks included', async () => {
  const rows = setup();
  const ob = of(await events(rows), 'zone', 'OB').at(-1);
  assert.deepEqual([ob.dir, ob.top, ob.bottom, ob.time], [1, 99.6, 97.5, at(rows)]);
});

test('gap: the largest gap in the leg becomes the FVG zone', async () => {
  const g = of(await events(setup()), 'zone', 'FVG').at(-1);
  assert.deepEqual([g.dir, g.top, g.bottom], [1, 101, 100]);
});

const touch = bar(100, 100.2, 98.4, 99.9);      // low under OB mid 98.55, closes above 99.6
test('REJ: touch of the middle with a close outside signals, stop under the block', async () => {
  const s = of(await events([...setup(), touch]), 'signal', 'OB');
  assert.equal(s.length, 1);
  assert.ok(s[0].stop_zone < 97.5 && s[0].stop_zone > 97.2, String(s[0].stop_zone));
});

test('REJ: a close inside the zone switches it off for good', async () => {
  const inside = bar(100, 100.2, 99, 99.2);
  assert.equal(of(await events([...setup(), inside, touch]), 'signal', 'OB').length, 0);
});

const THROUGH = bar(99, 99.1, 96.5, 97);        // closes under 97.5 and under 100
test('flip: a close under the block turns it into a bearish breaker', async () => {
  const bb = of(await events([...setup(), THROUGH]), 'zone', 'BB');
  assert.equal(bb.length, 1);
  assert.deepEqual([bb[0].dir, bb[0].top, bb[0].bottom], [-1, 99.6, 97.5]);
});

test('LIQ on a breaker: the lowest low since the flip bar', async () => {
  const oldWick = bar(103, 103.2, 90, 102);     // deeper than anything after the flip, but before it
  const rows = [...setup(), oldWick, THROUGH, bar(97, 97.2, 95, 96), bar(96, 98.8, 95.8, 96.5)];
  const s = of(await events(rows), 'signal', 'BB').at(-1);
  near(s.liq, 95);
});

test('LIQ on an inverted gap: the parent leg origin', async () => {
  const rows = [...setup(), THROUGH, bar(97, 97.2, 95, 96), bar(96, 100.6, 95.8, 96.5)];
  const s = of(await events(rows), 'signal', 'IFVG').at(-1);
  near(s.liq, 97.5);
});

test('OPP: after a previous-day sweep the target is the previous-day high, else none', async () => {
  // day 1 has high 106 and low 98, then 17:00 New York starts day 2
  const day1 = [...flat(10), bar(100, 106, 98, 100), ...flat(13)];
  const t0 = Date.UTC(2024, 8, 9, 21, 0) - day1.length * 300000; // Monday 17:00 New York
  const rows = [...day1, ...setup(), touch];
  const s = of(await events(rows, t0), 'signal', 'OB').at(-1);
  near(s.opp, 106);
  const none = of(await events([...setup(), touch]), 'signal', 'OB').at(-1);
  assert.equal(none.opp, null);
});

const BOS = { 'النموذج | Pattern': 'Continuation OB (BOS)' };
const WITH_STATS = { ...BOS, 'سطر الإحصاء | Statistics line': true };
const stats = async rows => (await run(stamp(rows), WITH_STATS)).ctx.plots.__tables__.data[0].value[0].cells[5][0].text;
test('trade: stop and target inside one bar count as the stop', async () => {
  assert.match(await stats([...setup(), touch, bar(99.9, 110, 96, 100)]), /-1\.00R/);
  assert.match(await stats([...setup(), touch, bar(99.9, 110, 99.8, 100)]), /2\.00R/);
});

// entry is the open (99.9) of the first bar after the signal; neither stop nor 2R is reached below
const held = n => [...setup(), touch, bar(99.9, 100.6, 99.8, 100.5), ...Array(n).fill(bar(100.5, 100.6, 99.8, 100.5))];
test('max hold: closes at the close of the last bar inside 2 hours', async () => {
  assert.doesNotMatch(await stats(held(22)), /R/);                              // 23 bars: still open
  const rows = [...held(22), bar(100.5, 101.2, 100.4, 101.1), bar(101.1, 103, 101, 102.9)];
  assert.match(await stats(rows), /0\.49R/);                                    // (101.1 - 99.9) / risk
});

test('max hold: a data gap over the limit closes at the first price after it, a weekend at the last close before it', async () => {
  const result = async hours => {
    const rows = stamp([...held(5), bar(103, 103.2, 102.8, 103)]);
    rows.at(-1)[0] += hours * 3600000;
    return (await run(rows, WITH_STATS)).ctx.plots.__tables__.data[0].value[0].cells[5][0].text;
  };
  assert.match(await result(3), /1\.2\dR/);                                     // (103 - 99.9) / risk
  assert.match(await result(5 * 24), /0\.24R/);                                 // (100.5 - 99.9) / risk
});

test('breaks on 700 random bars equal a plain re-count of the rule', async () => {
  let seed = 7, px = 2000;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647 - 0.5;
  const bars = Array.from({ length: 700 }, (_, i) => {
    const o = px, c = px = o + rnd() * 3;
    return [Date.UTC(2024, 0, 2) + i * 300000, o, Math.max(o, c) + Math.abs(rnd()), Math.min(o, c) - Math.abs(rnd()), c];
  });
  const want = [];
  let hi, lo, dir = 0;
  bars.forEach((bar, t) => {
    const p = t - 5;
    if (p >= 5) {
      const beats = (k, s, later) => bars.slice(later ? p + 1 : p - 5, later ? t + 1 : p).every(b => (later ? s * b[k] <= s * bars[p][k] : s * b[k] < s * bars[p][k]));
      if (beats(2, 1, false) && beats(2, 1, true)) hi = { px: bars[p][2] };
      if (beats(3, -1, false) && beats(3, -1, true)) lo = { px: bars[p][3] };
    }
    const up = hi && !hi.broken && bar[4] > hi.px, dn = !up && lo && !lo.broken && bar[4] < lo.px;
    if (up || dn) {
      const d = up ? 1 : -1, q = up ? hi : lo;
      q.broken = true;
      want.push(`${bar[0]} ${dir === -d ? 'MSS' : 'BOS'} ${d} ${q.px.toFixed(3)}`);
      dir = d;
    }
  });
  const { events } = await run(bars);
  const got = events.filter(e => e.e === 'break').map(e => `${e.time} ${e.type} ${e.dir} ${e.pivot.toFixed(3)}`);
  assert.ok(want.length > 20);
  assert.deepEqual(got, want);
});

// ───── what is on the chart ─────
const SPREAD = 'السبريد (بوحدة السعر) | Spread (price units)';
const draw = async (rows, inputs = BOS) => {
  const { ctx } = await run(stamp(rows), inputs);
  const live = k => (ctx.plots[k]?.data[0].value ?? []).filter(x => x && !x._deleted);
  const labels = live('__labels__');
  return { labels, arrows: labels.filter(l => /arrow/.test(l.style)), texts: labels.map(l => l.text).filter(Boolean), tables: live('__tables__'), lines: live('__lines__') };
};
const SIGNAL = setup().length;                  // index of the touch bar
const quiet = bar(100.5, 100.6, 99.8, 100.5);

test('arrow: none while waiting, one under the signal candle, never a second', async () => {
  assert.equal((await draw(setup())).arrows.length, 0);
  const { arrows } = await draw([...setup(), touch]);
  assert.deepEqual(arrows.map(a => [a.x, a.yloc, a.style]), [[SIGNAL, 'bl', 'style_arrowup']]);
  const later = await draw([...setup(), touch, quiet, touch, quiet, touch, quiet]);
  assert.equal(later.arrows.length, 1);
});

test('arrow: none when the spread gate already fails at the signal close', async () => {
  assert.equal((await draw([...setup(), touch], { ...BOS, [SPREAD]: 2 })).arrows.length, 0);
});

test('chart text: names only, the numbers sit in tooltips', async () => {
  const { texts, arrows, labels } = await draw([...setup(), touch, bar(99.9, 110, 99.8, 100.5)]);
  for (const t of texts) assert.match(t, /^(SWP|M\/SHIFT|BOS|OB|FVG|BB|iFVG|ENTRY|SL|TP)$/);
  assert.match(arrows[0].tooltip, /99\.9[\s\S]*2\.00R/);
  assert.ok(labels.find(l => l.text === 'ENTRY').tooltip.includes('99.9'));
});

test('default view: no table and no previous-day lines', async () => {
  const d = await draw([...setup(), touch, quiet]);
  assert.equal(d.tables.length, 0);
  assert.ok(!d.texts.some(t => t.startsWith('PD')));
});

test('zone name: right of the box, clear of every candle', async () => {
  const rows = setup();
  const ob = (await draw(rows)).labels.find(l => l.text === 'OB');
  assert.ok(ob && ob.x >= rows.length, JSON.stringify(ob));
});

test('structure line: no name because of crowding means no line either', async () => {
  assert.ok((await draw(setup())).texts.includes('BOS'));
  const rows = setup();
  rows[33] = bar(100, 103.4, 99.8, 100);        // a wick through the space over the broken level
  const d = await draw(rows);
  assert.ok(!d.texts.includes('BOS'), d.texts.join());
  assert.ok(!d.lines.some(l => l.y1 === 103 && l.y2 === 103), 'a line without its name is not drawn');
});

test('trade names: SL and TP give way to ENTRY when too close', async () => {
  const { texts } = await draw([...setup(), touch, bar(97.8, 98, 97.7, 97.9)]);
  assert.ok(texts.includes('ENTRY') && !texts.includes('SL') && !texts.includes('TP'), texts.join());
});

test('trade names: a finished trade loses a name when a candle reaches it', async () => {
  const done = [...setup(), touch, bar(99.9, 110, 99.8, 105)];     // target hit, price well above entry
  assert.ok((await draw([...done, bar(105, 105.2, 104.6, 105)])).texts.includes('ENTRY'));
  const back = (await draw([...done, bar(105, 105.2, 99.7, 100.2)])).texts;
  assert.ok(!back.includes('ENTRY'), back.join());
});

test('trade boxes: the zone box stops where the trade starts, so colours never stack', async () => {
  const { ctx } = await run(stamp([...setup(), touch, quiet, quiet, quiet]), BOS);
  const boxes = ctx.plots.__boxes__.data[0].value.filter(b => !b._deleted);
  const [zone, win, loss] = boxes;
  assert.equal(boxes.length, 3);
  assert.ok(zone.right <= win.left && zone.right <= loss.left, `${zone.right} > ${loss.left}`);
});

test('lines shorter than 4 bars are not drawn', async () => {
  const at98 = (await draw(setup())).lines.filter(l => l.y1 === 98);
  assert.equal(at98.length, 1);                  // 14-bar sweep line: drawn
  const rows = setup();
  rows[33] = bar(100, 100.4, 97.8, 100);         // last bar of the trading day makes its low
  const { ctx } = await run(stamp(rows, Date.UTC(2024, 8, 10, 18, 10)), BOS); // bar 34 opens the next day
  const lines = ctx.plots.__lines__.data[0].value.filter(l => !l._deleted);
  assert.ok(!lines.some(l => l.y1 === 97.8), 'the 1-bar line to the previous day low');
  assert.ok(!ctx.plots.__labels__.data[0].value.some(l => !l._deleted && l.text === 'SWP'));
});

test('finished trade: faded grey under a new idea, never mixed with its fill', async () => {
  const up = r => r.map(v => v + 6);
  const rows = [...setup(), touch, bar(99.9, 110, 99.8, 105), ...flat(8).map(up), ...setup().map(up)];
  const { ctx } = await run(stamp(rows), BOS);
  const boxes = ctx.plots.__boxes__.data[0].value.filter(b => !b._deleted);
  const fresh = boxes.at(-1), old = boxes.slice(0, -1);
  assert.equal(old.length, 3, 'finished zone, profit and loss boxes plus one new zone');
  assert.equal(new Set(old.map(b => b.bgcolor)).size, 1, old.map(b => b.bgcolor).join());
  for (const b of old)
    assert.ok(b.right <= fresh.left || Math.min(b.top, fresh.top) <= Math.max(b.bottom, fresh.bottom), JSON.stringify([b.top, b.bottom, fresh.top, fresh.bottom]));
});

// ───── owner gates: stop at least 10x the spread, no entry near big news ─────
const fill = bar(99.9, 100.6, 99.8, 100.5);
// what the trader is told: arrow, live alert, alertcondition, and whether the trade survives the fill bar
const told = async (inputs = {}, t0 = T0, gapMin = 0) => {
  const rows = stamp([...setup(), touch, fill], t0);
  rows.at(-1)[0] += gapMin * 60000;
  const { ctx, events } = await run(rows, { ...BOS, ...inputs });
  const live = ctx.plots.__labels__.data[0].value.filter(l => !l._deleted);
  return {
    arrow: live.some(l => /arrow/.test(l.style)),
    alert: ctx.alerts.some(a => a.type !== 'alertcondition' && a.message.startsWith('SMC Path')),
    condition: ctx.alerts.some(a => a.type === 'alertcondition'),
    trade: live.some(l => l.text === 'ENTRY'),
    raw: events.filter(e => e.e === 'signal' && e.kind === 'OB'),
  };
};
const ALL = { arrow: true, alert: true, condition: true, trade: true };
const NONE = { arrow: false, alert: false, condition: false, trade: false };
const seen = ({ raw, ...t }) => t;

test('min stop: exactly 10x the spread passes, just under does not', async () => {
  const stop = (await told()).raw[0].stop_zone;
  const edge = (99.9 - stop) / 9;              // risk = close + spread - stop = 10 x spread
  assert.deepEqual(seen(await told({ [SPREAD]: edge })), ALL);
  assert.deepEqual(seen(await told({ [SPREAD]: edge + 1e-6 })), NONE);
  assert.deepEqual(seen(await told({ [SPREAD]: edge + 1e-6, 'أقل وقف كمضاعف للسبريد | Min stop (x spread)': 9 })), ALL);
});

const NEWS = 'مواعيد الأخبار بتوقيت نيويورك | News times (New York)';
const AVOID = 'تجنّب الأخبار الكبيرة | Avoid big news';
const CLOSE = T0 + (SIGNAL + 1) * 300000;       // close of the signal bar
const ny = ms => new Date(ms - 4 * 3600000).toISOString().slice(0, 16).replace('T', ' '); // September: UTC-4
const release = min => ny(CLOSE + min * 60000); // minutes from the signal close to the release

test('news: nothing from 2 hours before to 2 hours after, edges included', async () => {
  for (const [min, want] of [[119, NONE], [120, NONE], [121, ALL], [-120, NONE], [-121, ALL]])
    assert.deepEqual(seen(await told({ [NEWS]: release(min) })), want, `release ${min} min after the signal close`);
});

test('news: the raw signal export ignores the filter', async () => {
  assert.equal((await told({ [NEWS]: release(0) })).raw.length, 1);
});

test('news: a fill bar that opens inside the window is refused', async () => {
  const t = await told({ [NEWS]: release(150) }, T0, 60);
  assert.deepEqual([t.alert, t.trade, t.arrow], [true, false, false]);
});

test('news: filter off', async () => {
  assert.deepEqual(seen(await told({ [NEWS]: release(0), [AVOID]: false })), ALL);
});

test('news: malformed entries are skipped, the good one still counts', async () => {
  const junk = 'soon\n2024-13-99 99:99,2024-09,,10/09/2024 13:00';
  assert.deepEqual(seen(await told({ [NEWS]: junk })), ALL);
  assert.deepEqual(seen(await told({ [NEWS]: `${junk}\n ${release(0)} \n` })), NONE);
});

test('news: the prefilled list blocks real 2026 releases in New York time, an empty list blocks nothing', async () => {
  const at = utc => utc - (SIGNAL + 1) * 300000;                  // t0 that puts the signal close at utc
  const fed = Date.UTC(2026, 8, 16, 18, 0), winter = Date.UTC(2026, 0, 28, 19, 0);
  assert.deepEqual(seen(await told({}, at(fed))), NONE);
  assert.deepEqual(seen(await told({ [NEWS]: ' ' }, at(fed))), ALL);
  assert.deepEqual(seen(await told({}, at(winter - 120 * 60000))), NONE);
  assert.deepEqual(seen(await told({}, at(winter - 121 * 60000))), ALL);
  assert.deepEqual(seen(await told({}, at(Date.UTC(2027, 3, 2, 12, 30)))), NONE); // 2027 jobs report, 08:30 New York
});
