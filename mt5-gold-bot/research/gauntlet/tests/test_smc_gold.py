"""SMC Gold (CodeBase 77639): hand-made setups, and trade-by-trade parity with the slow port."""
import numpy as np
import pytest

import ref_smc_gold as ref
from gauntlet import smc_gold as sg
from gauntlet import smc_placebo as pb
from gauntlet.market import Market
from gauntlet.smc import ny_clock

ACCT = {"name": "t", "equity": 10_000.0, "risk_pct": 0.01, "slip": 0.02, "lot": 0.01}
MONDAY = 1325462400.0                                       # 2012-01-02 00:00 UTC


def expand(rows, spread=0.10, t0=MONDAY):
    """M15 candles -> M1 bars that visit open, low, high, close (up bar) or open, high, low, close."""
    O, H, L, C = [], [], [], []
    for o, h, l, c in rows:
        a, b = (l, h) if c >= o else (h, l)
        pts = [o, a, a, a, b, b, b, c, c, c, c, c, c, c, c]
        p = o
        for x in pts:
            O.append(p), C.append(x), H.append(max(p, x)), L.append(min(p, x))
            p = x
    n = len(O)
    return Market("T", t0 + 60.0 * np.arange(n), *(np.array(x, float) for x in (O, H, L, C)), np.full(n, spread), 100.0)


FLAT = [(100, 100.5, 99.5, 100)] * 210                      # 50 H1 closes for the EMA, ATR = 1
RAISE = [(100, 103.5, 99.9, 103)] + [(103, 103.5, 102.5, 103)] * 14
SWEEP = [(103, 103.2, 102.0, 102.8)]                         # 0.5 under the swing low at 102.5, closes above it
CONFIRM = [(102.8, 103.6, 102.7, 103.5)]                     # closes above the sweep body's top at 103
UP = [(103.5, 104.5, 103.3, 104.4), (104.4, 108, 104.2, 107.8), (107.8, 108, 107.5, 107.8)]
SETUP = FLAT + RAISE + SWEEP + CONFIRM + UP


def mirror(rows):
    return [(200 - o, 200 - l, 200 - h, 200 - c) for o, h, l, c in rows]


def run(m, **kw):
    return sg.run_gold(sg.make_spec(), m, ACCT, **kw)


def test_a_long_setup_end_to_end():
    m = expand(SETUP)
    rows, st, ex = run(m)
    assert len(rows) == 1
    k = len(FLAT + RAISE + SWEEP + CONFIRM)                 # entry at the open of the bar after the confirmation
    r = rows[0]
    assert r[0] == 15 * k and r[2] == 1
    tr = [max(h, pc) - min(l, pc) for (_, h, l, _), (*_, pc) in zip(SETUP[k - 14:k], SETUP[k - 15:k - 1])]
    sl = 102.0 - 0.10 * np.mean(tr)
    fill = 103.5 + 0.10 + 0.02
    qty = 100.0 / (103.6 - sl)                              # 1% of 10,000 over the planned stop
    assert r[8] == pytest.approx(fill) and r[4] == pytest.approx(qty / 100)
    assert r[5] == pytest.approx(2 * (fill - sl) * qty)
    assert ex["r"][0] == pytest.approx(r[5] / 100) and ex["exits"] == {"tp": 1}
    assert r[9] == pytest.approx(qty * 0.12)                # spread and one slip


def test_the_short_is_the_mirror_image():
    m = expand(mirror(SETUP), spread=1e-9)
    up = run(expand(SETUP, spread=1e-9))[0]
    rows, _, _ = run(m)
    assert len(rows) == 1 and rows[0, 2] == -1 and rows[0, 0] == up[0, 0]
    assert rows[0, 5] == pytest.approx(up[0, 5], rel=1e-6)


def test_a_stop_costs_one_planned_risk_plus_slippage():
    m = expand(FLAT + RAISE + SWEEP + CONFIRM + [(103.5, 103.6, 101, 101.2), (101.2, 101.5, 101, 101.2)])
    rows, _, ex = run(m)
    assert ex["exits"] == {"sl": 1} and -1.06 < ex["r"][0] < -1.0


@pytest.mark.parametrize("change", ["late", "trend", "spread", "weak"])
def test_the_filters_block_the_same_setup(change):
    wait = [(102.8, 102.95, 102.6, 102.8)]
    if change == "late":                                    # confirmation on the fourth bar
        m = expand(FLAT + RAISE + SWEEP + wait * 3 + CONFIRM + UP)
        assert len(run(expand(FLAT + RAISE + SWEEP + wait * 2 + CONFIRM + UP))[0]) == 1
    elif change == "trend":                                 # the same shape under a falling average
        drop = [(110, 110.5, 109.5, 110)] * 210 + [(110, 110.1, 102.5, 103)] + RAISE[1:]
        m = expand(drop + SWEEP + CONFIRM + UP)
    elif change == "spread":
        m = expand(SETUP, spread=0.61)
    else:                                                   # a confirmation bar with almost no range
        m = expand(FLAT + RAISE + SWEEP + [(102.99, 103.06, 102.98, 103.05)] + UP)
    assert len(run(m)[0]) == 0


def test_positions_do_not_cross_a_hole_in_the_data():
    head = expand(FLAT + RAISE + SWEEP + CONFIRM + [(103.5, 103.8, 103.2, 103.5)] * 4)
    tail = expand([(103.5, 109, 103.4, 108)] * 4, t0=head.t[-1] + 6 * 86400)
    m = Market("T", *(np.r_[getattr(head, x), getattr(tail, x)] for x in ("t", "o", "h", "l", "c", "spr")), 100.0)
    rows, _, ex = run(m)
    assert len(rows) == 1 and rows[0, 1] == len(head) - 1 and ex["exits"] == {"end": 1}
    seg = sg.segments(m.t)
    assert seg.tolist() == [0, len(head), len(m)]
    ny = expand([(1, 1, 1, 1)] * 8, t0=1356998400.0 - 3600)     # crosses into 2013
    assert sg.segments(ny.t).tolist() == [0, 60, 120]


# ------------------------------------------------------------------ parity with the slow port

def slow(m, delay=0, spread_mult=1.0):
    nymin, _, _ = ny_clock(m.t)
    return ref.Terminal(m.t, m.o, m.h, m.l, m.c, m.spr * spread_mult, nymin, 100.0, ACCT["slip"], delay).run()


def random_tape(seed, days=170):
    m = pb.random_market(days, seed=seed)
    m.spr = np.random.default_rng(seed).choice([0.1, 0.3, 0.55, 0.7], len(m), p=[0.4, 0.3, 0.2, 0.1])
    return m


def assert_same(fast, ex, sl):
    assert len(fast) == len(sl) > 25
    a = np.array([[x[0], x[1], x[2], x[3], x[4], x[5]] for x in sl])
    assert np.array_equal(fast[:, [0, 1, 2]], a[:, :3])
    assert np.allclose(fast[:, 8], a[:, 3]) and np.allclose(fast[:, 4] * 100, a[:, 4])
    assert np.allclose(fast[:, 5], a[:, 5])
    names = [sg.EXIT[int(k)] for k in fast[:, 7]]
    assert names == [x[6] for x in sl]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_parity_with_the_line_by_line_port(seed):
    m = random_tape(seed)
    rows, _, ex = run(m)
    assert_same(rows, ex, slow(m))


def test_parity_one_minute_late_and_with_wider_spreads():
    m = random_tape(4)
    rows, _, ex = run(m, delay=1, spread_mult=1.5)
    assert_same(rows, ex, slow(m, delay=1, spread_mult=1.5))


def test_the_same_expert_on_an_hourly_chart(monkeypatch):
    """Repair S1R: only the chart changes, every input keeps its default."""
    m = pb.random_market(400, seed=11).between("2012-01-01", "2013-01-01")
    spec = sg.make_spec(tf=60)
    assert spec["tf"] == 60 and spec["params"] == sg.make_spec()["params"] and "tf" not in sg.make_spec()
    monkeypatch.setattr(ref, "ChartSeconds", 3600)
    rows, _, ex = sg.run_gold(spec, m, ACCT)
    assert_same(rows, ex, slow(m))
    assert len(rows) < len(run(m)[0]) / 2                   # and it is not the M15 result


@pytest.mark.parametrize("name,key,value", [
    ("InpSwingLookback", "lookback", 4), ("InpConfirmBars", "confirm_bars", 2), ("InpMinSweepATR", "sweep_atr", 0.05),
    ("InpSLBufferATR", "sl_buf", 0.3), ("InpMinSLATR", "min_sl", 1.2), ("InpMinConfirmATR", "min_confirm", 0.9),
    ("InpTrendEMA", "ema", 30), ("InpRewardRatio", "rr", 1.5)])
def test_every_input_is_wired_to_the_same_rule(monkeypatch, name, key, value):
    m = random_tape(5, days=120)
    base = run(m)[0]
    monkeypatch.setattr(ref, name, value)
    spec = sg.make_spec()
    spec["params"][key] = value
    rows, _, ex = sg.run_gold(spec, m, ACCT)
    s = slow(m)
    assert len(rows) == len(s) and np.array_equal(rows[:, :3], np.array([x[:3] for x in s]))
    assert np.allclose(rows[:, 5], [x[5] for x in s])
    assert not (len(base) == len(rows) and np.allclose(base[:, 5], rows[:, 5]))     # the input matters
