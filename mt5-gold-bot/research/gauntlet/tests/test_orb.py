"""Hand-computed answers for the pre-market box breakout engine (gauntlet/orb.py)."""
import datetime as dt

import numpy as np
import pytest

from gauntlet import orb
from gauntlet.market import Market

SP = 1.0


def day(box=(100.0, 110.0), base=105.0):
    """A quiet session: flat at `base`, box touched in the first two minutes."""
    o = np.full(orb.NB, base)
    h, l, c = o.copy(), o.copy(), o.copy()
    l[0], h[1] = box
    return o, h, l, c


def flat_from(a, i, px):
    for x in a:
        x[i:] = px


def ses(*days, spr=SP, ema=0):
    O, H, L, C = (np.array([d[k] for d in days]) for k in range(4))
    return orb.Sessions("T", np.arange(len(days)), O, H, L, C, np.full(O.shape, spr), np.full(O.shape, float(ema)), {})


def one(d, **kw):
    kw.setdefault("slip", 0.0)
    return orb.run(ses(d), **kw)[0]


def test_first_m5_close_outside_the_box_and_long_costs():
    d = day()
    flat_from(d, 33, 112.0)                       # 09:33: closes above 110 before the 09:35 read
    r = one(d)
    assert r[0] == 35 and r[1] == 1 and r[2] == 35
    assert r[4] == 113.0 and r[5] == 100.0 and r[6] == 13.0      # bought at the ask
    assert r[9] == 3 and r[8] == pytest.approx(-1.0 / 13.0)     # flat day, only the spread is lost


def test_only_the_m5_close_counts_not_the_minute_in_between():
    d = day()
    d[3][32] = d[1][32] = 112.0                    # a one-minute close outside at 09:32, back inside at 09:34
    r = one(d)
    assert r[1] == 0
    flat_from(d, 36, 112.0)                       # next M5 close is read at 09:40
    assert one(d)[0] == 40


def test_no_break_until_1030_means_no_trade():
    d = day()
    flat_from(d, 90, 120.0)                       # first outside close is the 10:30 minute itself, read after 10:30
    assert one(d)[1] == 0
    d = day()
    flat_from(d, 89, 120.0)                       # 10:29 close, read at 10:30 inclusive
    assert one(d)[0] == 90


def test_short_is_stopped_on_the_ask_and_pays_the_spread():
    d = day()
    flat_from(d, 33, 95.0)
    d[1][50] = 109.2                               # ask 110.2 crosses the stop at 110, bid never does
    r = one(d)
    assert r[1] == -1 and r[4] == 95.0 and r[5] == 110.0 and r[6] == 15.0
    assert r[9] == 1 and r[3] == 50 and r[8] == pytest.approx(-1.0)


def test_target_three_r_and_stop_wins_a_tie():
    d = day()
    flat_from(d, 33, 112.0)
    tgt = 113.0 + 39.0
    d[1][60] = tgt
    r = one(d)
    assert r[9] == 2 and r[8] == pytest.approx(3.0) and r[3] == 60
    d[2][60] = 99.0                                # same minute also trades through the stop
    r = one(d)
    assert r[9] == 1 and r[8] == pytest.approx(-1.0)


def test_gaps_fill_the_stop_at_the_open_and_the_target_at_the_target():
    d = day()
    flat_from(d, 33, 112.0)
    flat_from(d, 70, 90.0)
    r = one(d)
    assert r[9] == 1 and r[7] == 90.0 and r[8] == pytest.approx(-23.0 / 13.0)
    d = day()
    flat_from(d, 33, 112.0)
    flat_from(d, 70, 200.0)
    r = one(d)
    assert r[9] == 2 and r[8] == pytest.approx(3.0)


def test_slip_is_paid_on_every_market_fill_but_not_on_the_target():
    d = day()
    flat_from(d, 33, 112.0)
    r = one(d, slip=0.5)
    assert r[4] == 113.5 and r[8] == pytest.approx((111.5 - 113.5) / 13.5)
    d[1][60] = 500.0
    r = one(d, slip=0.5)
    assert r[9] == 2 and r[8] == pytest.approx(3.0)


def test_flat_at_1555_open_ignores_the_last_bar_range():
    d = day()
    flat_from(d, 33, 112.0)
    d[1][-1], d[2][-1] = 1000.0, 1.0
    r = one(d)
    assert r[9] == 3 and r[3] == orb.NB - 1 and r[7] == 112.0


def test_delay_moves_the_entry_minute():
    d = day()
    flat_from(d, 33, 112.0)
    d[0][36] = 115.0
    r = one(d, delay=1)
    assert r[2] == 36 and r[4] == 116.0


def test_limit_needs_strict_penetration_and_no_profit_on_the_fill_minute():
    d = day()
    flat_from(d, 33, 112.0)
    d[2][40] = 109.0                               # ask 110.0 only touches the edge
    assert one(d, style="L")[9] == 4
    d[2][41] = 108.5
    d[1][41] = 200.0                               # target range in the same minute does not count
    r = one(d, style="L")
    assert r[2] == 41 and r[4] == 110.0 and r[6] == 10.0 and r[9] == 3


def test_confirmation_entry_and_its_cancellation():
    d = day()
    flat_from(d, 33, 112.0)
    d[2][42], d[0][42], d[3][42], d[1][42] = 109.5, 110.5, 111.5, 111.5
    r = one(d, style="C")
    assert r[2] == 43 and r[4] == 113.0
    d[2][39] = 100.0                               # opposite edge trades first
    assert one(d, style="C")[9] == 5


def test_forced_sides_keep_the_minute_and_the_stop_distance():
    d = day()
    flat_from(d, 33, 112.0)
    r = one(d, force=2)
    assert r[1] == -1 and r[2] == 35 and r[4] == 112.0 and r[5] == 125.0 and r[6] == 13.0
    r = one(d, force=1)
    assert r[1] == 1 and r[5] == 100.0
    r = one(d, force=-1)
    assert r[1] == -1 and r[8] == pytest.approx(-1.0 / 13.0)


def test_trend_filter_skips_the_day_instead_of_waiting():
    d = day()
    flat_from(d, 33, 112.0)
    assert orb.run(ses(d, ema=-1), ema=True, slip=0.0)[0][1] == 0
    assert orb.run(ses(d, ema=1), ema=True, slip=0.0)[0][1] == 1


def test_future_bars_never_change_the_past():
    r = np.random.default_rng(1)
    days = []
    for _ in range(40):
        c = 100 + np.cumsum(r.normal(0, 0.3, orb.NB))
        o = np.concatenate([[100.0], c[:-1]])
        days.append((o, np.maximum(o, c) + 0.1, np.minimum(o, c) - 0.1, c))
    a = orb.run(ses(*days, spr=0.05), slip=0.01)
    for k in (60, 120, 300):
        alt = [tuple(np.concatenate([x[:k], x[k:] + 7.0]) for x in d) for d in days]
        b = orb.run(ses(*alt, spr=0.05), slip=0.01)
        same = orb.filled(a) & (a[:, 3] < k)
        np.testing.assert_allclose(a[same], b[same])
        early = (a[:, 0] > 0) & (a[:, 0] <= k)
        np.testing.assert_array_equal(a[early][:, :2], b[early][:, :2])


def test_calendar_matches_the_published_list():
    ref = """2024-07-03 2024-07-04 2024-09-02 2024-11-28 2024-11-29 2024-12-24 2024-12-25 2025-01-01 2025-01-09
    2025-01-20 2025-02-17 2025-04-18 2025-05-26 2025-06-19 2025-07-03 2025-07-04 2025-09-01 2025-11-27 2025-11-28
    2025-12-24 2025-12-25 2026-01-01 2026-01-19 2026-02-16 2026-04-03 2026-05-25 2026-06-19 2026-07-03 2026-09-07"""
    mine = set().union(*(orb.nyse_closed_or_short(y) for y in (2024, 2025, 2026)))
    got = {d.isoformat() for d in mine if dt.date(2024, 7, 1) <= d <= dt.date(2026, 10, 9)}
    assert got == set(ref.split())
    y16 = {d.isoformat() for y in range(2016, 2024) for d in orb.nyse_closed_or_short(y)}
    for d in ("2018-12-05", "2016-03-25", "2017-07-03", "2021-12-24", "2022-06-20", "2022-12-26", "2023-01-02"):
        assert d in y16
    assert "2021-12-31" not in y16 and "2022-01-01" not in y16 and "2021-06-18" not in y16


def _feed(days, drop=()):
    """M1 market built from NY wall-clock minutes 09:00-15:55 of the given dates."""
    from zoneinfo import ZoneInfo
    ts = []
    for d in days:
        t0 = dt.datetime(*d, 9, 0, tzinfo=ZoneInfo("America/New_York")).timestamp()
        ts += [t0 + 60 * k for k in range(orb.NB) if (d, k) not in drop]
    t = np.array(ts, float)
    p = 100 + np.arange(len(t)) * 0.01
    return Market("T", t, p, p + 0.5, p - 0.5, p + 0.1, np.full(len(t), 0.2), 1.0)


def test_sessions_follow_new_york_time_and_fill_small_holes():
    summer, winter, holiday = (2023, 7, 11), (2023, 12, 12), (2023, 7, 4)
    m = _feed([holiday, summer, winter], drop={(summer, 100), (summer, 101)})
    s = orb.sessions(m)
    assert [str(x) for x in s.dates] == ["2023-07-11", "2023-12-12"]
    assert s.dropped["closed_or_short"] == 1
    assert s.o[0, 100] == s.c[0, 99] == s.h[0, 101] == s.l[0, 100]
    assert s.o[0, 102] != s.c[0, 99]
    m = _feed([summer, winter], drop={(summer, k) for k in range(100, 111)})
    s = orb.sessions(m)
    assert len(s) == 1 and s.dropped["incomplete"] == 1
