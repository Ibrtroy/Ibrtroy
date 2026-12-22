"""SMC concepts as exact, causal rules, and a placebo test for each one.

Definitions are frozen in specs/smc_parts_v1.json. Everything is computed on closed bars of
one timeframe; an event at bar k is known when bar k closes and is traded at the next open.

- Swing: extreme of n bars on each side (a tie does not disqualify), known n closes later.
- Sweep: the wick passes a live level by sweep_atr x ATR and the bar closes back inside.
- Break: a close beyond the live swing. With the running trend = BOS, against it = CHoCH.
- A level dies when it is swept or when a bar closes beyond it.
- Order block: full range of the last opposite candle before a break, known at the break.
- Fair value gap: bar 1 high < bar 3 low with a bullish middle bar (mirror for bearish),
  known at the third close.
- Zone events: the first bar that trades into the zone and does not close through it.
- Filters: H4 trend by close, discount/premium of the last H4 swing range, kill zones.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from numba import njit

from .market import Market, resample
from .smc import _daily_levels, h4_state, ny_clock

BOS, CHOCH = 1, 2
TRIGGERS = ("sweep_swing", "sweep_level", "bos", "choch", "ob_touch", "fvg_touch")
FILTERS = ("trend", "discount", "killzone")
PARAMS = {"n": 5, "sweep_atr": 0.15, "atr_len": 14, "ob_back": 20, "max_age": 100}
KILL = ((120, 300), (420, 600))        # 02:00-05:00 and 07:00-10:00 New York
NY_TO_SERVER = 7 * 3600                # broker time UTC+2, UTC+3 in the American summer


# ------------------------------------------------------------------ bar-level rules

@njit(cache=True)
def atr_sma(h, l, c, n=14):
    """Mean of the last n true ranges (MT5 iATR). NaN until n of them exist."""
    m = len(c)
    out = np.full(m, np.nan)
    tr = np.zeros(m)
    s = 0.0
    for i in range(1, m):
        tr[i] = max(h[i], c[i - 1]) - min(l[i], c[i - 1])
        s += tr[i]
        if i > n:
            s -= tr[i - n]
        if i >= n:
            out[i] = s / n
    return out


@njit(cache=True)
def _structure(o, h, l, c, atr, n, sweep_atr, ob_back):
    m = len(c)
    sweep = np.zeros(m, np.int64)
    brk = np.zeros(m, np.int64)
    kind = np.zeros(m, np.int64)
    ob = np.full(m, -1, np.int64)
    hi = np.full(m, np.nan)            # live swing levels after each close
    lo = np.full(m, np.nan)
    H = np.nan
    L = np.nan
    state = 0
    for k in range(m):
        up = h[k] > H + sweep_atr * atr[k] and c[k] < H        # comparisons with NaN are False
        dn = l[k] < L - sweep_atr * atr[k] and c[k] > L
        if up and dn:
            H = L = np.nan                                     # took both sides: no direction
        elif up:
            sweep[k] = -1
            H = np.nan
        elif dn:
            sweep[k] = 1
            L = np.nan
        side = 0
        if c[k] > H:
            side = 1
            H = np.nan
        elif c[k] < L:
            side = -1
            L = np.nan
        if side != 0:
            brk[k] = side
            kind[k] = 0 if state == 0 else (1 if state == side else 2)
            state = side
            for j in range(k - 1, max(-1, k - 1 - ob_back), -1):
                if (c[j] - o[j]) * side < 0:
                    ob[k] = j
                    break
        q = k - n
        if q >= n:
            ish = True
            isl = True
            for r in range(1, n + 1):
                if h[q - r] > h[q] or h[q + r] > h[q]:
                    ish = False
                if l[q - r] < l[q] or l[q + r] < l[q]:
                    isl = False
            if ish:
                H = h[q]
            if isl:
                L = l[q]
        hi[k] = H
        lo[k] = L
    return sweep, brk, kind, ob, hi, lo


def structure(o, h, l, c, atr, n, sweep_atr, ob_back):
    keys = ("sweep", "brk", "kind", "ob", "hi", "lo")
    return dict(zip(keys, _structure(o, h, l, c, atr, n, sweep_atr, ob_back)))


@njit(cache=True)
def level_sweeps(h, l, c, atr, lv, sweep_atr):
    """Sweeps of levels known at each bar's open. Rows of lv: high, low, high, low, ..."""
    nl, m = lv.shape
    out = np.zeros(m, np.int64)
    cur = np.full(nl, np.nan)
    dead = np.zeros(nl, np.bool_)
    for k in range(m):
        up = False
        dn = False
        for j in range(nl):
            v = lv[j, k]
            if not (v == cur[j] or (np.isnan(v) and np.isnan(cur[j]))):
                cur[j] = v
                dead[j] = False
            if dead[j] or np.isnan(v):
                continue
            if j % 2 == 0:
                if h[k] > v + sweep_atr * atr[k] and c[k] < v:
                    up = True
                    dead[j] = True
                elif c[k] > v:
                    dead[j] = True
            else:
                if l[k] < v - sweep_atr * atr[k] and c[k] > v:
                    dn = True
                    dead[j] = True
                elif c[k] < v:
                    dead[j] = True
        if up != dn:
            out[k] = -1 if up else 1
    return out


def _zones(kc, side, top, bot):
    return {"kc": kc.astype(np.int64), "side": side.astype(np.int64), "top": top.astype(float),
            "bot": bot.astype(float)}


def order_blocks(o, h, l, c, st):
    """Zones created by BOS and CHoCH. A block that price has not left at the break is skipped."""
    k = np.flatnonzero((st["kind"] > 0) & (st["ob"] >= 0))
    j, side = st["ob"][k], st["brk"][k]
    top, bot = h[j], l[j]
    away = np.where(side > 0, c[k] > top, c[k] < bot)
    return _zones(k[away], side[away], top[away], bot[away])


def fair_value_gaps(o, h, l, c):
    k = np.arange(2, len(c))
    up = (h[k - 2] < l[k]) & (c[k - 1] > o[k - 1])
    dn = (l[k - 2] > h[k]) & (c[k - 1] < o[k - 1])
    side = np.where(up, 1, -1)
    top = np.where(up, l[k], l[k - 2])
    bot = np.where(up, h[k - 2], h[k])
    sel = up | dn
    return _zones(k[sel], side[sel], top[sel], bot[sel])


@njit(cache=True)
def first_touch(h, l, c, kc, side, top, bot, max_age):
    """Bar of the first trade into each zone, or -1 (never, too old, or closed through it)."""
    out = np.full(len(kc), -1, np.int64)
    m = len(c)
    for z in range(len(kc)):
        for k in range(kc[z] + 1, min(m, kc[z] + max_age + 1)):
            if side[z] > 0:
                if l[k] <= top[z]:
                    if c[k] >= bot[z]:
                        out[z] = k
                    break
            elif h[k] >= bot[z]:
                if c[k] <= top[z]:
                    out[z] = k
                break
    return out


# ------------------------------------------------------------------ frames and events

@dataclass
class Frame:
    """One timeframe of a market plus everything known at each bar's close."""
    m: Market
    tf: int
    t: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    atr: np.ndarray
    first: np.ndarray          # M1 index of the bar's first and last minute
    last: np.ndarray
    nymin: np.ndarray          # New York minute of the day when the bar closes
    levels: np.ndarray         # Asia high/low, previous day high/low known at the bar's open
    trend: np.ndarray          # H4 state at the last closed H4 bar
    sh: np.ndarray             # last confirmed H4 swing high, swing low and their middle
    sl: np.ndarray
    mid: np.ndarray
    kill: np.ndarray

    def __len__(self):
        return len(self.c)


@dataclass
class Events:
    k: np.ndarray
    side: np.ndarray
    kc: np.ndarray             # creation bar of the zone, -1 for candle events
    top: np.ndarray
    bot: np.ndarray


def frame(m: Market, tf: int, h4_n: int = 2, server: bool = False) -> Frame:
    """Closed bars of one timeframe. `server` cuts candles and days on the clock most gold brokers
    show (midnight = 17:00 New York) in place of UTC; Frame.t is then that clock."""
    m1min, m1day, _ = ny_clock(m.t)
    g = replace(m, t=(m1day * 86400 + m1min * 60 + NY_TO_SERVER).astype(float)) if server else m
    key = g.t.astype(np.int64) // (60 * tf)
    first = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    last = np.r_[first[1:], len(key)] - 1
    b = resample(g, tf)
    close_t = b.t + 60.0 * tf
    nymin = ((close_t - NY_TO_SERVER) % 86400 // 60).astype(np.int64) if server else ny_clock(close_t)[0]
    levels = _daily_levels(g, m1min, m1day)[:4, first]
    b4 = resample(g, 240)
    tr, sh, sl = h4_state(b4.h, b4.l, b4.c, h4_n)
    ix = np.searchsorted(b4.t + 14400.0, close_t, side="right") - 1
    ok, ix = ix >= 0, np.maximum(ix, 0)
    sh, sl = np.where(ok, sh[ix], np.nan), np.where(ok, sl[ix], np.nan)
    kill = np.zeros(len(b), bool)
    for a, z in KILL:
        kill |= (nymin >= a) & (nymin < z)
    return Frame(m, tf, b.t, b.o, b.h, b.l, b.c, atr_sma(b.h, b.l, b.c, PARAMS["atr_len"]), first, last,
                 nymin, levels, np.where(ok, tr[ix], 0), sh, sl, (sh + sl) / 2, kill)


def _unique(k, side, kc, top, bot):
    """One event per bar and side: the youngest zone wins."""
    order = np.lexsort((-kc, side, k))
    k, side, kc, top, bot = (x[order] for x in (k, side, kc, top, bot))
    keep = np.r_[True, (k[1:] != k[:-1]) | (side[1:] != side[:-1])] if len(k) else np.zeros(0, bool)
    return Events(k[keep], side[keep], kc[keep], top[keep], bot[keep])


def zones(f: Frame, name: str, p: dict = PARAMS) -> dict:
    if name == "ob_touch":
        return order_blocks(f.o, f.h, f.l, f.c, structure(f.o, f.h, f.l, f.c, f.atr, p["n"], p["sweep_atr"],
                                                          p["ob_back"]))
    return fair_value_gaps(f.o, f.h, f.l, f.c)


def events(f: Frame, p: dict = PARAMS) -> dict[str, Events]:
    st = structure(f.o, f.h, f.l, f.c, f.atr, p["n"], p["sweep_atr"], p["ob_back"])

    def candle(arr):
        k = np.flatnonzero(arr)
        nan = np.full(len(k), np.nan)
        return Events(k, arr[k].astype(np.int64), np.full(len(k), -1), nan, nan)

    out = {"sweep_swing": candle(st["sweep"]),
           "sweep_level": candle(level_sweeps(f.h, f.l, f.c, f.atr, f.levels, p["sweep_atr"])),
           "bos": candle(np.where(st["kind"] == BOS, st["brk"], 0)),
           "choch": candle(np.where(st["kind"] == CHOCH, st["brk"], 0))}
    for name in ("ob_touch", "fvg_touch"):
        z = zones(f, name, p)
        k = first_touch(f.h, f.l, f.c, z["kc"], z["side"], z["top"], z["bot"], p["max_age"])
        hit = k >= 0
        out[name] = _unique(k[hit], z["side"][hit], z["kc"][hit], z["top"][hit], z["bot"][hit])
    return out


def filter_flags(f: Frame, k, side) -> dict[str, np.ndarray]:
    """1 = the filter agrees, 0 = it does not, NaN = not known yet."""
    tr = f.trend[k]
    d = side * (f.mid[k] - f.c[k])
    return {"trend": np.where(tr == 0, np.nan, (tr == side).astype(float)),
            "discount": np.where(np.isnan(d), np.nan, (d > 0).astype(float)),
            "killzone": f.kill[k].astype(float)}
