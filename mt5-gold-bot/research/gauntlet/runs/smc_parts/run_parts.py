"""The parts study on market data, as registered in specs/smc_parts_v1.json (M15 and H1) and
specs/smc_parts_h4_v1.json (H4).

Usage, from the gauntlet folder:
  python runs/smc_parts/run_parts.py select     gold 2010-2019: the 18 tests, the selection and the SMC-X spec
  python runs/smc_parts/run_parts.py confirm    gold 2020-2023, once, after the selection is committed
  python runs/smc_parts/run_parts.py describe   other markets, never used for a decision
  python runs/smc_parts/run_parts.py select_h4  the same study on H4: 8 tests, corrected together with the first 18
  python runs/smc_parts/run_parts.py confirm_h4 gold 2020-2023, once, only if an H4 part was selected
"""
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from gauntlet import smc_exec as se  # noqa: E402
from gauntlet import smc_placebo as pb  # noqa: E402
from gauntlet import smc_parts as sp  # noqa: E402
from gauntlet.market import load  # noqa: E402
from gauntlet.smc_campaign import A1_STRESS  # noqa: E402
from gauntlet.zones import STRESS_FIXED, Zones  # noqa: E402

SPEC = ROOT / "specs" / "smc_parts_v1.json"
SELECTION = HERE / "selection.json"
SPEC_X = ROOT / "specs" / "smc_x_v1.json"
SPEC_H4 = ROOT / "specs" / "smc_parts_h4_v1.json"
SELECTION_H4 = HERE / "selection_h4.json"
SPEC_X_H4 = ROOT / "specs" / "smc_x_h4_v1.json"
H4 = {"tfs": (240,), "filters": ("trend", "discount")}
SLIP = 0.05


def ts(day):
    return dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp()


def committed(path) -> str:
    """Commit that holds this exact version of the file. Anything else stops the run."""
    rel = str(Path(path).relative_to(ROOT))
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if not git("ls-files", rel) or git("status", "--porcelain", rel):
        raise SystemExit(f"{rel} is not committed: register first, run second")
    return git("log", "-1", "--format=%h %cI", "--", rel)


GAPS = [(ts(a), ts(b)) for a, b in {**STRESS_FIXED, **A1_STRESS}.values()]


def era_scale(m, ref):
    """Today's dollar costs in each year's prices: median close of the year / today's price."""
    y = pb.years(m.t)
    f = {int(x): float(np.median(m.c[y == x])) / ref for x in np.unique(y)}
    return np.array([f[int(x)] for x in np.unique(y)])[np.searchsorted(np.unique(y), y)], f


def show(res):
    for k, v in sorted(res.items(), key=lambda x: x[1]["p"]):
        print(f"{k:16s} n={v['n']:6d} net={v['mean_net']:+.4f} diff={v['diff']:+.4f} "
              f"ci=[{v['ci95'][0]:+.4f},{v['ci95'][1]:+.4f}] p={v['p']:.4f} holm={v['p_holm']:.3f} "
              f"{'PASS' if v['passed'] else ''}")


def gold(start, stop, history, **kw):
    """Gold cut at `stop`: the run cannot see a later bar."""
    z = Zones.build(with_unseen=False)
    m = z.gold.between(history, stop)
    scale, f = era_scale(m, z.ref_price)
    print("bars", len(m), "reference price", round(z.ref_price, 1), "year / today:", {k: round(v, 3) for k, v in f.items()})
    res = pb.study(m, ts(start), ts(stop), GAPS, scale, SLIP, **kw)
    raw = pb.study(m, ts(start), ts(stop), GAPS, None, SLIP, **{**kw, "draws": 200})
    for k in res:
        res[k]["mean_net_unscaled_costs"] = raw[k]["mean_net"]
    return res


def x_spec(res, extra_trials=18) -> dict | None:
    """The composite follows from the selection by a fixed rule, no choice is made here."""
    won = [k for k in res if res[k]["passed"] and k.split("@")[0] in sp.TRIGGERS]
    if not won:
        return None
    best = min(won, key=lambda k: (res[k]["p"], -res[k]["diff"]))
    name, tag = best.split("@")
    filters = [k.split("@")[0] for k in res if k.endswith("@" + tag) and k.split("@")[0] in sp.FILTERS and res[k]["passed"]]
    return se.make_x(name, int(tag[1:]) * (60 if tag[0] == "H" else 1), filters, extra_trials=extra_trials)


def h4(cmd, now):
    reg = committed(SPEC_H4)
    first = json.loads(SELECTION.read_text())["results"]
    if cmd == "select_h4":
        if SELECTION_H4.exists():
            raise SystemExit("the H4 selection has been run")
        res = gold("2010-01-01", "2020-01-01", "2010-01-01", prior={k: v["p"] for k, v in first.items()}, **H4)
        # description only: the same rules on candles cut on the broker clock
        server = gold("2010-01-01", "2020-01-01", "2010-01-01", server=True, **H4)
        spec = x_spec(res, extra_trials=len(first) + len(res))
        out = {"registered": reg, "run_utc": now, "zone": "XAUUSD 2010-2019", "holm_family": len(first) + len(res),
               "results": res, "passed": [k for k, v in res.items() if v["passed"]], "smc_x": spec, "server_clock": server}
        SELECTION_H4.write_text(json.dumps(out, indent=1))
        if spec:
            SPEC_X_H4.write_text(json.dumps({"rule": "strongest trigger of runs/smc_parts/selection_h4.json with the "
                                                     "filters that passed on H4", "spec": spec}, indent=1))
        show(res)
        print("passed:", out["passed"], "\nSMC-X:", spec, "\nbroker clock, description only:")
        show(server)
        return
    sel = committed(SELECTION_H4)
    passed = json.loads(SELECTION_H4.read_text())["passed"]
    path = HERE / "confirmation_h4.json"
    if not passed or path.exists():
        raise SystemExit("2020-2023 stays closed: no H4 part was selected, or it has been used")
    res = gold("2020-01-01", "2024-01-01", "2019-10-01", **H4)
    adj = pb.holm({k: res[k]["p"] for k in passed})
    verdict = {k: {"p_holm_selected": adj[k], "confirmed": bool(adj[k] < 0.05 and res[k]["mean_net"] > 0)} for k in passed}
    path.write_text(json.dumps({"registered": reg, "selection": sel, "run_utc": now, "zone": "XAUUSD 2020-2023",
                                "selected": verdict, "results": res}, indent=1))
    show(res)
    print("selected parts:", verdict)


def main(cmd):
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    if cmd in ("select_h4", "confirm_h4"):
        return h4(cmd, now)
    reg = committed(SPEC)
    if cmd == "select":
        res = gold("2010-01-01", "2020-01-01", "2010-01-01")
        spec = x_spec(res)
        out = {"registered": reg, "run_utc": now, "zone": "XAUUSD 2010-2019", "results": res,
               "passed": [k for k, v in res.items() if v["passed"]], "smc_x": spec}
        SELECTION.write_text(json.dumps(out, indent=1))
        if spec:
            SPEC_X.write_text(json.dumps({"rule": "strongest trigger of runs/smc_parts/selection.json with the filters "
                                                  "that passed on its timeframe", "spec": spec}, indent=1))
        show(res)
        print("passed:", out["passed"], "\nSMC-X:", spec)
    elif cmd == "confirm":
        path = HERE / "confirmation.json"
        if path.exists():
            raise SystemExit("the confirmation has been used")
        sel = committed(SELECTION)
        passed = json.loads(SELECTION.read_text())["passed"]
        res = gold("2020-01-01", "2024-01-01", "2019-10-01")
        adj = pb.holm({k: res[k]["p"] for k in passed}) if passed else {}
        verdict = {k: {"p_holm_selected": adj[k], "confirmed": bool(adj[k] < 0.05 and res[k]["mean_net"] > 0)} for k in passed}
        path.write_text(json.dumps({"registered": reg, "selection": sel, "run_utc": now, "zone": "XAUUSD 2020-2023",
                                    "selected": verdict, "results": res}, indent=1))
        show(res)
        print("selected parts:", verdict)
    elif cmd == "describe":
        out = {}
        for sym, a, b in (("USA500IDXUSD", "2016-01-01", "2024-01-01"), ("USATECHIDXUSD", "2016-01-01", "2024-01-01"),
                          ("XAGUSD", "2022-01-01", "2024-01-01"), ("EURUSD", "2022-01-01", "2024-01-01"),
                          ("USDJPY", "2022-01-01", "2024-01-01")):
            m = load(sym).between(a, b)
            print("\n", sym, len(m), "bars")
            # costs of the day, slip = 0.2 x the median spread (the rule of gate G10)
            out[sym] = pb.study(m, ts(a), ts(b), GAPS, None, 0.2 * float(np.median(m.spr)))
            show(out[sym])
        (HERE / "other_markets.json").write_text(json.dumps({"registered": reg, "run_utc": now, "results": out}, indent=1))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
