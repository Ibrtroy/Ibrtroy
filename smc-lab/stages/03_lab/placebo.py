"""usage: placebo.py [RUNS]      The round 3 search again with a coin-flip side for every event and day.
Same entries, stops, costs and number of tries, but no information in the direction. Shows how good the best cell looks by luck alone."""
import json
import sys

import numpy as np

import engine
import evaluate as ev
import ideas

if __name__ == "__main__":
    m1 = engine.load(ev.SYMBOL, "2022-01-01", "2025-12-31")
    files, runs = {tf: ideas.events(m1, tf) for tf in (5, 15)}, []
    for seed in range(int(sys.argv[1]) if len(sys.argv) > 1 else 5):
        g, fake = np.random.default_rng(seed), {}
        for tf, x in files.items():
            key = x.event.astype(str) + "|" + m1.index[x.row].strftime("%Y%m%d")
            code = key.factorize()[0]
            fake[tf] = x.assign(s=x.s * g.choice([-1, 1], code.max() + 1)[code])
        res, d = ideas.judge_space(*ideas.tally(m1, fake, 2022))
        runs.append(dict(seed=seed, best_t=float(d.t.max()), cells_above_0=res["cells_with_mean_above_0"], pbo=res["pbo"], hidden_positive=res["hidden_positive"]))
        print(runs[-1], flush=True)
    (ev.OUT / "round3_placebo.json").write_text(json.dumps(runs, indent=1))
