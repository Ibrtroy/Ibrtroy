"""S2 and SMC-X: signals against a second implementation, the executor, and the gauntlet adapter."""
import numpy as np
import pytest

from gauntlet import smc_exec as se
from gauntlet import smc_gold as sg
from gauntlet import smc_parts as sp
from gauntlet import smc_placebo as pb
from gauntlet.ledger import Ledger
from gauntlet.market import Market
from gauntlet.smc import _daily_levels, ny_clock
from gauntlet.smc_gates import run_trial, smc_trial_stats

ACCT = {"name": "t", "equity": 10_000.0, "risk_pct": 0.01, "slip": 0.02, "lot": 0.01, "dd_cap": 0.2,
        "risk_lock": {"sl_pct": 0.02, "daily_dd_pct": 0.04}}


# ------------------------------------------------------------------ S2 signals: a second implementation

def slow_s2(m, p):
    """Time-driven version of the S2 rules: walk the M15 bars and keep a list of living blocks."""
    h1, q = sp.frame(m, 60), sp.frame(m, 15)
    st = sp.structure(h1.o, h1.h, h1.l, h1.c, h1.atr, p["n"], p["sweep_atr"], p["ob_back"])
    z = sp.order_blocks(h1.o, h1.h, h1.l, h1.c, st) if p.get("zone", "ob") == "ob" else sp.fair_value_gaps(h1.o, h1.h, h1.l, h1.c)
    lv = _daily_levels(m, *ny_clock(m.t)[:2])
    n, K1 = p["n"], len(h1)

    def pool(side, kh):
        x = h1.h if side > 0 else -h1.l
        for j in range(max(n, kh - p["liq_age"]), kh - n + 1):
            if x[j] >= x[j - n:j + n + 1].max() and x[j] >= x[j:kh + 1].max():
                yield side * x[j]

    waiting = [dict(kc=int(a), side=int(b), top=c, bot=d, touched=False)
               for a, b, c, d in zip(z["kc"], z["side"], z["top"], z["bot"])]
    live, out = [], {}
    for k in range(len(q) - 1):
        while waiting and h1.last[waiting[0]["kc"]] < q.first[k]:
            live.append(waiting.pop(0))
        keep = []
        for b in live:
            s = b["side"]
            if not b["touched"] and q.last[k] > h1.last[min(b["kc"] + p["max_age"], K1 - 1)]:
                continue
            inside = q.l[k] <= b["top"] if s > 0 else q.h[k] >= b["bot"]
            if not inside:
                if not b["touched"]:
                    keep.append(b)
                continue
            b["touched"] = True
            if (q.c[k] < b["bot"]) if s > 0 else (q.c[k] > b["top"]):
                continue
            rng = q.sh[k] - q.sl[k]
            cheap = q.c[k] < q.sl[k] + p["pd_level"] * rng if s > 0 else q.c[k] > q.sh[k] - p["pd_level"] * rng
            if not ((q.c[k] - q.o[k]) * s > 0 and q.trend[k] == s and cheap and np.isfinite(q.atr[k])):
                keep.append(b)
                continue
            j = int(q.first[k + 1])
            quote = m.o[j] + (m.spr[j] if s > 0 else 0)
            sl = b["bot"] - p["buffer"] * q.atr[k] if s > 0 else b["top"] + p["buffer"] * q.atr[k]
            dist = (quote - sl) * s
            kh = int(np.searchsorted(h1.last, j)) - 1
            if dist < p.get("min_stop_atr", 0) * h1.atr[kh]:
                dist = p["min_stop_atr"] * h1.atr[kh]
                sl = quote - s * dist
            if dist < p["sl_spreads"] * m.spr[j]:
                continue
            cand = list(pool(s, kh)) + ([lv[0, j], lv[2, j]] if s > 0 else [lv[1, j], lv[3, j]])
            cand = [x for x in cand if np.isfinite(x) and (x - quote) * s >= p["min_rr"] * dist]
            if cand:
                out[(j, s)] = (sl, min(cand, key=lambda x: abs(x - quote)), dist)
        live = keep
    return out


@pytest.fixture(scope="module")
def mkt():
    m = pb.random_market(420, seed=9)
    m.spr[:] = 0.06
    return m


@pytest.mark.parametrize("over", [{}, {"n": 4, "pd_level": 0.55, "min_rr": 1.2}, {"max_age": 40, "buffer": 0.3},
                                  {"zone": "fvg"}, {"zone": "fvg", "min_stop_atr": 1.0}])
def test_s2_signals_match_a_second_implementation(mkt, over):
    one = mkt.between("2012-01-01", "2013-01-01")            # inside one calendar year: a single segment
    assert len(sg.segments(one.t)) == 2
    p = dict(se.S2_PARAMS, **over)
    s = se.s2_signals(one, p)
    want = slow_s2(one, p)
    assert len(want) > 8 and {-1, 1} == {k[1] for k in want}
    assert {(int(a), int(b)) for a, b in zip(s["j"], s["side"])} == set(want)
    for j, side, sl, tp, dist in zip(s["j"], s["side"], s["sl"], s["tp"], s["dist"]):
        assert (sl, tp, dist) == pytest.approx(want[(int(j), int(side))])


# ------------------------------------------------------------------ the executor

def flat(n=2000, spread=0.1):
    t = 1325462400.0 + 60.0 * np.arange(n)
    x = np.full(n, 100.0)
    return Market("T", t, x.copy(), x.copy(), x.copy(), x.copy(), np.full(n, spread), 100.0)


def sig(*rows):
    keys = ("j", "side", "sl", "tp", "dist", "end")
    a = np.array(rows, float).T
    return {k: v.astype(np.int64) if k in ("j", "side", "end") else v for k, v in zip(keys, a)}


def test_money_and_r_come_from_the_planned_stop():
    m = flat()
    m.h[50] = 104.0
    s = sig((10, 1, 98.1, 103.0, 2.0, 900))
    rows, r, _ = se.execute(m, s, 100.0, 0.02)
    # bought at 100.12, sold at 103; one unit of size is 100 dollars over a planned 2-dollar stop
    assert rows[0, 5] == pytest.approx((103 - 100.12) * 50) and r[0] == pytest.approx(rows[0, 5] / 100)
    assert rows[0, 0] == 10 and rows[0, 1] == 50 and rows[0, 7] == 1 and rows[0, 4] == pytest.approx(0.5)
    assert rows[0, 9] == pytest.approx(0.12 * 50)
    m.l[30] = 97.0
    rows, r, _ = se.execute(m, s, 100.0, 0.02)
    assert rows[0, 7] == 2 and rows[0, 5] == pytest.approx((98.1 - 0.02 - 100.12) * 50)


def test_one_position_at_a_time():
    m = flat()
    s = sig((10, 1, 98, 103, 2, 500), (200, -1, 102, 97, 2, 700), (500, 1, 98, 103, 2, 900), (901, 1, 98, 103, 2, 950))
    rows, _, skipped = se.execute(m, s, 100.0, 0.02)
    # the second signal comes while the first trade is open; the third starts on the minute of its time exit
    assert rows[:, 0].tolist() == [10, 500, 901] and rows[:, 1].tolist() == [500, 900, 950]
    assert skipped == {"in_a_trade": 1, "gapped": 0} and (rows[:, 7] == 3).all()


def test_a_late_order_keeps_its_levels_and_is_dropped_if_price_is_past_them():
    m = flat()
    m.o[11:], m.h[11:], m.l[11:], m.c[11:] = 101.0, 101.0, 101.0, 101.0
    a = se.execute(m, sig((10, 1, 98, 103, 2.1, 500)), 100.0, 0.0)[0]
    b = se.execute(m, sig((10, 1, 98, 103, 2.1, 500)), 100.0, 0.0, delay=1)[0]
    assert a[0, 8] == pytest.approx(100.1) and b[0, 8] == pytest.approx(101.1) and a[0, 4] == b[0, 4]
    late = se.execute(m, sig((10, 1, 98, 101.05, 2.1, 500)), 100.0, 0.0, delay=1)
    assert len(late[0]) == 0 and late[2]["gapped"] == 1


# ------------------------------------------------------------------ SMC-X is the trade the parts study measured

@pytest.mark.parametrize("trigger,tf", [("sweep_swing", 15), ("fvg_touch", 60)])
def test_smc_x_reproduces_the_measured_trade(mkt, trigger, tf):
    spec = se.make_x(trigger, tf, ["trend"])
    rows, st, ex = se.run_event(spec, mkt, ACCT)
    assert len(rows) > 30
    parts = [mkt.slice(slice(a, b)) for a, b in zip(sg.segments(mkt.t)[:-1], sg.segments(mkt.t)[1:])]
    off, checked = 0, 0
    for part in parts:
        f = sp.frame(part, tf)
        R = pb.outcomes(f, np.ones(len(part)), ACCT["slip"], 1.0, 24)
        k = np.searchsorted(f.first, rows[:, 0] - off) - 1
        for i in range(len(rows)):
            if off <= rows[i, 0] < off + len(part) and k[i] + 25 < len(f):
                assert ex["r"][i] == pytest.approx(R[0 if rows[i, 2] > 0 else 1, k[i]])
                assert f.trend[k[i]] == rows[i, 2]
                checked += 1
        off += len(part)
    assert checked > 30


# ------------------------------------------------------------------ the adapter

def specs():
    return [sg.make_spec(), se.make_s2(), se.make_x("sweep_swing", 15, ["trend"]),
            sg.make_spec(tf=60), se.make_s2(zone="fvg", min_stop_atr=1.0),
            se.make_conf("ob_fvg_ote", n=3, window=8, body_atr=0.8), se.make_conf("sweep_choch", n=3, window=9)]


def name(s):
    return s["family"] + ("_" + s["rules"] if "rules" in s else "_repair" if "zone" in s["params"] or s.get("tf") == 60 else "")


def test_the_repaired_s2_never_stops_closer_than_one_hourly_atr(mkt):
    one = mkt.between("2012-01-01", "2013-01-01")
    base, p = se.make_s2(zone="fvg")["params"], se.make_s2(zone="fvg", min_stop_atr=1.0)["params"]
    a, b = se.s2_signals(one, base), se.s2_signals(one, p)
    h1 = sp.frame(one, 60)
    atr = lambda j: h1.atr[np.searchsorted(h1.last, j) - 1]
    assert (a["dist"] < atr(a["j"])).mean() > 0.5            # behind a gap the stop is usually tighter
    assert (b["dist"] >= atr(b["j"]) - 1e-9).all() and len(b["j"]) > 20
    fill = one.o[b["j"]] + np.where(b["side"] > 0, one.spr[b["j"]], 0)
    assert np.allclose((fill - b["sl"]) * b["side"], b["dist"])
    assert ((b["tp"] - fill) * b["side"] >= 1.5 * b["dist"] - 1e-9).all()


@pytest.mark.parametrize("spec", specs(), ids=name)
def test_random_entries_use_the_same_exit_rules(mkt, spec):
    """Feeding the baseline the strategy's own entries must give back the strategy's own results."""
    g = se.EventGauntlet(None, ACCT)
    rows, st, ex = g._run(spec, mkt)
    tab = se.entry_table(spec, mkt)
    prof = se.profile(spec, rows, ex, tab)
    r = se.random_trades(mkt, tab, prof["bar"], rows[:, 2].astype(np.int64), prof["dist"], prof["rr"],
                         se.horizon(spec), ACCT["slip"])
    assert len(rows) > 25
    # the baseline measures its stop from the fill, the strategy from the quote. That cent or two
    # may flip a rare trade that turned right at the stop; every other trade must agree
    gap = np.abs(r - ex["r"])
    assert (gap > 0.35).mean() < 0.03 and np.median(gap) < 0.06


@pytest.mark.parametrize("spec", specs(), ids=name)
def test_neighbours_change_one_number_each_and_change_the_trades(mkt, spec):
    g = se.EventGauntlet(None, ACCT)
    base = g._run(spec, mkt)[0]
    names = []
    for name, child in g.neighbours(spec):
        a, b = spec["params"], child["params"]
        assert sum(a[k] != b[k] for k in a) == 1, name
        names.append(name)
    assert len(names) == len(set(names)) >= 10
    z = Zoo(mkt)
    g.z = z
    res = g.g5(spec, *g._run(spec, mkt))
    assert 5 <= len(res.metrics["neighbours"]) <= len(names)
    assert len(res.metrics["neighbours"]) + len(res.metrics["no_effect"]) == len(names)
    assert len(base) > 0


class Zoo:
    """Zones made of simulated markets."""
    def __init__(self, z1, z2=None):
        self.z1, self.z2 = z1, z2 if z2 is not None else z1
        self.z3 = {"a": self.z2, "b": self.z2}
        self.z4 = {"m": self.z2, "n": self.z2}

    def z5(self):
        return {"s": self.z2}


def test_a_planted_edge_goes_through_and_noise_does_not(tmp_path):
    led = Ledger(tmp_path / "l.db")
    spec = se.make_x("sweep_swing", 15, [], extra_trials=18)
    good = Zoo(pb.random_market(1100, seed=3, push=0.2), pb.random_market(700, seed=4, push=0.2))
    out = run_trial(spec, good, ACCT, led, cls=se.EventGauntlet)
    assert out["verdict"] == "PASS", [(r.gate, r.passed, r.note, r.metrics) for r in out["results"]][-1]
    g12 = out["results"][-1].metrics
    assert g12["n_trials"] == 1 + 20 + 18 and g12["rule"] == "A2"
    noise = Zoo(pb.random_market(1100, seed=3))
    bad = run_trial(spec, noise, ACCT, led, cls=se.EventGauntlet)
    assert bad["verdict"] == "REJECT" and bad["furthest"] == "G1"


@pytest.mark.parametrize("spec", specs(), ids=name)
def test_g0_checks_leakage_and_risk_for_every_family(mkt, spec):
    g = se.EventGauntlet(Zoo(mkt), ACCT)
    res = g.g0(spec, *g._run(spec, mkt))
    assert res.metrics["no_lookahead"] and res.metrics["checked_trades"] > 3
    assert res.metrics["risk_ok"] and res.metrics["worst_planned_risk_usd"] == pytest.approx(100.0)


# ------------------------------------------------------------------ G12, amendment A2

def test_g12_reports_the_old_bar_next_to_the_new_one(tmp_path):
    led = Ledger(tmp_path / "l.db")
    r = np.random.default_rng(0)
    for i in range(12):                                     # half of the trials have almost no trades
        tid = led.new_trial({"family": "smc_a", "i": i}, str(i), None, 0, "t")
        n = 3 if i % 2 else 200
        led.gate(tid, "G1", False, {"n": n})
        led.finish(tid, "G1", "REJECT", 1.0, float(r.normal(0, 0.6 if i % 2 else 0.05)))
    tid = led.new_trial({"family": "goldtrap_diag"}, "x", None, 0, "t")
    n, var = smc_trial_stats(led)
    assert n == 12
    g = se.EventGauntlet(None, ACCT, led)
    rows = np.zeros((400, 10))
    rows[:, 5] = r.normal(20, 100, 400)
    m = g.g12(se.make_s2(), rows, None, None).metrics
    assert m["n_trials"] == 32 and m["var_sr"] == pytest.approx(1 / 400)
    old, mid = m["old_rule_all_trials"], m["trials_with_30_trades"]
    assert old["var_sr"] == pytest.approx(var) and mid["var_sr"] < old["var_sr"] / 5
    assert old["sr0"] > mid["sr0"] and m["dsr"] > old["dsr"]
