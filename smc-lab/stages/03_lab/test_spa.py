import numpy as np
import pandas as pd

import spa


def frame(best):
    g = np.random.default_rng(5)
    d = pd.DataFrame(g.normal(0, 1, (500, 60)), index=pd.bdate_range("2022-01-03", periods=500)).add_prefix("c")
    d["c7"] += best
    return d


def test_noise_is_not_called_skill():
    r = spa.test(frame(0.0), reps=300)
    assert r["p_consistent"] > 0.05 and not r["better_than_zero"]


def test_real_skill_is_found():
    r = spa.test(frame(0.35), reps=300)
    assert r["p_consistent"] < 0.05 and r["better_than_zero"] == ["c7"]
