"""Second-engine cross-check with vectorbt (stand-in for MT5 parity until a VPS exists).

Both engines run the SAME signals in the simplest common setting, so any gap is a bug
in one of them, not a modelling choice:
- one order per position (max_orders = 1), no grid adds
- no session/news/rollover masks, no daily lock, no time stop
- constant spread (median of the market), no extra slippage
- entry at the next bar's open, stop and target measured from the fill price and checked
  on bar high/low from the bar AFTER entry (vectorbt cannot see inside the entry bar)

vectorbt pays half the spread on each fill and checks a short's stops on BID prices,
while our engine pays the whole spread on the ask side, so a small gap is expected.
Pass condition: trade count within 10% and |PF difference| <= 0.10.
"""
from __future__ import annotations

import copy

import numpy as np

from .spec import build_signal, lock_risk, risk_lock, run


def _simple(spec: dict) -> dict:
    s = copy.deepcopy(spec)
    s["basket"]["max_orders"] = 1
    s["basket"]["time_stop"] = 1440
    s["risk"].update(rollover_guard=False, news_guard=False, max_spread=1e9)
    return s


def crosscheck(spec: dict, m, account: dict, tol_n: float = 0.10, tol_pf: float = 0.10,
               spread: float | None = 0.0) -> dict:
    import pandas as pd
    import vectorbt as vbt

    acct = dict(account, slip=0.0, risk_lock=dict(account.get("risk_lock", {}), daily_dd_pct=1.0))
    s = _simple(lock_risk(spec, acct))
    s["basket"]["time_stop"] = 10 ** 9  # beyond RANGES on purpose: no time stop at all
    spr = float(np.median(m.spr)) if spread is None else float(spread)
    mc = m.with_prices(m.o, m.h, m.l, m.c, np.full(len(m), spr))
    sig = build_signal(s, mc)
    b, st = run(s, mc, acct, sig=sig, entry_bar_exits=False)

    units = account["lot"] * m.contract
    sl_dist = risk_lock(acct)["sl_pct"] * account["equity"] / units
    atr = mc.derived()["atr"]
    tp_dist = s["basket"]["tp_atr"] * np.concatenate([[atr[0]], atr[:-1]])  # ATR of the bar before entry
    idx = pd.RangeIndex(len(mc))
    # signal on close of i -> order at open of i+1: shift by one bar
    le = pd.Series(np.concatenate([[False], sig[:-1] > 0]), idx)
    se = pd.Series(np.concatenate([[False], sig[:-1] < 0]), idx)
    o = pd.Series(mc.o, idx)
    pf = vbt.Portfolio.from_signals(
        close=pd.Series(mc.c, idx), entries=le, short_entries=se, price=o, open=o,
        high=pd.Series(mc.h, idx), low=pd.Series(mc.l, idx),
        sl_stop=pd.Series(sl_dist / mc.o, idx), tp_stop=pd.Series(tp_dist / mc.o, idx),
        size=units, size_type="amount", fixed_fees=0.5 * spr * units, init_cash=1e12,
        accumulate=False, upon_opposite_entry="ignore", stop_entry_price="fillprice", freq=f"{m.tf}min")
    tr = pf.trades.records_readable
    pnl = tr["PnL"].to_numpy() if len(tr) else np.array([])
    gp, gl = pnl[pnl > 0].sum(), -pnl[pnl < 0].sum()
    pf_v = float(gp / gl) if gl > 0 else float("inf")
    n_e, n_v = st["n"], int(len(pnl))
    both_inf = np.isinf(pf_v) and np.isinf(st["pf"])  # no losing trade in either engine
    pf_gap = 0.0 if both_inf else abs(pf_v - st["pf"])
    ok = abs(n_v - n_e) <= tol_n * max(n_e, 1) and pf_gap <= tol_pf
    return {"engine": {"n": n_e, "pf": st["pf"], "net": st["net"]},
            "vectorbt": {"n": n_v, "pf": pf_v, "net": float(pnl.sum())},
            "passed": bool(ok), "setting": "max_orders=1, no masks, no daily lock, no time stop, "
                                           f"constant spread {spr:.3f}, no slippage"}
