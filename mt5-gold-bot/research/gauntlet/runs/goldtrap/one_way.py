"""How far can gold move against one basket before a $100, $500 or $1,000 account is hit?

Arithmetic on an invented price path, no market data: gold drops just enough to open the first SELL,
then rises without a pullback. Inputs are the published Ilan 1.4 defaults (the vendor's are not public).
Run: python runs/goldtrap/one_way.py  ->  one_way.json
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from gauntlet import recovery as rec  # noqa: E402

ILAN = dict(D=1.0, S1=3.0, S2=6.0, m=1.667, N=10, T=1.0)
P0, STEP, TOP = rec.REF_PRICE, 0.05, 600.0


def path():
    c = np.r_[P0, P0 - 1.5, P0 - 1.5 + np.arange(0, TOP, STEP)]
    o = np.r_[P0, c[:-1]]
    n = len(c)
    h, l = np.maximum(o, c), np.minimum(o, c)
    one = np.ones(n)
    return o, h, l, c, np.full(n, 0.45), one, one, np.zeros(n, np.int8), np.zeros(n, np.int8)


def hit(balance, X):
    """Move from the first SELL at which the basket is closed by the kill switch or by the broker."""
    arr = path()
    s, b = rec.run_one(arr, rec.params(**ILAN, X=X, eq0=float(balance), lev=500.0, slip=0.05), keep_rows=5)
    first = b[0]
    entry = P0 - ILAN["D"]
    return {"move_usd": round(float(arr[3][int(first[1])] - entry), 1), "orders": int(first[3]), "lots": round(float(first[4]), 2),
            "loss": round(float(first[5]), 2), "left_pct": round(100 * (balance + float(first[5])) / balance, 1),
            "closed_by": rec.REASONS[int(first[7])]}


def ladder():
    lots, dist, rows, d = rec.lot_ladder(ILAN["m"], ILAN["N"]), 0.0, [], 0.0
    for k, lot in enumerate(lots):
        if k:
            d += ILAN["S1"] if k <= 5 else ILAN["S2"]
        rows.append({"order": k + 1, "move_usd": d, "lot": lot, "total_lots": round(sum(lots[:k + 1]), 2)})
    return rows


if __name__ == "__main__":
    out = {"inputs": ILAN, "ladder": ladder(), "accounts": {}}
    for usd in (100, 500, 1000):
        out["accounts"][str(usd)] = {
            kind: {"kill_20pct": hit(bal, 0.2), "no_kill_switch": hit(bal, 0.0)}
            for kind, bal in (("cent", usd * 100), ("standard", usd))}
    (HERE / "one_way.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
