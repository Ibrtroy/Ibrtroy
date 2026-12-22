"""Hand-computed answers for the grid-recovery diagnostic engine (gauntlet/recovery.py)."""
import numpy as np
import pytest

from gauntlet import recovery as rec
from gauntlet.engine import atr_wilder, run_basket

SPR = 0.1


def bars(rows):
    """rows: list of (open, high, low, close)."""
    a = np.array(rows, dtype=float)
    return a[:, 0], a[:, 1], a[:, 2], a[:, 3]


def arr(rows, pause=None, spr=SPR, scale=False):
    o, h, l, c = bars(rows)
    n = len(o)
    unit = o / rec.REF_PRICE if scale else np.ones(n)
    return (o, h, l, c, np.full(n, spr), unit, 1.0 / unit,
            np.zeros(n, np.int8) if pause is None else np.asarray(pause, np.int8), np.zeros(n, np.int8))


def go(rows, keep=100, pause=None, spr=SPR, **kw):
    base = dict(D=1.0, S1=1.0, S2=1.0, m=1.0, N=10, T=1.0, X=0.0, slip=0.0, lev=0.0, eq0=1000.0)
    base.update(kw)
    return rec.run_one(arr(rows, pause, spr), rec.params(**base), keep_rows=keep)


# ------------------------------------------------------------------ lots

def test_lot_ladder_matches_the_published_video_sequence():
    assert rec.lot_ladder(1.667, 8) == [0.01, 0.02, 0.03, 0.05, 0.08, 0.13, 0.22, 0.37]
    assert sum(rec.lot_ladder(1.67, 15)) == pytest.approx(33.76)
    assert rec.lot_ladder(2.0, 5) == [0.01, 0.02, 0.04, 0.08, 0.16]
    assert rec.lot_ladder(1.0, 4) == [0.01] * 4


def test_nonrecursive_ilan_rule_does_not_match_the_video():
    # round(lot0 * m^k) at m=1.667 gives 0.21 and 0.36 at levels 7-8, the video shows 0.22 and 0.37
    seq = [np.floor(0.01 * 1.667 ** k * 100 + 0.5) / 100 for k in range(8)]
    assert seq[6:] == [0.21, 0.36]


# ------------------------------------------------------------------ straddle

def test_buy_stop_triggers_on_ask_and_tp_from_breakeven():
    # placed at open 100: buy stop at ask 101.1, sell stop at bid 99
    rows = [(100, 100.2, 99.9, 100.1), (100.1, 101.0, 100.0, 100.9), (101, 102.2, 100.9, 102.1)]
    s, b = go(rows)
    assert len(b) == 1
    r = b[0]
    assert (r[0], r[1], r[2], r[3], r[7]) == (1, 2, 1, 1, 1)
    assert r[8] == pytest.approx(101.1)          # filled at the ask level
    assert r[5] == pytest.approx(1.0)            # TP 1$ above breakeven on 0.01 lot (1 oz)
    assert r[9] == pytest.approx(0.1)            # one spread paid


def test_oco_both_sides_reachable_uses_the_mt5_path():
    up = [(100, 101.5, 98.5, 101.2)]      # closed up: low first, the sell stop fills and is then under water
    dn = [(100, 101.5, 98.5, 98.8)]       # closed down: high first, the buy stop fills
    _, b = go(up, N=1)
    assert b[0][2] == -1 and b[0][8] == pytest.approx(99.0)
    _, b = go(dn, N=1)
    assert b[0][2] == 1 and b[0][8] == pytest.approx(101.1)
    # single mode: exactly one basket was opened
    assert len(b) == 1


def test_trigger_bar_target_uses_only_the_path_after_the_fill():
    # closed up: buy fills on the way up at 101.1; the low 99.5 came BEFORE the fill, so the
    # add level (bid 100.0) is not touched after the entry
    rows = [(100, 102.5, 99.5, 102.0)]
    _, b = go(rows, N=5)
    assert b[0][3] == 1 and b[0][7] == 1 and b[0][5] == pytest.approx(1.0)
    # closed down: high first (target reached at 102.2 bid) before the low
    rows = [(100, 102.5, 95.0, 95.5)]
    _, b = go(rows, N=5)
    assert b[0][2] == 1 and b[0][3] == 1 and b[0][7] == 1


def test_gap_through_a_pending_level_fills_at_the_open():
    rows = [(100, 100.1, 99.95, 100.0), (103, 103.5, 102.8, 103.2)]
    _, b = go(rows, T=50.0, keep=5)
    assert b[0][2] == 1 and b[0][8] == pytest.approx(103.1)   # ask open 103.1, not 101.1


# ------------------------------------------------------------------ grid

def test_two_spacings_and_target_recalculated_after_each_add():
    # sell stop at 99 fills in bar 0, then the market climbs: sells are added every 1$ x5, then every 2$
    climb = [(98.95 + 0.5 * k, 99.45 + 0.5 * k, 98.95 + 0.5 * k, 99.45 + 0.5 * k) for k in range(24)]
    rows = [(100, 100.0, 98.9, 98.95)] + climb + [(110.95, 111.0, 100.0, 100.0)]
    s, b = go(rows, S1=1.0, S2=2.0, N=8, m=1.0, T=1.0)
    r = b[0]
    lv = [99, 100, 101, 102, 103, 104, 106, 108]     # 5 adds at 1$, then 2$
    assert r[3] == 8 and r[8] == pytest.approx(np.mean(lv))
    # target 1$ below the average, in ask terms, reached in the last bar
    assert r[1] == 25 and r[7] == 1 and r[5] == pytest.approx(8.0)
    # with one spacing the ladder is 99..106
    _, b = go(rows, S1=1.0, S2=1.0, N=8, m=1.0, T=1.0)
    assert b[0][8] == pytest.approx(np.mean(np.arange(99, 107)))


def test_martingale_ladder_weights_the_average():
    rows = [(100, 100.0, 98.9, 98.95), (98.95, 101.05, 98.95, 101.0), (101, 101, 90.0, 90.0)]
    _, b = go(rows, m=2.0, N=3, T=0.5, S1=1.0)
    r = b[0]
    lots = [0.01, 0.02, 0.04]
    px = [99, 100, 101]
    avg = sum(a * p for a, p in zip(lots, px)) / sum(lots)
    assert r[4] == pytest.approx(0.07) and r[8] == pytest.approx(avg)
    assert r[5] == pytest.approx(0.07 * 100 * 0.5)
    assert r[10] == pytest.approx(0.04)


def test_target_after_same_bar_adds_fills_at_the_target_not_the_open():
    # bar 1 opens at 98.95 (ask 99.05), climbs to add 0.02 and 0.04, then falls through the new
    # target 99.93: the exit is 99.93, never the better open that came before the adds
    rows = [(100, 100.0, 98.9, 98.95), (98.95, 101.05, 98.95, 101.0)]
    _, b = go(rows, m=2.0, N=3, T=0.5)
    assert b[0][1] == 1 and b[0][5] == pytest.approx(3.5)
    # run_basket's rule (parity mode only) would book the open: 9.65
    _, b = go(rows, m=2.0, N=3, T=0.5, tp_next=2)
    assert b[0][5] == pytest.approx(9.65)


def test_no_add_beyond_the_kill_level():
    # kill at 1.5$: after sells at 99 and 100 the loss at 101 would be 3$, so the third add never fills
    rows = [(100, 100.0, 98.9, 98.95), (98.95, 102.0, 98.95, 101.9)]
    _, b = go(rows, N=5, X=0.0015, T=50.0, eq0=1000.0)
    assert b[0][3] == 2 and b[0][7] == 2 and b[0][5] == pytest.approx(-1.5)


def test_tp_next_bar_sensitivity_skips_the_target_on_the_add_bar():
    # bar 1 adds at 101 and then touches the target: allowed by default, deferred with tp_next
    rows = [(100, 100.0, 98.9, 98.95), (98.95, 101.05, 97.0, 97.5), (97.5, 97.6, 97.4, 97.5)]
    _, b0 = go(rows, N=3, T=0.5)
    _, b1 = go(rows, N=3, T=0.5, tp_next=1)
    assert b0[0][1] == 1 and b1[0][1] == 2


# ------------------------------------------------------------------ risk

def test_kill_switch_at_x_percent_of_balance_and_gap_fill():
    rows = [(100, 100.0, 98.9, 98.95), (98.95, 104.0, 98.95, 103.9)]
    s, b = go(rows, N=1, X=0.004, T=50.0, eq0=1000.0)     # 4$ loss on 1 oz: ask 103.0
    assert b[0][7] == 2 and b[0][5] == pytest.approx(-4.0)
    assert s["kills"] == 1 and s["first_kill"] == 1
    gap = [(100, 100.0, 98.9, 98.95), (106, 106.5, 105.0, 106.0)]
    _, b = go(gap, N=1, X=0.004, T=50.0, eq0=1000.0)
    assert b[0][5] == pytest.approx(-(106.1 - 99.0))       # open is already through the level


def test_margin_rejects_adds_and_stop_out_closes_everything():
    # 1:100 on a 40$ account at price 100: the 0.32 lot order needs 32$ margin
    rows = [(100, 100.0, 98.9, 98.95), (98.95, 130.0, 98.95, 129.0)]
    s, b = go(rows, m=2.0, N=20, S1=1.0, T=50.0, X=0.0, lev=100.0, eq0=40.0)
    r = b[0]
    lots, last = [0.01], 0.01
    # replay by hand: adds at 100, 101, ... while equity >= margin of the whole basket
    fills = [99.0]
    while True:
        nl = round(last * 2, 2)
        p = fills[-1] + 1
        tot = lots + [nl]
        px = fills + [p]
        eq = 40 + sum(q * 100 * (a - (p + SPR)) for q, a in zip(lots, fills))
        if eq < sum(q * 100 * a / 100 for q, a in zip(tot, px)):
            break
        lots.append(nl)
        fills.append(p)
        last = nl
    assert r[3] == len(lots)
    assert r[7] == 7 and s["stopout"] == 1
    avg = sum(q * a for q, a in zip(lots, fills)) / sum(lots)
    mg = sum(q * a for q, a in zip(lots, fills))      # 1:100 -> margin = lots * price
    # equity at the stop-out price is exactly half the margin
    assert 40 + r[5] == pytest.approx(0.5 * mg, abs=1e-6)
    assert r[8] == pytest.approx(avg)


def test_pause_blocks_new_straddles_only():
    rows = [(100, 101.6, 99.9, 101.5)] * 1 + [(101.5, 103, 101, 102.5)]
    s, b = go(rows, pause=[1, 1])
    assert s["n"] == 0
    # an open basket keeps adding and reaching its target inside the pause
    rows = [(100, 100.0, 98.9, 98.95), (98.95, 100.05, 98.95, 100.0), (100, 100, 98.0, 98.0)]
    s, b = go(rows, pause=[0, 1, 1], N=5, T=0.5)
    assert b[0][3] == 2 and b[0][7] == 1 and b[0][1] == 2


def test_pending_orders_are_removed_by_the_pause_and_placed_again():
    rows = [(100, 100.5, 99.5, 100), (100, 100.5, 99.5, 100), (100, 101.5, 99.95, 101.4)]
    s, b = go(rows, pause=[0, 1, 1])
    assert s["n"] == 0
    s, b = go(rows, pause=[0, 1, 0], T=50.0)
    assert len(b) == 1 and b[0][0] == 2


def test_dual_mode_holds_both_sides_at_once():
    # up bar: the sell stop fills first at 99, then the buy stop at 101.1 (ask); both stay open
    rows = [(100, 101.5, 98.5, 101.2), (101.2, 101.3, 101.1, 101.2)]
    s, b = go(rows, mode=1, T=50.0, N=1)
    assert len(b) == 2 and sorted(b[:, 2].tolist()) == [-1, 1]
    assert s["max_orders"] == 2
    s, _ = go(rows, mode=0, T=50.0, N=1)
    assert s["max_orders"] == 1


# ------------------------------------------------------------------ scaling

def _walk(n=6000, seed=3, p0=1500.0, vol=0.35):
    r = np.random.default_rng(seed)
    c = p0 + np.cumsum(r.normal(0, vol, n))
    o = np.concatenate([[p0], c[:-1]]) + r.normal(0, 0.05, n)
    h = np.maximum(o, c) + np.abs(r.normal(0, vol, n))
    l = np.minimum(o, c) - np.abs(r.normal(0, vol, n))
    return o, h, l, c


def test_results_do_not_depend_on_the_price_level():
    o, h, l, c = _walk()
    n = len(o)
    base = (np.full(n, 0.2), o / rec.REF_PRICE)
    a1 = (o, h, l, c, base[0], base[1], 1 / base[1], np.zeros(n, np.int8), np.zeros(n, np.int8))
    k = 0.31
    o2 = o * k
    u2 = o2 / rec.REF_PRICE
    a2 = (o2, h * k, l * k, c * k, base[0], u2, 1 / u2, np.zeros(n, np.int8), np.zeros(n, np.int8))
    p = rec.params(D=1, S1=3, S2=6, m=1.667, N=10, T=1, X=0.3, eq0=50_000)
    s1, b1 = rec.run_one(a1, p, keep_rows=5000)
    s2, b2 = rec.run_one(a2, p, keep_rows=5000)
    assert s1["n"] > 50 and s1["n"] == s2["n"]
    np.testing.assert_allclose(b1[:, [0, 1, 2, 3, 4, 5, 6, 7]], b2[:, [0, 1, 2, 3, 4, 5, 6, 7]], rtol=1e-6)


def test_run_many_matches_run_one():
    o, h, l, c = _walk(4000, 9)
    n = len(o)
    u = o / rec.REF_PRICE
    a = (o, h, l, c, np.full(n, 0.2), u, 1 / u, np.zeros(n, np.int8), np.zeros(n, np.int8))
    P = np.vstack([rec.params(D=1, S1=3, m=m, N=N, T=1, X=x, eq0=50_000, mode=md)
                   for m, N, x, md in ((1.3, 10, 0.3, 0), (2.0, 15, 0.0, 1), (1.667, 10, 0.2, 1))])
    out = rec.run_many(a, P, [0, 500, 100], [n, n, 3000])
    for k, (p, s0, s1) in enumerate(zip(P, (0, 500, 100), (n, n, 3000))):
        one, _ = rec.run_one(a, p, s0, s1)
        np.testing.assert_allclose(out[k], [one[x] for x in rec.SUMMARY])


def test_skipping_quiet_bars_changes_nothing():
    o, h, l, c = _walk(60_000, 11, 3000.0, 0.9)
    n = len(o)
    r = np.random.default_rng(5)
    u = o / rec.REF_PRICE
    pause = ((np.arange(n) % 1440 >= 1245) & (np.arange(n) % 1440 < 1395)).astype(np.int8)
    a = (o, h, l, c, r.uniform(0.2, 0.7, n), u, 1 / u, pause, np.zeros(n, np.int8))
    rows = [dict(mode=md, D=D, S1=S, m=m, N=N, T=T, X=X, eq0=eq0, comm=cm, lev=lev, tp_next=tn)
            for md in (0, 1) for D in (1.0, 3.0) for S in (3.0, 5.0) for m in (1.3, 2.0) for N in (1, 12)
            for T in (1.0,) for X in (0.0, 0.2) for eq0, cm, lev, tn in ((50_000, 0, 500, 0), (600, 3, 500, 1), (3000, 0, 100, 0))]
    A = rec.run_many(a, np.vstack([rec.params(**k) for k in rows]), [0] * len(rows), [n] * len(rows))
    B = rec.run_many(a, np.vstack([rec.params(walk=1, **k) for k in rows]), [0] * len(rows), [n] * len(rows))
    assert A[:, rec.SUMMARY.index("stopout")].sum() > 0 and A[:, rec.SUMMARY.index("kills")].sum() > 0
    np.testing.assert_allclose(A, B, rtol=1e-7, atol=1e-5)
    for k in (rows[1], rows[-2]):       # basket records too, not only the summary
        s1, b1 = rec.run_one(a, rec.params(**k), keep_rows=20_000)
        s2, b2 = rec.run_one(a, rec.params(walk=1, **k), keep_rows=20_000)
        np.testing.assert_allclose(b1, b2, rtol=1e-7, atol=1e-5)


# ------------------------------------------------------------------ parity with the audited engine

@pytest.mark.parametrize("seed,max_orders,sl", [(1, 1, 0.02), (2, 4, 0.05), (3, 6, 0.2)])
def test_parity_with_run_basket(seed, max_orders, sl):
    """m = 1, equal spacings, signal entries, no margin model and kill = sl_pct must reproduce
    engine.run_basket record for record."""
    o, h, l, c = _walk(20_000, seed, 1800.0, 0.4)
    n = len(o)
    r = np.random.default_rng(seed + 100)
    spr = r.uniform(0.1, 0.6, n)
    sig = np.where(r.random(n) < 0.2, r.choice([-1, 1], n), 0).astype(np.int8)
    atr = atr_wilder(h, l, c, 14)
    zero = np.zeros(n, np.int8)
    ref = run_basket(o, h, l, c, spr, atr, sig, zero, zero, np.zeros(n, np.int64), max_orders, 1.5, 1.0,
                     sl, 0.01, 100.0, 10 ** 9, 0.05, 3.0, 2000.0, 1e9, 1e9, 0)
    unit = np.concatenate([[atr[0]], atr[:-1]])
    a = (o, h, l, c, spr, unit, np.ones(n), zero, sig)
    p = rec.params(mode=2, D=0, S1=1.5, S2=1.5, m=1.0, N=max_orders, T=1.0, X=sl, slip=0.05, comm=3.0,
                   lev=0.0, eq0=2000.0, tp_next=2)
    s, b = rec.run_one(a, p, keep_rows=len(ref) + 10)
    assert len(ref) > 60
    assert s["n"] == len(ref)
    np.testing.assert_allclose(b[:, :10], ref[:, :10], rtol=1e-12, atol=1e-9)
