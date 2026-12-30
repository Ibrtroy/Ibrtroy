"""Tests of forward.py on made-up bars and ticks, plus one look at old, open prices that prints only counts."""
import io
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import forward as fw

r4 = fw.r4
from test_round4 import fake_loader, fake_world, ns, walk_m1  # noqa: E402  (forward puts 03_lab on the path)


def test_a_file_written_before_its_month_was_over_is_stale(tmp_path):
    f, p = tmp_path / "x.pkl", pd.Period("2026-12", "M")
    assert fw.stale(f, p)  # missing
    f.write_text("x")
    for when, old in (("2026-12-30 01:57", True), ("2026-12-31 23:59:59", True), ("2027-01-01 00:00:01", False)):
        t = pd.Timestamp(when, tz="UTC").timestamp()
        os.utime(f, (t, t))
        assert fw.stale(f, p) == old, when


def test_last_finished_month():
    assert str(fw.last_month(pd.Timestamp("2026-12-30 10:00", tz="UTC"))) == "2026-11"
    assert str(fw.last_month(pd.Timestamp("2027-01-01 00:00", tz="UTC"))) == "2026-12"


def a_set(R, fill=None, exit=None, risk=None, rnd=0.0):
    n = len(R)
    R = np.asarray(R, float)
    fill = np.arange(n) * r4.DAY + ns("2027-01-04 10:00") if fill is None else np.asarray(fill)
    return dict(R=R[:, None, None], fill_t=fill, exit=(fill + 60 * r4.SEC if exit is None else np.asarray(exit))[:, None, None],
                risk=np.ones((n, 1)) if risk is None else np.asarray(risk, float)[:, None], R_copy=np.full((n, 1, 1, 200), rnd),
                slip_stop=np.full((n, 1, 1), np.nan), slip_in=np.zeros(n), spread=np.zeros(n))


def test_an_unresolved_trade_holds_back_everything_after_it():
    s = a_set([1, np.nan, np.nan, 1, 1], risk=[1, np.nan, 1, 1, 1])  # the second never passed the entry rules
    assert fw.final(s, ns("2028-01-01")).tolist() == [0]
    s["R"][2] = -1.0
    assert fw.final(s, ns("2028-01-01")).tolist() == [0, 2, 3, 4]
    assert fw.final(s, s["exit"][3, 0, 0]).tolist() == [0, 2]  # a stop on the last tick could still fill worse


def check(tmp_path, old, new):
    f = tmp_path / "log.csv"
    fw.write_log(f, old)
    before = f.read_bytes()
    fw.write_log(f, new)
    return before, f.read_bytes()


def line(cell, hour, R=1.0, target=2010.0):
    return dict(cell=cell, fill_time=f"2027-01-04 {hour:02d}:00:00.000", side="buy", entry=2000.0, stop=1995.0, target=target,
                exit_time=f"2027-01-04 {hour:02d}:30:00.000", exit=2000 + 5 * R, R=R, usd=5 * R, spread=0.2)


def test_the_log_only_grows(tmp_path):
    old = pd.DataFrame([line("D", 10), line("X", 11, target=np.nan)], columns=fw.COLUMNS)
    new = pd.DataFrame([line("D", 10, 1 + 1e-9), line("X", 11, target=np.nan), line("O", 9)], columns=fw.COLUMNS)
    before, after = check(tmp_path, old, new)  # O comes late but goes after the old lines
    assert after.startswith(before) and after.count(b"\n") == 4
    for bad in ([line("D", 10, -1)], [line("D", 9), line("D", 10)], []):
        with pytest.raises(SystemExit, match="log"):
            fw.write_log(tmp_path / "log.csv", pd.DataFrame(bad + [line("X", 11, target=np.nan), line("O", 9)], columns=fw.COLUMNS))
        assert (tmp_path / "log.csv").read_bytes() == after


def verdict(R, **kw):
    s = a_set(R, **kw)
    return fw.status(s, np.arange(len(R)), 100, 250)


def test_status_recording_futility_and_the_one_judgement():
    good = np.tile([2.0, -1.0], 200)
    assert verdict(-np.ones(99)) == "recording" and verdict(-np.ones(100)) == "rejected"
    assert verdict(np.tile([1.0, -1.0], 50)) == "rejected"  # mean exactly 0 at the early number
    assert verdict(good[:100]) == verdict(good[:249]) == "recording"
    assert verdict(good[:250]) == "survived on new prices"
    assert verdict(good[:250], rnd=1.0) == "unproven"  # random entries do better
    fade = np.r_[good[:100], -np.ones(150)]
    assert verdict(fade[:249]) == "recording" and verdict(fade) == "rejected"
    assert verdict(np.r_[good[:250], -np.ones(400)]) == "survived on new prices"  # later trades cannot change it
    assert verdict(np.r_[-np.ones(100), np.full(500, 9.0)]) == "rejected"


# whole runs on made-up prices

@pytest.fixture
def world(tmp_path, monkeypatch):
    m1 = walk_m1("2026-07-01", "2027-03-01", 4)
    fake_world(monkeypatch, m1)
    monkeypatch.setattr(fw.engine, "load", lambda s, a, z: fake_loader(m1)(s, a, z))
    monkeypatch.setattr(fw, "prepare", lambda months: None)  # no download
    monkeypatch.setattr(r4, "NEWS", tmp_path / "news.csv")
    (tmp_path / "news.csv").write_text("date,time,kind\n2026-07-02,08:30,NFP\n2027-01-08,08:30,NFP\n")
    return tmp_path


def table(out):
    return json.loads((out / "forward.json").read_text())["cells"]


def test_zero_trades(world):
    fw.run(end="2026-11", out=world)
    assert list(pd.read_csv(world / "log.csv").columns) == fw.COLUMNS and len(pd.read_csv(world / "log.csv")) == 0
    for name, c in table(world).items():
        assert c["n"] == 0 and c["status"] == "recording" and c["last_day"] is None and c["needed_n"] == fw.CELLS[name][0]


def test_two_months_in_turn_only_add_lines_and_a_verdict_stays(world):
    fw.run(end="2027-01", out=world)
    first = (world / "log.csv").read_bytes()
    fw.run(end="2027-02", out=world)
    log = pd.read_csv(world / "log.csv")
    assert (world / "log.csv").read_bytes().startswith(first) and len(log) > first.count(b"\n") - 1
    assert set(log.cell) == {"D", "O", "X"} and (log.fill_time >= "2026-12-30").all()
    d = log[log.cell == "D"]
    assert np.allclose(d.usd, d.R * (d.entry - d.stop).abs(), atol=1e-6) and np.allclose((d.target - d.entry).abs(), 2 * (d.entry - d.stop).abs())
    cells = table(world)
    assert cells["D"]["n"] == len(d) and cells["D"]["usd_total"] == pytest.approx(d.usd.sum()) and cells["D"]["last_day"] == "2027-02-26"
    res = json.loads((world / "forward.json").read_text())
    res["cells"]["X"]["status"] = "unproven"
    (world / "forward.json").write_text(json.dumps(res))
    fw.run(end="2027-02", out=world)
    assert table(world)["X"]["status"] == "unproven"


def test_a_year_without_news_dates_stops_the_run(world):
    (world / "news.csv").write_text("date,time,kind\n2026-07-02,08:30,NFP\n")
    with pytest.raises(SystemExit, match="2027"):
        fw.run(end="2027-01", out=world)
    assert not (world / "log.csv").exists()


# old, already open prices: the same code must give round 4's trades and a log that only grows

SETS = fw.ev.SRC / "round4_sets.pkl"


@pytest.mark.skipif(not (SETS.exists() and r4._have(r4._base(pd.Period("2025-10", "M")))), reason="no real data here")
def test_on_2025_the_log_only_grows_and_matches_round_4(tmp_path, capsys):
    logs = []
    for end in ("2025-09", "2025-10"):
        fw.run(detect="2025-02-01", since="2025-08-01", end=end, out=tmp_path)
        logs.append((tmp_path / "log.csv").read_bytes())
    fresh = tmp_path / "fresh"
    fw.run(detect="2025-02-01", since="2025-08-01", end="2025-10", out=fresh)
    prefix = logs[1].startswith(logs[0])
    one = pd.read_csv(fresh / "log.csv")
    capsys.readouterr()  # nothing of the results is printed
    assert prefix
    sets = pd.read_pickle(SETS)
    with capsys.disabled():
        print()
        for cell, name, mask, i, g in (("D", "lesson_5m", lambda m: r4.PATTERNS["P10"](m), 1, 1), ("X", "lead_X50", lambda m: True, 0, 0)):
            s = sets[name]
            x = r4.kept(s, np.asarray(mask(s["meta"]), bool) & (s["meta"].dec.to_numpy() >= ns("2025-08-01")), i, g)
            a = one[one.cell == cell]
            old = dict(fill=pd.to_datetime(s["fill_t"][x]).floor("ms"), R=s["R"][x, i, g])
            k = len(a)
            same = k <= len(x) and (pd.to_datetime(a.fill_time).to_numpy() == old["fill"][:k].to_numpy()).all() and np.allclose(a.R, old["R"][:k], atol=1e-6)
            left = int((old["fill"][k:] < pd.Timestamp("2025-10-31 20:00")).sum())
            print(f"{cell}: {k} trades, round 4 has {int((old['fill'] < pd.Timestamp('2025-11-01')).sum())} to the end of October, "
                  f"{'equal' if same and not left else 'DIFFERENT'}; first log {int((pd.read_csv(io.BytesIO(logs[0])).cell == cell).sum())}")
            assert same and not left and k > 20


def test_a_month_that_cannot_be_fetched_stops_the_run_and_keeps_the_old_file(tmp_path, monkeypatch):
    monkeypatch.setattr(fw, "DATA", tmp_path)
    monkeypatch.setattr(r4, "TICKS", tmp_path)
    monkeypatch.setattr(fw.subprocess, "run", lambda *a, **k: None)  # the archive has nothing
    old = tmp_path / f"{fw.ev.SYMBOL}_2026_12.pkl"
    old.write_text("half a month")
    t = pd.Timestamp("2026-12-30", tz="UTC").timestamp()
    os.utime(old, (t, t))
    with pytest.raises(SystemExit, match="2026-12"):
        fw.prepare([pd.Period("2026-12", "M")])
    assert old.read_text() == "half a month"
