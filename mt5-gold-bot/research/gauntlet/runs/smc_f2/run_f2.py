"""F2, the continuation model of the video LBTkeUG_Dyo, on gold, as registered in specs/smc_f2_v1.json.

Usage, from the gauntlet folder:
  python runs/smc_f2/run_f2.py count     trades, stop sizes and costs on gold 2010-2019, no profit
  python runs/smc_f2/run_f2.py parity    fast code against the minute-by-minute robot, gold 2017 and 2019, no profit
  python runs/smc_f2/run_f2.py words     every trade on gold 2010-2019 against each sentence of the rules, no profit
  python runs/smc_f2/run_f2.py F2        the candidate through G0-G12: one ledger trial
Gates stop at the first failure, so 2020-2023 opens only at G7.
"""
import csv
import datetime as dt
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), *(str(ROOT / "runs" / x) for x in ("smc_full", "smc_published"))]
from gauntlet import smc_exec as se  # noqa: E402
from gauntlet.ledger import Ledger  # noqa: E402
from gauntlet.smc import ny_clock  # noqa: E402
from gauntlet.smc_campaign import GoldZonesX  # noqa: E402
from gauntlet.smc_gates import THRESH, _year, run_trial, summary_line  # noqa: E402
from gauntlet.zones import Zones  # noqa: E402
from run_full import mean_r, reached  # noqa: E402
from run_published import committed, describe  # noqa: E402

SPEC = ROOT / "specs" / "smc_f2_v1.json"
NEED = THRESH["min_setups"]
TODAY = 0.45                                                         # spread in dollars, median 2026-11-20 to 2026-12-18


def registered():
    """The registration has to be committed before anything runs."""
    return [committed(SPEC)], json.loads(SPEC.read_text())


def gold():
    return GoldZonesX(Zones.build())


def save(name, res):
    (HERE / f"{name}.json").write_text(json.dumps(res, indent=1, default=float))


def verdict(furthest, pf, n, need=NEED):
    """The table of the registration: (verdict, may be repaired once)."""
    if n < need:
        return "NOT_PROVEN", False
    if furthest == "EXAM":
        return "SURVIVED", False
    gate = int(furthest[1:])
    if gate == 0:
        raise SystemExit("G0 failed with enough trades: a bug or bad data, not a result")
    if gate == 7 or pf < 1:
        return "REJECTED", False
    return "NOT_PROVEN", gate < 7


# ------------------------------------------------------------------ before any profit is read

def costs(m, rows, ex, slip):
    """What a trade pays in R when its stop is hit: the spread at the entry and one slippage, over the planned risk."""
    risk = np.abs(rows[:, 8] - ex["sl"])
    c = (m.spr[rows[:, 0].astype(int)] + slip) / risk
    q = lambda x: {k: round(float(np.quantile(x, p)), 3) for k, p in (("p10", 0.1), ("median", 0.5), ("p90", 0.9))}
    return {"stop_usd_today": q(risk), "stop_share_of_price_bp": q(1e4 * risk / rows[:, 8]), "cost_r": q(c), "mean_cost_r": float(c.mean()),
            "winners_needed_to_break_even": float((1 + c.mean()) / 6)}


def count():
    reg, doc = registered()
    m, acct = gold().z1, doc["account"]
    rows, _, ex = se.run_event(doc["spec"], m, acct)
    years = [_year(x) for x in m.t[rows[:, 0].astype(int)]]
    res = {"registered": reg, "needed": NEED, "trades": len(rows), "enough": len(rows) >= NEED,
           "by_year": {y: years.count(y) for y in range(2010, 2020)}, "stages": ex["reached"], "skipped": ex["veto"],
           **costs(m, rows, ex, acct["slip"])}
    save("count", res)
    print(json.dumps(res, indent=1))


def _compare(job):
    import ref_smc_f2 as ref
    year, spec, m, acct = job
    rows, _, ex = se.run_event(spec, m, acct)
    bot = ref.Robot(spec, acct["slip"])
    for x in zip(*(a.tolist() for a in (m.t, m.o, m.h, m.l, m.c, m.spr))):
        bot.minute(*x)
    slow = np.array([[t[k] for k in ("fill", "exit", "side", "limit", "stop", "target", "r")] for t in bot.finish()], float).reshape(-1, 7)
    fast = np.column_stack([rows[:, [0, 1, 2, 8]], ex["sl"], ex["tp"], ex["r"]])
    return year, {"fast": len(fast), "robot": len(slow), "identical": bool(slow.shape == fast.shape and np.allclose(slow, fast, atol=1e-7))}


def parity():
    reg, doc = registered()
    z1, jobs = GoldZonesX(Zones.build(with_unseen=False)).z1, []
    for y in (2017, 2019):
        m = z1.between(f"{y}-01-01", f"{y + 1}-01-01")
        if len(list(se.pieces(m))) != 1:
            raise SystemExit("the robot needs one piece of data")
        jobs.append((str(y), doc["spec"], m, doc["account"]))
    with ProcessPoolExecutor(2) as pool:
        res = {"registered": reg, **dict(pool.map(_compare, jobs))}
    save("parity", res)
    print(json.dumps(res, indent=1))


def words():
    from audit_smc_f2 import audit
    reg, doc = registered()
    m, slip = gold().z1, doc["account"]["slip"]
    rows, _, ex = se.run_event(doc["spec"], m, doc["account"])
    false, read = audit(m, doc["spec"], rows, ex, slip)
    res = {"registered": reg, "trades": len(rows), "read": read, "false_sentences": false}
    save("words", res)
    print(json.dumps(res, indent=1))


# ------------------------------------------------------------------ the trial

def groups(m, rows, r):
    minute = ny_clock(m.t[rows[:, 0].astype(int)])[0]
    cut = {"buy": rows[:, 2] > 0, "sell": rows[:, 2] < 0, "london": minute < 300, "new_york": minute >= 420}
    return {k: mean_r(r[v]) for k, v in cut.items()}


def extras(spec, z, acct, out):
    """Everything registered under described_without_judging."""
    m, rows, ex = z.z1, out["rows"], out["extra"]
    free = se.run_event(spec, m, acct, spread_mult=0.0, slip_mult=0.0)[2]["r"]
    now = se.run_event(spec, m.with_prices(m.o, m.h, m.l, m.c, np.full(len(m), TODAY)), acct)[2]["r"]
    hit = reached(m, rows, ex["sl"], spec["params"]["horizon"], (1, 2, 3, 5))
    base = se.EventGauntlet(z, acct, seed=11).baselines(spec, m, rows, ex)
    return {"stages": ex["reached"], "costs": costs(m, rows, ex, acct["slip"]), "groups": groups(m, rows, ex["r"]), "without_costs": mean_r(free),
            "with_the_spread_of_today": mean_r(now),
            "reached_before_the_stop": {f"{k}R": {"share": float(v.mean()), "fair_coin": 1 / (1 + k)} for k, v in hit.items()},
            "random_entries": {k: {"median_pf": float(np.median(v)), "p95_pf": float(np.percentile(v, 95)),
                                   "share_below_the_strategy": float((v < out["stats"]["pf"]).mean())} for k, v in base.items()}}


def write_trades(path, z, rows, ex):
    """Every trade with the prices gold really had. The test itself runs on years rescaled to today's price."""
    m, raw, d = z.z1, z.base.gold, ex["detail"]
    stamp = lambda t: dt.datetime.fromtimestamp(float(t), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["trade", "entry_utc", "entry_new_york", "side", "level_taken", "sweep_utc", "extreme_utc", "break_utc", "order_utc",
                    "entry", "stop", "target", "exit_utc", "exit", "result_r", "closed_by"])
        for x, row in enumerate(rows):
            i, out, s = int(row[0]), int(row[1]), int(row[2])
            f = raw.o[np.searchsorted(raw.t, m.t[i])] / m.o[i]
            leave = row[8] + s * ex["r"][x] * ex["dist"][x]
            ny = int(ny_clock(m.t[i: i + 1])[0][0])
            w.writerow([x + 1, stamp(m.t[i]), f"{ny // 60:02d}:{ny % 60:02d}", "buy" if s > 0 else "sell", f"{d['level'][x] * f:.2f}",
                        *(stamp(d[k][x]) for k in ("sweep", "low", "break", "order")), *(f"{v * f:.2f}" for v in (row[8], ex["sl"][x], ex["tp"][x])),
                        stamp(m.t[out]), f"{leave * f:.2f}", f"{ex['r'][x]:.3f}", se.EXIT[int(row[7])]])


def trial(name, spec, reg, acct):
    if (HERE / f"{name}.json").exists():
        raise SystemExit(f"{name} has been run: one trial per strategy")
    z, t = gold(), time.time()
    out = run_trial(spec, z, acct, Ledger(), note=f"smc_f2_v1 {name}", cls=se.EventGauntlet)
    rows, ex = out["rows"], out["extra"]
    line = summary_line(out)
    word, repair = verdict(out["furthest"], out["stats"]["pf"], len(rows))
    line.update(name=name, registered=reg, spec=spec, registered_verdict=word, repair_allowed=repair and name == "F2",
                gate_metrics={r.gate: r.metrics for r in out["results"]}, description=describe(rows, ex, z.z1, acct),
                **extras(spec, z, acct, out), seconds=round(time.time() - t, 1))
    save(name, line)
    write_trades(HERE / f"trades_{name}.csv", z, rows, ex)
    print(json.dumps({k: v for k, v in line.items() if k not in ("spec", "gate_metrics")}, indent=1, default=float))


def f2():
    reg, doc = registered()
    done = {k: json.loads((HERE / f"{k}.json").read_text()) for k in ("count", "parity", "words")}
    if not done["count"]["enough"] or done["words"]["false_sentences"] or not all(done["parity"][y]["identical"] for y in ("2017", "2019")):
        raise SystemExit("too few trades, or the three readers disagree: stop")
    trial("F2", doc["spec"], reg, doc["account"])


if __name__ == "__main__":
    commands = {"count": count, "parity": parity, "words": words, "F2": f2}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    commands[sys.argv[1]]()
