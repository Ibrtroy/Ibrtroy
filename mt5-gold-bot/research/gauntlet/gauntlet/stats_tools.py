"""Deflated Sharpe Ratio (Bailey & Lopez de Prado, 2014) and helpers."""
from __future__ import annotations

import math

import numpy as np
from scipy import stats as st

EULER = 0.5772156649


def psr(sr: float, t: int, skew: float, kurt: float, sr0: float = 0.0) -> float:
    """Probabilistic Sharpe Ratio. kurt is the raw (non-excess) kurtosis."""
    if t < 3:
        return 0.0
    denom = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr
    if denom <= 0:
        return 0.0
    return float(st.norm.cdf((sr - sr0) * math.sqrt(t - 1) / math.sqrt(denom)))


def expected_max_sr(n_trials: int, var_sr: float) -> float:
    """SR0: expected maximum Sharpe among n_trials unskilled strategies."""
    if n_trials <= 1:
        return 0.0
    z1 = st.norm.ppf(1.0 - 1.0 / n_trials)
    z2 = st.norm.ppf(1.0 - 1.0 / (n_trials * math.e))
    return float(math.sqrt(max(var_sr, 0.0)) * ((1 - EULER) * z1 + EULER * z2))


def dsr(returns: np.ndarray, n_trials: int, var_sr: float | None = None) -> dict:
    r = np.asarray(returns, float)
    t = len(r)
    if t < 3 or r.std(ddof=1) == 0:
        return {"dsr": 0.0, "sr": 0.0, "sr0": 0.0, "t": t, "n_trials": n_trials}
    sr = float(r.mean() / r.std(ddof=1))
    skew = float(st.skew(r))
    kurt = float(st.kurtosis(r, fisher=False))
    v = var_sr if var_sr is not None and var_sr > 0 else 1.0 / t
    sr0 = expected_max_sr(n_trials, v)
    return {"dsr": psr(sr, t, skew, kurt, sr0), "sr": sr, "sr0": sr0, "t": t,
            "n_trials": n_trials, "var_sr": v, "skew": skew, "kurt": kurt}
