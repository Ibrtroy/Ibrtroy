"""Sweep, break, gap: a named level is taken, the lower timeframe breaks back in the direction of the
higher one, a limit order waits at the gap that move left, the stop lies behind the sweep.

Swings, breaks, gaps and levels are those of smc_full.py. Everything is written for a buy; for a sell
the same code runs on prices with a minus sign. Rules and numbers of a candidate are frozen in its
registration under specs/ before any run on market data.
"""
from __future__ import annotations

import numpy as np
from numba import njit

from .market import Market
from .smc import _daily_levels, ny_clock
from .smc_full import _entry_gap, bars, flip, mirror, pools, structure, zone_side
from .smc_parts import KILL, atr_sma

# side_tf, conf_tf = timeframes in minutes; n, n5 = swing lengths there; window, wait, horizon = minutes
PARAMS = {"side_tf": 15, "conf_tf": 5, "n": 5, "n5": 5, "buffer": 0.1, "rr": 2.0, "min_rr": 0.0, "tol": 0.1, "window": 180,
          "wait": 240, "horizon": 1440}
LEVELS = ("asia", "yesterday", "london", "equal")                 # liquidity masks are 1, 2, 4, 8 in the same order
RULES = {"side": True, "hours": True, "levels": ["asia"]}
FIXED = 9                                                         # target_kind of a fixed multiple of the risk
FIELDS = ("fill", "limit", "stop", "target", "target_kind", "taken", "sweep_bar", "low_bar", "break_bar", "gap_bar", "order_bar")
STAGES = ("swept", "broke", "gap", "ordered", "filled")


def make_f2(symbol="XAUUSD", rules=None, extra_trials=0, **over) -> dict:
    p = {**PARAMS, **over}
    return {"family": "smc_f2", "symbol": symbol, "tf": p["conf_tf"], "extra_trials": extra_trials,
            "rules": {**RULES, **(rules or {})}, "params": p}


@njit(cache=True)
def sweeps(o, h, l, c, atr, brk, side, hit, up, hours, day, first, last, mh, ml, fill_cost, exit_cost, buffer, rr, min_rr,
           window, wait, slip, use_side):
    """Walk the bars of the lower timeframe and return the filled orders, one per sweep at most
    (columns = FIELDS), and how many sweeps reached each stage. `hit` = levels below the price taken
    by each bar, `up` = levels above it still alive at its close; `mh`, `ml` and the costs are minutes."""
    out = np.zeros((int((hit > 0).sum()), len(FIELDS)))
    seen, reached = np.zeros(len(STAGES), np.int64), np.zeros(len(STAGES), np.bool_)
    n = taken = kind = 0
    active = order = False
    swept = low_bar = confirmed = break_bar = gap_bar = placed = -1
    lowest = limit = sl = tp = np.nan
    for j in range(len(c)):
        if j > 0 and day[j] != day[j - 1]:
            active = order = False
        if order:
            for i in range(first[j], last[j] + 1):
                if ml[i] + fill_cost[i] <= limit - slip:
                    row = out[n]
                    row[0], row[1], row[2], row[3], row[4], row[5] = i, limit, sl, tp, kind, taken
                    row[6], row[7], row[8], row[9], row[10] = swept, low_bar, break_bar, gap_bar, placed
                    n += 1
                    seen[4] += 1
                    active = order = False
                    break
                if mh[i] - exit_cost[i] >= tp:
                    active = order = False
                    break
            if order and j - placed >= wait:
                active = order = False
        elif active:
            if l[j] <= lowest:
                lowest, low_bar = l[j], j
            if confirmed >= 0:                                       # the bar after the break: is there an open gap?
                f = _entry_gap(o, h, l, c, confirmed, low_bar, j)
                if f >= 0:
                    if not reached[2]:
                        reached[2] = True
                        seen[2] += 1
                    price, s = l[f + 1], lowest - buffer * atr[j]
                    need, goal, what = price + min_rr * (price - s), np.inf, FIXED
                    if rr > 0:
                        goal = price + rr * (price - s)
                    else:
                        for x in range(up.shape[0]):
                            if up[x, j] >= need and h[j] < up[x, j] < goal:
                                goal, what = up[x, j], x
                    if hours[j] and goal < np.inf:
                        order, limit, sl, tp, kind = True, price, s, goal, what
                        placed, gap_bar, break_bar = j, f, confirmed
                        seen[3] += 1
                confirmed = -1
            if not order and brk[j] == 1 and (side[j] == 1 or not use_side):
                confirmed = j
                if not reached[1]:
                    reached[1] = True
                    seen[1] += 1
            if not order and confirmed < 0 and j - swept >= window:
                active = False
        if hit[j] and not order:
            if not active:
                active, taken, lowest = True, 0, np.inf
            taken |= hit[j]
            swept, confirmed = j, -1
            if l[j] <= lowest:
                lowest, low_bar = l[j], j
            seen[0] += 1
            reached[:] = False
    return out[:n], seen


def setups(m: Market, spec: dict, slip: float) -> dict:
    """Filled limit orders of one unbroken piece of M1 data in the order they were filled. `d_*` = where
    each part of the setup was, in real prices and times."""
    p, rules, tf = spec["params"], spec["rules"], int(spec["params"]["conf_tf"])
    b = bars(m, tf)
    atr, st = atr_sma(b.h, b.l, b.c, 14), structure(b.h, b.l, b.c, p["n5"])
    nymin, nyday, _ = ny_clock(m.t)
    named = _daily_levels(m, nymin, nyday)[:, b.first]
    at_close = ny_clock(b.t + 60.0 * tf)[0]
    hours = np.full(len(b.c), not rules["hours"])
    for a, z in KILL:
        hours |= (at_close >= a) & (at_close < z)
    side = zone_side(m, b, int(p["side_tf"]), p["n"])[2]
    mask = sum(1 << LEVELS.index(x) for x in rules["levels"])
    book = {}
    for s, x, levels in ((1, st, named[[0, 2, 4]]), (-1, mirror(st), -named[[1, 3, 5]])):
        book[s] = pools(b.h if s > 0 else -b.l, levels, x["hi_i"], x["hi"], x["hi_prev"], atr, float(p["tol"]))
    none, parts, reached = np.zeros(len(m)), [], np.zeros(len(STAGES), np.int64)
    for s in (1, -1):
        out, seen = sweeps(
            *flip(b, s), atr, st["brk"] * s, side * s, book[-s][0] & mask, book[s][1], hours, nyday[b.first].astype(np.int64),
            b.first, b.last, m.h if s > 0 else -m.l, m.l if s > 0 else -m.h, m.spr if s > 0 else none, none if s > 0 else m.spr,
            float(p["buffer"]), float(p["rr"]), float(p["min_rr"]), int(p["window"]) // tf, int(p["wait"]) // tf, float(slip),
            bool(rules["side"]))
        reached += seen
        f = {k: out[:, i] for i, k in enumerate(FIELDS)}
        when = lambda k: m.t[b.first[f[k].astype(np.int64)]]
        low = f["low_bar"].astype(np.int64)
        parts.append({
            "j": f["fill"].astype(np.int64), "side": np.full(len(out), s), "price": s * f["limit"], "sl": s * f["stop"],
            "tp": s * f["target"], "dist": f["limit"] - f["stop"], "d_taken": f["taken"].astype(np.int64),
            "d_target_kind": f["target_kind"].astype(np.int64), "d_low": b.l[low] if s > 0 else b.h[low],
            "d_sweep": when("sweep_bar"), "d_low_bar": when("low_bar"), "d_break": when("break_bar"), "d_gap": when("gap_bar"),
            "d_order": when("order_bar")})
    q = {k: np.concatenate([x[k] for x in parts]) for k in parts[0]}
    order = np.argsort(q["j"], kind="stable")
    q = {k: v[order] for k, v in q.items()}
    q["end"] = np.minimum(q["j"] + int(p["horizon"]), len(m) - 1)
    q["reached"] = reached[None, :]
    return q
