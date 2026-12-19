"""Signal families and filters. Every array at index i uses data up to bar i only.

A value of +1 / -1 at bar i means "signal known at the close of bar i"; the engine
fills it at the next bar's open. `tests/test_no_lookahead.py` enforces this by
perturbing the future and checking that past signals do not change.
"""
from __future__ import annotations

import numpy as np
from numba import njit


@njit(cache=True)
def ema(x, n):
    out = np.empty(len(x))
    a = 2.0 / (n + 1)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = out[i - 1] + a * (x[i] - out[i - 1])
    return out


@njit(cache=True)
def rsi(c, n):
    out = np.full(len(c), 50.0)
    up = 0.0
    dn = 0.0
    a = 1.0 / n
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        up += a * ((d if d > 0 else 0.0) - up)
        dn += a * ((-d if d < 0 else 0.0) - dn)
        if i >= n:
            out[i] = 100.0 if dn == 0 else 100.0 - 100.0 / (1.0 + up / dn)
    return out


@njit(cache=True)
def roll_max(x, n):
    """Max of x[i-n+1 .. i] (inclusive window ending at i)."""
    out = np.empty(len(x))
    for i in range(len(x)):
        j0 = i - n + 1 if i - n + 1 > 0 else 0
        m = x[j0]
        for j in range(j0 + 1, i + 1):
            if x[j] > m:
                m = x[j]
        out[i] = m
    return out


@njit(cache=True)
def roll_min(x, n):
    out = np.empty(len(x))
    for i in range(len(x)):
        j0 = i - n + 1 if i - n + 1 > 0 else 0
        m = x[j0]
        for j in range(j0 + 1, i + 1):
            if x[j] < m:
                m = x[j]
        out[i] = m
    return out


@njit(cache=True)
def roll_mean(x, n):
    out = np.empty(len(x))
    s = 0.0
    for i in range(len(x)):
        s += x[i]
        if i >= n:
            s -= x[i - n]
        out[i] = s / (i + 1 if i < n else n)
    return out


@njit(cache=True)
def roll_std(x, n):
    out = np.zeros(len(x))
    s = 0.0
    s2 = 0.0
    for i in range(len(x)):
        s += x[i]
        s2 += x[i] * x[i]
        if i >= n:
            s -= x[i - n]
            s2 -= x[i - n] * x[i - n]
        m = n if i >= n else i + 1
        v = s2 / m - (s / m) ** 2
        out[i] = np.sqrt(v) if v > 0 else 0.0
    return out


# ------------------------------------------------------------------ families

def swing_reversal(o, h, l, c, p):
    """Fractal pivot of `swing_n` bars each side, confirmed `swing_n` bars later,
    with wick rejection and RSI exhaustion measured on the pivot bar."""
    n = int(p["swing_n"])
    w = 2 * n + 1
    lo_w, hi_w = roll_min(l, w), roll_max(h, w)
    r = rsi(c, int(p["rsi_len"]))
    rng = np.maximum(h - l, 1e-12)
    low_wick = (np.minimum(o, c) - l) / rng
    up_wick = (h - np.maximum(o, c)) / rng
    sig = np.zeros(len(c), dtype=np.int8)
    piv = np.arange(len(c)) - n
    ok = piv >= n
    pj = np.where(ok, piv, 0)
    is_low = ok & (l[pj] == lo_w) & (low_wick[pj] >= p["wick"]) & (r[pj] <= p["rsi_lo"])
    is_high = ok & (h[pj] == hi_w) & (up_wick[pj] >= p["wick"]) & (r[pj] >= 100 - p["rsi_lo"])
    sig[is_low] = 1
    sig[is_high & ~is_low] = -1
    return sig


def breakout(o, h, l, c, p):
    n = int(p["lookback"])
    hh = np.concatenate([[np.inf], roll_max(h, n)[:-1]])
    ll = np.concatenate([[-np.inf], roll_min(l, n)[:-1]])
    sig = np.zeros(len(c), dtype=np.int8)
    sig[c > hh] = 1
    sig[c < ll] = -1
    return sig


def trend_pullback(o, h, l, c, p):
    f, s = ema(c, int(p["fast"])), ema(c, int(p["slow"]))
    prev_c = np.concatenate([[c[0]], c[:-1]])
    prev_f = np.concatenate([[f[0]], f[:-1]])
    sig = np.zeros(len(c), dtype=np.int8)
    sig[(f > s) & (prev_c <= prev_f) & (c > f)] = 1
    sig[(f < s) & (prev_c >= prev_f) & (c < f)] = -1
    return sig


def mean_revert(o, h, l, c, p):
    n = int(p["bb_len"])
    m, sd = roll_mean(c, n), roll_std(c, n)
    r = rsi(c, int(p["rsi_len"]))
    sig = np.zeros(len(c), dtype=np.int8)
    sig[(c < m - p["bb_k"] * sd) & (r <= p["rsi_lo"])] = 1
    sig[(c > m + p["bb_k"] * sd) & (r >= 100 - p["rsi_lo"])] = -1
    return sig


@njit(cache=True)
def _orb(h, l, c, minute_of_day, day, start_min, length):
    sig = np.zeros(len(c), dtype=np.int8)
    cur = -1
    hi = -1e18
    lo = 1e18
    fired = False
    for i in range(len(c)):
        if day[i] != cur:
            cur = day[i]
            hi = -1e18
            lo = 1e18
            fired = False
        m = minute_of_day[i]
        if start_min <= m < start_min + length:
            hi = max(hi, h[i])
            lo = min(lo, l[i])
        elif m >= start_min + length and not fired and hi > -1e17:
            if c[i] > hi:
                sig[i] = 1
                fired = True
            elif c[i] < lo:
                sig[i] = -1
                fired = True
    return sig


def orb(o, h, l, c, p, minute_of_day, day):
    return _orb(h, l, c, minute_of_day, day, int(p["start_min"]), int(p["length"]))


@njit(cache=True)
def _drift(minute_of_day, entry_min, side):
    sig = np.zeros(len(minute_of_day), dtype=np.int8)
    for i in range(len(minute_of_day)):
        if minute_of_day[i] == entry_min:
            sig[i] = side
    return sig


def session_drift(o, h, l, c, p, minute_of_day, day):
    """Calendar effect, not a price pattern: signal on the bar that opens at `entry_min`
    UTC (fill at the next bar), hold for the spec's time stop. Literature: gold's
    overnight return positive, day-session return negative (Blose & Gondhalekar 2014,
    Applied Economics Letters; Blose, Gondhalekar & Kort 2018, J. Economics and Finance),
    weaker in recent years."""
    return _drift(minute_of_day, int(p["entry_min"]), int(p["side"]))


FAMILIES = {
    "swing_reversal": swing_reversal,
    "breakout": breakout,
    "trend_pullback": trend_pullback,
    "mean_revert": mean_revert,
    "orb": orb,
    "session_drift": session_drift,
}


def apply_filters(sig, c, atr, hour, weekday, f, tf: int = 1):
    """Zero out signals that fail the filters. All inputs known at bar close.
    The ATR regime is measured against the mean ATR of the last day (1440 / tf bars)."""
    out = sig.copy()
    h0, h1 = f.get("session", [0, 24])
    in_sess = (hour >= h0) & (hour < h1) if h0 < h1 else (hour >= h0) | (hour < h1)
    out[~in_sess] = 0
    days = f.get("weekdays", [0, 1, 2, 3, 4, 6])
    out[~np.isin(weekday, days)] = 0
    tl = int(f.get("trend_len", 0))
    if tl > 0:
        t = ema(c, tl)
        out[(out > 0) & (c < t)] = 0
        out[(out < 0) & (c > t)] = 0
    lo, hi = f.get("atr_regime", [0.0, 99.0])
    if lo > 0 or hi < 99:
        base = roll_mean(atr, max(2, 1440 // tf))
        ratio = atr / np.maximum(base, 1e-12)
        out[(ratio < lo) | (ratio > hi)] = 0
    return out
