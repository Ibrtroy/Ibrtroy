"""The test of the test: run the whole 18-test study on simulated markets, where the truth is known.

Usage: python runs/smc_parts/calibrate.py [log.jsonl]        (no market data is read)
       python runs/smc_parts/calibrate.py h4                 200 driftless markets, the 8 tests on H4
- 200 driftless ten-year markets: how often does the study find an edge that is not there?
- 40 markets each with a small planted edge after M15 swing sweeps: how often is it found?
Every finished market is appended to the log, so a stopped run continues where it was.
"""
import json
import os
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

for v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(v, "1")          # one thread per worker

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from gauntlet import smc_placebo as pb  # noqa: E402

DAYS, PUSHES = 3652, {0.0: 200, 0.01: 40, 0.02: 40, 0.04: 40}
DRAWS = 4000                               # smallest p 0.00025, the first Holm step needs 0.0028


def one(job):
    push, i = job
    res = pb.study(pb.random_market(DAYS, seed=1000 + i, push=push), draws=DRAWS, seed=i)
    return push, i, {k: [v["diff"], v["z"], v["p"], v["p_holm"], v["mean_net"], v["passed"], v["n"]] for k, v in res.items()}


def null_h4(i):
    res = pb.study(pb.random_market(DAYS, seed=5000 + i), tfs=(240,), filters=("trend", "discount"), draws=DRAWS, seed=i)
    return {k: [v["diff"], v["z"], v["p"], v["p_holm"], v["n"], v["passed"]] for k, v in res.items()}


def main_h4(n=200):
    with ProcessPoolExecutor(4) as ex:
        rows = list(ex.map(null_h4, range(n)))
    names = list(rows[0])
    a = {k: np.array([r[k][:5] for r in rows], float) for k in names}
    p26 = [26 * min(r[k][2] for k in names) for r in rows]          # the smallest of 26, 18 of them spent before
    out = {"days": DAYS, "draws": DRAWS, "markets": n,
           "family_error_holm_8": float(np.mean([min(r[k][3] for k in names) < 0.05 for r in rows])),
           "family_error_first_step_of_26": float(np.mean(np.array(p26) < 0.05)),
           "family_pass": float(np.mean([any(r[k][5] for k in names) for r in rows])),
           "share_p_below_05": {k: float((a[k][:, 2] < 0.05).mean()) for k in names},
           "mean_diff_r": {k: round(float(a[k][:, 0].mean()), 4) for k in names},
           "se_of_mean_diff": {k: round(float(a[k][:, 0].std(ddof=1) / n ** 0.5), 4) for k in names},
           "sd_diff_r": {k: round(float(a[k][:, 0].std(ddof=1)), 4) for k in names},
           "mean_z": {k: round(float(a[k][:, 1].mean()), 3) for k in names},
           "sd_z": {k: round(float(a[k][:, 1].std(ddof=1)), 3) for k in names},
           "median_n": {k: int(np.median(a[k][:, 4])) for k in names}}
    (HERE / "calibration_h4.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__" and sys.argv[1:] == ["h4"]:
    main_h4()
elif __name__ == "__main__":
    log = Path(sys.argv[1] if len(sys.argv) > 1 else Path(tempfile.gettempdir()) / "smc_calibration.jsonl")
    rows = [tuple(json.loads(x)) for x in log.read_text().splitlines()] if log.exists() else []
    done = {(p, i) for p, i, _ in rows}
    with ProcessPoolExecutor(4) as ex, open(log, "a") as fh:
        for job in as_completed([ex.submit(one, (p, i)) for p, n in PUSHES.items() for i in range(n) if (p, i) not in done]):
            rows.append(job.result())
            fh.write(json.dumps(rows[-1], default=float) + "\n")
            fh.flush()
    out = {"days": DAYS, "draws": DRAWS, "null": {}, "planted": {}}
    null = [r for p, _, r in rows if p == 0.0]
    names = list(null[0])
    z = np.array([[r[k][1] for k in names] for r in null])
    p = np.array([[r[k][2] for k in names] for r in null])
    out["null"] = {"markets": len(null),
                   "family_error_holm": float(np.mean([min(r[k][3] for k in names) < 0.05 for r in null])),
                   "family_pass": float(np.mean([any(r[k][5] for k in names) for r in null])),
                   "share_p_below_05": {k: float((p[:, j] < 0.05).mean()) for j, k in enumerate(names)},
                   "mean_z": {k: round(float(z[:, j].mean()), 3) for j, k in enumerate(names)},
                   "sd_z": {k: round(float(z[:, j].std(ddof=1)), 3) for j, k in enumerate(names)},
                   "median_n": {k: int(np.median([r[k][6] for r in null])) for k in names}}
    for push in list(PUSHES)[1:]:
        sel = [r["sweep_swing@M15"] for q, _, r in rows if q == push]
        out["planted"][str(push)] = {"markets": len(sel), "mean_diff_r": float(np.mean([s[0] for s in sel])),
                                     "found_after_holm": float(np.mean([s[3] < 0.05 for s in sel])),
                                     "passed_with_costs": float(np.mean([s[5] for s in sel])),
                                     "median_n": int(np.median([s[6] for s in sel]))}
    (HERE / "calibration.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
