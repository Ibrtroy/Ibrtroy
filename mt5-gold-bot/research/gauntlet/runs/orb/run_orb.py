"""Opening-range breakout on index CFDs, as registered in specs/orb_box_v1.json.

Usage, from the gauntlet folder:
  python runs/orb/run_orb.py                       the primary test and the descriptive variants
  python runs/orb/run_orb.py apex <results dir>    day by day against the APEX-001 logs (read as data)
"""
import csv
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs" / "smc_parts"))
from gauntlet import orb  # noqa: E402
from gauntlet.ledger import Ledger  # noqa: E402
from gauntlet.market import load  # noqa: E402
from gauntlet.smc_gates import spec_hash  # noqa: E402
from run_parts import committed  # noqa: E402

SPEC = ROOT / "specs" / "orb_box_v1.json"
MARKETS = {"NQ": ("USATECHIDXUSD", 0.5), "ES": ("USA500IDXUSD", 0.1)}


def prepared(sym):
    """Dense sessions, and the same sessions in today's index points."""
    m = load(sym)
    s = orb.sessions(m)
    last = np.unique((m.t // 86400).astype(int))[-20:]
    ref = float(np.median(m.c[np.isin((m.t // 86400).astype(int), last)]))
    return s, s.scaled(ref / s.o[:, 0]), ref


def years(s):
    return s.dates.astype("datetime64[Y]").astype(int) + 1970


def test(s, slip):
    """The six pass conditions of the primary rule on one block of sessions."""
    base = orb.run(s, "D", 3, slip=slip)
    out = {"base": orb.summary(base)}
    out["double_cost"] = orb.summary(orb.run(s, "D", 3, slip=2 * slip, spread_mult=2))
    out["one_minute_late"] = orb.summary(orb.run(s, "D", 3, slip=slip, delay=1))
    other = orb.run(s, "D", 3, slip=slip, force=2)
    out["opposite_side"] = orb.summary(other)
    out["always_long"] = orb.summary(orb.run(s, "D", 3, slip=slip, force=1))
    d = orb.block_boot(base[:, 8] - other[:, 8])
    out["beats_opposite_side"] = {"mean_diff_r": float((base[:, 8] - other[:, 8]).mean()), "p_one_sided": float((d <= 0).mean())}
    y = years(s)
    out["by_year"] = {int(k): {"trades": int(orb.filled(base[y == k]).sum()), "net_r": round(float(base[y == k, 8].sum()), 2)}
                      for k in np.unique(y)}
    return base, out


def main():
    reg = committed(SPEC)
    path = HERE / "orb_box.json"
    if path.exists():
        raise SystemExit("the registered test has been run")
    doc = json.loads(SPEC.read_text())
    a, b = doc["primary"]["from"], doc["primary"]["before"]
    res = {"registered": reg, "run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    rows = {}
    for name, (sym, slip) in MARKETS.items():
        raw, now, ref = prepared(sym)
        res[name] = {"symbol": sym, "reference_price": ref, "sessions": len(raw), "dropped": raw.dropped}
        for tag, s in (("today_scaled", now), ("raw_prices", raw)):
            rows[name, tag], res[name][tag] = test(s.between(a, b), slip)
        res[name]["variants"] = {
            f"{style}{'_ema' if ema else ''}": orb.summary(orb.run(now.between(a, b), style, 3, slip=slip, ema=ema))
            for style in ("D", "L", "C") for ema in (False, True)}
        res[name]["later_seen_by_apex"] = orb.summary(orb.run(now.between(b, "2026-10-10"), "D", 3, slip=slip))
        res[name]["last_weeks_seen_by_nobody"] = orb.summary(orb.run(now.between("2026-10-10", "2027-01-01"), "D", 3, slip=slip))
    p = res["NQ"]["today_scaled"]
    yr = [v["net_r"] > 0 for v in p["by_year"].values()]
    checks = {
        "P1_bootstrap_lower_bound_above_zero": p["base"]["p_one_sided"] < 0.05,
        "P2_positive_at_double_cost": p["double_cost"]["net_r"] > 0,
        "P3_positive_one_minute_late": p["one_minute_late"]["net_r"] > 0,
        "P4_beats_opposite_side": p["beats_opposite_side"]["p_one_sided"] < 0.05,
        "P5_six_of_nine_years": sum(yr) >= 6 and len(yr) == 9,
        "P6_sp500_positive": res["ES"]["today_scaled"]["base"]["net_r"] > 0}
    res["checks"], res["passed"] = checks, all(checks.values())
    led = Ledger()
    tid = led.new_trial(doc["ledger_spec"], spec_hash(doc["ledger_spec"]), None, 0, "r_units",
                        "orb_box_v1: one primary test, 12 configurations looked at")
    led.finish(tid, "PASS" if res["passed"] else "PRIMARY", "PASS" if res["passed"] else "REJECT", 0.0,
               p["base"]["sharpe_trade"], "" if res["passed"] else ",".join(k for k, v in checks.items() if not v))
    res["trial"] = tid
    path.write_text(json.dumps(res, indent=1, default=float))
    print(json.dumps({"checks": checks, "passed": res["passed"], "NQ": p, "ES": res["ES"]["today_scaled"]["base"],
                      "variants": {k: {n: round(v["net_r"], 1) for n, v in res[k]["variants"].items()} for k in MARKETS}},
                     indent=1, default=float))


def apex(folder):
    """Same days, same rule, two data sources: do the two studies see the same trades?"""
    committed(SPEC)
    log = {}
    for f in ("retro24_log.csv", "session_log.csv"):
        with open(Path(folder) / f, newline="") as fh:
            for r in csv.DictReader(fh):
                if r["model"] == "BOX" and r["style"] == "D":
                    log[r["market"], r["date"]] = (int(float(r["filled"])), float(r["side"] or 0), float(r["net"]), r["reason"])
    out = {}
    for name, (sym, slip) in MARKETS.items():
        s, _, _ = prepared(sym)
        s = s.between("2024-06-21", "2026-10-10")
        rows = orb.run(s, "D", 3, slip=slip)
        mine = {str(d): (int(orb.filled(r[None])[0]), r[1], r[8]) for d, r in zip(s.dates, rows)}
        both = [d for d in mine if (name, d) in log]
        traded = [d for d in both if mine[d][0] and log[name, d][0]]
        side = [d for d in traded if mine[d][1] == log[name, d][1]]
        a, b = np.array([mine[d][2] for d in side]), np.array([log[name, d][2] for d in side])
        out[name] = {"days_in_both": len(both), "both_trade_or_both_not": int(sum(mine[d][0] == log[name, d][0] for d in both)),
                     "both_trade": len(traded), "same_side": len(side), "r_correlation": float(np.corrcoef(a, b)[0, 1]),
                     "share_within_0.15r": float((np.abs(a - b) < 0.15).mean()),
                     "net_r_mine_common_days": float(sum(mine[d][2] for d in both)),
                     "net_r_apex_common_days": float(sum(log[name, d][2] for d in both)),
                     "days_only_mine": len(mine) - len(both), "days_only_apex": sum(k[0] == name for k in log) - len(both)}
        by = {}
        for d in both:
            y = by.setdefault(d[:4], [0.0, 0.0, 0])
            y[0] += mine[d][2]
            y[1] += log[name, d][2]
            y[2] += 1
        out[name]["by_year"] = {k: {"days": v[2], "mine": round(v[0], 2), "apex": round(v[1], 2)} for k, v in by.items()}
    (HERE / "apex_replication.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "apex":
        apex(sys.argv[2])
    else:
        main()
