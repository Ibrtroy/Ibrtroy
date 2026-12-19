"""The strategy doctor: reads WHY a spec failed and proposes targeted mutations.

Information barrier (the anti-overfitting rule):
- The doctor receives Z1 baskets and Z1 market data only.
- For gates that touch Z2-Z5 (G7+), it sees the gate NAME and symptom, never the
  numbers, so it cannot fit itself to validation, stress, unseen or synthetic data.
- `blind()` enforces this before any report reaches the doctor (tested).
"""
from __future__ import annotations

import random
from dataclasses import dataclass

import numpy as np

from .signals import ema, roll_mean
from .spec import FAMILY_DEFAULTS, TIMEFRAMES, clip, mutate, tf_of

Z1_GATES = {"G0", "G1", "G2", "G3", "G4", "G5", "G6"}


@dataclass
class Proposal:
    spec: dict
    why: str


def blind(results: list) -> list[dict]:
    """Strip every metric from gates that used data outside Z1."""
    out = []
    for r in results:
        out.append({"gate": r.gate, "passed": r.passed, "symptoms": list(r.symptoms),
                    "metrics": dict(r.metrics) if r.gate in Z1_GATES else {}})
    return out


def basket_table(b: np.ndarray, z1) -> dict[str, np.ndarray]:
    """Per-basket features measured at the basket's open bar (Z1 only)."""
    d = z1.derived()
    i = b[:, 0].astype(int)
    trend = ema(z1.c, max(20, 600 // z1.tf))
    ratio = d["atr"] / np.maximum(roll_mean(d["atr"], max(2, 1440 // z1.tf)), 1e-12)
    side = b[:, 2]
    aligned = np.where(side > 0, z1.c[i] > trend[i], z1.c[i] < trend[i])
    return {"pnl": b[:, 5], "hour": d["hour"][i], "weekday": d["weekday"][i], "ratio": ratio[i],
            "aligned": aligned, "depth": b[:, 3], "reason": b[:, 7], "mae": b[:, 6]}


def _best_session(hour, pnl, min_len=6, min_share=0.4):
    best, best_sum = None, -np.inf
    for a in range(24):
        for L in range(min_len, 24):
            hs = [(a + k) % 24 for k in range(L)]
            sel = np.isin(hour, hs)
            if sel.mean() < min_share:
                continue
            s = pnl[sel].sum()
            if s > best_sum:
                best, best_sum = (a, (a + L) % 24 if a + L != 24 else 24), s
    return best, best_sum


def propose(spec: dict, blinded: list[dict], b: np.ndarray, z1, rng: random.Random,
            history: list[str] | None = None) -> list[Proposal]:
    history = history or []
    failed = next((r for r in blinded if not r["passed"]), None)
    if failed is None:
        return []
    sym = set(failed["symptoms"])
    met = failed["metrics"]
    P: list[Proposal] = []
    bk = spec["basket"]
    tf = tf_of(spec)
    higher = [t for t in TIMEFRAMES if t > tf]

    def add(s, why):
        P.append(Proposal(s, why))

    if sym & {"cost_dominated", "cost_sensitive"} and higher:
        add(mutate(spec, "tf", rng, tf=higher[0]),
            f"costs dominate on M{tf}: move to M{higher[0]} where ATR is larger against the same spread")
    if spec["family"] == "session_drift" and sym & {"no_edge_z1", "entry_no_better_than_random"}:
        add(mutate(spec, "flip", rng), "calendar edge has the wrong sign here: test the opposite side")
        p2 = dict(spec["params"], entry_min=int((spec["params"]["entry_min"] + 60 * 2) % 1440 // tf * tf))
        add(dict(spec, params=p2), "shift the drift window by 2 hours")
    if "account_infeasible" in sym:
        sl_usd = met.get("basket_sl_usd", 1.0)
        atr = max(met.get("recent_m1_atr", 1.0), 1e-9)
        lot = met.get("full_basket_lots", 0.01) / max(bk["max_orders"], 1)
        k = int(sl_usd / (3.0 * atr * lot * z1.contract))
        if k >= 1 and k < bk["max_orders"]:
            add(mutate(spec, "set", rng, section="basket", key="max_orders", value=k),
                f"basket SL only covers {met.get('sl_distance_usd_move')}$ vs ATR {atr:.2f}: cap orders at {k}")
        if bk["max_orders"] > 1:
            add(mutate(spec, "set", rng, section="basket", key="max_orders", value=1),
                "single order: risk is locked, so depth is the only thing that can shrink")
    if "too_few_baskets" in sym:
        s = mutate(spec, "session", rng, session=[0, 24])
        add(s, "too few baskets: open the session filter to 24h")
        p = dict(spec["params"])
        for k, f in (("rsi_lo", 1.2), ("wick", 0.8), ("swing_n", 0.8), ("lookback", 0.7), ("bb_k", 0.85)):
            if k in p:
                p[k] = clip(k, p[k] * f)
        s = dict(spec, params=p)
        add(s, "too few baskets: loosen the entry thresholds by 15-30%")

    if sym & {"no_edge_z1", "entry_no_better_than_random", "unstable_over_time"} and len(b) >= 30:
        T = basket_table(b, z1)
        pnl = T["pnl"]
        sess, ssum = _best_session(T["hour"], pnl)
        if sess and ssum > pnl.sum() + 0.1 * abs(pnl).sum() / 10:
            add(mutate(spec, "session", rng, session=sess),
                f"P&L concentrated in hours {sess[0]}-{sess[1]} UTC ({ssum:.0f}$ vs {pnl.sum():.0f}$ overall)")
        wd = {d: pnl[T["weekday"] == d].sum() for d in np.unique(T["weekday"])}
        worst = min(wd, key=wd.get)
        if wd[worst] < 0 and len(wd) > 2:
            days = [d for d in spec["filters"].get("weekdays", [0, 1, 2, 3, 4]) if d != worst]
            add(mutate(spec, "weekdays", rng, days=days), f"weekday {worst} loses {wd[worst]:.0f}$")
        q = np.quantile(T["ratio"], [0, .2, .4, .6, .8, 1])
        bucket = np.clip(np.searchsorted(q, T["ratio"], side="right") - 1, 0, 4)
        bp = np.array([pnl[bucket == k].sum() for k in range(5)])
        good = np.flatnonzero(bp > 0)
        if 0 < len(good) < 5:
            lo, hi = float(q[good.min()]), float(q[good.max() + 1])
            add(mutate(spec, "atr_regime", rng, band=[round(lo, 2), round(hi, 2)]),
                f"positive only when ATR/mean in [{lo:.2f}, {hi:.2f}]")
        if T["aligned"].any() and (~T["aligned"]).any():
            a, c = pnl[T["aligned"]].mean(), pnl[~T["aligned"]].mean()
            if a > c and spec["filters"].get("trend_len", 0) == 0:
                add(mutate(spec, "trend_filter", rng, length=max(20, 600 // tf)),
                    f"with-trend baskets avg {a:.2f}$ vs counter-trend {c:.2f}$: trade with the 10h EMA")
        deep = T["depth"] >= bk["max_orders"]
        if deep.any() and pnl[deep].sum() < 0 and bk["max_orders"] > 1:
            add(mutate(spec, "set", rng, section="basket", key="max_orders", value=bk["max_orders"] - 1),
                f"full-depth baskets lose {pnl[deep].sum():.0f}$: one fewer add")
            add(mutate(spec, "set", rng, section="basket", key="step_atr", value=clip("step_atr", bk["step_atr"] * 1.5)),
                "adds come too early: widen grid step x1.5")
        r = T["reason"]
        if (r == 3).mean() > 0.3:
            add(mutate(spec, "set", rng, section="basket", key="tp_atr", value=clip("tp_atr", bk["tp_atr"] * 0.75)),
                f"{(r == 3).mean():.0%} of baskets end on the time stop: closer TP")
        if (r == 2).mean() > 0.3 and bk["max_orders"] > 1:
            add(mutate(spec, "set", rng, section="basket", key="max_orders", value=bk["max_orders"] - 1),
                f"{(r == 2).mean():.0%} of baskets hit the basket SL: fewer orders give each one more room")
        if (r == 1).mean() > 0.7:
            add(mutate(spec, "set", rng, section="basket", key="tp_atr", value=clip("tp_atr", bk["tp_atr"] * 1.4)),
                f"{(r == 1).mean():.0%} wins are small TPs while losses are large: let winners run")
        g_fails = sum(1 for h in history if h in ("G1", "G2"))
        if g_fails >= 3 or "entry_no_better_than_random" in sym:
            fams = [f for f in FAMILY_DEFAULTS if f != spec["family"]]
            fam = rng.choice(fams)
            add(mutate(spec, "family", rng, family=fam),
                f"{g_fails + 1} entry failures in this lineage: stop polishing noise, switch to {fam}")

    if "low_return" in sym:
        if bk["max_orders"] < 5:
            add(mutate(spec, "set", rng, section="basket", key="max_orders", value=bk["max_orders"] + 1),
                "edge is real but too small to matter: one more order per basket (risk stays locked)")
        add(mutate(spec, "session", rng, session=[0, 24]), "edge too small: trade it all day for more baskets")
    if "cost_sensitive" in sym or "cost_dominated" in sym:
        s = mutate(spec, "set", rng, section="basket", key="tp_atr", value=clip("tp_atr", bk["tp_atr"] * 1.4))
        add(mutate(s, "set", rng, section="basket", key="step_atr", value=clip("step_atr", bk["step_atr"] * 1.3)),
            "spread eats the edge: bigger targets and steps")
        add(mutate(spec, "atr_regime", rng, band=[0.9, 99.0]), "skip quiet markets where spread dominates")
        add(mutate(spec, "session", rng, session=[12, 17]), "trade London/NY overlap where spreads are tightest")
    if "latency_sensitive" in sym:
        p = dict(spec["params"])
        for k in ("swing_n", "lookback", "bb_len", "slow"):
            if k in p:
                p[k] = clip(k, p[k] * 1.3)
        add(dict(spec, params=p), "edge vanishes with one bar delay: slower signal")
    if "parameter_cliff" in sym:
        worst = met.get("worst", [])
        for name, _ in worst[:2]:
            key, sign = name[:-4].rstrip("+-"), name[len(name[:-4].rstrip("+-"))]
            sect = "params" if key in spec["params"] else "basket"
            if key in spec[sect]:
                v = spec[sect][key] * (0.9 if sign == "+" else 1.1)
                add(mutate(spec, "set", rng, section=sect, key=key, value=clip(key, v)),
                    f"cliff at {name}: move {key} away from the edge")
    if sym & {"oos_decay", "drawdown_tail", "fails_in_stress", "does_not_generalise",
              "fails_synthetic", "likely_luck_given_trials"}:
        # blind: no numbers from Z2-Z5 are available here by design
        if bk["max_orders"] > 1:
            add(mutate(spec, "set", rng, section="basket", key="max_orders", value=bk["max_orders"] - 1),
                f"{failed['gate']} failed (outside Z1, blind): reduce basket depth")
        add(mutate(spec, "set", rng, section="basket", key="tp_atr", value=clip("tp_atr", bk["tp_atr"] * 0.8)),
            f"{failed['gate']} failed (blind): take profit sooner, shorter exposure")
        simp = dict(spec, filters=dict(spec["filters"], atr_regime=[0.0, 99.0], weekdays=[0, 1, 2, 3, 4]))
        add(simp, f"{failed['gate']} failed (blind): remove fitted filters (simpler generalises better)")

    if not P:
        add(mutate(spec, "jitter", rng), "no specific diagnosis: random local jitter")
    seen, uniq = set(), []
    for p in P:
        key = repr(sorted(p.spec.items(), key=lambda x: x[0]))
        if key not in seen:
            seen.add(key)
            uniq.append(p)
    return uniq
