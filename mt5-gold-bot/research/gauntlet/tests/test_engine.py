"""Hand-computed answers for the basket engine."""
import numpy as np
import pytest

from gauntlet.engine import run_basket, stats

N = 12


def bars(lows=None, highs=None, opens=None):
    o = np.full(N, 100.0)
    h = np.full(N, 100.2)
    l = np.full(N, 99.9)
    c = np.full(N, 100.0)
    for src, dst in ((lows, l), (highs, h), (opens, o)):
        for i, v in (src or {}).items():
            dst[i] = v
    return o, h, l, c


def run(o, h, l, c, sig_at=1, side=1, max_orders=3, step_atr=1.0, tp_atr=1.0, sl_pct=0.01,
        comm=0.0, slip=0.0, block=None, flat=None, time_stop=1000, daily=1.0):
    sig = np.zeros(N, dtype=np.int8)
    sig[sig_at] = side
    return run_basket(o, h, l, c, np.full(N, 0.1), np.ones(N), sig,
                      np.zeros(N, np.int8) if block is None else block,
                      np.zeros(N, np.int8) if flat is None else flat,
                      np.zeros(N, np.int64), max_orders, step_atr, tp_atr, sl_pct,
                      0.01, 100.0, time_stop, slip, comm, 1000.0, daily, 1.0, 0)


def test_long_take_profit_next_bar_open_fill():
    o, h, l, c = bars(highs={3: 101.5})
    b = run(o, h, l, c)
    assert len(b) == 1
    open_i, close_i, side, k, lots, pnl, mae, reason, avg = b[0][:9]
    assert (open_i, close_i, side, k, reason) == (2, 3, 1, 1, 1)
    assert avg == pytest.approx(100.1)          # ask = bid open + spread
    assert pnl == pytest.approx(1.0)            # 0.01 lot * 100 oz * (101.1 - 100.1)


def test_grid_adds_fixed_lot_then_basket_stop():
    o, h, l, c = bars(lows={3: 97.8, 4: 95.0}, highs={3: 98.0})
    b = run(o, h, l, c)
    _, close_i, _, k, lots, pnl, _, reason, avg = b[0][:9]
    assert k == 3 and lots == pytest.approx(0.03)   # no martingale: 3 x 0.01
    assert avg == pytest.approx(99.1)               # (100.1 + 99.1 + 98.1) / 3
    assert (close_i, reason) == (4, 2)
    assert pnl == pytest.approx(-10.0)              # 1% of 1000 equity


def test_max_orders_cap():
    o, h, l, c = bars(lows={3: 90.0})
    b = run(o, h, l, c, max_orders=2, sl_pct=0.5)
    assert b[0][3] == 2


def test_sl_beats_tp_inside_same_bar():
    o, h, l, c = bars(lows={3: 90.0}, highs={3: 110.0})
    b = run(o, h, l, c, max_orders=1)
    assert b[0][7] == 2


def test_gap_through_stop_fills_at_open():
    o, h, l, c = bars(lows={3: 80.0}, opens={3: 85.0})
    b = run(o, h, l, c, max_orders=1)
    assert b[0][7] == 2
    assert b[0][5] == pytest.approx(0.01 * 100 * (85.0 - 100.1))


def test_short_mirror_take_profit():
    o, h, l, c = bars(lows={3: 98.5})
    b = run(o, h, l, c, side=-1)
    _, _, side, _, _, pnl, _, reason, avg = b[0][:9]
    assert side == -1 and reason == 1
    assert avg == pytest.approx(100.0)              # sell at bid open
    assert pnl == pytest.approx(1.0)                # exit ask 99.0


def test_commission_and_slippage_cost():
    o, h, l, c = bars(highs={3: 101.5})
    b = run(o, h, l, c, comm=7.0, slip=0.05)
    # entry 100.15, tp 101.15 hit, exit 101.10, commission 0.07
    assert b[0][5] == pytest.approx(0.01 * 100 * (101.10 - 100.15) - 0.07)


def test_block_prevents_entry_and_flat_forces_close():
    o, h, l, c = bars()
    blk = np.zeros(N, np.int8)
    blk[2] = 1
    assert len(run(o, h, l, c, block=blk)) == 0
    fl = np.zeros(N, np.int8)
    fl[5] = 1
    b = run(o, h, l, c, flat=fl)
    assert (b[0][1], b[0][7]) == (5, 4)


def test_stats_drawdown_uses_floating_loss():
    rec = np.array([[0, 1, 1, 1, .01, 5.0, -50.0, 1, 100], [2, 3, 1, 1, .01, -5.0, -5.0, 2, 100]])
    s = stats(rec, 1000.0)
    assert s["max_dd_usd"] == pytest.approx(50.0)
    assert s["pf"] == pytest.approx(1.0)


def test_run_stops_at_ruin():
    o, h, l, c = bars(lows={3: 1.0})
    sig = np.zeros(N, dtype=np.int8)
    sig[1] = 1
    sig[6] = 1
    b = run_basket(o, h, l, c, np.full(N, 0.1), np.ones(N), sig, np.zeros(N, np.int8), np.zeros(N, np.int8),
                   np.zeros(N, np.int64), 1, 1.0, 1.0, 5.0, 1.0, 100.0, 1000, 0.0, 0.0, 1000.0, 9.0, 1.0, 0)
    assert len(b) == 1 and b[0][5] < -1000
