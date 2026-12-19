"""CLI: python -m gauntlet {zones|run|evolve|exam|parity|export}"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

from . import report
from .gates import Gauntlet
from .ledger import Ledger
from .spec import SEED_SWING_BASKET, run as run_spec, spec_hash
from .zones import Zones, describe

ROOT = Path(__file__).resolve().parents[1]


def accounts(names=None):
    acc = json.loads((ROOT / "config" / "accounts.json").read_text())["accounts"]
    return [a for a in acc if not names or a["name"] in names]


def load_spec(path):
    return json.loads(Path(path).read_text()) if path else SEED_SWING_BASKET


def cmd_run(a):
    z, led = Zones.build(), Ledger()
    spec = load_spec(a.spec)
    info = describe(z)
    for acct in accounts(a.account):
        tid = led.new_trial(spec, spec_hash(spec), None, 0, acct["name"], "manual run")
        g = Gauntlet(z, acct, led, tid, stop_on_fail=not a.all_gates)
        rep = g.run(spec)
        led.finish(tid, rep.furthest, rep.verdict, rep.score(), rep.z1_stats.get("sharpe", 0.0))
        rid = f"{dt.datetime.now(dt.timezone.utc):%Y%m%d-%H%M%S}-{spec_hash(spec)}-{acct['name']}"
        out = report.write(rid, spec, acct, rep, info, led.n_trials())
        print(f"{acct['name']}: {rep.verdict} at {rep.furthest} -> {out}")


def cmd_evolve(a):
    from .evolve import evolve
    z, led = Zones.build(), Ledger()
    acct = accounts([a.account])[0]
    top = evolve(z, acct, led, budget=a.budget, children=a.children, seed=a.seed)
    info = describe(z)
    for m in top[:3]:
        rid = f"{dt.datetime.now(dt.timezone.utc):%Y%m%d-%H%M%S}-{m.hash}-{acct['name']}-evolved"
        report.write(rid, m.spec, acct, m.report, info, led.n_trials())
        print(f"top {m.hash} {m.spec['family']} -> {m.furthest} {m.verdict} score={m.score:.2f}")
    led.export_jsonl(ROOT / "runs" / "ledger.jsonl")


def cmd_exam(a):
    z, led = Zones.build(), Ledger()
    spec = load_spec(a.spec)
    h = spec_hash(spec)
    rows = [t for t in led.trials() if t["hash"] == h and t["verdict"] == "PASS"]
    if not rows:
        sys.exit(f"refused: spec {h} has not passed G0-G12; the holdout is for finalists only")
    if led.exam_used(h):
        sys.exit(f"refused: holdout already used for spec {h}")
    acct = accounts([a.account])[0]
    m = z._holdout_unsealed()
    b, s = run_spec(spec, m, acct)
    ok = s["pf"] >= 1.1 and s["max_dd_pct"] < 0.15
    res = dict(s, passed=bool(ok))
    led.record_exam(h, z.holdout_fingerprint(), res)
    print(json.dumps(res, indent=1, default=float))


def cmd_parity(a):
    """Compare broker H1 closes (FiveSocket JSON saved to a file) with Dukascopy."""
    rows = json.loads(Path(a.broker).read_text())
    rows = rows.get("data", rows)
    z = Zones.build(with_unseen=False)
    g = z.gold
    tb = np.array([dt.datetime.fromisoformat(r["openTime"].replace("Z", "+00:00")).timestamp() for r in rows])
    cb = np.array([float(r["close"]) for r in rows])
    sp = np.array([float(r.get("spread", 0)) for r in rows])
    out = []
    for t, c in zip(tb, cb):
        j = np.searchsorted(g.t, t + 3600) - 1  # last Dukascopy minute inside the broker hour
        if 0 <= j < len(g) and g.t[j] >= t:
            out.append((c, g.c[j]))
    if not out:
        sys.exit("no overlapping bars")
    o = np.array(out)
    diff = np.abs(o[:, 0] - o[:, 1]) / o[:, 0]
    print(json.dumps({"bars_compared": len(o), "median_abs_diff_pct": float(np.median(diff) * 100),
                      "p95_abs_diff_pct": float(np.percentile(diff, 95) * 100),
                      "broker_spread_points_median": float(np.median(sp)),
                      "dukascopy_spread_median": float(np.median(g.spr[-60 * 24 * 20:]))}, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="gauntlet")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("zones")
    r = sub.add_parser("run")
    r.add_argument("--spec")
    r.add_argument("--account", nargs="*")
    r.add_argument("--all-gates", action="store_true", help="diagnostic: do not stop at first failure")
    e = sub.add_parser("evolve")
    e.add_argument("--account", default="acct_2000")
    e.add_argument("--budget", type=int, default=300)
    e.add_argument("--children", type=int, default=4)
    e.add_argument("--seed", type=int, default=0)
    x = sub.add_parser("exam")
    x.add_argument("--spec", required=True)
    x.add_argument("--account", default="acct_2000")
    p = sub.add_parser("parity")
    p.add_argument("--broker", required=True)
    sub.add_parser("export")
    a = ap.parse_args(argv)
    if a.cmd == "zones":
        print(json.dumps(describe(Zones.build()), indent=1))
    elif a.cmd == "run":
        cmd_run(a)
    elif a.cmd == "evolve":
        cmd_evolve(a)
    elif a.cmd == "exam":
        cmd_exam(a)
    elif a.cmd == "parity":
        cmd_parity(a)
    elif a.cmd == "export":
        Ledger().export_jsonl(ROOT / "runs" / "ledger.jsonl")


if __name__ == "__main__":
    main()
