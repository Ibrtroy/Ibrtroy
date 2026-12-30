"""usage: evaluate.py train | validate | round1 | round2 | round3 | final
train     all 936 cells on the train files, writes output/train_grid.csv and output/candidates.csv
validate  the candidates on 2025, freezes at most 3 cells in output/frozen.json
roundN    the frozen cells of round N on the first hidden chunk that is still closed, once: refuses to run again when output/roundN.json exists
final     the best survivor on 2026, once
Trade files come from run_grid.py, one folder per period: $SMC_OUT/{train,valid,h1,h2,h3,final}."""
import json, os, sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

import engine
from patterns import PATTERNS, OPP, cell_trades

SYMBOL, OUT = "XAUUSDm", Path(__file__).parent / "output"
SRC = Path(os.environ.get("SMC_OUT", "/tmp/claude-0/s/151095562970/scratchpad/out"))
PERIODS = dict(train=("2022-01", "2024-12"), valid=("2025-01", "2025-12"),
               h1=("2017-01", "2018-12"), h2=("2019-01", "2020-12"), h3=("2021-01", "2021-12"),
               final=("2026-01", "2026-12"))
ROUNDS = dict(round1="frozen.json", round2="frozen2.json", round3="frozen3.json")
LEVEL = dict(final=0.95)  # rounds share the 5% error: 98.3% each
KEY = ["pattern", "tf", "entry", "stop", "target"]
TAUGHT = tuple(PATTERNS)  # search.py adds round 2 names to PATTERNS later


def cells():
    for p in TAUGHT:
        targets = ["1R", "2R", "3R", "LIQ"] + (["OPP"] if p in OPP else []) + (["MM"] if p == "P12" else [])
        for tf in (1,) if p == "P18" else (5, 15):
            for e in engine.ENTRIES:
                for s in engine.STOPS:
                    for g in targets:
                        yield p, tf, e, s, g


def day_t(r, day):
    """t of the mean with trades of one day treated as one cluster."""
    if len(r) < 2:
        return np.nan
    e = pd.Series(r - r.mean()).groupby(np.asarray(day)).sum().to_numpy()
    return r.mean() / (np.sqrt((e ** 2).sum()) / len(r)) if (e ** 2).sum() > 0 else np.nan


def summary(x, stop, target):
    col = f"{stop}_{target}"
    r, day = x["R_" + col].to_numpy(), x.t_entry.dt.date
    if not len(r):
        return dict(n=0)
    risk = (x.price - x["stop_" + stop]).abs()
    gain, loss = r[r > 0].sum(), -r[r < 0].sum()
    yearly = pd.Series(r).groupby(x.t_entry.dt.year.to_numpy()).mean()
    return dict(n=len(r), win=(r > 0).mean(), mean_R=r.mean(), pf=gain / loss if loss else np.inf, t=day_t(r, day),
                mae=x["mae_R_" + col].median(), avg_win=r[r > 0].mean() if gain else 0.0,
                risk=risk.median(), usd=(r * risk).mean(), usd_worst=(r * risk).min(), years_pos=int((yearly > 0).sum()),
                per_week=len(r) / max((x.t_entry.max() - x.t_entry.min()).days / 7, 1))


def trades_of(files, cell):
    p, tf, e, s, g = cell
    g = OPP[p] if g == "OPP" else g
    return cell_trades(files[tf], p, e, s, g), s, g


def read(period, tfs=(1, 5, 15)):
    return {tf: pd.read_pickle(SRC / period / f"{SYMBOL}_{tf}m.pkl") for tf in tfs}


def grid(files):
    return pd.DataFrame([dict(zip(KEY, c), **summary(*trades_of(files, c))) for c in cells()])


def candidates(g):
    """PREREG selection. Win rates within 2 points of the best remaining one are equal, then the smaller adverse move wins."""
    plateau = (g.mean_R > 0).groupby([g.pattern, g.tf]).transform("mean")
    left = g[(g.n >= 200) & (g.mean_R > 0) & (g.years_pos >= 2) & (g.pf >= 1.10) & (plateau >= 0.5)]
    order = []
    while len(left):
        order.append(left[left.win >= left.win.max() - 0.02].mae.idxmin())
        left = left.drop(order[-1])
    return g.loc[order]


def boot_lower(r, day, level=0.95, reps=5000, seed=1):
    """One-sided lower bound of the mean, resampling whole days."""
    g = pd.DataFrame(dict(r=r, d=np.asarray(day))).groupby("d").r.agg(["sum", "size"]).to_numpy()
    i = np.random.default_rng(seed).integers(0, len(g), (reps, len(g)))
    s = g[i].sum(1)
    return float(np.quantile(s[:, 0] / s[:, 1], 1 - level))


def random_means(x, stop, target, m1, reps=200, seed=1):
    """Mean R of `reps` random copies: same month, New York hour, side, stop size, target multiple and exits."""
    rng = np.random.default_rng(seed)
    ny = m1.index.tz_localize("UTC").tz_convert(engine.NY)
    pool = pd.Series(np.arange(len(m1))).groupby([ny.year * 100 + ny.month, ny.hour]).indices
    t = pd.DatetimeIndex(x.t_entry).tz_localize("UTC").tz_convert(engine.NY)
    rows = np.stack([rng.choice(pool[k], reps) for k in zip(t.year * 100 + t.month, t.hour)])  # trade, copy
    d, risk = x.d.to_numpy(), (x.price - x["stop_" + stop]).abs().to_numpy()
    goal = {"LIQ": "liq", "MM": "mm"}.get(target, target.lower())
    multiple = np.array([float(target[0])] * len(x)) if target[0].isdigit() else (x[goal] - x.price).abs().to_numpy() / risk
    r, D, K = rows.ravel(), np.repeat(d, reps), np.repeat(risk, reps)
    sp = m1.sp.to_numpy()[r]
    price = np.where(D > 0, m1.ao.to_numpy()[r] + 0.5 * sp, m1.o.to_numpy()[r] - 0.5 * sp)
    fake = pd.DataFrame(dict(d=D, row=r, t_entry=m1.index[r], price=price, at_open=True, sp=sp, stop_ZONE=price - D * K,
                             stop_SWEEP=price - D * K, liq=price + D * K * np.repeat(multiple, reps)))
    saved = engine.STOPS, engine.TARGETS
    engine.STOPS, engine.TARGETS = ("ZONE",), ("1R", "2R", "3R", "LIQ")
    try:
        out = engine.outcomes(fake, m1)["R_ZONE_LIQ"].to_numpy().reshape(rows.shape)
    finally:
        engine.STOPS, engine.TARGETS = saved
    return np.nanmean(out, 0)


def deflated_sharpe(r, trial_sharpes, N=None):
    """Bailey and Lopez de Prado (2014): chance that the true Sharpe is above the best of N lucky trials."""
    sr, n, N = r.mean() / r.std(ddof=1), len(r), N or len(trial_sharpes)
    z = (r - r.mean()) / r.std()
    g = 0.5772156649
    best = np.std(trial_sharpes, ddof=1) * ((1 - g) * norm.ppf(1 - 1 / N) + g * norm.ppf(1 - 1 / (N * np.e)))
    return float(norm.cdf((sr - best) * np.sqrt(n - 1) / np.sqrt(1 - (z ** 3).mean() * sr + ((z ** 4).mean() - 1) / 4 * sr ** 2)))


def trial_sharpes():
    """Sharpe per trade of every scored cell and the number of cells tried, all rounds."""
    found = [pd.read_csv(OUT / "train_grid.csv")] + [pd.read_pickle(f) for f in sorted(SRC.glob("round*_grid.pkl"))]
    pbo = OUT / "round2_pbo.json"
    tried = len(found[0]) + (json.loads(pbo.read_text())["cells_in_space"] if pbo.exists() else 0)
    # a cell with a handful of trades has a huge meaningless Sharpe, so the spread is taken from cells with 100 trades or more
    return np.concatenate([np.nan_to_num((g.t / np.sqrt(g.n)).to_numpy()) for g in (f[f.n >= 100] for f in found)]), tried


def judge(frozen, period, trials, tried):
    m1 = engine.load(SYMBOL, *(pd.Period(p, "M").to_timestamp(how=how) for p, how in zip(PERIODS[period], ("s", "e"))))
    res = []
    for cell in map(tuple, frozen):
        x, s, k = trades_of(read(period, (cell[1],)), cell)
        r, rnd = x[f"R_{s}_{k}"].to_numpy(), random_means(x, s, k, m1)
        a = dict(cell=cell, **summary(x, s, k), lower=boot_lower(r, x.t_entry.dt.date, LEVEL.get(period, 1 - 0.05 / 3)),
                 random95=float(np.quantile(rnd, 0.95)), random_mean=float(rnd.mean()), dsr=deflated_sharpe(r, trials, tried), dsr_q5=deflated_sharpe(r, trials, tried + 311))
        passed = a["lower"] > 0 and a["mean_R"] > a["random95"] and a["pf"] >= 1.10
        a["verdict"] = "survived" if passed else "unproven" if a["mean_R"] > 0 else "rejected"
        res.append(a)
    return res


def show(g):
    print(g.round(3).to_string(index=False))


def main(step):
    OUT.mkdir(exist_ok=True)
    if step == "train":
        g = grid(read("train"))
        g.to_csv(OUT / "train_grid.csv", index=False, float_format="%.5g")
        c = candidates(g)
        c.to_csv(OUT / "candidates.csv", index=False, float_format="%.5g")
        print(len(g), "cells,", (g.mean_R > 0).sum(), "with mean R > 0,", len(c), "candidates")
        show(c.head(20))
    elif step == "validate":
        c = pd.read_csv(OUT / "candidates.csv")
        files = read("valid")
        v = pd.DataFrame([dict(zip(KEY, k), **summary(*trades_of(files, k))) for k in c[KEY].itertuples(index=False, name=None)])
        v.to_csv(OUT / "validation.csv", index=False, float_format="%.5g")
        keep = v[v.mean_R > 0].head(3)
        (OUT / "frozen.json").write_text(json.dumps(keep[KEY].values.tolist()))
        show(v.head(20)); print("frozen:", keep[KEY].values.tolist())
    elif step in ROUNDS or step == "final":
        done = OUT / f"{step}.json"
        if done.exists():
            sys.exit(f"{step} was already opened once")
        opened = {k: json.loads((OUT / f"{k}.json").read_text()) for k in ROUNDS if (OUT / f"{k}.json").exists()}
        if step == "final":
            frozen = [a["cell"] for o in opened.values() for a in o["cells"] if a["verdict"] == "survived"][:1]
            period = "final"
        else:
            f = OUT / ROUNDS[step]
            frozen = json.loads(f.read_text()) if f.exists() else []
            period = next(h for h in ("h1", "h2", "h3") if h not in [o["period"] for o in opened.values()])
        if not frozen:
            sys.exit("nothing is frozen, hidden data stays closed")
        for cell in frozen:
            if "+" in cell[0] or cell[0] not in PATTERNS:
                import search
                search.register(cell[0])
        trials, tried = trial_sharpes()
        res = dict(period=period, trials=tried, cells=judge(frozen, period, trials, tried))
        done.write_text(json.dumps(res, default=float, indent=1))
        print(json.dumps(res, default=float, indent=1))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
