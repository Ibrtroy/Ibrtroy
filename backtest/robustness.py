"""Three tests before anything goes live.

1. Monte Carlo : reshuffle the order of the same trades 1,000 times; size for
                 the 95th-percentile drawdown, not the backtest one. A bootstrap
                 (resample with replacement) gives the chance the edge is > 0.
2. Walk-forward: optimise on 12 months, trade the next 6 untouched, roll
                 forward. The out-of-sample result is the only honest one.
3. Sensitivity : neighbouring settings must also work. A lone peak is a
                 warning; a plateau is what we want.

Usage: python robustness.py [--tf 15m|1h]  -> reports/ROBUSTNESS[_1h].md
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from multiprocessing import Pool

import numpy as np
import pandas as pd

import run_backtest as rb
from smc import detect, simulate

RISK = 0.01
KEY = ["htf", "killzones", "entry", "rr", "breakeven"]


def cfg_trades(sym: str) -> pd.DataFrame:
    m = rb.MARKETS[sym]
    df = rb.load(sym)
    cost = {"cost": m.get("cost", 0.0), "cost_pct": m.get("cost_pct", 0.0)}
    cache, out = {}, []
    for base, rr, be in rb.grid():
        k = (base.htf, base.killzones, base.entry)
        if k not in cache:
            cache[k] = detect(df, base).setups
        st = cache[k]
        if not len(st):
            continue
        st = st.assign(tp=st["entry"] + st["side"] * rr * st["risk"])
        t = simulate(df, st, replace(base, rr=rr, breakeven_at=be), **cost)
        if len(t):
            out.append(t[["entry_time", "r_net"]].assign(
                symbol=sym, group=m["group"], htf=base.htf, killzones=bool(base.killzones),
                entry=base.entry, rr=rr, breakeven=be))
    return pd.concat(out, ignore_index=True)


# ---------------------------------------------------------------- 1. Monte Carlo
def max_dd(r: np.ndarray) -> float:
    eq = np.cumprod(1 + r * RISK)
    peak = np.maximum.accumulate(np.concatenate([[1.0], eq]))[1:]
    return float((1 - eq / peak).max() * 100)


def monte_carlo(r: np.ndarray, n=1000, seed=7) -> dict:
    rng = np.random.default_rng(seed)
    dds = np.array([max_dd(rng.permutation(r)) for _ in range(n)])
    boot = np.array([rng.choice(r, len(r)).mean() for _ in range(n)])
    return {"trades": len(r), "avg_r": float(r.mean()), "backtest_dd": max_dd(r),
            "dd_p95": float(np.percentile(dds, 95)), "p_edge_pos": float((boot > 0).mean()),
            "avg_r_ci": (float(np.percentile(boot, 5)), float(np.percentile(boot, 95)))}


# ---------------------------------------------------------------- 2. Walk-forward
def walk_forward(t: pd.DataFrame, train_m=12, test_m=6, min_trades=20) -> tuple[pd.DataFrame, list]:
    start = pd.Timestamp("2023-01-01", tz="UTC")
    end = t["entry_time"].max()
    oos, log = [], []
    tr0 = start
    while True:
        tr1 = tr0 + pd.DateOffset(months=train_m)
        te1 = tr1 + pd.DateOffset(months=test_m)
        if tr1 >= end:
            break
        train = t[(t.entry_time >= tr0) & (t.entry_time < tr1)]
        g = train.groupby(KEY)["r_net"].agg(["mean", "size"])
        g = g[g["size"] >= min_trades]
        if len(g):
            best = g["mean"].idxmax()
            sel = dict(zip(KEY, best))
            test = t[(t.entry_time >= tr1) & (t.entry_time < te1)]
            mask = np.logical_and.reduce([test[k] == v for k, v in sel.items()])
            picked = test[mask]
            oos.append(picked)
            log.append({"train": f"{tr0:%Y-%m}..{tr1:%Y-%m}", "test": f"{tr1:%Y-%m}..{min(te1, end):%Y-%m}",
                        **sel, "is_avg_r": g.loc[best, "mean"], "is_trades": int(g.loc[best, "size"]),
                        "oos_avg_r": picked["r_net"].mean() if len(picked) else np.nan,
                        "oos_trades": len(picked)})
        tr0 = tr0 + pd.DateOffset(months=test_m)
    return (pd.concat(oos).sort_values("entry_time") if oos else pd.DataFrame()), log


# ---------------------------------------------------------------- 3. Sensitivity
def neighbours(t: pd.DataFrame) -> pd.DataFrame:
    """For every config: its avg R, and the share of one-step neighbours
    (configs differing in exactly one setting) that are also > 0."""
    g = t.groupby(KEY)["r_net"].agg(["mean", "size"]).reset_index()
    rows = []
    for _, r in g.iterrows():
        diff = sum((g[k] != r[k]).astype(int) for k in KEY)
        nb = g[diff == 1]
        rows.append({**{k: r[k] for k in KEY}, "avg_r": r["mean"], "trades": int(r["size"]),
                     "neighbours": len(nb), "neighbours_pos": float((nb["mean"] > 0).mean()) if len(nb) else np.nan})
    return pd.DataFrame(rows).sort_values("avg_r", ascending=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf", default="15m", choices=["15m", "1h"])
    tf = ap.parse_args().tf
    rb.EXEC_TF = tf
    syms = [s for s in rb.MARKETS if (rb.DATA / f"{s}_15m.parquet").exists()]
    with Pool(4, initializer=rb._set_tf, initargs=(tf,)) as pool:
        t = pd.concat(pool.map(cfg_trades, syms), ignore_index=True)
    tag = "" if tf == "15m" else "_1h"
    L = [f"# اختبارات المتانة الثلاثة: فريم {tf}", "",
         "المخاطرة 1% لكل صفقة. كل الأرقام بعد التكاليف (R صافي).", ""]
    for grp in ("forex", "crypto"):
        tg = t[t.group == grp]
        p = rb.primary(grp)
        prim = tg[(tg.htf == p.htf) & (tg.killzones == bool(p.killzones)) & (tg.entry == p.entry)
                  & (tg.rr == p.rr) & (tg.breakeven == p.breakeven_at)].sort_values("entry_time")
        wf, log = walk_forward(tg, min_trades=20 if tf == "15m" else 10)
        L += [f"## {grp}", "", "### 1. Monte Carlo (1,000 إعادة ترتيب + bootstrap)", "",
              "| العينة | صفقات | متوسط R | أقصى تراجع في الباك تيست | أسوأ 5% من الترتيبات | الأسوأ ÷ الباك تيست | احتمال أن الـ edge > 0 | نطاق متوسط R (90%) |",
              "|---|---|---|---|---|---|---|---|"]
        for name, r in (("الإعداد الأساسي (كل الفترة)", prim["r_net"].to_numpy()),
                        ("Walk-forward (خارج العينة فقط)", wf["r_net"].to_numpy() if len(wf) else np.array([]))):
            if len(r) < 10:
                L.append(f"| {name} | {len(r)} | - | - | - | - | - | - |")
                continue
            mc = monte_carlo(r)
            ratio = mc["dd_p95"] / mc["backtest_dd"] if mc["backtest_dd"] > 0 else np.nan
            L.append(f"| {name} | {mc['trades']} | {mc['avg_r']:+.3f} | {mc['backtest_dd']:.1f}% | {mc['dd_p95']:.1f}% "
                     f"| {ratio:.1f}x | {mc['p_edge_pos']*100:.0f}% | {mc['avg_r_ci'][0]:+.3f} .. {mc['avg_r_ci'][1]:+.3f} |")
        L += ["", "### 2. Walk-forward (تحسين 12 شهر، اختبار 6 أشهر لم تُرَ، ثم تحريك)", "",
              "| فترة التحسين | فترة الاختبار | الإعداد المختار | متوسط R داخل | صفقات داخل | متوسط R خارج | صفقات خارج |",
              "|---|---|---|---|---|---|---|"]
        for w in log:
            cfg = f"HTF {w['htf']}, KZ {w['killzones']}, {w['entry']}, RR {w['rr']}, BE {w['breakeven']}"
            L.append(f"| {w['train']} | {w['test']} | {cfg} | {w['is_avg_r']:+.3f} | {w['is_trades']} "
                     f"| {w['oos_avg_r']:+.3f} | {w['oos_trades']} |")
        if log:
            is_mean = np.nanmean([w["is_avg_r"] for w in log])
            oos_mean = wf["r_net"].mean() if len(wf) else np.nan
            eff = oos_mean / is_mean if is_mean > 0 else np.nan
            L += ["", f"متوسط R للإعداد المختار داخل العينة: {is_mean:+.3f} · خارج العينة: {oos_mean:+.3f} "
                  f"({len(wf)} صفقة) · كفاءة الـ walk-forward: "
                  + (f"{eff*100:.0f}%" if not np.isnan(eff) else "لا تُحسب (داخل العينة ≤ 0)")]
        nb = neighbours(tg)
        nb.to_csv(rb.REPORTS / f"neighbours_{grp}{tag}.csv", index=False)
        pos = nb[nb.avg_r > 0]
        L += ["", "### 3. الحساسية (هل الجيران يعملون أيضاً؟)", "",
              f"إعدادات ربحت على كامل الفترة: {len(pos)} من {len(nb)}.", "",
              "| HTF | KZ | الدخول | RR | BE | متوسط R | صفقات | جيران إيجابيون |", "|---|---|---|---|---|---|---|---|"]
        for r in nb.head(5).itertuples(index=False):
            L.append(f"| {r.htf} | {r.killzones} | {r.entry} | {r.rr} | {r.breakeven} | {r.avg_r:+.3f} | {r.trades} "
                     f"| {r.neighbours_pos*100:.0f}% من {r.neighbours} |")
        L.append("")
    out = "\n".join(L) + "\n"
    (rb.REPORTS / f"ROBUSTNESS{tag}.md").write_text(out)
    print(out)


if __name__ == "__main__":
    main()
