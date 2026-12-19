"""The gauntlet: gates G0-G12, fail-closed, cheapest first.

G0-G6 use Z1 only. G7 is the first look at Z2, G8 mixes Z1+Z2 baskets, G9 Z3,
G10 Z4, G11 Z5, G12 the Deflated Sharpe against the ledger's trial count.
Thresholds live in THRESH and are written before any run (see README).
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

import numpy as np

from . import signals
from .engine import stats
from .spec import build_signal, lock_risk, neighbours, risk_lock, run, tf_of
from .stats_tools import dsr

THRESH = {
    "min_baskets": 200,
    "sl_vs_atr": 3.0,          # basket SL distance at full size >= 3 x recent M1 ATR
    "sl_vs_spread": 10.0,
    "g1_pf": 1.15,
    "g1_min_annual_return": 0.05,   # pre-registered: >= 5% a year on the account in Z1
    "g1_max_cost_share": 0.50,      # costs may not eat more than half of pre-cost profits
    "g2_pct": 95,
    "g2_runs": 200,
    "g3_pf": 1.05,
    "g5_share": 0.70,
    "g5_min_pf": 0.90,
    "g6_share": 0.60,
    "g7_pf": 1.05,
    "g7_decay": 0.40,          # (PF_Z2 - 1) must keep >= 60% of (PF_Z1 - 1)
    "g8_paths": 2000,
    "dd_cap": 0.20,
    "g9_share": 0.50,
    "g9_dd": 0.25,
    "g10_markets": 2,
    "g11_dd": 0.30,
    "g12_dsr": 0.95,
    "survival_pf": 1.15,
}
# Fixed taxonomy of why a trial died (one code per trial, from the first failed gate).
REASON_CODES = {
    "account_infeasible": "infeasible", "too_few_baskets": "infeasible", "martingale": "martingale",
    "lookahead": "leakage", "bad_data": "leakage",
    "no_edge_z1": "no_edge", "low_return": "low_return", "cost_dominated": "cost_dominated",
    "entry_no_better_than_random": "random_entry", "cost_sensitive": "cost_fragile",
    "latency_sensitive": "delay_fragile", "parameter_cliff": "cliff", "no_neighbours": "cliff",
    "unstable_over_time": "unstable", "no_wf_windows": "unstable", "oos_decay": "regime_decay",
    "drawdown_tail": "tail_dd", "fails_in_stress": "stress", "no_stress_data": "stress",
    "does_not_generalise": "unseen", "no_unseen_data": "unseen", "fails_synthetic": "synthetic",
    "likely_luck_given_trials": "dsr",
}
ORDER = ["G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G11", "G12"]


@dataclass
class Result:
    gate: str
    passed: bool
    metrics: dict = field(default_factory=dict)
    symptoms: list = field(default_factory=list)


@dataclass
class Report:
    results: list
    z1_baskets: np.ndarray
    z1_stats: dict
    survival: dict
    verdict: str
    furthest: str
    reason: str = ""

    def score(self) -> float:
        k = ORDER.index(self.furthest) if self.furthest in ORDER else len(ORDER)
        pf = self.z1_stats.get("pf", 0.0)
        pf = 3.0 if not math.isfinite(pf) else pf
        return k * 10 + math.tanh(pf - 1.0) * 5 + min(self.z1_stats.get("n", 0), 2000) / 2000


def _pf(p):
    gp, gl = p[p > 0].sum(), -p[p < 0].sum()
    return float(gp / gl) if gl > 0 else (9.99 if gp > 0 else 0.0)


def _dd_pct(pnl, mae, eq0):
    eq = eq0 + np.concatenate([[0.0], np.cumsum(pnl)])
    peak = np.maximum.accumulate(eq)
    trough = np.minimum(eq[1:], eq[:-1] + mae)
    return float(((peak[:-1] - trough) / peak[:-1]).max()) if len(pnl) else 0.0


def _half_years(m, b):
    t = m.t[b[:, 0].astype(int)]
    lab = np.array([dt.datetime.fromtimestamp(x, dt.timezone.utc).year * 2 +
                    (dt.datetime.fromtimestamp(x, dt.timezone.utc).month > 6) for x in t])
    return lab


class Gauntlet:
    def __init__(self, zones, account: dict, ledger=None, trial_id=None, seed: int = 7,
                 stop_on_fail: bool = True):
        self.zones, self.acct, self.ledger, self.tid = zones, account, ledger, trial_id
        self.z = zones
        self.rng = np.random.default_rng(seed)
        self.stop = stop_on_fail
        self.cap = account.get("dd_cap", THRESH["dd_cap"])

    def _access(self, zone):
        if self.ledger is not None and self.tid is not None:
            self.ledger.access(self.tid, zone)

    # ------------------------------------------------------------------ gates
    def g0(self, spec, b1, s1, sig):
        z1 = self.z.z1
        ok_data = bool(np.all(np.diff(z1.t) > 0) and np.isfinite(z1.c).all() and (z1.spr >= 0).all())
        bk = spec["basket"]
        full_lots = bk["max_orders"] * self.acct["lot"]
        sl_usd = bk["sl_pct"] * self.acct["equity"]
        sl_dist = sl_usd / (full_lots * z1.contract)
        atr_recent = self.z.recent_volatility()
        spr_med = float(np.median(z1.spr))
        feas = sl_dist >= THRESH["sl_vs_atr"] * atr_recent and sl_dist >= THRESH["sl_vs_spread"] * spr_med
        # leakage spot check on this exact spec: perturb the future, compare the past
        k = min(len(z1) // 2, 150_000)
        part = z1.slice(np.arange(len(z1)) < 2 * k)
        alt = part.with_prices(part.o.copy(), part.h.copy(), part.l.copy(), part.c.copy())
        noise = self.rng.normal(0, 5, len(alt) - k)
        for a in (alt.o, alt.h, alt.l, alt.c):
            a[k:] += noise
        no_peek = bool(np.array_equal(build_signal(spec, part)[:k], build_signal(spec, alt)[:k]))
        enough = s1["n"] >= THRESH["min_baskets"]
        # martingale guard: the lot may never grow with depth or after a loss
        lot = self.acct["lot"]
        bad_keys = [k for k in ("lot_mult", "martingale", "lot_step", "recovery")
                    if k in spec.get("basket", {}) or k in spec.get("risk", {})]
        lots_fixed = bool(len(b1) == 0 or np.allclose(b1[:, 4], b1[:, 3] * lot))
        no_marti = not bad_keys and lots_fixed
        m = {"data_ok": ok_data, "no_lookahead": no_peek, "baskets": s1["n"],
             "fixed_lot": no_marti, "risk_lock": risk_lock(self.acct),
             "sl_distance_usd_move": round(sl_dist, 3), "recent_m1_atr": round(atr_recent, 3),
             "median_spread": round(spr_med, 3), "feasible_account": bool(feas),
             "full_basket_lots": full_lots, "basket_sl_usd": sl_usd}
        sym = []
        if not ok_data:
            sym.append("bad_data")
        if not no_peek:
            sym.append("lookahead")
        if not no_marti:
            sym.append("martingale")
        if not feas:
            sym.append("account_infeasible")
        if not enough:
            sym.append("too_few_baskets")
        return Result("G0", ok_data and no_peek and no_marti and feas and enough, m, sym)

    def g1(self, spec, b1, s1, sig):
        z1 = self.z.z1
        years = max((z1.t[-1] - z1.t[0]) / (365.25 * 86400), 1e-9)
        annual = s1["net"] / self.acct["equity"] / years
        edge = s1["pf"] >= THRESH["g1_pf"] and s1["exp"] > 0
        ret_ok = annual >= THRESH["g1_min_annual_return"]
        cost_ok = s1["cost_share"] <= THRESH["g1_max_cost_share"]
        m = {k: s1[k] for k in ("n", "pf", "net", "win", "exp", "max_dd_pct", "avg_orders", "cost",
                                "cost_share", "payoff", "breakeven_win")}
        m.update(annual_return=annual, years=years)
        sym = []
        if not cost_ok:
            sym.append("cost_dominated")
        if not edge:
            sym.append("no_edge_z1")
        elif not ret_ok:
            sym.append("low_return")
        return Result("G1", edge and ret_ok and cost_ok, m, sym)

    def g2(self, spec, b1, s1, sig):
        z1 = self.z.z1
        d = z1.derived()
        allowed = signals.apply_filters(np.ones(len(z1), np.int8), z1.c, d["atr"], d["hour"], d["weekday"],
                                        spec["filters"], z1.tf) != 0
        pos = np.flatnonzero(allowed)
        n_sig = int((sig != 0).sum())
        long_frac = float((sig > 0).sum() / max(n_sig, 1))
        nets = []
        for _ in range(THRESH["g2_runs"]):
            rs = np.zeros(len(z1), np.int8)
            pick = self.rng.choice(pos, size=min(n_sig, len(pos)), replace=False)
            rs[pick] = np.where(self.rng.random(len(pick)) < long_frac, 1, -1)
            _, s = run(spec, z1, self.acct, sig=rs)
            nets.append(s["net"])
        p95 = float(np.percentile(nets, THRESH["g2_pct"]))
        rank = float((np.array(nets) < s1["net"]).mean())
        ok = s1["net"] > p95
        return Result("G2", ok, {"strategy_net": s1["net"], "random_p95": p95, "random_median": float(np.median(nets)),
                                 "percentile_vs_random": rank, "runs": len(nets)},
                      [] if ok else ["entry_no_better_than_random"])

    def g3(self, spec, b1, s1, sig):
        z1 = self.z.z1
        _, s15 = run(spec, z1, self.acct, spread_mult=1.5, sig=sig)
        _, s25 = run(spec, z1, self.acct, spread_mult=2.5, slip=3 * self.acct.get("slip", 0.05), sig=sig)
        ok = s15["pf"] >= THRESH["g3_pf"]
        return Result("G3", ok, {"pf_spread_x1.5": s15["pf"], "pf_spread_x2.5_slip_x3": s25["pf"],
                                 "net_x1.5": s15["net"], "net_x2.5": s25["net"]},
                      [] if ok else ["cost_sensitive"])

    def g4(self, spec, b1, s1, sig):
        _, s = run(spec, self.z.z1, self.acct, delay=1, sig=sig)
        ok = s["net"] > 0
        return Result("G4", ok, {"net_delay1": s["net"], "pf_delay1": s["pf"]}, [] if ok else ["latency_sensitive"])

    def g5(self, spec, b1, s1, sig):
        res = []
        self._neigh = []
        for name, child in neighbours(spec, 0.2):
            b, s = run(spec=child, m=self.z.z1, account=self.acct)
            res.append((name, s["pf"], s["net"]))
            self._neigh.append((name, child, b))
        if not res:
            return Result("G5", False, {"neighbours": 0}, ["no_neighbours"])
        share = float(np.mean([r[2] > 0 for r in res]))
        mn = float(min(r[1] for r in res))
        ok = share >= THRESH["g5_share"] and mn >= THRESH["g5_min_pf"]
        worst = sorted(res, key=lambda r: r[1])[:3]
        return Result("G5", ok, {"neighbours": len(res), "positive_share": share, "min_pf": mn,
                                 "worst": [(n, round(p, 3)) for n, p, _ in worst]},
                      [] if ok else ["parameter_cliff"])

    def g6(self, spec, b1, s1, sig):
        z1 = self.z.z1
        cands = [("base", spec, b1)] + list(getattr(self, "_neigh", []))
        labs = [(_half_years(z1, b) if len(b) else np.array([])) for _, _, b in cands]
        windows = sorted(set(np.concatenate([l for l in labs if len(l)]).tolist())) if labs else []
        oos = []
        for wi in range(1, len(windows)):
            best, best_pf = 0, -1.0
            for ci, (_, _, b) in enumerate(cands):
                if not len(b):
                    continue
                tr = b[np.isin(labs[ci], windows[:wi]), 5]
                if len(tr) >= 20 and _pf(tr) > best_pf:
                    best, best_pf = ci, _pf(tr)
            b = cands[best][2]
            te = b[labs[best] == windows[wi], 5] if len(b) else np.array([])
            oos.append({"window": int(windows[wi]), "pick": cands[best][0], "n": int(len(te)),
                        "net": float(te.sum()), "exp": float(te.mean()) if len(te) else 0.0,
                        "pf": _pf(te), "dd": _dd_pct(te, np.minimum(te, 0), self.acct["equity"]) if len(te) else 0.0})
        self.wf = oos
        if not oos:
            return Result("G6", False, {"windows": 0}, ["no_wf_windows"])
        share = float(np.mean([w["net"] > 0 for w in oos]))
        med = float(np.median([w["exp"] for w in oos]))
        ok = share >= THRESH["g6_share"] and med > 0
        return Result("G6", ok, {"windows": len(oos), "positive_share": share, "median_exp": med, "detail": oos},
                      [] if ok else ["unstable_over_time"])

    def g7(self, spec, b1, s1, sig):
        self._access("Z2")
        b2, s2 = run(spec, self.z.z2, self.acct)
        self.b2 = b2
        edge1 = max(s1["pf"] - 1, 1e-9)
        keep = (s2["pf"] - 1) / edge1
        ok = s2["pf"] >= THRESH["g7_pf"] and keep >= 1 - THRESH["g7_decay"]
        return Result("G7", ok, {"pf_z2": s2["pf"], "net_z2": s2["net"], "n_z2": s2["n"],
                                 "edge_kept": keep, "dd_z2": s2["max_dd_pct"]},
                      [] if ok else ["oos_decay"])

    def g8(self, spec, b1, s1, sig):
        b = np.vstack([b1, getattr(self, "b2", np.empty((0, 10)))])
        eq0 = self.acct["equity"]
        spr_med = float(np.median(self.z.z1.spr))
        sl_usd = spec["basket"]["sl_pct"] * eq0
        dds, survive = [], 0
        for _ in range(THRESH["g8_paths"]):
            idx = self.rng.integers(0, len(b), len(b))
            pnl, mae, lots = b[idx, 5].copy(), b[idx, 6].copy(), b[idx, 4]
            extra = lots * self.z.z1.contract * spr_med * self.rng.uniform(0.5, 1.5, len(idx))
            shock = (self.rng.random(len(idx)) < 0.01) * 0.5 * sl_usd
            pnl -= extra + shock
            mae -= extra + shock
            dd = _dd_pct(pnl, mae, eq0)
            dds.append(dd)
            survive += (_pf(pnl) >= THRESH["survival_pf"]) and dd <= self.cap
        p95 = float(np.percentile(dds, 95))
        self.mc = {"paths": THRESH["g8_paths"], "dd_p95": p95, "dd_p50": float(np.median(dds)),
                   "paths_surviving": survive}
        ok = p95 <= self.cap
        return Result("G8", ok, self.mc, [] if ok else ["drawdown_tail"])

    def g9(self, spec, b1, s1, sig):
        self._access("Z3")
        rows = {}
        for k, m in self.z.z3.items():
            _, s = run(spec, m, self.acct)
            rows[k] = {"net": s["net"], "pf": s["pf"], "dd": s["max_dd_pct"], "n": s["n"]}
        if not rows:
            return Result("G9", False, {}, ["no_stress_data"])
        share = float(np.mean([r["net"] >= 0 for r in rows.values()]))
        worst = max(r["dd"] for r in rows.values())
        ok = share >= THRESH["g9_share"] and worst <= THRESH["g9_dd"]
        return Result("G9", ok, {"windows": rows, "non_negative_share": share, "worst_dd": worst},
                      [] if ok else ["fails_in_stress"])

    def g10(self, spec, b1, s1, sig):
        self._access("Z4")
        rows = {}
        for k, m in self.z.z4.items():
            acct = dict(self.acct, slip=float(np.median(m.spr)) * 0.2)
            _, s = run(spec, m, acct)
            rows[k] = {"pf": s["pf"], "net": s["net"], "n": s["n"]}
        if not rows:
            return Result("G10", False, {}, ["no_unseen_data"])
        good = sum(r["pf"] > 1 for r in rows.values())
        ok = good >= min(THRESH["g10_markets"], len(rows))
        return Result("G10", ok, {"markets": rows, "pf_above_1": good}, [] if ok else ["does_not_generalise"])

    def g11(self, spec, b1, s1, sig):
        self._access("Z5")
        rows = {}
        for k, m in self.z.z5().items():
            _, s = run(spec, m, self.acct)
            rows[k] = {"pf": s["pf"], "net": s["net"], "dd": s["max_dd_pct"]}
        boots = [r["pf"] for k, r in rows.items() if k.startswith("boot")]
        med = float(np.median(boots)) if boots else 0.0
        vol2 = rows.get("vol_x2", {"dd": 1.0})["dd"]
        ok = med > 1.0 and vol2 < THRESH["g11_dd"]
        return Result("G11", ok, {"median_pf_bootstrap": med, "dd_vol_x2": vol2, "markets": rows},
                      [] if ok else ["fails_synthetic"])

    def g12(self, spec, b1, s1, sig):
        n = self.ledger.n_trials() if self.ledger is not None else 1
        v = self.ledger.sharpe_variance() if self.ledger is not None else None
        r = b1[:, 5] / self.acct["equity"]
        d = dsr(r, max(n, 1), v)
        ok = d["dsr"] >= THRESH["g12_dsr"]
        return Result("G12", ok, d, [] if ok else ["likely_luck_given_trials"])

    # ------------------------------------------------------------------ driver
    def run(self, spec) -> Report:
        spec = lock_risk(spec, self.acct)
        self.z = self.zones.at(tf_of(spec))
        z1 = self.z.z1
        sig = build_signal(spec, z1)
        b1, s1 = run(spec, z1, self.acct, sig=sig)
        results = []
        for g in ORDER:
            r = getattr(self, g.lower())(spec, b1, s1, sig)
            results.append(r)
            if self.ledger is not None and self.tid is not None:
                self.ledger.gate(self.tid, r.gate, r.passed, r.metrics)
            if not r.passed and self.stop:
                break
        passed = [r.gate for r in results if r.passed]
        failed = [r for r in results if not r.passed]
        furthest = failed[0].gate if failed else "EXAM"
        idx = ORDER.index(furthest) if furthest in ORDER else len(ORDER)
        if not failed:
            verdict = "PASS"
        elif idx >= ORDER.index("G9"):
            verdict = "CONDITIONAL"
        else:
            verdict = "REJECT"
        survival = self._survival()
        reason = REASON_CODES.get(failed[0].symptoms[0], failed[0].symptoms[0]) if failed and failed[0].symptoms else ""
        return Report(results, b1, s1, survival, verdict, furthest, reason)

    def _survival(self) -> dict:
        """Share of WFA windows + stressed MC paths with PF >= 1.15 and DD <= cap."""
        wf = getattr(self, "wf", [])
        mc = getattr(self, "mc", None)
        n_wf = len(wf)
        ok_wf = sum(w["pf"] >= THRESH["survival_pf"] and w["dd"] <= self.cap for w in wf)
        n_mc = mc["paths"] if mc else 0
        ok_mc = mc["paths_surviving"] if mc else 0
        n = n_wf + n_mc
        return {"formula": "(WFA windows + stressed MC paths with PF>=1.15 and DD<=cap) / total",
                "wfa_windows": n_wf, "wfa_ok": ok_wf, "mc_paths": n_mc, "mc_ok": ok_mc,
                "score": (ok_wf + ok_mc) / n if n else None,
                "note": None if n_mc else "MC not reached (failed earlier): score covers WFA windows only"}
