"""Smart Money Concepts (ICT model) as deterministic, non-repainting rules.

Every decision for bar i uses only data up to the close of bar i.
A swing point of half-width L is only "known" L bars after it prints.

Setup (long; short is the mirror image):
  1. Bias      : higher-timeframe structure is bullish (last HTF break of
                 structure was upward). Uses only closed HTF candles.
  2. Liquidity : price trades below the most recent confirmed swing low
                 (sell-side liquidity sweep / stop hunt).
  3. MSS       : within `sweep_window` bars, a candle CLOSES above the most
                 recent confirmed swing high (market structure shift with
                 displacement).
  4. FVG       : the displacement leg left a bullish fair value gap
                 (low[m] > high[m-2]). The newest one is used.
  5. Discount  : the entry sits in the lower half of the sweep->MSS leg.
  6. Session   : the MSS candle closes inside a kill zone (optional).
  Order        : limit buy at the FVG consequent encroachment (50%) or its
                 proximal edge. Stop below the sweep extreme minus a small
                 ATR buffer. Target = entry + rr * risk.
  Cancel       : not filled within `expiry` bars, or price reaches the
                 target before filling.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

import numpy as np
import pandas as pd


@dataclass
class Params:
    swing_len: int = 3            # fractal half-width on the execution timeframe
    sweep_window: int = 24        # max bars from sweep to MSS
    expiry: int = 16              # bars a pending limit order stays alive
    rr: float = 2.0               # reward : risk
    entry: str = "ce"             # "ce" = 50% of the FVG, "edge" = proximal edge
    sl_buffer_atr: float = 0.10   # stop buffer beyond the sweep extreme, in ATR
    min_risk_atr: float = 0.30    # skip setups whose stop is too tight
    max_risk_atr: float = 4.00    # skip setups whose stop is too wide
    htf: str = "1h"               # bias timeframe ("" disables bias filter)
    htf_swing_len: int = 3
    killzones: tuple = ((7, 10), (12, 15))   # UTC hours [start, end); () = 24h
    discount: bool = True
    breakeven_at: float = 0.0     # move stop to entry after +X R (0 = off)

    def as_dict(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------------ helpers
def atr(df: pd.DataFrame, n: int = 14) -> np.ndarray:
    h, l, c = df["High"].to_numpy(), df["Low"].to_numpy(), df["Close"].to_numpy()
    pc = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum.reduce([h - l, np.abs(h - pc), np.abs(l - pc)])
    out = np.empty_like(tr)
    out[0] = tr[0]
    a = 1.0 / n
    for i in range(1, len(tr)):
        out[i] = out[i - 1] + a * (tr[i] - out[i - 1])
    return out


def structure_trend(df: pd.DataFrame, L: int) -> np.ndarray:
    """+1 / -1 after the last close-based break of a confirmed swing."""
    h, l, c = df["High"].to_numpy(), df["Low"].to_numpy(), df["Close"].to_numpy()
    n = len(df)
    trend = np.zeros(n, dtype=np.int8)
    sh = sl = np.nan
    t = 0
    for i in range(n):
        k = i - L
        if k >= L:
            if h[k] == h[k - L:k + L + 1].max():
                sh = h[k]
            if l[k] == l[k - L:k + L + 1].min():
                sl = l[k]
        if not np.isnan(sh) and c[i] > sh:
            t, sh = 1, np.nan
        elif not np.isnan(sl) and c[i] < sl:
            t, sl = -1, np.nan
        trend[i] = t
    return trend


def htf_bias(df: pd.DataFrame, rule: str, L: int) -> np.ndarray:
    """HTF trend aligned to execution bars using only CLOSED HTF candles."""
    step = df.index[1] - df.index[0] if len(df) > 1 else pd.Timedelta(0)
    step = pd.Series(df.index).diff().mode().iloc[0] if len(df) > 2 else step
    h = df.resample(rule, label="left", closed="left").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
    tr = pd.Series(structure_trend(h, L), index=h.index + pd.Timedelta(rule))
    aligned = tr.reindex(df.index + step, method="ffill")
    return aligned.fillna(0).to_numpy(dtype=np.int8)


def in_killzone(index: pd.DatetimeIndex, zones, step: pd.Timedelta) -> np.ndarray:
    if not zones:
        return np.ones(len(index), dtype=bool)
    hrs = (index + step).hour  # hour at candle close
    ok = np.zeros(len(index), dtype=bool)
    for a, b in zones:
        ok |= (hrs >= a) & (hrs < b)
    return ok


# ------------------------------------------------------------------ detector
@dataclass
class Detection:
    setups: pd.DataFrame
    swings_high: list = field(default_factory=list)   # (bar_idx, price, confirmed_idx)
    swings_low: list = field(default_factory=list)
    fvgs: list = field(default_factory=list)          # (bar_idx, side, bottom, top)
    state: dict = field(default_factory=dict)         # live state at last bar


def detect(df: pd.DataFrame, p: Params) -> Detection:
    o = df["Open"].to_numpy()
    h, l, c = df["High"].to_numpy(), df["Low"].to_numpy(), df["Close"].to_numpy()
    n = len(df)
    L = p.swing_len
    a = atr(df)
    step = pd.Series(df.index).diff().mode().iloc[0]
    bias = htf_bias(df, p.htf, p.htf_swing_len) if p.htf else np.zeros(n, np.int8)
    kz = in_killzone(df.index, p.killzones, step)

    sh_lvl = sl_lvl = np.nan        # newest confirmed swing (for MSS)
    liq_low = liq_high = np.nan     # newest confirmed, unswept swing (liquidity)
    bull = None                     # active sell-side sweep state
    bear = None                     # active buy-side sweep state
    rows, swings_h, swings_l, fvgs = [], [], [], []

    for i in range(n):
        k = i - L
        if k >= L:
            if h[k] == h[k - L:k + L + 1].max():
                sh_lvl = liq_high = h[k]
                swings_h.append((k, h[k], i))
            if l[k] == l[k - L:k + L + 1].min():
                sl_lvl = liq_low = l[k]
                swings_l.append((k, l[k], i))
        if i >= 2:
            if l[i] > h[i - 2]:
                fvgs.append((i, 1, h[i - 2], l[i]))
            if h[i] < l[i - 2]:
                fvgs.append((i, -1, h[i], l[i - 2]))

        # ---- liquidity sweeps
        if not np.isnan(liq_low) and l[i] < liq_low:
            if bull is None:
                bull = {"i": i, "ext": l[i]}
            else:
                bull["ext"] = min(bull["ext"], l[i])
            liq_low = np.nan
        elif bull is not None:
            bull["ext"] = min(bull["ext"], l[i])
        if not np.isnan(liq_high) and h[i] > liq_high:
            if bear is None:
                bear = {"i": i, "ext": h[i]}
            else:
                bear["ext"] = max(bear["ext"], h[i])
            liq_high = np.nan
        elif bear is not None:
            bear["ext"] = max(bear["ext"], h[i])

        if bull is not None and i - bull["i"] > p.sweep_window:
            bull = None
        if bear is not None and i - bear["i"] > p.sweep_window:
            bear = None

        # ---- bullish MSS
        if bull is not None and not np.isnan(sh_lvl) and c[i] > sh_lvl and i > bull["i"]:
            sh_lvl = np.nan
            row = _build(i, 1, bull, h, l, a, p, bias, kz, fvgs)
            if row:
                rows.append(row)
            bull = None
        # ---- bearish MSS
        if bear is not None and not np.isnan(sl_lvl) and c[i] < sl_lvl and i > bear["i"]:
            sl_lvl = np.nan
            row = _build(i, -1, bear, h, l, a, p, bias, kz, fvgs)
            if row:
                rows.append(row)
            bear = None

    setups = pd.DataFrame(rows)
    if len(setups):
        setups["time"] = df.index[setups["i"].to_numpy()]
    state = {"bias": int(bias[-1]) if n else 0, "liq_low": liq_low, "liq_high": liq_high,
             "mss_high": sh_lvl, "mss_low": sl_lvl, "atr": float(a[-1]) if n else np.nan,
             "bull_sweep": bull, "bear_sweep": bear}
    return Detection(setups, swings_h, swings_l, fvgs, state)


def _build(i, side, sw, h, l, a, p: Params, bias, kz, fvgs):
    start = sw["i"]
    gap = None
    for f in reversed(fvgs):
        if f[0] < start:
            break
        if f[1] == side and f[0] <= i:
            gap = f
            break
    if gap is None:
        return None
    if p.htf and bias[i] != side:
        return None
    if not kz[i]:
        return None
    _, _, bot, top = gap
    ext = sw["ext"]
    buf = p.sl_buffer_atr * a[i]
    if side == 1:
        entry = (bot + top) / 2 if p.entry == "ce" else top
        sl = ext - buf
        leg_hi = h[start:i + 1].max()
        if p.discount and entry > (ext + leg_hi) / 2:
            return None
        risk = entry - sl
        tp = entry + p.rr * risk
    else:
        entry = (bot + top) / 2 if p.entry == "ce" else bot
        sl = ext + buf
        leg_lo = l[start:i + 1].min()
        if p.discount and entry < (ext + leg_lo) / 2:
            return None
        risk = sl - entry
        tp = entry - p.rr * risk
    if risk <= 0 or risk < p.min_risk_atr * a[i] or risk > p.max_risk_atr * a[i]:
        return None
    return {"i": i, "side": side, "entry": entry, "sl": sl, "tp": tp,
            "risk": risk, "risk_atr": risk / a[i], "expires": i + p.expiry,
            "fvg_bot": bot, "fvg_top": top, "sweep": ext}


# ------------------------------------------------------------------ simulator
def simulate(df: pd.DataFrame, setups: pd.DataFrame, p: Params, cost: float = 0.0,
             cost_pct: float = 0.0) -> pd.DataFrame:
    """Bar-by-bar fills. Conservative: stop wins any same-bar ambiguity,
    no target on the fill bar, one trade at a time. All-in round-trip cost
    per trade = `cost` (price units, e.g. forex spread+commission) +
    `cost_pct` * entry (e.g. crypto exchange fees + slippage)."""
    if len(setups) and cost_pct:
        setups = setups.assign(cost_px=cost + cost_pct * setups["entry"])
    elif len(setups):
        setups = setups.assign(cost_px=cost)
    h, l, c = df["High"].to_numpy(), df["Low"].to_numpy(), df["Close"].to_numpy()
    n = len(df)
    by_i = {int(r.i): r for r in setups.itertuples()} if len(setups) else {}
    pend = pos = None
    out = []
    for i in range(n):
        if pos is not None:
            s = pos["side"]
            hit_sl = l[i] <= pos["sl"] if s == 1 else h[i] >= pos["sl"]
            hit_tp = h[i] >= pos["tp"] if s == 1 else l[i] <= pos["tp"]
            exit_px = None
            if hit_sl:
                exit_px, why = pos["sl"], "sl" if not pos["be"] else "be"
            elif hit_tp:
                exit_px, why = pos["tp"], "tp"
            if exit_px is not None:
                gross = (exit_px - pos["entry"]) * s / pos["risk"]
                net = gross - pos["c"] / pos["risk"]
                out.append({**pos["meta"], "exit_i": i, "exit": exit_px, "why": why,
                            "r_gross": gross, "r_net": net, "cost_r": pos["c"] / pos["risk"]})
                pos = None
            elif p.breakeven_at > 0 and not pos["be"]:
                fav = (h[i] - pos["entry"]) if s == 1 else (pos["entry"] - l[i])
                if fav >= p.breakeven_at * pos["risk"]:
                    pos["sl"], pos["be"] = pos["entry"], True
        elif pend is not None:
            s = pend.side
            if i > pend.expires:
                pend = None
            else:
                filled = l[i] <= pend.entry if s == 1 else h[i] >= pend.entry
                if filled:
                    meta = {"setup_i": int(pend.i), "entry_i": i, "side": s,
                            "entry": pend.entry, "sl": pend.sl, "tp": pend.tp,
                            "risk": pend.risk, "risk_atr": pend.risk_atr}
                    pos = {"side": s, "entry": pend.entry, "sl": pend.sl, "tp": pend.tp,
                           "risk": pend.risk, "be": False, "meta": meta, "c": pend.cost_px}
                    pend = None
                    stop_now = l[i] <= pos["sl"] if s == 1 else h[i] >= pos["sl"]
                    if stop_now:
                        gross = -1.0
                        out.append({**meta, "exit_i": i, "exit": pos["sl"], "why": "sl",
                                    "r_gross": gross, "r_net": gross - pos["c"] / pos["risk"],
                                    "cost_r": pos["c"] / pos["risk"]})
                        pos = None
                else:
                    reached_tp = h[i] >= pend.tp if s == 1 else l[i] <= pend.tp
                    if reached_tp:
                        pend = None
        if pos is None and pend is None and i in by_i:
            pend = by_i[i]
    t = pd.DataFrame(out)
    if len(t):
        t["entry_time"] = df.index[t["entry_i"].to_numpy()]
        t["exit_time"] = df.index[t["exit_i"].to_numpy()]
    return t


def stats(trades: pd.DataFrame, risk_pct: float = 1.0) -> dict:
    if trades is None or len(trades) == 0:
        return {"trades": 0}
    r = trades["r_net"].to_numpy()
    eq = np.cumprod(1 + r * risk_pct / 100)
    peak = np.maximum.accumulate(np.concatenate([[1.0], eq]))[1:]
    dd = (eq / peak - 1).min()
    wins, losses = r[r > 0].sum(), -r[r < 0].sum()
    return {
        "trades": int(len(r)),
        "win_rate": float((r > 0).mean()),
        "avg_r": float(r.mean()),
        "avg_r_gross": float(trades["r_gross"].mean()),
        "total_r": float(r.sum()),
        "profit_factor": float(wins / losses) if losses > 0 else float("inf"),
        "avg_cost_r": float(trades["cost_r"].mean()),
        "return_pct": float((eq[-1] - 1) * 100),
        "max_dd_pct": float(dd * 100),
    }
