"""Attacks on the positive gold result of F1, thought of after it was known.

Usage: python runs/smc_full/red_team.py
Only data that F1 has already seen (gold 2010-2019 and the three comparison markets). Nothing here
can change the registered verdict or choose a new version; it shows how solid the +0.14R is.
"""
import json
import math
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import run_full as rf
from gauntlet import smc_exec as se
from gauntlet.market import load
from gauntlet.smc_gates import _year
from gauntlet.smc_placebo import nights

GOLD, SPEC, ACCT = None, None, None


def run(job):
    label, spec, kw, market = job
    m, acct = GOLD if market is None else market, dict(ACCT)
    if market is not None:
        acct["slip"] = 0.2 * float(np.median(m.spr))
    return label, rf.mean_r(se.run_event(spec, m, acct, **kw)[2]["r"])


def coin(hit):
    """Share of trades that touch +1R before -1R, and how many standard errors it is away from one half."""
    n = len(hit)
    return {"n": n, "share": float(hit.mean()), "z": float((hit.mean() - 0.5) / math.sqrt(0.25 / n))}


def main():
    global GOLD, SPEC, ACCT
    _, doc = rf.registered()
    z = rf.gold()
    GOLD, ACCT, SPEC = z.z1, doc["account"], json.loads((rf.HERE / "F1.json").read_text())["spec"]
    raw = z.base.gold
    old = GOLD.with_prices(*(getattr(raw, k)[np.searchsorted(raw.t, GOLD.t)] for k in "ohlc"))      # the prices of the day
    g = se.EventGauntlet(z, ACCT)
    jobs = [("costs of the day: old prices, old spread, 0.05 slippage", SPEC, {}, old),
            ("costs x1.5 (G3)", SPEC, {"spread_mult": 1.5, "slip_mult": 1.5}, None), ("one minute late (G4)", SPEC, {"delay": 1}, None)]
    jobs += [(f"neighbour {name}", child, {}, None) for name, child in g.neighbours(SPEC)]
    res = {}
    with ProcessPoolExecutor(4) as pool:
        res["runs"] = dict(pool.map(run, jobs))
    near = [v["pf"] for k, v in res["runs"].items() if k.startswith("neighbour")]
    res["neighbours"] = {"count": len(near), "pf_min": min(near), "pf_median": float(np.median(near)), "pf_max": max(near),
                         "share_pf_ge_0.9": float(np.mean(np.array(near) >= 0.9))}
    rows, _, ex = se.run_event(SPEC, GOLD, ACCT)
    r, year = ex["r"], np.array([_year(t) for t in GOLD.t[rows[:, 0].astype(int)]])
    top = np.sort(r)[::-1]
    res["sum_r"] = {"all": float(r.sum()), **{f"without_best_{k}": float(r.sum() - top[:k].sum()) for k in (3, 5, 10)}}
    rng = np.random.default_rng(2026)
    b = r[rng.integers(0, len(r), (20000, len(r)))]
    pf = np.where(b > 0, b, 0).sum(1) / -np.where(b < 0, b, 0).sum(1)
    res["bootstrap_95"] = {"mean_r": np.percentile(b.mean(1), [2.5, 97.5]).tolist(), "pf": np.percentile(pf, [2.5, 97.5]).tolist(),
                           "share_of_samples_below_zero": float((b.mean(1) <= 0).mean())}
    hit = rf.reached(GOLD, rows, ex["sl"], SPEC["params"]["horizon"])[1]
    res["one_r_before_the_stop_without_costs"] = {"gold": coin(hit), "gold 2010-2013": coin(hit[year < 2014]),
                                                  "gold 2014-2019": coin(hit[year >= 2014]), "gold buys": coin(hit[rows[:, 2] > 0]),
                                                  "gold sells": coin(hit[rows[:, 2] < 0])}
    night = nights(GOLD.t[rows[:, 0].astype(int)], GOLD.t[rows[:, 1].astype(int)])
    res["nights"] = {"trades_open_over_a_night": float((night > 0).mean()), "nights_per_trade": float(night.mean())}     # swap is not modelled
    free = [se.run_event(SPEC, GOLD, ACCT, spread_mult=0.0, slip_mult=0.0)[2]["r"]]
    others = []
    for sym, (a, c) in rf.MARKETS.items():
        m = load(sym).between(a, c)
        q, _, e = se.run_event(SPEC, m, ACCT, spread_mult=0.0, slip_mult=0.0)                     # as in markets.json without costs
        free.append(e["r"])
        others.append(rf.reached(m, q, e["sl"], SPEC["params"]["horizon"])[1])
        res["one_r_before_the_stop_without_costs"][sym] = coin(others[-1])
    res["one_r_before_the_stop_without_costs"]["three others together"] = coin(np.concatenate(others))
    res["all_markets_without_costs"] = rf.mean_r(np.concatenate(free))
    res["three_others_without_costs"] = rf.mean_r(np.concatenate(free[1:]))
    rf.save("red_team", res)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
