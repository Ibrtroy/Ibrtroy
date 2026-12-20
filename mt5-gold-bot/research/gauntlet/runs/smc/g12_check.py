"""Run from the gauntlet folder: python runs/smc/g12_check.py
Diagnostic only (no ledger trial, no Z2): the G12 bar R5-B would face, from its in-sample trades."""
import json
import math
import sys

import numpy as np

sys.path.insert(0, ".")
from gauntlet.ledger import Ledger  # noqa: E402
from gauntlet.smc import run_smc  # noqa: E402
from gauntlet.smc_campaign import GoldZonesX, accounts  # noqa: E402
from gauntlet.smc_gates import THRESH, smc_trial_stats  # noqa: E402
from gauntlet.stats_tools import dsr, expected_max_sr  # noqa: E402
from gauntlet.zones import Zones  # noqa: E402

spec_file = json.load(open("specs/smc_round5.json"))
cand = [c for c in spec_file["candidates"] if c["name"].startswith("R5-B")][0]
acct = accounts()[cand.get("account", "acct_500")]
z = GoldZonesX(Zones.build())
rows, st, ex = run_smc(cand["spec"], z.z1, acct)
led = Ledger()
n_smc, var = smc_trial_stats(led)
n = n_smc + THRESH["prior_trials"]
ret = rows[:, 5] / acct["equity"]
d = dsr(ret, n, var)
r = ex["r"]
out = {"trades": int(len(rows)), "pf": st["pf"], "avg_r": float(r.mean()), "sd_r": float(r.std(ddof=1)),
       "t_stat": float(r.mean() / r.std(ddof=1) * math.sqrt(len(r))),
       "n_smc_trials": n_smc, "n_used": n, "var_sr": var, "dsr": d["dsr"], "sr_per_trade": d["sr"], "sr0": d["sr0"]}
# smallest per-trade Sharpe that would give DSR >= 0.95 at this trade count (normal approximation)
sr_need = d["sr0"] + 1.645 / math.sqrt(len(r) - 1)
out["sr_needed"] = sr_need
out["avg_r_needed_at_same_sd"] = sr_need * float(r.std(ddof=1))
out["sr0_all_ledger"] = expected_max_sr(led.n_trials(), var if var else 1.0 / len(r))
out["n_all_ledger"] = led.n_trials()
# lenient variant: null variance of the Sharpe estimate (1/T) instead of the cross-trial variance
d2 = dsr(ret, n, None)
sr_need2 = d2["sr0"] + 1.645 / math.sqrt(len(r) - 1)
out.update({"lenient_dsr": d2["dsr"], "lenient_sr0": d2["sr0"], "lenient_sr_needed": sr_need2,
            "lenient_avg_r_needed": sr_need2 * float(r.std(ddof=1))})
open("runs/smc/g12_check.json", "w").write(json.dumps(out, indent=1, default=float))
print(json.dumps(out, indent=1, default=float))
