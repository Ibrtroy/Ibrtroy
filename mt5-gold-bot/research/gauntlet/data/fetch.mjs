// Download Dukascopy M1 BID and ASK candles month by month into csv/<SYM>/<SIDE>/<YYYY-MM>.csv
// Resumable: existing files are skipped. Run with NODE_USE_ENV_PROXY=1 behind a proxy.
// Usage: node fetch.mjs jobs.json
import { getHistoricalRates } from 'dukascopy-node';
import fs from 'node:fs';
import path from 'node:path';

const jobs = JSON.parse(fs.readFileSync(process.argv[2] || 'jobs.json', 'utf8')).jobs;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (m) => fs.appendFileSync('fetch.log', `${new Date().toISOString()} ${m}\n`);

function* months(from, to) {
  let [y, m] = from.split('-').map(Number);
  const [y1, m1] = to.split('-').map(Number);
  while (y < y1 || (y === y1 && m <= m1)) {
    yield [y, m];
    m === 12 ? ((y += 1), (m = 1)) : (m += 1);
  }
}

const now = new Date();
for (const j of jobs) {
  for (const [y, m] of months(j.from, j.to)) {
    for (const side of j.sides) {
      const out = path.join('csv', j.symbol, side, `${y}-${String(m).padStart(2, '0')}.csv`);
      if (fs.existsSync(out)) continue;
      const from = new Date(Date.UTC(y, m - 1, 1));
      let to = new Date(Date.UTC(y, m, 1));
      if (from >= now) continue;
      if (to > now) to = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
      for (let attempt = 1; attempt <= 6; attempt++) {
        try {
          const rows = await getHistoricalRates({
            instrument: j.symbol.toLowerCase(), dates: { from, to }, timeframe: 'm1',
            priceType: side.toLowerCase(), format: 'array', volumes: true,
            batchSize: 5, pauseBetweenBatchesMs: 400,
          });
          fs.mkdirSync(path.dirname(out), { recursive: true });
          fs.writeFileSync(out + '.tmp', rows.map((r) => r.join(',')).join('\n'));
          fs.renameSync(out + '.tmp', out);
          log(`${out} ${rows.length} bars`);
          break;
        } catch (e) {
          log(`${out} attempt ${attempt} failed: ${String(e.message || e).slice(0, 160)}`);
          await sleep(30000 * attempt);
        }
      }
      await sleep(500);
    }
  }
}
log('done');
