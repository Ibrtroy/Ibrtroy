"""Run Strategy A campaigns: the pre-registered grid, diagnostics, and repair rounds.

Usage: python -m gauntlet.smc_campaign round0
       python -m gauntlet.smc_campaign round --file specs/smc_round1.json
Every run is a ledger trial (family smc_*), so the DSR bar rises with each one.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import numpy as np

from .ledger import Ledger
from .market import Market, load
from .smc import make_spec, run_smc, variant, prepare
from .smc_gates import run_trial, summary_line, THRESH
from .zones import STRESS_FIXED, Zones, _exclude

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runs" / "smc"

BTC_STRESS = {"covid": ("2020-02-20", "2020-04-15"), "may_2021": ("2021-05-01", "2021-06-01"),
              "luna": ("2022-05-01", "2022-07-01"), "ftx": ("2022-11-01", "2022-12-01")}


@dataclass
class BtcZones:
    btc: Market

    @cached_property
    def ref_price(self) -> float:
        d = self.btc.derived()
        last = np.unique(d["day"])[-20:]
        return float(np.median(self.btc.c[np.isin(d["day"], last)]))

    @cached_property
    def z1(self):
        return _exclude(self.btc.between("2018-01-01", "2022-01-01", name="BTC_Z1"), BTC_STRESS.values())

    @cached_property
    def z2(self):
        return _exclude(self.btc.between("2022-01-01", "2024-01-01", name="BTC_Z2"), BTC_STRESS.values())

    @cached_property
    def z3(self):
        return {k: self.btc.between(a, b, name=k) for k, (a, b) in BTC_STRESS.items()}

    @property
    def z4(self):
        return {}

    def z5(self):
        from .zones import synthetic
        base = self.z2
        out = {f"boot_{i}": synthetic(base, 1000 + i, noise=0.1, name=f"boot_{i}") for i in range(6)}
        out["vol_x2"] = synthetic(base, 2001, vol=2.0, name="vol_x2")
        return out

    def sandbox(self):
        return self.btc.between("2026-12-01", "2027-01-01", name="BTC_sandbox")


# Amendment A1 (specs/smc_amendment_A1.json): Z0 = gold 2010-2015 extends the in-sample zone
Z0_YEARS = range(2010, 2016)
A1_STRESS = {"gold_top_2011": ("2011-08-01", "2011-10-01"), "snb_2015": ("2015-01-14", "2015-01-22")}


def concat(ms, name):
    ms = [m for m in ms if len(m)]
    return Market(name, np.concatenate([m.t for m in ms]), np.concatenate([m.o for m in ms]),
                  np.concatenate([m.h for m in ms]), np.concatenate([m.l for m in ms]),
                  np.concatenate([m.c for m in ms]), np.concatenate([m.spr for m in ms]), ms[0].contract, tf=1)


class GoldZonesX:
    """Z1X = Z0 (2010-2015, each year scaled to today's level) + Z1; Z3 gains the A1 stress windows.
    Everything else is the base gauntlet's zones."""

    def __init__(self, base: Zones):
        self.base = base

    @cached_property
    def z0(self) -> Market:
        g = self.base.gold
        stress = list(STRESS_FIXED.values()) + list(A1_STRESS.values())
        parts = [self.base._today(_exclude(g.between(f"{y}-01-01", f"{y + 1}-01-01", name=f"Z0_{y}"), stress))
                 for y in Z0_YEARS]
        return concat(parts, "Z0")

    @cached_property
    def z1(self) -> Market:
        return concat([self.z0, self.base.z1], "Z1X")

    @property
    def z2(self):
        return self.base.z2

    @cached_property
    def z3(self):
        out = dict(self.base.z3)
        for k, (a, b) in A1_STRESS.items():
            m = self.base._today(self.base.gold.between(a, b, name=k))
            if len(m) > 2000:
                out[k] = m
        return out

    @property
    def z4(self):
        return self.base.z4

    def z5(self):
        return self.base.z5()


def accounts():
    return {a["name"]: a for a in json.loads((ROOT / "config" / "accounts.json").read_text())["accounts"]}


def _save(name, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(rows, indent=1, default=float))


def r_profile(rows, extra, m):
    """Diagnostics of one run: R distribution, sessions, exits, sides."""
    if not len(rows):
        return {"n": 0}
    pr = prepare(m)
    r = extra["r"]
    lon = pr["nymin"][rows[:, 0].astype(int)] < 360
    out = {"n": int(len(rows)), "avg_r": float(r.mean()), "median_r": float(np.median(r)),
           "win_r": float((r > 0).mean()), "sum_r": float(r.sum()),
           "london": {"n": int(lon.sum()), "sum_r": float(r[lon].sum())},
           "ny": {"n": int((~lon).sum()), "sum_r": float(r[~lon].sum())},
           "long": {"n": int((rows[:, 2] > 0).sum()), "sum_r": float(r[rows[:, 2] > 0].sum())},
           "short": {"n": int((rows[:, 2] < 0).sum()), "sum_r": float(r[rows[:, 2] < 0].sum())},
           "exits": extra["exits"], "veto": extra["veto"],
           "r_hist": np.histogram(np.clip(r, -2, 6), bins=[-2, -1.05, -0.5, -0.05, 0.05, 1, 2, 3, 6])[0].tolist()}
    return out


def round0(seed=7):
    """The frozen grid: gold 2x2 x 2 accounts; BTC 2x2 x {weekdays, all}, literal + diagnostic."""
    led = Ledger()
    acc = accounts()
    z = Zones.build()
    out = []
    for tp in ("lit", "skip"):
        for be in (False, True):
            for an in ("acct_500", "acct_2000"):
                spec = make_spec("XAUUSD", tp_mode=tp, be=be)
                res = run_trial(spec, z, acc[an], led, note=f"round0 frozen grid {tp} be={be}", seed=seed)
                line = summary_line(res)
                line.update(symbol="XAUUSD", tp=tp, be=be, account=an)
                line["profile"] = r_profile(res["rows"], res["extra"], z.z1)
                out.append(line)
                print(json.dumps({k: line[k] for k in ("trial", "symbol", "tp", "be", "account", "furthest",
                                                       "reason", "n", "pf", "avg_r")}))
    _save("round0_gold", out)
    btc_out = btc_round0(led, acc)
    return out, btc_out


def btc_round0(led, acc):
    bz = BtcZones(load("BTCUSD"))
    ref = bz.ref_price
    out = []
    for days in ("weekdays", "all"):
        for tp in ("lit", "skip"):
            for be in (False, True):
                for cm in ("literal", "diagnostic"):
                    spec = make_spec("BTCUSD", tp_mode=tp, be=be, days=days, cost_mode=cm, ref_price=ref)
                    res = run_trial(spec, bz, acc["acct_500"], led,
                                    note=f"round0 BTC {cm} {days} {tp} be={be}" +
                                    (" (diagnostic, never promotable)" if cm == "diagnostic" else ""))
                    line = summary_line(res)
                    line.update(symbol="BTCUSD", tp=tp, be=be, days=days, cost_mode=cm, ref_price=ref)
                    line["profile"] = r_profile(res["rows"], res["extra"], bz.z1)
                    if cm == "diagnostic":
                        line["break_even"] = btc_break_even(spec, bz, acc["acct_500"])
                    out.append(line)
                    print(json.dumps({k: line.get(k) for k in ("trial", "days", "tp", "be", "cost_mode", "furthest",
                                                               "reason", "n", "pf", "avg_r")}))
    _save("round0_btc", out)
    return out


def btc_break_even(spec, bz, acct):
    """Gross edge per trade in bps of price, Z1 and Z2: the most a round trip may cost."""
    res = {}
    for name, m in (("Z1", bz.z1), ("Z2", bz.z2)):
        rows, st, ex = run_smc(spec, m, acct)
        if not len(rows):
            res[name] = {"n": 0}
            continue
        qty = acct["lot"] * m.contract
        bps = rows[:, 5] / (rows[:, 8] * qty * rows[:, 3]) * 1e4
        dist_bps = ex["setups"][ex["setups"][:, 6] == 1][:len(rows), 5] / rows[:, 8] * 1e4
        res[name] = {"n": int(len(rows)), "gross_bps_per_trade": float(bps.mean()),
                     "median_stop_bps": float(np.median(dist_bps)), "avg_r": float(ex["r"].mean()),
                     "pf": st["pf"]}
    return res


def run_round(name, candidates, seed=7, symbol_zones=None):
    """candidates: list of {"name", "hypothesis", "spec"} written to disk before this call."""
    led = Ledger()
    acc = accounts()
    z = symbol_zones or Zones.build()
    out = []
    for c in candidates:
        res = run_trial(c["spec"], z, acc[c.get("account", "acct_500")], led,
                        note=f"{name}: {c['name']} | {c['hypothesis']}", seed=seed)
        line = summary_line(res)
        line.update(name=c["name"], hypothesis=c["hypothesis"])
        line["profile"] = r_profile(res["rows"], res["extra"], z.z1)
        line["gate_metrics"] = {r.gate: r.metrics for r in res["results"]}
        out.append(line)
        print(json.dumps({k: line[k] for k in ("trial", "name", "furthest", "reason", "n", "pf", "avg_r")}))
    _save(name, out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    ap.add_argument("--file")
    a = ap.parse_args()
    if a.cmd == "round0":
        round0()
    elif a.cmd == "round":
        spec = json.loads(Path(a.file).read_text())
        z = GoldZonesX(Zones.build()) if spec.get("zones") == "Z1X" else None
        out = run_round(spec["round"], spec["candidates"], symbol_zones=z)
        if z is not None:   # A1 pre-registered check: Z0 alone (unseen years for 2016-2019 designs)
            acc = accounts()
            for c, line in zip(spec["candidates"], out):
                rows, st, ex = run_smc(c["spec"], z.z0, acc[c.get("account", "acct_500")])
                line["z0_alone"] = {"n": st["n"], "pf": st["pf"], "avg_r": st["avg_r"], "net": st["net"],
                                    "max_dd": st["max_dd_pct"]}
                print(json.dumps({"name": c["name"], "z0_alone": line["z0_alone"]}, default=float))
            _save(spec["round"], out)


if __name__ == "__main__":
    main()
