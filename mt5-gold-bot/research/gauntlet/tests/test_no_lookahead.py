"""Changing the future must not change any past signal or any basket closed in the past."""
import numpy as np
import pytest

from gauntlet.market import Market
from gauntlet.spec import FAMILY_DEFAULTS, SEED_SWING_BASKET, build_signal, run
import copy


def synth(n=6000, seed=1):
    r = np.random.default_rng(seed)
    c = 1500 + np.cumsum(r.normal(0, 0.4, n))
    o = np.concatenate([[c[0]], c[:-1]])
    h = np.maximum(o, c) + r.exponential(0.2, n)
    l = np.minimum(o, c) - r.exponential(0.2, n)
    t = 1_500_000_000 + 60 * np.arange(n, dtype=float)
    return Market("SYN", t, o, h, l, c, np.full(n, 0.3), 100.0)


@pytest.mark.parametrize("family", list(FAMILY_DEFAULTS))
def test_signals_do_not_peek(family):
    spec = copy.deepcopy(SEED_SWING_BASKET)
    spec["family"], spec["params"] = family, dict(FAMILY_DEFAULTS[family])
    spec["filters"] = {"session": [0, 24], "trend_len": 200, "atr_regime": [0.5, 3.0],
                       "weekdays": [0, 1, 2, 3, 4, 5, 6]}
    m = synth()
    k = 4000
    s1 = build_signal(spec, m)
    r = np.random.default_rng(9)
    m2 = m.with_prices(m.o.copy(), m.h.copy(), m.l.copy(), m.c.copy())
    for a in (m2.o, m2.h, m2.l, m2.c):
        a[k:] += r.normal(0, 25, len(a) - k)
    m2.h[k:] = np.maximum.reduce([m2.o[k:], m2.h[k:], m2.l[k:], m2.c[k:]])
    m2.l[k:] = np.minimum.reduce([m2.o[k:], m2.h[k:], m2.l[k:], m2.c[k:]])
    s2 = build_signal(spec, m2)
    assert np.array_equal(s1[:k], s2[:k])
    acct = {"equity": 2000, "lot": 0.01}
    b1, _ = run(spec, m, acct)
    b2, _ = run(spec, m2, acct)
    closed1 = b1[b1[:, 1] < k - 1]
    closed2 = b2[b2[:, 1] < k - 1]
    assert np.allclose(closed1, closed2)
