"""Live SMC scan: which market is closest to an entry zone right now.

For every symbol with data it reports the HTF bias, any pending SMC limit
order (sweep + MSS + FVG already happened, waiting for the retrace), the
nearest unfilled FVG in the bias direction, liquidity levels and
support/resistance from confirmed swings. Distances are in ATR so markets
are comparable. A chart per symbol is saved to reports/charts/.

Usage: python scan.py [--price SYMBOL=PRICE ...]   (override last price)
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from run_backtest import MARKETS, primary
from smc import detect

ROOT = Path(__file__).resolve().parent
DATA, CHARTS = ROOT / "data", ROOT / "reports" / "charts"
CHARTS.mkdir(parents=True, exist_ok=True)
LOOKBACK = 400   # bars kept for levels and the chart


def htf_levels(df, last, rule="1h", L=3, days=20, k=3):
    """Support/resistance from CONFIRMED 1h swing points, spaced >= 0.5 ATR(1h)."""
    h1 = df[df.index >= df.index[-1] - pd.Timedelta(days=days)].resample(
        rule, label="left", closed="left").agg({"High": "max", "Low": "min", "Close": "last"}).dropna()
    hi, lo, cl = h1["High"].to_numpy(), h1["Low"].to_numpy(), h1["Close"].to_numpy()
    tr = np.maximum.reduce([hi[1:] - lo[1:], np.abs(hi[1:] - cl[:-1]), np.abs(lo[1:] - cl[:-1])])
    gap = 0.5 * tr[-50:].mean()
    highs = [hi[i] for i in range(L, len(hi) - L) if hi[i] == hi[i - L:i + L + 1].max()]
    lows = [lo[i] for i in range(L, len(lo) - L) if lo[i] == lo[i - L:i + L + 1].min()]

    def pick(vals, above):
        vals = sorted(v for v in vals if (v > last if above else v < last))
        if not above:
            vals = vals[::-1]
        out = []
        for v in vals:
            if all(abs(v - u) >= gap for u in out):
                out.append(v)
            if len(out) == k:
                break
        return out
    return pick(highs + lows, True), pick(highs + lows, False)


def pending_setup(df, det, p):
    """Newest setup whose limit order would still be live at the last bar."""
    st = det.setups
    if not len(st):
        return None
    n = len(df)
    h, l = df["High"].to_numpy(), df["Low"].to_numpy()
    for r in st.iloc[::-1].itertuples():
        if r.expires < n - 1:
            break
        seg_h, seg_l = h[r.i + 1:], l[r.i + 1:]
        filled = (seg_l <= r.entry).any() if r.side == 1 else (seg_h >= r.entry).any()
        tp_hit = (seg_h >= r.tp).any() if r.side == 1 else (seg_l <= r.tp).any()
        if not filled and not tp_hit:
            return r
    return None


def open_fvgs(df, det, side, start):
    """FVGs in `side` direction formed after `start` and not fully filled."""
    h, l = df["High"].to_numpy(), df["Low"].to_numpy()
    out = []
    for i, s, bot, top in det.fvgs:
        if i < start or s != side:
            continue
        later_l, later_h = l[i + 1:], h[i + 1:]
        if side == 1 and (later_l < bot).any():
            continue
        if side == -1 and (later_h > top).any():
            continue
        out.append((i, bot, top))
    return out


def scan_symbol(sym, price_override=None):
    df = pd.read_parquet(DATA / f"{sym}_15m.parquet")
    p = primary(MARKETS[sym]["group"])
    det = detect(df, p)
    n, st = len(df), det.state
    last = float(price_override or df["Close"].iloc[-1])
    a = st["atr"]
    bias = st["bias"]
    pend = pending_setup(df, det, p)
    start = n - LOOKBACK
    zones = open_fvgs(df, det, bias if bias else 1, start) if bias else []
    near = None
    if zones:
        if bias == 1:
            below = [z for z in zones if z[2] <= last]
            near = max(below, key=lambda z: z[2]) if below else None
        else:
            above = [z for z in zones if z[1] >= last]
            near = min(above, key=lambda z: z[1]) if above else None
    sh = [s for s in det.swings_high if s[0] >= start]
    sl = [s for s in det.swings_low if s[0] >= start]
    res, sup = htf_levels(df, last)
    row = {"symbol": sym, "last_bar": df.index[-1], "price": last, "atr": a,
           "bias": {1: "صاعد", -1: "هابط", 0: "محايد"}[bias],
           "resistance": res, "support": sup,
           "liq_above": st["liq_high"], "liq_below": st["liq_low"]}
    if pend is not None:
        row.update(status="أمر معلّق جاهز", side="شراء" if pend.side == 1 else "بيع",
                   entry=pend.entry, sl=pend.sl, tp=pend.tp,
                   dist_atr=abs(last - pend.entry) / a,
                   bars_left=int(pend.expires - (n - 1)))
    elif near is not None:
        edge = near[2] if bias == 1 else near[1]
        row.update(status="منطقة FVG مع الاتجاه (انتظر sweep + MSS)",
                   side="شراء" if bias == 1 else "بيع",
                   zone=(near[1], near[2]), dist_atr=abs(last - edge) / a)
    else:
        row.update(status="لا إعداد", dist_atr=np.inf)
    cs = n - 200
    _chart(sym, df.iloc[cs:], det, cs, pend, zones, res, sup, last, row)
    return row


def _chart(sym, d, det, start, pend, zones, res, sup, last, row):
    fig, ax = plt.subplots(figsize=(13, 6.5), dpi=110)
    x = np.arange(len(d))
    o, h, l, c = (d[k].to_numpy() for k in ("Open", "High", "Low", "Close"))
    up = c >= o
    ax.vlines(x, l, h, color=np.where(up, "#26a69a", "#ef5350"), lw=0.7)
    ax.bar(x, c - o, bottom=o, width=0.7, color=np.where(up, "#26a69a", "#ef5350"))
    for i, b, t in [z for z in zones if z[0] >= start][-6:]:
        ax.add_patch(plt.Rectangle((i - start, b), len(d) - (i - start), t - b,
                                   color="#2962ff" if t else "#2962ff", alpha=0.15))
    for lv in res:
        ax.axhline(lv, color="#ef5350", ls="--", lw=0.8)
        ax.text(len(d) + 1, lv, f"R {lv:g}", color="#ef5350", fontsize=7, va="center")
    for lv in sup:
        ax.axhline(lv, color="#26a69a", ls="--", lw=0.8)
        ax.text(len(d) + 1, lv, f"S {lv:g}", color="#26a69a", fontsize=7, va="center")
    for s in det.swings_high:
        if s[0] >= start:
            ax.plot(s[0] - start, s[1], "v", color="#ef5350", ms=4)
    for s in det.swings_low:
        if s[0] >= start:
            ax.plot(s[0] - start, s[1], "^", color="#26a69a", ms=4)
    if pend is not None:
        xi = pend.i - start
        for lv, col, lab in ((pend.entry, "#2962ff", "ENTRY"), (pend.sl, "#d50000", "SL"),
                             (pend.tp, "#00c853", "TP")):
            ax.hlines(lv, xi, len(d) + 8, color=col, lw=1.6)
            ax.text(len(d) + 9, lv, f"{lab} {lv:g}", color=col, fontsize=8, va="center", weight="bold")
    ax.axhline(last, color="black", lw=0.6, alpha=0.5)
    en = {"صاعد": "BULLISH", "هابط": "BEARISH", "محايد": "NEUTRAL"}
    st_en = ("PENDING ORDER" if "entry" in row else
             "price near FVG in bias direction: wait for sweep + MSS" if "zone" in row else "no setup")
    ax.set_title(f"{sym} 15m | HTF bias {en[row['bias']]} | {st_en} | last bar {row['last_bar']:%Y-%m-%d %H:%M} UTC",
                 fontsize=10)
    ax.set_xlim(-2, len(d) + 25)
    ticks = np.linspace(0, len(d) - 1, 8).astype(int)
    ax.set_xticks(ticks, [d.index[t].strftime("%m-%d %H:%M") for t in ticks], fontsize=7)
    ax.grid(alpha=0.2)
    fig.tight_layout()
    fig.savefig(CHARTS / f"{sym}.png")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--price", nargs="*", default=[])
    a = ap.parse_args()
    over = dict(kv.split("=") for kv in a.price)
    rows = []
    for sym in MARKETS:
        if (DATA / f"{sym}_15m.parquet").exists():
            rows.append(scan_symbol(sym, float(over[sym]) if sym in over else None))
    rows.sort(key=lambda r: r["dist_atr"])
    lines = ["# مسح SMC: الأقرب لمنطقة الدخول", "",
             "| # | الرمز | آخر شمعة UTC | السعر | الاتجاه | الحالة | الاتجاه المقترح | الدخول / المنطقة | SL | TP | المسافة (ATR) |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, r in enumerate(rows, 1):
        zone = (f"{r['entry']:g}" if "entry" in r else
                f"{r['zone'][0]:g} - {r['zone'][1]:g}" if "zone" in r else "-")
        lines.append(f"| {k} | {r['symbol']} | {r['last_bar']:%m-%d %H:%M} | {r['price']:g} | {r['bias']} "
                     f"| {r['status']} | {r.get('side', '-')} | {zone} | {r.get('sl', float('nan')):g} "
                     f"| {r.get('tp', float('nan')):g} | {r['dist_atr']:.2f} |")
    lines += ["", "## الدعم والمقاومة (قمم وقيعان مؤكدة على فريم الساعة) والسيولة (فريم 15 دقيقة)", ""]
    for r in rows:
        lines.append(f"- **{r['symbol']}**: مقاومة {', '.join(f'{v:g}' for v in r['resistance']) or '-'} · "
                     f"دعم {', '.join(f'{v:g}' for v in r['support']) or '-'} · "
                     f"سيولة فوق {r['liq_above']:g} · سيولة تحت {r['liq_below']:g}")
    out = "\n".join(lines) + "\n"
    (ROOT / "reports" / "SCAN.md").write_text(out)
    print(out)


if __name__ == "__main__":
    main()
