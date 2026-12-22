"""SMC Gold (MQL5 CodeBase 77639, Ali Rajput, open source) as a fast engine, default inputs.

M15 logic, once per closed bar and only while flat, exactly as in the published source:
swing (5 bars each side) -> wick beyond it by 0.15 ATR that closes back -> with the H1 EMA50 trend
-> a close through the sweep bar's body within 3 bars -> market entry, stop 0.10 ATR behind the
wick, target 2R. tests/ref_smc_gold.py is a slow line-by-line port; the two must agree trade by trade.

Research settings (specs/smc_published_v1.json): size = 1% of the STARTING equity over the planned
stop with unrounded volume, so dollars and R tell the same story; data is cut at holes longer than
4.5 days and at New Year (zones are rescaled per year), and each piece starts with 50 H1 closes of
EMA warm-up and no trades. Fill: next M15 open, spread and slip against the trade; the stop pays
slip, the target does not; the stop comes first inside a minute.
"""
from __future__ import annotations

import copy

import numpy as np
from numba import njit

from .engine import stats
from .market import Market
from .smc import ny_clock, r_stats
from .smc_parts import atr_sma

DEFAULTS = {"lookback": 5, "confirm_bars": 3, "atr_len": 14, "sweep_atr": 0.15, "sl_buf": 0.10, "min_sl": 0.50,
            "min_confirm": 0.30, "ema": 50, "rr": 2.0, "max_spread": 0.60, "sl_spreads": 3.0, "min_gap": 0.05}
KEYS = tuple(DEFAULTS)
EXIT = {1: "tp", 2: "sl", 5: "end"}
VETO = ("sweeps", "against_trend", "expired", "confirmed", "weak_bar", "market_closing", "spread", "stop_too_close")
MAX_HOLE = 4.5 * 86400


def make_spec(symbol="XAUUSD", tf=15, **over) -> dict:
    """`tf` is the chart the expert sits on, in minutes. The author's is M15."""
    s = {"family": "smc_gold", "symbol": symbol, "source": "MQL5 CodeBase 77639, default inputs, M15",
         "params": dict(DEFAULTS, **over)}
    if tf != 15:
        s.update(tf=tf, source=f"MQL5 CodeBase 77639, default inputs, on a {tf}-minute chart")
    return s


def variant(spec, **over):
    s = copy.deepcopy(spec)
    s["params"].update(over)
    return s


def segments(t) -> np.ndarray:
    """Starts of the independent pieces of a market, plus its length."""
    year = t.astype(np.int64).astype("datetime64[s]").astype("datetime64[Y]").astype(np.int64)
    cut = np.flatnonzero((np.diff(t) > MAX_HOLE) | (np.diff(year) != 0)) + 1
    return np.r_[0, cut, len(t)]


@njit(cache=True)
def ema_known(t_open, close, n):
    """H1 EMA of the last closed hour at each bar open. NaN until n hours have closed."""
    out = np.full(len(close), np.nan)
    e, total, hours = np.nan, 0.0, 0
    for k in range(1, len(close)):
        if t_open[k] // 3600 != t_open[k - 1] // 3600:
            hours += 1
            if hours < n:
                total += close[k - 1]
            elif hours == n:
                e = (total + close[k - 1]) / n
            else:
                e += (close[k - 1] - e) * 2.0 / (n + 1)
        out[k] = e
    return out


@njit(cache=True)
def _run(t, o, h, l, c, spr, nymin, seg, bar, p, risk_usd, slip, delay, contract):
    (lookback, confirm_bars, atr_len, sweep_atr, sl_buf, min_sl, min_confirm, ema_len, rr, max_spread, sl_spreads,
     min_gap) = p
    L = int(lookback)
    rec = np.zeros((len(c) // 15 + 2, 10))
    veto = np.zeros(8, np.int64)
    n_rec = 0
    for s in range(len(seg) - 1):
        a0, a1 = seg[s], seg[s + 1]
        # chart bars of this piece
        first = np.empty(a1 - a0 + 1, np.int64)
        K = 0
        for i in range(a0, a1):
            if i == a0 or t[i] // bar != t[i - 1] // bar:
                first[K] = i
                K += 1
        first[K] = a1
        O, H, LO, C = np.empty(K), np.empty(K), np.empty(K), np.empty(K)
        for k in range(K):
            x, y = first[k], first[k + 1]
            O[k], C[k], H[k], LO[k] = o[x], c[y - 1], h[x:y].max(), l[x:y].min()
        atr = atr_sma(H, LO, C, int(atr_len))
        ema = ema_known(t[first[:K]], C, int(ema_len))
        swing_hi = swing_lo = np.nan
        wait, is_buy, ob_hi, ob_lo, wick = -1, False, 0.0, 0.0, 0.0        # wait < 0: no setup pending
        side, ent, sl, tp, qty, opened, mae, cost = 0, 0.0, 0.0, 0.0, 0.0, 0, 0.0, 0.0
        order_at, o_side, o_sl, o_qty = -1, 0, 0.0, 0.0
        for k in range(K):
            for i in range(first[k], first[k + 1]):
                # ---- the server sees the open first: gap exits
                why, px = 0, 0.0
                if side != 0:
                    x = o[i] if side > 0 else o[i] + spr[i]
                    if (x - sl) * side <= 0:
                        why, px = 2, x - side * slip
                    elif (x - tp) * side >= 0:
                        why, px = 1, tp
                    elif i == a1 - 1:
                        why, px = 5, x - side * slip
                    if (x - ent) * side * qty < mae:
                        mae = (x - ent) * side * qty
                if why == 0 and i < a1 - 1:
                    # ---- the expert: once per bar, only while flat
                    if i == first[k] and side == 0 and order_at < 0:
                        b = k - 1
                        if k >= 2 * L + 4:
                            q = k - (L + 1)
                            ish = isl = True
                            for r in range(1, L + 1):
                                if H[q - r] > H[q] or H[q + r] > H[q]:
                                    ish = False
                                if LO[q - r] < LO[q] or LO[q + r] < LO[q]:
                                    isl = False
                            if ish:
                                swing_hi = H[q]
                            if isl:
                                swing_lo = LO[q]
                        if wait >= 0:
                            wait += 1
                            if wait > confirm_bars:
                                wait = -1
                                veto[2] += 1
                            elif (C[b] > ob_hi) if is_buy else (C[b] < ob_lo):
                                wait = -1
                                veto[3] += 1
                                A = atr[b]
                                x = o[i] + spr[i] if is_buy else o[i]
                                d = x - (wick - sl_buf * A) if is_buy else (wick + sl_buf * A) - x
                                if H[b] - LO[b] < min_confirm * A:
                                    veto[4] += 1
                                elif 1005 <= nymin[i] < 1080:
                                    veto[5] += 1
                                elif spr[i] > max_spread:
                                    veto[6] += 1
                                elif d < min_sl * A or d < sl_spreads * spr[i]:
                                    veto[7] += 1
                                else:
                                    order_at, o_side = i + delay, 1 if is_buy else -1
                                    o_sl, o_qty = x - d * o_side, risk_usd / d
                        elif k > 0 and atr[b] > 0:
                            A = atr[b]
                            hit = 0
                            if H[b] > swing_hi + sweep_atr * A and C[b] < swing_hi:
                                hit, swing_hi = -1, np.nan
                            elif LO[b] < swing_lo - sweep_atr * A and C[b] > swing_lo:
                                hit, swing_lo = 1, np.nan
                            if hit != 0:
                                veto[0] += 1
                                if (o[i] - ema[k]) * hit > 0:
                                    wait, is_buy = 0, hit > 0
                                    ob_hi, ob_lo = max(O[b], C[b]), min(O[b], C[b])
                                    wick = LO[b] if is_buy else H[b]
                                else:
                                    veto[1] += 1
                    if order_at == i:
                        side, order_at, opened, qty = o_side, -1, i, o_qty
                        ent = o[i] + spr[i] + slip if side > 0 else o[i] - slip
                        risk = max((ent - o_sl) * side, min_gap)
                        sl, tp = ent - side * risk, ent + side * rr * risk
                        mae, cost = 0.0, qty * (slip + (spr[i] if side > 0 else 0.0))
                    if side != 0:
                        ask = 0.0 if side > 0 else spr[i]
                        worst, best = (l[i], h[i]) if side > 0 else (h[i] + ask, l[i] + ask)
                        if (worst - sl) * side <= 0:
                            why, px = 2, sl - side * slip
                        elif (best - tp) * side >= 0:
                            why, px = 1, tp
                        if (worst - ent) * side * qty < mae:
                            mae = (worst - ent) * side * qty
                if why != 0:
                    pnl = (px - ent) * side * qty
                    cost += qty * ((slip if why != 1 else 0.0) + (spr[i] if side < 0 else 0.0))
                    row = rec[n_rec]
                    row[0], row[1], row[2], row[3], row[4] = opened, i, side, 1, qty / contract
                    row[5], row[6], row[7], row[8], row[9] = pnl, min(mae, pnl), why, ent, cost
                    n_rec += 1
                    side = 0
    return rec[:n_rec], veto


def run_gold(spec: dict, m: Market, account: dict, *, spread_mult=1.0, slip_mult=1.0, delay=0):
    """Backtest on one M1 market. Returns (rows in engine.COLS order, stats, extra) like run_smc."""
    if m.tf != 1:
        raise ValueError("the SMC Gold engine runs on M1 data")
    risk = account["risk_pct"] * account["equity"]
    nymin, _, _ = ny_clock(m.t)
    rows, veto = _run(m.t, m.o, m.h, m.l, m.c, m.spr * spread_mult, nymin, segments(m.t),
                      60 * int(spec.get("tf", 15)), np.array([float(spec["params"][k]) for k in KEYS]), float(risk),
                      float(account["slip"] * slip_mult), int(delay), float(m.contract))
    r = rows[:, 5] / risk
    st = stats(rows, account["equity"])
    st.update(r_stats(r))
    return rows, st, {"r": r, "veto": dict(zip(VETO, veto.tolist())),
                      "exits": {EXIT[k]: int((rows[:, 7] == k).sum()) for k in EXIT if (rows[:, 7] == k).any()}}
