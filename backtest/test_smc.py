import numpy as np
import pandas as pd

from smc import Params, detect, simulate, htf_bias


def _bars(rows, start="2026-01-05 08:00"):
    idx = pd.date_range(start, periods=len(rows), freq="15min", tz="UTC")
    return pd.DataFrame(rows, columns=["Open", "High", "Low", "Close"], index=idx).assign(Volume=0.0)


def _random_walk(n=6000, seed=7):
    rng = np.random.default_rng(seed)
    c = 100 + np.cumsum(rng.normal(0, 0.15, n))
    o = np.concatenate([[100], c[:-1]])
    h = np.maximum(o, c) + rng.random(n) * 0.1
    l = np.minimum(o, c) - rng.random(n) * 0.1
    idx = pd.date_range("2025-01-01", periods=n, freq="15min", tz="UTC")
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": 0.0}, index=idx)


def test_no_lookahead_setups():
    """Setups found up to bar k must not change when future bars are added."""
    df = _random_walk()
    p = Params(killzones=())
    full = detect(df, p).setups
    assert len(full) > 20
    for k in (2000, 3500, 5000):
        part = detect(df.iloc[:k], p).setups
        a = full[full["i"] < k - 1].reset_index(drop=True)[["i", "side", "entry", "sl", "tp"]]
        b = part[part["i"] < k - 1].reset_index(drop=True)[["i", "side", "entry", "sl", "tp"]]
        pd.testing.assert_frame_equal(a, b)


def test_htf_bias_uses_closed_candles_only():
    df = _random_walk(3000)
    full = htf_bias(df, "1h", 3)
    part = htf_bias(df.iloc[:1500], "1h", 3)
    assert (full[:1500] == part).all()


def test_stop_wins_same_bar_ambiguity():
    df = _bars([[10, 10, 10, 10]] * 3 + [[10, 13, 8, 10]] + [[10, 10, 10, 10]] * 2)
    setups = pd.DataFrame([{"i": 2, "side": 1, "entry": 10.0, "sl": 9.0, "tp": 12.0,
                            "risk": 1.0, "risk_atr": 1.0, "expires": 10}])
    # filled on bar 3, which also hits the stop and the target: must be a loss
    t = simulate(df, setups, Params(), cost=0.0)
    assert len(t) == 1 and t.iloc[0]["r_gross"] == -1.0


def test_target_before_fill_cancels_order():
    df = _bars([[10, 10, 10, 10], [10, 10, 10, 10], [11, 12.5, 11, 12], [9, 12, 9, 9], [9, 9, 9, 9]])
    setups = pd.DataFrame([{"i": 1, "side": 1, "entry": 10.0, "sl": 9.0, "tp": 12.0,
                            "risk": 1.0, "risk_atr": 1.0, "expires": 10}])
    t = simulate(df, setups, Params(), cost=0.0)
    assert len(t) == 0


def test_cost_reduces_r():
    df = _bars([[10, 10, 10, 10]] * 2 + [[10, 10.2, 9.9, 10]] + [[10, 12.5, 10, 12]])
    setups = pd.DataFrame([{"i": 1, "side": 1, "entry": 10.0, "sl": 9.0, "tp": 12.0,
                            "risk": 1.0, "risk_atr": 1.0, "expires": 10}])
    t = simulate(df, setups, Params(), cost=0.1)
    assert abs(t.iloc[0]["r_gross"] - 2.0) < 1e-12
    assert abs(t.iloc[0]["r_net"] - 1.9) < 1e-12
