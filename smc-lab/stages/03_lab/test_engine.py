import numpy as np
import pandas as pd
import pytest

import engine

FLAT = (100, 100.5, 99.5, 100)


def m1_of(candles, start="2023-03-07 08:00", sp=0.0, freq="5min"):
    o, h, l, c = (np.array(v, float) for v in zip(*candles))
    idx = pd.date_range(start, periods=len(o), freq=freq, name="t")
    return pd.DataFrame(dict(o=o, h=h, l=l, c=c, ao=o + sp, ah=h + sp, al=l + sp, ac=c + sp, sp=sp, n=1), idx)


def run(candles):
    m1 = m1_of(candles)
    return engine.detect(engine.bars(m1, 5), m1, 5)


# pivot high 103 at bar 20, bearish origin bar 27, close above 103 at bar 30, zones born at 31
LEG = [FLAT] * 20 + [(100, 103, 99.8, 100)] + [FLAT] * 5 + [
    (100, 100.2, 98, 98.2), (98.2, 98.4, 97, 97.5), (97.5, 99, 97.4, 98.9), (98.9, 101, 99.2, 100.9),
    (100.9, 104, 100.5, 103.5), (103.5, 104, 102, 103.8)]


def zone(ev, kind, d=1):
    z = ev["zones"]
    return z[(z.kind == kind) & (z.d == d)].iloc[0]


def test_pivot_tie_keeps_the_first():
    x = np.array([1, 1, 1, 1, 1, 5, 2, 5, 1, 1, 1, 1, 1], float)
    assert list(np.flatnonzero(engine.pivot_highs(x, 5))) == [5]


def test_sweep_needs_wick_beyond_and_close_back():
    low = np.array([10] * 5 + [8] + [10] * 5 + [7.5, 7.5])
    close = np.array([11.0] * 11 + [8.5, 7.8])
    nan = np.full(len(low), np.nan)
    mask = engine.sweep_mask(low, close, (nan, nan, nan), nan)
    assert mask[11] == 1 and mask[12] == 0 and not mask[:11].any()


def test_break_needs_close_not_wick():
    _, ev = run(LEG[:26] + [(100, 104, 99.8, 102)])
    assert ev["breaks"].empty
    _, ev = run(LEG)
    assert list(ev["breaks"].t) == [30]


def test_mss_against_direction_bos_otherwise():
    down = [(103.8, 104, 95, 95.5)]  # closes below the pivot low of the up leg
    _, ev = run(LEG + [FLAT] * 6 + down)
    assert list(ev["breaks"].btype) == ["BOS", "MSS"] and list(ev["breaks"].d) == [1, -1]


def test_order_block_is_last_down_candle_with_wicks():
    z = zone(run(LEG)[1], "OB")
    assert (z.bottom, z.top, z.birth, z.o) == (97, 98.4, 31, 27)


def test_largest_gap_is_chosen():
    z = zone(run(LEG)[1], "FVG")
    assert (z.bottom, z.top) == (99, 100.5)


def test_rejection_and_inside_close():
    reject = (103.8, 104, 99.7, 101)
    trades, ev = run(LEG + [reject, FLAT])
    fvg = zone(ev, "FVG").zid
    assert ((ev["rej"].zid == fvg) & (ev["rej"].bar == 32)).any()
    t = trades[(trades.zid == fvg) & (trades.entry == "REJ")].iloc[0]
    assert (t.sig, t.price) == (32, 100)
    _, ev = run(LEG + [(103.8, 104, 99.9, 100.2), reject, FLAT])
    assert not (ev["rej"].zid == zone(ev, "FVG").zid).any()


def test_death_turns_order_block_into_breaker():
    _, ev = run(LEG + [(103.8, 104, 96, 96.5), FLAT])
    ob, bb = zone(ev, "OB"), zone(ev, "BB", -1)
    assert (ob.death, bb.birth, bb.bottom, bb.top, bb.L0) == (32, 32, 97, 98.4, 104)


def trade(d, stop, liq):
    m = pd.Timestamp("2023-03-07 08:00")
    return pd.DataFrame([dict(d=d, row=0, price=100.0, at_open=True, sp=0.1, stop_ZONE=stop, stop_SWEEP=stop,
                              liq=liq, t_entry=m)])


def resolve(candles, d, stop, liq, sp=0.0):
    return engine.outcomes(trade(d, stop, liq), m1_of(candles, sp=sp, freq="1min")).iloc[0]


def test_long_stops_on_bid_short_stops_on_ask():
    quiet = (100, 100.3, 99.9, 100)
    near = (100, 100.8, 99.2, 100)
    assert np.isnan(resolve([quiet, near], 1, 99, 0, sp=0.3).R_ZONE_1R)  # bid low 99.2 is above 99
    assert resolve([quiet, near], -1, 101, 0, sp=0.3).R_ZONE_1R == pytest.approx(-1.15)  # ask high 101.1


def test_same_minute_stop_and_target_is_stop():
    r = resolve([(100, 102, 98, 100)], 1, 99, 102, sp=0.0)
    assert r.R_ZONE_1R == -1 and r.R_ZONE_LIQ == -1


def test_gap_through_stop_fills_at_worse_price():
    r = resolve([(100, 100.2, 99.9, 100), (97, 97.5, 96.5, 97)], 1, 99, 0)
    assert r.R_ZONE_1R == -3


def random_m1(seed, days=25):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2023-03-01", periods=days * 1440, freq="1min", name="t")  # spans a DST change
    idx = idx[~((idx.day_of_week == 5) | ((idx.day_of_week == 4) & (idx.hour >= 22)) | ((idx.day_of_week == 6) & (idx.hour < 22)))]
    n = len(idx)
    c = 1.1 + np.cumsum(rng.normal(0, 1e-4, n))
    o = np.r_[c[0], c[:-1]]
    h, l = np.maximum(o, c) + rng.exponential(5e-5, n), np.minimum(o, c) - rng.exponential(5e-5, n)
    s = 2e-5
    return pd.DataFrame(dict(o=o, h=h, l=l, c=c, ao=o + s, ah=h + s, al=l + s, ac=c + s, sp=s, n=5), idx)


def real_m1():
    try:
        return engine.load("XAUUSDm", "2024-02-01", "2024-03-31")
    except FileNotFoundError:
        pytest.skip("no XAUUSDm train bars in SMC_DATA")


@pytest.mark.parametrize("source,tf", [("random", 1), ("random", 5), ("random", 15), ("real", 5), ("real", 15)])
def test_no_look_ahead(source, tf):
    m1 = real_m1() if source == "real" else random_m1(tf, days=8 if tf == 1 else 25)
    b = engine.bars(m1, tf)
    trades, ev = engine.detect(b, m1, tf)
    full = engine.outcomes(trades, m1)
    assert len(trades) > 100 and {"OB", "FVG", "BB", "IFVG", "GOLD"} <= set(ev["zones"].kind)
    assert tf != 1 or ev["zones"].in15.any()
    for cut in np.random.default_rng(1).integers(300, len(b) - 1, 6):
        short_m1 = m1.iloc[:b["last"].iloc[cut] + 1]
        t2, e2 = engine.detect(engine.bars(short_m1, tf), short_m1, tf)

        def same(x, y):
            pd.testing.assert_frame_equal(x.reset_index(drop=True), y.reset_index(drop=True))

        same(ev["bars"].iloc[:cut + 1], e2["bars"])
        same(ev["pivots"][ev["pivots"].confirm <= cut], e2["pivots"])
        same(ev["breaks"][ev["breaks"].t <= cut], e2["breaks"])
        z = ev["zones"][ev["zones"].birth <= cut].copy()
        z.loc[z.death > cut, "death"] = -1
        same(z, e2["zones"])
        same(ev["rej"][ev["rej"].bar <= cut].sort_values("zid"), e2["rej"].sort_values("zid"))
        same(trades[trades.row < len(short_m1)], t2)
        out = engine.outcomes(t2, short_m1)
        ref = full[full.row < len(short_m1)].reset_index(drop=True)
        for col in [c for c in out.columns if c.startswith("x_")]:
            done = out[col].notna()
            same(ref.loc[done, [col, "R" + col[1:]]], out.loc[done, [col, "R" + col[1:]]])


def friday_cut(t):
    """First Friday 16:45 New York at or after each UTC time, as UTC."""
    ny = pd.DatetimeIndex(t).tz_localize("UTC").tz_convert("America/New_York").tz_localize(None)
    f = ny.normalize() + pd.to_timedelta((4 - ny.day_of_week) % 7, unit="D") + pd.Timedelta("16:45:00")
    return f.tz_localize("America/New_York").tz_convert("UTC").tz_localize(None)


@pytest.mark.parametrize("source", ["random", "real"])
def test_hold_limit_and_friday_close_on_cut_data(source):
    m1 = real_m1() if source == "real" else random_m1(7)
    trades, _ = engine.detect(engine.bars(m1, 5), m1, 5)
    full = engine.outcomes(trades, m1)
    T, entry = m1.index, pd.DatetimeIndex(full.t_entry)
    due = T[np.minimum(T.searchsorted(entry + pd.Timedelta("2h")), len(T) - 1)]  # first price after 2 hours
    exits = [c for c in full if c.startswith("x_")]
    for col in exits:
        done = full[col].notna()
        assert (full[col][done] <= due[done]).all() and (full[col][done] < friday_cut(entry)[done]).all()
    for row in np.random.default_rng(2).integers(len(m1) // 10, len(m1) - 1, 5):
        cut = engine.outcomes(trades[trades.row <= row], m1.iloc[:row + 1])
        ref = full[full.row <= row]
        for col in exits:
            done = cut[col].notna()
            assert (ref[col][done] == cut[col][done]).all() and (ref["R" + col[1:]][done] == cut["R" + col[1:]][done]).all()
        over = pd.DatetimeIndex(cut.t_entry) + pd.Timedelta("2h") < m1.index[row]
        assert cut.x_ZONE_1R[over & cut.R_ZONE_1R.isna().to_numpy()].isna().all()
        assert (cut.R_ZONE_1R.notna() | ~over)[full.R_ZONE_1R[full.row <= row].notna().to_numpy()].all()


def test_one_open_trade_per_cell():
    from patterns import cell_trades
    t = pd.to_datetime(["2023-01-02 10:00", "2023-01-02 10:05", "2023-01-02 11:00"])
    x = pd.DataFrame(dict(kind="BB", entry="REJ", row=[0, 5, 60], zid=[0, 1, 2], t_entry=t, R_ZONE_1R=1.0,
                          x_ZONE_1R=t + pd.Timedelta("30min")))
    assert list(cell_trades(x, "P10", "REJ", "ZONE", "1R").zid) == [0, 2]


# ---- spec v1.1 ----

def at(times_candles, sp=0.0):
    """m1 from [(start, [candles])] blocks of 5-minute candles."""
    return pd.concat([m1_of(cs, start=t, sp=sp) for t, cs in times_candles])


def detect5(m1):
    return engine.detect(engine.bars(m1, 5), m1, 5)


def pick(trades, ev, kind, entry="REJ", d=1):
    return trades[(trades.zid == zone(ev, kind, d).zid) & (trades.entry == entry)].iloc[0]


REJECT = (103.8, 104, 99.7, 101)


def test_eq_flag_is_equal_low_before_the_broken_pivot():
    low_at_8 = lambda low: [FLAT] * 8 + [(100, 100.5, low, 100)] + LEG[9:]
    assert zone(run(low_at_8(97.0))[1], "OB")["eq"]
    assert not zone(run(low_at_8(98.0))[1], "OB")["eq"]
    assert not zone(run(LEG)[1], "OB")["eq"]


def test_measured_move_target():
    trades, ev = run(LEG + [REJECT, FLAT])
    assert pick(trades, ev, "FVG").mm == 109  # 103 + (103 - 97)


GOLD_PULLBACK = [(103.8, 103.9, 99.5, 99.6), (99.6, 99.7, 98.6, 98.8), (98.8, 98.9, 98.5, 98.8),
                 (98.8, 99.5, 98.7, 99.45), (99.45, 100, 99.3, 99.9)]


def test_golden_zone_also_after_bos():
    z = zone(run(LEG + GOLD_PULLBACK)[1], "GOLD")
    assert (z.bottom, z.top, z.birth, z.btype) == (98.9, 99.3, 36, "BOS")


def test_breaker_liquidity_is_measured_from_the_flip_bar():
    trades, ev = run(LEG + [(103.8, 104.5, 93, 100), (100, 100.2, 96, 96.5), (96.5, 98, 95, 96), FLAT])
    assert pick(trades, ev, "BB", d=-1).liq == 95


def test_inverted_gap_liquidity_is_parent_origin():
    trades, ev = run(LEG + [(103.8, 104, 98, 98.5), (98.5, 100, 97.5, 98), FLAT])
    assert pick(trades, ev, "IFVG", d=-1).liq == 97


WIDE = (100, 110, 97.2, 100)  # prior range: low swept by the origin candle, high is the other side


@pytest.mark.parametrize("start,col,other", [("2023-03-07 21:55", "opp_pd", "opp_asia"),
                                             ("2023-03-07 06:55", "opp_asia", "opp_pd")])
def test_opposite_side_of_swept_range(start, col, other):
    first = pd.Timestamp(start) + pd.Timedelta("5min")
    trades, ev = detect5(at([(start, [WIDE]), (first, LEG + [REJECT, FLAT])]))
    t = pick(trades, ev, "FVG")
    assert t[col] == 110 and np.isnan(t[other])


def calendar_of(candles):
    """One candle per 4-hour block."""
    m1 = m1_of(candles, start="2023-03-07 02:00", freq="4h")
    return engine._calendar(engine.bars(m1, 5), 5)[1]


@pytest.mark.parametrize("c2,want", [((101, 104, 99, 102), 1), ((101, 106, 101, 102), -1),
                                     ((101, 106, 99, 102), 0), ((101, 104, 101, 102), 0),
                                     ((101, 104, 99, 99.5), 0)])
def test_crt_from_last_two_completed_4h_candles(c2, want):
    ctx = calendar_of([(101, 105, 100, 101), c2, FLAT])
    assert (ctx["crt"][2], ctx["c1h"][2], ctx["c2start"][2]) == (want, 105, 1)


def test_crt_counts_for_zone_and_gives_candle_1_target():
    trades, ev = detect5(at([("2023-03-07 01:55", [WIDE]), ("2023-03-07 02:00", LEG),
                             ("2023-03-07 06:00", [REJECT, FLAT])]))
    t = pick(trades, ev, "FVG")
    assert (t.crt, t.opp_crt) == (1, 110)


def test_crt_ignored_when_origin_is_before_candle_2():
    trades, ev = detect5(at([("2023-03-07 02:00", LEG), ("2023-03-07 06:00", [(103.8, 104, 102, 103)]),
                             ("2023-03-07 10:00", [(103, 103.5, 101, 102.5)]),
                             ("2023-03-07 14:00", [(102.5, 103, 99.7, 101), FLAT])]))
    t = pick(trades, ev, "FVG")
    assert t.crt == 0 and np.isnan(t.opp_crt)
    assert ev["bars"].crt.iloc[t.sig] == 1  # the candles themselves qualify


def test_in15_needs_a_live_15m_order_block_of_the_same_direction():
    opens = pd.date_range("2023-03-07 08:00", periods=10, freq="15min")
    zones = pd.DataFrame(dict(d=1, kind="OB", top=101.0, bottom=99.0, birth=2, death=6), index=[0])

    def inside(price, minute, d=1):
        return engine.in_htf_ob(zones, opens, d, price, pd.Timestamp(f"2023-03-07 {minute}"))

    assert inside(100, "09:00")
    assert not inside(100, "08:40")  # 15m bar 2 closes 08:45: not known before
    assert not inside(100, "09:45")  # bar 6 closed below it at 09:45
    assert not inside(102, "09:00") and not inside(100, "09:00", d=-1)


def test_mm_and_opposite_targets_resolve_and_need_1r():
    x = trade(1, 99, 0).assign(mm=102.0, opp_pd=100.5, opp_crt=101.0, opp_asia=np.nan)
    r = engine.outcomes(x, m1_of([(100, 103, 99.9, 100)], freq="1min")).iloc[0]
    assert (r.R_ZONE_MM, r.R_ZONE_OPP_CRT) == (2, 1)
    assert np.isnan(r.R_ZONE_OPP_PD) and np.isnan(r.R_ZONE_OPP_ASIA)


def test_v11_patterns():
    from patterns import PATTERNS
    base = dict(kind="OB", btype="MSS", d=1, sweep=1, crt=0, eq=False, in15=False, disc=False)
    rows = [base, dict(base, crt=1, sweep=0), dict(base, kind="FVG", eq=True, sweep=0), dict(base, in15=True),
            dict(base, disc=True, btype="BOS"), dict(base, crt=-1, sweep=8), dict(base, kind="FVG", sweep=16)]
    x = pd.DataFrame(rows)
    got = {p: list(np.flatnonzero(PATTERNS[p](x))) for p in ("P07", "P12", "P18", "P19")}
    assert got == {"P07": [1], "P12": [2], "P18": [3], "P19": [4]}


def test_opp_cell_uses_the_patterns_own_range():
    from patterns import cell_trades
    t = pd.to_datetime(["2023-01-02 10:00"])
    x = pd.DataFrame(dict(kind="OB", btype="MSS", sweep=2, entry="REJ", row=0, zid=0, t_entry=t,
                          R_ZONE_OPP_PD=1.0, x_ZONE_OPP_PD=t))
    assert len(cell_trades(x, "P03", "REJ", "ZONE", "OPP")) == 1


# ---- spec v1.2 ----

def test_mae_is_worst_exit_side_price_until_exit():
    calm = [(100, 100.3, 99.4, 100), (100, 101.5, 100, 101.2), (101, 101, 98, 98.5)]
    r = resolve(calm, 1, 99, 0)
    assert r.mae_R_ZONE_1R == pytest.approx(0.6)  # target hit in minute 2; the later 98 does not count
    assert r.mae_R_ZONE_2R == 1  # stopped at 99
    assert resolve([(100, 100.2, 99.9, 100), (97, 97.5, 96.5, 97)], 1, 99, 0).mae_R_ZONE_1R == 3  # gap
    short = resolve([(100, 100.4, 98.5, 99)], -1, 101, 0, sp=0.1)
    assert short.mae_R_ZONE_1R == pytest.approx(0.5)  # ask high 100.5


def test_load_reads_lower_case_suffix_symbols(tmp_path, monkeypatch):
    monkeypatch.setenv("SMC_DATA", str(tmp_path))
    m1_of([FLAT] * 3, start="2023-03-07 23:58", freq="1min").to_pickle(tmp_path / "XAUUSDm_2023_03.pkl")
    assert len(engine.load("XAUUSDm", "2023-03-07", "2023-03-07")) == 2


# ---- rules of v1 ----

def bars_of(candles, start="2023-03-07 08:00", freq="5min"):
    m1 = m1_of(candles, start=start, freq=freq)
    return engine.bars(m1, 5)


def test_bars_are_utc_aligned_with_first_and_last_minute():
    m1 = m1_of([(1, 2, 0.5, 1.5), (1.5, 3, 1, 2), (2, 2.5, 0.2, 1)], start="2023-03-07 08:03", freq="1min")
    b = engine.bars(m1, 5)
    assert list(b.index.minute) == [0, 5] and list(b["first"]) == [0, 2] and list(b["last"]) == [1, 2]
    assert (b.o.iloc[0], b.h.iloc[0], b.l.iloc[0], b.c.iloc[0]) == (1, 3, 0.5, 2)


def test_wilder_atr():
    h, l, c = np.array([2.0] * 14 + [16]), np.ones(15), np.full(15, 1.5)
    atr = engine.wilder_atr(h, l, c)
    assert np.isnan(atr[12]) and atr[13] == 1 and atr[14] == pytest.approx((13 + 15) / 14)


def test_previous_day_4h_and_asia_levels():
    # 21:55 UTC is 16:55 New York: last bar of the trading day of 7 March
    m1 = at([("2023-03-07 21:55", [(100, 120, 90, 100)]), ("2023-03-07 22:00", [(100, 105, 95, 100)]),
             ("2023-03-08 01:00", [(100, 108, 97, 100)]),  # 20:00 NY, Asia
             ("2023-03-08 02:00", [(100, 109, 96, 100)]),  # next 4h block
             ("2023-03-08 07:00", [FLAT])])  # 02:00 NY, Asia over
    lev = engine._calendar(engine.bars(m1, 5), 5)[0]
    assert (lev["pdh"][1], lev["pdl"][1]) == (120, 90) and np.isnan(lev["pdh"][0])
    assert (lev["h4h"][3], lev["h4l"][3]) == (108, 95)
    assert np.isnan(lev["ah"][3]) and (lev["ah"][4], lev["al"][4]) == (109, 96)


@pytest.mark.parametrize("y,want", [((100, 106, 99, 104), -1), ((100, 104, 94, 96), 1), ((100, 106, 94, 100), 0),
                                    ((100, 106, 99, 105.5), 0)])
def test_daily_bias(y, want):
    ctx = calendar_of_days([(100, 105, 95, 100), y, FLAT])
    assert ctx["dbias"][2] == want


def calendar_of_days(candles):
    m1 = m1_of(candles, start="2023-03-06 15:00", freq="24h")
    return engine._calendar(engine.bars(m1, 5), 5)[1]


def test_hour_is_new_york_hour_of_bar_close_across_dst():
    winter = engine._calendar(bars_of([FLAT], start="2023-03-07 07:55"), 5)[1]["hour"]
    summer = engine._calendar(bars_of([FLAT], start="2023-03-14 06:55"), 5)[1]["hour"]
    assert winter[0] == 3 and summer[0] == 3


def test_htf_uses_only_the_closed_hour():
    hours = [FLAT] * 6 + [(100, 103, 99.8, 100)] + [FLAT] * 5 + [(100, 104, 99.9, 103.5)]  # break: 12:00 hour
    m1 = m1_of(hours, start="2023-03-06 00:00", freq="1h")
    chart = pd.DataFrame(index=pd.to_datetime(["2023-03-06 12:50", "2023-03-06 12:55"]))
    assert list(engine._htf(m1, chart, 5)) == [0, 1]


def test_sweep_bits_pd_asia_h4_and_equal_lows():
    low = np.array([10] * 5 + [8] + [10] * 5 + [8.1] + [10] * 5 + [7.9])
    close = np.r_[np.full(17, 11.0), 8.5]
    nan, lvl = np.full(18, np.nan), np.full(18, 8.2)
    atr = np.full(18, 1.0)
    assert engine.sweep_mask(low, close, (lvl, nan, nan), atr)[17] == 1 | 2 | 16
    assert engine.sweep_mask(low, close, (nan, lvl, nan), atr)[17] == 1 | 4 | 16
    assert engine.sweep_mask(low, close, (nan, nan, lvl), atr)[17] == 1 | 8 | 16
    assert engine.sweep_mask(low, close, (nan, nan, nan), atr / 10)[17] == 1  # lows no longer "equal"


def test_leg_longer_than_200_bars_is_skipped():
    slow = lambda k: LEG[:28] + [(98, 98.5, 97.5, 98)] * k + LEG[28:]
    assert not run(slow(190))[1]["zones"].empty
    _, ev = run(slow(200))
    assert len(ev["breaks"]) == 1 and ev["zones"].empty


def test_order_block_at_most_10_bars_back():
    def origin_after(n_up):  # down candle, n_up up candles, then the up candle that makes the low
        return LEG[:27] + [(97.5, 98, 97.4, 97.6)] * n_up + [(97.4, 97.7, 97, 97.5)] + LEG[28:]

    assert (run(origin_after(9))[1]["zones"].kind == "OB").any()
    kinds = run(origin_after(10))[1]["zones"].kind
    assert not (kinds == "OB").any() and (kinds == "FVG").any()


def test_zone_needs_close_above_its_bottom():
    _, ev = run(LEG[:31] + [(103.5, 104, 96, 96.5)])
    assert ev["zones"].query("d == 1").empty


def test_inducement_second_shift_and_discount_flags():
    z = zone(run(LEG)[1], "OB")
    assert not z.idm and not z.second and z.disc  # OB mid 97.7, range 97..104
    high = [(100, 100.2, 98, 98.2), (98.2, 98.4, 97, 97.5), (97.5, 99, 97.4, 98.9), (98.9, 101, 99.2, 100.9),
            (100.9, 101.2, 100.6, 101), (101, 101.1, 99.1, 100), (100, 101.3, 100, 101.2), (101.2, 101.4, 100.5, 101.3),
            (101.3, 104, 101.2, 103.5), (103.5, 104, 102, 103.8)]
    assert zone(run(LEG[:26] + high)[1], "OB").idm  # small low 99.1 above the block top 98.4


def test_second_shift_needs_previous_higher_origin():
    m1 = random_m1(3)
    _, ev = engine.detect(engine.bars(m1, 5), m1, 5)
    br, z = ev["breaks"], ev["zones"]
    seen = 0
    for row in z[z.kind.isin(["OB", "FVG"])].itertuples():
        t = row.birth - 1
        prev = br[(br.d == row.d) & (br.btype == "MSS") & (br.t < t)]
        want = bool(len(prev) and t - prev.t.iloc[-1] <= 60 and row.d * prev.L0.iloc[-1] > row.d * row.L0)
        assert row.second == want
        seen += want
    assert seen


def test_limit_entries_fill_on_ask_and_stops_sit_outside_the_zone():
    trades, ev = run(LEG + [(103.8, 104, 99.6, 101), FLAT])
    edge, mid = pick(trades, ev, "FVG", "EDGE"), pick(trades, ev, "FVG", "MID")
    atr = ev["bars"].atr.iloc[31]
    assert (edge.price, mid.price, edge.sig) == (100.5, 99.75, 32)
    assert edge.stop_ZONE == pytest.approx(99 - 0.05 * atr)
    assert edge.stop_SWEEP == pytest.approx(97 - 0.05 * atr)


def test_short_stop_adds_spread():
    cs = LEG + [(103.8, 104, 96, 96.5), (96.5, 98, 95, 96), FLAT]
    m1 = m1_of(cs, sp=0.2)
    trades, ev = detect5(m1)
    t = pick(trades, ev, "BB", d=-1)
    assert t.stop_ZONE == pytest.approx(98.4 + 0.05 * ev["bars"].atr.iloc[32] + 0.2)  # ATR at the flip bar
    assert (t.sig, t.price) == (33, pytest.approx(99.9))  # sold at bid open 100 minus half the spread


def test_expiry_after_100_bars_cancels_the_limit():
    away = [(103.8, 104, 103, 103.5)]
    dip = (103.5, 103.6, 98, 103)
    for wait, filled in ((99, True), (100, False)):
        trades, ev = run(LEG + away * wait + [dip, FLAT])
        fvg = zone(ev, "FVG")
        assert fvg.death == 131
        assert ((trades.zid == fvg.zid) & (trades.entry == "EDGE")).any() == filled
    _, ev = run(LEG + away * 100 + [(103.5, 103.6, 98, 98.5), FLAT])  # close below on bar s+101
    assert not (ev["zones"].kind == "IFVG").any()


def test_cost_gate_and_liq_1r():
    quiet = [(100, 103, 99.9, 100)]
    assert engine.outcomes(trade(1, 99, 0).assign(sp=0.2), m1_of(quiet, freq="1min")).R_ZONE_1R.iloc[0] == 1
    assert np.isnan(engine.outcomes(trade(1, 99, 0).assign(sp=0.21), m1_of(quiet, freq="1min")).R_ZONE_1R.iloc[0])
    assert resolve(quiet, 1, 99, 101).R_ZONE_LIQ == 1
    assert np.isnan(resolve(quiet, 1, 99, 100.9).R_ZONE_LIQ)


def test_time_exit_after_2_hours():
    idx = pd.to_datetime(["2023-03-07 08:00", "2023-03-07 09:59", "2023-03-07 10:00"])
    m1 = m1_of([FLAT, (100, 100.6, 99.5, 100.5), (100.4, 105, 99.5, 101)]).set_axis(idx)
    r = engine.outcomes(trade(1, 99, 0), m1).iloc[0]
    assert r.R_ZONE_3R == pytest.approx(0.4) and r.x_ZONE_3R == idx[2]


def test_friday_close_and_no_entry_after_it():
    idx = pd.to_datetime(["2023-03-10 21:40", "2023-03-10 21:44", "2023-03-10 21:45", "2023-03-12 22:00"])  # 16:45 NY = 21:45 UTC
    m1 = m1_of([FLAT, (100, 100.6, 99.5, 100.5), (100.5, 105, 99.5, 101), (101, 105, 99.5, 101)]).set_axis(idx)
    r = engine.outcomes(trade(1, 99, 0).assign(t_entry=idx[0]), m1).iloc[0]
    assert r.R_ZONE_3R == 0.5 and r.x_ZONE_3R == idx[1]
    late = engine.outcomes(trade(1, 99, 0).assign(row=1, t_entry=pd.Timestamp("2023-03-10 21:45")), m1)
    assert np.isnan(late.R_ZONE_1R.iloc[0])


def test_mfe_before_the_stop():
    r = resolve([(100, 101.5, 99.8, 101), (101, 101, 98, 98.5), (98.5, 110, 98.5, 109)], 1, 99, 0)
    assert r.mfe_ZONE == 1.5


def test_golden_zone_stops_and_target():
    trades, ev = run(LEG + GOLD_PULLBACK + [(99.9, 100, 99.2, 99.5), FLAT])
    t = pick(trades, ev, "GOLD", "EDGE")
    buf = 0.05 * ev["bars"].atr.iloc[36]
    assert (t.price, t.liq) == (99.3, 104)
    assert t.stop_ZONE == pytest.approx(104 - 0.79 * 7 - buf) and t.stop_SWEEP == pytest.approx(97 - buf)


def test_a_pivot_is_not_the_level_before_its_confirmation():
    wick = (100, 105, 99.8, 100)  # higher high, confirmed only 5 bars later
    cs = LEG[:26] + [wick, FLAT, FLAT, (100, 104, 99.9, 103.5), FLAT, FLAT, FLAT]
    br = run(cs)[1]["breaks"]
    assert list(br.t) == [29] and list(br.level) == [103]


# ---- the remaining rules ----

def test_up_is_checked_first_and_each_pivot_breaks_once():
    h, l = np.full(30, 10.0), np.full(30, 9.0)
    h[8], l[14] = 11, 8
    c = np.full(30, 9.5)
    breaks, _ = engine.structure(h, l, c)
    assert breaks == []
    h[22], l[22], c[22] = 12, 7, 11.5  # closes above the high pivot only
    c[23] = 11.6
    assert [(t, d) for t, d, *_ in engine.structure(h, l, c)[0]] == [(22, 1)]
    # synthetic arrays where one close is above MH (13) and below ML (13.5) as soon as both are known
    h, l, c = np.full(30, 12.0), np.full(30, 14.0), np.full(30, 11.0)
    h[8], l[14], c[19] = 13, 13.5, 13.2
    assert [(t, d) for t, d, *_ in engine.structure(h, l, c)[0]][0] == (19, 1)


def test_only_the_last_5_swing_pivots_can_be_swept():
    low = np.full(80, 20.0)
    for i, v in enumerate((5, 9, 10, 11, 12, 13)):
        low[6 + 7 * i] = v
    close = np.full(80, 21.0)
    low[60], low[61] = 4.9, 8.9  # 4.9 only breaks the dropped pivot (5) and the others
    nan = np.full(80, np.nan)
    close[60] = 7.0  # back above 5 only, below the five kept pivots
    assert engine.sweep_mask(low, close, (nan, nan, nan), nan)[60] == 0


def test_origin_is_latest_low_and_gap_is_first_on_ties():
    twin = LEG[:28] + [(97.5, 98, 97.0, 97.8)] + LEG[29:]  # second bar with the low 97
    assert zone(run(twin)[1], "OB")["o"] == 28
    same = LEG[:27] + [(98.2, 98.5, 97, 97.5), LEG[28], (98.9, 101, 99.25, 100.9), (100.9, 104, 99.75, 103.5),
                       (103.5, 104, 101.5, 103.8)]  # gaps at bars 29 and 30 are both 0.75
    z = zone(run(same)[1], "FVG")
    assert (z.bottom, z.top) == (98.5, 99.25)


def test_zone_sweep_window_is_two_bars_around_the_origin():
    cs = LEG + [FLAT]
    trades, ev = run(cs)
    z = zone(ev, "OB")
    mask = ev["bars"].sweepLow.to_numpy()
    assert z.sweep == np.bitwise_or.reduce(mask[z["o"] - 2:z["o"] + 3])
    m1 = random_m1(5)
    _, ev = engine.detect(engine.bars(m1, 5), m1, 5)
    br = {(r.t + 1, r.d): r.t for r in ev["breaks"].itertuples()}
    masks = {1: ev["bars"].sweepLow.to_numpy(), -1: ev["bars"].sweepHigh.to_numpy()}
    for z in ev["zones"][ev["zones"].kind.isin(["OB", "FVG"])].itertuples():
        t = br[z.birth, z.d]
        assert z.sweep == np.bitwise_or.reduce(masks[z.d][max(z.o - 2, 0):min(z.o + 2, t) + 1])


def test_flipped_zones_do_not_flip_again():
    _, ev = run(LEG + [(103.8, 104, 96, 96.5), (96.5, 106, 96.4, 105), FLAT])
    z = ev["zones"]
    assert z[z.kind == "BB"].death.iloc[0] == 33 and len(z[(z.kind == "OB") & (z.d == 1) & (z.birth == 33)]) == 0
    assert not z[z.birth == 33].kind.isin(["BB", "IFVG"]).any()


def test_limit_is_cancelled_after_the_zone_dies_and_trades_once():
    dip = (103.5, 103.6, 99, 103)
    trades, ev = run(LEG + [dip, FLAT, dip, FLAT])
    assert ((trades.zid == zone(ev, "FVG").zid) & (trades.entry == "EDGE")).sum() == 1
    # the FVG dies on bar 32 without price reaching its edge, then price returns
    gap_down = [(103.8, 104, 103, 103.5), (98.9, 98.9, 98.5, 98.6), (98.6, 103, 98.6, 102)]
    m1 = m1_of(LEG + gap_down)
    m1.iloc[33, m1.columns.get_indexer(["al"])] = 101  # ask never reaches 100.5 while the zone lives
    m1.iloc[32, m1.columns.get_indexer(["al"])] = 103
    m1.iloc[33, m1.columns.get_indexer(["al"])] = 101
    trades, ev = detect5(m1)
    fvg = zone(ev, "FVG")
    assert fvg.death == 33 and not ((trades.zid == fvg.zid) & (trades.entry == "EDGE")).any()


def test_market_entry_is_next_open_plus_half_spread_and_gapped_limit_fills_at_open():
    trades, ev = detect5(m1_of(LEG + [REJECT, (101.5, 102, 101.4, 101.8)], sp=0.2))
    t = pick(trades, ev, "FVG", "REJ")
    assert (t.row, t.price) == (33, pytest.approx(101.5 + 0.2 + 0.1))
    trades, ev = run(LEG + [(100.2, 100.4, 100.1, 100.3), FLAT])
    t = pick(trades, ev, "FVG", "EDGE")
    assert (t.price, t.at_open) == (100.2, True)


def test_limit_cannot_claim_the_high_of_its_own_fill_minute():
    x = trade(1, 99, 0).assign(at_open=False)
    m1 = m1_of([(100.5, 103, 99.5, 100), (100, 100.2, 99.8, 100), (100, 101, 99.9, 101)], freq="1min")
    r = engine.outcomes(x, m1).iloc[0]
    assert r.R_ZONE_1R == 1 and r.x_ZONE_1R == m1.index[2]


@pytest.mark.parametrize("after,found", [
    ([(103.8, 103.9, 99.5, 99.6), (99.6, 99.7, 96.5, 96.9)], False),       # closes below L0
    ([(103.8, 103.9, 99.5, 99.6), (99.6, 104.5, 99.6, 103)], False),       # new high after touching 0.618
    ([(103.8, 103.9, 102, 103)] * 100, False),                             # 100 bars pass
    ([(103.8, 103.9, 102, 103)] * 90, True)])
def test_golden_search_ends(after, found):
    pull = GOLD_PULLBACK
    H = [c[1] for c in LEG + after + pull]
    L = [c[2] for c in LEG + after + pull]
    C = [c[3] for c in LEG + after + pull]
    got = engine._golden(np.array(H, float), np.array(L, float), np.array(C, float), 30, 27, 97.0)
    assert (got is not None) == found


def test_golden_zone_is_not_larger_than_the_leg():
    H = np.array([101, 104, 104, 103, 99.0, 99.6, 100])
    L = np.array([97, 101, 102, 99.5, 98.6, 98.7, 99.2])
    C = np.array([100, 103, 103, 99.6, 98.8, 99.5, 100])
    assert engine._golden(H, L, C, 2, 0, 97.0) is not None
    H[4], H[6], L[6] = 95.0, 103.5, 103.0  # gap 95..103: middle still in the band, but larger than the 7 point leg
    assert engine._golden(H, L, C, 2, 0, 97.0) is None


BASE = dict(kind="OB", btype="MSS", d=1, sweep=1, hasFVG=False, idm=False, second=False, eq=False, disc=False,
            htf=0, dbias=0, crt=0, hour=12, in15=False)


@pytest.mark.parametrize("pid,yes,no", [
    ("P01", {}, {"btype": "BOS"}), ("P02", {}, {"sweep": 0}), ("P03", {"sweep": 2}, {"sweep": 4}),
    ("P04", {"hasFVG": True}, {}), ("P05", {"kind": "FVG"}, {}), ("P06", {"idm": True}, {}),
    ("P08", {"second": True}, {}), ("P09", {"btype": "BOS"}, {}), ("P10", {"kind": "BB"}, {}),
    ("P11", {"kind": "IFVG"}, {}), ("P13", {"kind": "GOLD"}, {}), ("P14", {"dbias": 1}, {"dbias": -1}),
    ("P15", {"sweep": 4, "hour": 2}, {"sweep": 4, "hour": 5}), ("P16", {"hour": 10}, {"hour": 11}),
    ("P17", {"hasFVG": True, "disc": True, "htf": 1, "hour": 4}, {"hasFVG": True, "disc": True, "hour": 4})])
def test_pattern_filter(pid, yes, no):
    from patterns import PATTERNS
    assert list(PATTERNS[pid](pd.DataFrame([dict(BASE, **yes), dict(BASE, **no)]))) == [True, False]
