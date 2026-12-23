"""F2: the continuation model of the video https://youtu.be/LBTkeUG_Dyo. In the direction of M15, the nearest
M5 swing against it is taken inside a session, M1 closes back beyond the last swing before the new
extreme, a limit order waits at the edge of the M5 candle that made the extreme, the stop lies behind it
and the target is a fixed multiple of the risk.

Everything is written for a buy; for a sell the same code runs on prices with a minus sign. Every fact is
used from the close at which it is known. Rules, sources and numbers are frozen in specs/smc_f2_v1.json.
"""
from __future__ import annotations

import numpy as np
from numba import njit

from .market import Market
from .smc import ny_clock
from .smc_full import bars, flip, zone_side
from .smc_parts import KILL, atr_sma

# side_tf in minutes, n = swing length there; w5, w1 = candles on each side of an M5 or M1 swing; horizon in minutes
PARAMS = {"side_tf": 15, "n": 5, "w5": 1, "w1": 1, "buffer": 0.1, "rr": 5.0, "horizon": 1440}
FIELDS = ("fill", "limit", "stop", "target", "level", "level_bar", "swing", "sweep", "low", "break", "order")
STAGES = ("swept", "broke", "ordered", "filled")


def make_f2(symbol="XAUUSD", extra_trials=0, **over) -> dict:
    return {"family": "smc_f2", "symbol": symbol, "tf": 5, "extra_trials": extra_trials, "params": {**PARAMS, **over}}


@njit(cache=True)
def _peak(x, q, w):
    """Is candle q higher than the w candles on each side of it?"""
    if q < w:
        return False
    for r in range(1, w + 1):
        if x[q - r] >= x[q] or x[q + r] >= x[q]:
            return False
    return True


@njit(cache=True)
def sweeps(h, l, c, h5, l5, last5, day5, atr5, side, session, fill_cost, exit_cost, w5, w1, buffer, rr, slip):
    """Walk the minutes and return the filled orders, one per sweep at most (columns = FIELDS), and how
    many sweeps reached each stage. `session` is -1 outside the hours; *5 are the M5 candles."""
    neg5 = -l5
    lows, bar_of, valid = np.zeros(len(l5)), np.zeros(len(l5), np.int64), np.zeros(len(l5), np.bool_)
    out, seen = np.zeros((len(l5), len(FIELDS))), np.zeros(len(STAGES), np.int64)
    n = known = 0
    k = 0                                                           # the M5 candle of this minute
    active = order = broke_once = placed_once = False
    sweep = low = brk = placed = level_bar = -1
    level = extreme = swing = last_peak = limit = sl = tp = atr = np.nan
    for j in range(len(c)):
        if j > 0 and j > last5[k]:
            k += 1
            if day5[k] != day5[k - 1]:
                known = 0
        if session[j] < 0 or (j > 0 and session[j] != session[j - 1]):
            active = order = False
        if order:
            if l[j] + fill_cost[j] <= limit - slip:
                row = out[n]
                row[0], row[1], row[2], row[3], row[4], row[5] = j, limit, sl, tp, level, level_bar
                row[6], row[7], row[8], row[9], row[10] = swing, sweep, low, brk, placed
                n += 1
                seen[3] += 1
                active = order = False
            elif h[j] - exit_cost[j] >= tp:
                active = order = False
        near, near_bar, keep = np.nan, -1, 0
        for x in range(known):                                      # levels traded through are gone for good
            if l[j] < lows[x]:
                if valid[x] and not lows[x] <= near:                # the nearest one
                    near, near_bar = lows[x], bar_of[x]
            else:
                lows[keep], bar_of[keep], valid[keep] = lows[x], bar_of[x], valid[x]
                keep += 1
        known = keep
        if j - w1 >= 0 and _peak(h[: j + 1], j - w1, w1):
            last_peak = h[j - w1]
        closed = j == last5[k]                                      # an M5 candle ends with this minute
        if closed:
            atr = atr5[k]
        if near_bar >= 0 and session[j] >= 0 and not order:
            active, broke_once, placed_once = True, False, False
            sweep, level, level_bar, extreme = j, near, near_bar, np.inf
            seen[0] += 1
        if active:
            if l[j] <= extreme:
                extreme, low, swing, brk, order = l[j], j, last_peak, -1, False
            if brk < 0 and c[j] > swing:
                brk = j
                if not broke_once:
                    broke_once = True
                    seen[1] += 1
            if brk >= 0 and not order:
                q = k
                while q > 0 and last5[q - 1] >= low:                 # the candle that holds the low
                    q -= 1
                if j >= last5[q] and c[j] > h5[q] and side[j] == 1 and np.isfinite(atr):
                    order, placed, limit, sl = True, j, h5[q], extreme - buffer * atr
                    tp = limit + rr * (limit - sl)
                    if not placed_once:
                        placed_once = True
                        seen[2] += 1
        if closed:
            q = k - w5
            if _peak(h5[: k + 1], q, w5):
                for x in range(known):
                    if bar_of[x] < q:
                        valid[x] = True
            if _peak(neg5[: k + 1], q, w5) and day5[q] == day5[k]:
                lows[known], bar_of[known], valid[known] = l5[q], q, False
                known += 1
    return out[:n], seen


def setups(m: Market, spec: dict, slip: float) -> dict:
    """Filled limit orders of one unbroken piece of M1 data in the order they were filled. `d_*` = where
    each part of the setup was, in real prices and times."""
    p = spec["params"]
    one, b = bars(m, 1), bars(m, 5)
    nymin, nyday, _ = ny_clock(m.t)
    session = np.full(len(m), -1, np.int64)
    for x, (a, z) in enumerate(KILL):
        session[(nymin >= a) & (nymin < z)] = x
    session = np.where(session >= 0, session + len(KILL) * nyday, -1).astype(np.int64)
    side, atr = zone_side(m, one, int(p["side_tf"]), int(p["n"]))[2], atr_sma(b.h, b.l, b.c, 14)
    none, parts, reached = np.zeros(len(m)), [], np.zeros(len(STAGES), np.int64)
    for s in (1, -1):
        (_, h, l, c), (_, h5, l5, _) = flip(m, s), flip(b, s)
        out, seen = sweeps(h, l, c, h5, l5, b.last, nyday[b.first].astype(np.int64), atr, side * s, session,
                           m.spr if s > 0 else none, none if s > 0 else m.spr, int(p["w5"]), int(p["w1"]), float(p["buffer"]),
                           float(p["rr"]), float(slip))
        reached += seen
        f = dict(zip(FIELDS, out.T))
        at = {k: f[k].astype(np.int64) for k in ("fill", "sweep", "low", "break", "order")}
        parts.append({
            "j": at["fill"], "side": np.full(len(out), s), "price": s * f["limit"], "sl": s * f["stop"], "tp": s * f["target"],
            "dist": f["limit"] - f["stop"], "d_level": s * f["level"], "d_swing": s * f["swing"],
            "d_level_bar": b.t[f["level_bar"].astype(np.int64)], **{f"d_{k}": m.t[at[k]] for k in ("sweep", "low", "break", "order")}})
    q = {k: np.concatenate([x[k] for x in parts]) for k in parts[0]}
    order = np.argsort(q["j"], kind="stable")
    q = {k: v[order] for k, v in q.items()}
    q["end"] = np.minimum(q["j"] + int(p["horizon"]), len(m) - 1)
    q["reached"] = reached[None, :]
    return q
