"""usage: search.py      Round 2: every filter set on every zone kind, luck measured with CSCV. Rules in _shared/PREREG.md.
Reads $SMC_OUT/{train,valid}, writes output/round2_pbo.json and, only if the round stands, output/round2_grid.csv and frozen2.json."""
import json
from itertools import combinations, product

import numba as nb
import numpy as np
import pandas as pd

import engine
import evaluate as ev
from patterns import PATTERNS

FAMILIES = [
    dict(MSS=lambda x: x.btype == "MSS", BOS=lambda x: x.btype == "BOS"),
    dict(SWEEP=lambda x: x.sweep > 0, SW_PD=lambda x: x.sweep & 2 > 0, SW_ASIA=lambda x: x.sweep & 4 > 0, SW_H4=lambda x: x.sweep & 8 > 0,
         SW_SWING=lambda x: x.sweep & 1 > 0, SW_EQUAL=lambda x: x.sweep & 16 > 0),
    dict(GAP=lambda x: x.hasFVG), dict(IDM=lambda x: x.idm), dict(SECOND=lambda x: x.second), dict(DOUBLE=lambda x: x["eq"]),
    dict(CHEAP=lambda x: x.disc, EXPENSIVE=lambda x: ~x.disc.astype(bool)),
    dict(H1_WITH=lambda x: x.htf == x.d, H1_AGAINST=lambda x: x.htf == -x.d),
    dict(DAILY=lambda x: x.dbias == x.d), dict(CRT=lambda x: x.crt == x.d),
    dict(NY20_01=lambda x: (x.hour >= 20) | (x.hour <= 1), NY02_04=lambda x: x.hour.between(2, 4),
         NY08_10=lambda x: x.hour.between(8, 10), NY13_15=lambda x: x.hour.between(13, 15))]
FILTERS = {k: f for fam in FAMILIES for k, f in fam.items()}
BIT = {k: 1 << i for i, k in enumerate(FILTERS)}
SETS = [names for n in range(4) for fams in combinations(FAMILIES, n) for names in product(*fams)]
KINDS, TARGETS = ("OB", "FVG", "GOLD", "BB", "IFVG"), ("1R", "2R", "3R", "LIQ")
EXITS = list(product(engine.ENTRIES, engine.STOPS, TARGETS))
BLOCKS, MIN_N = 16, 200


def name_of(kind, names):
    return "+".join((kind,) + tuple(names))


def register(name):
    """Lets evaluate.py read a round 2 cell like any taught pattern."""
    kind, *names = name.split("+")
    PATTERNS[name] = lambda x: np.logical_and.reduce([x.kind == kind] + [FILTERS[k](x).astype(bool) for k in names])


@nb.njit(parallel=True, cache=False)
def walk(mask, start, stop, r, block, want):
    """Per filter set and block: trades, wins, gain, loss, sum of squares. One open trade at a time, as in patterns.cell_trades."""
    out = np.zeros((len(want), BLOCKS, 5))
    for i in nb.prange(len(want)):
        free = np.iinfo(np.int64).min
        for j in range(len(mask)):
            if mask[j] & want[i] == want[i] and start[j] > free:
                free = stop[j]
                a = out[i, block[j]]
                a[0] += 1
                a[4] += r[j] * r[j]
                if r[j] > 0:
                    a[1] += 1
                    a[2] += r[j]
                else:
                    a[3] -= r[j]
    return out


def tally(files, months):
    """Array [group = kind x timeframe x filter set, 24 exits, block, 5 numbers] and the group names."""
    want = np.array([sum(BIT[k] for k in s) for s in SETS], np.int64)
    parts, groups = [], []
    for tf, x in files.items():
        x = x.sort_values(["row", "zid"], kind="stable")
        mask = sum(np.where(f(x).astype(bool), BIT[k], 0) for k, f in FILTERS.items())
        block = np.minimum(((x.t_entry.dt.year - months[0]) * 12 + x.t_entry.dt.month - 1).to_numpy() // 3, BLOCKS - 1)
        start = x.t_entry.to_numpy().astype("datetime64[ns]").astype(np.int64)
        for kind in KINDS:
            cell = []
            for e, s, g in EXITS:
                r = x[f"R_{s}_{g}"].to_numpy()
                k = ((x.kind == kind) & (x.entry == e)).to_numpy() & ~np.isnan(r)
                end = x[f"x_{s}_{g}"].to_numpy()[k].astype("datetime64[ns]").astype(np.int64)
                cell.append(walk(mask[k].astype(np.int64), start[k], end, r[k], block[k].astype(np.int64), want))
            parts.append(np.stack(cell, 1))
            groups += [(name_of(kind, s), tf) for s in SETS]
    return np.concatenate(parts), groups


def cscv(a, min_n=MIN_N, pick_by="win"):
    """Picks on 8 blocks, scores on the other 8, over all splits. Returns PBO, share of picks that make money when hidden, details."""
    g, e = np.nonzero(a[..., 0].sum(2) >= min_n)
    x = a[g, e].astype(np.float32)  # cell, block, number
    if not len(x):
        return dict(cells=0, pbo=1.0, hidden_positive=0.0)
    n, win, gain, loss, sq = (x[..., i] for i in range(5))
    starts = np.flatnonzero(np.r_[True, g[1:] != g[:-1]])
    size = np.diff(np.r_[starts, len(g)])
    splits = np.array([[b in c for b in range(BLOCKS)] for c in combinations(range(BLOCKS), BLOCKS // 2)], np.float32)
    bad = good = none = 0
    hidden = []
    for S in np.array_split(splits, max(1, len(splits) // 64)):
        N, W, G, L = (m @ S.T for m in (n, win, gain, loss))
        with np.errstate(divide="ignore", invalid="ignore"):
            pos = G > L
            near = np.repeat(np.add.reduceat(pos, starts, dtype=np.int32) >= 0.5 * size[:, None], size, 0)
            if pick_by == "t":
                mean = (G - L) / N
                score = mean * np.sqrt(N / np.maximum((sq @ S.T) / N - mean ** 2, 1e-9))
            else:
                score = W / N
            rate = np.where((N >= min_n / 2) & pos & (G >= 1.1 * L) & near, score, -1)
            out = ((gain - loss) @ (1 - S).T) / (n @ (1 - S).T)
        best = rate.argmax(0)
        c = np.arange(S.shape[0])
        ok = rate[best, c] > 0
        pick = out[best, c]
        none += int((~ok).sum())
        bad += int((~ok | ~(pick > np.nanmedian(out, 0))).sum())
        good += int((ok & (pick > 0)).sum())
        hidden += pick[ok].tolist()
    return dict(cells=len(x), splits=len(splits), pbo=bad / len(splits), hidden_positive=good / len(splits), no_pick=none / len(splits),
                hidden_mean_R=float(np.mean(hidden)) if hidden else None)


def table(a, groups, min_n=MIN_N):
    """All cells with enough trades, in the columns evaluate.candidates and evaluate.judge expect."""
    g, e = np.nonzero(a[..., 0].sum(2) >= min_n)
    y = a[g, e].reshape(len(g), 4, 4, 5).sum(2)  # cell, year, number
    n, win, gain, loss, sq = y.sum(1).T
    mean = (gain - loss) / n
    d = pd.DataFrame([groups[i] + EXITS[j] for i, j in zip(g, e)], columns=ev.KEY)
    return d.assign(n=n.astype(int), win=win / n, mean_R=mean, pf=gain / np.maximum(loss, 1e-9),
                    t=mean / np.sqrt(np.maximum(sq / n - mean ** 2, 1e-12)) * np.sqrt(n), years_pos=(y[..., 2] > y[..., 3]).sum(1))


def freeze(d, files):
    """Round 1 selection rule, 3 of 4 years, at most 3 cells with different filter sets."""
    plateau = (d.mean_R > 0).groupby([d.pattern, d.tf]).transform("mean")
    left = d[(d.mean_R > 0) & (d.years_pos >= 3) & (d.pf >= 1.10) & (plateau >= 0.5)]
    chosen = []
    while len(left) and len(chosen) < 3:
        near = left[left.win >= left.win.max() - 0.02]
        for p in near.pattern.unique():
            register(p)
        full = pd.DataFrame([ev.summary(*ev.trades_of(files, c)) for c in near[ev.KEY].itertuples(index=False, name=None)], index=near.index)
        chosen.append(full.mae.idxmin())
        left = left[left.pattern != d.pattern[chosen[-1]]]
    return d.loc[chosen]


if __name__ == "__main__":
    a_, b_ = ev.read("train", (5, 15)), ev.read("valid", (5, 15))
    files = {tf: pd.concat([a_[tf], b_[tf]], ignore_index=True) for tf in a_}
    # row numbers restart in the second file
    for tf in files:
        files[tf]["row"] = files[tf].t_entry.rank(method="dense").astype(int)
    a, groups = tally(files, (2022, 2025))
    res = dict(cells_in_space=a.shape[0] * a.shape[1], **cscv(a))
    res["stands"] = bool(res["pbo"] < 0.20 and res["hidden_positive"] >= 0.80)
    d = table(a, groups)
    res["cells_with_mean_above_0"] = int((d.mean_R > 0).sum())
    (ev.OUT / "round2_pbo.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
    d.sort_values("t", ascending=False).head(200).to_csv(ev.OUT / "round2_top200.csv", index=False, float_format="%.5g")
    if res["stands"]:
        d.to_pickle(ev.SRC / "round2_grid.pkl")
        f = freeze(d, files)
        (ev.OUT / "frozen2.json").write_text(json.dumps(f[ev.KEY].values.tolist()))
        ev.show(f)
