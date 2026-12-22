"""The complete original SMC structure as one strategy: H4 side, H4/H1 leg, order block or gap in the
cheap half, liquidity, M5 break, limit order at the M5 gap, stop behind the pullback, target at the
next liquidity. Rules, sources and numbers are frozen in specs/smc_full_v1.json.

Definitions follow github.com/joshyattridge/smart-money-concepts (MIT) where it has one: swing
window, first close beyond a swing, order block candle, three-candle gap. Its labels are written on
past candles; here every fact is used only from the close at which it is known. A leg and an M5 move
are read one bar after their break, when the last gap they can leave is complete.

Everything is written for a buy. For a sell the same code runs on prices with a minus sign.
"""
from __future__ import annotations

import copy
from collections import namedtuple

import numpy as np
from numba import njit

from .market import Market, resample
from .smc import _daily_levels, ny_clock
from .smc_parts import KILL, atr_sma

PARAMS = {"n": 5, "n5": 5, "discount": 0.5, "tol": 0.1, "buffer": 0.1, "min_rr": 2.0, "wait": 48, "max_age": 60,
          "horizon": 7200}
RULES = {"h4_side": True, "need_gap": True, "ob": True, "fvg": True, "liquidity": True, "confirm": True, "hours": True}
# the ladder, chosen by the number of trades only: (rules that change, numbers that change)
RUNGS = {"a": ({}, {}), "b": ({"hours": False}, {}), "c": ({"hours": False, "need_gap": False}, {"min_rr": 1.5})}
# one part removed at a time
PARTS = {"h4_side": ({"h4_side": False}, {}), "liquidity": ({"liquidity": False}, {}), "confirm": ({"confirm": False}, {}),
         "discount": ({}, {"discount": 1.0}), "ob": ({"ob": False}, {}), "fvg": ({"fvg": False, "need_gap": False}, {})}

BOS, CHOCH = 1, 2
BLOCK, GAP = 0, 1
TARGETS = ("asia", "yesterday", "london", "equal", "leg")          # liquidity masks are 1, 2, 4, 8 in the same order
FIELDS = ("leg", "fill", "limit", "stop", "target", "target_kind", "run", "zone_top", "zone_bot", "zone_kind", "taken",
          "touch", "low_bar", "break_bar", "gap_bar", "order_bar")
STAGES = ("touched", "liquidity", "confirmed", "gap", "reward", "ordered", "filled")

Bars = namedtuple("Bars", "t o h l c first last")


def make_full(rung="a", symbol="XAUUSD", rules=None, extra_trials=0, **over) -> dict:
    r, p = RUNGS[rung]
    return {"family": "smc_full", "symbol": symbol, "tf": 5, "rung": rung, "extra_trials": extra_trials,
            "rules": {**RULES, **r, **(rules or {})}, "params": {**PARAMS, **p, **over}}


def without(spec: dict, part: str) -> dict:
    s = copy.deepcopy(spec)
    rules, params = PARTS[part]
    s["rules"].update(rules)
    s["params"].update(params)
    return s


def bars(m: Market, tf: int) -> Bars:
    b = resample(m, tf)
    first = np.searchsorted(m.t, b.t)
    return Bars(b.t, b.o, b.h, b.l, b.c, first, np.r_[first[1:], len(m)] - 1)


def flip(b, s):
    return (b.o, b.h, b.l, b.c) if s > 0 else (-b.o, -b.l, -b.h, -b.c)


# ------------------------------------------------------------------ structure

@njit(cache=True)
def _structure(h, l, c, n):
    m = len(c)
    lev = np.full((4, m), np.nan)                                   # swing high, the one before, swing low, the one before
    idx = np.full((2, m), -1, np.int64)
    brk, side = np.zeros(m, np.int64), np.zeros(m, np.int64)
    H = H0 = L = L0 = np.nan
    Hi = Li = -1
    fresh_h = fresh_l = False
    kind = d = 0
    for k in range(m):
        q = k - n
        if q - n + 1 >= 0:
            top = bot = True
            for r in range(q - n + 1, k + 1):
                if h[r] > h[q]:
                    top = False
                if l[r] < l[q]:
                    bot = False
            if top:
                if kind != 1:
                    H0, H, Hi, fresh_h, kind = H, h[q], q, True, 1
                elif h[q] > H:
                    H, Hi, fresh_h = h[q], q, True
            elif bot:
                if kind != -1:
                    L0, L, Li, fresh_l, kind = L, l[q], q, True, -1
                elif l[q] < L:
                    L, Li, fresh_l = l[q], q, True
        if fresh_h and c[k] > H:
            brk[k], d, fresh_h = 1, 1, False
        elif fresh_l and c[k] < L:
            brk[k], d, fresh_l = -1, -1, False
        side[k] = d
        lev[0, k], lev[1, k], lev[2, k], lev[3, k] = H, H0, L, L0
        idx[0, k], idx[1, k] = Hi, Li
    return lev, idx, brk, side


def structure(h, l, c, n) -> dict:
    """Known at each close: last swing high and low (alternating, the more extreme one stays), the
    ones before them, the first close beyond a swing (+1 / -1) and the side of the last such break."""
    lev, idx, brk, side = _structure(np.asarray(h, float), np.asarray(l, float), np.asarray(c, float), int(n))
    return {"hi": lev[0], "hi_prev": lev[1], "hi_i": idx[0], "lo": lev[2], "lo_prev": lev[3], "lo_i": idx[1], "brk": brk,
            "side": side}


def mirror(st: dict) -> dict:
    return {"hi": -st["lo"], "hi_prev": -st["lo_prev"], "hi_i": st["lo_i"], "lo": -st["hi"], "lo_prev": -st["hi_prev"],
            "lo_i": st["hi_i"], "brk": -st["brk"], "side": -st["side"]}


@njit(cache=True)
def _legs(o, h, l, c, brk, hi_i, lo, lo_i, lo_prev):
    ks = np.flatnonzero(brk == 1)
    room = 0
    for k in ks:
        room += k - hi_i[k]
    num, val = np.zeros((len(ks), 3), np.int64), np.zeros((len(ks), 4))
    at, gap = np.zeros(len(ks) + 1, np.int64), np.zeros((room, 2))
    n = g = 0
    for k in ks:
        if k + 1 >= len(c):
            break
        b = k - 1
        for r in range(k - 1, hi_i[k], -1):                          # the last of equal lows
            if l[r] < l[b]:
                b = r
        low = min(l[b], l[k])
        if l[k + 1] < low:
            continue
        since, start = np.inf, g
        for i in range(k, max(b, 1) - 1, -1):                        # newest first, `since` = lowest low after the gap closed
            if i + 2 <= k + 1:
                since = min(since, l[i + 2])
            if h[i - 1] < l[i + 1] and c[i] > o[i] and since > l[i + 1]:
                gap[g, 0], gap[g, 1] = l[i + 1], h[i - 1]
                g += 1
        gap[start:g] = gap[start:g][::-1].copy()
        before = lo_prev[k] if lo_i[k] > hi_i[k] else lo[k]          # the swing low before the broken high
        num[n, 0], num[n, 1], num[n, 2] = k, b, BOS if low > before else (CHOCH if low < before else 0)
        val[n, 0], val[n, 1], val[n, 2], val[n, 3] = low, h[b + 1:k + 2].max(), h[b], l[b]
        n += 1
        at[n] = g
    return num[:n], val[:n], at[:n + 1], gap[:g]


def legs(o, h, l, c, st: dict, max_age: int) -> dict:
    """Every upward break as a leg: from its order block (lowest candle between the broken high and
    the break) to the highest price, with the gaps it left open, read one bar after the break."""
    num, val, at, gap = _legs(*(np.asarray(x, float) for x in (o, h, l, c)), st["brk"], st["hi_i"], st["lo"], st["lo_i"],
                              st["lo_prev"])
    k = num[:, 0]
    return {"k": k, "b": num[:, 1], "name": num[:, 2], "low": val[:, 0], "run": val[:, 1], "ob_top": val[:, 2],
            "ob_bot": val[:, 3], "at": at, "gap_top": gap[:, 0], "gap_bot": gap[:, 1],
            "start": k + 1, "stop": np.minimum(k + max_age, len(c) - 1)}


# ------------------------------------------------------------------ liquidity

@njit(cache=True)
def pools(h, named, swing_i, swing, swing_prev, atr, tol):
    """Levels above the price: `named` ones, then the last pair of equal swing highs. A level lives
    until price trades through it. Returns the levels hit by each bar (bit mask) and those alive at
    its close (NaN = none)."""
    q, m = named.shape
    live = np.full((q + 1, m), np.nan)
    hit = np.zeros(m, np.int64)
    value, alive = np.full(q + 1, np.nan), np.zeros(q + 1, np.bool_)
    seen = -1
    for j in range(m):
        for x in range(q):
            v = named[x, j]
            if np.isnan(v):
                value[x], alive[x] = v, False
            elif v != value[x]:
                value[x], alive[x] = v, not (j > 0 and h[j - 1] > v)
        for x in range(q + 1):
            if alive[x] and h[j] > value[x]:
                hit[j] |= 1 << x
                alive[x] = False
        if swing_i[j] != seen:
            seen = swing_i[j]
            if abs(swing[j] - swing_prev[j]) <= tol * atr[j]:
                value[q], alive[q] = max(swing[j], swing_prev[j]), True
        for x in range(q + 1):
            if alive[x]:
                live[x, j] = value[x]
    return hit, live


# ------------------------------------------------------------------ one leg after the other

@njit(cache=True)
def _entry_gap(o, h, l, c, newest, oldest, now):
    """Newest gap whose middle candle lies in oldest..newest and that no later low has touched."""
    since = np.inf
    for i in range(newest, max(oldest, 1) - 1, -1):
        if i + 2 <= now:
            since = min(since, l[i + 2])
        if h[i - 1] < l[i + 1] and c[i] > o[i] and since > l[i + 1]:
            return i
    return -1


@njit(cache=True)
def chain(low, run, ob_top, ob_bot, at, gap_top, gap_bot, start, stop, o, h, l, c, atr, brk, zone_side, side4, hit, up, hours,
          first, last, mh, ml, fill_cost, exit_cost, discount, buffer, min_rr, wait, slip, ob, fvg, liquidity, confirm):
    """Walk the M5 bars of every leg and return its filled order, if any (columns = FIELDS), and the
    stages it reached (columns = STAGES). `mh`, `ml` and the two costs are minutes."""
    out = np.zeros((len(low), 16))
    seen = np.zeros((len(low), 7), np.int64)
    n = 0
    for z in range(len(low)):
        high, taken = run[z], 0
        touched = order = False
        confirmed = touch = low_bar = placed = gap_bar = break_bar = -1
        lowest = limit = sl = tp = zone_top = zone_bot = np.nan
        kind = target_kind = had = swept = 0
        floor = np.inf                                               # lowest low since the leg was read: it uses up the gaps
        for j in range(start[z], stop[z] + 1):
            if order:
                filled = -1
                for i in range(first[j], last[j] + 1):
                    if ml[i] + fill_cost[i] <= limit - slip:
                        filled = i
                        break
                    if mh[i] - exit_cost[i] >= tp:
                        order = False
                        break
                if filled >= 0:
                    seen[z, 6] = 1
                    row = out[n]
                    row[0], row[1], row[2], row[3], row[4], row[5], row[6] = z, filled, limit, sl, tp, target_kind, high
                    row[7], row[8], row[9], row[10] = zone_top, zone_bot, kind, swept
                    row[11], row[12], row[13], row[14], row[15] = touch, low_bar, break_bar, gap_bar, placed
                    n += 1
                    break
            if l[j] < low[z] or zone_side[j] != 1 or side4[j] != 1:
                break
            if order and j - placed >= wait:
                order = False
            if not touched:
                if h[j] > high:                                      # a new high: the pullback starts again
                    high, taken = h[j], 0
                taken |= hit[j]
                half, edge = low[z] + discount * (high - low[z]), -np.inf
                if ob and ob_top[z] <= half:
                    edge, zone_bot, kind = ob_top[z], ob_bot[z], BLOCK
                if fvg:
                    for g in range(at[z], at[z + 1]):
                        if gap_top[g] <= half and edge < gap_top[g] < floor:
                            edge, zone_bot, kind = gap_top[g], gap_bot[g], GAP
                if l[j] <= edge:
                    touched, zone_top, touch, low_bar, lowest = True, edge, j, j, l[j]
                    seen[z, 0] = 1
                floor = min(floor, l[j])
            else:
                if h[j] >= high:
                    break
                taken |= hit[j]
                if l[j] <= lowest:
                    lowest, low_bar = l[j], j
                if confirmed >= 0 and not order:                     # the bar after the break: is there an open gap?
                    f = _entry_gap(o, h, l, c, confirmed, low_bar, j)
                    if f >= 0:
                        seen[z, 3] = 1
                        price, s = l[f + 1], lowest - buffer * atr[j]
                        need, goal, what = price + min_rr * (price - s), np.inf, up.shape[0]
                        for x in range(up.shape[0]):
                            v = up[x, j]
                            if v >= need and v > h[j] and v < goal:
                                goal, what = v, x
                        if what == up.shape[0]:                      # no live level pays: the high of the leg
                            goal = high
                        if goal >= need:
                            seen[z, 4] = 1
                            if hours[j]:
                                seen[z, 5] = 1
                                order, limit, sl, tp, target_kind = True, price, s, goal, what
                                placed, gap_bar, break_bar, swept = j, f, confirmed, had
                confirmed = -1
                if taken:
                    seen[z, 1] = 1
                if not order and (brk[j] == 1 or not confirm) and (taken or not liquidity):
                    seen[z, 2] = 1
                    confirmed, had = j, taken                        # `had` = the liquidity that qualified the order
    return out[:n], seen


# ------------------------------------------------------------------ a whole market

def zone_side(m: Market, b5: Bars, tf: int, n: int):
    """Bars and structure of one timeframe, and its side as known at each M5 close."""
    x = bars(m, tf)
    st = structure(x.h, x.l, x.c, n)
    ix = np.searchsorted(x.last, b5.last, side="right") - 1
    return x, st, np.where(ix >= 0, st["side"][np.maximum(ix, 0)], 0)


def setups(m: Market, spec: dict, slip: float) -> dict:
    """Filled limit orders of one unbroken piece of M1 data, one per leg at most, in the order the
    robot would meet them. `d_*` = where each part of the structure was, in real prices and times."""
    p, rules = spec["params"], spec["rules"]
    b = bars(m, 5)
    atr, st5 = atr_sma(b.h, b.l, b.c, 14), structure(b.h, b.l, b.c, p["n5"])
    nymin, nyday, _ = ny_clock(m.t)
    named = _daily_levels(m, nymin, nyday)[:, b.first]
    at_close = ny_clock(b.t + 300.0)[0]
    hours = np.full(len(b.c), not rules["hours"])
    for a, z in KILL:
        hours |= (at_close >= a) & (at_close < z)
    frames = {tf: zone_side(m, b, tf, p["n"]) for tf in (240, 60)}
    book = {}
    for s, st, levels in ((1, st5, named[[0, 2, 4]]), (-1, mirror(st5), -named[[1, 3, 5]])):
        book[s] = pools(b.h if s > 0 else -b.l, levels, st["hi_i"], st["hi"], st["hi_prev"], atr, float(p["tol"]))
    none, parts, reached = np.zeros(len(m)), [], np.zeros(len(STAGES) + 1, np.int64)
    for s in (1, -1):
        brk5 = st5["brk"] * s
        side4 = frames[240][2] * s if rules["h4_side"] else np.ones(len(b.c), np.int64)
        for tf, (x, st, side) in frames.items():
            g = legs(*flip(x, s), st if s > 0 else mirror(st), int(p["max_age"]))
            keep = (np.diff(g["at"]) > 0) | (not rules["need_gap"])
            z0, z1 = g["at"][:-1][keep], g["at"][1:][keep]
            at = np.r_[0, np.cumsum(z1 - z0)]
            pick = np.concatenate([np.arange(u, v) for u, v in zip(z0, z1)] + [np.zeros(0, np.int64)]).astype(np.int64)
            g = {k: v[pick] if k.startswith("gap") else (at if k == "at" else v[keep]) for k, v in g.items()}
            out, seen = chain(
                g["low"], g["run"], g["ob_top"], g["ob_bot"], g["at"], g["gap_top"], g["gap_bot"],
                np.searchsorted(b.first, x.last[g["start"]] + 1), np.searchsorted(b.last, x.last[g["stop"]]), *flip(b, s), atr,
                brk5, side * s, side4, book[-s][0], book[s][1], hours, b.first, b.last, m.h if s > 0 else -m.l,
                m.l if s > 0 else -m.h, m.spr if s > 0 else none, none if s > 0 else m.spr, float(p["discount"]),
                float(p["buffer"]), float(p["min_rr"]), int(p["wait"]), float(slip), bool(rules["ob"]), bool(rules["fvg"]),
                bool(rules["liquidity"]), bool(rules["confirm"]))
            reached += np.r_[len(seen), seen.sum(0)]
            parts.append(_describe(m, b, x, g, out, s, tf))
    q = {k: np.concatenate([x[k] for x in parts]) for k in parts[0]}
    order = np.lexsort((-q["d_leg_break"], -q["d_tf"], q["j"]))       # H4 before H1, the youngest leg first
    q = {k: v[order] for k, v in q.items()}
    q["end"] = np.minimum(q["j"] + int(p["horizon"]), len(m) - 1)
    q["reached"] = reached[None, :]
    return q


def _describe(m, b, x, g, out, s, tf) -> dict:
    f = {k: out[:, i] for i, k in enumerate(FIELDS)}
    z = f["leg"].astype(np.int64)
    when = lambda k: m.t[b.first[f[k].astype(np.int64)]]
    edge, far = s * f["zone_top"], s * f["zone_bot"]
    low, high = s * g["low"][z], s * f["run"]
    return {
        "j": f["fill"].astype(np.int64), "side": np.full(len(z), s), "price": s * f["limit"], "sl": s * f["stop"],
        "tp": s * f["target"], "dist": f["limit"] - f["stop"], "d_tf": np.full(len(z), tf),
        "d_name": g["name"][z], "d_leg_start": x.t[g["b"][z]], "d_leg_break": x.t[g["k"][z]],
        "d_leg_low": np.minimum(low, high), "d_leg_high": np.maximum(low, high), "d_zone_top": np.maximum(edge, far),
        "d_zone_bot": np.minimum(edge, far), "d_zone_kind": f["zone_kind"].astype(np.int64),
        "d_taken": f["taken"].astype(np.int64), "d_target_kind": f["target_kind"].astype(np.int64), "d_touch": when("touch"),
        "d_low_bar": when("low_bar"), "d_break": when("break_bar"), "d_gap": when("gap_bar"), "d_order": when("order_bar")}
