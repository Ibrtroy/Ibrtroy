"""Attacks on the rejection of F2, thought of after it was known: did a bug or one of my own decisions
cause it, and why do buys lose more than sells?

Usage, from the gauntlet folder: python runs/smc_f2/red_team.py
Only gold 2010-2019, which F2 has already seen, and simulated prices. Nothing here can change the
registered verdict or become a new version.
"""
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import run_f2 as rf
from gauntlet import smc_exec as se
from gauntlet import smc_f2 as f2
from gauntlet import smc_placebo as pb
from gauntlet.smc_gates import _year

FREE = {"spread_mult": 0.0, "slip_mult": 0.0}
GOLD, ACCT = None, None


def upside_down(m):
    """The same market with buys and sells exchanged. The spread stays where it is, so only a run without costs may be compared."""
    top = 2 * float(m.h.max())
    return m.with_prices(top - m.o, top - m.l, top - m.h, top - m.c, m.spr)


def by_side(rows, r):
    return {"buy": rf.mean_r(r[rows[:, 2] > 0]), "sell": rf.mean_r(r[rows[:, 2] < 0])}


def run(job):
    label, spec, kw = job
    return label, rf.mean_r(se.run_event(spec, GOLD, ACCT, **kw)[2]["r"])


def coin_market(seed, steps=60):
    """Ten years of a walk without any edge, sixty steps a minute, so the high, the low and the close of a minute belong
    to one path. The market of smc_placebo draws its wicks separately, which costs a tight stop about 0.02R."""
    m, rng = pb.random_market(3653, seed=seed), np.random.default_rng(seed)
    size = 0.26 * (0.6 + np.exp(-((m.t % 86400 / 3600 - 14.5) / 3) ** 2)) / np.sqrt(steps)
    o, h, l, c, x = *(np.empty(len(m)) for _ in range(4)), 1300.0
    for a in range(0, len(m), 50_000):
        cut = slice(a, a + 50_000)
        path = (rng.standard_normal((len(size[cut]), steps)) * size[cut, None]).ravel().cumsum().reshape(-1, steps) + x
        o[cut] = np.r_[x, path[:-1, -1]]
        c[cut], x = path[:, -1], path[-1, -1]
        h[cut], l[cut] = np.maximum(path.max(1), o[cut]), np.minimum(path.min(1), o[cut])
    return m.with_prices(o, h, l, c)


def simulated(seed):
    rows, _, ex = se.run_event(f2.make_f2(), coin_market(seed), ACCT, **FREE)
    return rows[:, 2], ex["r"]


def main():
    global GOLD, ACCT
    _, doc = rf.registered()
    z = rf.gold()
    GOLD, ACCT, spec = z.z1, doc["account"], doc["spec"]
    res = {}
    rows, _, ex = se.run_event(spec, GOLD, ACCT, **FREE)
    res["without_costs_by_side"] = by_side(rows, ex["r"])
    turned, _, ex2 = se.run_event(spec, upside_down(GOLD), ACCT, **FREE)
    a, b = ({(int(i), s * int(d)) for i, d in x[:, [0, 2]]} for x, s in ((rows, 1), (turned, -1)))
    # the few that differ: an M15 candle that is a swing high and a swing low at once is read as the high, as in the library
    res["upside_down"] = {"trades": len(rows), "not_in_the_mirror": len(a - b), "only_in_the_mirror": len(b - a),
                          "buys_there": rf.mean_r(ex2["r"][turned[:, 2] > 0]), "sells_there": rf.mean_r(ex2["r"][turned[:, 2] < 0])}
    paid, _, ex3 = se.run_event(spec, GOLD, ACCT)
    year = np.array([_year(t) for t in GOLD.t[paid[:, 0].astype(int)]])
    res["after_costs_by_year_and_side"] = {int(y): {k: round(v["mean_r"], 3) for k, v in by_side(paid[year == y], ex3["r"][year == y]).items()}
                                           for y in range(2010, 2020)}
    r, rng = ex3["r"], np.random.default_rng(2026)
    b = np.array([r[rng.integers(0, len(r), len(r))].mean() for _ in range(5000)])
    res["bootstrap_95_mean_r"] = np.percentile(b, [2.5, 97.5]).tolist()
    children = se.EventGauntlet(z, ACCT).neighbours(spec) + [("stop at the extreme itself, as in the video", f2.make_f2(buffer=0.0)),
                                                            ("target 3R", f2.make_f2(rr=3.0))]
    jobs = [(f"{name}{tail}", child, kw) for name, child in children for tail, kw in (("", {}), (" without costs", FREE))]
    shares = [(f"{share:.0%}", spec, {"spread_mult": share, "slip_mult": share}) for share in (1.0, 0.75, 0.5, 0.25, 0.1, 0.0)]
    with ProcessPoolExecutor(4) as pool:
        res["variants"] = dict(pool.map(run, jobs))
        res["share_of_the_real_costs"] = dict(pool.map(run, shares))
        sims = list(pool.map(simulated, range(201, 209)))
    side, free = (np.concatenate(x) for x in zip(*sims))
    res["simulated_without_costs"] = {"all": rf.mean_r(free), "buy": rf.mean_r(free[side > 0]), "sell": rf.mean_r(free[side < 0])}
    rf.save("red_team", res)
    print(json.dumps(res, indent=1, default=float))


if __name__ == "__main__":
    main()
