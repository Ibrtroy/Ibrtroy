"""S3 and S4: two complete confluence strategies, published with numbers in
github.com/Yousuf6273/smc-backtester (commit 35635aa, configs ob_fvg_ote_ny and sweep_choch_discount).

Written from the published definitions; that repository has no licence, so its code is neither copied
nor run. One timeframe, H1 bars in UTC. All of it is known when a bar closes, the order goes in at the
next open. Frozen in specs/smc_confluence_v1.json.

- Swing: strictly beyond n bars on each side, known n closes later. Labels HH/HL and LH/LL set the trend.
- Break: a close beyond the last swing, once per swing. With the trend = BOS, otherwise CHoCH.
- Order block: last opposite candle within max_gap bars before the latest displacement candle (body of
  body_atr x ATR) of the leg that broke, full range, known at the break.
- Zones signal on their first visit that does not close through them, up to max_age bars.
- OTE: a close 62-79% back into the leg between the last two swings.
- Sweep: a wick through yesterday's extreme, the finished session's extreme or equal highs/lows, close back inside.
- A setup needs every part within `window` bars, inside a kill zone (UTC, by the bar's open).
"""
from __future__ import annotations

import numpy as np
from numba import njit

from . import smc_parts as sp
from .market import Market

EXITS = {"buffer": 0.1, "stop_atr": 1.5, "rr": 2.0, "hold": 48}
PARAMS = {
    "ob_fvg_ote": {"n": 5, "window": 5, "body_atr": 1.5, "max_gap": 3, "max_age": 300, "lo_pct": 0.62, "hi_pct": 0.79,
                   **EXITS},
    "sweep_choch": {"n": 5, "window": 6, "tol_atr": 0.25, "min_rr": 1.5, **EXITS},
}
KILL_HOURS = (7, 8, 9, 12, 13, 14)
SESSION_STARTS = (7, 12, 21)           # London, New York, after hours; Asia starts the day


@njit(cache=True)
def atr_wilder(h, l, c, n=14):
    out = np.full(len(c), np.nan)
    a = h[0] - l[0]
    for i in range(len(c)):
        if i:
            a += (max(h[i], c[i - 1]) - min(l[i], c[i - 1]) - a) / n
        if i >= n - 1:
            out[i] = a
    return out


@njit(cache=True)
def _structure(h, l, c, n):
    m = len(c)
    bos, choch, trend = np.zeros(m, np.int64), np.zeros(m, np.int64), np.zeros(m, np.int64)
    hi, lo = np.full(m, np.nan), np.full(m, np.nan)
    hi_i, lo_i = np.full(m, -1, np.int64), np.full(m, -1, np.int64)
    H = L = np.nan
    Hi = Li = -1
    up = dn = state = 0                                        # +1 higher, -1 lower than the swing before
    live_h = live_l = False
    for k in range(m):
        q = k - n
        if q >= n:
            top = bot = True
            for r in range(1, n + 1):
                if h[q - r] >= h[q] or h[q + r] >= h[q]:
                    top = False
                if l[q - r] <= l[q] or l[q + r] <= l[q]:
                    bot = False
            if top:
                if Hi >= 0:
                    up = 1 if h[q] > H else -1
                H, Hi, live_h = h[q], q, True
            if bot:
                if Li >= 0:
                    dn = 1 if l[q] > L else -1
                L, Li, live_l = l[q], q, True
        if up != 0 and up == dn:
            state = up
        if live_h and c[k] > H:
            live_h = False
            if state == 1:
                bos[k] = 1
            else:
                choch[k] = 1
            state = 1
        if live_l and c[k] < L:
            live_l = False
            if state == -1:
                bos[k] = -1
            else:
                choch[k] = -1
            state = -1
        trend[k], hi[k], lo[k], hi_i[k], lo_i[k] = state, H, L, Hi, Li
    return bos, choch, trend, hi, lo, hi_i, lo_i


def structure(h, l, c, n):
    return dict(zip(("bos", "choch", "trend", "hi", "lo", "hi_i", "lo_i"), _structure(h, l, c, int(n))))


def _zones(kc, side, top, bot):
    return {"kc": np.array(kc, np.int64), "side": np.array(side, np.int64), "top": np.array(top, float),
            "bot": np.array(bot, float)}


def order_blocks(o, h, l, c, atr, st, body_atr, max_gap):
    colour, strong = np.sign(c - o), np.abs(c - o) >= body_atr * atr       # NaN ATR compares False
    found = {}
    for k in np.flatnonzero((st["bos"] != 0) | (st["choch"] != 0)):
        d = int(st["bos"][k] or st["choch"][k])
        start = int((st["lo_i"] if d > 0 else st["hi_i"])[k])
        leg = slice(start + 1, k + 1)
        push = np.flatnonzero(strong[leg] & (colour[leg] == d))
        if start < 0 or not len(push):
            continue
        j = start + 1 + int(push[-1])
        back = np.arange(j - 1, max(start - 1, j - int(max_gap), 0) - 1, -1)
        other = np.flatnonzero(colour[back] != d)
        if len(other) and colour[back[other[0]]] == -d:
            found.setdefault((int(back[other[0]]), d), int(k))             # one zone per candle, the first break counts
    q = [x[0] for x in found]
    return _zones(list(found.values()), [x[1] for x in found], h[q], l[q])


def gaps(h, l):
    k = np.arange(2, len(h))
    up, dn = l[k] > h[k - 2], h[k] < l[k - 2]
    sel = up | dn
    return _zones(k[sel], np.where(up, 1, -1)[sel], np.where(up, l[k], l[k - 2])[sel], np.where(up, h[k - 2], h[k])[sel])


@njit(cache=True)
def _visits(h, l, c, kc, side, top, bot, max_age):
    """First visit of each zone, and after a close through it the first return from the far side."""
    first, again = np.full(len(kc), -1, np.int64), np.full(len(kc), -1, np.int64)
    for z in range(len(kc)):
        buy, failed = side[z] > 0, False
        for k in range(kc[z] + 1, min(len(c), kc[z] + max_age + 1)):
            above, below = c[k] > top[z], c[k] < bot[z]
            from_above, from_below = l[k] <= top[z], h[k] >= bot[z]
            if failed:
                if above if buy else below:
                    break
                if from_below if buy else from_above:
                    again[z] = k
                    break
            elif below if buy else above:
                failed = True
            elif first[z] < 0 and (from_above if buy else from_below):
                first[z] = k
    return first, again


def visits(h, l, c, z, max_age):
    """Per bar: first visit of a buy zone, of a sell zone, and the bounds of the zone touched. The
    published code also records the bounds when a failed zone is retested, which can move a stop."""
    first, again = _visits(h, l, c, z["kc"], z["side"], z["top"], z["bot"], int(round(max_age)))
    long, short = np.zeros(len(c), bool), np.zeros(len(c), bool)
    long[first[(first >= 0) & (z["side"] > 0)]] = True
    short[first[(first >= 0) & (z["side"] < 0)]] = True
    top, bot = np.full(len(c), np.nan), np.full(len(c), np.nan)
    a, b = np.flatnonzero(first >= 0), np.flatnonzero(again >= 0)
    who, k = np.r_[a, b], np.r_[first[a], again[b]]
    order = np.argsort(who, kind="stable")                                 # the youngest zone is written last
    top[k[order]], bot[k[order]] = z["top"][who[order]], z["bot"][who[order]]
    return long, short, top, bot


def retracement(c, hi, lo, hi_i, lo_i, lo_pct, hi_pct):
    r = hi - lo
    up = (r > 0) & (hi_i > lo_i)
    dn = (r > 0) & ~up
    top = np.where(up, hi - lo_pct * r, np.where(dn, lo + hi_pct * r, np.nan))
    bot = np.where(up, hi - hi_pct * r, np.where(dn, lo + lo_pct * r, np.nan))
    inside = (bot <= c) & (c <= top)
    return up & inside, dn & inside, top, bot


def _finished(change, h, l):
    """High and low of the block of bars before the current one."""
    first = np.flatnonzero(change)
    hi, lo, i = np.maximum.reduceat(h, first), np.minimum.reduceat(l, first), np.cumsum(change) - 1
    return np.r_[np.nan, hi[:-1]][i], np.r_[np.nan, lo[:-1]][i]


def _equal(price, pivot, tol):
    """Mean of two consecutive swings within tol, usable from the bar after the second is confirmed."""
    new = np.flatnonzero(np.diff(pivot, prepend=-1))
    a, b = price[new[:-1]], price[new[1:]]
    near = np.abs(b - a) <= tol[new[1:]]
    level = np.full(len(price), np.nan)
    level[new[1:][near]] = (a[near] + b[near]) / 2
    return np.r_[np.nan, _carry(level, len(level))[:-1]]


def sweeps(t, h, l, c, atr, st, tol_atr):
    day = t // 86400
    session = np.searchsorted(SESSION_STARTS, t % 86400 // 3600, side="right")
    change = lambda x: np.r_[True, x[1:] != x[:-1]]
    tol = tol_atr * np.nan_to_num(atr)
    (dh, dl), (sh, sl) = _finished(change(day), h, l), _finished(change(session), h, l)
    long = np.any([(l < x) & (c > x) for x in (dl, sl, _equal(st["lo"], st["lo_i"], tol))], axis=0)
    short = np.any([(h > x) & (c < x) for x in (dh, sh, _equal(st["hi"], st["hi_i"], tol))], axis=0)
    return long, short


def _carry(x, w):
    """Last known value, for at most w bars counting its own."""
    i = np.arange(len(x))
    last = np.maximum.accumulate(np.where(np.isnan(x), -w, i))
    return np.where(i - last < w, x[np.maximum(last, 0)], np.nan)


def _recent(x, w):
    return np.isfinite(_carry(np.where(x, 1.0, np.nan), w))


def bars(t, o, h, l, c, spec) -> dict:
    """Everything the strategy knows at each close: which parts fired, the side, the stop zone, the swings."""
    p, w = spec["params"], int(spec["params"]["window"])
    atr, st = atr_wilder(h, l, c), structure(h, l, c, p["n"])
    allow = [np.isin(t % 86400 // 3600, KILL_HOURS)] * 2
    if spec["rules"] == "ob_fvg_ote":
        blocks = order_blocks(o, h, l, c, atr, st, p["body_atr"], p["max_gap"])
        part = {"ob": visits(h, l, c, blocks, p["max_age"]), "fvg": visits(h, l, c, gaps(h, l), p["max_age"]),
                "ote": retracement(c, st["hi"], st["lo"], st["hi_i"], st["lo_i"], p["lo_pct"], p["hi_pct"])}
        top = np.fmax.reduce([_carry(x[2], w) for x in part.values()])     # the widest of the zones in play
        bot = np.fmin.reduce([_carry(x[3], w) for x in part.values()])
    else:
        r = st["hi"] - st["lo"]
        pos = (c - st["lo"]) / np.where(r == 0, np.nan, r)
        allow = [allow[0] & (pos < 0.5), allow[1] & (pos > 0.5)]
        part = {"sweep": sweeps(t, h, l, c, atr, st, p["tol_atr"]), "choch": (st["choch"] > 0, st["choch"] < 0)}
        top, bot = st["hi"], st["lo"]
    long, short = (np.all([_recent(x[s], w) for x in part.values()], axis=0) & allow[s] for s in (0, 1))
    return {"atr": atr, "fired": {k: x[:2] for k, x in part.items()}, "side": np.where(long, 1, np.where(short, -1, 0)),
            "top": top, "bot": bot, "hi": st["hi"], "lo": st["lo"]}


def signals(m: Market, spec: dict):
    """Orders for smc_exec: entry minute, side, stop, target, planned distance, minute of the time exit."""
    p, f, hold = spec["params"], sp.frame(m, spec["tf"]), int(round(spec["params"]["hold"]))
    b = bars(f.t, f.o, f.h, f.l, f.c, spec)
    k = np.flatnonzero((b["side"][:-1] != 0) & (b["atr"][:-1] > 0))
    side, j, a = b["side"][k], f.first[k + 1], b["atr"][k]
    quote = m.o[j] + np.where(side > 0, m.spr[j], 0.0)
    edge = np.where(side > 0, b["bot"][k], b["top"][k])
    sl = np.where((quote - edge) * side > 0, edge - side * p["buffer"] * a, quote - side * p["stop_atr"] * a)
    dist = (quote - sl) * side
    gain = p["rr"] * dist
    if "min_rr" in p:                                                      # the opposite swing, if it pays enough
        far = (np.where(side > 0, b["hi"][k], b["lo"][k]) - quote) * side
        gain = np.where(far >= p["min_rr"] * dist, far, gain)
    ends = np.r_[f.first, np.full(hold + 2, len(m) - 1)]
    return j, side, sl, quote + side * gain, dist, ends[k + 1 + hold]
