"""How far is the LuxAlgo "Smart Money Concepts" indicator from the definitions of this engine?

Usage: python runs/smc_f2/lux_check.py            simulated prices only
       python runs/smc_f2/lux_check.py gold       adds gold 2017, allowed only after the registration
The indicator's rules were read in its published source and written again from their description;
no line of it is copied (its licence is CC BY-NC-SA 4.0). No profit is computed here.

swing      the bar n back is a high if the n bars after it are all lower; highs and lows alternate,
           the first of a run stays (this engine: also n - 1 bars before it, the most extreme stays)
break      first close beyond the last swing (the same)
block      candle with the lowest low between the swing and the break (the same), but candles wider
           than 2 x ATR(200) are not allowed
equal highs  two pivots in a row (3 bars each side) within 0.1 x ATR(200)
"""
import json
import sys
from pathlib import Path

import numpy as np
from numba import njit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from gauntlet import smc_full as sf  # noqa: E402
from gauntlet.engine import atr_wilder  # noqa: E402
from gauntlet.smc_placebo import random_market  # noqa: E402


@njit(cache=True)
def lux_structure(h, l, c, n):
    """Breaks (+1 / -1), the side after each bar and the bar of the swing that was broken."""
    m = len(c)
    brk, side, at = np.zeros(m, np.int64), np.zeros(m, np.int64), np.full(m, -1, np.int64)
    leg = d = 0
    H = L = np.nan
    Hi = Li = -1
    up = dn = False
    for k in range(n, m):
        q = k - n
        if h[q] > h[q + 1:k + 1].max():
            if leg != 1:
                leg, H, Hi, up = 1, h[q], q, True
        elif l[q] < l[q + 1:k + 1].min():
            if leg != -1:
                leg, L, Li, dn = -1, l[q], q, True
        if up and c[k] > H:
            brk[k], at[k], d, up = 1, Hi, 1, False
        if dn and c[k] < L:
            brk[k], at[k], d, dn = -1, Li, -1, False
        side[k] = d
    return brk, side, at


def block(low, wide, a, k):
    """The candle with the lowest low strictly between bar a and bar k, last one on ties, wide candles left out."""
    i = np.arange(a + 1, k)
    i = i[~wide[i]]
    return int(i[len(i) - 1 - np.argmin(low[i][::-1])]) if len(i) else -1


def compare(b, n) -> dict:
    mine = sf.structure(b.h, b.l, b.c, n)
    brk, side, at = lux_structure(b.h, b.l, b.c, n)
    a, z = np.flatnonzero(mine["brk"]), np.flatnonzero(brk)
    both = np.intersect1d(a, z)
    both = both[mine["brk"][both] == brk[both]]
    atr = atr_wilder(b.h, b.l, b.c, 200)
    wide, none = (b.h - b.l) >= 2 * atr, np.zeros(len(b.c), bool)
    same = moved = 0
    for k in both:
        low = b.l if brk[k] > 0 else -b.h
        swing = mine["hi_i" if brk[k] > 0 else "lo_i"][k]
        if swing != at[k]:
            continue
        x, y = block(low, none, swing, k), block(low, wide, at[k], k)
        same += x == y
        moved += x != y
    known = (side != 0) & (mine["side"] != 0)
    return {"bars": len(b.c), "breaks_here": len(a), "breaks_lux": len(z), "same_bar_and_side": len(both),
            "share_of_lux_found_here": len(both) / max(len(z), 1), "side_agrees_share_of_bars": float((side == mine["side"])[known].mean()),
            "blocks_same_candle": int(same), "blocks_moved_by_the_width_filter": int(moved)}


def main():
    out = {"note": "no profit is computed"}
    sets = {"simulated": random_market(1040, 7)}
    if "gold" in sys.argv[1:]:
        sys.path.insert(0, str(HERE.parent / "smc_parts"))
        from run_parts import committed
        from gauntlet.market import load
        out["registered"] = committed(HERE.parents[1] / "specs" / "smc_f2_v1.json")
        sets["gold 2017"] = load("XAUUSD").between("2017-01-01", "2018-01-01")
    for name, m in sets.items():
        for tf in (5, 15, 60, 240):
            b = sf.bars(m, tf)
            for n in (5, 50):
                if len(b.c) > 20 * n:
                    out[f"{name} M{tf} n={n}"] = compare(b, n)
    (HERE / "lux_check.json").write_text(json.dumps(out, indent=1))
    for k, v in out.items():
        print(k, v if isinstance(v, str) else {a: round(x, 3) if isinstance(x, float) else x for a, x in v.items()})


if __name__ == "__main__":
    main()
