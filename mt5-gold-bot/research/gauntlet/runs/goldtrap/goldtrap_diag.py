"""GoldTrap-type EA (straddle + martingale recovery grid): what it does to an account, as
registered in specs/goldtrap_v1.json. Diagnostic only, gate G0 rejects the family.

Usage, from the gauntlet folder:
  python runs/goldtrap/goldtrap_diag.py          gold M1 2010-2026 (opens 2024-2026 for this diagnostic)
  python runs/goldtrap/goldtrap_diag.py dry      a simulated market and a tiny grid, writes to a temp folder

Each finished account is saved under partial/. The same command after an interruption picks up from
there under the same ledger trial. The files are removed once the result is written.
"""
import csv
import datetime as dt
import itertools
import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs" / "smc_parts"))
from gauntlet import recovery as rec  # noqa: E402
from gauntlet.diagnostics import illusion  # noqa: E402
from gauntlet.ledger import Ledger  # noqa: E402
from gauntlet.market import load, masks  # noqa: E402
from gauntlet.smc_gates import spec_hash  # noqa: E402
from gauntlet.zones import Zones  # noqa: E402
from run_parts import committed  # noqa: E402

SPEC = ROOT / "specs" / "goldtrap_v1.json"
S = {k: i for i, k in enumerate(rec.SUMMARY)}
KEYS = ("D", "S1", "m", "N", "T", "X")
MODES = {"single": 0, "dual": 1}


def cells(g):
    return [dict(zip(KEYS, v)) for v in itertools.product(*(g[k] for k in KEYS))]


def rows_for(cs, mode, eq0, **over):
    return np.vstack([rec.params(mode=MODES[mode], eq0=eq0, **{**c, **over}) for c in cs])


def starts(t, n, seed, months=12):
    """n random minutes that leave a full year of data after them, the same for every cell."""
    last = np.searchsorted(t, t[-1] - 365.25 * 86400)
    s = np.sort(np.random.default_rng(seed).integers(0, last, n))
    at = lambda days: np.searchsorted(t, t[s] + days * 86400) - s
    return s, s + at(365.25), at(91.3), at(182.6)


def cluster_ci(x, year, draws=2000, seed=1):
    """95% interval for a share: whole start years are resampled, runs of one year overlap."""
    u, ix = np.unique(year, return_inverse=True)
    num, den = np.bincount(ix, x), np.bincount(ix)
    C = np.random.default_rng(seed).multinomial(len(u), np.full(len(u), 1 / len(u)), draws)
    v = (C @ num) / np.maximum(C @ den, 1)
    return [float(np.quantile(v, 0.025)), float(np.quantile(v, 0.975))]


def year_runs(arr, t, P, st):
    """500 one-year accounts per cell. Returns shares per cell and the raw per-start outcomes."""
    s, stop, m3, m6 = st
    n, k = len(P), len(s)
    out = rec.run_many(arr, np.repeat(P, k, 0), np.tile(s, n), np.tile(stop, n)).reshape(n, k, -1)
    ev = {}
    for name, col in (("kill", "first_kill"), ("half", "first_half"), ("stopout", "first_stopout")):
        f = out[:, :, S[col]]
        f = np.where(f < 0, np.inf, f)
        for tag, lim in (("3m", m3), ("6m", m6), ("12m", np.full(k, np.inf))):
            ev[f"p_{name}_{tag}"] = (f < lim) if tag != "12m" else np.isfinite(f)
    ev["net_pct"] = out[:, :, S["net"]] / P[:, None, rec.PARAMS.index("eq0")]
    return ev


def month(t, i):
    return dt.datetime.fromtimestamp(float(t[int(i)]), dt.timezone.utc).strftime("%Y-%m-%d")


def path_row(t, start, r):
    """One long account life."""
    f = lambda c: None if r[S[c]] < 0 else month(t, start + r[S[c]])
    return {"net_pct": float(r[S["net"]]), "kills": int(r[S["kills"]]), "stopout": f("first_stopout"), "first_kill": f("first_kill"),
            "first_half": f("first_half"), "max_dd_pct": float(r[S["max_dd_pct"]]), "max_lots": float(r[S["max_lots"]]),
            "baskets": int(r[S["n"]]), "win_rate": float(r[S["wins"]] / max(r[S["n"]], 1)), "cost": float(r[S["cost"]]),
            "worst_basket": float(r[S["worst_basket"]])}


def big_moves(m, unit, k=5, hours=24):
    """The k largest net moves inside `hours`, in today's dollars, without overlap."""
    n = hours * 60
    d = (m.c[n:] - m.c[:-n]) / unit[:-n]
    near = (m.t[n:] - m.t[:-n]) <= hours * 3600 * 3.2          # a weekend may sit inside the window
    a = np.where(near, np.abs(d), 0)
    out = []
    for _ in range(k):
        i = int(a.argmax())
        out.append((i, i + n, float(d[i])))
        a[max(0, i - n):i + n] = 0
    return out


def main(dry=False, out_dir=None):
    doc = json.loads(SPEC.read_text())
    out_dir = Path(out_dir or tempfile.mkdtemp()) if dry else HERE
    res = {"run_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    g, n_starts = doc["grid"], doc["starts"]
    if dry:
        from gauntlet.smc_placebo import random_market
        m = random_market(900, seed=1)
        f = rec.REF_PRICE / 1300
        m = m.with_prices(m.o * f, m.h * f, m.l * f, m.c * f, m.spr + 0.3)
        g, n_starts = {k: v[-1:] if k not in ("m", "X") else v[:2] for k, v in g.items()}, 20
    else:
        res["registered"] = committed(SPEC)
        if (HERE / "goldtrap_diag.json").exists():
            raise SystemExit("the registered diagnostic has been run")
        m = load("XAUUSD")
        led, h = Ledger(), spec_hash(doc["ledger_spec"])
        unfinished = [x["id"] for x in led.trials() if x["hash"] == h and x["verdict"] is None]
        tid = unfinished[-1] if unfinished else led.new_trial(
            doc["ledger_spec"], h, None, 0, "many", "goldtrap_v1 diagnostic: whole grid, not promotable, no Sharpe")
        led.access(tid, "Z6")
        res["trial"], res["z6_fingerprint"] = tid, Zones.build(with_unseen=False).holdout_fingerprint()
    pause = masks(m, {"rollover_guard": True, "news_guard": False})[0]
    arr = rec.arrays(m, pause)
    t, unit = m.t, arr[5]
    year = np.array([dt.datetime.fromtimestamp(x, dt.timezone.utc).year for x in t[:: 1440]])
    eras = {}
    for name, a, b in doc["eras"]:
        x, y = np.searchsorted(t, [dt.datetime(a, 1, 1, tzinfo=dt.timezone.utc).timestamp(),
                                   dt.datetime(b, 1, 1, tzinfo=dt.timezone.utc).timestamp()])
        if y - x > 1000:
            eras[name] = (int(x), int(y))
    st = starts(t, n_starts, doc["seed"])
    st_year = np.array([dt.datetime.fromtimestamp(x, dt.timezone.utc).year for x in t[st[0]]])
    cs = cells(g)
    res.update(bars=len(m), first=month(t, 0), last=month(t, len(t) - 1), cells_per_mode=len(cs), starts=n_starts,
               years_covered=sorted(set(int(y) for y in year)), accounts=doc["accounts"])
    table, summ = [], {}
    clock = time.time()
    part = out_dir / "partial"
    part.mkdir(exist_ok=True)
    stamp = [spec_hash(doc), len(m), float(t[-1]), n_starts, len(cs)]
    for mode in MODES:
        for acc in doc["accounts"]:
            saved = part / f"{mode}_{acc['name']}.json"
            old = json.loads(saved.read_text()) if saved.exists() else {}
            if old.get("stamp") == stamp:
                table += old["rows"]
                summ[f"{mode}|{acc['name']}"] = old["summary"]
                print(mode, acc["name"], "restored from", saved.name)
                continue
            P = rows_for(cs, mode, acc["balance"])
            ev = year_runs(arr, t, P, st)
            full = rec.run_many(arr, P, [0] * len(P), [len(t)] * len(P))
            era = {k: rec.run_many(arr, P, [a] * len(P), [b] * len(P)) for k, (a, b) in eras.items()}
            for i, c in enumerate(cs):
                row = {"mode": mode, "account": acc["name"], **c}
                row.update({k: float(v[i].mean()) for k, v in ev.items() if k != "net_pct"})
                row.update(net_12m_median=float(np.median(ev["net_pct"][i])), net_12m_mean=float(ev["net_pct"][i].mean()),
                           net_12m_p05=float(np.quantile(ev["net_pct"][i], 0.05)),
                           p_profit_12m=float((ev["net_pct"][i] > 0).mean()))
                fp = path_row(t, 0, full[i])
                row.update({f"full_{k}": v for k, v in fp.items()}, full_net_pct=full[i, S["net"]] / acc["balance"])
                for k, v in era.items():
                    row.update({f"{k}_net_pct": float(v[i, S["net"]] / acc["balance"]), f"{k}_stopout": bool(v[i, S["stopout"]]),
                                f"{k}_kills": int(v[i, S["kills"]])})
                table.append(row)
            sel = [r for r in table if r["mode"] == mode and r["account"] == acc["name"]]
            blown = np.array([r["full_stopout"] is not None for r in sel])
            net = np.array([r["net_12m_median"] for r in sel])
            summ[f"{mode}|{acc['name']}"] = {
                "cells_stopped_out_on_the_full_path": float(blown.mean()),
                "cells_that_lost_half_on_the_full_path": float(np.mean([r["full_first_half"] is not None for r in sel])),
                "cells_with_a_profit_on_the_full_path": float(np.mean([r["full_net_pct"] > 0 for r in sel])),
                "cells_with_positive_mean_12m": float(np.mean([r["net_12m_mean"] > 0 for r in sel])),
                "median_cell": {k: float(np.median([r[k] for r in sel])) for k in
                                ("p_kill_3m", "p_kill_6m", "p_kill_12m", "p_half_3m", "p_half_6m", "p_half_12m", "p_stopout_12m",
                                 "net_12m_median", "net_12m_mean", "p_profit_12m")},
                "best_cell_by_mean_12m": max(sel, key=lambda r: r["net_12m_mean"]),
                "share_of_all_one_year_accounts": {k: float(v.mean()) for k, v in ev.items() if k != "net_pct"},
                "ci95_by_start_year": {k: cluster_ci(v.mean(0), st_year) for k, v in ev.items() if k != "net_pct"}}
            tmp = saved.with_suffix(".tmp")
            tmp.write_text(json.dumps({"stamp": stamp, "rows": sel, "summary": summ[f"{mode}|{acc['name']}"]}, default=float))
            tmp.replace(saved)
            print(mode, acc["name"], f"{time.time() - clock:.0f}s", json.dumps(summ[f"{mode}|{acc['name']}"]["median_cell"]))
    with open(out_dir / "grid.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(table[0]))
        w.writeheader()
        w.writerows([{k: round(v, 5) if isinstance(v, float) else v for k, v in r.items()} for r in table])
    res["summary"] = summ

    # ---- named cells, baselines and sensitivities
    named = {}
    base = doc["named"]["ilan"]
    video = doc["named"]["video"]
    jobs = {"ilan": (base, {}), "no_martingale_m1": ({**base, "m": 1.0}, {}), "single_order_N1": ({**base, "N": 1}, {}),
            "step2_equals_step1": (base, {"S2": base["S1"]}), "leverage_2000": (base, {"lev": 2000.0}),
            "target_next_bar": (base, {"tp_next": 1}), "wider_spread_20c": (base, {})}
    wide = arr[:4] + (arr[4] + 0.20,) + arr[5:]
    for name, (c, over) in jobs.items():
        A = wide if name == "wider_spread_20c" else arr
        for mode in MODES:
            for acc in doc["accounts"]:
                P = rows_for([c], mode, acc["balance"], **over)
                ev = year_runs(A, t, P, st)
                r = {k: {"p": float(v[0].mean()), "ci95": cluster_ci(v[0].astype(float), st_year)} for k, v in ev.items() if k != "net_pct"}
                r["net_12m_median"], r["net_12m_mean"] = float(np.median(ev["net_pct"][0])), float(ev["net_pct"][0].mean())
                s, bk = rec.run_one(A, P[0], keep_rows=400_000)
                r["full_path"] = path_row(t, 0, np.array([s[k] for k in rec.SUMMARY]))
                r["full_path"]["net_pct"] = s["net"] / acc["balance"]
                if len(bk):
                    pnl = bk[:, 5]
                    r["illusion"] = illusion(bk[:, :10], m, acc["balance"])
                    r["average_win"], r["average_loss"] = float(pnl[pnl > 0].mean()) if (pnl > 0).any() else 0.0, float(pnl[pnl < 0].mean()) if (pnl < 0).any() else 0.0
                    r["wins_wiped_by_the_worst_basket"] = float(-pnl.min() / max(np.mean(pnl[pnl > 0]), 1e-9)) if (pnl > 0).any() else None
                named[f"{name}|{mode}|{acc['name']}"] = r
    # the filmed account: multiplier 1.667, both sides, 100,000 cents; its other inputs are unknown, so all cells
    sel = [r for r in table if r["mode"] == video["mode"] and r["account"] == video["account"] and r["m"] == video["m"]]
    named["video_all_matching_cells"] = {"cells": len(sel), **{k: [float(np.min([r[k] for r in sel])), float(np.median([r[k] for r in sel])),
                                         float(np.max([r[k] for r in sel]))] for k in ("p_kill_12m", "p_half_12m", "p_stopout_12m", "net_12m_median", "net_12m_mean")}
                                         } if sel else {}
    res["named"] = named

    # ---- the five largest one-day moves: a fresh account opened the day before each
    moves = []
    for a, b, d in big_moves(m, unit):
        row = {"from": month(t, a), "to": month(t, b), "move_usd_today": round(d, 1)}
        for mode in MODES:
            for acc in doc["accounts"]:
                P = rows_for(cs, mode, acc["balance"])
                o = rec.run_many(arr, P, [max(a - 1440, 0)] * len(P), [min(b + 1440, len(t))] * len(P))
                row[f"{mode}|{acc['name']}"] = {"killed": float((o[:, S["kills"]] > 0).mean()), "stopped_out": float((o[:, S["stopout"]] > 0).mean()),
                                               "median_net_pct": float(np.median(o[:, S["net"]] / acc["balance"]))}
        moves.append(row)
    res["largest_24h_moves"] = moves
    res["seconds"] = round(time.time() - clock, 1)
    if not dry:
        led.gate(tid, "G0", False, {"martingale": True, "note": "lot multiplier above 1 is rejected by design"})
        led.finish(tid, "G0", "REJECT", 0.0, None, "martingale")
    (out_dir / "goldtrap_diag.json").write_text(json.dumps(res, indent=1, default=float))
    for f in part.glob("*.json"):
        f.unlink()
    print("written", out_dir, res["seconds"], "s")
    return res


if __name__ == "__main__":
    main(dry=len(sys.argv) > 1 and sys.argv[1] == "dry")
