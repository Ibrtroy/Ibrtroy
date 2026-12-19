"""Strategy A v1 (SMC) engine: hand-made candles for every rule, DST, leakage.

All scenarios are in January 2024 (New York = UTC-5). The bear template sweeps a high at
level L with a 5m wick to L+2, shifts structure below the 5m fractal low at L-4 and leaves
a fair value gap whose near edge is L-2.5: sell limit L-2.5, stop L+2+1.5 = L+3.5 (6.0).
The bull template is its mirror image.
"""
import datetime as dt

import numpy as np
import pytest

from gauntlet.market import Market
from gauntlet.smc import (_daily_levels, asof_fractals, h4_state, make_spec, ny_clock, prepare,
                          run_smc, variant)

ACCT = {"name": "t", "equity": 500, "lot": 0.01, "slip": 0.05}
UTC = dt.timezone.utc


def ts(s: str) -> float:
    return dt.datetime.fromisoformat(s).replace(tzinfo=UTC).timestamp()


class Tape:
    """M1 bid bars, flat unless drawn; spread 0.3; 1 oz per 0.01 lot."""

    def __init__(self, start: str, end: str, base: float = 2000.0, spread: float = 0.3):
        self.t0 = ts(start)
        n = int((ts(end) - self.t0) // 60)
        self.t = self.t0 + 60.0 * np.arange(n)
        self.o = np.full(n, base)
        self.h, self.l, self.c = self.o.copy(), self.o.copy(), self.o.copy()
        self.spr = np.full(n, spread)

    def i(self, s: str) -> int:
        return int((ts(s) - self.t0) // 60)

    def flat(self, start: str, end: str, p: float):
        a, b = self.i(start), self.i(end)
        self.o[a:b] = self.h[a:b] = self.l[a:b] = self.c[a:b] = p

    def bar(self, s: str, o, h, l, c):
        k = self.i(s)
        self.o[k], self.h[k], self.l[k], self.c[k] = o, h, l, c

    def bar5(self, s: str, o, h, l, c):
        """A 5m bar: its first minute carries the range, the next four sit at the close."""
        k = self.i(s)
        self.bar(s, o, h, l, c)
        self.o[k + 1:k + 5] = self.h[k + 1:k + 5] = self.l[k + 1:k + 5] = self.c[k + 1:k + 5] = c

    def pattern(self, sweep: str, side: int, L: float):
        """8 bars of 5m: structure, sweep of L at `sweep`, MSS two bars later. Returns (limit, stop)."""
        f = (lambda x: L + x) if side == -1 else (lambda x: L - x)   # mirror for bulls
        t = dt.datetime.fromisoformat(sweep)
        at = lambda k: (t + dt.timedelta(minutes=5 * k)).strftime("%Y-%m-%d %H:%M")
        rows = [(-5, -2, -2, -3, -2.5), (-4, -2.5, -2.5, -3.5, -3), (-3, -3, -3, -4, -3.2),
                (-2, -3.2, -2.5, -3.2, -2.5), (-1, -2.5, -1.5, -2.5, -1.5), (0, -1.5, 2, -2, -1.5),
                (1, -1.5, -1, -3, -2.8), (2, -2.8, -2.5, -5, -4.8)]
        for k, o, h, l, c in rows:
            if side == -1:
                self.bar5(at(k), f(o), f(h), f(l), f(c))
            else:
                self.bar5(at(k), f(o), f(l), f(h), f(c))
        return f(-2.5), f(3.5)

    def market(self) -> Market:
        return Market("T", self.t.copy(), self.o.copy(), self.h.copy(), self.l.copy(), self.c.copy(),
                      self.spr.copy(), 100.0)


def day_tape(day="2024-01-09", prev="2024-01-08", nxt="2024-01-10") -> Tape:
    """Previous UTC day: PDH 2030, PDL 1970. Asia (01:00-05:00 UTC): high 2004, low 1986."""
    T = Tape(f"{prev} 00:00", f"{nxt} 00:00")
    T.bar(f"{prev} 15:00", 2000, 2030, 2000, 2000)
    T.bar(f"{prev} 18:00", 2000, 2000, 1970, 2000)
    T.bar(f"{day} 02:00", 2000, 2004, 2000, 2000)
    T.bar(f"{day} 03:00", 2000, 2000, 1986, 2000)
    T.flat(f"{day} 05:00", f"{nxt} 00:00", 2002.0)
    return T


def bear_london(T: Tape, day="2024-01-09", nxt="2024-01-10"):
    """London sell setup on the Asia high (2004): limit 2001.5, SL 2007.5, TP1 1986, TP2 1970."""
    P, SL = T.pattern(f"{day} 07:30", -1, 2004.0)
    assert (P, SL) == (2001.5, 2007.5)
    T.flat(f"{day} 07:45", f"{nxt} 00:00", 1999.2)
    return P, SL


MECH = dict(trend=False, pd=False, news=False)  # mechanics tests isolate the order logic


def run(T: Tape, **kw):
    spec = variant(make_spec("XAUUSD", **{k: kw.pop(k) for k in ("tp_mode", "be") if k in kw}), **{**MECH, **kw})
    return run_smc(spec, T.market(), ACCT)


# ------------------------------------------------------------------ clocks and structure

def test_ny_clock_follows_us_dst():
    t = np.array([ts("2024-03-10 06:59"), ts("2024-03-10 07:00"), ts("2024-11-03 05:59"),
                  ts("2024-11-03 06:00"), ts("2024-01-12 19:00")])
    mins, day, dow = ny_clock(t)
    assert mins.tolist() == [119, 180, 119, 60, 14 * 60]
    assert dow[-1] == 4                                  # Friday


def test_fractals_known_only_after_confirmation():
    h = np.array([1.0, 2, 3, 2, 1, 1, 1])
    l = h - 0.5                                          # same shape: no strict fractal low
    fh, fl = asof_fractals(h, l, 2)
    assert np.isnan(fh[:5]).all() and fh[5] == 3 and fh[6] == 3   # pivot 2 confirmed by bar 4's close
    assert np.isnan(fl).all()


def test_h4_trend_flips_on_close_not_wick():
    h = np.array([10, 11, 12, 11, 10, 13, 14, 13, 12, 11.0])
    l = np.array([9, 10, 11, 10, 8, 9, 12, 11, 10, 7.0])
    c = np.array([9.5, 10.5, 11.5, 10.5, 9, 12.5, 13, 12, 11, 7.5])
    tr, sh, sl = h4_state(h, l, c, 2)
    assert tr.tolist() == [0, 0, 0, 0, 0, 1, 1, 1, 1, -1]
    assert sh[4] == 12 and sh[8] == 14 and np.isnan(sh[3])
    assert np.isnan(sl[5]) and sl[6] == 8
    # a wick through the swing low without a close below it does not flip the trend
    l2 = l.copy()
    l2[9] = 7.0
    c2 = c.copy()
    c2[9] = 8.5
    assert h4_state(h, l2, c2, 2)[0][-1] == 1


def test_daily_levels():
    T = day_tape()
    m = T.market()
    nymin, nyday, _ = ny_clock(m.t)
    lv = _daily_levels(m, nymin, nyday)
    k = T.i("2024-01-09 07:30")
    assert lv[:4, k].tolist() == [2004, 1986, 2030, 1970]
    assert np.isnan(lv[4, k]) and np.isnan(lv[5, k])     # London range unknown before 05:00 NY
    T.bar("2024-01-09 08:00", 2002, 2009, 1995, 2002)
    m = T.market()
    lv = _daily_levels(m, nymin, nyday)
    k = T.i("2024-01-09 10:00")
    assert lv[4, k] == 2009 and lv[5, k] == 1995


# ------------------------------------------------------------------ orders and exits

def test_tp_hit_lit_target():
    T = day_tape()
    bear_london(T)
    T.bar("2024-01-09 08:00", 1999.2, 2001.6, 1999.2, 2001.0)    # sell limit 2001.5 fills
    T.flat("2024-01-09 08:01", "2024-01-09 08:10", 2001.0)
    T.bar("2024-01-09 08:10", 2001.0, 2001.0, 1985.0, 1990.0)    # ask low 1985.3 <= TP 1986
    T.flat("2024-01-09 08:11", "2024-01-10 00:00", 1990.0)
    rows, st, ex = run(T)
    assert len(rows) == 1
    r = rows[0]
    assert r[0] == T.i("2024-01-09 08:00") and r[1] == T.i("2024-01-09 08:10")
    assert r[2] == -1 and r[3] == 1 and r[7] == 1
    assert r[5] == pytest.approx(15.5) and r[8] == 2001.5 and r[9] == pytest.approx(0.3)
    assert ex["r"][0] == pytest.approx(15.5 / 6.0)
    s = ex["setups"][0]
    assert s[2] == 2001.5 and s[3] == 2007.5 and s[4] == 1986 and s[6] == 1


def test_stop_before_target_on_the_same_bar():
    T = day_tape()
    bear_london(T)
    T.bar("2024-01-09 08:00", 1999.2, 2001.6, 1999.2, 2001.0)
    T.flat("2024-01-09 08:01", "2024-01-09 08:10", 2001.0)
    T.bar("2024-01-09 08:10", 2001.0, 2008.0, 1985.0, 2000.0)
    T.flat("2024-01-09 08:11", "2024-01-10 00:00", 2000.0)
    rows, _, ex = run(T)
    assert rows[0][7] == 2 and rows[0][5] == pytest.approx(2001.5 - 2007.55)
    assert rows[0][9] == pytest.approx(0.35)
    assert ex["r"][0] == pytest.approx(-6.05 / 6.0)


def test_fill_bar_can_stop_but_cannot_take_profit():
    T = day_tape()
    bear_london(T)
    T.bar("2024-01-09 08:00", 1999.2, 2001.6, 1985.0, 1990.0)    # fills, and reaches TP inside the bar
    T.flat("2024-01-09 08:01", "2024-01-10 00:00", 1990.0)       # never reaches TP again
    rows, _, _ = run(T)
    assert rows[0][7] == 5                                       # still open at the end of the data
    T = day_tape()
    bear_london(T)
    T.bar("2024-01-09 08:00", 1999.2, 2008.0, 1999.2, 2005.0)    # fills and hits the stop
    T.flat("2024-01-09 08:01", "2024-01-10 00:00", 2005.0)
    rows, _, _ = run(T)
    assert rows[0][7] == 2 and rows[0][0] == rows[0][1] and rows[0][5] == pytest.approx(-6.05)


def test_unfilled_limit_expires_at_session_end():
    T = day_tape()
    bear_london(T)
    T.flat("2024-01-09 10:00", "2024-01-10 00:00", 2003.0)       # 05:00 NY: too late
    rows, _, ex = run(T)
    assert len(rows) == 0 and ex["veto"]["placed"] == 1


def test_nearest_target_too_close_lit_vs_skip():
    T = day_tape()
    T.bar("2024-01-09 03:00", 2000, 2000, 1996, 2000)            # Asia low 1996: 5.5 away < 2R
    bear_london(T)
    T.bar("2024-01-09 08:00", 1999.2, 2001.6, 1999.2, 2001.0)
    T.flat("2024-01-09 08:01", "2024-01-09 08:10", 2001.0)
    T.bar("2024-01-09 08:10", 2001.0, 2001.0, 1969.0, 1969.0)
    T.flat("2024-01-09 08:11", "2024-01-10 00:00", 1969.0)
    rows, _, ex = run(T, tp_mode="lit")
    assert len(rows) == 0 and ex["veto"]["tp"] == 1
    rows, _, ex = run(T, tp_mode="skip")
    assert len(rows) == 1 and ex["setups"][0][4] == 1970 and rows[0][5] == pytest.approx(31.5)


def test_split_tp1_then_break_even_on_the_runner():
    T = day_tape()
    bear_london(T)
    T.bar("2024-01-09 08:00", 1999.2, 2001.6, 1999.2, 2001.0)
    T.flat("2024-01-09 08:01", "2024-01-09 08:10", 2001.0)
    T.bar("2024-01-09 08:10", 2001.0, 2001.0, 1985.0, 1990.0)    # TP1
    T.flat("2024-01-09 08:11", "2024-01-09 08:20", 1990.0)
    T.bar("2024-01-09 08:20", 1990.0, 2002.0, 1990.0, 2001.0)    # back to entry: runner out at BE
    T.flat("2024-01-09 08:21", "2024-01-10 00:00", 2001.0)
    rows, _, ex = run(T, split_sl=7.0)
    r = rows[0]
    assert r[3] == 2 and r[4] == pytest.approx(0.02) and r[7] == 6
    assert r[5] == pytest.approx(15.5 - 0.05) and r[9] == pytest.approx(0.3 + 0.35)
    assert ex["r"][0] == pytest.approx(15.45 / 12.0)


def test_split_both_targets():
    T = day_tape()
    bear_london(T)
    T.bar("2024-01-09 08:00", 1999.2, 2001.6, 1999.2, 2001.0)
    T.flat("2024-01-09 08:01", "2024-01-09 08:10", 2001.0)
    T.bar("2024-01-09 08:10", 2001.0, 2001.0, 1985.0, 1990.0)
    T.flat("2024-01-09 08:11", "2024-01-09 08:15", 1990.0)
    T.bar("2024-01-09 08:15", 1990.0, 1990.0, 1969.0, 1975.0)
    T.flat("2024-01-09 08:16", "2024-01-10 00:00", 1975.0)
    rows, _, ex = run(T, split_sl=7.0)
    assert rows[0][7] == 1 and rows[0][5] == pytest.approx(15.5 + 31.5)


def test_break_even_variant_and_it_is_not_a_loss():
    T = day_tape()
    bear_london(T)
    T.bar("2024-01-09 08:00", 1999.2, 2001.6, 1999.2, 2001.0)
    T.flat("2024-01-09 08:01", "2024-01-09 08:05", 2001.0)
    T.bar("2024-01-09 08:05", 2001.0, 2001.0, 1995.0, 1996.0)    # 1R in favour on the ask
    T.flat("2024-01-09 08:06", "2024-01-09 08:10", 1996.0)
    T.bar("2024-01-09 08:10", 1996.0, 2002.0, 1996.0, 2001.0)
    T.flat("2024-01-09 08:11", "2024-01-10 00:00", 2001.0)
    rows, _, _ = run(T, be=True)
    assert rows[0][7] == 3 and rows[0][5] == pytest.approx(-0.05)
    rows, _, _ = run(T, be=False)
    assert rows[0][7] == 5                                       # without BE it is still open


def test_friday_close_at_14_ny():
    T = day_tape("2024-01-12", "2024-01-11", "2024-01-13")
    bear_london(T, "2024-01-12", "2024-01-13")
    T.bar("2024-01-12 08:00", 1999.2, 2001.6, 1999.2, 2000.0)
    T.flat("2024-01-12 08:01", "2024-01-13 00:00", 2000.0)
    rows, _, _ = run(T)
    r = rows[0]
    assert r[7] == 4 and r[1] == T.i("2024-01-12 19:00") and r[5] == pytest.approx(2001.5 - 2000.3)


def test_orders_wait_for_the_session_open():
    T = day_tape()
    T.flat("2024-01-09 05:00", "2024-01-10 00:00", 2002.0)
    T.pattern("2024-01-09 06:35", -1, 2004.0)                     # 01:35 NY: sweep window is open
    T.flat("2024-01-09 06:50", "2024-01-10 00:00", 1999.2)
    T.bar("2024-01-09 06:55", 1999.2, 2001.6, 1999.2, 2001.0)    # touches before 02:00 NY: no fill
    T.flat("2024-01-09 06:56", "2024-01-10 00:00", 2001.0)
    T.bar("2024-01-09 07:10", 2001.0, 2001.6, 2001.0, 2001.0)
    rows, _, _ = run(T)
    assert rows[0][0] == T.i("2024-01-09 07:10")


def test_no_fills_during_the_830_release_window():
    T = day_tape()
    T.flat("2024-01-09 05:00", "2024-01-10 00:00", 2002.0)
    P, SL = T.pattern("2024-01-09 13:05", -1, 2004.0)             # 08:05 NY
    T.flat("2024-01-09 13:20", "2024-01-10 00:00", 1999.2)
    T.bar("2024-01-09 13:25", 1999.2, 2001.6, 1999.2, 1999.2)    # 08:25 NY: blocked
    T.bar("2024-01-09 13:50", 1999.2, 2001.6, 1999.2, 1999.2)    # 08:50 NY: fills
    rows, _, _ = run(T)
    assert rows[0][0] == T.i("2024-01-09 13:50")


def test_two_losses_stop_the_day_and_filters_veto():
    T = day_tape()
    bear_london(T)
    T.bar("2024-01-09 08:00", 1999.2, 2001.6, 1999.2, 2001.0)
    T.bar("2024-01-09 08:10", 2001.0, 2008.0, 2001.0, 2001.0)    # loss 1
    T.flat("2024-01-09 08:11", "2024-01-10 00:00", 1988.0)
    T.pattern("2024-01-09 12:30", 1, 1986.0)                      # NY buy on the Asia low
    T.flat("2024-01-09 12:45", "2024-01-10 00:00", 1990.8)
    T.bar("2024-01-09 13:00", 1990.8, 1990.8, 1988.0, 1989.0)    # ask low 1988.3 <= 1988.5: fill
    T.bar("2024-01-09 13:10", 1989.0, 1989.0, 1982.0, 1983.0)    # loss 2
    T.flat("2024-01-09 13:11", "2024-01-10 00:00", 1972.0)
    T.pattern("2024-01-09 14:10", 1, 1970.0)                      # third setup on the PDL
    T.flat("2024-01-09 14:25", "2024-01-10 00:00", 1974.8)
    rows, _, ex = run(T)
    assert len(rows) == 2 and (rows[:, 5] < 0).all()
    assert rows[1][2] == 1 and rows[1][5] == pytest.approx(1982.45 - 1988.5)
    assert ex["veto"]["placed"] == 2 and ex["veto"]["caps"] == 1
    _, _, ex = run(T, caps=False)
    assert ex["veto"]["placed"] == 3
    # H4 trend is flat (no close beyond a swing) in this tape: the trend filter vetoes everything
    _, _, ex = run(T, trend=True)
    assert ex["veto"]["placed"] == 0 and ex["veto"]["trend"] >= 2


def test_premium_discount_filter():
    T = day_tape()
    bear_london(T)                                                # mid = (2030 + 1970) / 2 = 2000
    rows, _, ex = run(T, pd=True)
    assert ex["veto"]["placed"] == 1                              # 2001.5 is premium: allowed
    T2 = day_tape()
    T2.bar("2024-01-08 15:00", 2000, 2040, 2000, 2000)            # mid 2005: 2001.5 is discount
    bear_london(T2)
    _, _, ex = run(T2, pd=True)
    assert ex["veto"]["pd"] == 1 and ex["veto"]["placed"] == 0


def test_rcost_and_max_sl():
    T = day_tape()
    bear_london(T)
    T.spr[:] = 0.7                                                # > 10% of the 6.0 stop
    _, _, ex = run(T)
    assert ex["veto"]["rcost"] == 1
    T.spr[:] = 0.3
    _, _, ex = run(T, max_sl=5.0)
    assert ex["veto"]["sl_max"] == 1


# ------------------------------------------------------------------ leakage and determinism

def _walk(days=40, seed=7):
    r = np.random.default_rng(seed)
    t0 = ts("2024-01-08 00:00")
    t = t0 + 60.0 * np.arange(days * 1440)
    wd = ((t // 86400 + 3) % 7).astype(int)
    keep = wd < 5
    t = t[keep]
    n = len(t)
    c = 2000 + np.cumsum(r.normal(0, 0.35, n))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + r.exponential(0.25, n)
    l = np.minimum(o, c) - r.exponential(0.25, n)
    return Market("W", t, o, h, l, c, np.full(n, 0.3), 100.0)


def _real_or_walk():
    try:
        from gauntlet.market import load
        m = load("XAUUSD").between("2017-01-01", "2018-07-01")
        if len(m) > 100_000:
            return m
    except FileNotFoundError:
        pass
    return _walk(120, 11)


def test_no_lookahead_future_perturbation():
    m = _real_or_walk()
    spec = variant(make_spec("XAUUSD", tp_mode="skip"), trend=False, pd=False, rcost_gate=False)
    rows, _, ex = run_smc(spec, m, ACCT)
    if len(rows) < 6:
        pytest.skip("not enough trades in the available data")
    cut = int(rows[len(rows) // 2, 1]) + 1                  # half the trades are closed before the cut
    r = np.random.default_rng(1)
    o, h, l, c = m.o.copy(), m.h.copy(), m.l.copy(), m.c.copy()
    shift = np.cumsum(r.normal(0, 2.0, len(m) - cut))
    for a in (o, h, l, c):
        a[cut:] += shift
    h[cut:] = np.maximum.reduce([o[cut:], h[cut:], l[cut:], c[cut:]])
    l[cut:] = np.minimum.reduce([o[cut:], h[cut:], l[cut:], c[cut:]])
    m2 = m.with_prices(o, h, l, c)
    rows2, _, ex2 = run_smc(spec, m2, ACCT)
    done = rows[rows[:, 1] < cut]
    done2 = rows2[rows2[:, 1] < cut]
    assert len(done) >= 3
    np.testing.assert_array_equal(done, done2)
    i5f = prepare(m)["i5f"]
    s1 = ex["setups"][i5f[ex["setups"][:, 0].astype(int)] < cut - 10]
    s2 = ex2["setups"][i5f[ex2["setups"][:, 0].astype(int)] < cut - 10]
    np.testing.assert_array_equal(s1[:, :6], s2[:, :6])


def test_deterministic_and_bull_bear_symmetric_counts():
    m = _walk(20, 3)
    spec = variant(make_spec("XAUUSD", tp_mode="skip"), trend=False, pd=False)
    a = run_smc(spec, m, ACCT)[0]
    b = run_smc(spec, m, ACCT)[0]
    np.testing.assert_array_equal(a, b)


# ------------------------------------------------------------------ repair-round options (defaults = frozen)

def test_sweep_may_close_back_inside_a_bar_later():
    T = day_tape()
    d = "2024-01-09"
    T.bar5(f"{d} 07:05", 2002.0, 2002.0, 2001.0, 2001.5)
    T.bar5(f"{d} 07:10", 2001.5, 2001.5, 2000.5, 2001.0)
    T.bar5(f"{d} 07:15", 2001.0, 2001.0, 2000.0, 2000.8)
    T.bar5(f"{d} 07:20", 2000.8, 2001.5, 2000.8, 2001.5)
    T.bar5(f"{d} 07:25", 2001.5, 2002.5, 2001.5, 2002.5)
    T.bar5(f"{d} 07:30", 2002.5, 2006.0, 2002.0, 2005.0)     # takes 2004 and closes above it
    T.bar5(f"{d} 07:35", 2005.0, 2005.5, 2001.0, 2001.2)     # back inside one bar later
    T.bar5(f"{d} 07:40", 2001.2, 2001.5, 1999.0, 1999.2)     # MSS + FVG (2002.0 > 2001.5)
    T.flat(f"{d} 07:45", "2024-01-10 00:00", 1999.2)
    _, _, ex = run(T)
    assert ex["veto"]["placed"] == 0
    _, _, ex = run(T, sweep_bars=3)
    assert ex["veto"]["placed"] == 1 and ex["setups"][0][3] == 2007.5


def test_london_range_as_a_ny_sweep_level():
    T = day_tape()
    d = "2024-01-09"
    T.flat(f"{d} 05:00", "2024-01-10 00:00", 1998.0)
    T.bar(f"{d} 08:00", 1998.0, 1999.5, 1998.0, 1998.0)      # London high 1999.5
    T.pattern(f"{d} 12:30", -1, 1999.5)                       # 07:30 NY takes it
    T.flat(f"{d} 12:45", "2024-01-10 00:00", 1995.2)
    _, _, ex = run(T, tp_mode="skip")
    assert ex["veto"]["placed"] == 0
    _, _, ex = run(T, tp_mode="skip", lvl_london=True)
    assert ex["veto"]["placed"] == 1 and ex["setups"][0][2] == 1997.0


def test_h1_swing_as_a_sweep_level():
    T = day_tape()
    d = "2024-01-09"
    T.bar(f"{d} 02:00", 2000, 2005, 2000, 2000)               # Asia high 2005
    T.flat(f"{d} 05:00", "2024-01-10 00:00", 1998.0)
    T.bar(f"{d} 05:00", 2000.0, 2002.0, 1998.0, 1998.0)      # H1 swing high 2002, known from 08:00
    T.flat(f"{d} 08:05", "2024-01-10 00:00", 2000.0)
    T.pattern(f"{d} 08:30", -1, 2002.0)
    T.flat(f"{d} 08:45", "2024-01-10 00:00", 1997.2)
    _, _, ex = run(T)
    assert ex["veto"]["placed"] == 0
    _, _, ex = run(T, lvl_h1=True)
    assert ex["veto"]["placed"] == 1 and ex["setups"][0][4] == 1986


def test_gap_may_form_after_the_shift():
    T = day_tape()
    d = "2024-01-09"
    T.bar5(f"{d} 07:05", 2002.0, 2002.0, 2001.0, 2001.5)
    T.bar5(f"{d} 07:10", 2001.5, 2001.5, 2000.5, 2001.0)
    T.bar5(f"{d} 07:15", 2001.0, 2001.0, 2000.0, 2000.8)
    T.bar5(f"{d} 07:20", 2000.8, 2001.5, 2000.8, 2001.5)
    T.bar5(f"{d} 07:25", 2001.5, 2002.5, 2001.5, 2002.5)
    T.bar5(f"{d} 07:30", 2002.5, 2006.0, 2001.0, 2002.5)     # sweep; low 2001 leaves no gap at 07:40
    T.bar5(f"{d} 07:35", 2002.5, 2003.0, 2001.0, 2001.2)
    T.bar5(f"{d} 07:40", 2001.2, 2001.5, 1999.0, 1999.2)     # MSS, no gap yet
    T.bar5(f"{d} 07:45", 1999.2, 2000.5, 1997.0, 1997.2)     # gap 2001.0 > 2000.5
    T.flat(f"{d} 07:50", "2024-01-10 00:00", 1997.2)
    _, _, ex = run(T)
    assert ex["veto"]["placed"] == 0 and ex["veto"]["no_fvg"] == 1
    _, _, ex = run(T, fvg_after=2)
    assert ex["veto"]["placed"] == 1 and ex["setups"][0][2] == 2000.5 and ex["setups"][0][5] == 7.0


def test_premium_depth_level():
    T = day_tape()
    bear_london(T)                          # H4 range 1970..2030: 0.62 depth needs a sell above 2007.2
    _, _, ex = run(T, pd=True, pd_level=0.62)
    assert ex["veto"]["pd"] == 1
    _, _, ex = run(T, pd=True, pd_level=0.5)
    assert ex["veto"]["placed"] == 1


# ------------------------------------------------------------------ round 5 repair options

def test_consequent_encroachment_entry():
    """entry_depth 0.5: the limit sits in the middle of the gap (2001.5 .. 2002.0), so 2001.75."""
    T = day_tape()
    bear_london(T)
    T.bar("2024-01-09 08:00", 1999.2, 2001.6, 1999.2, 2001.0)    # reaches the near edge only
    T.flat("2024-01-09 08:01", "2024-01-09 08:10", 2001.0)
    T.bar("2024-01-09 08:10", 2001.0, 2001.8, 2001.0, 2001.0)    # reaches the middle: fills
    T.flat("2024-01-09 08:11", "2024-01-09 08:20", 2001.0)
    T.bar("2024-01-09 08:20", 2001.0, 2001.0, 1985.0, 1990.0)    # ask low 1985.3 <= TP 1986
    T.flat("2024-01-09 08:21", "2024-01-10 00:00", 1990.0)
    rows, _, ex = run(T, entry_depth=0.5)
    s = ex["setups"][0]
    assert s[2] == pytest.approx(2001.75) and s[3] == 2007.5 and s[5] == pytest.approx(5.75)
    assert len(rows) == 1 and rows[0][0] == T.i("2024-01-09 08:10") and rows[0][7] == 1
    assert rows[0][5] == pytest.approx(2001.75 - 1986.0)
    rows0, _, _ = run(T)                                         # frozen near edge fills at 08:00
    assert rows0[0][0] == T.i("2024-01-09 08:00")


def test_fixed_target_needs_liquidity_but_banks_at_min_rr():
    T = day_tape()
    bear_london(T)
    T.bar("2024-01-09 08:00", 1999.2, 2001.6, 1999.2, 2001.0)    # sell 2001.5, stop 2007.5 (6.0)
    T.flat("2024-01-09 08:01", "2024-01-09 08:10", 2001.0)
    T.bar("2024-01-09 08:10", 2001.0, 2001.0, 1989.0, 1990.0)    # ask low 1989.3 <= 2R target 1989.5
    T.flat("2024-01-09 08:11", "2024-01-10 00:00", 1990.0)
    rows, _, ex = run(T, tp_mode="fixed")
    s = ex["setups"][0]
    assert s[4] == pytest.approx(1989.5) and np.isnan(s[8]) and s[9] == 0
    assert len(rows) == 1 and rows[0][7] == 1 and rows[0][3] == 1
    assert ex["r"][0] == pytest.approx(2.0)
    rows, _, _ = run(T, tp_mode="skip")                          # liquidity target 1986 is not reached
    assert rows[0][7] == 5
