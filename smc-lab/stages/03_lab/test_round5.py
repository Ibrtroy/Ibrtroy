"""Tests of round5.py and of the exit limits it takes from round4.py. Made-up ticks and bars only."""
import json
import subprocess
import types
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import round4 as r4
import round5 as r5
from test_round4 import fake_loader, fake_world, ns, ticks, walk_m1

FREE = dict(hold=None, friday_close=False)


def one(tk, at, d=1, stop=10.0, target=2.0, **exits):
    x = r4.walk(tk, np.array([ns(at)]), np.array([d]), np.array([[stop]]), False, np.array([[[target]]]), np.array([r4.MULT]), **exits)
    return dict(R=x["R"][0, 0, 0], exit=x["exit"][0, 0, 0], fill=x["fill"][0])


def test_a_trade_longer_than_two_hours_reaches_the_target_only_without_a_limit():
    tk = ticks(("12:00:01", 2000, 2000.1), ("14:30:00", 2001, 2001.1), ("17:00:00", 2025, 2025.1))
    free, held = one(tk, "2023-03-14 12:00:00", **FREE), one(tk, "2023-03-14 12:00:00")
    assert free["R"] == pytest.approx(2.0) and free["exit"] == ns("2023-03-14 17:00:00")
    assert held["R"] == pytest.approx(0.09) and held["exit"] == ns("2023-03-14 14:30:00")


def test_a_gap_over_the_stop_fills_at_the_first_price_after_it_or_the_worse_one_a_second_later():
    for first, second in ((1970.0, 1968.0), (1970.0, 1975.0)):
        tk = ticks(("2023-03-17 19:30:01", 2000, 2000.1), ("2023-03-17 20:59:00", 1999, 1999.1),
                   ("2023-03-19 22:00:00", first, first + .1), ("2023-03-19 22:00:01", second, second + .1))
        x = one(tk, "2023-03-17 19:30:00", **FREE)
        assert x["R"] == pytest.approx((min(first, second) - 2000.1) / 10) and x["exit"] == ns("2023-03-19 22:00:01")


def test_nothing_closes_on_friday_but_nothing_enters_late_either():
    tk = ticks(("2023-03-17 19:30:01", 2000, 2000.1), ("2023-03-17 20:45:30", 2001, 2001.1), ("2023-03-20 09:00:00", 2025, 2025.1))
    assert one(tk, "2023-03-17 19:30:00", **FREE)["exit"] == ns("2023-03-20 09:00:00")
    assert np.isnan(one(tk, "2023-03-17 20:44:59", **FREE)["fill"])


def test_unresolved_gives_nan():
    tk = ticks(("12:00:01", 2000, 2000.1), ("17:00:00", 2001, 2001.1))
    assert np.isnan(one(tk, "2023-03-14 12:00:00", **FREE)["R"])


def test_a_trade_that_crosses_months_is_finished_with_joined_months(monkeypatch):
    parts = {"2023-03": ticks(("2023-03-31 12:00:01", 2000, 2000.1)), "2023-04": ticks(("2023-04-20 12:00:00", 2001, 2001.1)),
             "2023-05": ticks(("2023-05-20 12:00:00", 2025, 2025.1))}
    empty = tuple(a[:0] for a in parts["2023-03"])
    monkeypatch.setattr(r4, "load_month", lambda p: parts.get(str(p), empty))
    args = (np.array([ns("2023-03-31 12:00:00")]), np.array([1]), np.array([[10.0]]), False, np.array([[[2.0]]]), np.array([r4.MULT]))
    months = pd.period_range("2023-03", "2023-06", freq="M")
    assert np.isnan(r4.resolve(*args, months, **FREE)["R"]).all()  # the first week of April only
    assert r4.resolve(*args, months, following=3, **FREE)["R"][0, 0, 0] == pytest.approx(2.0)
    assert np.isnan(r4.resolve(*args, months[:2], following=3, **FREE)["R"]).all()  # May is not allowed


def test_fee():
    def nights(a, b, d=1):
        t = [np.array([ns(x, "America/New_York")]) for x in (a, b)]
        return r5.fee(t[0], t[1], np.array([d]), np.array([2000.0]))[0] / (2000 * 1888.8 * 0.001 / 3541.116)

    assert nights("2023-03-13 10:00", "2023-03-14 10:00", -1) == 0
    assert nights("2023-03-13 10:00", "2023-03-13 16:59") == 0
    assert nights("2023-03-13 16:00", "2023-03-13 17:00") == 1
    assert nights("2023-03-13 17:00", "2023-03-14 16:00") == 0
    assert nights("2023-03-15 16:00", "2023-03-15 18:00") == 3  # Wednesday
    assert nights("2023-03-17 16:00", "2023-03-20 10:00") == 1  # Friday to Monday
    assert nights("2023-03-13 10:00", "2023-03-20 10:00") == 7  # a week
    for day, hour in (("2023-01-10", 22), ("2023-07-11", 21)):  # 17:00 New York in UTC, winter and summer
        t = lambda h, m: np.array([ns(f"{day} {h:02d}:{m:02d}")])
        args = np.array([1]), np.array([2000.0])
        assert r5.fee(t(hour - 1, 0), t(hour - 1, 59), *args)[0] == 0 and r5.fee(t(hour - 1, 0), t(hour, 0), *args)[0] > 0


def test_one_open_over_long_trades_drops_the_overlapping_signals():
    h = 3600 * r4.SEC
    s = dict(fill_t=np.array([0, 5, 30, 50, 80]) * h, exit=np.array([48, 6, 31, 90, 81])[:, None, None] * h, R=np.ones((5, 1, 1)))
    assert r4.kept(s, np.ones(5, bool), 0, 0).tolist() == [0, 3]


def test_open_trades_are_counted_and_an_early_one_stops_the_run():
    fill = np.array([ns("2026-10-02"), ns("2026-12-20"), ns("2026-09-30")])
    last = pd.Period("2026-12", "M")
    assert r5.open_trades(fill, np.array([True, True, False]), last) == dict(at_end_of_data=2, others=0)
    with pytest.raises(RuntimeError):
        r5.open_trades(fill, np.array([True, False, True]), last)


def test_longest_losing_run():
    assert r5.losing_run(np.array([-1, -1, 2, -1, -1, -1, 2.0])) == 3 and r5.losing_run(np.array([2.0])) == 0


# round 4 must stay as it was

def old_round4():
    """round4.py as committed before round 5."""
    src = subprocess.run(["git", "show", "55144a0:smc-lab/stages/03_lab/round4.py"], cwd=Path(__file__).parent,
                         capture_output=True, text=True, check=True).stdout
    old = types.ModuleType("round4_old")
    old.__file__ = r4.__file__
    exec(compile(src, "round4_old", "exec"), old.__dict__)
    return old


def test_round4_defaults_give_identical_arrays(monkeypatch):
    old = old_round4()
    rng = np.random.default_rng(5)
    step = rng.integers(1, 40, 120_000) * 10 ** 9 // 2
    step[::7000] += 49 * 3600 * 10 ** 9  # weekend-sized gaps
    t = ns("2023-03-01") + np.cumsum(step)
    bid = np.rint((1900 + np.cumsum(rng.normal(0, .15, len(t)))) * 1000).astype(np.int32)
    tk = t, bid, bid + rng.integers(20, 400, len(t)).astype(np.int32)
    n = 3000
    dec = np.sort(rng.integers(t[0], t[-1], n))
    d = rng.choice((-1, 1), n)
    dist = rng.uniform(.5, 12, (n, 2))
    tgt = np.stack([np.full((n, 2), 1.0), np.full((n, 2), np.inf), np.full((n, 2), 3.0)], 2)
    args = tk, dec, d, dist, False, tgt, np.array([r4.MULT, r4.MULT, r4.DIST])
    a, b = old.walk(*args), r4.walk(*args)
    for k in a:
        assert np.array_equal(a[k], b[k], equal_nan=a[k].dtype.kind == "f"), k
    assert (~np.isnan(a["R"])).sum() > 3000 and (a["fill_t"] < 0).any()

    m1 = walk_m1()
    meta = pd.DataFrame(dict(dec=ns("2023-03-02") + np.arange(150) * 17 * 3600 * 10 ** 9, d=rng.choice((-1, 1), 150), hour=9))
    ctx = r4.context(m1, np.array([ns("2023-04-07 12:30")]))
    sets = []
    for mod in (old, r4):
        fake_world(monkeypatch, m1)
        mod.load_month = r4.load_month
        sets.append(mod.build(meta, np.full((150, 1), 3.0), False, np.full((150, 1, 1), 2.0), [r4.MULT], ctx, r4.SEEN))
    for k, v in sets[0].items():
        if k == "meta":
            assert v.equals(sets[1][k])
        elif k == "removed":
            assert v == sets[1][k]
        else:
            assert np.array_equal(v, sets[1][k], equal_nan=v.dtype.kind == "f"), k


# the whole step

def test_run_on_fake_data_writes_once(tmp_path, monkeypatch):
    m1 = walk_m1("2025-10-01", "2026-03-01", 3)
    fake_world(monkeypatch, m1)
    asked = []
    monkeypatch.setattr(r5.engine, "load", lambda s, a, z: asked.append((a, z)) or fake_loader(m1)(s, a, z))
    monkeypatch.setattr(r5.ev, "trial_sharpes", lambda: (np.random.default_rng(0).normal(0, 0.05, 100), 100))
    monkeypatch.setattr(r5, "OUT", tmp_path)
    monkeypatch.setattr(r4, "NEWS", tmp_path / "news.csv")
    (tmp_path / "news.csv").write_text("date,time,kind\n" + "".join(f"{y}-01-07,08:30,NFP\n" for y in range(2017, 2027)))
    r5.run()
    res = json.loads((tmp_path / "round5.json").read_text())
    assert asked == [("2017-01-01", "2026-12-31")] and res["tries"] == 543_459 and res["tries_q5"] == 543_770
    a, b, all_ = (res["blocks"][k] for k in ("A", "B", "ALL"))
    assert a["n"] + b["n"] == all_["n"] > 20 and a["n"] > 0 and b["n"] > 0
    assert all_["stopped"] + all_["target"] == pytest.approx(1) and all_["hours_mean"] > 0 and 0 <= all_["over_17"] <= 1
    assert set(res["splits"]) == {"NY", "REST", "busy", "calm", "buy", "sell"} and set(res["years"]) == {"2025", "2026"}
    assert res["splits"]["buy"]["n"] + res["splits"]["sell"]["n"] == all_["n"]
    assert set(res["with_fee"]) == {"A", "B", "ALL"} and res["with_fee"]["ALL"]["mean_R"] <= all_["mean_R"]
    assert res["two_hours"]["ALL"]["n"] >= all_["n"]
    assert len(res["conditions"]) == 6 and res["verdict"] in ("passed on old prices", "unproven", "rejected")
    assert res["verdict"] == ("passed on old prices" if all(res["conditions"].values()) else "unproven" if all_["mean_R"] > 0 else "rejected")
    with pytest.raises(SystemExit, match="once"):
        r5.run()
