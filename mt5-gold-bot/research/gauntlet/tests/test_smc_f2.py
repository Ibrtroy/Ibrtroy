"""F2, the continuation model of the video LBTkeUG_Dyo: with the M15 side, the nearest M5 swing is taken
inside a session, M1 closes back beyond the last swing before the new extreme, a limit order waits at the
edge of the M5 candle that made the extreme, the stop lies behind it, the target is five times the risk.

Hand-drawn minutes first, with every number worked out on paper; then each rule that must stop the trade;
then a whole day; then simulated markets."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

import ref_smc_f2 as ref
from audit_smc_f2 import audit
from gauntlet import smc_exec as se
from gauntlet import smc_f2 as f2
from gauntlet import smc_placebo as pb
from test_smc_full import ACCT, free, path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runs" / "smc_f2"))
import run_f2  # noqa: E402


# ------------------------------------------------------------------ minute by minute, five minutes per M5 candle

def flat(h, l):
    """Five quiet minutes that make one M5 candle with this high and low."""
    x = (h + l) / 2
    return [(h, l, x)] + [(x + 0.1, x - 0.1, x)] * 4


# M5 candle 1 has the low 100, candle 3 the high 106 that makes it valid. Minute 26 takes 100, minute 27 is the last
# high (100.9) before the low 98.5 of minute 28, minute 31 closes over it at 101.1. Candle 5 spans 98.5 to 101.
DAY = [x for hl in ((105, 102), (103, 100), (104, 101), (106, 102), (105, 101.5)) for x in flat(*hl)] + [
    (101, 100.3, 100.5), (100.6, 99.5, 99.7), (100.9, 99.6, 100.7), (100.7, 98.5, 98.8), (99.5, 98.6, 99.4),
    (100.4, 99.2, 100.3), (101.2, 100.2, 101.1), (102, 101.05, 101.9), (102, 100.9, 101.5), (103, 101.4, 102.9)]


def change(at, bar):
    return DAY[:at] + [bar] + DAY[at + 1:]


def walk(bars, **over):
    h, l, c = (np.array(x, float) for x in zip(*bars))
    n, k = len(h), -(-len(h) // 5)
    first = 5 * np.arange(k)
    d = dict(h=h, l=l, c=c, h5=np.maximum.reduceat(h, first), l5=np.minimum.reduceat(l, first),
             last5=np.minimum(first + 4, n - 1), day5=np.zeros(k, np.int64), atr5=np.full(k, 1.0), side=np.ones(n, np.int64),
             session=np.zeros(n, np.int64), fill_cost=np.zeros(n), exit_cost=np.zeros(n), w5=1, w1=1, buffer=0.1, rr=5.0, slip=0.0)
    for key, v in over.items():
        if isinstance(v, dict):                                       # {index: value}
            for i, x in v.items():
                d[key][i] = x
        else:
            d[key] = v
    out, seen = f2.sweeps(**d)
    return [dict(zip(f2.FIELDS, x)) for x in out], dict(zip(f2.STAGES, seen))


def test_the_order_waits_at_the_edge_of_the_candle_that_made_the_low():
    got, seen = walk(DAY)
    assert len(got) == 1
    t = got[0]
    assert (t["level"], t["level_bar"], t["sweep"], t["low"], t["break"], t["order"], t["fill"]) == (100, 1, 26, 28, 31, 31, 33)
    assert (t["swing"], t["limit"], t["stop"]) == (100.9, 101, pytest.approx(98.4)) and t["target"] == pytest.approx(101 + 5 * 2.6)
    assert seen == {s: 1 for s in f2.STAGES}


@pytest.mark.parametrize("bars,over,last", [
    (change(20, (107, 101.5, 103)), {}, None),
    (DAY, dict(day5={5: 1, 6: 1}), None),
    (DAY, dict(session={26: -1}), None),
    (DAY, dict(session={i: 1 for i in range(27, 35)}), "swept"),
    (change(31, (101.2, 100.2, 100.85))[:32], {}, "swept"),
    (DAY, dict(side={i: -1 for i in range(31, 35)}), "broke"),
    (DAY, dict(session={32: -1, 33: -1, 34: -1}), "ordered"),
    (DAY, dict(slip=0.11), "ordered"), (DAY, dict(fill_cost=np.full(35, 0.11)), "ordered"),
    (DAY, dict(rr=0.3), "ordered")],
    ids=["the low is not valid yet", "a low of yesterday", "taken outside a session", "the session ends first",
         "a wick is no break", "M15 points down", "the order dies with the session", "touched, not traded through",
         "ask not through", "the target trades first"])
def test_each_rule_can_stop_the_trade(bars, over, last):
    got, seen = walk(bars, **over)
    assert got == []
    reached = [s for s in f2.STAGES if seen[s]]
    assert (reached[-1] if reached else None) == last


def test_a_break_inside_the_candle_waits_for_a_close_outside():
    t = walk(change(31, (101.2, 100.2, 100.95)))[0][0]
    assert (t["break"], t["order"], t["fill"]) == (31, 32, 33)


def test_the_atr_includes_the_candle_that_closes_with_the_order():
    inside = [(101, 100.2, 100.8), (100.95, 100.6, 100.9), (100.9, 100.7, 100.8), (101.6, 100.7, 101.5), (102, 100.9, 101.4)]
    t = walk(DAY[:31] + inside, atr5={6: 2.0})[0][0]
    assert (t["order"], t["fill"]) == (34, 35) and t["stop"] == pytest.approx(98.5 - 0.2)


def test_the_candle_must_be_closed_before_its_edge_is_known():
    b = DAY[:25] + [(101, 100.3, 100.5), (101.4, 100.2, 100.4), (101.2, 98, 98.4), (101.9, 98.3, 101.8), (102, 101.7, 101.95),
                    (102.5, 101.9, 102.4), (102.6, 101.95, 102.3), (103, 102.1, 102.9)]
    t = walk(b)[0][0]                                                  # minute 29 closes over the 101.9 seen so far, not over 102
    assert (t["low"], t["break"], t["order"], t["limit"], t["fill"]) == (27, 28, 30, 102, 31)


def test_a_lower_low_starts_the_search_again():
    b = DAY[:32] + [(101.3, 101.01, 101.2), (101.1, 98.2, 98.3), (98.9, 98.25, 98.8), (99.5, 98.7, 99.4), (100.8, 99.3, 100.7),
                    (101.6, 100.6, 101.5), (101.6, 100.9, 101)]
    got, seen = walk(b, fill_cost={i: 3.0 for i in range(35)})         # the spread is too wide for the first order
    t = got[0]
    assert (t["low"], t["swing"], t["break"], t["limit"], t["stop"], t["fill"]) == (33, 101.3, 37, 101.3, pytest.approx(98.1), 38)
    assert len(got) == 1 and seen["swept"] == 1


def test_a_second_level_is_a_new_sweep_and_one_sweep_gives_one_trade():
    got, _ = walk(DAY + [tuple(v + 3 for v in x) for x in DAY])
    assert [(t["sweep"], t["limit"], t["fill"]) for t in got] == [(26, 101, 33), (61, 104, 68)]
    again = [(101.5, 99.2, 99.5), (100, 99, 99.3), (102, 99.2, 101.9), (102, 101.5, 101.8), (102, 100.5, 101), (101.2, 100, 100.4)]
    got, seen = walk(DAY + again)
    assert len(got) == 1 and seen["swept"] == 1


# ------------------------------------------------------------------ a whole day, drawn by hand

# M15 breaks its high 1322 on Monday and never closes under its low 1326 again: the side is up. Tuesday from 02:00
# New York (minute 1860): M5 low 1338, M5 high 1342, the low goes, M1 high 1338.6, low 1335, then up, back and away.
STORY = {0: 1300, 400: 1322, 500: 1316, 900: 1334, 1000: 1326, 1600: 1350, 1872: 1338, 1887: 1342, 1907: 1337, 1911: 1338.6,
         1917: 1335, 1935: 1345, 1965: 1336, 2300: 1380}


def drawn(points, flip=False):
    """Straight lines with a wick of 0.1 at every turn, so that each turn is one candle."""
    m, x = path(points), sorted(points)
    h, l = m.h.copy(), m.l.copy()
    for a, b, c in zip(x, x[1:], x[2:]):
        if points[b] > max(points[a], points[c]):
            h[b] += 0.1
        elif points[b] < min(points[a], points[c]):
            l[b] -= 0.1
    return m.with_prices(2700 - m.o, 2700 - l, 2700 - h, 2700 - m.c) if flip else m.with_prices(m.o, h, l, m.c)


def trades(points, flip=False, **over):
    return se.run_event(f2.make_f2(**over), drawn(points, flip), ACCT)


def test_one_buy_of_a_whole_day_and_the_same_day_upside_down():
    m = drawn(STORY)
    rows, _, ex = trades(STORY)
    assert len(rows) == 1 and rows[0, 2] == 1 and rows[0, 0] == 1963
    edge = 1335 + 3 * 10 / 18                                          # minute 1920, the end of the M5 candle of the low
    b = m.slice(slice(0, 1920))
    hi, lo, cl = b.h.reshape(-1, 5).max(1), b.l.reshape(-1, 5).min(1), b.c[4::5]
    tr = np.maximum(hi[1:], cl[:-1]) - np.minimum(lo[1:], cl[:-1])
    stop = 1334.9 - 0.1 * tr[-14:].mean()
    assert rows[0, 8] == pytest.approx(edge) and ex["sl"][0] == pytest.approx(stop)
    assert ex["tp"][0] == pytest.approx(edge + 5 * (edge - stop)) and ex["r"][0] == pytest.approx(5)
    d, at = ex["detail"], lambda k: int(np.searchsorted(m.t, ex["detail"][k][0]))
    assert (at("sweep"), at("low"), at("break"), at("order")) == (1903, 1917, 1923, 1923)
    assert d["level"][0] == pytest.approx(1337.9) and d["swing"][0] == pytest.approx(1338.7)
    down, _, e2 = trades(STORY, flip=True)
    assert len(down) == 1 and down[0, 2] == -1 and down[0, 8] == pytest.approx(2700 - edge)
    assert e2["sl"][0] == pytest.approx(2700 - stop) and e2["detail"]["level"][0] == pytest.approx(2700 - 1337.9)


def test_the_day_gives_nothing_when_m15_has_turned_or_outside_the_hours():
    assert len(trades({**STORY, 900: 1344, 1000: 1337.5})[0]) == 0     # M15 closes under its low 1337.4 on the way down
    later = {k + (200 if k >= 1872 else 0): v for k, v in STORY.items()}
    assert len(trades(later)[0]) == 0                                  # from 05:20 New York on


# ------------------------------------------------------------------ simulated markets

@pytest.fixture(scope="module")
def sim():
    return pb.random_market(400, seed=21)


def test_the_future_never_changes_a_past_trade(sim):
    s = f2.make_f2()
    rows, _, _ = se.run_event(s, sim, ACCT)
    assert len(rows) > 60
    for cut in (len(sim) // 3 + 7, 2 * len(sim) // 3 + 1):
        noise = np.cumsum(np.random.default_rng(cut).normal(0, 0.8, len(sim) - cut))
        o, h, l, c = (x.copy() for x in (sim.o, sim.h, sim.l, sim.c))
        for x in (o, h, l, c):
            x[cut:] += noise
        again, _, _ = se.run_event(s, sim.with_prices(o, h, l, c), ACCT)
        a, b = rows[:, 0] < cut, again[:, 0] < cut
        assert a.sum() > 15 and np.array_equal(rows[a][:, [0, 2, 8]], again[b][:, [0, 2, 8]])
        a, b = rows[:, 1] < cut, again[:, 1] < cut
        assert np.array_equal(rows[a], again[b])


def test_no_edge_without_one():
    acct = dict(ACCT, slip=0.0)
    r = np.concatenate([se.run_event(f2.make_f2(), free(pb.random_market(1000, seed=s)), acct)[2]["r"] for s in (31, 32, 33)])
    assert len(r) > 500 and abs(r.mean()) < 3 * r.std() / np.sqrt(len(r))


def test_the_gauntlet_knows_the_family(sim):
    s = f2.make_f2()
    g = se.EventGauntlet(None, ACCT)
    rows, _, ex = g._run(s, sim)
    assert ex["dist"] == pytest.approx(np.abs(rows[:, 8] - ex["sl"]))
    names = []
    for name, child in g.neighbours(s):
        assert sum(s["params"][k] != child["params"][k] for k in s["params"]) == 1, name
        assert min(child["params"][k] for k in ("n", "w5", "w1")) >= 1
        names.append(name)
    assert len(set(names)) == len(names) == 10
    b = g.baselines(s, sim, rows, ex, runs=20)
    assert set(b) == {"R0", "R1"} and all(np.isfinite(v).all() and (v > 0).all() for v in b.values())
    at = (tab := se.entry_table(s, sim))["j"][se.profile(s, rows, ex, tab)["bar"]]
    assert ((rows[:, 0] >= at) & (rows[:, 0] < at + 5)).all()
    late, _, _ = g._run(s, sim, delay=1)
    assert len(late) > 0.8 * len(rows)


VARIANTS = {"F2": {}, "no buffer": {"buffer": 0.0}, "wider swings": {"w5": 2, "w1": 2}, "2R in a day": {"rr": 2.0, "horizon": 120},
            "M15 swing 3": {"n": 3}}


@pytest.mark.parametrize("name", VARIANTS)
def test_a_robot_fed_one_minute_at_a_time_takes_the_same_trades_and_every_sentence_is_true(name, sim):
    """Two other readers of the same words. A tenth of the minutes is missing, as in real data."""
    s, rng = f2.make_f2(**VARIANTS[name]), np.random.default_rng(5)
    m = sim.slice(np.sort(rng.choice(200_000, 180_000, replace=False)))
    rows, _, ex = se.run_event(s, m, ACCT)
    assert len(list(se.pieces(m))) == 1 and len(rows) > 25
    bot = ref.Robot(s, ACCT["slip"])
    for x in zip(*(a.tolist() for a in (m.t, m.o, m.h, m.l, m.c, m.spr))):
        bot.minute(*x)
    slow = np.array([[t[k] for k in ("fill", "exit", "side", "limit", "stop", "target", "r")] for t in bot.finish()])
    fast = np.column_stack([rows[:, [0, 1, 2, 8]], ex["sl"], ex["tp"], ex["r"]])
    assert slow.shape == fast.shape and np.allclose(slow, fast, atol=1e-7)
    assert audit(m, s, rows, ex, ACCT["slip"]) == ({}, len(rows))


def test_the_auditor_sees_a_wrong_trade(sim):
    s, sim = f2.make_f2(), sim.slice(slice(0, 100_000))
    rows, _, ex = se.run_event(s, sim, ACCT)
    n, d = len(rows), ex["detail"]
    wrong = lambda rows=rows, **over: audit(sim, s, rows, {**ex, **over}, ACCT["slip"])[0]
    assert wrong() == {}
    assert wrong(sl=ex["sl"] - 0.01)["6 the stop is 0.1 ATR below the low"] == n
    assert wrong(tp=ex["tp"] + 0.01)["7 the target is five times the risk"] == n
    assert wrong(detail={**d, "level": d["level"] + 0.01})["2 the level is the nearest valid M5 low of the day"] == n
    assert wrong(detail={**d, "swing": d["swing"] + 0.01})["4 the last M1 high before the low"] == n
    late = rows.copy()
    late[:, 0] += 1
    assert wrong(late)["8 the fill is the first minute that trades through the limit"] > 0.9 * n


# ------------------------------------------------------------------ the registration

def test_the_code_runs_the_registered_numbers():
    doc = json.loads((ROOT / "specs" / "smc_f2_v1.json").read_text())
    assert doc["spec"] == f2.make_f2(extra_trials=32) and doc["account"]["slip"] == 0.05


@pytest.mark.parametrize("furthest,pf,n,want", [
    ("G1", 2.0, 149, ("NOT_PROVEN", False)), ("G1", 0.99, 5000, ("REJECTED", False)), ("G1", 1.01, 5000, ("NOT_PROVEN", True)),
    ("G6", 1.3, 5000, ("NOT_PROVEN", True)), ("G7", 1.3, 5000, ("REJECTED", False)), ("G12", 1.3, 5000, ("NOT_PROVEN", False)),
    ("EXAM", 1.3, 5000, ("SURVIVED", False))])
def test_the_verdict_follows_the_table(furthest, pf, n, want):
    assert run_f2.verdict(furthest, pf, n) == want


def test_a_cost_is_the_spread_and_one_slippage_over_the_risk(sim):
    rows, _, ex = se.run_event(f2.make_f2(), sim, ACCT)
    got = run_f2.costs(sim, rows, ex, ACCT["slip"])
    c = 0.12 / np.abs(rows[:, 8] - ex["sl"])
    assert got["mean_cost_r"] == pytest.approx(c.mean()) and got["winners_needed_to_break_even"] == pytest.approx((1 + c.mean()) / 6)
