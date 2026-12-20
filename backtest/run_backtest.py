"""Backtest the SMC model on free data with a pre-registered verdict rule.

Pre-registered (fixed before looking at any result):
  * Primary config = smc.Params() defaults. Forex keeps the London/NY kill
    zones; crypto trades 24h (killzones=()).
  * In-sample  : 2023-01-01 .. 2025-06-30   (sensitivity grid lives here)
  * Out-of-sample: 2025-07-01 .. end         (looked at once)
  * An edge needs ALL of: OOS trades >= 100, OOS avg R > 0 after costs,
    OOS profit factor >= 1.10, and avg R above the 95th percentile of a
    random-entry baseline with the same sides, stop sizes and R:R.

Usage: python run_backtest.py   -> reports/REPORT.md, reports/*.csv
"""
from __future__ import annotations

import itertools
import json
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from smc import Params, atr, detect, simulate, stats

ROOT = Path(__file__).resolve().parent
DATA, REPORTS = ROOT / "data", ROOT / "reports"
REPORTS.mkdir(exist_ok=True)

IS_END = pd.Timestamp("2025-07-01", tz="UTC")

# all-in round-trip cost per trade (spread + commission + slippage)
MARKETS = {
    "EURUSD": {"group": "forex", "cost": 0.00012},   # ~1.2 pip
    "GBPUSD": {"group": "forex", "cost": 0.00015},   # ~1.5 pip
    "USDJPY": {"group": "forex", "cost": 0.015},     # ~1.5 pip
    "XAUUSD": {"group": "forex", "cost": 0.35},      # ~35 cents
    "BTCUSDT": {"group": "crypto", "cost_pct": 0.0010},  # futures maker+taker+slip
    "ETHUSDT": {"group": "crypto", "cost_pct": 0.0010},
    "SOLUSDT": {"group": "crypto", "cost_pct": 0.0010},
    "BNBUSDT": {"group": "crypto", "cost_pct": 0.0010},
}


def primary(group: str) -> Params:
    p = Params() if group == "forex" else Params(killzones=())
    if EXEC_TF == "1h":
        p = replace(p, htf="4h")
    return p


def grid():
    htfs = ["1h", "4h"] if EXEC_TF == "15m" else ["4h", "1D"]
    for htf, kz, entry in itertools.product(htfs, [True, False], ["ce", "edge"]):
        base = Params(htf=htf, entry=entry, killzones=Params().killzones if kz else ())
        for rr, be in itertools.product([1.5, 2.0, 3.0], [0.0, 1.0]):
            yield base, rr, be


EXEC_TF = "15m"   # set from --tf


def load(sym: str) -> pd.DataFrame:
    df = pd.read_parquet(DATA / f"{sym}_15m.parquet")
    if EXEC_TF != "15m":
        df = df.resample(EXEC_TF, label="left", closed="left").agg(
            {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna()
    return df


def run_symbol(sym: str):
    m = MARKETS[sym]
    df = load(sym)
    cost = {"cost": m.get("cost", 0.0), "cost_pct": m.get("cost_pct", 0.0)}
    rows = []
    cache = {}
    for base, rr, be in grid():
        key = (base.htf, base.killzones, base.entry)
        if key not in cache:
            cache[key] = detect(df, base).setups
        st = cache[key]
        if len(st):
            st = st.assign(tp=st["entry"] + st["side"] * rr * st["risk"])
        p = replace(base, rr=rr, breakeven_at=be)
        tr = simulate(df, st, p, **cost)
        for part, t in (("IS", tr[tr.entry_time < IS_END] if len(tr) else tr),
                        ("OOS", tr[tr.entry_time >= IS_END] if len(tr) else tr)):
            rows.append({"symbol": sym, "group": m["group"], "part": part, "htf": p.htf,
                         "killzones": bool(p.killzones), "entry": p.entry, "rr": rr,
                         "breakeven": be, **stats(t)})
    # primary config, full detail
    p = primary(m["group"])
    st = detect(df, p).setups
    tr = simulate(df, st, p, **cost)
    tr.insert(0, "symbol", sym)
    base = random_baseline(df, tr, p, **cost)
    return rows, tr, base, (df.index[0], df.index[-1], len(df))


def _exit_r(h, l, o, t, side, risk, rr):
    """Market entry at open[t]; conservative stop-first; returns gross R."""
    e = o[t]
    sl, tp = e - side * risk, e + side * rr * risk
    for j in range(t, len(h)):
        if (l[j] <= sl) if side == 1 else (h[j] >= sl):
            return -1.0
        if j > t and ((h[j] >= tp) if side == 1 else (l[j] <= tp)):
            return rr
    return np.nan


def random_baseline(df, trades, p: Params, cost=0.0, cost_pct=0.0, reps=200, seed=1):
    """Same number of trades, same sides, same stop size in ATR, same R:R,
    but entered at random bars. Returns avg net R per repetition (OOS)."""
    if len(trades) == 0:
        return np.array([])
    tr = trades[trades.entry_time >= IS_END]
    if len(tr) == 0:
        return np.array([])
    rng = np.random.default_rng(seed)
    h, l, o = df["High"].to_numpy(), df["Low"].to_numpy(), df["Open"].to_numpy()
    a = atr(df)
    lo = int(np.searchsorted(df.index, IS_END))
    hi = len(df) - 500
    out = []
    for _ in range(reps):
        rs = []
        for side, ratr in zip(tr["side"].to_numpy(), tr["risk_atr"].to_numpy()):
            t = int(rng.integers(lo, hi))
            risk = ratr * a[t - 1]
            g = _exit_r(h, l, o, t, side, risk, p.rr)
            if not np.isnan(g):
                rs.append(g - (cost + cost_pct * o[t]) / risk)
        out.append(np.mean(rs))
    return np.array(out)


def verdict(oos: dict, base: np.ndarray) -> str:
    if oos.get("trades", 0) < 100:
        return f"غير مثبت: {oos.get('trades', 0)} صفقة فقط خارج العينة (المطلوب 100+)"
    p95 = float(np.percentile(base, 95)) if len(base) else np.nan
    checks = [oos["avg_r"] > 0, oos["profit_factor"] >= 1.10, oos["avg_r"] > p95]
    if all(checks):
        return "صمد أمام الاختبار (OOS + التكاليف + الدخول العشوائي)"
    return "مرفوض بدليل" if oos["avg_r"] <= 0 else "غير مثبت: إيجابي لكن لم يتفوق بوضوح على العشوائي"


def fmt(d: dict) -> str:
    if d.get("trades", 0) == 0:
        return "| 0 | - | - | - | - | - | - | - |"
    return (f"| {d['trades']} | {d['win_rate']*100:.1f}% | {d['avg_r_gross']:+.3f} | {d['avg_r']:+.3f} | {d['profit_factor']:.2f} "
            f"| {d['avg_cost_r']:.3f} | {d['return_pct']:+.1f}% | {d['max_dd_pct']:.1f}% |")


def _set_tf(tf):
    global EXEC_TF
    EXEC_TF = tf


def main():
    global EXEC_TF
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf", default="15m", choices=["15m", "1h"])
    EXEC_TF = ap.parse_args().tf
    syms = [s for s in MARKETS if (DATA / f"{s}_15m.parquet").exists()]
    with Pool(min(4, len(syms)), initializer=_set_tf, initargs=(EXEC_TF,)) as pool:
        res = pool.map(run_symbol, syms)
    grid_rows, all_tr, lines = [], [], []
    summary = {}
    for sym, (rows, tr, base, span) in zip(syms, res):
        grid_rows += rows
        all_tr.append(tr)
        is_s = stats(tr[tr.entry_time < IS_END]) if len(tr) else {"trades": 0}
        oos_s = stats(tr[tr.entry_time >= IS_END]) if len(tr) else {"trades": 0}
        v = verdict(oos_s, base)
        p95 = float(np.percentile(base, 95)) if len(base) else float("nan")
        summary[sym] = {"IS": is_s, "OOS": oos_s, "random_p95": p95,
                        "random_mean": float(base.mean()) if len(base) else None,
                        "verdict": v, "data": [str(span[0]), str(span[1]), span[2]]}
    g = pd.DataFrame(grid_rows)
    tag = "" if EXEC_TF == "15m" else f"_{EXEC_TF}"
    g.to_csv(REPORTS / f"grid{tag}.csv", index=False)
    trades = pd.concat(all_tr, ignore_index=True)
    trades.to_csv(REPORTS / f"trades_primary{tag}.csv", index=False)
    (REPORTS / f"summary{tag}.json").write_text(json.dumps(summary, indent=2, default=str))

    # pooled per group
    pooled = {}
    for grp in ("forex", "crypto"):
        t = trades[trades.symbol.map(lambda s: MARKETS[s]["group"]) == grp] if len(trades) else trades
        if len(t):
            t = t.sort_values("entry_time")
            pooled[grp] = {"IS": stats(t[t.entry_time < IS_END]), "OOS": stats(t[t.entry_time >= IS_END])}

    hdr = ("| الرمز | الجزء | صفقات | نسبة الربح | R قبل التكاليف | R بعد التكاليف | PF | تكلفة R | العائد @1% | أقصى تراجع |\n"
           "|---|---|---|---|---|---|---|---|---|---|")
    lines += ["# تقرير باك تيست SMC", "",
              f"البيانات: Dukascopy (فوركس وذهب) و Binance (كريبتو)، فريم التنفيذ {EXEC_TF}. "
              "التكاليف محسوبة في كل صفقة. المخاطرة 1% لكل صفقة.", "",
              f"داخل العينة: حتى {IS_END.date()} · خارج العينة: من {IS_END.date()}", "",
              "## الإعداد الأساسي (محدد مسبقاً)", "", hdr]
    for sym, s in summary.items():
        lines.append(f"| {sym} | IS " + fmt(s["IS"]))
        lines.append(f"| {sym} | **OOS** " + fmt(s["OOS"]))
    lines += ["", "## مجمّع حسب السوق", "", hdr]
    for grp, s in pooled.items():
        lines.append(f"| {grp} | IS " + fmt(s["IS"]))
        lines.append(f"| {grp} | **OOS** " + fmt(s["OOS"]))
    lines += ["", "## مقارنة بالدخول العشوائي والحكم (OOS)", "",
              "| الرمز | متوسط R للاستراتيجية | متوسط R عشوائي | P95 عشوائي | الحكم |", "|---|---|---|---|---|"]
    for sym, s in summary.items():
        ar = s["OOS"].get("avg_r", float("nan"))
        rm = s["random_mean"] if s["random_mean"] is not None else float("nan")
        lines.append(f"| {sym} | {ar:+.3f} | {rm:+.3f} | {s['random_p95']:+.3f} | {s['verdict']} |")

    # sensitivity: pooled IS avg R per config, then the same config OOS
    if len(g):
        key = ["group", "htf", "killzones", "entry", "rr", "breakeven"]
        agg = (g.assign(sum_r=g["avg_r"].fillna(0) * g["trades"])
                 .groupby(key + ["part"])[["sum_r", "trades"]].sum().reset_index())
        agg["avg_r"] = agg["sum_r"] / agg["trades"].replace(0, np.nan)
        piv = agg.pivot_table(index=key, columns="part", values=["avg_r", "trades"]).reset_index()
        piv.columns = [" ".join(c).strip() for c in piv.columns]
        piv.to_csv(REPORTS / f"sensitivity{tag}.csv", index=False)
        lines += ["", "## الحساسية: أفضل 5 إعدادات داخل العينة لكل سوق، وكيف أدّت خارجها", "",
                  "| السوق | HTF | Killzones | الدخول | RR | BE | IS صفقات | IS متوسط R | OOS صفقات | OOS متوسط R |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for grp in ("forex", "crypto"):
            top = piv[piv.group == grp].sort_values("avg_r IS", ascending=False).head(5)
            for d in top.to_dict("records"):
                lines.append(f"| {grp} | {d['htf']} | {d['killzones']} | {d['entry']} | {d['rr']} | {d['breakeven']} "
                             f"| {d['trades IS']:.0f} | {d['avg_r IS']:+.3f} | {d['trades OOS']:.0f} | {d['avg_r OOS']:+.3f} |")
    (REPORTS / f"REPORT{tag}.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
