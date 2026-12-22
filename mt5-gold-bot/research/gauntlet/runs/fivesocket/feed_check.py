"""Is the FiveSocket demo feed the gold market? One week of its H1 candles against Dukascopy.

Run from the gauntlet folder: python runs/fivesocket/feed_check.py  ->  feed_check.json
"""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from gauntlet.market import load, resample  # noqa: E402

utc = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc)


def main():
    rows = json.loads((HERE / "xauusd_h1.json").read_text())["rows"]
    demo = {dt.datetime.fromisoformat(r["openTime"].replace("Z", "+00:00")).timestamp(): (r["open"], r["high"], r["low"], r["close"]) for r in rows}
    h = resample(load("XAUUSD").between("2026-12-13", "2026-12-19"), 60)
    real = {float(t): (o, hi, lo, c) for t, o, hi, lo, c in zip(h.t, h.o, h.h, h.l, h.c)}
    both = sorted(set(demo) & set(real))
    f, d = np.array([demo[t] for t in both]), np.array([real[t] for t in both])
    mf, md = f[:, 3] / f[:, 0] - 1, d[:, 3] / d[:, 0] - 1
    big = int(np.abs(d[:, 3] - d[:, 0]).argmax())
    glued = lambda x: float((x[1:, 0] == x[:-1, 3]).mean())
    out = {
        "hours_in_both": len(both),
        "correlation_of_hourly_moves": round(float(np.corrcoef(mf, md)[0, 1]), 3), "noise_band_95": round(1.96 / len(both) ** 0.5, 3),
        "same_direction": round(float((np.sign(mf) == np.sign(md)).mean()), 3),
        "correlation_of_hourly_ranges": round(float(np.corrcoef(f[:, 1] - f[:, 2], d[:, 1] - d[:, 2])[0, 1]), 3),
        "week_change_usd": {"demo": round(float(f[-1, 3] - f[0, 0]), 1), "real": round(float(d[-1, 3] - d[0, 0]), 1)},
        "largest_real_hour": {"utc": utc(both[big]).isoformat(), "real": round(float(d[big, 3] - d[big, 0]), 2), "demo": round(float(f[big, 3] - f[big, 0]), 2)},
        "last_close_usd": {"demo": float(f[-1, 3]), "real": round(float(d[-1, 3]), 2)},
        "opens_exactly_on_the_previous_close": {"demo": round(glued(f), 3), "real": round(glued(d), 3)},
        "demo_spread_points": sorted({r["spreadPoints"] for r in rows if r["spreadPoints"] is not None}),
        "demo_quotes_while_the_market_is_shut": [utc(t).strftime("%a %H:%M") for t in sorted(set(demo) - set(real))],
    }
    (HERE / "feed_check.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
