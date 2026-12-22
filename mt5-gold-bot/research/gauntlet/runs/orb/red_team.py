"""Attack on the registered Nasdaq result (runs/orb/orb_box.json). Post hoc: it cannot change the verdict.

Run: python runs/orb/red_team.py  ->  red_team.json
"""
import json

import numpy as np

import run_orb as ro
from gauntlet import orb
from gauntlet.stats_tools import dsr

RNG = np.random.default_rng(7)


def blocks(x, n, draws):
    """`draws` resampled paths of n trades, in blocks of five."""
    ix = RNG.integers(0, len(x), (draws, n // 5 + 1, 1)) + np.arange(5)
    return x[ix.reshape(draws, -1)[:, :n] % len(x)]


def drawdown(eq):
    return (np.maximum.accumulate(np.concatenate([np.zeros_like(eq[..., :1]), eq], -1), -1)[..., 1:] - eq).max(-1)


def main():
    raw, now, _ = ro.prepared("USATECHIDXUSD")
    ry = ro.years(raw)
    s = now.between("2016-01-04", "2024-06-21")
    run = lambda **k: orb.run(s, "D", 3, **{"slip": 0.5, **k})
    r = run(); f = orb.filled(r); x, side, day, yr = r[f, 8], r[f, 1], s.dates[f], ro.years(s)[f]
    saved = json.loads((ro.HERE / "orb_box.json").read_text())["NQ"]["today_scaled"]["base"]
    assert len(x) == saved["trades"] and abs(x.sum() - saved["net_r"]) < 1e-6, "not the registered result any more"
    mean, sd, eq = x.mean(), x.std(ddof=1), np.cumsum(x)
    under, cur, longest, span = eq < np.maximum.accumulate(np.r_[0, eq])[1:], 0, 0, None
    for i, u in enumerate(under):
        cur = cur + 1 if u else 0
        if cur > longest:
            longest, span = cur, [str(day[i - cur + 1]), str(day[i])]
    yy = len(np.unique(s.dates.astype("datetime64[M]"))) / 12
    year, quarter = blocks(x, 248, 10_000).sum(1), blocks(x, 62, 10_000).sum(1)
    at = lambda m: float((lambda q: q[orb.filled(q), 8].mean())(run(slip=0.5 * m, spread_mult=m)))
    lo, hi = 1.0, 10.0
    while hi - lo > 0.01:
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if at(mid) > 0 else (lo, mid)
    out = {
        "status": "post hoc, describes the registered result and cannot change it",
        "trades": len(x), "mean_r": mean, "sd_r": sd, "t": mean / sd * len(x) ** 0.5,
        "before_costs_r": at(0), "mean_cost_r": float(r[f, 12].mean()), "costs_that_erase_it": round(lo, 2),
        "median_round_trip_cost_points": float(np.median(r[f, 12] * r[f, 6])), "round_trip_points_that_erase_it": float(np.median(r[f, 12] * r[f, 6]) * lo),
        "long_r": x[side > 0].mean(), "short_r": x[side < 0].mean(),
        "without_best_20_days_r": np.sort(x)[:-20].mean(), "without_2022_r": x[yr != 2022].mean(),
        "deflated_sharpe_by_trials": {str(n): round(dsr(x, n)["dsr"], 3) for n in (1, 5, 13, 33)},
        "trades_per_year": len(x) / yy, "r_per_year": x.sum() / yy,
        "max_drawdown_r": drawdown(eq), "bootstrap_drawdown_r_p95": np.quantile(drawdown(np.cumsum(blocks(x, len(x), 4000), 1)), 0.95),
        "longest_under_water_trades": longest, "longest_under_water_from_to": span,
        "one_year": {"positive": (year > 0).mean(), "p05_p50_p95": np.quantile(year, [.05, .5, .95]).round(1).tolist()},
        "three_months": {"positive": (quarter > 0).mean(), "p05_p50_p95": np.quantile(quarter, [.05, .5, .95]).round(1).tolist()},
        "trades_to_prove_it_forward": ((1.645 + 0.842) * sd / mean) ** 2,
        "index_and_spread_by_year": {str(y): {"index_median": float(np.median(raw.o[ry == y, 0])),
                                              "spread_median_points_0935_1030": round(float(np.median(raw.spr[ry == y, 35:91])), 2)}
                                     for y in np.unique(ry)},
    }
    (ro.HERE / "red_team.json").write_text(json.dumps(out, indent=1, default=float))
    print(json.dumps(out, indent=1, default=float))


if __name__ == "__main__":
    main()
