"""v2 features from the video review: cost share, payoff, locked risk, martingale guard,
timeframes, niches, illusion index, veto scorecard, second engine."""
import copy
import json
import random

import numpy as np
import pytest

from gauntlet.diagnostics import attribution, illusion
from gauntlet.engine import stats
from gauntlet.evolve import evolve
from gauntlet.gates import Gauntlet
from gauntlet.ledger import Ledger
from gauntlet.market import Market, resample
from gauntlet.spec import SEED_SWING_BASKET, lock_risk, mutate, retime, run
from test_engine import bars, run as engine_run
from test_pipeline import ACCT, FakeZones, synth


def test_cost_column_is_spread_plus_slip():
    o, h, l, c = bars(highs={3: 101.5})
    b = engine_run(o, h, l, c)
    pnl, cost = b[0][5], b[0][9]
    assert cost == pytest.approx(0.1)            # 1 oz x 0.1 spread, no slip, no commission
    assert pnl + cost == pytest.approx(1.1)      # result before costs


def test_payoff_and_breakeven_win():
    b = np.zeros((4, 10))
    b[:, 5] = [1.0, 1.0, 1.0, -6.0]               # 75% wins, still a loser
    b[:, 9] = 0.5
    s = stats(b, 1000)
    assert s["win"] == 0.75 and s["payoff"] == pytest.approx(1 / 6)
    assert s["breakeven_win"] == pytest.approx(6 / 7)
    assert s["cost_share"] == pytest.approx(2.0 / 4.5)  # pre-cost gains 1.5 x 3 = 4.5


def test_risk_is_locked():
    with pytest.raises(ValueError):
        mutate(SEED_SWING_BASKET, "set", random.Random(0), section="basket", key="sl_pct", value=0.05)
    greedy = copy.deepcopy(SEED_SWING_BASKET)
    greedy["basket"]["sl_pct"] = 0.5
    acct = dict(ACCT, risk_lock={"sl_pct": 0.01, "daily_dd_pct": 0.03})
    assert lock_risk(greedy, acct)["basket"]["sl_pct"] == 0.01
    m = synth(20_000, 9)
    _, s_greedy = run(greedy, m, acct)
    _, s_plain = run(SEED_SWING_BASKET, m, acct)
    assert s_greedy == s_plain                      # the spec's own risk is ignored


def test_evolve_never_changes_risk_and_spreads_families(tmp_path):
    led = Ledger(tmp_path / "l.db")
    evolve(FakeZones(), ACCT, led, budget=20, children=2, seed=3, log=lambda *_: None)
    specs = [json.loads(t["spec"]) for t in led.trials()]
    assert {s["basket"]["sl_pct"] for s in specs} == {0.02}
    fam = {}
    for s in specs:
        fam[s["family"]] = fam.get(s["family"], 0) + 1
    assert len(fam) >= 5 and min(fam.values()) >= 0.12 * len(specs)
    f = led.funnel()
    assert f["trials"] == 20 and "unrecorded" not in f["reason"]


def test_martingale_guard_rejects_at_g0(tmp_path):
    led = Ledger(tmp_path / "l.db")
    s = copy.deepcopy(SEED_SWING_BASKET)
    s["basket"]["lot_mult"] = 2.0
    tid = led.new_trial(s, "m", None, 0, "t")
    rep = Gauntlet(FakeZones(), ACCT, led, tid).run(s)
    assert rep.furthest == "G0" and "martingale" in rep.results[0].symptoms
    assert rep.reason == "martingale"


def test_resample_values_and_no_lookahead():
    m = synth(600, 2, start=1_499_999_400)  # aligned to a 15-minute boundary
    r = resample(m, 15)
    assert r.tf == 15 and len(r) == 40
    assert r.o[0] == m.o[0] and r.c[0] == m.c[14]
    assert r.h[0] == m.h[:15].max() and r.l[0] == m.l[:15].min()
    alt = m.with_prices(m.o.copy(), m.h.copy(), m.l.copy(), m.c.copy())
    alt.c[300:] += 50
    alt.h[300:] += 50
    ra = resample(alt, 15)
    assert np.array_equal(ra.c[:20], r.c[:20]) and np.array_equal(ra.h[:20], r.h[:20])


def test_retime_keeps_wall_clock():
    s = dict(copy.deepcopy(SEED_SWING_BASKET), tf=1)
    s["filters"]["trend_len"] = 600
    h = retime(s, 60)
    assert h["tf"] == 60 and h["filters"]["trend_len"] == 20 and h["basket"]["time_stop"] == 4


def test_spec_and_market_timeframes_must_match():
    with pytest.raises(ValueError):
        run(dict(SEED_SWING_BASKET, tf=15), synth(2000, 1), ACCT)


def test_illusion_flags_high_win_rate_losers():
    m = synth(5000, 3)
    b = np.zeros((40, 10))
    b[:, 1] = np.arange(40) * 120 + 60
    b[:, 5] = np.where(np.arange(40) % 10 == 9, -30.0, 1.0)   # 90% wins, net loss
    out = illusion(b, m, 2000)
    assert out["win_rate"] == pytest.approx(0.9)
    assert out["full_period_net_usd"] < 0
    assert out["breakeven_win_rate"] > out["win_rate"]


def test_attribution_scores_every_active_filter():
    s = copy.deepcopy(SEED_SWING_BASKET)
    s["filters"]["trend_len"] = 300
    out = attribution(s, synth(40_000, 4), ACCT)
    comps = out["components"]
    assert {"session", "trend_filter", "news_guard", "rollover_guard", "daily_lock"} <= set(comps)
    for row in comps.values():
        assert row["verdict"] in {"earns_its_keep", "hurts", "inconsistent_curve_fit_risk", "no_effect"}


def test_vectorbt_crosscheck_agrees_on_simple_setting():
    from gauntlet.crosscheck import crosscheck
    s = copy.deepcopy(SEED_SWING_BASKET)
    s["family"], s["params"] = "breakout", {"lookback": 60}
    out = crosscheck(s, synth(30_000, 5), ACCT)
    assert out["engine"]["n"] > 50
    assert out["passed"], out


def test_session_drift_fires_once_a_day_at_entry_minute():
    from gauntlet.spec import build_signal
    m = synth(3 * 1440, 7, start=1_500_076_800)  # midnight UTC
    s = copy.deepcopy(SEED_SWING_BASKET)
    s["family"], s["params"] = "session_drift", {"entry_min": 23 * 60 + 15, "side": 1}
    s["filters"]["session"], s["filters"]["weekdays"] = [0, 24], [0, 1, 2, 3, 4, 5, 6]
    sig = build_signal(s, m)
    assert (sig != 0).sum() == 3 and set(np.flatnonzero(sig) % 1440) == {23 * 60 + 15}


def test_today_level_scaling_keeps_percent_moves_and_spread():
    from gauntlet.zones import Zones
    m = synth(5000, 8)
    z = Zones(m)
    z.__dict__["ref_price"] = 3 * float(np.median(m.c))
    t = z._today(m)
    assert np.allclose(np.diff(np.log(t.c)), np.diff(np.log(m.c)))
    assert np.array_equal(t.spr, m.spr) and t.meta["price_scale"] == pytest.approx(3.0)
