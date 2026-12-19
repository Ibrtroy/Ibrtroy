"""Write runs/<run_id>/: config.json, spec_lock.json, metrics.json, report.md."""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import numpy as np

from .engine import REASONS
from .gates import ORDER, THRESH
from .spec import spec_hash

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"


def _f(x, nd=3):
    if isinstance(x, float):
        return "inf" if math.isinf(x) else f"{x:.{nd}f}"
    return str(x)


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if not math.isfinite(float(o)) else float(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def blowup(spec, account, rep) -> dict:
    b = rep.z1_baskets
    sl_usd = spec["basket"]["sl_pct"] * account["equity"]
    worst = None
    if len(b):
        j = int(np.argmin(b[:, 6]))
        worst = {"pnl": float(b[j, 5]), "mae": float(b[j, 6]), "orders": int(b[j, 3]),
                 "exit": REASONS.get(int(b[j, 7]), "?")}
    return {
        "designed_worst_basket_usd": -sl_usd,
        "designed_worst_basket_pct": -spec["basket"]["sl_pct"],
        "gap_risk": "a gap through the basket stop fills at the open, so loss can exceed the designed SL",
        "observed_worst_basket_z1": worst,
        "daily_lock_pct": spec["risk"]["daily_dd_pct"],
        "consecutive_full_stops_to_dd_cap": math.ceil(account.get("dd_cap", THRESH["dd_cap"]) /
                                                      spec["basket"]["sl_pct"]),
    }


def kill_switches(spec, account) -> list[str]:
    r, b = spec["risk"], spec["basket"]
    return [
        f"basket stop: close all orders at -{b['sl_pct']:.1%} of equity",
        f"daily lock: stop for the day at -{r['daily_dd_pct']:.1%} (realised + floating)",
        f"max orders per basket: {b['max_orders']} at a fixed {account['lot']} lot (no martingale)",
        f"spread freeze: no entries or adds above {r['max_spread']} spread",
        "rollover: no entries 20:45-23:15 UTC, flatten 20:50 UTC",
        "news: NFP blackout 12:00-14:30 UTC first Friday + volatility-spike block",
        f"account kill: stop the EA if drawdown reaches {account.get('dd_cap', THRESH['dd_cap']):.0%}",
    ]


def write(run_id: str, spec: dict, account: dict, rep, zones_info: dict | None = None,
          n_trials: int | None = None) -> Path:
    out = RUNS / run_id
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(json.dumps({"account": account, "thresholds": THRESH,
                                                  "zones": zones_info}, indent=1, default=str))
    (out / "spec_lock.json").write_text(json.dumps({"hash": spec_hash(spec), "spec": spec}, indent=1))
    metrics = {"verdict": rep.verdict, "furthest_gate": rep.furthest, "z1": rep.z1_stats,
               "survival": rep.survival, "gates": [{"gate": r.gate, "passed": r.passed, "metrics": r.metrics,
                                                    "symptoms": r.symptoms} for r in rep.results],
               "blowup": blowup(spec, account, rep), "kill_switches": kill_switches(spec, account),
               "ledger_trials": n_trials}
    (out / "metrics.json").write_text(json.dumps(_clean(metrics), indent=1, default=str))

    L = [f"# Gauntlet run `{run_id}`", "",
         f"- Spec `{spec_hash(spec)}`: family **{spec['family']}**, account **{account['name']}** "
         f"(equity ${account['equity']}, lot {account['lot']})",
         f"- **Verdict: {rep.verdict}** (stopped at {rep.furthest})",
         f"- Generated {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC; ledger trials so far: {n_trials}", "",
         "## Gates", "", "| Gate | Result | Key numbers |", "|---|---|---|"]
    for r in rep.results:
        keys = {k: v for k, v in r.metrics.items() if not isinstance(v, (dict, list))}
        nums = ", ".join(f"{k}={_f(v)}" for k, v in list(keys.items())[:6])
        L.append(f"| {r.gate} | {'PASS' if r.passed else 'FAIL'} | {nums} |")
    for g in ORDER[len(rep.results):]:
        L.append(f"| {g} | not run (fail-closed) | |")
    s = rep.z1_stats
    sv = rep.survival
    L += ["", "## Z1 (in-sample) baskets", "",
          f"N={s['n']}, PF={_f(s['pf'])}, net=${_f(s['net'], 2)}, win={_f(s['win'])}, "
          f"max DD={_f(s['max_dd_pct'])}, avg orders/basket={_f(s['avg_orders'], 2)}", "",
          "## Survival score", "", f"`{sv['formula']}`", "",
          f"WFA windows {sv['wfa_ok']}/{sv['wfa_windows']}, MC paths {sv['mc_ok']}/{sv['mc_paths']} -> "
          f"score **{_f(sv['score']) if sv['score'] is not None else 'n/a'}**"
          + (f" ({sv['note']})" if sv.get("note") else ""), "",
          "## Basket blowup scenario", ""]
    for k, v in blowup(spec, account, rep).items():
        L.append(f"- {k}: {v}")
    L += ["", "## Kill switches", ""] + [f"- {k}" for k in kill_switches(spec, account)]
    L += ["", "No success rate is estimated or implied. Live trading is a human decision only."]
    (out / "report.md").write_text("\n".join(L) + "\n")
    return out
