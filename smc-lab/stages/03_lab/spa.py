"""usage: spa.py      Hansen SPA and StepM on the daily net R of every train cell against zero. Reads the train files only.
Answers one question: is the best cell better than luck after this many tries?"""
import json
import warnings

import numpy as np
import pandas as pd
from arch.bootstrap import SPA, StepM

import evaluate as ev


def daily(files):
    """Days x cells: net R earned per New York weekday, 0 on days without a trade."""
    cols = {}
    for cell in ev.cells():
        x, s, g = ev.trades_of(files, cell)
        ny = pd.DatetimeIndex(x.t_entry).tz_localize("UTC").tz_convert(ev.engine.NY).tz_localize(None).normalize()
        cols["|".join(map(str, cell))] = x[f"R_{s}_{g}"].groupby(ny).sum()
    d = pd.DataFrame(cols)
    return d.reindex(pd.bdate_range(d.index.min(), d.index.max()).union(d.index)).fillna(0.0)


def test(d, reps=1000, block=10, seed=1):
    d = d.loc[:, d.std() > 0]
    zero, loss = np.zeros(len(d)), -d
    spa = SPA(zero, loss, block_size=block, reps=reps, seed=seed)
    spa.compute()
    step = StepM(zero, loss, size=0.05, block_size=block, reps=reps, seed=seed)
    step.compute()
    return dict(cells=d.shape[1], days=len(d), p_consistent=float(spa.pvalues["consistent"]), p_upper=float(spa.pvalues["upper"]),
                better_than_zero=list(map(str, step.superior_models)))


if __name__ == "__main__":
    warnings.filterwarnings("ignore")
    res = test(daily(ev.read("train")))
    (ev.OUT / "spa.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
