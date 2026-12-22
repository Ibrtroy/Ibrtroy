"""Where do S1 and S2 lose? In-sample only (gold 2010-2019), no new strategy, no ledger row.

Usage: python runs/smc_published/diagnose.py        writes diagnosis.json
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from gauntlet import smc_exec as se  # noqa: E402
from gauntlet.smc_campaign import GoldZonesX  # noqa: E402
from gauntlet.zones import Zones  # noqa: E402


def tstat(x):
    return float(x.mean() / x.std(ddof=1) * len(x) ** 0.5)


def main():
    doc = json.loads((ROOT / "specs" / "smc_published_v1.json").read_text())
    z, acct = GoldZonesX(Zones.build(with_unseen=False)), doc["account"]
    risk, out = acct["risk_pct"] * acct["equity"], {}
    for name in ("S1", "S2"):
        spec = doc["candidates"][name]["spec"]
        g = se.EventGauntlet(z, acct)
        rows, st, ex = g._run(spec, z.z1)
        r, cost = rows[:, 5] / risk, rows[:, 9] / risk
        saved = json.loads((HERE / f"{name}.json").read_text())
        assert (saved["n"], saved["pf"]) == (st["n"], round(st["pf"], 3)), "the engine no longer gives the registered result"
        row = {"n": len(r), "net_r": float(r.mean()), "cost_r": float(cost.mean()), "gross_r": float((r + cost).mean()),
               "t_net": tstat(r), "t_gross": tstat(r + cost), "pf": st["pf"]}
        for mode, v in g.baselines(spec, z.z1, rows, ex).items():
            row[f"random_{mode}"] = {"pf_median": float(np.median(v)), "pf_p95": float(np.quantile(v, 0.95)),
                                     "share_below_the_strategy": float(np.mean(v < st["pf"]))}
        q = np.quantile(ex["dist"], [0, 1 / 3, 2 / 3, 1])
        row["by_stop_size_usd_today"] = []
        for a, b in zip(q[:-1], q[1:]):
            s = (ex["dist"] >= a) & (ex["dist"] <= b)
            row["by_stop_size_usd_today"].append({"from": float(a), "to": float(b), "n": int(s.sum()), "net_r": float(r[s].mean()),
                                                  "cost_r": float(cost[s].mean()), "gross_r": float((r + cost)[s].mean())})
        out[name] = row
        print(name, json.dumps(row, indent=1))
    (HERE / "diagnosis.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
