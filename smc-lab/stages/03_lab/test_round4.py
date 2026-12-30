"""Tests of round4.py (the owner's nine rules). Made-up ticks and bars; the only real-data check is on 2023-03, a seen month."""
import io
import json
import zipfile

import numpy as np
import pandas as pd
import pytest

import round4 as r4


def ns(when, zone="UTC"):
    return pd.Timestamp(when).tz_localize(zone).value


def test_convert_parses_milliseconds_and_sorts(tmp_path):
    csv = ('"Exness","Symbol","Timestamp","Bid","Ask"\n'
           '"e","X","2022-01-03 01:00:00.500Z",1800.002,1800.202\n'
           '"e","X","2022-01-03 01:00:00.123Z",1800.001,1800.201\n')
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as z:
        z.writestr("a.csv", csv)
    r4.convert(tmp_path / "a.zip", tmp_path / "XAUUSDm_2022_01")
    t, bid, ask = (np.load(tmp_path / f"XAUUSDm_2022_01_{k}.npy") for k in ("t", "bid", "ask"))
    assert t.tolist() == [ns("2022-01-03 01:00:00.123"), ns("2022-01-03 01:00:00.500")]
    assert bid.tolist() == [1800001, 1800002] and ask.tolist() == [1800201, 1800202]
    assert t.dtype == np.int64 and bid.dtype == np.int32


def test_fetch_refuses_hidden_months_without_frozen_cells(tmp_path, monkeypatch):
    monkeypatch.setattr(r4, "OUT", tmp_path)
    monkeypatch.setattr(r4, "TICKS", tmp_path)
    monkeypatch.setattr(r4.subprocess, "run", lambda *a, **k: pytest.fail("must not download"))
    for month in ("2021-12", "2026-01"):
        with pytest.raises(SystemExit):
            r4.fetch(pd.Period(month, "M"))
    (tmp_path / "frozen4.json").write_text("[]")
    with pytest.raises(SystemExit):
        r4.fetch(pd.Period("2017-01", "M"))


# the tick resolver

def ticks(*rows):
    """(time, bid, ask) rows. Times are UTC strings on a Tuesday unless a date is given."""
    t = np.array([ns(w if "-" in w else f"2023-03-14 {w}") for w, _, _ in rows])
    return t, np.array([round(b * 1000) for _, b, _ in rows], np.int32), np.array([round(a * 1000) for _, _, a in rows], np.int32)


def one(tk, d=1, stop=10.0, targets=(1.0,), mode=None, is_price=False, at="12:00:00"):
    """One trade decided at `at`; stop is a distance unless is_price, targets are R multiples unless mode says else."""
    dec = np.array([ns(at if "-" in at else f"2023-03-14 {at}")])
    mode = np.array(mode if mode is not None else [r4.MULT] * len(targets))
    x = r4.walk(tk, dec, np.array([d]), np.array([[stop]]), is_price, np.array([[targets]], float), mode)
    return {k: v[0] for k, v in x.items()}


def test_entry_waits_one_second_and_pays_ask_or_bid():
    tk = ticks(("11:59:59", 2000.0, 2000.1), ("12:00:00.999", 2001.0, 2001.1), ("12:00:01", 2002.0, 2002.1), ("15:00", 2002.0, 2002.1))
    long, short = one(tk), one(tk, -1)
    assert long["fill"] == 2002.1 and short["fill"] == 2002.0
    assert long["fill_t"] == ns("2023-03-14 12:00:01") and long["spread"] == pytest.approx(0.1)
    assert long["slip_in"] == pytest.approx(2.0) and short["slip_in"] == pytest.approx(-2.0)  # against the last tick before the decision


def test_no_tick_within_five_minutes_means_no_trade():
    assert one(ticks(("12:05:00", 2000, 2000.1), ("15:00", 2000, 2000.1)))["fill"] == 2000.1
    late = one(ticks(("12:05:00.001", 2000, 2000.1), ("15:00", 2000, 2000.1)))
    assert np.isnan(late["fill"]) and np.isnan(late["R"]).all()


def test_stop_at_ten_spreads_trades_and_just_under_does_not():
    tk = ticks(("12:00:01", 2000.0, 2000.2), ("15:00", 2000.0, 2000.2))
    for d in (1, -1):
        assert not np.isnan(one(tk, d, stop=2.0)["R"]).any()
        assert np.isnan(one(tk, d, stop=1.999)["R"]).all()


def test_stop_fills_at_the_worse_of_the_two_ticks():
    for d, first, second in ((1, 1990.0, 1988.0), (1, 1988.0, 1990.0), (-1, 2010.0, 2012.0), (-1, 2012.0, 2010.0)):
        sp = 0.2
        q = lambda p: (p, p + sp) if d > 0 else (p - sp, p)  # the closing side is p
        tk = ticks(("12:00:01", 2000.0 - (d < 0) * sp, 2000.0 + (d > 0) * sp), ("12:10:00", *q(first)), ("12:10:00.500", *q(2000 - d * 30)),
                   ("12:10:01", *q(second)), ("15:00", *q(2000)))
        x = one(tk, d, stop=2000.0 + d * sp - d * 10, is_price=True)
        worse = min(first, second) if d > 0 else max(first, second)
        assert x["R"][0, 0] == pytest.approx(d * (worse - x["fill"]) / 10)
        assert x["exit"][0, 0] == ns("2023-03-14 12:10:01")
        assert x["slip_stop"][0, 0] == pytest.approx(d * (x["fill"] - d * 10 - worse))


def test_target_fills_at_its_own_price():
    for d in (1, -1):
        sp = 0.1
        q = lambda p: (p, p + sp) if d > 0 else (p - sp, p)
        fill = 2000 + d * 0.05
        tk = ticks(("12:00:01", 1999.95, 2000.05), ("12:30:00", *q(fill + d * 25)), ("15:00", *q(2000)))
        x = one(tk, d, targets=(1.0, 2.0, 3.0))
        assert x["R"][0].tolist()[:2] == pytest.approx([1.0, 2.0]) and x["exit"][0, 0] == ns("2023-03-14 12:30:00")
        assert x["R"][0, 2] == pytest.approx(d * (2000 - fill) / 10)  # 3R not reached: time exit
        price = one(tk, d, targets=(fill + d * 12, fill + d * 9, np.nan), mode=(r4.PRICE,) * 3)
        assert price["R"][0, 0] == pytest.approx(1.2) and np.isnan(price["R"][0, 1:]).all()  # nearer than 1R or unknown


def test_time_exit_is_the_first_tick_at_two_hours():
    tk = ticks(("12:00:01", 2000, 2000.1), ("14:00:00.999", 2003, 2003.1), ("14:00:01", 2004, 2004.1), ("14:00:02", 2030, 2030.1))
    x = one(tk, targets=(np.inf,))
    assert x["exit"][0, 0] == ns("2023-03-14 14:00:01") and x["R"][0, 0] == pytest.approx((2004 - 2000.1) / 10)
    assert np.isnan(one(tuple(a[:2] for a in tk), targets=(np.inf,))["R"]).all()  # data ends before the trade does


def test_friday_closes_at_1645_and_takes_no_late_entry():
    # 2023-03-17 is a Friday, New York is UTC-4
    tk = ticks(("2023-03-17 19:30:01", 2000, 2000.1), ("2023-03-17 20:44:59", 2005, 2005.1), ("2023-03-17 20:45:00", 2050, 2050.1),
               ("2023-03-19 22:00:01", 2060, 2060.1))
    x = one(tk, targets=(1.0,), at="2023-03-17 19:30:00")
    assert x["exit"][0, 0] == ns("2023-03-17 20:44:59") and x["R"][0, 0] == pytest.approx((2005 - 2000.1) / 10)
    assert np.isnan(one(tk, at="2023-03-17 20:44:59")["fill"])


def test_months_are_joined_but_not_into_a_month_that_is_not_allowed(monkeypatch):
    parts = {"2025-12": ticks(("2025-12-31 23:00:01", 2000, 2000.1)), "2026-01": ticks(("2026-01-01 01:30:00", 2001, 2001.1))}
    monkeypatch.setattr(r4, "load_month", lambda p: parts[str(p)])
    args = (np.array([ns("2025-12-31 23:00:00")]), np.array([1]), np.array([[10.0]]), False, np.array([[[np.inf]]]), np.array([r4.MULT]))
    assert np.isnan(r4.resolve(*args, r4.SEEN)["R"]).all()
    assert r4.resolve(*args, r4.SEEN.append(r4.HIDDEN))["R"][0, 0, 0] == pytest.approx(0.09)


# context

def test_news_window_edges():
    news = np.array([ns("2023-03-14 12:30")])
    h = pd.Timedelta("2h").value
    t = news[0] + np.array([-h - 1, -h, 0, h, h + 1])
    assert r4.blocked(t, news).tolist() == [False, True, True, True, False]


def test_news_file_is_read_in_new_york_time(tmp_path):
    f = tmp_path / "news.csv"
    f.write_text("date,time,kind\n2022-07-08,08:30,NFP\n2022-01-07,08:30,NFP\n")
    assert r4.read_news(f).tolist() == [ns("2022-01-07 13:30"), ns("2022-07-08 12:30")]


def walk_m1(start="2023-03-01", end="2023-07-01", seed=0, price=1900.0):
    idx = pd.date_range(start, end, freq="1min", name="t", inclusive="left")
    idx = idx[(idx.day_of_week < 4) | ((idx.day_of_week == 4) & (idx.hour < 21))]
    rng = np.random.default_rng(seed)
    scale = np.repeat(rng.choice([0.5, 1.5], len(idx) // 1440 + 1), 1440)[:len(idx)]  # busy and calm days
    c = price + np.cumsum(rng.normal(0, 0.3, len(idx)) * scale)
    o = np.r_[price, c[:-1]]
    h, l = np.maximum(o, c) + 0.1 * scale, np.minimum(o, c) - 0.1 * scale
    return pd.DataFrame(dict(o=o, h=h, l=l, c=c, ao=o + .05, ah=h + .05, al=l + .05, ac=c + .05, sp=.05, n=4), idx)


def test_day_type_uses_only_earlier_days():
    m1 = walk_m1()
    days, types = r4.day_types(m1)
    assert (types[:20] == -1).all() and set(types[20:]) == {0, 1}
    for cut in (25, 40, 60):
        part = r4.day_types(m1[m1.index < pd.Timestamp(days[cut]) - pd.Timedelta("7h")])[1]  # nothing of day `cut`
        assert part.tolist() == types[:cut].tolist()
        wild = m1.copy()
        later = (wild.index.tz_localize("UTC").tz_convert("America/New_York").tz_localize(None) + pd.Timedelta("7h")).normalize() >= pd.Timestamp(days[cut])
        wild.loc[later, "h"] += 500
        assert r4.day_types(wild)[1][:cut + 1].tolist() == types[:cut + 1].tolist()


def test_copies_keep_month_hour_and_day_type_and_avoid_news():
    m1 = walk_m1()
    dt = r4.day_types(m1)
    news = np.array([ns("2023-04-12 13:00")])
    dec = np.array([ns("2023-04-12 09:00"), ns("2023-05-24 13:35")])
    pick = r4.draw(r4._ns(m1.index), dt, news, dec, seed=3)
    assert pick.shape == (2, 200) and (pick == r4.draw(r4._ns(m1.index), dt, news, dec, seed=3)).all()
    for i, t in enumerate(dec):
        hour, month = r4.ny_parts(pick[i])
        assert set(hour) == set(r4.ny_parts(dec[i:i + 1])[0]) and set(month) == set(r4.ny_parts(dec[i:i + 1])[1])
        assert set(r4.type_of(pick[i], dt)) == set(r4.type_of(dec[i:i + 1], dt))
        assert not r4.blocked(pick[i], news).any() and len(set(pick[i])) > 50


def fake_ticks(m1):
    t = (r4._ns(m1.index)[:, None] + np.arange(4) * 15 * 10 ** 9).ravel()
    bid = np.rint(m1[["o", "h", "l", "c"]].to_numpy().ravel() * 1000).astype(np.int32)
    return t, bid, bid + 50


def fake_world(monkeypatch, m1):
    tk = fake_ticks(m1)
    month = tk[0].astype("datetime64[ns]").astype("datetime64[M]")

    def load_month(p):
        k = month == np.datetime64(str(p), "M")
        return tuple(a[k] for a in tk)

    monkeypatch.setattr(r4, "load_month", load_month)


def test_copies_keep_side_stop_and_target_size(monkeypatch):
    m1 = walk_m1()
    fake_world(monkeypatch, m1)
    meta = pd.DataFrame(dict(dec=[ns("2023-04-12 09:00"), ns("2023-05-24 13:35")], d=[1, -1], hour=[5, 9]))
    seen, real = [], r4.resolve
    monkeypatch.setattr(r4, "resolve", lambda *a: seen.append(a) or real(*a))
    s = r4.build(meta, np.full((2, 1), 3.0), False, np.full((2, 1, 1), 1.5), np.array([r4.MULT]), r4.context(m1, np.array([], np.int64)), r4.SEEN, seed=1)
    copies = [a[:6] for a in seen if a[5][0] == r4.DIST]
    assert sum(len(a[0]) for a in copies) == 400 and s["R_copy"].shape == (2, 1, 1, 200)
    for dec, d, dist, is_price, tgt, mode in copies:
        assert not is_price and set(d) <= {1, -1} and np.allclose(dist, 3.0) and np.allclose(tgt, 4.5)
    assert set(np.concatenate([a[1] for a in copies])) == {1, -1}
    r = s["R_copy"][~np.isnan(s["R_copy"])]
    assert np.isclose(r, 1.5).any() and (r < -0.99).any() and len(r) > 300


# cells

def test_one_open_trade_at_a_time():
    s = dict(fill_t=np.array([10, 20, 30, 40]), exit=np.array([[[30]], [[25]], [[35]], [[50]]]), R=np.full((4, 1, 1), 1.0))
    assert r4.kept(s, np.ones(4, bool), 0, 0).tolist() == [0, 3]
    s["R"][0] = np.nan  # a trade that was not taken blocks nothing
    assert r4.kept(s, np.ones(4, bool), 0, 0).tolist() == [1, 2, 3]
    assert r4.kept(s, np.array([True, False, True, True]), 0, 0).tolist() == [2, 3]


def test_day_t_is_the_one_of_evaluate():
    rng = np.random.default_rng(0)
    r, day = rng.normal(0.1, 1, 300), rng.integers(19000, 19100, 300)
    assert r4.day_t(r, day) == pytest.approx(r4.ev.day_t(r, day))


def luck_items(edge, rng):
    items = []
    for k in range(20):
        day = np.repeat(np.arange(150), 2)
        items.append((rng.normal(edge if k == 7 else 0, 1, 300), day, rng.normal(0, 1, (300, 200)), np.tile(day, (200, 1)).T))
    return items


def test_planted_edge_has_low_luck_p_and_noise_a_high_one():
    best, copies, p = r4.luck(luck_items(0.4, np.random.default_rng(1)))
    assert len(copies) == 200 and p == pytest.approx(1 / 201) and best > 5
    assert np.mean([r4.luck(luck_items(0, np.random.default_rng(i)))[2] for i in range(5)]) > 0.2


def cell(**kw):
    a = dict(type="lesson", pattern="P01", tf=5, stop="ZONE", target="1R", session="ALL", day="ALL",
             n=200, win=0.5, mean_R=0.1, pf=1.3, t=3.0, years_pos=4, random95=0.05)
    return dict(a, **kw)


def test_freeze_obeys_every_condition_and_takes_at_most_two_patterns():
    bad = [dict(n=99), dict(mean_R=-0.01, random95=-1), dict(pf=1.09), dict(years_pos=2), dict(random95=0.1)]
    d = pd.DataFrame([cell(pattern=f"P{i:02d}", win=0.99, t=9, **kw) for i, kw in enumerate(bad, 1)]
                     + [cell(pattern="P10", win=0.60, t=3.0), cell(pattern="P10", win=0.55, t=3.2, tf=15),
                        cell(pattern="P11", win=0.90, t=2.0), cell(pattern="P12", win=0.58, t=2.9),
                        cell(pattern="P13", win=0.50, t=3.1)])
    assert [c["pattern"] for c in r4.freeze(d)] == ["P10", "P12"]  # P11 is below 90% of the best t, then again among the rest
    assert type(r4.freeze(d)[0]["tf"]) is int  # written to frozen4.json as it is
    assert r4.freeze(d[d.pattern < "P06"]) == []
    leads = [cell(type="lead", pattern="X50"), cell(type="lead", pattern="NY1000", pf=1.0), cell(type="lead", pattern="X50", session="NY")]
    out = r4.freeze(pd.concat([d, pd.DataFrame(leads)], ignore_index=True))
    assert [c["pattern"] for c in out] == ["P10", "P12", "X50"] and out[2]["type"] == "lead"


# the two doors

def test_hidden_refuses_without_frozen_cells_and_a_second_time(tmp_path, monkeypatch):
    monkeypatch.setattr(r4, "OUT", tmp_path)
    monkeypatch.setattr(r4.engine, "load", lambda *a: pytest.fail("no price may be loaded"))
    monkeypatch.setattr(r4, "download", lambda *a: pytest.fail("no price may be downloaded"))
    for text in (None, "", "[]"):
        if text is not None:
            (tmp_path / "frozen4.json").write_text(text)
        with pytest.raises(SystemExit, match="frozen"):
            r4.hidden()
    (tmp_path / "frozen4.json").write_text(json.dumps([cell()]))
    (tmp_path / "round4_hidden.json").write_text("{}")
    with pytest.raises(SystemExit, match="once"):
        r4.hidden()


def test_search_refuses_after_hidden(tmp_path, monkeypatch):
    monkeypatch.setattr(r4, "OUT", tmp_path)
    monkeypatch.setattr(r4.engine, "load", lambda *a: pytest.fail("no search after the hidden years"))
    (tmp_path / "round4_hidden.json").write_text("{}")
    with pytest.raises(SystemExit, match="hidden"):
        r4.search()


def fake_loader(m1):
    def load(symbol, start, end):
        return m1.loc[pd.Timestamp(start):pd.Timestamp(end) + pd.Timedelta("23:59:00")]
    return load


def test_search_runs_on_fake_data(tmp_path, monkeypatch):
    m1 = walk_m1("2023-01-02", "2023-07-01")
    fake_world(monkeypatch, m1)
    monkeypatch.setattr(r4.engine, "load", fake_loader(m1))
    files = {tf: r4.engine.detect(r4.engine.bars(m1, tf), m1, tf)[0] for tf in (1, 5, 15)}
    monkeypatch.setattr(r4.ev, "read", lambda period, tfs=(1, 5, 15): {tf: files[tf] if period == "train" else files[tf].iloc[:0] for tf in tfs})
    monkeypatch.setattr(r4.ev, "SRC", tmp_path)
    monkeypatch.setattr(r4, "OUT", tmp_path)
    monkeypatch.setattr(r4, "NEWS", tmp_path / "news.csv")
    (tmp_path / "news.csv").write_text("date,time,kind\n" + "".join(f"{d.date()},08:30,CPI\n" for d in pd.bdate_range("2023-03-01", "2023-04-28")))
    r4.search()
    g = pd.read_csv(tmp_path / "round4_grid.csv")
    s = json.loads((tmp_path / "round4.json").read_text())
    assert len(g[g.type == "lesson"]) == 2808 and len(g[g.type == "lead"]) == 18 and s["tries"] == 543_458
    assert (g.n > 0).sum() > 100 and 0 < s["luck_p"] <= 1 and len(s["copy_best_t"]) == 200
    assert isinstance(json.loads((tmp_path / "frozen4.json").read_text()), list)
    assert s["removed"]["lesson_5m"]["news"] > 0
    first = (tmp_path / "round4_grid.csv").read_text()
    r4.search()  # from the cache
    assert (tmp_path / "round4_grid.csv").read_text() == first


def test_hidden_runs_on_fake_data_only(tmp_path, monkeypatch):
    m1 = pd.concat([walk_m1("2017-01-02", "2017-05-01"), walk_m1("2025-07-01", "2025-08-01", 1), walk_m1("2026-01-01", "2026-03-01", 2)])
    fake_world(monkeypatch, m1)
    asked = []
    monkeypatch.setattr(r4.engine, "load", lambda s, a, z: asked.append((a, z)) or fake_loader(m1)(s, a, z))
    monkeypatch.setattr(r4, "download", lambda months: asked.append(len(months)))
    monkeypatch.setattr(r4.ev, "trial_sharpes", lambda: (np.random.default_rng(0).normal(0, 0.05, 100), 100))
    monkeypatch.setattr(r4, "OUT", tmp_path)
    monkeypatch.setattr(r4, "NEWS", tmp_path / "news.csv")
    (tmp_path / "news.csv").write_text("date,time,kind\n" + "".join(f"{y}-03-03,08:30,NFP\n" for y in (2017, 2018, 2019, 2020, 2021, 2026)))
    frozen = [cell(pattern="P19", tf=15), cell(pattern="P01", session="REST", day="calm"), cell(type="lead", pattern="X50")]
    (tmp_path / "frozen4.json").write_text(json.dumps(frozen))
    r4.hidden()
    res = json.loads((tmp_path / "round4_hidden.json").read_text())
    assert asked == [73, ("2017-01-01", "2021-12-31"), ("2025-07-01", "2026-12-31")]
    for a in res["cells"]:
        print(a["cell"]["pattern"], a["n"], a["removed"])
        assert a["n"] > 1 and set(a["year_mean_R"]) <= {"2017", "2026"} and a["verdict"] in ("survived", "unproven", "rejected")
        assert {"lower", "random95", "dsr", "dsr_q5", "pf", "split"} <= set(a)
    with pytest.raises(SystemExit, match="once"):
        r4.hidden()


# one look at real data, a seen month; net R per trade only, never the profit of a cell

def old_against_new(month="2023-03"):
    """REJ trades of one month that pass both spread gates: engine R (1-minute rows) next to tick R."""
    rows = []
    for tf, x in r4.ev.read("train").items():
        x = x[(x.entry == "REJ") & (x.t_entry.dt.to_period("M").astype(str) == month)]
        if tf == 1:
            x = x[r4.PATTERNS["P18"](x)]
        x = x.reset_index(drop=True)
        dec, stop, tgt, mode = r4.lesson_inputs(x, tf, r4.engine.STOPS, r4.engine.TARGETS)
        y = r4.resolve(dec, x.d.to_numpy(), stop, True, tgt, mode, r4.SEEN)
        for i, s in enumerate(r4.engine.STOPS):
            for g, name in enumerate(r4.engine.TARGETS):
                a = pd.DataFrame(dict(tf=tf, stop=s, target=name, d=x.d, t_sig=x.t_sig, old=x[f"R_{s}_{name}"], new=y["R"][:, i, g],
                                      price_old=x.price, fill=y["fill"], stop_price=stop[:, i], goal=tgt[:, i, g], old_exit=x[f"x_{s}_{name}"],
                                      new_exit=y["exit"][:, i, g].astype("datetime64[ns]"), slip_stop=y["slip_stop"][:, i, g], spread=y["spread"]))
                rows.append(a.dropna(subset=["old", "new"]))
    return pd.concat(rows, ignore_index=True)


@pytest.mark.skipif(not (r4._have(r4._base(pd.Period("2023-03", "M"))) and (r4.ev.SRC / "train").exists()), reason="no real data here")
def test_tick_r_follows_the_old_engine_on_2023_03():
    a = old_against_new()
    diff = a.new - a.old
    print(f"\ntrades {len(a)}, correlation {a.new.corr(a.old):.4f}, mean new-old {diff.mean():.4f}, median |diff| {diff.abs().median():.4f}")
    print(a.assign(diff=diff).loc[diff.abs().sort_values(ascending=False).index[:5]].T.to_string())
    assert len(a) > 200 and a.new.corr(a.old) > 0.9 and abs(diff.mean()) < 0.1
