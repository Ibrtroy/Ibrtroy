import numpy as np
import pandas as pd
import pytest

import evaluate as ev


def test_grid_has_the_registered_number_of_trials():
    assert len(list(ev.cells())) == 936


def test_day_clusters_do_not_count_copies_as_new_evidence():
    r = np.random.default_rng(0).normal(0.1, 1, 300)
    day = np.arange(300)
    once, copied = ev.day_t(r, day), ev.day_t(np.repeat(r, 4), np.repeat(day, 4))
    assert abs(once - copied) < 1e-9


def test_bootstrap_bound_separates_edge_from_noise():
    g = np.random.default_rng(3)
    day = np.repeat(np.arange(500), 2)
    assert ev.boot_lower(g.normal(0.3, 1, 1000), day) > 0
    assert ev.boot_lower(g.normal(0.0, 1, 1000), day) < 0


def test_deflated_sharpe_punishes_many_trials():
    g = np.random.default_rng(1)
    r = g.normal(0.08, 1, 1000)
    few, many = g.normal(0, 0.03, 5), g.normal(0, 0.03, 936)
    assert ev.deflated_sharpe(r, few) > ev.deflated_sharpe(r, many)


def test_ranking_is_win_rate_first_then_smaller_adverse_move():
    base = dict(pattern="P01", tf=5, entry="REJ", stop="ZONE", target="1R", n=300, mean_R=.1, years_pos=3, pf=1.2)
    g = pd.DataFrame([dict(base, win=.60, mae=.9), dict(base, win=.59, mae=.3), dict(base, win=.50, mae=.1),
                      dict(base, win=.90, mae=.1, n=50), dict(base, win=.80, mae=.1, mean_R=-.1)])
    assert list(ev.candidates(g).index) == [1, 0, 2]


def test_each_round_opens_the_first_closed_chunk_once(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "OUT", tmp_path)
    monkeypatch.setattr(ev, "trial_sharpes", lambda: (np.zeros(3), 3))
    seen = []
    monkeypatch.setattr(ev, "judge", lambda frozen, period, trials, tried: seen.append(period) or [dict(cell=frozen[0], verdict="survived")])
    with pytest.raises(SystemExit):
        ev.main("round1")  # nothing frozen
    assert not seen
    (tmp_path / "frozen2.json").write_text('[["OB+MSS", 5, "REJ", "ZONE", "1R"]]')
    ev.main("round2")
    with pytest.raises(SystemExit):
        ev.main("round2")
    (tmp_path / "frozen3.json").write_text('[["P01", 5, "REJ", "ZONE", "1R"]]')
    ev.main("round3")
    ev.main("final")
    assert seen == ["h1", "h2", "final"]


def test_random_copies_keep_hour_month_side_and_risk(monkeypatch):
    idx = pd.date_range("2024-01-02", "2024-02-28", freq="min")
    m1 = pd.DataFrame(dict(o=100.0, ao=100.0, sp=0.0), index=idx)
    n = 40
    g = np.random.default_rng(0)
    x = pd.DataFrame(dict(t_entry=idx[g.integers(0, len(idx), n)], d=np.where(np.arange(n) % 2, 1, -1), price=100.0))
    x["stop_ZONE"] = x.price - x.d * (1 + np.arange(n))
    x["liq"] = x.price + x.d * 3 * (1 + np.arange(n))
    seen = {}

    def spy(fake, _):
        seen["f"] = fake
        return fake.assign(R_ZONE_LIQ=np.arange(len(fake)) % 7.0)

    monkeypatch.setattr(ev.engine, "outcomes", spy)
    out = ev.random_means(x, "ZONE", "LIQ", m1, reps=7)
    f = seen["f"]
    want = x.loc[x.index.repeat(7)].reset_index(drop=True)
    key = lambda t: list(zip((ny := pd.DatetimeIndex(t).tz_localize("UTC").tz_convert(ev.engine.NY)).month, ny.hour))
    assert key(f.t_entry) == key(want.t_entry)
    assert (f.d.to_numpy() == want.d.to_numpy()).all()
    assert np.allclose((f.price - f.stop_ZONE).abs(), (want.price - want.stop_ZONE).abs())
    assert list(out) == [0, 1, 2, 3, 4, 5, 6]  # one mean per copy


def test_judge_loads_the_whole_hidden_chunk(monkeypatch):
    asked = []
    monkeypatch.setattr(ev.engine, "load", lambda symbol, start, end: asked.append((start, end)))
    assert ev.judge([], "h1", np.zeros(3), 3) == []
    assert asked[0][0] == pd.Timestamp("2017-01-01") and asked[0][1].date() == pd.Timestamp("2018-12-31").date()
