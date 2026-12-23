"""Pictures of F2 for checking by eye: the balance with and without costs, every variant on one scale,
and six real trades.

Usage: python runs/smc_f2/pictures.py [all | balance | compare | trades]
The six trades are drawn by numpy default_rng(2026).choice, as registered, never by their result.
"""
import json
import sys

import numpy as np

import run_f2 as rf
from run_f2 import HERE, se

import charts as f1  # the drawing tools of F1
from charts import DOWN, GRID, INK, SOFT, UP, ZONE, Patch, Rectangle, bare, candles, frame_ticks, hline, margins, note, plt, swing, when
from gauntlet import smc_full as sf
from gauntlet.smc import ny_clock

F2 = json.loads((HERE / "F2.json").read_text())
FREE = {"spread_mult": 0.0, "slip_mult": 0.0}


def load():
    _, doc = rf.registered()
    z = rf.gold()
    rows, _, ex = se.run_event(F2["spec"], z.z1, doc["account"])
    assert len(rows) == F2["n"]
    return z, doc["account"], rows, ex


def balance(z, acct, rows, ex):
    m, r = z.z1, ex["r"]
    days, paths = f1.random_paths(z, acct, rows, ex, spec=F2["spec"])
    lo, mid, hi = np.percentile(paths, [5, 50, 95], axis=0)
    free, _, ex0 = se.run_event(F2["spec"], m, acct, **FREE)
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(11, 8.2), dpi=170, gridspec_kw={"height_ratios": [2.6, 1]})
    ax.fill_between(days, lo, hi, color="#e9e9e9", lw=0, zorder=1)
    end = days[-1] + np.timedelta64(40, "D")
    for q, x, color, name in ((free, ex0["r"], SOFT, "without any costs"), (rows, r, UP, "after costs")):
        t = m.t[q[:, 1].astype(int)].astype("datetime64[s]")
        ax.step(np.r_[days[0], t, days[-1]], np.r_[0, np.cumsum(x), x.sum()], where="post", color=color, lw=2, zorder=3)
        ax.text(end, x.sum(), f"{name}\n{x.sum():+.0f}R", color=INK, fontsize=10, va="center", weight="bold" if color == UP else "normal")
    k = len(days) * 7 // 10
    ax.annotate("grey: 90% of the random entries\n(M15 side, same hours, stops and targets)", (days[k], lo[k]), (days[len(days) // 12], -480),
                color=SOFT, fontsize=9, va="center", arrowprops=dict(arrowstyle="-", color=SOFT, lw=0.8))
    ax.axhline(0, color=INK, lw=0.8, zorder=2)
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.set_ylabel("sum of results in R (1R = 1% of the starting balance)", fontsize=9, color=SOFT)
    year = np.array([rf._year(x) for x in m.t[rows[:, 0].astype(int)]])
    ys = np.arange(2010, 2020)
    s = np.array([r[year == y].sum() for y in ys])
    bx.bar(ys, s, width=0.55, color=np.where(s > 0, UP, DOWN), zorder=3)
    for y, v in zip(ys, s):
        bx.text(y, v + (4 if v > 0 else -4), f"{v:+.0f}", ha="center", va="bottom" if v > 0 else "top", fontsize=9, color=INK)
    bx.axhline(0, color=INK, lw=0.8, zorder=4)
    bx.set_xticks(ys, [f"{y}\n{(year == y).sum()} trades" for y in ys])
    bx.set_ylim(s.min() - 30, s.max() + 30)
    bx.set_yticks([])
    for a in (ax, bx):
        bare(a)
    ax.set_xlim(days[0], days[-1] + np.timedelta64(560, "D"))
    ax.set_xticks([np.datetime64(f"{y}-01-01") for y in range(2010, 2021)], range(2010, 2021))
    fig.text(0.02, 0.975, "The video's strategy loses on gold in nine years of ten", fontsize=14, color=INK, va="top", weight="bold")
    fig.text(0.02, 0.942, f"{len(r):,} trades, 2010-2019, after spread and slippage: profit factor {F2['pf']:.2f}, {F2['avg_r']:+.2f}R per trade", fontsize=10,
             color=SOFT, va="top")
    fig.text(0.02, 0.012, "Dukascopy one-minute prices, stress windows left out. Lower part: result of each year in R, after costs.", fontsize=8, color=SOFT)
    fig.subplots_adjust(left=0.065, right=0.985, top=0.9, bottom=0.095, hspace=0.16)
    fig.savefig(HERE / "balance.png", facecolor="white")
    plt.close(fig)


def compare():
    red = json.loads((HERE / "red_team.json").read_text())
    names = {"n-1": "M15 swing 4 candles", "n+1": "M15 swing 6 candles", "w5+1": "wider M5 swings", "w1+1": "wider M1 swings",
             "stop at the extreme itself, as in the video": "stop at the extreme itself", "bufferx1.2": "stop a little wider", "target 3R": "target 3R",
             "rrx0.8": "target 4R", "rrx1.2": "target 6R", "horizonx1.2": "longest hold 29 hours"}
    base = {"n": F2["n"], "mean_r": F2["avg_r"], "se": F2["description"]["sd_r"] / np.sqrt(F2["n"]), "pf": F2["pf"]}
    a = [("the rules as registered (F2)", base, True)] + [(v, red["variants"][k], False) for k, v in names.items()]
    g, now = F2["groups"], F2["with_the_spread_of_today"]
    b = [("without any costs", F2["without_costs"], False), ("with the spread of today", now, False), ("buys", g["buy"], False), ("sells", g["sell"], False),
         ("London", g["london"], False), ("New York", g["new_york"], False)]
    fig, axes = plt.subplots(2, 1, figsize=(11, 9.4), dpi=170, sharex=True, gridspec_kw={"height_ratios": [len(a), len(b)]})
    for ax, items, head in zip(axes, (a, b), ("After costs: the registered rules, then one number changed at a time", "The registered rules read in other ways")):
        for y, (name, v, main) in enumerate(items):
            w = 1.96 * v["se"]
            ax.plot([v["mean_r"] - w, v["mean_r"] + w], [y, y], color=UP if main else SOFT, lw=2, solid_capstyle="round", zorder=3)
            ax.plot(v["mean_r"], y, "o", ms=9, color=UP if main else SOFT, mec="white", mew=1.6, zorder=4)
            ax.text(-0.62, y, name, fontsize=10, color=INK, va="center", weight="bold" if main else "normal")
            ax.text(0.2, y, f"{v['mean_r']:+.3f}R     {v['n']:,} trades     PF {v['pf']:.2f}", fontsize=9.5, color=INK, va="center")
        ax.axvline(0, color=INK, lw=0.9, zorder=2)
        ax.set_ylim(len(items) - 0.4, -0.6)
        ax.set_xlim(-0.63, 0.45)
        ax.set_yticks([])
        ax.set_xticks(np.arange(-0.3, 0.11, 0.1), ["-0.3R", "-0.2R", "-0.1R", "0", "+0.1R"])
        ax.grid(axis="x", color=GRID, lw=0.6)
        bare(ax)
        ax.tick_params(labelbottom=True)
        ax.set_title(head, loc="left", fontsize=10.5, color=INK, pad=6, weight="bold")
    fig.text(0.02, 0.98, "No single change of a number turns the loss into a gain", fontsize=14, color=INK, va="top", weight="bold")
    fig.text(0.02, 0.952, "Dot = average result per trade. Line = 95% range: left of zero means a loss that luck does not explain.", fontsize=10, color=SOFT, va="top")
    fig.subplots_adjust(left=0.02, right=0.985, top=0.895, bottom=0.045, hspace=0.2)
    fig.savefig(HERE / "compare.png", facecolor="white")
    plt.close(fig)


def draw(z, rows, ex, x, path):
    m, d = z.z1, {k: v[x] for k, v in ex["detail"].items()}
    i, out, s = int(rows[x, 0]), int(rows[x, 1]), int(rows[x, 2])
    piece = next(p for a, p in se.pieces(m) if a <= i < a + len(p))
    raw = z.base.gold
    f = raw.o[np.searchsorted(raw.t, m.t[i])] / m.o[i]                        # back to the prices of the day
    real = lambda b: b._replace(o=b.o * f, h=b.h * f, l=b.l * f, c=b.c * f)
    b5, b1, buy = real(sf.bars(piece, 5)), real(sf.bars(piece, 1)), s > 0
    at = lambda b, t: int(np.searchsorted(b.t, t, side="right") - 1)
    limit, sl, tp, level, r = rows[x, 8] * f, ex["sl"][x] * f, ex["tp"][x] * f, d["level"] * f, ex["r"][x]
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(11, 11.6), dpi=170, gridspec_kw={"height_ratios": [1, 1]})

    # upper chart, M5: the level, the sweep and how the trade ended
    v, w, je, jx = at(b5, d["level_bar"]), at(b5, d["sweep"]), at(b5, m.t[i]), at(b5, m.t[out])
    a, b = max(0, min(v, je - 40) - 6), min(jx + 8, je + 120, len(b5.t))
    candles(ax, b5, a, b, (sl, tp, limit))
    margins(ax, a, b)
    ax.axvspan(je - 0.5, min(jx, b - 1) + 0.5, color="#f4f4f4", lw=0, zorder=0)
    ax.plot([v, w], [level, level], color=INK, lw=1.2, zorder=6)
    note(ax, v, level, "M5 low" if buy else "M5 high", not buy)
    for y, text, dash in ((tp, "target 5R", True), (limit, "entry", False), (sl, "stop", True)):
        hline(ax, je, b, y, text, dash)
    if jx < b:
        ax.plot(jx, limit + s * r * abs(limit - sl), "s", ms=8, color=INK, mec="white", mew=1.5, zorder=9)
    frame_ticks(ax, b5, a, b)
    late = "" if jx < b else f" (closed later: {when(m.t[out])})"
    ax.set_title(f"M5: the level taken and the end of the trade{late}", loc="left", fontsize=10.5, color=INK, pad=5, weight="bold")

    # lower chart, M1: extreme, break, order, fill
    w, lo, br, od, fi = (at(b1, t) for t in (d["sweep"], d["low"], d["break"], d["order"], m.t[i]))
    edge = b1.h if buy else b1.l
    q = next(k for k in range(lo, max(lo - 400, 0), -1) if np.isclose(edge[k], d["swing"] * f, atol=1e-6))
    a, b = max(0, min(q, w, lo - 20) - 8), min(fi + 15, od + 130, len(b1.t))
    candles(bx, b1, a, b, (sl, limit, level))
    margins(bx, a, b)
    c5 = at(b5, d["low"])
    left = at(b1, b5.t[c5])
    bx.add_patch(Rectangle((left - 0.5, b5.l[c5]), max(min(fi, b - 1) - left + 1, 1), b5.h[c5] - b5.l[c5], color=ZONE, alpha=0.25, lw=0, zorder=1))
    bx.plot([a, w], [level, level], color=SOFT, lw=1.4, zorder=5)
    bx.annotate("level taken", (a, level), (2, 3 if not buy else -3), textcoords="offset points", fontsize=8, color=INK, va="bottom" if not buy else "top", zorder=9)
    swing(bx, q, br, edge[q], "M1 high" if buy else "M1 low", buy)
    note(bx, br, b1.h[br] if buy else b1.l[br], "break", buy)
    note(bx, lo, b1.l[lo] if buy else b1.h[lo], "extreme", not buy)
    hline(bx, od, b, limit, "entry", False)
    hline(bx, od, b, sl, "stop")
    if fi < b:
        bx.plot(fi, limit, "o", ms=8, color=INK, mec="white", mew=1.5, zorder=9)
    frame_ticks(bx, b1, a, b)
    ny = int(ny_clock(m.t[i: i + 1])[0][0])
    bx.set_title(f"M1: the break and the limit order at the M5 candle (filled {ny // 60:02d}:{ny % 60:02d} New York)", loc="left", fontsize=10.5, color=INK, pad=5, weight="bold")
    word = {"tp": "target", "sl": "stop", "time": "time limit"}[se.EXIT[int(rows[x, 7])]]
    fig.text(0.02, 0.984, f"Trade {x + 1:,} of {len(rows):,}: {'buy' if buy else 'sell'}, {when(m.t[i], '%d %B %Y')}, {r:+.2f}R ({word})", fontsize=14, color=INK, va="top", weight="bold")
    fig.legend(handles=[Patch(color=UP, label="up candle"), Patch(color=DOWN, label="down candle"), Patch(facecolor=ZONE, alpha=0.4, label="M5 candle of the extreme")],
               loc="upper right", bbox_to_anchor=(0.985, 0.968), ncol=3, frameon=False, fontsize=8.5, labelcolor=INK)
    fig.text(0.02, 0.008, "Gold, Dukascopy bid prices, UTC. Dot = filled, square = closed, grey = trade open. Six trades drawn at random, not by result.", fontsize=8, color=SOFT)
    fig.subplots_adjust(left=0.035, right=0.945, top=0.93, bottom=0.045, hspace=0.14)
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def main(what="all"):
    if what in ("all", "compare"):
        compare()
    if what == "compare":
        return
    z, acct, rows, ex = load()
    if what in ("all", "balance"):
        balance(z, acct, rows, ex)
    if what in ("all", "trades"):
        (HERE / "examples").mkdir(exist_ok=True)
        for x in np.sort(np.random.default_rng(2026).choice(len(rows), 6, replace=False)):
            draw(z, rows, ex, int(x), HERE / "examples" / f"trade_{x + 1:04d}.png")
            print("trade", x + 1, round(float(ex["r"][x]), 2))


if __name__ == "__main__":
    main(*sys.argv[1:2])
