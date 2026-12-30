import numpy as np
import pandas as pd

import engine
import evaluate as ev
import search as se


def fake_trades(n=6000, edge=0.0, seed=0):
    """Random trades with every column the search reads. `edge` is added to order blocks that swept something."""
    g = np.random.default_rng(seed)
    t = pd.to_datetime("2022-01-03") + pd.to_timedelta(np.sort(g.integers(0, 4 * 365 * 24 * 60, n)), unit="min")
    x = pd.DataFrame(dict(zid=np.arange(n), row=np.arange(n), t_entry=t, d=g.choice([-1, 1], n), kind=g.choice(se.KINDS[:2], n),
                          btype=g.choice(["MSS", "BOS"], n), sweep=g.integers(0, 32, n) * g.integers(0, 2, n), hour=g.integers(0, 24, n),
                          entry=g.choice(engine.ENTRIES, n), price=2000.0))
    for c in ("hasFVG", "idm", "second", "eq", "disc", "in15"):
        x[c] = g.random(n) < 0.5
    for c in ("htf", "dbias", "crt"):
        x[c] = g.integers(-1, 2, n)
    lift = edge * ((x.kind == "OB") & (x.sweep > 0)).to_numpy()
    for s in engine.STOPS:
        x[f"stop_{s}"] = x.price - x.d
        for k in se.TARGETS:
            x[f"R_{s}_{k}"] = np.where(g.random(n) < 0.5 + lift / 2, 1.0, -1.0) - 0.02
            x[f"x_{s}_{k}"] = t + pd.to_timedelta(g.integers(1, 120, n), unit="min")
            x[f"mae_R_{s}_{k}"] = 0.5
    return {5: x}


def test_space_has_the_registered_size():
    assert len(se.SETS) == 1338 and len(set(se.SETS)) == 1338
    assert len(se.SETS) * len(se.KINDS) * len(se.EXITS) * 2 == 321_120


def test_fast_walk_equals_the_plain_rule():
    files = fake_trades()
    a, groups = se.tally(files, (2022, 2025))
    for names in ((), ("MSS", "SWEEP"), ("SW_PD", "H1_AGAINST", "NY20_01"), ("BOS", "EXPENSIVE", "DAILY")):
        p = se.name_of("OB", names)
        se.register(p)
        for e in (0, 7, 23):
            entry, stop, target = se.EXITS[e]
            r = ev.trades_of(files, (p, 5, entry, stop, target))[0][f"R_{stop}_{target}"]
            got = a[groups.index((p, 5)), e].sum(0)
            assert np.allclose(got, [len(r), (r > 0).sum(), r[r > 0].sum(), -r[r <= 0].sum(), (r ** 2).sum()]), (p, e)


def test_noise_is_called_luck():
    r = se.cscv(se.tally(fake_trades(), (2022, 2025))[0])
    assert r["pbo"] > 0.20 or r["hidden_positive"] < 0.80


def test_a_real_edge_passes():
    r = se.cscv(se.tally(fake_trades(n=12000, edge=0.4), (2022, 2025))[0])
    assert r["pbo"] < 0.20 and r["hidden_positive"] >= 0.80


def test_picking_by_t_also_separates_edge_from_noise():
    noise = se.cscv(se.tally(fake_trades(seed=3), (2022, 2025))[0], pick_by="t")
    edge = se.cscv(se.tally(fake_trades(n=12000, edge=0.4, seed=3), (2022, 2025))[0], pick_by="t")
    assert noise["pbo"] > 0.20 or noise["hidden_positive"] < 0.80
    assert edge["pbo"] < 0.20 and edge["hidden_positive"] >= 0.80
