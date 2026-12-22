"""Second method: my gaps and breaks against the open-source library smart-money-concepts.

Usage: python -I runs/smc_parts/lib_check.py <path to smartmoneyconcepts/smc.py> [year] [minutes]
The library file is third-party code kept outside the repo. Nothing is installed, no P&L is computed.
Every library label is moved to the bar where it could first be known, then compared bar by bar, and
each break only the library has gets one reason.
"""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from gauntlet import smc_parts as sp  # noqa: E402
from gauntlet import smc_placebo as pb  # noqa: E402
from gauntlet.market import load  # noqa: E402

N, SWEEP, OB_BACK = 5, 0.15, 20                     # swing length, sweep wick in ATR, order-block search


def library(path):
    s = importlib.util.spec_from_file_location("lib_smc", path)
    mod = importlib.util.module_from_spec(s)
    s.loader.exec_module(mod)
    return mod.smc


def is_pivot(x, p, side):
    if p < N or p + N >= len(x):
        return False
    w = x[p - N: p + N + 1]
    return bool(x[p] == (w.max() if side > 0 else w.min()))


def reason(f, q, j, side):
    """Why my detector has no break of this side at bar j. q = the library's pivot bar."""
    x = f.h if side > 0 else f.l
    if not is_pivot(x, q, side):
        return "library pivot looks back 4 bars, mine 5"
    if j <= q + N:
        return "broken before the pivot could be known"
    k = np.arange(q + N + 1, j)
    lv = x[q]
    if f.c[j] == lv:
        return "close exactly on the level, a break only after the library's 32-bit rounding"
    wick = (f.h[k] > lv + SWEEP * f.atr[k]) & (f.c[k] < lv) if side > 0 else (f.l[k] < lv - SWEEP * f.atr[k]) & (f.c[k] > lv)
    if wick.any():
        return "a sweep had used the level up"
    if any(is_pivot(x, p, side) for p in range(q + 1, j - N)):
        return "a newer swing had replaced the level"
    return "not explained"


def check(lib, m, tf):
    f = sp.frame(m, tf)
    df = pd.DataFrame({"open": f.o, "high": f.h, "low": f.l, "close": f.c})
    # gaps: the library marks the middle candle, the third candle completes the gap
    g = lib.fvg(df)
    theirs = {(int(a) + 1, int(g["FVG"][a]), float(g["Top"][a]), float(g["Bottom"][a])) for a in np.flatnonzero(g["FVG"].notna())}
    z = sp.fair_value_gaps(f.o, f.h, f.l, f.c)
    mine = {(int(a), int(b), float(t), float(u)) for a, b, t, u in zip(z["kc"], z["side"], z["top"], z["bot"])}
    # breaks: the label sits on the pivot bar, BrokenIndex is the close beyond it, and the pattern
    # exists only once the second swing after the pivot is confirmed
    sw = lib.swing_highs_lows(df, swing_length=N)
    b = lib.bos_choch(df, sw)
    pos = np.flatnonzero(sw["HighLow"].notna())
    st = sp.structure(f.o, f.h, f.l, f.c, f.atr, N, SWEEP, OB_BACK)
    my = {(int(k), int(st["brk"][k])) for k in np.flatnonzero(st["brk"])}
    why, names, lead, wait, seen = {}, {"same": 0, "different": 0}, [], [], set()
    for q in np.flatnonzero(b["Level"].notna() & b["BrokenIndex"].notna()):
        bos = not np.isnan(b["BOS"][q])
        j, side = int(b["BrokenIndex"][q]), int(b["BOS"][q] if bos else b["CHOCH"][q])
        assert np.float32((f.h if side > 0 else f.l)[q]) == np.float32(b["Level"][q]), "the label is not on its pivot"
        lead.append(j - q)
        last = np.searchsorted(pos, q) + 2
        wait.append(max(0, int(pos[last]) + N - j) if last < len(pos) else 0)
        seen.add((j, side))
        if (j, side) in my:
            r = "same bar and side"
            if st["kind"][j]:
                names["same" if (st["kind"][j] == sp.BOS) == bos else "different"] += 1
        else:
            r = reason(f, int(q), j, side)
        why[r] = why.get(r, 0) + 1
    return {"bars": len(f), "gaps": {"mine": len(mine), "library": len(theirs), "identical": mine == theirs},
            "breaks": {"library": len(lead), "mine": len(my), "library_breaks_by_reason": why, "only_mine": len(my - seen)},
            "bos_or_choch_name": names,
            "label_written_bars_before_the_break": {"median": float(np.median(lead)), "max": int(max(lead))},
            "pattern_complete_bars_after_the_break": {"median": float(np.median(wait)), "max": int(max(wait)),
                                                      "share_not_known_at_the_break": float(np.mean(np.array(wait) > 0))}}


def main(path, year="2017", tf=None):
    lib, out = library(path), {}
    gold = load("XAUUSD").between(f"{year}-01-01", f"{int(year) + 1}-01-01")
    for t in ((int(tf),) if tf else (15, 60)):
        out[f"gold_{year}_{t}min"] = check(lib, gold, t)
    out["simulated_15min"] = check(lib, pb.random_market(400, seed=9), 15)
    (HERE / "library_check.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(*sys.argv[1:4])
