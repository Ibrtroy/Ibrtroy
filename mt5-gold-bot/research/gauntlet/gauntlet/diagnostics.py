"""Diagnostics added after the video review.

illusion(): the "promo clip" test. Gold-robot videos show a phone with a growing
balance for 30-90 seconds. This measures how often a random clip of a strategy's
life would look like that, next to what the whole period actually returned.

attribution(): the veto scorecard. Every filter and guard blocks trades. Switch one
off at a time, rerun each half of Z1, and see whether the blocked trades were losers
in BOTH halves. A filter that helps in one half only is a curve-fit and is flagged.
"""
from __future__ import annotations

import copy

import numpy as np

from .spec import lock_risk, run


def illusion(b: np.ndarray, m, eq0: float) -> dict:
    """Share of winning 1-hour, 1-day and 1-week windows vs the full-period result."""
    if not len(b):
        return {"baskets": 0}
    t_close = m.t[b[:, 1].astype(int)]
    pnl = b[:, 5]
    out = {}
    for name, sec in (("hour", 3600), ("day", 86400), ("week", 7 * 86400)):
        key = (t_close // sec).astype(np.int64)
        u, inv = np.unique(key, return_inverse=True)
        per = np.bincount(inv, weights=pnl)
        out[f"winning_{name}s"] = float((per > 0).mean())
        out[f"{name}s_with_trades"] = int(len(u))
    # longest run of consecutive winning baskets: what a promo would film
    best, cur, best_sum, cur_sum = 0, 0, 0.0, 0.0
    for p in pnl:
        if p > 0:
            cur, cur_sum = cur + 1, cur_sum + p
            if cur > best:
                best, best_sum = cur, cur_sum
        else:
            cur, cur_sum = 0, 0.0
    wins, losses = pnl[pnl > 0], -pnl[pnl < 0]
    payoff = float(wins.mean() / losses.mean()) if len(wins) and len(losses) else float("inf")
    out.update({
        "win_rate": float((pnl > 0).mean()),
        "breakeven_win_rate": 1 / (1 + payoff) if np.isfinite(payoff) else 0.0,
        "longest_win_streak": best, "streak_profit_usd": float(best_sum),
        "full_period_net_usd": float(pnl.sum()), "full_period_return": float(pnl.sum() / eq0),
        "worst_basket_usd": float(pnl.min()),
        "verdict": ("looks like a winner in clips, loses overall"
                    if out["winning_days"] > 0.5 and pnl.sum() < 0 else
                    "clips and the full period agree" if (out["winning_days"] > 0.5) == (pnl.sum() > 0) else
                    "clips look worse than the full period"),
    })
    return out


GUARDS = {"news_guard", "rollover_guard", "spread_freeze", "daily_lock"}


def _components(spec: dict) -> list[tuple[str, dict, dict]]:
    """(name, spec with that one component switched off, account override)."""
    f, r = spec["filters"], spec["risk"]
    out = []

    def off(sect, key, val):
        s = copy.deepcopy(spec)
        s[sect][key] = val
        return s

    if list(f.get("session", [0, 24])) != [0, 24]:
        out.append(("session", off("filters", "session", [0, 24]), {}))
    if sorted(f.get("weekdays", [0, 1, 2, 3, 4])) != [0, 1, 2, 3, 4]:
        out.append(("weekdays", off("filters", "weekdays", [0, 1, 2, 3, 4]), {}))
    if int(f.get("trend_len", 0)) > 0:
        out.append(("trend_filter", off("filters", "trend_len", 0), {}))
    if list(f.get("atr_regime", [0.0, 99.0])) != [0.0, 99.0]:
        out.append(("atr_regime", off("filters", "atr_regime", [0.0, 99.0]), {}))
    if r.get("news_guard", True):
        out.append(("news_guard", off("risk", "news_guard", False), {}))
    if r.get("rollover_guard", True):
        out.append(("rollover_guard", off("risk", "rollover_guard", False), {}))
    if r.get("max_spread", 1e9) < 1e8:
        out.append(("spread_freeze", off("risk", "max_spread", 1e9), {}))
    out.append(("daily_lock", copy.deepcopy(spec), {"risk_lock": {"daily_dd_pct": 1.0}}))
    return out


def attribution(spec: dict, z1, account: dict) -> dict:
    """Veto scorecard on the two halves of Z1 (data the optimiser already saw)."""
    spec = lock_risk(spec, account)
    mid = z1.t[0] + (z1.t[-1] - z1.t[0]) / 2
    halves = {"first_half": z1.slice(z1.t < mid, "Z1a"), "second_half": z1.slice(z1.t >= mid, "Z1b")}
    base = {k: run(spec, m, account) for k, m in halves.items()}
    rows = {}
    for name, s_off, acct_over in _components(spec):
        acct = dict(account, **acct_over)
        if "risk_lock" in acct_over:
            acct["risk_lock"] = dict(account.get("risk_lock", {}), **acct_over["risk_lock"])
        row = {}
        for k, m in halves.items():
            b0, s0 = base[k]
            b1, s1 = run(s_off, m, acct)
            opened = set(b0[:, 0].astype(int).tolist()) if len(b0) else set()
            extra = b1[~np.isin(b1[:, 0].astype(int), list(opened))] if len(b1) else b1
            row[k] = {"saved_usd": float(s0["net"] - s1["net"]),  # > 0: the veto paid for itself
                      "blocked_baskets": int(len(extra)),
                      "blocked_pnl_usd": float(extra[:, 5].sum()) if len(extra) else 0.0}
        saved = [row[k]["saved_usd"] for k in halves]
        row["kind"] = "guard" if name in GUARDS else "filter"
        if all(abs(x) < 1.0 for x in saved):
            row["verdict"] = "no_effect"
        else:
            row["verdict"] = ("earns_its_keep" if all(x > 0 for x in saved) else
                              "hurts" if all(x < 0 for x in saved) else "inconsistent_curve_fit_risk")
        rows[name] = row
    return {"base_net": {k: v[1]["net"] for k, v in base.items()}, "components": rows,
            "rule": "a filter stays only if removing it loses money in BOTH halves of Z1. "
                    "Guards (news, rollover, spread, daily lock) are safety and stay whatever they cost."}
