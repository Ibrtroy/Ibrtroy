// Runs smc_sniper_path.pine under PineTS and dumps its break / zone / signal events.
// Usage: PINETS_HOME=<dir holding node_modules/pinets> node parity_export.mjs candles.csv events.json [minutes=5] [inputsJson]
// CSV header: time,open,high,low,close  (time = bar open, epoch ms or ISO UTC, bid prices)
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const require = createRequire(join(process.env.PINETS_HOME ?? process.cwd(), 'noop.js'));
const { PineTS, Indicator } = require('pinets');
const SCRIPT = process.env.PINE ?? new URL('./smc_sniper_path.pine', import.meta.url);

export async function run(bars, inputs = {}, minutes = 5) {
  const ms = minutes * 60000;
  const data = bars.map(([openTime, open, high, low, close]) => ({ openTime, closeTime: openTime + ms, open, high, low, close, volume: 1 }));
  const pine = new PineTS(data, inputs.symbol ?? 'CSV', String(minutes));
  pine.setAlertMode('all');
  const { symbol, ...overrides } = inputs;
  // spread 0 by default so exported stops compare exactly with an engine that adds its own spread
  const all = { 'Debug export': true, 'السبريد (بوحدة السعر) | Spread (price units)': 0, ...overrides };
  const ctx = await pine.run(new Indicator(readFileSync(SCRIPT, 'utf8'), all));
  const events = ctx.alerts.filter(a => a.message.startsWith('EV|')).map(a => JSON.parse(a.message.slice(3)));
  return { events, ctx };
}

export const readCsv = path => readFileSync(path, 'utf8').trim().split('\n').slice(1).map(line => {
  const [t, ...p] = line.split(',');
  const time = /^\d+$/.test(t) ? Number(t) : Date.parse(/[zZ]|[+-]\d\d:\d\d$/.test(t) ? t : t.replace(' ', 'T') + 'Z');
  if (!Number.isFinite(time) || p.length < 4 || p.slice(0, 4).some(v => !Number.isFinite(Number(v)))) throw new Error(`bad CSV row: ${line}`);
  return [time, ...p.slice(0, 4).map(Number)];
});

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  const [csv, out, minutes = '5', inputs = '{}'] = process.argv.slice(2);
  if (!csv || !out) throw new Error('usage: node parity_export.mjs candles.csv events.json [minutes] [inputsJson]');
  const t0 = Date.now();
  const bars = readCsv(csv);
  const { events, ctx } = await run(bars, JSON.parse(inputs), Number(minutes));
  writeFileSync(out, JSON.stringify(events));
  const n = k => events.filter(e => e.e === k).length;
  console.log(`bars ${bars.length}  breaks ${n('break')}  zones ${n('zone')}  signals ${n('signal')}  warnings ${ctx.warnings.length}  ${((Date.now() - t0) / 1000).toFixed(1)}s`);
}
