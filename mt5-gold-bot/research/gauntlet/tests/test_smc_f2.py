"""F2: a level is swept, the lower timeframe breaks back in the direction of the higher one, a limit
order waits at the gap of that move, the stop lies behind the sweep.

Hand-drawn bars first, with every number worked out on paper; then each rule that must stop the trade;
then a whole day drawn by hand; then simulated markets."""
import numpy as np
import pytest

from gauntlet import smc_exec as se
from gauntlet import smc_f2 as f2
from gauntlet import smc_placebo as pb
from test_smc_full import ACCT, free, path


# ------------------------------------------------------------------ bar by bar, one minute per bar

def walk(bars, **over):
    o, h, l, c = (np.array(x, float) for x in zip(*bars))
    n = len(o)
    d = dict(o=o, h=h, l=l, c=c, atr=np.full(n, 1.0), brk=np.zeros(n, np.int64), side=np.ones(n, np.int64),
             hit=np.zeros(n, np.int64), up=np.full((4, n), np.nan), hours=np.ones(n, bool), day=np.zeros(n, np.int64),
             first=np.arange(n), last=np.arange(n), mh=h, ml=l, fill_cost=np.zeros(n), exit_cost=np.zeros(n),
             buffer=0.1, rr=2.0, min_rr=0.0, window=60, wait=48, slip=0.0, use_side=True)
    for k, v in over.items():
        if isinstance(v, dict):                                       # {bar: value}
            for i, x in v.items():
                d[k][..., i] = x
        else:
            d[k] = v
    out, seen = f2.sweeps(**d)
    return [dict(zip(f2.FIELDS, x)) for x in out], dict(zip(f2.STAGES, seen))


# bar 1 takes the level, bar 2 makes the low 95, bar 4 closes over the last high, bar 5 completes the gap 98-99
DAY = [(102, 102, 100, 100.5), (100.5, 100.6, 97, 97.5), (97.5, 98, 95, 96), (96, 98, 95.8, 97.8), (97.8, 100, 97.7, 99.8),
       (99.8, 101, 99, 100.8), (100.8, 101, 99.5, 100), (100, 100.2, 98.7, 99.6), (99.6, 108, 99.5, 107)]
GO = dict(hit={1: 1}, brk={4: 1})


def test_the_order_waits_at_the_gap_and_the_stop_lies_behind_the_sweep():
    got, seen = walk(DAY, **GO)
    assert len(got) == 1
    t = got[0]
    assert (t["sweep_bar"], t["low_bar"], t["break_bar"], t["gap_bar"], t["order_bar"], t["fill"]) == (1, 2, 4, 4, 5, 7)
    assert (t["limit"], t["stop"]) == (99, pytest.approx(94.9)) and t["target"] == pytest.approx(99 + 2 * 4.1)
    assert t["taken"] == 1 and t["target_kind"] == f2.FIXED
    assert seen == {s: 1 for s in f2.STAGES}


@pytest.mark.parametrize("over,last", [
    (dict(brk={4: 1}), None), (dict(hit={1: 1}), "swept"), (dict(hit={5: 1}, brk={4: 1}), "swept"),
    (dict(GO, side={4: -1}), "swept"), (dict(GO, hours={5: False}), "gap"), (dict(GO, window=2), "swept"),
    (dict(GO, wait=1), "ordered"), (dict(GO, day={i: 1 for i in range(4, 9)}), "swept"), (dict(GO, day={6: 1, 7: 1, 8: 1}), "ordered"),
    (dict(GO, slip=0.31), "ordered"), (dict(GO, fill_cost=np.full(9, 0.31)), "ordered")],
    ids=["no sweep", "no break", "sweep after the break", "bias against", "wrong hour", "break too late", "order too old",
         "next day", "order dies with the day", "touched, not traded through", "ask not through"])
def test_each_rule_can_stop_the_trade(over, last):
    got, seen = walk(DAY, **over)
    assert got == []
    reached = [s for s in f2.STAGES if seen[s]]
    assert (reached[-1] if reached else None) == last


def test_the_break_must_leave_an_open_gap():
    b = list(DAY)
    b[5] = (99.8, 101, 97.9, 100.8)                                   # bar 5 trades back below the high of bar 3
    got, seen = walk(b, **GO)
    assert got == [] and seen["broke"] == 1 and seen["gap"] == 0


def test_a_lower_low_moves_the_stop_and_the_search_for_the_gap():
    b = DAY[:3] + [(96, 97, 94, 94.5), (94.5, 95.5, 94.2, 95.4), (95.4, 98, 95.3, 97.9), (97.9, 99, 96.5, 98.8), (98.8, 99, 96.2, 98)]
    t = walk(b, hit={1: 1}, brk={5: 1})[0][0]
    assert (t["low_bar"], t["gap_bar"], t["limit"], t["stop"]) == (3, 5, 96.5, pytest.approx(93.9))


def test_the_bias_is_read_at_the_break_and_can_be_switched_off():
    against = dict(GO, side={i: -1 for i in range(9)})
    assert walk(DAY, **against)[0] == [] and len(walk(DAY, **against, use_side=False)[0]) == 1
    assert len(walk(DAY, **dict(GO, side={6: -1}))[0]) == 1            # a later turn does not touch the waiting order


def test_the_target_can_be_the_next_level_or_nothing():
    lv = np.full((4, 9), np.nan)
    lv[1], lv[2] = 104.0, 110.0
    got = lambda **k: [(t["target"], t["target_kind"]) for t in walk(DAY, **GO, up=lv, rr=0.0, **k)[0]]
    assert got() == [(104, 1)]                                        # 5 of reward for 4.1 of risk
    assert got(min_rr=2.0) == [(110, 2)] and got(min_rr=3.0) == []


def test_an_order_dies_when_its_target_trades_first():
    b = list(DAY)
    b[6] = (100.8, 107.3, 99.5, 100)
    assert walk(b, **GO)[0] == [] and len(walk(b, **GO, rr=3.0)[0]) == 1


def test_one_trade_per_sweep_and_a_second_level_the_same_day_is_a_new_one():
    b = DAY[:8] + [(99.6, 100, 98.8, 99)] + [(x[0] - 1, x[1] - 1, x[2] - 1, x[3] - 1) for x in DAY[1:]]
    got, _ = walk(b, hit={1: 1, 9: 2}, brk={4: 1, 12: 1})
    assert [(t["sweep_bar"], t["taken"], t["fill"]) for t in got] == [(1, 1, 7), (9, 2, 15)]
    assert len(walk(b, hit={1: 1}, brk={4: 1, 12: 1})[0]) == 1


# ------------------------------------------------------------------ whole days, drawn by hand

# Monday trades up and falls into the end of the Asia range (20:00-24:00 New York = minute 1500-1740), low 1331.
# After midnight it bounces for 25 minutes only, so 1331 never becomes an M15 swing whose break would turn the M15 side.
# At 1800 the level goes, 1326 is the low. The M5 high 1329 (minute 1875) breaks after 1925 = 03:05 New York.
STORY = {0: 1300, 400: 1322, 500: 1316, 900: 1334, 1000: 1322, 1300: 1345, 1740: 1331, 1765: 1333, 1800: 1331, 1850: 1326,
         1875: 1329, 1915: 1327, 1955: 1335, 1985: 1328.5, 2200: 1360, 2300: 1350}


def spec(**over):
    p = {k: over.pop(k) for k in list(over) if k in f2.PARAMS}
    return f2.make_f2(rules=over, **p)


def trades(points, flip=False, **over):
    return se.run_event(spec(**over), path(points, flip=flip), ACCT)


def test_one_buy_of_a_whole_day_and_the_same_day_upside_down():
    rows, _, ex = trades(STORY)
    assert len(rows) == 1 and rows[0, 2] == 1
    d = ex["detail"]
    assert int(d["taken"][0]) == 1 and d["low"][0] == 1326
    assert 1326 < rows[0, 8] < 1335 and ex["sl"][0] < 1326
    assert ex["tp"][0] == pytest.approx(rows[0, 8] + 2 * (rows[0, 8] - ex["sl"][0]))
    assert (d["sweep"][0] < d["break"][0] < d["order"][0] <= path(STORY).t[int(rows[0, 0])])
    down, _, e2 = trades(STORY, flip=True)
    assert len(down) == 1 and down[0, 2] == -1 and down[0, 8] == pytest.approx(2700 - rows[0, 8])
    assert e2["sl"][0] == pytest.approx(2700 - ex["sl"][0])


def test_the_rules_of_a_day_can_each_stop_it():
    held = {k: v + (6 if 1800 <= k <= 1985 else 0) for k, v in STORY.items()}    # the Asia low holds
    assert len(trades(held)[0]) == 0
    late = {k: v for k, v in STORY.items() if k <= 1915} | {2040: 1328, 2080: 1336, 2110: 1328.7, 2300: 1360, 2400: 1350}
    assert len(trades(late, window=400)[0]) == 0                       # the break comes after 05:00 New York
    assert len(trades(late, window=400, hours=False)[0]) == 1
    turned = {**STORY, 1000: 1329}                                     # an M15 low at 1329 breaks on the way down: the side is down
    assert len(trades(turned)[0]) == 0 and len(trades(turned, side=False)[0]) == 1


def test_the_confirmation_can_be_read_on_one_minute():
    rows, _, ex = trades({**STORY, 1862: 1328, 1872: 1326.6, 1885: 1330, 1895: 1327.5}, conf_tf=1)
    five, _, e5 = trades(STORY)
    assert len(rows) == 1 and ex["detail"]["order"][0] < e5["detail"]["order"][0]


# ------------------------------------------------------------------ simulated markets

@pytest.fixture(scope="module")
def sim():
    return pb.random_market(500, seed=21)


@pytest.mark.parametrize("tf", [1, 5])
def test_the_future_never_changes_a_past_trade(sim, tf):
    s = spec(conf_tf=tf, hours=False)
    rows, _, _ = se.run_event(s, sim, ACCT)
    assert len(rows) > 40
    for cut in (len(sim) // 3 + 7, 2 * len(sim) // 3 + 1):
        noise = np.cumsum(np.random.default_rng(cut).normal(0, 0.8, len(sim) - cut))
        o, h, l, c = (x.copy() for x in (sim.o, sim.h, sim.l, sim.c))
        for x in (o, h, l, c):
            x[cut:] += noise
        again, _, _ = se.run_event(s, sim.with_prices(o, h, l, c), ACCT)
        a, b = rows[:, 0] < cut, again[:, 0] < cut
        assert a.sum() > 8 and np.array_equal(rows[a][:, [0, 2, 8]], again[b][:, [0, 2, 8]])
        a, b = rows[:, 1] < cut, again[:, 1] < cut
        assert np.array_equal(rows[a], again[b])


@pytest.mark.parametrize("tf", [1, 5])
def test_no_edge_without_one(tf):
    acct = dict(ACCT, slip=0.0)
    r = np.concatenate([se.run_event(spec(conf_tf=tf), free(pb.random_market(1500, seed=s)), acct)[2]["r"] for s in (31, 32, 33, 34)])
    assert len(r) > 250 and abs(r.mean()) < 3 * r.std() / np.sqrt(len(r))


def test_the_gauntlet_knows_the_family(sim):
    s = spec()
    g = se.EventGauntlet(None, ACCT)
    rows, _, ex = g._run(s, sim)
    assert ex["dist"] == pytest.approx(np.abs(rows[:, 8] - ex["sl"]))
    names = []
    for name, child in g.neighbours(s):
        assert sum(s["params"][k] != child["params"][k] for k in s["params"]) == 1, name
        names.append(name)
    assert len(set(names)) == len(names) == 12
    b = g.baselines(s, sim, rows, ex, runs=20)
    assert set(b) == {"R0", "R1"} and all(np.isfinite(v).all() and (v > 0).all() for v in b.values())
    at = (tab := se.entry_table(s, sim))["j"][se.profile(s, rows, ex, tab)["bar"]]
    assert ((rows[:, 0] >= at) & (rows[:, 0] < at + 5)).all()
    late, _, _ = g._run(s, sim, delay=1)
    assert len(late) > 0.8 * len(rows)
