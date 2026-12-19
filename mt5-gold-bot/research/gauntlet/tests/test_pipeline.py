"""DSR reference values, holdout lock, doctor information barrier, end-to-end gauntlet."""
import inspect
import math
import random

import numpy as np
import pytest
from scipy import stats as st

from gauntlet import doctor
from gauntlet.evolve import evolve
from gauntlet.gates import ORDER, Gauntlet
from gauntlet.ledger import Ledger
from gauntlet.market import Market, resample
from gauntlet.spec import SEED_SWING_BASKET
from gauntlet.stats_tools import dsr, expected_max_sr, psr


def synth(n, seed, start=1_500_000_000, drift=0.0):
    r = np.random.default_rng(seed)
    c = 1500 + np.cumsum(r.normal(drift, 0.4, n))
    o = np.concatenate([[c[0]], c[:-1]])
    h = np.maximum(o, c) + r.exponential(0.2, n)
    l = np.minimum(o, c) - r.exponential(0.2, n)
    t = start + 60 * np.arange(n, dtype=float)
    return Market("SYN", t, o, h, l, c, np.full(n, 0.3), 100.0)


class FakeZones:
    def __init__(self, tf=1):
        self.tf = tf
        r = lambda m: resample(m, tf)
        self.z1 = r(synth(60_000, 1))
        self.z2 = r(synth(30_000, 2, start=1_600_000_000))
        self.z3 = {"chop": r(synth(5000, 3))}
        self.z4 = {"XAG": r(synth(5000, 4))}
        self.gold = self.z1

    def at(self, tf):
        return self if tf == self.tf else FakeZones(tf)

    def z5(self, n=2):
        return {"boot_0": resample(synth(5000, 5), self.tf), "vol_x2": resample(synth(5000, 6), self.tf)}

    def recent_volatility(self):
        return 0.5


ACCT = {"name": "t", "equity": 2000, "lot": 0.01, "slip": 0.05, "dd_cap": 0.2}


def test_psr_matches_hand_value():
    z = 0.1 * math.sqrt(99) / math.sqrt(1 + (3 - 1) / 4 * 0.01)
    assert psr(0.1, 100, 0.0, 3.0) == pytest.approx(st.norm.cdf(z))


def test_expected_max_sharpe_grows_with_trials():
    assert expected_max_sr(1, 0.01) == 0.0
    assert expected_max_sr(10, 0.01) < expected_max_sr(100, 0.01) < expected_max_sr(1000, 0.01)


def test_dsr_falls_as_trials_rise():
    r = np.random.default_rng(0).normal(0.05, 1, 500)
    assert dsr(r, 1)["dsr"] > dsr(r, 50, 0.01)["dsr"] > dsr(r, 5000, 0.01)["dsr"]


def test_holdout_used_once(tmp_path):
    led = Ledger(tmp_path / "l.db")
    led.record_exam("abc", "fp", {"pf": 1})
    assert led.exam_used("abc")
    with pytest.raises(PermissionError):
        led.record_exam("abc", "fp", {"pf": 1})


def test_doctor_never_sees_numbers_outside_z1():
    class R:
        def __init__(self, g, p, m):
            self.gate, self.passed, self.metrics, self.symptoms = g, p, m, [] if p else ["oos_decay"]
    res = [R("G1", True, {"pf": 1.3}), R("G7", False, {"pf_z2": 0.8, "net_z2": -500})]
    b = doctor.blind(res)
    assert b[0]["metrics"] == {"pf": 1.3}
    assert b[1]["metrics"] == {}
    params = inspect.signature(doctor.propose).parameters
    assert "zones" not in params and "z2" not in params


def test_gauntlet_end_to_end_fail_closed(tmp_path):
    led = Ledger(tmp_path / "l.db")
    tid = led.new_trial(SEED_SWING_BASKET, "h", None, 0, "t")
    rep = Gauntlet(FakeZones(), ACCT, led, tid).run(SEED_SWING_BASKET)
    names = [r.gate for r in rep.results]
    assert names == ORDER[:len(names)]
    assert all(r.passed for r in rep.results[:-1])
    if rep.verdict != "PASS":
        assert not rep.results[-1].passed
    assert rep.verdict in {"PASS", "CONDITIONAL", "REJECT"}
    # random-walk data has no edge: it must not pass
    assert rep.verdict == "REJECT"
    assert len(led.gate_rows(tid)) == len(names)


def test_evolve_records_every_trial(tmp_path):
    led = Ledger(tmp_path / "l.db")
    top = evolve(FakeZones(), ACCT, led, budget=8, children=2, seed=1, log=lambda *_: None)
    assert led.n_trials() == 8
    assert top and all(m.verdict == "REJECT" for m in top)
