"""Tests of ideas.py (round 3). Hand-made and synthetic bars; real train data only for the engine equality check."""
import json

import numpy as np
import pandas as pd
import pytest

import engine
import evaluate as ev
import ideas
import search as se
from test_engine import LEG

FLAT = (100, 100.5, 99.5, 100)  # hourly range 1, so U is exactly 1 on quiet data


def to_m1(x, sp=0.0):
    x = x.astype(float)
    return x.assign(ao=x.o + sp, ah=x.h + sp, al=x.l + sp, ac=x.c + sp, sp=sp, n=1)


def flat(start="2023-03-13", end="2023-03-18", freq="15min", puts=(), price=100.0):
    """Flat bars (one row per bar); puts = (time, zone, (o, h, l, c)) overrides."""
    idx = pd.date_range(start, end, freq=freq, name="t", inclusive="left")
    x = pd.DataFrame(dict(o=price, h=price + .5, l=price - .5, c=price), idx)
    for when, zone, candle in puts:
        t = pd.Timestamp(when).tz_localize(zone).tz_convert("UTC").tz_localize(None)
        x.loc[t] = candle
    return to_m1(x)


def utc(when, zone="UTC"):
    return pd.Timestamp(when).tz_localize(zone).tz_convert("UTC").tz_localize(None)


def fired(m1, name, tf=15):
    """[(open time of the signal bar, direction)] of one event."""
    e = ideas.events(m1, tf)
    e = e[e.event == name]
    start = engine.bars(m1, tf).index
    return [(start[t], s) for t, s in zip(e.t, e.s)]


NYZ, LDN = "America/New_York", "Europe/London"


def test_entry_row_is_first_row_after_the_signal_bar():
    m1 = flat(puts=[("2023-03-14 12:00", "UTC", (100, 102, 99.5, 101.5))])
    e = ideas.events(m1, 15)
    e = e[e.event == "MOVE30"]
    assert e.row.iloc[0] == m1.index.get_loc(utc("2023-03-14 12:15")) and e.U.iloc[0] == 1 and e.t.iloc[0] == e.row.iloc[0] - 1


def test_moves_fire_on_the_bar_that_completes_them():
    ramp = [(f"2023-03-14 {12 + i // 4:02d}:{i % 4 * 15:02d}", "UTC", (100 + .2 * i, 100.3 + .2 * (i + 1), 99.9 + .2 * i, 100 + .2 * (i + 1)))
            for i in range(8)]  # +0.2 per bar, 1.6 after 2 hours
    m1 = flat(puts=ramp)
    assert [f for f in fired(m1, "MOVE30") if f[0] < utc("2023-03-14 14:00")] == []
    assert fired(m1, "MOVE120")[0] == (utc("2023-03-14 13:45"), 1)
    jump = flat(puts=[("2023-03-14 12:00", "UTC", (100, 100.6, 99.5, 100.6)), ("2023-03-14 12:15", "UTC", (100.6, 100.7, 98.9, 99))])
    assert fired(jump, "MOVE30")[0] == (utc("2023-03-14 12:15"), -1)  # -1.0 in 30 minutes, +0.6 was not enough


def test_two_deviation_close():
    m1 = flat(puts=[("2023-03-14 12:00", "UTC", (100, 100.5, 99.5, 100.3))])
    assert fired(m1, "BB20") == [(utc("2023-03-14 12:00"), 1)]


@pytest.mark.parametrize("name,zone,inside,out,late", [
    ("OR_LDN", LDN, "08:15", "09:00", "10:00"), ("OR_CMX", NYZ, "08:30", "09:15", "11:00"),
    ("OR_NYSE", NYZ, "09:45", "10:45", "11:30")])
def test_opening_ranges_use_their_own_clock_and_fire_once(name, zone, inside, out, late):
    day = "2023-03-14 "  # US summer time, London not yet
    wide = (day + inside, zone, (100, 102, 99, 100))
    up, down = (100, 103, 99.5, 102.5), (100, 100.5, 97, 98)
    inner = (100, 102, 99.5, 101.8)  # above the flat bars, inside the opening range
    m1 = flat(puts=[wide, (day + out, zone, up), (day + "09:30" if name != "OR_NYSE" else day + "10:15", zone, inner),
                    (str(utc(day + out, zone) + pd.Timedelta("15min")), "UTC", down)])
    assert fired(m1, name) == [(utc(day + out, zone), 1)]  # once, and not the later close below
    assert fired(flat(puts=[wide, (day + late, zone, up)]), name) == []  # window is over


def test_asia_break_and_sweep():
    asia = ("2023-03-13 22:00", NYZ, (100, 102, 98, 100))
    wick = ("2023-03-14 03:00", NYZ, (100, 103, 99.5, 101))
    close = ("2023-03-14 04:00", NYZ, (101, 103, 99.5, 102.5))
    m1 = flat(puts=[asia, wick, close, ("2023-03-14 05:00", NYZ, (101, 103, 99.5, 102.6))])
    day = lambda x: [f for f in x if f[0] < utc("2023-03-14 17:00", NYZ)]
    assert day(fired(m1, "ASIA_SWEEP")) == [(utc("2023-03-14 03:00", NYZ), 1)]
    assert day(fired(m1, "ASIA_BRK")) == [(utc("2023-03-14 04:00", NYZ), 1)]
    late = flat(puts=[asia, ("2023-03-14 11:00", NYZ, (101, 103, 99.5, 102.5))])
    assert day(fired(late, "ASIA_BRK")) == []


def test_yesterday_break_and_sweep():
    prior = ("2023-03-14 10:00", NYZ, (100, 102, 98, 100))
    wick = ("2023-03-14 19:00", NYZ, (100, 100.5, 97, 99))  # after 17:00 = next trading day
    close = ("2023-03-15 13:00", NYZ, (99, 99.5, 96, 97))
    m1 = flat(puts=[prior, wick, close])
    day = lambda x: [f for f in x if utc("2023-03-14 17:00", NYZ) <= f[0] < utc("2023-03-15 17:00", NYZ)]
    assert day(fired(m1, "YDAY_SWEEP")) == [(utc("2023-03-14 19:00", NYZ), -1)]
    assert day(fired(m1, "YDAY_BRK")) == [(utc("2023-03-15 13:00", NYZ), -1)]


def test_round_levels_need_two_quiet_hours():
    at = lambda t, o, c: (f"2023-03-14 {t}", "UTC", (o, max(o, c) + .2, min(o, c) - .2, c))
    m1 = flat(price=108.0, puts=[at("12:00", 108, 111), at("12:15", 111, 109), at("12:30", 108, 108),
                                 at("15:00", 108, 111), at("15:15", 111, 108)])
    assert fired(m1, "X10") == [(utc("2023-03-14 12:00"), 1), (utc("2023-03-14 15:00"), 1)]
    assert fired(m1, "X50") == []
    assert fired(flat(price=148.0, puts=[at("12:00", 148, 151)]), "X50")[0] == (utc("2023-03-14 12:00"), 1)


@pytest.mark.parametrize("name,hhmm", [("NEWS0830", "08:30"), ("NY1000", "10:00")])
def test_first_moving_bar_after_the_clock(name, hhmm):
    before = ("2023-03-14 08:15" if name == "NEWS0830" else "2023-03-14 09:45", NYZ, (100, 101, 99.9, 100.9))
    first = ("2023-03-14 10:30", NYZ, (100, 100.1, 99.3, 99.4))
    second = ("2023-03-14 11:00", NYZ, (100, 100.9, 99.9, 100.8))
    got = [f for f in fired(flat(puts=[before, first, second]), name) if f[0].day == 14]
    assert got == [(utc("2023-03-14 10:30", NYZ), -1)]


def test_quiet_range_break():
    g = np.random.default_rng(0)
    idx = pd.date_range("2023-03-13", "2023-03-18", freq="15min", name="t", inclusive="left")
    wide = g.uniform(1, 2, len(idx))
    wide[300:312] = .1  # 12 quiet bars
    x = pd.DataFrame(dict(o=100.0, h=100 + wide, l=100 - wide, c=100.0), idx)
    x.iloc[312] = (100, 100.5, 99.9, 100.4)
    x.iloc[313] = (100.4, 101, 100.3, 100.9)  # also outside, but the same range already broke
    got = [f for f in fired(to_m1(x), "QUIET_BRK") if idx[290] <= f[0] <= idx[330]]
    assert got == [(idx[312], 1)]


def test_big_bar_closing_in_its_outer_quarter():
    m1 = flat(puts=[("2023-03-14 12:00", "UTC", (100, 103, 99.8, 102.5)), ("2023-03-15 12:00", "UTC", (100, 103, 99.8, 101.5)),
                    ("2023-03-16 12:00", "UTC", (100, 100.2, 97, 97.2))])
    assert fired(m1, "BIG_BAR") == [(utc("2023-03-14 12:00"), 1), (utc("2023-03-16 12:00"), -1)]


def walk_m1(seed, days=25, start="2023-03-01", sd=0.3, weekends=True):
    g = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=days * 1440, freq="1min", name="t")
    if weekends:
        idx = idx[~((idx.day_of_week == 5) | ((idx.day_of_week == 4) & (idx.hour >= 22)) | ((idx.day_of_week == 6) & (idx.hour < 22)))]
    n = len(idx)
    c = 2000 + np.cumsum(g.normal(0, sd, n))
    o = np.r_[c[0], c[:-1]]
    x = pd.DataFrame(dict(o=o, h=np.maximum(o, c) + g.exponential(sd / 2, n), l=np.minimum(o, c) - g.exponential(sd / 2, n), c=c), idx)
    return to_m1(x, sp=0.2)


def test_rejection_and_swing_events_are_the_engine_signals():
    m1 = walk_m1(1)
    e = ideas.events(m1, 5)
    _, d = engine.detect(engine.bars(m1, 5), m1, 5)
    rej = d["rej"].merge(d["zones"], on="zid")
    for kind in ("OB", "FVG", "BB", "IFVG"):
        r = rej[rej.kind == kind]
        want = r.groupby("bar").d.agg(["min", "max"])
        want = want[(want["min"] == want["max"]) & (want.index + 1 < len(d["bars"])) & (want.index > 200)]  # both ways on one bar = no signal; U needs 14 hours
        got = e[(e.event == "REJ_" + kind) & e.t.isin(want.index)]
        assert len(want) > 10 and list(got.t) == list(want.index) and list(got.s) == list(want["min"])
        assert (e.event == "REJ_" + kind).sum() <= len(want)
    got = e[e.event == "SWEEP_SWING"]
    low, high = d["bars"].sweepLow.to_numpy() & 1, d["bars"].sweepHigh.to_numpy() & 1
    assert len(got) > 100 and (np.where(got.s < 0, low[got.t], high[got.t]) == 1).all() and not (low & high)[got.t].any()


def test_rejection_of_a_hand_made_order_block():
    reject = (103.8, 104, 97.5, 101)
    pre = [(100, 100.5, 99.5, 100)] * 200
    idx = pd.date_range("2023-03-13", periods=len(pre) + len(LEG) + 2, freq="5min", name="t")
    x = pd.DataFrame(pre + LEG + [reject, FLAT], idx, columns=list("ohlc"))
    got = fired(to_m1(x), "REJ_OB", 5)
    assert got == [(idx[len(pre) + len(LEG)], 1)]


def test_clock_events():
    m1 = flat("2023-03-11")
    later = lambda e, x, name: e[(e.event == name) & (x.index[e.row] >= utc("2023-03-13"))]
    e = ideas.events(m1, 15)
    h = later(e, m1, "H09")
    assert (m1.index[h.row] == pd.DatetimeIndex([utc(f"2023-03-{d} 09:00", NYZ) for d in range(13, 18)])).all()
    start = engine.bars(m1, 15).index
    assert start[h.t.iloc[0]] == utc("2023-03-13 08:45", NYZ) and (h.s == 1).all() and (h.hour == 9).all()
    assert not ideas.events(m1, 5).event.str.match(r"H\d\d").any()
    daily = m1[m1.index.tz_localize("UTC").tz_convert(NYZ).hour != 17]  # daily break: H18 is taken at the reopening
    e = ideas.events(daily, 15)
    h = later(e, daily, "H18")
    assert len(h) == 5 and engine.bars(daily, 15).index[h.t.iloc[0]] == utc("2023-03-13 16:45", NYZ)
    assert not (e.event == "H17").any()  # nothing within 5 minutes of 17:00


def test_context_is_the_last_closed_value():
    m1 = walk_m1(3, days=60, start="2023-01-02")
    e = ideas.events(m1, 15)
    r = e[e.event == "H12"].iloc[-1]
    b = engine.bars(m1, 15)
    end = b.index[r.t] + pd.Timedelta("15min")
    hb = engine.bars(m1[m1.index < end], 60)
    atr = engine.wilder_atr(hb.h.to_numpy(), hb.l.to_numpy(), hb.c.to_numpy())
    assert r.U == atr[-1] and r.vol == pytest.approx(atr[-1] / np.median(atr[-480:]))
    ny = m1.index.tz_localize("UTC").tz_convert(NYZ).tz_localize(None) + pd.Timedelta("7h")
    now = end.tz_localize("UTC").tz_convert(NYZ).tz_localize(None) + pd.Timedelta("7h")
    closed = m1.c[ny.floor("4h") + pd.Timedelta("4h") <= now]
    c4 = closed.groupby(ny.floor("4h")[: len(closed)]).last()
    assert r.h4 == np.sign(c4.iloc[-1] - c4.ewm(span=20, adjust=False).mean().iloc[-1])
    days = m1.c.groupby(ny.normalize()).last()
    days = days[days.index < now.normalize()]
    assert r.day_trend == np.sign(days.iloc[-1] - days.iloc[-20:].mean())
    assert r.opn == np.sign(b.c.iloc[r.t] - m1.o[ny.normalize() == now.normalize()].iloc[0])


def test_signals_do_not_change_when_the_future_is_cut():
    m1 = walk_m1(4, days=40)
    for tf in (5, 15):
        full = ideas.events(m1, tf)
        assert set(full.event) >= set(ideas.PRICE) - {"X50"}
        for cut in np.random.default_rng(5).integers(len(m1) // 3, len(m1), 4):
            got = ideas.events(m1.iloc[:cut], tf)
            pd.testing.assert_frame_equal(full[full.row < cut].reset_index(drop=True), got.reset_index(drop=True))


def test_filter_sets_and_exits():
    assert len(ideas.FSETS) == 69 and len(set(ideas.FSETS)) == 69
    assert len(ideas.EXITS) == 24 and len(ideas.PRICE) == 21 and len(ideas.COMBOS) == 132
    assert len(ideas.COMBOS) * len(ideas.FSETS) * len(ideas.EXITS) == 218_592


def test_filter_bits_are_relative_to_the_trade():
    x = pd.DataFrame(dict(vol=[1.3], h4=[1], day_trend=[-1], opn=[0], hour=[2]))
    on = lambda d: {k for k, b in ideas.BIT.items() if ideas.bits(x, np.array([d]))[0] & b}
    assert on(1) == {"HI", "H4_WITH", "D_AGAINST", "T02"} and on(-1) == {"HI", "H4_AGAINST", "D_WITH", "T02"}
    hours = ideas.bits(pd.DataFrame(dict(vol=1.0, h4=0, day_trend=0, opn=0, hour=range(24))), np.ones(24, int))
    names = [next((k for k, b in ideas.BIT.items() if v & b), None) for v in hours]
    assert names == ["T18"] * 2 + ["T02"] * 6 + ["T08"] * 4 + ["T12"] * 5 + [None] + ["T18"] * 6


def one(m1, row, d=1, U=1.0, stop=0.75, target=1.0, limit=120):
    R, x = ideas.resolve(m1, np.array([row]), np.array([d]), np.array([U]))
    k = ideas.EXITS.index((stop, target, limit))
    return R[0, k], x[0, k]


def mins(rows, start="2023-03-07 08:00", sp=0.0):
    idx = pd.date_range(start, periods=len(rows), freq="1min", name="t")
    return to_m1(pd.DataFrame(rows, idx, columns=list("ohlc")), sp)


def test_exit_rules():
    q = (100, 100.2, 99.9, 100)
    assert one(mins([(100, 102, 98, 100)]), 0) == (-1, 0)  # stop and target in one minute
    assert one(mins([q, (100, 101, 100, 101)]), 0) == (1, 1)
    assert one(mins([q, (98, 98.5, 97, 98)]), 0)[0] == pytest.approx(-2 / .75)  # gap fills at the open
    assert np.isnan(one(mins([q] * 10), 0)[0])  # data ends first
    long = mins([q] * 29 + [(100, 100.2, 99.9, 100.1)] + [(100.3, 100.4, 100.2, 100.3)] * 100)
    assert one(long, 0, limit=30, target=0) == (pytest.approx(.3 / .75), 30)  # open of the first row at the limit
    assert np.isnan(one(mins([(100, 100.2, 99.9, 100)] * 5, sp=.2), 0)[0])  # cost gate 0.2 > 0.2 * 0.75
    short = mins([q, (100, 100.9, 99.2, 100)], sp=.1)
    assert one(short, 0, d=-1)[0] == pytest.approx((99.95 - 100.75) / .75)


def test_short_is_the_mirror_of_long():
    m1 = walk_m1(6, days=10)
    mirror = to_m1(pd.DataFrame(dict(o=4000 - m1.ao, h=4000 - m1.al, l=4000 - m1.ah, c=4000 - m1.ac)), sp=0.2)
    rows = np.random.default_rng(1).integers(0, len(m1), 300)
    U = np.full(300, 3.0)
    a = ideas.resolve(m1, rows, np.full(300, -1), U)
    b = ideas.resolve(mirror, rows, np.full(300, 1), U)
    assert np.allclose(a[0], b[0], equal_nan=True, atol=1e-9) and (a[1] == b[1]).all()


def test_resolver_equals_the_engine_on_real_train_entries(monkeypatch):
    try:
        m1 = engine.load("XAUUSDm", "2023-01-01", "2023-06-30")
    except FileNotFoundError:
        pytest.skip("no XAUUSDm train bars in SMC_DATA")
    g = np.random.default_rng(7)
    e = ideas.events(m1, 15)
    rows = e.row.to_numpy()[g.integers(0, len(e), 500)]
    ny = m1.index.tz_localize("UTC").tz_convert(NYZ)
    friday = np.flatnonzero((ny.day_of_week == 4) & (ny.hour >= 15))
    rows = np.r_[rows, g.choice(friday, 100), np.arange(len(m1) - 30, len(m1))]
    d = g.choice([-1, 1], len(rows))
    U = e.U.to_numpy()[g.integers(0, len(e), len(rows))]
    sp = m1.sp.to_numpy()[rows]
    price = np.where(d > 0, m1.ao.to_numpy()[rows] + .5 * sp, m1.o.to_numpy()[rows] - .5 * sp)
    t = pd.DataFrame(dict(d=d, row=rows, t_entry=m1.index[rows], price=price, at_open=True, sp=sp,
                          stop_ZONE=price - d * .75 * U, stop_SWEEP=price - d * 1.5 * U))
    monkeypatch.setattr(engine, "TARGETS", ("1R", "2R"))
    want = engine.outcomes(t, m1)
    R, x = ideas.resolve(m1, rows, d, U)
    for name, stop in (("ZONE", .75), ("SWEEP", 1.5)):
        for target in (1, 2):
            k = ideas.EXITS.index((stop, target, 120))
            a = want[f"R_{name}_{target}R"].to_numpy()
            done = ~np.isnan(a)
            assert done.sum() > 300 and (np.isnan(R[:, k]) == ~done).all()
            assert np.abs(R[done, k] - a[done]).max() < 1e-9
            assert (m1.index[x[done, k]] == pd.DatetimeIndex(want[f"x_{name}_{target}R"][done])).all()


def test_one_open_trade_and_follow_fade_mirror_in_tally():
    m1 = walk_m1(8, days=10)
    base = dict(event="MOVE30", U=3.0, vol=1.3, h4=1, day_trend=-1, opn=1, hour=9)
    x = pd.DataFrame([dict(base, t=i, s=1, row=r) for i, r in enumerate((100, 101, 3000))])
    a, groups = ideas.tally(m1, {15: x}, 2023)
    g = groups.index(("MOVE30", "follow", 15, ""))
    k = ideas.EXITS.index((1.5, 0, 120))
    R, out = ideas.resolve(m1, x.row.to_numpy(), np.ones(3, int), x.U.to_numpy())
    assert out[0, k] > 101  # the second signal falls inside the first trade
    assert a[g, k, :, 0].sum() == 2 and a[g, k, :, 2].sum() - a[g, k, :, 3].sum() == pytest.approx(R[[0, 2], k].sum())
    b, _ = ideas.tally(m1, {15: x.assign(s=-1)}, 2023)
    for names in ("", "H4_WITH", "HI+D_AGAINST"):
        for k in range(24):
            assert np.array_equal(a[groups.index(("MOVE30", "follow", 15, names)), k], b[groups.index(("MOVE30", "fade", 15, names)), k])
    assert a[groups.index(("MOVE30", "fade", 15, "H4_WITH"))].sum() == 0 and a[groups.index(("MOVE30", "fade", 15, "H4_AGAINST"))].sum() > 0


def test_noise_gives_a_failing_round():
    m1 = walk_m1(9, days=4 * 365, start="2022-01-03", sd=0.3)
    g = np.random.default_rng(10)
    names = ["MOVE30", "BB20", "X10", "BIG_BAR", "REJ_OB", "H09"]

    def fake(n):
        row = np.sort(g.integers(0, len(m1), n))
        return pd.DataFrame(dict(event=g.choice(names, n), t=np.arange(n), s=g.choice([-1, 1], n), row=row, U=3.0, vol=g.uniform(.5, 1.5, n),
                                 h4=g.choice([-1, 1], n), day_trend=g.choice([-1, 1], n), opn=g.choice([-1, 1], n), hour=g.integers(0, 24, n)))

    res, d = ideas.judge_space(*ideas.tally(m1, {15: fake(8000)}, 2022))
    assert res["cells_in_space"] == 218_592 and res["cells"] > 1000 and not res["stands"]


def test_freeze_takes_the_highest_win_rate_near_the_best_t_one_per_event():
    base = dict(side="follow", tf=5, filters="", stop=.75, target=1.0, limit=30, n=300, mean_R=.1, pf=1.2, years_pos=3)
    d = pd.DataFrame([dict(base, event="A", t=4.0, win=.50), dict(base, event="B", t=3.7, win=.60), dict(base, event="B", t=3.0, win=.90),
                      dict(base, event="C", t=3.5, win=.95), dict(base, event="D", t=1.0, win=.99), dict(base, event="E", t=9.0, win=.9, years_pos=2)])
    f = ideas.freeze(d)
    assert [c[0] for c in f] == ["B", "A", "C"]
    assert f[0] == ["B", "follow", 5, "", .75, 1.0, 30]


@pytest.fixture
def sealed(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "OUT", tmp_path)
    monkeypatch.setattr(ev, "SRC", tmp_path)
    monkeypatch.setattr(ev, "trial_sharpes", lambda: (np.zeros(3), 3))

    def closed(*a):
        raise AssertionError("hidden data was loaded")

    monkeypatch.setattr(engine, "load", closed)
    seen = []
    monkeypatch.setattr(ideas, "judge", lambda cells, period, sharpes: seen.append((period, cells)) or
                        [dict(cell=c, verdict="survived") for c in cells])
    return tmp_path, seen


CELL = ["MOVE30", "follow", 5, "", .75, 1.0, 30]


def test_hidden_is_sealed(sealed):
    out, seen = sealed
    for content in (None, "[]"):
        if content:
            (out / "frozen3.json").write_text(content)
        with pytest.raises(SystemExit):
            ideas.main("hidden")
    (out / "round1.json").write_text(json.dumps(dict(period="h1", cells=[])))
    (out / "round3_pbo.json").write_text("{}")
    (out / "frozen3.json").write_text(json.dumps([CELL]))
    ideas.main("hidden")
    res = json.loads((out / "round3.json").read_text())
    assert seen == [("h2", [CELL])] and res["period"] == "h2" and res["trials"] == 936 + 321_120 + 218_592
    with pytest.raises(SystemExit):
        ideas.main("hidden")
    with pytest.raises(SystemExit):
        ideas.main("search")  # never re-freeze after the chunk was opened
    assert len(seen) == 1


def test_final_is_sealed(sealed):
    out, seen = sealed
    with pytest.raises(SystemExit):
        ideas.main("final")
    (out / "round3.json").write_text(json.dumps(dict(period="h1", cells=[dict(cell=CELL, verdict="unproven")])))
    with pytest.raises(SystemExit):
        ideas.main("final")
    other = ["BB20"] + CELL[1:]
    (out / "round3.json").write_text(json.dumps(dict(period="h1", cells=[dict(cell=CELL, verdict="rejected"),
                                                                        dict(cell=other, verdict="survived"), dict(cell=CELL, verdict="survived")])))
    ideas.main("final")
    assert seen == [("final", [other])]
    with pytest.raises(SystemExit):
        ideas.main("final")
    assert len(seen) == 1


def test_judge_on_made_up_data(monkeypatch):
    m1 = walk_m1(11, days=60, start="2023-01-02")
    loads = []
    monkeypatch.setattr(engine, "load", lambda sym, a, z: loads.append((a, z)) or m1)
    res = ideas.judge([["MOVE30", "fade", 15, "H4_WITH", 1.5, 0.0, 60]], "h1", np.random.default_rng(0).normal(0, .03, 50))[0]
    assert loads == [(pd.Timestamp("2017-01-01"), pd.Timestamp("2018-12-31 23:59:59.999999"))]
    assert res["n"] > 20 and {"win", "mean_R", "pf", "lower", "random95", "random_mean", "dsr", "dsr_q5", "verdict"} <= set(res)
    assert res["random_mean"] < 0.3 and res["verdict"] in ("unproven", "rejected")
    json.dumps(res, default=float)


@pytest.mark.parametrize("stands", [True, False])
def test_search_writes_a_freeze_only_when_the_round_stands(tmp_path, monkeypatch, stands):
    monkeypatch.setattr(ev, "OUT", tmp_path)
    monkeypatch.setattr(ev, "SRC", tmp_path / "src")
    monkeypatch.setattr(engine, "load", lambda sym, a, z: None if (a, z) == ("2022-01-01", "2025-12-31") else pytest.fail("wrong dates"))
    monkeypatch.setattr(ideas, "events", lambda m1, tf: None)
    monkeypatch.setattr(ideas, "tally", lambda m1, files, year: (None, None))
    d = pd.DataFrame([dict(event="A", side="follow", tf=5, filters="", stop=.75, target=1.0, limit=30, n=300, mean_R=.1, pf=1.2,
                           years_pos=3, t=4.0, win=.5)])
    monkeypatch.setattr(ideas, "judge_space", lambda a, g: (dict(cells_in_space=218_592, stands=stands), d))
    (tmp_path / "frozen3.json").write_text("[1]")
    ideas.main("search")
    assert json.loads((tmp_path / "round3_pbo.json").read_text())["stands"] == stands
    assert len(pd.read_csv(tmp_path / "round3_top200.csv")) == 1
    assert (tmp_path / "src" / "round3_grid.pkl").exists() == stands and (tmp_path / "frozen3.json").exists() == stands
    if stands:
        assert json.loads((tmp_path / "frozen3.json").read_text()) == [["A", "follow", 5, "", .75, 1.0, 30]]
