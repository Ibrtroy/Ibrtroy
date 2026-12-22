"""The placebo study: the measured trade, the matching, the statistics, and the test of the test."""
import datetime as dt
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from gauntlet import smc_parts as sp
from gauntlet import smc_placebo as pb
from gauntlet.market import Market

UTC = dt.timezone.utc


def ts(s):
    return dt.datetime.fromisoformat(s).replace(tzinfo=UTC).timestamp()


def tape(nbars=60, spread=0.1):
    """M15 bars whose first minute spans 99.5-100.5 and whose other minutes sit at 100: ATR = 1."""
    n = nbars * 15
    t = ts("2015-03-02 00:00") + 60.0 * np.arange(n)
    o, c = np.full(n, 100.0), np.full(n, 100.0)
    h, l = o.copy(), o.copy()
    h[::15], l[::15] = 100.5, 99.5
    return Market("T", t, o, h, l, c, np.full(n, spread), 100.0)


def run_outcomes(m, scale=1.0, slip=0.02, target=1.0, hold=24):
    f = sp.frame(m, 15)
    return pb.outcomes(f, np.full(len(m), scale), slip, target, hold)


# ------------------------------------------------------------------ the measured trade

def test_time_exit_pays_the_spread_and_two_slips_on_both_sides():
    r = run_outcomes(tape())
    assert r[0, 20] == pytest.approx(-0.14) and r[1, 20] == pytest.approx(-0.14)
    assert np.isnan(r[:, 13]).all()                            # no ATR yet
    assert np.isnan(r[:, 35]).all() and not np.isnan(r[:, 34]).any()    # bar 35 has no 24 bars left


def test_costs_can_be_expressed_in_another_price_era():
    assert run_outcomes(tape(), scale=0.5)[0, 20] == pytest.approx(-0.07)


def test_target_and_stop():
    m = tape()
    m.h[21 * 15 + 40] = 101.2                                  # above the long target 101.12
    r = run_outcomes(m)
    assert r[0, 20] == pytest.approx(1.0)
    assert r[1, 20] == pytest.approx(-1.02)                    # ask 101.3 takes the short stop, one more slip


def test_the_stop_wins_when_both_fit_in_one_minute():
    m = tape()
    i = 21 * 15 + 40
    m.h[i], m.l[i] = 101.2, 98.5
    r = run_outcomes(m)
    assert r[0, 20] == pytest.approx(-1.02) and r[1, 20] == pytest.approx(-1.02)


def test_a_gap_through_the_stop_fills_at_the_open():
    m = tape()
    i = 22 * 15
    for a in (m.o, m.h, m.l, m.c):
        a[i:] -= 3
    # entry 100.12, open 97: minus one more slip
    assert run_outcomes(m)[0, 20] == pytest.approx(97 - 0.02 - 100.12)


def test_a_farther_target_is_a_separate_measure():
    m = tape()
    m.h[21 * 15 + 40] = 101.5
    assert run_outcomes(m, target=2.0)[0, 20] == pytest.approx(-0.14)
    m.h[21 * 15 + 41] = 102.2
    assert run_outcomes(m, target=2.0)[0, 20] == pytest.approx(2.0)


def test_exit_minute_of_the_measured_trade():
    m = tape()
    f = sp.frame(m, 15)
    k, side = np.array([20, 20]), np.array([1, -1])
    assert pb.exit_minutes(f, np.ones(len(m)), 0.02, k, side).tolist() == [45 * 15, 45 * 15]      # 24 bars later
    m.h[21 * 15 + 40] = 101.2                                  # the long target and the short stop
    assert pb.exit_minutes(f, np.ones(len(m)), 0.02, k, side).tolist() == [21 * 15 + 40, 21 * 15 + 40]


def test_nights_are_new_york_closes_passed():
    ny = lambda s: dt.datetime.fromisoformat(s).replace(tzinfo=ZoneInfo("America/New_York")).timestamp()
    rows = [("2015-03-02 16:59", "2015-03-02 17:01", 1), ("2015-03-02 17:01", "2015-03-03 16:59", 0),
            ("2015-03-04 10:00", "2015-03-06 10:00", 2), ("2015-03-06 10:00", "2015-03-09 10:00", 3)]
    a, b, n = zip(*rows)
    assert pb.nights(np.array([ny(x) for x in a]), np.array([ny(x) for x in b])).tolist() == list(n)


# ------------------------------------------------------------------ which bars may be used

def test_usable_bars_stay_inside_the_window_and_outside_the_stress_dates():
    f = sp.frame(pb.random_market(60, seed=1), 60)
    a, b = f.t[200], f.t[900]
    gap = (f.t[500], f.t[520])
    ok = pb.usable(f, a, b, [gap], hold=24)
    k = np.flatnonzero(ok)
    entry, exit_ = f.t[k + 1], f.t[k + 25]
    assert entry.min() >= a and exit_.max() < b
    assert not ((entry < gap[1]) & (exit_ >= gap[0])).any()
    assert not ok[500 - 25:519].any() and ok[500 - 26] and ok[519]


# ------------------------------------------------------------------ matching

@pytest.fixture(scope="module")
def world():
    f = sp.frame(pb.random_market(400, seed=5), 60)
    ok = pb.usable(f, f.t[300], f.t[-1], [], hold=24)
    return f, ok, sp.events(f)


def test_candle_placebos_share_year_hour_and_shape(world):
    f, ok, ev = world
    e = ev["sweep_swing"]
    sel = ok[e.k]
    k, side = e.k[sel], e.side[sel]
    p = pb.match_candles(f, ok, k, side, hold=24, q=20)
    cell, X = pb.cells(f), pb.shape(f, ok)
    assert p.shape == (len(k), 20) and (p >= 0).mean() > 0.95
    banned = set(k.tolist())
    for i in range(0, len(k), 7):
        got = p[i][p[i] >= 0]
        assert len(set(got.tolist())) == len(got)
        assert (cell[got] == cell[k[i]]).all() and ok[got].all()
        assert (np.abs(got - k[i]) > 24).all() and not banned & set(got.tolist())
        # brute force: the twenty nearest candles of the pool
        bar = np.arange(len(f))
        pool = np.flatnonzero(ok & (cell == cell[k[i]]) & ~np.isin(bar, k) & (np.abs(bar - k[i]) > 24))
        d = ((X[pool] - X[k[i]]) ** 2).sum(1)
        want = np.sort(d)[:20]
        assert np.allclose(np.sort(((X[got] - X[k[i]]) ** 2).sum(1)), want[:len(got)])


def test_zone_placebos_copy_height_and_distance_but_not_the_event(world):
    f, ok, ev = world
    e = ev["fvg_touch"]
    sel = ok[e.k] & ok[e.kc]
    e = sp.Events(*(getattr(e, c)[sel] for c in ("k", "side", "kc", "top", "bot")))
    made = sp.zones(f, "fvg_touch")["kc"]
    kc, kt = pb.match_zones(f, ok, e, made, hold=24, q=20, seed=1, max_age=100)
    cell = pb.cells(f)
    assert kc.shape == (len(e.k), 20) and (kc >= 0).mean() > 0.9
    for i in range(0, len(e.k), 11):
        a = kc[i][kc[i] >= 0]
        b = kt[i][kt[i] >= 0]
        assert len(a) == len(b) and (cell[a] == cell[e.kc[i]]).all() and not np.isin(a, made).any()
        assert ok[b].all() and (np.abs(b - e.k[i]) > 24).all()
        height = (e.top[i] - e.bot[i]) / f.atr[e.kc[i]] * f.atr[a]
        if e.side[i] > 0:
            top = f.c[a] - (f.c[e.kc[i]] - e.top[i]) / f.atr[e.kc[i]] * f.atr[a]
            bot = top - height
        else:
            bot = f.c[a] + (e.bot[i] - f.c[e.kc[i]]) / f.atr[e.kc[i]] * f.atr[a]
            top = bot + height
        again = sp.first_touch(f.h, f.l, f.c, a, np.full(len(a), e.side[i]), top, bot, 100)
        assert np.array_equal(again, b)


# ------------------------------------------------------------------ statistics

def test_holm():
    p = {"a": 0.01, "b": 0.04, "c": 0.03, "d": 0.005}
    h = pb.holm(p)
    assert h == pytest.approx({"d": 0.02, "a": 0.03, "c": 0.06, "b": 0.06})


def test_week_bootstrap_sees_clusters():
    r = np.random.default_rng(0)
    week = np.repeat(np.arange(200), 10)
    iid = r.normal(0, 1, 2000)
    lumped = np.repeat(r.normal(0, 1, 200), 10)               # ten copies of the same week
    one = np.ones(2000)
    a = pb.week_boot(iid, one, week, draws=4000, seed=1)
    b = pb.week_boot(lumped, one, week, draws=4000, seed=1)
    assert b.std() > 2.5 * a.std()
    assert a.std() == pytest.approx(1 / np.sqrt(2000), rel=0.15)


def test_week_bootstrap_of_a_difference_between_two_groups():
    r = np.random.default_rng(0)
    week = np.repeat(np.arange(300), 10)
    flag = (r.random(3000) < 0.4).astype(float)
    v = r.normal(0, 1, 3000) + 0.3 * flag
    b = pb.week_boot(v, flag, week, draws=4000, seed=1)
    assert b.mean() == pytest.approx(v[flag == 1].mean() - v[flag == 0].mean(), abs=0.01)
    assert (b <= 0).mean() < 0.001


# ------------------------------------------------------------------ the test of the test

def test_a_random_market_shows_no_edge():
    res = pb.study(pb.random_market(500, seed=11), draws=4000, seed=1)
    assert len(res) == 18
    assert not any(v["passed"] for v in res.values())
    assert all(v["mean_net"] < 0.05 for v in res.values())


def test_a_planted_edge_is_found_and_named():
    res = pb.study(pb.random_market(500, seed=11, push=0.10), draws=4000, seed=1)
    hit = res["sweep_swing@M15"]
    assert hit["passed"] and hit["p_holm"] < 0.01 and hit["diff"] > 0.15
    best = max((k for k in res if k.split("@")[0] in sp.TRIGGERS), key=lambda k: res[k]["z"])
    assert best == "sweep_swing@M15"


# ------------------------------------------------------------------ H4, and the correction over everything tried

@pytest.fixture(scope="module")
def long_walk():
    return pb.random_market(1500, seed=3)


def test_h4_study_has_its_own_names_and_only_the_asked_filters(long_walk):
    res = pb.study(long_walk, tfs=(240,), filters=("trend", "discount"), draws=2000, seed=1)
    assert set(res) == {f"{n}@H4" for n in (*sp.TRIGGERS, "trend", "discount")}
    assert not any(v["passed"] for v in res.values())          # no edge in a random walk
    for name in sp.TRIGGERS:
        r = res[f"{name}@H4"]
        assert r["n"] > 20 and 0 < r["nights"] < 6
        assert (r["swap_to_zero_usd"] is None) == (r["mean_net_usd"] <= 0)


def test_earlier_tests_stay_in_the_correction():
    m = pb.random_market(500, seed=11, push=0.10)
    kw = dict(tfs=(15,), filters=("trend",), draws=1000, seed=1)
    prior = {f"old{i}": 0.5 for i in range(17)} | {"old17": 1e-6}
    alone, res = pb.study(m, **kw), pb.study(m, prior=prior, **kw)
    assert set(res) == set(alone) == {f"{n}@M15" for n in (*sp.TRIGGERS, "trend")}
    both = pb.holm({**prior, **{k: v["p"] for k, v in alone.items()}})
    assert {k: v["p_holm"] for k, v in res.items()} == {k: both[k] for k in res}
    assert res["sweep_swing@M15"]["p_holm"] > alone["sweep_swing@M15"]["p_holm"]


def test_the_composite_keeps_its_timeframe_and_counts_every_test_spent():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runs" / "smc_parts"))
    import run_parts as rp
    row = lambda p, d, ok: {"p": p, "diff": d, "passed": ok}
    res = {"fvg_touch@H4": row(1e-4, 0.05, True), "bos@H4": row(1e-4, 0.09, True), "choch@H4": row(1e-5, 0.2, False),
           "trend@H4": row(1e-3, 0.04, True), "discount@H4": row(0.4, 0.01, False)}
    x = rp.x_spec(res, extra_trials=26)
    assert x["trigger"] == "bos" and x["tf"] == 240 and x["filters"] == ["trend"] and x["extra_trials"] == 26
    assert rp.x_spec({k.replace("H4", "H1"): v for k, v in res.items()})["tf"] == 60
    assert rp.x_spec({k.replace("H4", "M15"): v for k, v in res.items()})["tf"] == 15
    assert rp.x_spec({k: {**v, "passed": k.startswith("trend")} for k, v in res.items()}) is None
