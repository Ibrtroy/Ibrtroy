"""Complete published SMC strategies through G0-G12, as registered in specs/smc_published_v1.json,
their single repair round (specs/smc_repair_v1.json) and the two confluence strategies of
specs/smc_confluence_v1.json, which are counted before they are judged.

Usage, from the gauntlet folder:
  python runs/smc_published/run_published.py S1        SMC Gold 77639, default inputs
  python runs/smc_published/run_published.py S2        order block in an H4 trend, discount/premium, M15 rejection
  python runs/smc_published/run_published.py X         the composite of specs/smc_x_v1.json, if a trigger earned it
  python runs/smc_published/run_published.py S1R       S1 on an H1 chart
  python runs/smc_published/run_published.py S2R       S2 on H1 fair value gaps, stop at least one H1 ATR
  python runs/smc_published/run_published.py S3        order block + gap + 62-79% retracement, H1
  python runs/smc_published/run_published.py S4        liquidity sweep + CHoCH in discount/premium, H1
  python runs/smc_published/run_published.py parity    S1 against its slow line-by-line port on two real years
Every run is one ledger trial. Gates stop at the first failure, so 2020-2023 opens only at G7.
"""
import datetime as dt
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "runs" / "smc_parts"))
from gauntlet import smc_exec as se  # noqa: E402
from gauntlet import smc_gold as sg  # noqa: E402
from gauntlet.ledger import Ledger  # noqa: E402
from gauntlet.smc import ny_clock  # noqa: E402
from gauntlet.smc_campaign import GoldZonesX  # noqa: E402
from gauntlet.smc_gates import THRESH, run_trial, summary_line  # noqa: E402
from gauntlet.zones import Zones  # noqa: E402
from run_parts import committed  # noqa: E402

SPEC, SPEC_X = ROOT / "specs" / "smc_published_v1.json", ROOT / "specs" / "smc_x_v1.json"
SPEC_R = ROOT / "specs" / "smc_repair_v1.json"
SPEC_C = ROOT / "specs" / "smc_confluence_v1.json"


def describe(rows, extra, m, acct):
    """Numbers for the report only: compounding, by year and side, and what a 0.01 lot needs."""
    if not len(rows):
        return {}
    r, d = extra["r"], extra["dist"]
    path = np.r_[1.0, np.cumprod(1 + acct["risk_pct"] * r)]
    yr = np.array([dt.datetime.fromtimestamp(x, dt.timezone.utc).year for x in m.t[rows[:, 0].astype(int)]])
    q = lambda p: round(float(np.quantile(d, p)), 2)
    return {
        "t_stat": float(r.mean() / r.std(ddof=1) * np.sqrt(len(r))), "sd_r": float(r.std(ddof=1)),
        "compounded_1pct": {"growth": float(path[-1] - 1),
                            "max_dd": float((1 - path / np.maximum.accumulate(path)).max())},
        "by_year": {int(y): {"n": int((yr == y).sum()), "sum_r": round(float(r[yr == y].sum()), 2)} for y in np.unique(yr)},
        "long": {"n": int((rows[:, 2] > 0).sum()), "avg_r": float(r[rows[:, 2] > 0].mean())},
        "short": {"n": int((rows[:, 2] < 0).sum()), "avg_r": float(r[rows[:, 2] < 0].mean())},
        "stop_usd_today": {"p10": q(0.1), "median": q(0.5), "p90": q(0.9)},
        # 0.01 lot = 1 ounce: a stop of d dollars risks d dollars
        "balance_for_0.01_lot_at_1pct": {"median_trade": round(100 * q(0.5)), "nine_trades_of_ten": round(100 * q(0.9))},
        "share_of_trades_that_fit": {"500_usd_2pct": float((d <= 10).mean()), "2000_usd_2pct": float((d <= 40).mean())},
        "median_hold_minutes": float(np.median(m.t[rows[:, 1].astype(int)] - m.t[rows[:, 0].astype(int)]) / 60),
    }


def count_trades(spec, m, acct):
    """How often the strategy trades, by year. Nothing about what the trades earned."""
    rows, _, ex = se.run_event(spec, m, acct)
    yr = [dt.datetime.fromtimestamp(x, dt.timezone.utc).year for x in m.t[rows[:, 0].astype(int)]]
    return {"filled_trades": len(rows), "signals": ex["veto"]["signals"], "by_year": {y: yr.count(y) for y in sorted(set(yr))}}


def run(name):
    reg = committed(SPEC)
    doc = json.loads(SPEC.read_text())
    acct = doc["account"]
    if name == "X":
        reg = [reg, committed(SPEC_X)]
        spec = json.loads(SPEC_X.read_text())["spec"]
    elif name.endswith("R"):
        reg = [reg, committed(SPEC_R)]
        spec = json.loads(SPEC_R.read_text())["candidates"][name]["spec"]
    elif name in ("S3", "S4"):
        reg = [reg, committed(SPEC_C)]
        spec = json.loads(SPEC_C.read_text())["candidates"][name]["spec"]
    else:
        spec = doc["candidates"][name]["spec"]
    path = HERE / f"{name}.json"
    if path.exists():
        raise SystemExit(f"{name} has been run: one trial per strategy")
    z, led = GoldZonesX(Zones.build()), Ledger()
    if name in ("S3", "S4"):
        n = count_trades(spec, z.z1, acct)
        print(f"{name}: {n['filled_trades']} trades in 2010-2019, {THRESH['min_setups']} needed")
        if n["filled_trades"] < THRESH["min_setups"]:
            path.write_text(json.dumps(dict(n, name=name, registered=reg, needed=THRESH["min_setups"],
                                            verdict="CANNOT_BE_TESTED", ledger_trial=None), indent=1))
            return
    t = time.time()
    out = run_trial(spec, z, acct, led, note=f"{'smc_repair_v1' if name.endswith('R') else 'smc_published_v1'} {name}", cls=se.EventGauntlet)
    line = summary_line(out)
    line.update(name=name, registered=reg, account=acct["name"], seconds=round(time.time() - t, 1),
                description=describe(out["rows"], out["extra"], z.z1, acct),
                gate_metrics={r.gate: r.metrics for r in out["results"]})
    path.write_text(json.dumps(line, indent=1, default=float))
    print(json.dumps({k: v for k, v in line.items() if k != "gate_metrics"}, indent=1, default=float))


def parity():
    """Two in-sample years, fast engine against the slow port. No new information about the edge."""
    import ref_smc_gold as ref
    committed(SPEC)
    doc = json.loads(SPEC.read_text())
    acct, spec = doc["account"], doc["candidates"]["S1"]["spec"]
    z1 = GoldZonesX(Zones.build(with_unseen=False)).z1
    res = {}
    for a, b in (("2017-01-01", "2018-01-01"), ("2019-01-01", "2020-01-01")):
        m = z1.between(a, b)
        if len(sg.segments(m.t)) != 2:
            raise SystemExit("the slow port needs one piece of data")
        rows, _, _ = sg.run_gold(spec, m, acct)
        slow = ref.Terminal(m.t, m.o, m.h, m.l, m.c, m.spr, ny_clock(m.t)[0], acct["risk_pct"] * acct["equity"],
                            acct["slip"]).run()
        s = np.array([x[:6] for x in slow], float)
        same = len(rows) == len(s) and np.array_equal(rows[:, :3], s[:, :3]) and np.allclose(rows[:, 5], s[:, 5])
        res[a[:4]] = {"fast": len(rows), "slow": len(s), "identical_trades_and_pnl": bool(same)}
        print(a[:4], res[a[:4]])
    (HERE / "parity_S1.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "parity":
        parity()
    elif cmd in ("S1", "S2", "X", "S1R", "S2R", "S3", "S4"):
        run(cmd)
    else:
        raise SystemExit(__doc__)
