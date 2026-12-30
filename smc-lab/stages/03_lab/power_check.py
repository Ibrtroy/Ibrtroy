"""usage: power_check.py SHARE      Would the lab notice a real edge?
Turns a random SHARE of the lost trades of the lesson "sweep, shift, order block" into target hits, on every entry and both timeframes, then runs
the round 1 selection and the round 2 gate again. Changes no rule and opens nothing. Appends one line to output/power_check.jsonl."""
import json
import sys

import numpy as np
import pandas as pd

import evaluate as ev
import search as se

WIN = {"1R": 1.0, "2R": 2.0, "3R": 3.0, "LIQ": 1.0}  # shortcut: a planted liquidity target pays 1R, the least the spec allows


def plant(x, share, seed=1):
    x = x.copy()
    mine = ((x.kind == "OB") & (x.btype == "MSS") & (x.sweep > 0)).to_numpy()
    lucky = mine & (np.random.default_rng(seed).random(int(x.zid.max()) + 1)[x.zid.to_numpy()] < share)  # one draw per zone
    for col in [c for c in x if c.startswith("R_") and c.split("_")[2] in WIN]:
        r = x[col].to_numpy(copy=True)
        r[lucky & (r <= 0)] = WIN[col.split("_")[2]]
        x[col] = r
    return x


if __name__ == "__main__":
    share = float(sys.argv[1])
    train = {tf: plant(x, share) for tf, x in ev.read("train").items()}
    g = ev.grid(train)
    found = ev.candidates(g)
    late = ev.read("valid", (5, 15))
    both = {tf: pd.concat([train[tf], plant(late[tf], share, 2)], ignore_index=True) for tf in late}
    for x in both.values():
        x["row"] = x.t_entry.rank(method="dense").astype(int)
    a, _ = se.tally(both, (2022, 2025))
    r = se.cscv(a)
    p02 = g[(g.pattern == "P02") & (g.n >= 200)]
    line = dict(share=share, p02_median_win=float(p02.win.median()), p02_median_R=float(p02.mean_R.median()), p02_best_R=float(p02.mean_R.max()),
                round1_candidates=len(found), round1_from_p02=int((found.pattern == "P02").sum()), round2_pbo=r["pbo"], round2_hidden_positive=r["hidden_positive"],
                round2_stands=bool(r["pbo"] < 0.20 and r["hidden_positive"] >= 0.80))
    print(json.dumps(line))
    with open(ev.OUT / "power_check.jsonl", "a") as f:
        f.write(json.dumps(line) + "\n")
