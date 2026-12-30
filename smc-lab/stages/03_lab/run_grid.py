"""usage: run_grid.py START END SYMBOL [SYMBOL...]   writes $SMC_OUT/{SYMBOL}_{tf}m.pkl (trades with outcomes).
The 1m files are only for pattern P18."""
import os
import sys
import time
from multiprocessing import Pool

import engine


def run(job):
    symbol, tf, start, end, out = job
    t0 = time.time()
    m1 = engine.load(symbol, start, end)
    trades, ev = engine.detect(engine.bars(m1, tf), m1, tf)
    engine.outcomes(trades, m1).to_pickle(f"{out}/{symbol}_{tf}m.pkl")
    return (f"{symbol} {tf}m bars={len(ev['bars'])} zones={len(ev['zones'])} signals={len(trades)} "
            f"{trades.entry.value_counts().to_dict()} {ev['zones'].kind.value_counts().to_dict()} "
            f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    start, end, *symbols = sys.argv[1:]
    out = os.environ.get("SMC_OUT", "/tmp/claude-0/s/151095562970/scratchpad/out")
    os.makedirs(out, exist_ok=True)
    with Pool(3) as pool:
        for line in pool.imap(run, [(s, tf, start, end, out) for s in symbols for tf in (1, 5, 15)]):
            print(line, flush=True)
