"""SMC concepts as exact rules: hand-made candles for each one, and no peeking at the future."""
import datetime as dt

import numpy as np
import pytest

from gauntlet import smc_parts as sp
from gauntlet.market import Market

UTC = dt.timezone.utc


def ts(s):
    return dt.datetime.fromisoformat(s).replace(tzinfo=UTC).timestamp()


def bars(rows):
    """rows of (open, high, low, close) -> four float arrays."""
    a = np.array(rows, float)
    return a[:, 0], a[:, 1], a[:, 2], a[:, 3]


def flip(rows, about=100.0):
    """Mirror image of a scenario, so every bullish rule is also checked as a bearish one."""
    return [(2 * about - o, 2 * about - l, 2 * about - h, 2 * about - c) for o, h, l, c in rows]


def structure(rows, n=2, sweep_atr=0.15, atr=1.0, ob_back=20):
    o, h, l, c = bars(rows)
    return sp.structure(o, h, l, c, np.full(len(c), atr), n, sweep_atr, ob_back)


# A swing high at 102 (bar 2), known at the close of bar 4 when n = 2.
PEAK = [(100, 100.5, 99.8, 100.2), (100.2, 101, 100, 100.8), (100.8, 102, 100.6, 101),
        (101, 101.2, 100.3, 100.5), (100.5, 100.8, 99.9, 100.1)]


# ------------------------------------------------------------------ ATR

def test_atr_is_the_plain_mean_of_the_last_true_ranges():
    rows = [(10, 11, 9, 10), (10, 12, 10, 11), (11, 11.5, 11, 11.2), (14, 15, 14, 14.5)]
    o, h, l, c = bars(rows)
    a = sp.atr_sma(h, l, c, 2)
    # true ranges after the first bar: 2 (high-low), 0.5, 3.8 (gap: 15 - 11.2)
    assert np.isnan(a[0]) and np.isnan(a[1])
    assert a[2] == pytest.approx((2 + 0.5) / 2)
    assert a[3] == pytest.approx((0.5 + 3.8) / 2)


# ------------------------------------------------------------------ swings and sweeps

def test_a_swing_can_be_swept_only_after_n_closes():
    early = PEAK[:4] + [(100.5, 102.5, 100.2, 100.4)]          # bar 4 exceeds the peak: never a pivot
    assert not structure(early)["sweep"].any()
    late = PEAK + [(100.1, 102.5, 100, 100.4)]                 # bar 5: the swing is known now
    s = structure(late)["sweep"]
    assert s[5] == -1 and np.count_nonzero(s) == 1


@pytest.mark.parametrize("high,close,want", [(102.14, 101, 0), (102.16, 101, -1), (102.5, 102, 0), (102.5, 101.99, -1)])
def test_a_sweep_needs_015_atr_of_wick_and_a_close_back_inside(high, close, want):
    assert structure(PEAK + [(100.1, high, 100, close)])["sweep"][5] == want


def test_a_low_is_swept_the_same_way_and_points_long():
    assert structure(flip(PEAK + [(100.1, 102.5, 100, 100.4)]))["sweep"][5] == 1


def test_a_level_is_swept_once():
    twice = PEAK + [(100.1, 102.5, 100, 100.4), (100.4, 102.45, 100.2, 100.3)]
    s = structure(twice)["sweep"]
    assert s[5] == -1 and s[6] == 0


def test_a_close_beyond_the_level_ends_it():
    rows = PEAK + [(100.1, 102.4, 100, 102.3), (102.3, 102.6, 101, 101.2)]
    out = structure(rows)
    assert out["brk"][5] == 1                                  # closed above: a break, not a sweep
    assert out["sweep"][6] == 0                                # falling back later is not a sweep of a dead level


def test_a_short_wick_leaves_the_level_alive():
    rows = PEAK + [(100.1, 102.1, 100, 100.4), (100.4, 102.5, 100.2, 100.3)]
    s = structure(rows, n=2)["sweep"]
    assert s[5] == 0 and s[6] == -1


# ------------------------------------------------------------------ breaks of structure

def zigzag():
    """Up break (first), pullback low, higher high broken (BOS), then the low broken (CHoCH),
    then a lower low broken (BOS down). n = 1 keeps the scenario short."""
    return [(100, 100.5, 99.5, 100), (100, 102, 99.9, 101), (101, 101.2, 100.2, 100.5),     # swing high 102 @1
            (100.5, 103, 100.4, 102.8),                                                       # 3: first break up
            (102.8, 104, 102.5, 103), (103, 103.2, 101, 101.5), (101.5, 102.5, 101.4, 102.4),  # high 104 @4, low 101 @5
            (102.4, 105, 102.2, 104.8),                                                       # 7: BOS up
            (104.8, 104.9, 103, 103.2), (103.2, 103.3, 100, 100.4),                           # 9: closes under 101, CHoCH down
            (100.4, 100.6, 99, 99.5), (99.5, 100.9, 99.4, 100.8), (100.8, 100.85, 98, 98.2)]   # low 99 @10, 12: BOS down


def test_bos_follows_the_trend_and_choch_turns_it():
    out = structure(zigzag(), n=1)
    assert out["brk"].tolist() == [0, 0, 0, 1, 0, 0, 0, 1, 0, -1, 0, 0, -1]
    assert out["kind"].tolist() == [0, 0, 0, 0, 0, 0, 0, sp.BOS, 0, sp.CHOCH, 0, 0, sp.BOS]


def test_the_same_story_upside_down():
    a, b = structure(zigzag(), n=1), structure(flip(zigzag()), n=1)
    assert np.array_equal(a["brk"], -b["brk"]) and np.array_equal(a["kind"], b["kind"])
    assert np.array_equal(a["sweep"], -b["sweep"]) and np.array_equal(a["ob"], b["ob"])


def test_a_wick_beyond_the_swing_is_not_a_break():
    rows = PEAK + [(100.1, 103, 100, 101.9)]
    assert structure(rows)["brk"][5] == 0


# ------------------------------------------------------------------ order blocks

def test_the_order_block_is_the_last_opposite_candle_before_the_break():
    rows = PEAK + [(100.1, 101.0, 100.0, 100.9), (100.9, 101.1, 100.4, 100.6), (100.6, 101.4, 100.5, 101.3),
                   (101.3, 102.6, 101.2, 102.5)]
    out = structure(rows)
    assert out["brk"][8] == 1 and out["ob"][8] == 6            # bar 6 is the last bearish candle
    assert (out["ob"][:8] == -1).all()                         # nothing is known before the break


def test_an_order_block_too_far_back_is_ignored():
    rows = PEAK + [(100.1 + .1 * i, 100.3 + .1 * i, 100.0 + .1 * i, 100.2 + .1 * i) for i in range(6)] + \
        [(100.7, 102.6, 100.6, 102.5)]
    assert structure(rows, ob_back=20)["ob"][11] == 4
    assert structure(rows, ob_back=5)["ob"][11] == -1


def test_order_block_zones_use_the_full_candle_and_start_at_the_break():
    rows = PEAK + [(100.1, 101.0, 100.0, 100.9), (100.9, 101.1, 100.4, 100.6), (100.6, 101.4, 100.5, 101.3),
                   (101.3, 102.6, 101.2, 102.5)]
    o, h, l, c = bars(rows)
    z = sp.order_blocks(o, h, l, c, sp.structure(o, h, l, c, np.ones(len(c)), 2, 0.15, 20))
    assert len(z["kc"]) == 0                                   # the first ever break has no trend: skipped
    o, h, l, c = bars(zigzag())
    z = sp.order_blocks(o, h, l, c, sp.structure(o, h, l, c, np.ones(len(c)), 1, 0.15, 20))
    # 7: BOS up, last bearish candle is bar 5 (101 to 103.2). 9: CHoCH down, last bullish is bar 7. 12: bar 11.
    assert z["kc"].tolist() == [7, 9, 12] and z["side"].tolist() == [1, -1, -1]
    assert z["bot"].tolist() == [101, 102.2, 99.4] and z["top"].tolist() == [103.2, 105, 100.9]


def test_a_zone_that_price_is_already_inside_is_skipped():
    rows = zigzag()
    rows[6] = (103.9, 104.1, 101.4, 102.4)                     # bearish, pokes 0.1 above the swing high at 104
    rows[7] = (102.4, 104.2, 102.2, 104.05)                    # breaks it, but closes under the block's top
    o, h, l, c = bars(rows)
    st = sp.structure(o, h, l, c, np.ones(len(c)), 1, 0.15, 20)
    assert st["brk"][7] == 1 and st["ob"][7] == 6
    assert 7 not in sp.order_blocks(o, h, l, c, st)["kc"].tolist()


# ------------------------------------------------------------------ fair value gaps

def test_fvg_is_known_at_the_third_close():
    rows = [(100, 101, 99.5, 100.5), (100.5, 103, 100.4, 102.8), (102.8, 103.5, 101.6, 103)]
    z = sp.fair_value_gaps(*bars(rows))
    assert z["kc"].tolist() == [2] and z["side"].tolist() == [1]
    assert (z["bot"][0], z["top"][0]) == (101, 101.6)
    z = sp.fair_value_gaps(*bars(flip(rows)))
    assert z["kc"].tolist() == [2] and z["side"].tolist() == [-1]
    assert (z["bot"][0], z["top"][0]) == (98.4, 99)


def test_fvg_needs_a_gap_and_a_middle_candle_in_its_direction():
    touching = [(100, 101, 99.5, 100.5), (100.5, 103, 100.4, 102.8), (102.8, 103.5, 101, 103)]
    assert len(sp.fair_value_gaps(*bars(touching))["kc"]) == 0
    bearish_middle = [(100, 101, 99.5, 100.5), (103, 103.2, 101.5, 102), (102.8, 103.5, 101.6, 103)]
    assert len(sp.fair_value_gaps(*bars(bearish_middle))["kc"]) == 0


# ------------------------------------------------------------------ first touch of a zone

def touch(rows, kc=0, side=1, top=101.0, bot=100.0, age=100):
    _, h, l, c = bars(rows)
    return sp.first_touch(h, l, c, np.array([kc]), np.array([side]), np.array([top]), np.array([bot]), age)[0]


def test_first_touch_of_a_zone():
    away = (103, 103.5, 102.5, 103)
    assert touch([away, away, (103, 103.1, 100.9, 101.5), (101.5, 102, 100.5, 101.8)]) == 2
    assert touch([away, away, (103, 103.1, 99.5, 100.0)]) == 2              # closes on the far edge: still alive
    assert touch([away, away, (103, 103.1, 99.5, 99.9), (100, 102, 99.9, 101.5)]) == -1   # closed through it
    assert touch([away] * 5) == -1
    assert touch([away, away, away, (103, 103, 100.5, 102)], age=2) == -1   # too old
    assert touch([away, away, away, (103, 103, 100.5, 102)], age=3) == 3


def test_first_touch_of_a_bearish_zone():
    away = (97, 97.5, 96.5, 97)
    assert touch([away, away, (97, 100.4, 96.9, 98)], side=-1) == 2
    assert touch([away, away, (97, 101.5, 96.9, 101.2)], side=-1) == -1


# ------------------------------------------------------------------ session and day levels

def test_day_levels_are_swept_once_per_instance():
    h = np.array([10, 11.3, 11.4, 11.5, 11.6])
    l = np.array([9.5, 9.6, 9.6, 9.6, 9.6])
    c = np.array([9.8, 10.5, 10.4, 10.3, 10.2])
    lv = np.full((4, 5), np.nan)
    lv[2, :3] = 11.0                                           # yesterday's high
    lv[2, 3:] = 11.2                                           # a new day, a new level
    s = sp.level_sweeps(h, l, c, np.ones(5), lv, 0.15)
    assert s.tolist() == [0, -1, 0, -1, 0]


def test_two_levels_taken_by_one_bar_are_one_event_and_a_close_beyond_kills_the_level():
    h = np.array([10, 11.6, 12.5, 12.4])
    l = np.array([9.5, 9.6, 9.6, 9.6])
    c = np.array([9.8, 10.5, 12.2, 10.0])
    lv = np.full((4, 4), np.nan)
    lv[0], lv[2] = 11.0, 11.2                                  # Asia high and previous day high
    assert sp.level_sweeps(h, l, c, np.ones(4), lv, 0.15).tolist() == [0, -1, 0, 0]
    lv[2] = 12.0
    s = sp.level_sweeps(h, l, c, np.ones(4), lv, 0.15)
    assert s.tolist() == [0, -1, 0, 0]                         # bar 2 closed above 12: that level is gone


def test_a_bar_that_takes_both_sides_is_no_signal():
    h, l, c = np.array([10, 12.0]), np.array([9.5, 8.0]), np.array([9.8, 10.0])
    lv = np.full((4, 2), np.nan)
    lv[2], lv[3] = 11.0, 9.0
    assert sp.level_sweeps(h, l, c, np.ones(2), lv, 0.15).tolist() == [0, 0]


# ------------------------------------------------------------------ frames, filters, causality

def walk(days=70, seed=3, start="2015-03-02 00:00", vol=0.35, base=1200.0):
    """M1 random walk on weekdays (NY-like hours are not needed here)."""
    r = np.random.default_rng(seed)
    t = ts(start) + 60.0 * np.arange(days * 1440)
    keep = ((t // 86400 + 3) % 7) < 5
    t = t[keep]
    c = base + np.cumsum(r.normal(0, vol, len(t)))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + r.exponential(vol / 2, len(t))
    l = np.minimum(o, c) - r.exponential(vol / 2, len(t))
    return Market("SYN", t, o, h, l, c, np.full(len(t), 0.3), 100.0)


@pytest.fixture(scope="module")
def mkt():
    return walk()


def test_a_frame_knows_when_each_bar_closes(mkt):
    f = sp.frame(mkt, 15)
    assert f.first[1] == 15 and f.last[0] == 14
    assert f.h[4] == mkt.h[60:75].max() and f.c[4] == mkt.c[74]
    # 2015-03-02 is winter time: the bar 06:45-07:00 UTC closes at 02:00 New York
    k = int(np.flatnonzero(f.t == ts("2015-03-02 06:45"))[0])
    assert f.nymin[k] == 120
    assert f.kill[k] and not f.kill[k - 1]
    assert f.kill[k + 11] and not f.kill[k + 12]               # 04:45 in, 05:00 out


def test_trend_and_midpoint_come_from_the_last_closed_h4_bar(mkt):
    from gauntlet.market import resample
    from gauntlet.smc import h4_state
    f = sp.frame(mkt, 60)
    b4 = resample(mkt, 240)
    tr, sh, sl = h4_state(b4.h, b4.l, b4.c, 2)
    for k in (300, 301, 302, 303, 700):
        j = int(np.flatnonzero(b4.t + 4 * 3600 <= f.t[k] + 3600)[-1])
        assert f.trend[k] == tr[j]
        assert f.mid[k] == pytest.approx((sh[j] + sl[j]) / 2)
        assert f.sh[k] == sh[j] and f.sl[k] == sl[j]


@pytest.mark.parametrize("tf", [15, 60])
def test_events_do_not_peek(mkt, tf):
    no_peek(mkt, tf, 40_000)


@pytest.mark.parametrize("server", [False, True])
def test_h4_events_do_not_peek(server):
    from gauntlet.smc_placebo import random_market
    no_peek(random_market(1200, seed=4), 240, 1_000_000, server=server)


def test_broker_candles_open_at_the_new_york_close_in_winter_and_summer():
    n = 14 * 1440                                              # the clocks change on 2015-03-08
    t = ts("2015-03-02 00:00") + 60.0 * np.arange(n)
    x = 100 + np.cumsum(np.random.default_rng(2).normal(0, 0.05, n))
    m = Market("T", t, x, x + 0.1, x - 0.1, x, np.full(n, 0.1), 100.0)
    f = sp.frame(m, 240, server=True)
    opens = m.t[f.first[1:]]
    hour, winter = (opens % 86400 // 3600).astype(int), opens < ts("2015-03-08 07:00")
    assert set(hour[winter]) == {22, 2, 6, 10, 14, 18} and set(hour[~winter]) == {21, 1, 5, 9, 13, 17}
    assert set(f.nymin.tolist()) == {60, 300, 540, 780, 1020, 1260}
    for k in (12, 30, 60):                                     # 4, 7 and 12 March
        a, b = f.first[k], f.last[k] + 1
        assert f.h[k] == m.h[a:b].max() and f.l[k] == m.l[a:b].min() and f.o[k] == m.o[a] and f.c[k] == m.c[b - 1]
        day = m.t[a:b]                                         # yesterday = the last full New York close to close
        assert f.levels[2, k] == m.h[(m.t >= day_open(day[0]) - 86400) & (m.t < day_open(day[0]))].max()


def day_open(t):
    """17:00 New York at or before t, away from the day the clocks change."""
    off = 22 if t < ts("2015-03-08 07:00") else 21
    return (t - off * 3600) // 86400 * 86400 + off * 3600


def no_peek(mkt, tf, k0, **kw):
    f1 = sp.frame(mkt, tf, **kw)
    r = np.random.default_rng(9)
    o, h, l, c = (x.copy() for x in (mkt.o, mkt.h, mkt.l, mkt.c))
    shock = np.cumsum(r.normal(0, 2, len(c) - k0))
    for a in (o, h, l, c):
        a[k0:] += shock
    f2 = sp.frame(mkt.with_prices(o, h, l, c), tf, **kw)
    kb = int(np.searchsorted(f1.last, k0))                     # first bar touched by the change
    e1, e2 = sp.events(f1), sp.events(f2)
    assert set(e1) == set(sp.TRIGGERS)
    for name in sp.TRIGGERS:
        a, b = e1[name], e2[name]
        ma, mb = a.k < kb, b.k < kb
        assert ma.sum() > 10, name
        for col in ("k", "side", "kc", "top", "bot"):
            assert np.array_equal(getattr(a, col)[ma], getattr(b, col)[mb], equal_nan=True), (name, col)
    for col in ("trend", "mid", "kill", "atr"):
        assert np.array_equal(getattr(f1, col)[:kb], getattr(f2, col)[:kb], equal_nan=True), col


def test_zone_events_are_unique_per_bar_and_side(mkt):
    e = sp.events(sp.frame(mkt, 15))
    for name in sp.TRIGGERS:
        pairs = set(zip(e[name].k.tolist(), e[name].side.tolist()))
        assert len(pairs) == len(e[name].k), name
        assert np.all(np.diff(e[name].k) >= 0)


def test_filter_flags(mkt):
    f = sp.frame(mkt, 60)
    k = np.array([500, 501, 700])
    for side in (1, -1):
        s = np.full(3, side)
        fl = sp.filter_flags(f, k, s)
        assert np.array_equal(fl["trend"], (f.trend[k] == side).astype(float))
        assert np.array_equal(fl["discount"], (side * (f.mid[k] - f.c[k]) > 0).astype(float))
        assert np.array_equal(fl["killzone"], f.kill[k].astype(float))


def test_filter_flags_are_unknown_before_the_h4_range_exists(mkt):
    f = sp.frame(mkt, 60)
    fl = sp.filter_flags(f, np.array([2]), np.array([1]))
    assert np.isnan(fl["discount"][0]) and np.isnan(fl["trend"][0])
