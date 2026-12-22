"""SMC gauntlet: gates G0-G12 for Strategy A specs, as pre-registered in specs/smc_a_v1.json.

Same philosophy as gates.py (fail-closed, cheapest first, every result in the ledger) with
the event-strategy adaptations written before any run:
G0 risk <= sl_pct x equity, >= 150 Z1 filled setups, leakage check on this spec;
G2 two random baselines (R0 random side, R1 H4-trend side) with the same count, sessions,
stop and target R distributions; G4 = orders active one M1 bar later; G5 neighbours on
buffer / max SL / min RR (+-20%) and fractal n / MSS window (+-1); G6 Z1 calendar years;
G12 DSR with n_trials = SMC trials in the ledger + 20 (the user's earlier manual tests), bar variance per A2.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from dataclasses import dataclass, field

import numpy as np
from numba import njit

from .smc import make_spec, prepare, run_smc, variant
from .stats_tools import dsr

THRESH = {
    "min_setups": 150, "g1_pf": 1.15, "g1_min_annual_return": 0.05, "g1_max_cost_share": 0.50,
    "g2_runs": 200, "g2_pct": 95, "g3_pf": 1.05, "g4_pf": 1.05, "g5_share": 0.70, "g5_min_pf": 0.90,
    "g6_share": 0.60, "g7_pf": 1.05, "g7_decay": 0.40, "g8_paths": 2000, "dd_cap": 0.20,
    "g9_share": 0.50, "g9_dd": 0.25, "g10_markets": 2, "g11_dd": 0.30, "g12_dsr": 0.95, "prior_trials": 20,
}
ORDER = ["G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10", "G11", "G12"]
REASON = {"G0": "infeasible_or_too_few", "G1": "no_edge_z1", "G2": "no_better_than_random",
          "G3": "cost_fragile", "G4": "delay_fragile", "G5": "cliff", "G6": "unstable_years",
          "G7": "oos_decay", "G8": "tail_dd", "G9": "stress", "G10": "unseen", "G11": "synthetic",
          "G12": "dsr"}


@dataclass
class Result:
    gate: str
    passed: bool
    metrics: dict = field(default_factory=dict)
    note: str = ""


def _pf(p):
    gp, gl = p[p > 0].sum(), -p[p < 0].sum()
    return float(gp / gl) if gl > 0 else (9.99 if gp > 0 else 0.0)


def _dd_pct(pnl, mae, eq0):
    if not len(pnl):
        return 0.0
    eq = eq0 + np.concatenate([[0.0], np.cumsum(pnl)])
    peak = np.maximum.accumulate(eq)
    trough = np.minimum(eq[1:], eq[:-1] + mae)
    return float(((peak[:-1] - trough) / peak[:-1]).max())


def _year(t):
    return dt.datetime.fromtimestamp(float(t), dt.timezone.utc).year


# ------------------------------------------------------------------ random baselines (G2)

@njit(cache=True)
def _market_trades(o, h, l, c, spr, nydow, nymin, entries, sides, dists, tp1r, tp2r, split, be,
                   qty, slip, friday_close, horizon):
    """Market entries at bar open with the strategy's own exit rules (SL first, split, BE,
    Friday close). Returns P&L per entry."""
    n = len(entries)
    out = np.zeros(n)
    N = len(c)
    for k in range(n):
        i0 = entries[k]
        side = sides[k]
        d = dists[k]
        nord = 2 if split[k] else 1
        if side == -1:
            ent = o[i0]
            pnl = 0.0
        else:
            ent = o[i0] + spr[i0]
            pnl = 0.0
        sl = ent + d if side == -1 else ent - d
        t1 = ent - tp1r[k] * d if side == -1 else ent + tp1r[k] * d
        t2 = ent - tp2r[k] * d if side == -1 else ent + tp2r[k] * d
        o1 = True
        o2 = nord == 2
        bed = False
        last = min(N, i0 + horizon)
        for i in range(i0, last):
            if friday_close and nydow[i] == 4 and nymin[i] >= 840 and i > i0:
                nopen = (1 if o1 else 0) + (1 if o2 else 0)
                px = o[i] + spr[i] if side == -1 else o[i]
                pnl += ((ent - px) if side == -1 else (px - ent)) * qty * nopen
                o1 = False
                o2 = False
                break
            if side == -1:
                xo = o[i] + spr[i]
                xh = h[i] + spr[i]
                xl = l[i] + spr[i]
                fav = ent - xl
            else:
                xo = o[i]
                xh = h[i]
                xl = l[i]
                fav = xh - ent
            nopen = (1 if o1 else 0) + (1 if o2 else 0)
            mbe = False
            if (side == -1 and xh >= sl) or (side == 1 and xl <= sl):
                if side == -1:
                    px = max(sl, xo) + slip
                    pnl += (ent - px) * qty * nopen
                else:
                    px = min(sl, xo) - slip
                    pnl += (px - ent) * qty * nopen
                o1 = False
                o2 = False
                break
            if i > i0:
                if o1 and ((side == -1 and xl <= t1) or (side == 1 and xh >= t1)):
                    px = (xo if xo <= t1 else t1) if side == -1 else (xo if xo >= t1 else t1)
                    pnl += ((ent - px) if side == -1 else (px - ent)) * qty
                    o1 = False
                    if o2:
                        mbe = True
                if o2 and ((side == -1 and xl <= t2) or (side == 1 and xh >= t2)):
                    px = (xo if xo <= t2 else t2) if side == -1 else (xo if xo >= t2 else t2)
                    pnl += ((ent - px) if side == -1 else (px - ent)) * qty
                    o2 = False
                if be and not bed and fav >= d:
                    mbe = True
                    bed = True
            if not o1 and not o2:
                break
            if mbe:
                sl = ent
        if o1 or o2:
            nopen = (1 if o1 else 0) + (1 if o2 else 0)
            i = last - 1
            px = c[i] + spr[i] if side == -1 else c[i]
            pnl += ((ent - px) if side == -1 else (px - ent)) * qty * nopen
        out[k] = pnl
    return out


def trade_profile(m, rows, extra):
    """Per filled setup: entry bar, side, stop distance, target R multiples, split, session."""
    s = extra["setups"]
    f = s[s[:, 6] == 1]
    pr = prepare(m)
    n = min(len(f), len(rows))
    f = f[:n]
    rows = rows[:n]
    dist = f[:, 5]
    tp1r = np.abs(f[:, 4] - f[:, 2]) / dist
    split = f[:, 9] == 1
    tp2r = np.where(split, np.abs(np.nan_to_num(f[:, 8], nan=0.0) - f[:, 2]) / dist, tp1r)
    london = pr["nymin"][rows[:, 0].astype(int)] < 360
    return {"dist": dist, "tp1r": tp1r, "tp2r": tp2r, "split": split, "london": london,
            "n": n, "long_frac": float((rows[:, 2] > 0).mean()) if n else 0.5}


# ------------------------------------------------------------------ the gauntlet

class SMCGauntlet:
    def __init__(self, zones, account: dict, ledger=None, trial_id=None, seed: int = 7,
                 stop_on_fail: bool = True, unseen: dict | None = None):
        self.z, self.acct, self.ledger, self.tid = zones, account, ledger, trial_id
        self.rng = np.random.default_rng(seed)
        self.stop = stop_on_fail
        self.cap = account.get("dd_cap", THRESH["dd_cap"])
        self.eq0 = account["equity"]

    def _access(self, zone):
        if self.ledger is not None and self.tid is not None:
            self.ledger.access(self.tid, zone)

    def _run(self, spec, m, **kw):
        return run_smc(spec, m, self.acct, **kw)

    # G0 ---------------------------------------------------------------
    def g0(self, spec, r1, s1, x1):
        z1 = self.z.z1
        # planned risk of each filled setup = stop distance x size x orders (= |pnl / R|)
        planned = np.abs(r1[:, 5] / np.where(x1["r"] == 0, np.nan, x1["r"])) if len(r1) else np.zeros(0)
        planned = planned[np.isfinite(planned)]
        worst_risk = float(planned.max()) if len(planned) else 0.0
        risk_cap = self.acct["risk_lock"]["sl_pct"] * self.eq0
        risk_ok = worst_risk <= risk_cap * 1.0001
        ok_data = bool(np.all(np.diff(z1.t) > 0) and np.isfinite(z1.c).all() and (z1.spr >= 0).all())
        k = min(len(z1) // 2, 200_000)
        part = z1.slice(np.arange(len(z1)) < 2 * k)
        rows_a, _, xa = self._run(spec, part)
        noise = np.cumsum(self.rng.normal(0, 1.0, len(part) - k))
        o, h, l, c = part.o.copy(), part.h.copy(), part.l.copy(), part.c.copy()
        for a in (o, h, l, c):
            a[k:] += noise
        alt = part.with_prices(o, h, l, c)
        rows_b, _, xb = self._run(spec, alt)
        da, db = rows_a[rows_a[:, 1] < k], rows_b[rows_b[:, 1] < k]
        no_peek = bool(len(da) == len(db) and np.array_equal(da, db))
        enough = s1["n"] >= THRESH["min_setups"]
        m = {"data_ok": ok_data, "no_lookahead": no_peek, "checked_trades": int(len(da)),
             "filled_setups": s1["n"], "min_setups": THRESH["min_setups"],
             "worst_planned_risk_usd": round(worst_risk, 3), "risk_cap_usd": risk_cap,
             "risk_ok": bool(risk_ok), "veto": x1["veto"]}
        note = []
        if not ok_data:
            note.append("bad_data")
        if not no_peek:
            note.append("lookahead")
        if not risk_ok:
            note.append("risk_above_cap")
        if not enough:
            note.append("too_few_setups")
        return Result("G0", ok_data and no_peek and risk_ok and enough, m, ",".join(note))

    # G1 ---------------------------------------------------------------
    def g1(self, spec, r1, s1, x1):
        z1 = self.z.z1
        years = max((z1.t[-1] - z1.t[0]) / (365.25 * 86400), 1e-9)
        annual = s1["net"] / self.eq0 / years
        edge = s1["pf"] >= THRESH["g1_pf"] and s1["exp"] > 0
        ret_ok = annual >= THRESH["g1_min_annual_return"]
        cost_ok = s1["cost_share"] <= THRESH["g1_max_cost_share"]
        m = {k: s1[k] for k in ("n", "pf", "net", "win", "exp", "max_dd_pct", "cost", "cost_share", "payoff",
                                "breakeven_win", "avg_r", "sum_r", "win_r")}
        m.update(annual_return=annual, years=years, exits=x1["exits"])
        note = ",".join(x for x, ok in (("no_edge", edge), ("low_return", ret_ok), ("cost_dominated", cost_ok))
                        if not ok)
        return Result("G1", edge and ret_ok and cost_ok, m, note)

    # G2 ---------------------------------------------------------------
    def baselines(self, spec, m, rows, extra, runs=None):
        runs = runs or THRESH["g2_runs"]
        prof = trade_profile(m, rows, extra)
        n = prof["n"]
        pr = prepare(m)
        nymin, nydow = pr["nymin"], pr["nydow"]
        days_all = spec.get("days") == "all"
        wk = np.ones(len(m), bool) if days_all else nydow < 5
        lon = np.flatnonzero(wk & (nymin >= 120) & (nymin < 300))
        nyw = np.flatnonzero(wk & (nymin >= 420) & (nymin < 600) & ~((nymin >= 500) & (nymin < 525)))
        tr_m1 = pr["trend5"][np.maximum(pr["k5"] - 1, 0)]
        diag = spec.get("cost_mode") == "diagnostic"
        spr = np.zeros(len(m)) if diag else m.spr
        slip = 0.0 if diag else (self.acct.get("slip", 0.05) if spec["params"].get("slip") is None
                                 else spec["params"]["slip"])
        qty = self.acct["lot"] * m.contract
        out = {}
        for mode in ("R0", "R1"):
            pfs = []
            for _ in range(runs):
                k = self.rng.integers(0, n, n)
                use_l = prof["london"][k]
                ent = np.where(use_l, self.rng.choice(lon, n), self.rng.choice(nyw, n))
                if mode == "R0":
                    side = np.where(self.rng.random(n) < 0.5, 1, -1)
                else:
                    side = tr_m1[ent]
                    bad = side == 0
                    tries = 0
                    while bad.any() and tries < 50:
                        alt = np.where(use_l[bad], self.rng.choice(lon, bad.sum()), self.rng.choice(nyw, bad.sum()))
                        ent[bad] = alt
                        side[bad] = tr_m1[alt]
                        bad = side == 0
                        tries += 1
                    side = np.where(side == 0, 1, side)
                pnl = _market_trades(m.o, m.h, m.l, m.c, spr, nydow, nymin, ent.astype(np.int64),
                                     side.astype(np.int64), prof["dist"][k], prof["tp1r"][k], prof["tp2r"][k],
                                     prof["split"][k], bool(spec["be"]), float(qty), float(slip),
                                     not days_all, 10080)
                pfs.append(_pf(pnl))
            out[mode] = np.array(pfs)
        return out

    def g2(self, spec, r1, s1, x1):
        if s1["n"] < 2:
            return Result("G2", False, {"n": s1["n"]}, "too_few_trades")
        b = self.baselines(spec, self.z.z1, r1, x1)
        p95 = {k: float(np.percentile(v, THRESH["g2_pct"])) for k, v in b.items()}
        pf = min(s1["pf"], 9.99)
        ok = all(pf > p for p in p95.values())
        m = {"strategy_pf": s1["pf"], "p95": p95, "median": {k: float(np.median(v)) for k, v in b.items()},
             "percentile": {k: float((v < pf).mean()) for k, v in b.items()}, "runs": THRESH["g2_runs"]}
        return Result("G2", ok, m, "" if ok else "no_better_than_random")

    # G3 / G4 ------------------------------------------------------------
    def g3(self, spec, r1, s1, x1):
        _, s, _ = self._run(spec, self.z.z1, spread_mult=1.5, slip_mult=1.5)
        _, s2, _ = self._run(spec, self.z.z1, spread_mult=2.5, slip_mult=3.0)
        ok = s["pf"] >= THRESH["g3_pf"]
        return Result("G3", ok, {"pf_x1.5": s["pf"], "net_x1.5": s["net"], "n_x1.5": s["n"],
                                 "pf_x2.5_slip_x3": s2["pf"]}, "" if ok else "cost_fragile")

    def g4(self, spec, r1, s1, x1):
        _, s, _ = self._run(spec, self.z.z1, delay=1)
        ok = s["pf"] >= THRESH["g4_pf"]
        return Result("G4", ok, {"pf_delay1": s["pf"], "net_delay1": s["net"], "n_delay1": s["n"]},
                      "" if ok else "delay_fragile")

    # G5 ---------------------------------------------------------------
    @staticmethod
    def neighbours(spec):
        p = spec["params"]
        out = []
        for key in ("buffer", "buffer_pct", "max_sl", "max_sl_pct", "min_rr"):
            if p.get(key, 0) > 0:
                for f in (0.8, 1.2):
                    out.append((f"{key}x{f}", variant(spec, **{key: p[key] * f})))
        for key, lo in (("fractal_n", 1), ("mss_window", 2)):
            for d in (-1, 1):
                v = int(p[key]) + d
                if v >= lo:
                    out.append((f"{key}{d:+d}", variant(spec, **{key: v})))
        # repair-round options get neighbours too (more ways to fail, never fewer)
        for key in ("sweep_bars", "fvg_after"):
            if p.get(key, 0) > 1 or (key == "fvg_after" and p.get(key, 0) > 0):
                for d in (-1, 1):
                    out.append((f"{key}{d:+d}", variant(spec, **{key: int(p[key]) + d})))
        if p.get("pd_level", 0.5) != 0.5:
            for f in (0.9, 1.1):
                out.append((f"pd_levelx{f}", variant(spec, pd_level=p["pd_level"] * f)))
        if p.get("h1_days", 5.0) != 5.0:
            for f in (0.8, 1.2):
                out.append((f"h1_daysx{f}", variant(spec, h1_days=p["h1_days"] * f)))
        if p.get("entry_depth", 0.0) > 0:
            for f in (0.8, 1.2):
                out.append((f"entry_depthx{f}", variant(spec, entry_depth=p["entry_depth"] * f)))
        return out

    def g5(self, spec, r1, s1, x1):
        res = []
        for name, child in self.neighbours(spec):
            _, s, _ = self._run(child, self.z.z1)
            res.append((name, s["pf"], s["n"]))
        share = float(np.mean([r[1] >= THRESH["g5_min_pf"] for r in res])) if res else 0.0
        ok = share >= THRESH["g5_share"]
        return Result("G5", ok, {"neighbours": [(n, round(p, 3), k) for n, p, k in res], "share_pf_ge_0.9": share},
                      "" if ok else "cliff")

    # G6 ---------------------------------------------------------------
    def g6(self, spec, r1, s1, x1):
        z1 = self.z.z1
        yrs = {}
        for row in r1:
            y = _year(z1.t[int(row[0])])
            yrs[y] = yrs.get(y, 0.0) + row[5]
        allyrs = sorted({_year(z1.t[0]), _year(z1.t[-1])} | set(yrs))
        allyrs = list(range(allyrs[0], allyrs[-1] + 1))
        pos = [yrs.get(y, 0.0) > 0 for y in allyrs]
        share = float(np.mean(pos)) if allyrs else 0.0
        ok = share >= THRESH["g6_share"]
        return Result("G6", ok, {"by_year": {y: round(yrs.get(y, 0.0), 2) for y in allyrs}, "positive_share": share},
                      "" if ok else "unstable_years")

    # G7 ---------------------------------------------------------------
    def g7(self, spec, r1, s1, x1):
        self._access("Z2")
        r2, s2, x2 = self._run(spec, self.z.z2)
        self.r2 = r2
        edge1 = max(s1["pf"] - 1, 1e-9)
        keep = (min(s2["pf"], 9.99) - 1) / edge1
        ok = s2["pf"] >= THRESH["g7_pf"] and keep >= 1 - THRESH["g7_decay"]
        return Result("G7", ok, {"pf_z2": s2["pf"], "net_z2": s2["net"], "n_z2": s2["n"], "avg_r_z2": s2["avg_r"],
                                 "edge_kept": keep, "dd_z2": s2["max_dd_pct"], "veto_z2": x2["veto"]},
                      "" if ok else "oos_decay")

    # G8 ---------------------------------------------------------------
    def g8(self, spec, r1, s1, x1):
        b = np.vstack([r1, getattr(self, "r2", np.empty((0, 10)))])
        dds = []
        for _ in range(THRESH["g8_paths"]):
            idx = self.rng.integers(0, len(b), len(b))
            dds.append(_dd_pct(b[idx, 5], b[idx, 6], self.eq0))
        p95 = float(np.percentile(dds, 95))
        ok = p95 <= self.cap
        return Result("G8", ok, {"dd_p95": p95, "dd_p50": float(np.median(dds)), "trades": len(b)},
                      "" if ok else "tail_dd")

    # G9 ---------------------------------------------------------------
    def g9(self, spec, r1, s1, x1):
        self._access("Z3")
        rows = {}
        for k, m in self.z.z3.items():
            r, s, _ = self._run(spec, m)
            rows[k] = {"n": s["n"], "pf": s["pf"], "net": s["net"], "dd": s["max_dd_pct"]}
        traded = [v for v in rows.values() if v["n"] > 0]
        if not traded:
            return Result("G9", False, {"windows": rows}, "no_stress_trades")
        share = float(np.mean([v["pf"] >= 1 for v in traded]))
        worst = max(v["dd"] for v in traded)
        ok = share >= THRESH["g9_share"] and worst <= THRESH["g9_dd"]
        return Result("G9", ok, {"windows": rows, "share_pf_ge_1": share, "worst_dd": worst,
                                 "windows_with_trades": len(traded)}, "" if ok else "stress")

    # G10 --------------------------------------------------------------
    def g10(self, spec, r1, s1, x1):
        if spec["symbol"] != "XAUUSD":
            return Result("G10", True, {"note": "pre-registered for gold only"}, "n/a")
        self._access("Z4")
        ref_atr = float(np.median(self.z.z1.derived()["atr"]))
        rows = {}
        for k, m in self.z.z4.items():
            f = float(np.median(m.derived()["atr"])) / ref_atr
            p = spec["params"]
            child = variant(spec, buffer=p["buffer"] * f, max_sl=p["max_sl"] * f, split_sl=p["split_sl"] * f)
            acct = dict(self.acct, slip=float(np.median(m.spr)) * 0.2)
            _, s, _ = run_smc(child, m, acct)
            rows[k] = {"n": s["n"], "pf": s["pf"], "net": s["net"], "scale": f}
        good = sum(v["pf"] >= 1 and v["n"] > 0 for v in rows.values())
        ok = good >= min(THRESH["g10_markets"], len(rows)) and len(rows) > 0
        return Result("G10", ok, {"markets": rows, "pf_ge_1": good}, "" if ok else "unseen")

    # G11 --------------------------------------------------------------
    def g11(self, spec, r1, s1, x1):
        self._access("Z5")
        rows = {}
        for k, m in self.z.z5().items():
            _, s, _ = self._run(spec, m)
            rows[k] = {"n": s["n"], "pf": s["pf"], "dd": s["max_dd_pct"]}
        worst = max(v["dd"] for v in rows.values()) if rows else 1.0
        ok = worst <= THRESH["g11_dd"]
        return Result("G11", ok, {"markets": rows, "worst_dd": worst}, "" if ok else "synthetic")

    # G12 --------------------------------------------------------------
    def g12(self, spec, r1, s1, x1):
        """Amendment A2 (specs/g12_amendment_A2.json): the bar uses the sampling variance 1/T of a
        Sharpe estimate under no skill. The first version used the spread between past trials, and
        trials with 0-7 trades made that 37 times too wide. Both older bars are still reported."""
        n_smc, var = smc_trial_stats(self.ledger)
        n = max(n_smc + THRESH["prior_trials"] + spec.get("extra_trials", 0), 1)
        ret = r1[:, 5] / self.eq0
        d = dsr(ret, n)
        d["rule"] = "A2"
        for name, v in (("old_rule_all_trials", var), ("trials_with_30_trades", smc_trial_stats(self.ledger, 30)[1])):
            d[name] = {k: x for k, x in dsr(ret, n, v).items() if k in ("dsr", "sr0", "var_sr")} if v else None
        d["n_all_ledger"] = self.ledger.n_trials() if self.ledger is not None else None
        ok = d["dsr"] >= THRESH["g12_dsr"]
        return Result("G12", ok, d, "" if ok else "dsr")

    # driver -----------------------------------------------------------
    def run(self, spec):
        r1, s1, x1 = self._run(spec, self.z.z1)
        results = []
        for g in ORDER:
            res = getattr(self, g.lower())(spec, r1, s1, x1)
            results.append(res)
            if self.ledger is not None and self.tid is not None:
                self.ledger.gate(self.tid, res.gate, res.passed, res.metrics)
            if not res.passed and self.stop:
                break
        failed = [r for r in results if not r.passed]
        furthest = failed[0].gate if failed else "EXAM"
        verdict = "PASS" if not failed else ("CONDITIONAL" if ORDER.index(furthest) >= ORDER.index("G9") else "REJECT")
        reason = REASON[furthest] if failed else ""
        return {"results": results, "rows": r1, "stats": s1, "extra": x1, "furthest": furthest,
                "verdict": verdict, "reason": reason}


def smc_trial_stats(ledger, min_trades=0):
    """Number of SMC-family trials and the variance of their per-trade Sharpe (over the trials
    with at least `min_trades` trades)."""
    if ledger is None:
        return 1, None
    size = {}
    if min_trades:
        for tid, metrics in ledger.db.execute("SELECT trial_id, metrics FROM gates WHERE gate IN ('G0','G1')"):
            m = json.loads(metrics)
            size[tid] = max(size.get(tid, 0), m.get("n", m.get("filled_setups", 0)))
    rows = ledger.db.execute("SELECT id, spec, sharpe FROM trials").fetchall()
    sh = []
    n = 0
    for tid, sp, s in rows:
        if json.loads(sp).get("family", "").startswith("smc"):
            n += 1
            if s is not None and math.isfinite(s) and size.get(tid, 0) >= min_trades:
                sh.append(s)
    var = float(np.var(sh, ddof=1)) if len(sh) >= 5 else None
    return n, var


def spec_hash(spec: dict) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]


def run_trial(spec, zones, account, ledger, note="", parent=None, generation=0, stop_on_fail=True, seed=7,
              cls=SMCGauntlet):
    tid = ledger.new_trial(spec, spec_hash(spec), parent, generation, account["name"], note)
    g = cls(zones, account, ledger, tid, seed=seed, stop_on_fail=stop_on_fail)
    out = g.run(spec)
    s = out["stats"]
    ledger.finish(tid, out["furthest"], out["verdict"], ORDER.index(out["furthest"]) if out["furthest"] in ORDER
                  else len(ORDER), float(s.get("sharpe", 0.0)), out["reason"])
    out["trial_id"] = tid
    return out


def summary_line(out) -> dict:
    s = out["stats"]
    return {"trial": out.get("trial_id"), "furthest": out["furthest"], "verdict": out["verdict"],
            "reason": out["reason"], "n": s["n"], "pf": round(s["pf"], 3), "net": round(s["net"], 2),
            "avg_r": round(s["avg_r"], 3), "win": round(s["win"], 3), "dd": round(s["max_dd_pct"], 3),
            "cost_share": round(s["cost_share"], 3) if math.isfinite(s["cost_share"]) else None,
            "veto": out["extra"]["veto"], "exits": out["extra"]["exits"],
            "gates": [(r.gate, r.passed, r.note) for r in out["results"]]}
