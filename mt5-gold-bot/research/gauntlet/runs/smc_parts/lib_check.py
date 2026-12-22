"""Second method: my gaps and breaks against the open-source library smart-money-concepts.

Usage: python -I runs/smc_parts/lib_check.py <path to smartmoneyconcepts/smc.py> [year] [minutes]
       python -I runs/smc_parts/lib_check.py <path to smartmoneyconcepts/smc.py> full [year]
`full` compares the breaks and order blocks of gauntlet/smc_full.py: the library is run again at every
H1 and H4 close on the 300 bars before it, so it sees nothing later, and must create the same block.
The library file is third-party code kept outside the repo. Nothing is installed, no P&L is computed.
Every library label is moved to the bar where it could first be known, then compared bar by bar, and
each break only the library has gets one reason.
"""
import importlib.util
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from gauntlet import smc_full as sf  # noqa: E402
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


WINDOW = 300


def blocks_at(job):
    """(bar, side, candle, top, bottom) of every order block the library creates exactly at the last bar it sees."""
    path, o, h, l, c, bars = job
    lib, out = library(path), []
    vol = np.r_[np.zeros(WINDOW), 1.0]                # it stores the breaking bar's volume in the block: the 1 marks new ones
    for k in bars:
        a = k - WINDOW
        df = pd.DataFrame({"open": o[a:k + 1], "high": h[a:k + 1], "low": l[a:k + 1], "close": c[a:k + 1], "volume": vol})
        ob = lib.ob(df, lib.swing_highs_lows(df, swing_length=N))
        out += [(int(k), int(ob["OB"][x]), a + int(x), float(ob["Top"][x]), float(ob["Bottom"][x]))
                for x in np.flatnonzero(ob["OBVolume"] == 1)]
    return out


def check_full(path, m, tf, pool):
    b = sf.bars(m, tf)
    bars = np.arange(WINDOW, len(b.c))
    jobs = [(path, b.o, b.h, b.l, b.c, bars[i::8]) for i in range(8)]
    theirs = {x for part in pool.map(blocks_at, jobs) for x in part}
    st = sf.structure(b.h, b.l, b.c, N)
    breaks = {(int(k), int(st["brk"][k])) for k in np.flatnonzero(st["brk"]) if k >= WINDOW}
    mine = set()
    for s in (1, -1):
        g = sf.legs(*sf.flip(b, s), st if s > 0 else sf.mirror(st), 60)
        for k, c, near, far in zip(g["k"], g["b"], g["ob_top"], g["ob_bot"]):
            top, bot = (near, far) if s > 0 else (-far, -near)
            if k >= WINDOW:
                mine.add((int(k), s, int(c), float(np.float32(top)), float(np.float32(bot))))
    dropped = 0
    for k, s, *_ in theirs - mine:                    # my leg needs one more bar that does not trade its low
        c = max(range(st["hi_i"][k] + 1, k), key=lambda i: (-b.l[i], i)) if s > 0 else max(range(st["lo_i"][k] + 1, k), key=lambda i: (b.h[i], i))
        dropped += k + 1 == len(b.c) or (b.l[k + 1] < min(b.l[c], b.l[k]) if s > 0 else b.h[k + 1] > max(b.h[c], b.h[k]))
    return {"bars": len(bars), "library_blocks": len(theirs), "my_breaks": len(breaks),
            "same_breaks": breaks == {x[:2] for x in theirs}, "my_blocks": len(mine), "identical_blocks": len(mine & theirs),
            "only_mine": len(mine - theirs), "only_library_next_bar_traded_the_low": int(dropped),
            "not_explained": len(theirs - mine) - int(dropped)}


def main_full(path, year="2017"):
    gold = load("XAUUSD").between(f"{year}-01-01", f"{int(year) + 1}-01-01")
    with ProcessPoolExecutor(4) as pool:
        out = {f"gold_{year}_{tf}min": check_full(path, gold, tf, pool) for tf in (60, 240)}
        out["simulated_60min"] = check_full(path, pb.random_market(200, seed=9), 60, pool)
    (HERE.parent / "smc_full" / "library_check.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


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
    if sys.argv[2:3] == ["full"]:
        main_full(sys.argv[1], *sys.argv[3:4])
    else:
        main(*sys.argv[1:4])
