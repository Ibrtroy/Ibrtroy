"""The complete original SMC structure on gold, as registered in specs/smc_full_v1.json and corrected to
its own words by specs/smc_full_amendment_A3.json. The results before the correction are in first_run/.

Usage, from the gauntlet folder:
  python runs/smc_full/run_full.py count     trades per rung on gold 2010-2019, no profit; the first with enough is F1
  python runs/smc_full/run_full.py parity    fast code against the minute-by-minute robot, gold 2017 and 2019, no profit
  python runs/smc_full/run_full.py words     every trade on gold 2010-2019 against each sentence of the rules, no profit
  python runs/smc_full/run_full.py F1        the candidate through G0-G12: one ledger trial
  python runs/smc_full/run_full.py parts     F1 with one part removed, six times; writes the one repair, if there is one
  python runs/smc_full/run_full.py F1R       the repair, after its file is committed: one ledger trial
  python runs/smc_full/run_full.py markets   the same rules on Nasdaq, S&P 500 and Bitcoin, for comparison only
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
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "runs" / "smc_published")]
from gauntlet import smc_exec as se  # noqa: E402
from gauntlet import smc_full as sf  # noqa: E402
from gauntlet.ledger import Ledger  # noqa: E402
from gauntlet.market import load  # noqa: E402
from gauntlet.orb import _one  # noqa: E402
from gauntlet.smc import ny_clock  # noqa: E402
from gauntlet.smc_campaign import GoldZonesX  # noqa: E402
from gauntlet.smc_gates import THRESH, run_trial, summary_line  # noqa: E402
from gauntlet.zones import Zones  # noqa: E402
from run_published import committed, describe  # noqa: E402

SPEC, AMEND, SPEC_R = (ROOT / "specs" / f"smc_full_{x}.json" for x in ("v1", "amendment_A3", "repair_v1"))
NEED = THRESH["min_setups"]
MARKETS = {"USATECHIDXUSD": ("2016-01-01", "2020-01-01"), "USA500IDXUSD": ("2016-01-01", "2020-01-01"),
           "BTCUSD": ("2018-01-01", "2020-01-01")}


# ------------------------------------------------------------------ the registered procedure

def words_of_the_registration():
    doc = json.loads(SPEC.read_text())
    doc["extra_trials"] = json.loads(AMEND.read_text())["extra_trials"]
    return doc


def candidate(doc, rung):
    return dict(doc["ladder"][rung]["spec"], extra_trials=doc["extra_trials"])


def variants(doc):
    """The three rungs, and the last one without each part: every branch of the code."""
    specs = {k: candidate(doc, k) for k in sf.RUNGS}
    return {**specs, **{f"c without {p}": sf.without(specs["c"], p) for p in sf.PARTS}}


def first_rung(count, need=NEED):
    """Count a, then b, then c, and stop at the first with enough trades."""
    seen = {}
    for rung in sf.RUNGS:
        seen[rung] = count(rung)
        if seen[rung] >= need:
            return rung, seen
    return None, seen


def pick_repair(base, checks, need=NEED):
    """The one part whose removal gives the highest net mean R, if it beats the base."""
    able = {k: v["mean_r"] for k, v in checks.items() if v["n"] >= need}
    best = max(able, key=able.get, default=None)
    return best if best is not None and able[best] > base["mean_r"] else None


def verdict(furthest, pf, n, need=NEED):
    """The table of the registration: (verdict, may be repaired once)."""
    if n < need:
        return "NOT_PROVEN", False
    if furthest == "EXAM":
        return "SURVIVED", False
    gate = int(furthest[1:])
    if gate == 0:
        raise SystemExit("G0 failed with enough trades: a bug or bad data, not a result")
    if gate == 7 or (gate < 7 and pf < 1):
        return "REJECTED", gate < 7
    return "NOT_PROVEN", gate < 7


# ------------------------------------------------------------------ descriptions, never judged

def reached(m, rows, sl, horizon, multiples=(1, 2, 3)):
    """Did each trade reach +1R, +2R, +3R before its stop? Same entries, no spread, no slippage."""
    free, r = np.zeros(len(m)), np.zeros(13)
    ends = np.array([a + len(piece) - 1 for a, piece in se.pieces(m)])
    out = {k: np.zeros(len(rows), bool) for k in multiples}
    for x, row in enumerate(rows):
        i, s = int(row[0]), int(row[2])
        end = min(i + horizon, ends[np.searchsorted(ends, i)])
        for k in multiples:
            _one(m.o, m.h, m.l, m.c, free, s, i, row[8], sl[x], float(k), 0.0, end, True, r)
            out[k][x] = r[9] == 2
    return out


def mean_r(r):
    n = len(r)
    return {"n": n, "mean_r": float(r.mean()) if n else 0.0, "se": float(r.std(ddof=1) / np.sqrt(n)) if n > 1 else None,
            "pf": float(r[r > 0].sum() / -r[r < 0].sum()) if (r < 0).any() else None}


def groups(rows, ex):
    d, r = ex["detail"], ex["r"]
    cut = {"buy": rows[:, 2] > 0, "sell": rows[:, 2] < 0, "zone_h4": d["tf"] == 240, "zone_h1": d["tf"] == 60,
           "order_block": d["zone_kind"] == sf.BLOCK, "gap": d["zone_kind"] == sf.GAP, "bos": d["name"] == sf.BOS,
           "choch": d["name"] == sf.CHOCH, "target_liquidity": d["target_kind"] < 4, "target_leg_high": d["target_kind"] == 4}
    return {k: mean_r(r[v]) for k, v in cut.items()}


def extras(spec, z, acct, out):
    """Everything registered under described_without_judging."""
    rows, ex = out["rows"], out["extra"]
    free = se.run_event(spec, z.z1, acct, spread_mult=0.0, slip_mult=0.0)[2]["r"]
    hit = reached(z.z1, rows, ex["sl"], spec["params"]["horizon"])
    g = se.EventGauntlet(z, acct, seed=11)
    base = g.baselines(spec, z.z1, rows, ex)
    streak = worst = 0
    for x in ex["r"]:
        streak = streak + 1 if x < 0 else 0
        worst = max(worst, streak)
    return {"stages": ex["reached"], "groups": groups(rows, ex), "without_costs": mean_r(free),
            "reached_before_the_stop": {f"{k}R": {"share": float(v.mean()), "fair_coin": 1 / (1 + k)} for k, v in hit.items()},
            "random_entries": {k: {"median_pf": float(np.median(v)), "p95_pf": float(np.percentile(v, 95)),
                                   "share_below_the_strategy": float((v < out["stats"]["pf"]).mean())} for k, v in base.items()},
            "longest_losing_run": worst,
            "planned_reward": {q: float(np.quantile(np.abs(ex["tp"] - rows[:, 8]) / np.abs(rows[:, 8] - ex["sl"]), p))
                               for q, p in (("p10", 0.1), ("median", 0.5), ("p90", 0.9))}}


def write_trades(path, z, rows, ex):
    """Every trade with the prices gold really had. The test itself runs on years rescaled to today's price."""
    m, raw, d = z.z1, z.base.gold, ex["detail"]
    stamp = lambda t: dt.datetime.fromtimestamp(float(t), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
    levels = ("Asia", "yesterday", "London", "equal")
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["trade", "entry_utc", "entry_new_york", "side", "zone_timeframe", "zone", "leg", "leg_break_utc",
                    "liquidity_taken", "entry", "stop", "target", "target_is", "exit_utc", "exit", "result_r", "closed_by"])
        for x, row in enumerate(rows):
            i, out, s = int(row[0]), int(row[1]), int(row[2])
            f = raw.o[np.searchsorted(raw.t, m.t[i])] / m.o[i]
            leave = row[8] + s * ex["r"][x] * ex["dist"][x]
            ny = int(ny_clock(m.t[i: i + 1])[0][0])
            w.writerow([x + 1, stamp(m.t[i]), f"{ny // 60:02d}:{ny % 60:02d}", "buy" if s > 0 else "sell",
                        "H4" if d["tf"][x] == 240 else "H1", "order block" if d["zone_kind"][x] == sf.BLOCK else "gap",
                        {sf.BOS: "BOS", sf.CHOCH: "CHoCH"}.get(int(d["name"][x]), ""), stamp(d["leg_break"][x]),
                        "+".join(levels[q] for q in range(4) if d["taken"][x] >> q & 1), *(f"{v * f:.2f}" for v in
                        (row[8], ex["sl"][x], ex["tp"][x])), sf.TARGETS[int(d["target_kind"][x])], stamp(m.t[out]),
                        f"{leave * f:.2f}", f"{ex['r'][x]:.3f}", se.EXIT[int(row[7])]])


# ------------------------------------------------------------------ commands

def registered():
    """The registration and its amendment. Both have to be committed before anything runs."""
    return [committed(SPEC), committed(AMEND)], words_of_the_registration()


def gold():
    return GoldZonesX(Zones.build())


def save(name, res):
    (HERE / f"{name}.json").write_text(json.dumps(res, indent=1, default=float))


def _compare(job):
    import ref_smc_full as ref
    year, name, spec, m, acct = job
    rows, _, ex = se.run_event(spec, m, acct)
    bot = ref.Robot(spec, acct["slip"])
    for x in zip(*(a.tolist() for a in (m.t, m.o, m.h, m.l, m.c, m.spr))):
        bot.minute(*x)
    slow = np.array([[t[k] for k in ("fill", "exit", "side", "limit", "stop", "target", "r")] for t in bot.finish()], float)
    fast = np.column_stack([rows[:, [0, 1, 2, 8]], ex["sl"], ex["tp"], ex["r"]])
    same = slow.reshape(-1, 7).shape == fast.shape and np.allclose(slow.reshape(-1, 7), fast, atol=1e-7)
    return year, name, len(fast), len(slow), bool(same)


def parity():
    reg, doc = registered()
    z1, specs, jobs = GoldZonesX(Zones.build(with_unseen=False)).z1, variants(doc), []
    for a, b in (("2017-01-01", "2018-01-01"), ("2019-01-01", "2020-01-01")):
        m = z1.between(a, b)
        if len(list(se.pieces(m))) != 1:
            raise SystemExit("the robot needs one piece of data")
        jobs += [(a[:4], k, s, m, doc["account"]) for k, s in specs.items()]
    res = {"registered": reg, "2017": {}, "2019": {}}
    with ProcessPoolExecutor(4) as pool:
        for year, name, fast, slow, same in pool.map(_compare, jobs):
            res[year][name] = {"fast": fast, "robot": slow, "identical": same}
    save("parity", res)
    print(json.dumps(res, indent=1))


def _read(job):
    from audit_smc_full import audit
    name, spec = job
    rows, _, ex = se.run_event(spec, *SHARED)
    false, read = audit(SHARED[0], spec, rows, ex, SHARED[1]["slip"])
    return name, {"trades": len(rows), "read": read, "false_sentences": false}


def words():
    global SHARED                                                    # the forked workers read it, nothing is copied
    reg, doc = registered()
    SHARED = gold().z1, doc["account"]
    with ProcessPoolExecutor(4) as pool:
        res = dict(pool.map(_read, variants(doc).items()))
    save("words", {"registered": reg, **res})
    print(json.dumps(res, indent=1))


def count():
    reg, doc = registered()
    z1 = gold().z1

    def trades(rung):
        rows, _, ex = se.run_event(candidate(doc, rung), z1, doc["account"])
        years = [dt.datetime.fromtimestamp(x, dt.timezone.utc).year for x in z1.t[rows[:, 0].astype(int)]]
        detail[rung] = {"trades": len(rows), "by_year": {y: years.count(y) for y in range(2010, 2020)}, "stages": ex["reached"]}
        return len(rows)
    detail = {}
    rung, seen = first_rung(trades)
    save("count", {"registered": reg, "needed": NEED, "rungs": detail, "F1": rung})
    print(json.dumps({"counts": seen, "F1": rung, "detail": detail}, indent=1))


def trial(name, spec, reg, acct):
    if (HERE / f"{name}.json").exists():
        raise SystemExit(f"{name} has been run: one trial per strategy")
    z, t = gold(), time.time()
    out = run_trial(spec, z, acct, Ledger(), note=f"smc_full_v1+A3 {name}", cls=se.EventGauntlet)
    rows, ex = out["rows"], out["extra"]
    line = summary_line(out)
    word, repair = verdict(out["furthest"], out["stats"]["pf"], len(rows))
    line.update(name=name, registered=reg, spec=spec, registered_verdict=word, repair_allowed=repair and name == "F1",
                gate_metrics={r.gate: r.metrics for r in out["results"]}, description=describe(rows, ex, z.z1, acct),
                **extras(spec, z, acct, out), seconds=round(time.time() - t, 1))
    save(name, line)
    write_trades(HERE / f"trades_{name}.csv", z, rows, ex)
    print(json.dumps({k: v for k, v in line.items() if k not in ("spec", "gate_metrics")}, indent=1, default=float))


def f1():
    reg, doc = registered()
    rung = json.loads((HERE / "count.json").read_text())["F1"]
    if rung is None:
        raise SystemExit("no rung has enough trades: stop")
    trial("F1", candidate(doc, rung), reg, doc["account"])


def parts():
    reg, doc = registered()
    f = json.loads((HERE / "F1.json").read_text())
    if not f["repair_allowed"] or SPEC_R.exists():
        raise SystemExit("no repair is allowed, or it has been chosen already")
    acct, z1 = doc["account"], gold().z1
    rows, _, ex = se.run_event(f["spec"], z1, acct)
    base, mine = mean_r(ex["r"]), set(zip(rows[:, 0], rows[:, 2]))
    checks = {}
    for p in sf.PARTS:
        q, _, e = se.run_event(sf.without(f["spec"], p), z1, acct)
        new = np.array([(a, b) not in mine for a, b in zip(q[:, 0], q[:, 2])], bool)
        checks[p] = dict(mean_r(e["r"]), rejected_by_the_part=mean_r(e["r"][new]))
    best = pick_repair(base, checks)
    save("parts", {"registered": reg, "F1": base, "without": checks, "repair": best})
    if best:
        SPEC_R.write_text(json.dumps({
            "name": "smc_full_repair_v1", "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "status": "written after F1 failed and before the repair was judged",
            "rule": doc["part_checks"]["repair_rule"], "removed": best, "luck": doc["part_checks"]["luck"],
            "seen_before_this_file": {"F1": base, "without": checks},
            "account": acct, "gates": "as in smc_full_v1. extra_trials 38 = the 32 of A3 + the six checks above",
            "after": "no second repair. If it fails, SMC on gold is closed",
            "spec": dict(sf.without(f["spec"], best), extra_trials=doc["extra_trials"] + 6)}, indent=1, default=float))
    print(json.dumps({"F1": base, "without": checks, "repair": best}, indent=1))


def f1r():
    reg, doc = registered()
    trial("F1R", json.loads(SPEC_R.read_text())["spec"], [*reg, committed(SPEC_R)], doc["account"])


def markets():
    reg, doc = registered()
    if (HERE / "markets.json").exists():
        raise SystemExit("the comparison has been run: once")
    specs = {k: json.loads((HERE / f"{k}.json").read_text())["spec"] for k in ("F1", "F1R") if (HERE / f"{k}.json").exists()}
    res = {"registered": reg}
    for sym, (a, b) in MARKETS.items():
        m = load(sym).between(a, b)
        acct = dict(doc["account"], slip=0.2 * float(np.median(m.spr)))
        for name, spec in specs.items():
            rows, st, ex = se.run_event(spec, m, acct)
            res[f"{name} {sym}"] = dict(mean_r(ex["r"]), span=[a, b], median_spread=float(np.median(m.spr)),
                                        without_costs=mean_r(se.run_event(spec, m, acct, spread_mult=0.0, slip_mult=0.0)[2]["r"]))
    save("markets", res)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    commands = {"count": count, "parity": parity, "words": words, "F1": f1, "parts": parts, "F1R": f1r, "markets": markets}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    commands[sys.argv[1]]()
