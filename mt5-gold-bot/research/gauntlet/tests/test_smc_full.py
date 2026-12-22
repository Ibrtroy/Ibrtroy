"""The complete SMC chain (H4 side, leg, zone, discount, liquidity, M5 confirmation, limit entry).

First a price path drawn by hand, with every number of its one trade worked out on paper. Then each
rule that must cancel it. Then simulated markets: no edge without one, an edge where one is planted,
no change in the past when the future changes, and a second implementation that receives one minute
at a time (tests/ref_smc_full.py)."""
import sys
from pathlib import Path

import numpy as np
import pytest

import ref_smc_full as ref
from audit_smc_full import audit
from gauntlet import smc_exec as se
from gauntlet import smc_full as sf
from gauntlet import smc_placebo as pb
from gauntlet.market import Market

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "runs" / x) for x in ("smc_full", "smc_published")]
import run_full as rf  # noqa: E402

ACCT = {"name": "t", "equity": 10_000.0, "risk_pct": 0.01, "slip": 0.02, "lot": 0.01, "dd_cap": 0.2,
        "risk_lock": {"sl_pct": 0.02, "daily_dd_pct": 0.04}}
MON = 1325462400                                                # Monday 2 January 2012, 00:00 UTC, New York = UTC - 5


# ------------------------------------------------------------------ structure

def test_a_swing_uses_the_window_of_the_library_and_is_known_n_bars_later():
    h = np.array([10, 9, 12, 11, 10, 10.5, 13, 9, 8, 9.0])
    st = sf.structure(h, h - 1, h - 0.5, 2)
    # window of n = 2: one bar back, two bars forward. Bar 2 beats bars 1, 3 and 4
    assert np.isnan(st["hi"][3]) and st["hi"][4] == 12 and st["hi_i"][4] == 2
    assert st["lo"][6] == 9 and st["lo_i"][6] == 4 and st["hi"][8] == 13 and st["hi_prev"][8] == 12


def test_swings_alternate_and_the_more_extreme_one_stays():
    h = np.array([5, 6, 10, 9, 8.8, 9.2, 11, 9, 8.9, 8.7, 8.6, 8.5])
    l = np.array([4, 5, 9, 8.9, 8.7, 9.0, 10, 8.8, 8.6, 8.5, 8.4, 8.3])
    st = sf.structure(h, l, l, 2)
    assert st["hi"][4] == 10 and st["lo_i"][6] == 4                  # high at 2, low at 4, high at 6
    assert st["hi"][8] == 11 and st["hi_prev"][8] == 10
    l2 = l.copy()
    l2[4], l2[3] = 8.95, 8.9                                         # no low between the two highs: the lower one goes
    s2 = sf.structure(h, l2 - np.arange(12) * 1e-9 + 20 * (np.arange(12) > 20), l2, 2)
    assert s2["hi"][8] == 11


def test_a_break_is_the_first_close_beyond_the_last_swing_and_counts_once():
    #            swing high 12 at bar 2, low 7 at bar 5, wick at 8, close above at 9, again at 10
    h = np.array([9, 10, 12, 11, 9, 8, 10, 11, 12.5, 13, 14, 15.0])
    l = np.array([8, 9, 10, 9, 8, 7, 7.5, 9, 10, 11, 12, 13.0])
    c = np.array([8.5, 9.5, 11, 9.5, 8.2, 7.8, 9.5, 10.5, 11.9, 12.8, 13.5, 14.5])
    st = sf.structure(h, l, c, 2)
    assert np.flatnonzero(st["brk"]).tolist() == [9] and st["brk"][9] == 1
    assert (st["side"][:9] == 0).all() and (st["side"][9:] == 1).all()
    mi = sf.mirror(st)
    assert mi["brk"][9] == -1 and mi["lo"][9] == -12 and mi["hi"][9] == -7
    dn = sf.structure(-l, -h, -c, 2)
    assert np.array_equal(dn["brk"], -st["brk"])


def test_a_leg_holds_its_order_block_its_open_gaps_and_its_name():
    o = np.array([8.2, 8.6, 9.6, 11, 9.4, 8.1, 7.6, 9.6, 10.6, 11.9, 12.8, 13.6])
    h = np.array([9, 10, 12, 11, 9.5, 8.3, 9.7, 11, 12.1, 13, 14, 15.0])
    l = np.array([8, 8.5, 9.5, 9, 8, 7, 7.5, 9.5, 10.5, 11.8, 12.6, 13.5])
    c = np.array([8.6, 9.6, 11, 9.4, 8.1, 7.6, 9.6, 10.6, 11.9, 12.8, 13.6, 14.6])
    st = sf.structure(h, l, c, 2)
    assert np.flatnonzero(st["brk"]).tolist() == [9]
    g = sf.legs(o, h, l, c, st, 60)
    assert g["k"].tolist() == [9] and g["b"].tolist() == [5]         # the lowest low between the swing high and the break
    assert (g["ob_top"][0], g["ob_bot"][0], g["low"][0]) == (8.3, 7, 7)
    assert g["run"][0] == 14                                         # read one bar after the break
    # middle candles 6 (8.3 to 9.5), 7 (9.7 to 10.5) and 8 (11 to 11.8) left gaps; 9 left 12.1 to 12.6
    assert g["gap_top"].tolist() == [9.5, 10.5, 11.8, 12.6] and g["gap_bot"].tolist() == [8.3, 9.7, 11, 12.1]
    assert g["at"].tolist() == [0, 4]
    l2 = l.copy()
    l2[10] = 10.0                                                    # the bar after the break fills three of them
    g2 = sf.legs(o, h, l2, c, sf.structure(h, l2, c, 2), 60)
    assert g2["gap_top"].tolist() == [9.5]
    l2[10] = 6.9                                                     # or trades the low of the leg: no leg
    assert len(sf.legs(o, h, l2, c, sf.structure(h, l2, c, 2), 60)["k"]) == 0


def test_a_leg_is_a_bos_with_a_higher_low_and_a_choch_with_a_lower_one():
    up = np.array([5, 4, 3, 5, 8, 6, 5, 4.5, 6, 9, 10, 11.0])         # low 3, high 8, low 4.5, close over 8
    g = sf.legs(up, up + 0.4, up - 0.4, up, sf.structure(up + 0.4, up - 0.4, up, 2), 60)
    assert g["name"].tolist() == [sf.BOS]
    dn = np.array([5, 4, 3, 5, 8, 6, 3, 2.5, 6, 9, 10, 11.0])         # low 3, high 8, low 2.5, close over 8
    g = sf.legs(dn, dn + 0.4, dn - 0.4, dn, sf.structure(dn + 0.4, dn - 0.4, dn, 2), 60)
    assert g["name"].tolist() == [sf.CHOCH]


# ------------------------------------------------------------------ liquidity

def test_a_level_is_taken_once_and_gone_afterwards():
    h = np.array([5, 6, 7.0, 8, 7, 9, 6])
    lv = np.array([[6.5] * 4 + [8.5] * 3, [np.nan] * 2 + [6.9] * 5])
    none = np.full(7, np.nan)
    hit, live = sf.pools(h, lv, np.full(7, -1), none, none, np.ones(7), 0.1)
    # 6.5 falls at bar 2, 8.5 at bar 5. 6.9 appears at bar 2 and falls on that bar
    assert hit.tolist() == [0, 0, 3, 0, 0, 1, 0]
    assert np.isnan(live[0, 2]) and live[0, 4] == 8.5 and np.isnan(live[0, 5]) and np.isnan(live[1, 2:]).all()


def test_a_level_that_was_already_passed_when_it_appears_is_dead():
    hit, live = sf.pools(np.array([5, 9.0, 7, 9]), np.array([[np.nan, np.nan, 8, 8]]), np.full(4, -1), np.full(4, np.nan),
                         np.full(4, np.nan), np.ones(4), 0.1)
    assert not hit.any() and np.isnan(live).all()


def test_two_equal_swing_highs_become_a_level_when_the_second_is_known():
    n = 8
    h = np.array([5, 5, 5, 5, 5, 5.1, 5.3, 5])
    idx = np.array([-1, 1, 1, 3, 3, 3, 3, 3])                         # a second swing is known at bar 3
    sw, prev = np.where(idx == 3, 5.2, 5.15), np.where(idx == 3, 5.15, np.nan)
    hit, live = sf.pools(h, np.full((1, n), np.nan), idx, sw, prev, np.ones(n), 0.1)
    assert np.isnan(live[1, 2]) and live[1, 3] == 5.2 and hit.tolist() == [0] * 6 + [2, 0]
    assert not sf.pools(h, np.full((1, n), np.nan), idx, sw, prev, np.ones(n), 0.01)[0].any()


# ------------------------------------------------------------------ one leg, bar by bar

def leg(bars, **over):
    """A leg from 100 to 120 with an order block 100-104 and a gap up to 107. One minute per bar."""
    o, h, l, c = (np.array(x, float) for x in zip(*bars))
    n = len(o)
    d = dict(low=np.array([100.0]), run=np.array([120.0]), ob_top=np.array([104.0]), ob_bot=np.array([100.0]),
             at=np.array([0, 1]), gap_top=np.array([107.0]), gap_bot=np.array([105.0]), start=np.array([0]), stop=np.array([n - 1]),
             o=o, h=h, l=l, c=c, atr=np.full(n, 1.0), brk=np.zeros(n, np.int64), zone_side=np.ones(n, np.int64),
             side4=np.ones(n, np.int64), hit=np.zeros(n, np.int64), up=np.full((4, n), np.nan), hours=np.ones(n, bool),
             first=np.arange(n), last=np.arange(n), mh=h, ml=l, fill_cost=np.zeros(n), exit_cost=np.zeros(n),
             discount=0.5, buffer=0.1, min_rr=2.0, wait=48, slip=0.0, ob=True, fvg=True, liquidity=True, confirm=True)
    for k, v in over.items():
        if isinstance(v, dict):                                       # {bar: value}
            for i, x in v.items():
                d[k][..., i] = x
        else:
            d[k] = v
    return sf.chain(**d)


# falls to 106, takes a low at bar 2, closes over the last M5 high at 5, bar 6 completes the gap 107.5-108
FALL = [(115, 115, 112, 112), (112, 112, 109, 109), (109, 109, 106, 106.5), (106.5, 107, 105.5, 106.8), (106.8, 107.5, 106.5, 107.4),
        (107.4, 109, 107.3, 108.8), (108.8, 110, 108, 109.5), (109.5, 110, 109, 109.2), (109.2, 109.4, 107.9, 108.5), (108.5, 112, 108.4, 111)]
GO = dict(hit={2: 1}, brk={5: 1})


def test_the_chain_waits_for_the_gap_to_return():
    got, seen = leg(FALL, **GO)
    assert len(got) == 1
    t = dict(zip(sf.FIELDS, got[0]))
    assert (t["touch"], t["low_bar"], t["break_bar"], t["gap_bar"], t["order_bar"], t["fill"]) == (2, 3, 5, 5, 6, 8)
    assert (t["limit"], t["stop"], t["target"]) == (108, pytest.approx(105.4), 120)
    assert (t["zone_top"], t["zone_kind"]) == (107, sf.GAP) and t["taken"] == 1
    assert dict(zip(sf.STAGES, seen.sum(0))) == {s: 1 for s in sf.STAGES}


def test_the_zone_is_the_highest_edge_in_the_cheap_half():
    assert len(leg(FALL, **GO, discount=0.34)[0]) == 0                # up to 106.8 only the block counts, and it is not reached
    assert len(leg(FALL, **GO, ob=False)[0]) == 1 and len(leg(FALL, **GO, fvg=False)[0]) == 0
    high = leg(FALL, **GO, gap_top=np.array([112.5]), gap_bot=np.array([111.0]))[0]
    assert len(high) == 0                                             # a gap in the expensive half is no zone
    high = leg(FALL, **GO, gap_top=np.array([112.5]), gap_bot=np.array([111.0]), discount=1.0)[0]
    assert len(high) == 1 and high[0, sf.FIELDS.index("touch")] == 0


def test_no_liquidity_no_confirmation_or_wrong_hour_means_no_order():
    assert len(leg(FALL, brk={5: 1})[0]) == 0 and len(leg(FALL, brk={5: 1}, liquidity=False)[0]) == 1
    assert len(leg(FALL, hit={6: 1}, brk={5: 1})[0]) == 0             # taken after the confirmation
    assert len(leg(FALL, hit={2: 1})[0]) == 0
    assert len(leg(FALL, **GO, hours={6: False})[0]) == 0 and len(leg(FALL, **GO, hours={5: False})[0]) == 1
    assert len(leg(FALL, hit={2: 1}, brk={2: 1})[0]) == 0             # the bar that touches the zone cannot confirm it


def test_without_the_confirmation_the_first_gap_after_the_touch_is_enough():
    b = FALL[:8] + [(109.2, 109.4, 107.2, 108.5), FALL[9]]            # bars 3 to 5 leave the gap 107-107.3 before any break
    got = leg(b, hit={2: 1}, confirm=False)[0]
    assert len(got) == 1
    t = dict(zip(sf.FIELDS, got[0]))
    assert (t["gap_bar"], t["order_bar"], t["fill"], t["limit"]) == (4, 5, 8, 107.3)


def test_a_new_high_restarts_the_pullback_and_forgets_the_liquidity():
    two = [(119, 119, 118, 118), (118, 125, 118, 119)] + FALL
    assert len(leg(two, hit={0: 1}, brk={7: 1})[0]) == 0
    got = leg(two, hit={4: 1}, brk={7: 1})[0]
    assert len(got) == 1 and got[0, sf.FIELDS.index("target")] == 125


@pytest.mark.parametrize("over", [{"zone_side": {7: -1}}, {"side4": {7: -1}}, {"stop": np.array([7])}, {"wait": 1}],
                         ids=["zone side turns", "H4 turns", "leg too old", "order too old"])
def test_a_waiting_order_is_cancelled(over):
    assert len(leg(FALL, **GO, **over)[0]) == 0


def test_a_waiting_order_dies_with_its_target():
    up = np.full((4, len(FALL)), np.nan)
    up[2] = 113.3
    got = leg(FALL, **GO, up=up)[0]
    assert got[0, sf.FIELDS.index("target")] == 113.3 and got[0, sf.FIELDS.index("target_kind")] == 2
    early = [*FALL[:7], (109.5, 113.4, 109, 109.2), *FALL[8:]]
    assert len(leg(early, **GO, up=up)[0]) == 0
    up[2] = 113.1                                                     # pays 1.96R: skipped, the high of the leg is next
    assert leg(FALL, **GO, up=up)[0][0, sf.FIELDS.index("target")] == 120


def test_a_gap_that_was_touched_in_the_expensive_half_never_becomes_the_zone():
    """The leg first reads 100-110, so its gap up to 107 is too expensive. Price trades into it, then the leg grows to
    120 and 107 is cheap: the gap is used up, a lower one is not."""
    small = dict(run=np.array([110.0]), hit={4: 1}, brk={7: 1})
    grows = (108, 120, 108, 119)
    assert len(leg([(109, 109, 107.1, 108), grows] + FALL, **small)[0]) == 1
    assert len(leg([(109, 109, 107.0, 108), grows] + FALL, **small)[0]) == 0
    two = dict(at=np.array([0, 2]), gap_top=np.array([105.8, 107.0]), gap_bot=np.array([105.0, 106.5]))
    got = leg([(109, 109, 106.0, 108), grows] + FALL, **small, **two)[0]
    assert len(got) == 1 and got[0, sf.FIELDS.index("zone_top")] == 105.8 and got[0, sf.FIELDS.index("touch")] == 5


def test_the_target_is_the_nearest_level_that_pays_and_the_high_of_the_leg_only_without_one():
    up = np.full((4, len(FALL)), np.nan)
    at = lambda **over: [(t["target"], t["target_kind"]) for t in (dict(zip(sf.FIELDS, x)) for x in leg(FALL, **GO, up=up, **over)[0])]
    assert at() == [(120, 4)]
    up[1] = 125.0                                                     # yesterday's high above the leg: it pays, so it is the target
    assert at() == [(125, 1)]
    assert at(min_rr=5.0) == [(125, 1)]                               # 120 pays 4.6R, 125 pays 6.5R
    up[3] = 113.3                                                     # a nearer level that pays comes first
    assert at() == [(113.3, 3)]
    up[:] = np.nan
    assert at(min_rr=5.0) == []


def test_a_limit_needs_the_price_to_trade_through_it():
    assert len(leg(FALL, **GO, slip=0.1)[0]) == 1 and len(leg(FALL, **GO, slip=0.11)[0]) == 0
    assert len(leg(FALL, **GO, fill_cost=np.full(len(FALL), 0.2))[0]) == 0


def test_after_a_dead_order_the_leg_may_try_again():
    b = FALL[:8] + [(109.2, 109.4, 108.6, 109.3), (109.3, 111, 109.2, 110.9), (110.9, 112, 109.6, 111.5), (111.5, 111.6, 109.5, 111)]
    got = leg(b, hit={2: 1}, brk={5: 1, 9: 1}, wait=2, min_rr=1.5)[0]
    assert len(got) == 1
    t = dict(zip(sf.FIELDS, got[0]))
    assert (t["break_bar"], t["order_bar"], t["fill"], t["limit"]) == (9, 10, 11, 109.6)
    assert len(leg(b, hit={2: 1}, brk={5: 1, 9: 1}, wait=48, min_rr=1.5)[0]) == 0    # the first order still waits at 108


# ------------------------------------------------------------------ the whole market, drawn by hand

STORY = {0: 1300, 1522: 1340, 2772: 1320, 3252: 1380, 3552: 1338, 3592: 1342, 3662: 1331.5, 3727: 1351, 3767: 1341, 3887: 1377,
         4310: 1370}


def path(points, spread=0.2, flip=False):
    """Minutes without wicks along straight lines through (minute, price)."""
    x = sorted(points)
    p = np.interp(np.arange(x[-1] + 1), x, [points[i] for i in x])
    if flip:
        p = 2700 - p
    a, b = p[:-1], p[1:]
    return Market("P", MON + 60.0 * np.arange(len(a)), a, np.maximum(a, b), np.minimum(a, b), b, np.full(len(a), spread), 100.0)


def trades(points, rung="a", flip=False, rules=None, **over):
    return se.run_event(sf.make_full(rung, rules=rules, **over), path(points, flip=flip), ACCT)


def test_one_buy_with_every_number_worked_out_by_hand():
    """H4: high 1340, low 1320, close at 1363.5 = break. Half of 1320-1380 is 1350, so the zone is the
    H4 block 1320-1333.5. The way down takes the London low (1348.08) and the Asia low (1341). M5 closes
    over its last high (1342) at 1342.9 and the next candle leaves the gap open: buy limit 1342.9."""
    rows, _, ex = trades(STORY)
    atr = (8 * 1.5 + 0.9 + 5 * 0.75) / 14
    stop, target = 1331.5 - 0.1 * atr, 1380 - 0.14 * 48                # the target is the high of the London session
    assert len(rows) == 1 and rows[0, 2] == 1
    assert rows[0, 8] == pytest.approx(1342.9) and ex["sl"][0] == pytest.approx(stop) and ex["tp"][0] == pytest.approx(target)
    assert rows[0, 0] == 3760 and rows[0, 1] == 3874                   # ask 0.2 over the bid, traded through by 0.02
    assert ex["r"][0] == pytest.approx((target - 1342.9) / (1342.9 - stop))
    assert rows[0, 5] == pytest.approx(100 * ex["r"][0])
    d = ex["detail"]
    assert (d["tf"][0], d["zone_top"][0], d["zone_bot"][0], d["zone_kind"][0]) == (240, 1333.5, 1320, sf.BLOCK)
    assert (d["leg_low"][0], d["leg_high"][0], d["target_kind"][0]) == (1320, 1380, 2)
    assert int(d["taken"][0]) == 1 | 4                                 # Asia low and London low


def test_the_same_path_upside_down_is_one_sell():
    rows, _, ex = trades(STORY, flip=True)
    atr = (8 * 1.5 + 0.9 + 5 * 0.75) / 14
    assert len(rows) == 1 and rows[0, 2] == -1 and rows[0, 8] == pytest.approx(2700 - 1342.9)
    assert ex["sl"][0] == pytest.approx(2700 - 1331.5 + 0.1 * atr) and ex["tp"][0] == pytest.approx(2700 - 1373.28)
    # the sell fills on the bid, one minute earlier, and buys back on the ask, one minute later
    assert rows[0, 0] == 3759 and rows[0, 1] == 3875


def change(drop=(), **pts):
    out = {k: v for k, v in STORY.items() if k not in drop}
    out.update({int(k[1:]): v for k, v in pts.items()})
    return out


NO_LIQUIDITY = change(m3000=1348.5, m3022=1331, m3044=1354, m3300=1373, m3332=1331.2, m3358=1365)
LATE = {k + (100 if k >= 3592 else 0): v for k, v in STORY.items()}
SMALL = change(drop=(3252,), m3108=1362)
CASES = {"liquidity not taken": (NO_LIQUIDITY, "a", 0, {"liquidity": False}),
         "after 10:00 New York": (LATE, "a", 0, {"hours": False}),
         "less than 2R": (SMALL, "b", 0, None),
         "low of the leg traded": (change(m3662=1319), "b", 0, None),
         "target traded first": (change(drop=(3727, 3767, 3887), m3804=1374.1, m3936=1341, m4000=1350), "b", 0, None),
         "order older than four hours": (change(drop=(3767, 3887), m3960=1352, m4000=1341, m4100=1360), "b", 0, None),
         "limit touched, not traded through": (change(m3767=1342.7), "a", 0, None)}


@pytest.mark.parametrize("name", CASES)
def test_each_rule_can_cancel_the_trade(name):
    points, rung, want, without = CASES[name]
    for flip in (False, True):
        if name.startswith("limit") and flip:
            points = change(m3767=1342.9)                              # a sell fills on the bid
        assert len(trades(points, rung, flip)[0]) == want
        if without:                                                    # the same path trades once that rule is off
            assert len(trades(points, rung, flip, rules=without)[0]) == 1


def test_the_third_rung_accepts_less_reward():
    rows, _, ex = trades(SMALL, "c")
    assert len(rows) == 1 and ex["tp"][0] == 1362


# ------------------------------------------------------------------ simulated markets

@pytest.fixture(scope="module")
def sim():
    return pb.random_market(500, seed=21)


def free(m):
    return m.with_prices(m.o, m.h, m.l, m.c, np.zeros(len(m)))


def test_the_future_never_changes_a_past_trade(sim):
    spec = sf.make_full("c")
    rows, _, ex = se.run_event(spec, sim, ACCT)
    assert len(rows) > 30
    for cut in (len(sim) // 3 + 7, 2 * len(sim) // 3 + 1):
        noise = np.cumsum(np.random.default_rng(cut).normal(0, 0.8, len(sim) - cut))
        o, h, l, c = (x.copy() for x in (sim.o, sim.h, sim.l, sim.c))
        for x in (o, h, l, c):
            x[cut:] += noise
        again, _, e2 = se.run_event(spec, sim.with_prices(o, h, l, c), ACCT)
        a, b = rows[:, 1] < cut, again[:, 1] < cut
        assert a.sum() > 8 and np.array_equal(rows[a], again[b])
        opened = rows[:, 0] < cut                                      # and no trade is taken back either
        assert np.array_equal(rows[opened][:, [0, 2, 8]], again[again[:, 0] < cut][:, [0, 2, 8]])


def robot(spec, m, slip, pull=0.0):
    """Feed a market to the slow robot minute by minute. With `pull` the price drifts in favour of the
    robot while it is in a trade: an edge that exists only after this exact setup."""
    bot, shift, out = ref.Robot(spec, slip), 0.0, []
    for t, o, h, l, c, spr in zip(*(x.tolist() for x in (m.t, m.o, m.h, m.l, m.c, m.spr))):
        d = pull * bot.trade["side"] if pull and bot.trade else 0.0
        bar = (o + shift, h + shift + max(d, 0.0), l + shift + min(d, 0.0), c + shift + d)
        shift += d
        out.append(bar)
        bot.minute(t, *bar, spr)
    return bot.finish(), m.with_prices(*np.array(out).T)


def test_no_edge_without_one_and_an_edge_where_one_is_planted():
    spec, acct = sf.make_full("c"), dict(ACCT, slip=0.0)
    r0 = np.concatenate([se.run_event(spec, free(pb.random_market(1500, seed=s)), acct)[2]["r"] for s in (31, 32, 33)])
    assert len(r0) > 250 and abs(r0.mean()) < 3 * r0.std() / np.sqrt(len(r0))
    _, m = robot(spec, free(pb.random_market(500, seed=35).slice(slice(0, 370_000))), 0.0, pull=0.012)
    r1 = se.run_event(spec, m, acct)[2]["r"]
    assert len(r1) > 25 and r1.mean() > 0.4 and r1.mean() > 2.5 * r1.std() / np.sqrt(len(r1))


def test_one_filled_trade_per_leg_and_no_overlap(sim):
    rows, _, ex = se.run_event(sf.make_full("c"), sim, ACCT)
    d = ex["detail"]
    legs = list(zip(d["tf"], rows[:, 2], d["leg_break"]))
    assert len(set(legs)) == len(legs)
    assert (rows[1:, 0] > rows[:-1, 1]).all() or (rows[1:, 0] >= rows[:-1, 1]).all()
    assert set(d["tf"]) == {60, 240}
    rr = np.abs(ex["tp"] - rows[:, 8]) / np.abs(rows[:, 8] - ex["sl"])
    assert rr.min() >= 1.5 - 1e-9 and (d["zone_top"] - (d["leg_low"] + d["leg_high"]) / 2 <= 1e-9)[rows[:, 2] > 0].all()


SPECS = {"a": sf.make_full("a"), "b": sf.make_full("b"), "c": sf.make_full("c"),
         "other numbers": sf.make_full("c", n=3, n5=3, discount=0.6, tol=0.4, buffer=0.3, wait=20, max_age=35, horizon=600),
         **{p: sf.without(sf.make_full("c"), p) for p in sf.PARTS}}


@pytest.mark.parametrize("name", SPECS)
def test_a_robot_fed_one_minute_at_a_time_takes_the_same_trades(name):
    m = pb.random_market(320, seed=60 + list(SPECS).index(name))        # one calendar year: detection restarts with each
    spec = SPECS[name]
    rows, _, ex = se.run_event(spec, m, ACCT)
    slow, _ = robot(spec, m, ACCT["slip"])
    assert len(rows) == len(slow) and len(rows) >= (4 if name == "a" else 9)
    got = np.array([[t["fill"], t["exit"], t["side"], t["limit"], t["stop"], t["target"], t["r"]] for t in slow], float)
    want = np.column_stack([rows[:, 0], rows[:, 1], rows[:, 2], rows[:, 8], ex["sl"], ex["tp"], ex["r"]])
    assert np.array_equal(got[:, :3], want[:, :3]) and np.allclose(got, want, atol=1e-7)


@pytest.mark.parametrize("name", SPECS)
def test_every_sentence_of_the_registration_is_true_for_every_trade(name):
    """Two codes that agree can share a misreading, so a third reader checks the words trade by trade."""
    m, spec = pb.random_market(640, seed=80 + list(SPECS).index(name)), SPECS[name]
    rows, _, ex = se.run_event(spec, m, ACCT)
    false, read = audit(m, spec, rows, ex, ACCT["slip"])
    assert read == len(rows) >= (9 if name == "a" else 20) and false == {}


def test_the_reader_of_the_words_notices_a_wrong_trade(sim):
    spec = sf.make_full("c")
    rows, _, ex = se.run_event(spec, sim, ACCT)
    n, s = len(rows), rows[:, 2]
    assert audit(sim, spec, rows, ex, ACCT["slip"]) == ({}, n)
    wrong = lambda **over: audit(sim, spec, rows, {**ex, **over}, ACCT["slip"])[0]
    target = "9 the target is the nearest level that pays, else the high of the leg"
    assert wrong(tp=ex["tp"] + 0.01 * s)[target] == n
    assert wrong(sl=ex["sl"] - 0.01 * s)["8 the stop is 0.1 ATR below the pullback"] == n
    late = dict(ex["detail"], order=ex["detail"]["order"] + 300)
    assert wrong(detail=late)["6-7 touch, then break, then order, then fill"] == n
    other = dict(ex["detail"], taken=ex["detail"]["taken"] ^ 1)
    assert wrong(detail=other)["5 liquidity traded for the first time in this pullback"] == n


# ------------------------------------------------------------------ orders and gates

def flat(n=400, spread=0.1):
    t = MON + 60.0 * np.arange(n)
    x = np.full(n, 100.0)
    return Market("F", t, x.copy(), x + 0.05, x - 0.05, x.copy(), np.full(n, spread), 100.0)


def order(j, side, price, sl, tp, end=390):
    return {"j": np.array([j]), "side": np.array([side]), "sl": np.array([sl]), "tp": np.array([tp]),
            "dist": np.array([abs(price - sl)]), "end": np.array([end]), "price": np.array([price])}


def test_a_limit_order_gets_its_price_and_the_fill_minute_can_only_stop_it():
    m = flat()
    m.l[50], m.h[50] = 97.9, 105.0                                     # the fill minute also shows the target
    m.h[80] = 104.2
    rows, r, _ = se.execute(m, order(50, 1, 98.5, 96.5, 104.0), 100.0, 0.02)
    assert rows[0, 8] == 98.5 and rows[0, 1] == 80 and r[0] == pytest.approx(5.5 / 2)
    m.l[50] = 96.4
    rows, r, _ = se.execute(m, order(50, 1, 98.5, 96.5, 104.0), 100.0, 0.02)
    assert rows[0, 1] == 50 and r[0] == pytest.approx(-2.02 / 2)       # stop in the same minute, with slippage


def test_a_late_limit_is_a_market_order_one_minute_later():
    m = flat()
    m.l[50] = 97.9
    m.o[51:], m.h[51:], m.l[51:], m.c[51:] = 98.9, 98.95, 98.85, 98.9
    m.h[90] = 104.2
    rows, r, _ = se.execute(m, order(50, 1, 98.5, 96.5, 104.0), 100.0, 0.02, delay=1)
    assert rows[0, 0] == 51 and rows[0, 8] == pytest.approx(98.9 + 0.1 + 0.02)
    assert r[0] == pytest.approx((104.0 - 99.02) / 2.0)                # sized on the planned stop


def test_the_gauntlet_knows_the_family(sim):
    spec = sf.make_full("c")
    g = se.EventGauntlet(None, ACCT)
    rows, st, ex = g._run(spec, sim)
    assert ex["dist"] == pytest.approx(np.abs(rows[:, 8] - ex["sl"]))
    names = []
    for name, child in g.neighbours(spec):
        assert sum(spec["params"][k] != child["params"][k] for k in spec["params"]) == 1, name
        names.append(name)
    assert len(set(names)) == len(names) == 16
    b = g.baselines(spec, sim, rows, ex, runs=20)
    assert set(b) == {"R0", "R1"} and all(np.isfinite(v).all() and (v > 0).all() for v in b.values())
    tab = se.entry_table(spec, sim)
    prof = se.profile(spec, rows, ex, tab)
    at = tab["j"][prof["bar"]]
    assert ((rows[:, 0] >= at) & (rows[:, 0] < at + 5)).all()          # the bar that holds the fill
    late, _, _ = g._run(spec, sim, delay=1)
    assert len(late) > 0.8 * len(rows)


# ------------------------------------------------------------------ the registered procedure

def test_the_ladder_stops_at_the_first_rung_with_enough_trades():
    counted = []

    def count(rung):
        counted.append(rung)
        return {"a": 149, "b": 150, "c": 400}[rung]
    assert rf.first_rung(count, 150) == ("b", {"a": 149, "b": 150}) and counted == ["a", "b"]
    assert rf.first_rung(lambda rung: 149, 150) == (None, {"a": 149, "b": 149, "c": 149})


def test_the_candidate_is_the_registered_rung_with_the_trials_of_the_amendment():
    doc = rf.words_of_the_registration()
    assert rf.candidate(doc, "a") == sf.make_full("a", extra_trials=32)
    assert doc["ladder"]["a"]["spec"]["extra_trials"] == 26              # the registration itself is untouched
    assert set(rf.variants(doc)) == {"a", "b", "c"} | {f"c without {p}" for p in sf.PARTS}


def test_the_repair_removes_the_one_part_that_costs_most_or_nothing():
    checks = {"ob": {"n": 180, "mean_r": 0.02}, "fvg": {"n": 149, "mean_r": 0.50}, "discount": {"n": 300, "mean_r": 0.01}}
    assert rf.pick_repair({"mean_r": -0.05}, checks, 150) == "ob"           # fvg leaves too few trades
    assert rf.pick_repair({"mean_r": 0.02}, checks, 150) is None


@pytest.mark.parametrize("furthest,pf,n,verdict,repair", [
    ("G0", 1.4, 149, "NOT_PROVEN", False), ("G1", 0.99, 200, "REJECTED", True), ("G1", 1.05, 200, "NOT_PROVEN", True),
    ("G5", 1.30, 200, "NOT_PROVEN", True), ("G7", 1.30, 200, "REJECTED", False), ("G12", 1.30, 200, "NOT_PROVEN", False),
    ("EXAM", 1.30, 200, "SURVIVED", False)])
def test_the_verdict_table_is_the_registered_one(furthest, pf, n, verdict, repair):
    assert rf.verdict(furthest, pf, n) == (verdict, repair)


def test_a_gate_that_only_a_bug_can_fail_has_no_verdict():
    with pytest.raises(SystemExit):
        rf.verdict("G0", 1.2, 200)


def test_without_an_edge_a_trade_reaches_1r_2r_and_3r_as_often_as_a_fair_coin():
    hit = {1: [], 2: [], 3: []}
    for s in (31, 32, 33):
        m = free(pb.random_market(1500, seed=s))
        rows, _, ex = se.run_event(sf.make_full("c"), m, dict(ACCT, slip=0.0))
        for k, x in rf.reached(m, rows, ex["sl"], 7200).items():
            hit[k] += x.tolist()
    for k, x in hit.items():
        p = 1 / (1 + k)
        assert len(x) > 250 and abs(np.mean(x) - p) < 3 * np.sqrt(p * (1 - p) / len(x))
