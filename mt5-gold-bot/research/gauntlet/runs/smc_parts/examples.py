"""Chart sheets for checking the SMC rules by eye: three examples of each rule on gold M15.

Usage: python runs/smc_parts/examples.py [output folder]
The three events are drawn by a fixed random seed from 2019, never by how the trade ended.
"""
import datetime as dt
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from gauntlet import smc_parts as sp  # noqa: E402

UP, DOWN, ZONE = "#257de0", "#f47230", "#00b894"      # blue, orange, aqua: safe for colour-blind readers
INK, SOFT, GRID = "#191919", "#666666", "#e6e6e6"
TITLES = {
    "sweep_swing": ("Sweep of a swing", "wick more than 0.15 ATR past the last swing, close back inside; trade against the wick"),
    "sweep_level": ("Sweep of a daily level", "same test on yesterday's high or low, or the Asia range; trade against the wick"),
    "bos": ("Break of structure (BOS)", "close beyond the last swing, same direction as the previous break; trade with it"),
    "choch": ("Change of character (CHoCH)", "close beyond the last swing, against the previous break; trade with the new direction"),
    "ob_touch": ("Order block, first touch", "block = last opposite candle before a break, known only at the break; trade away from it"),
    "fvg_touch": ("Fair value gap, first touch", "gap between candle 1 and candle 3, known at the third close; trade away from it"),
    "filters": ("The three filters", "H4 trend, discount or premium half of the H4 range, and New York kill zones")}
LEVELS = ("Asia high", "Asia low", "yesterday's high", "yesterday's low")


def when(t, fmt="%d %b %H:%M"):
    return dt.datetime.fromtimestamp(float(t), dt.timezone.utc).strftime(fmt)


def candles(ax, f, a, b, also=()):
    x = np.arange(a, b)
    up = f.c[a:b] >= f.o[a:b]
    col = np.where(up, UP, DOWN)
    ax.add_collection(LineCollection([[(i, f.l[i]), (i, f.h[i])] for i in x], colors=col, linewidths=1.0, zorder=3))
    lo, hi = np.minimum(f.o[a:b], f.c[a:b]), np.maximum(f.o[a:b], f.c[a:b])
    ax.bar(x, np.maximum(hi - lo, 0.004 * (f.h[a:b].max() - f.l[a:b].min())), bottom=lo, width=0.68, color=col, zorder=4)
    ax.set_xlim(a - 1, b + 9)
    y0, y1 = min(f.l[a:b].min(), *also, np.inf), max(f.h[a:b].max(), *also, -np.inf)
    ax.set_ylim(y0 - 0.24 * (y1 - y0), y1 + 0.24 * (y1 - y0))      # room for the notes
    t = np.arange(a + 4, b, 12)
    ax.set_xticks(t, [when(f.t[i]) for i in t], fontsize=7.5, color=SOFT)
    ax.tick_params(length=0, labelsize=7.5, labelcolor=SOFT)
    ax.yaxis.tick_right()
    ax.grid(axis="y", color=GRID, linewidth=0.6, zorder=0)
    ax.set_axisbelow(True)
    for s in ax.spines.values():
        s.set_visible(False)


def note(ax, i, y, text, up, size=8):
    """Small label with a pointer, above or below a bar."""
    h = ax.get_ylim()[1] - ax.get_ylim()[0]
    ax.annotate(text, (i, y), (i, y + (0.13 if up else -0.13) * h), ha="center", va="bottom" if up else "top",
                fontsize=size, color=INK, bbox=dict(facecolor="white", edgecolor="none", pad=1.2, alpha=0.85),
                arrowprops=dict(arrowstyle="-|>", color=INK, lw=0.9, shrinkA=0, shrinkB=2), zorder=8)


def trade(ax, f, k, side):
    """The measured trade: next open, 1 ATR each way, 24 bars."""
    e, a = f.o[k + 1], f.atr[k]
    end = min(k + 24.5, len(f) - 1)
    for y, name in ((e + side * a, "target 1 ATR"), (e, "entry"), (e - side * a, "stop 1 ATR")):
        ax.plot([k + 0.5, end], [y, y], color=SOFT, lw=1.5 if name != "entry" else 1.0, ls=(0, (6, 4)) if name != "entry" else "-", zorder=2)
        ax.text(end + 0.6, y, name, fontsize=7.5, color=INK, va="center")
    ax.axvspan(k + 0.5, end, color="#f4f4f4", zorder=0, lw=0)


def level_line(ax, a, k, y, text):
    ax.plot([a, k], [y, y], color=SOFT, lw=1.5, ls=(0, (6, 4)), zorder=5)
    ax.annotate(text, (a, y), (-9, 0), textcoords="offset points", fontsize=8, color=INK, va="center", ha="right", zorder=9,
                bbox=dict(facecolor="white", edgecolor="none", pad=1, alpha=0.8))


def panel(ax, f, st, name, ev, i):
    k, side, kc = int(ev.k[i]), int(ev.side[i]), int(ev.kc[i])
    word = "buy" if side > 0 else "sell"
    start = k - 30
    if name in ("ob_touch", "fvg_touch"):
        src = int(st["ob"][kc]) if name == "ob_touch" else kc - 2
        start = min(start, src - 6)
    elif name != "sweep_level":
        up = (side < 0) == (name == "sweep_swing")          # the level sits above for a sold sweep and a bullish break
        y = (st["hi"] if up else st["lo"])[k - 1]
        x = f.h if up else f.l
        q = max(j for j in range(k - 5) if x[j] == y)
        start = min(start, q - 8)
    start = max(start, 0)
    candles(ax, f, start, min(k + 25, len(f)), (f.o[k + 1] - f.atr[k], f.o[k + 1] + f.atr[k]))
    trade(ax, f, k, side)
    if name == "ob_touch" or name == "fvg_touch":
        ax.add_patch(Rectangle((src - 0.5, ev.bot[i]), k - src + 1, ev.top[i] - ev.bot[i], color=ZONE, alpha=0.22, lw=0, zorder=1))
        if name == "ob_touch":
            note(ax, src, f.l[src] if side > 0 else f.h[src], "block candle", side < 0)
            note(ax, kc, f.h[kc] if side > 0 else f.l[kc], "break: block known here", side > 0)
        else:
            note(ax, kc, f.h[kc] if side > 0 else f.l[kc], "third close: gap known", side > 0)
        note(ax, k, f.l[k] if side > 0 else f.h[k], f"first touch, {word}", side < 0)
    elif name == "sweep_level":
        for j, label in enumerate(LEVELS):
            v = f.levels[j, k]
            hit = f.h[k] > v + 0.15 * f.atr[k] and f.c[k] < v if j % 2 == 0 else f.l[k] < v - 0.15 * f.atr[k] and f.c[k] > v
            if hit and (j % 2 == 0) == (side < 0):
                a = k
                while a > start and f.levels[j, a - 1] == v:
                    a -= 1
                level_line(ax, max(a, start + 8), k, v, label)
        note(ax, k, f.h[k] if side < 0 else f.l[k], f"sweep, {word}", side < 0)
    else:
        level_line(ax, q, k, y, "swing high" if up else "swing low")
        ax.plot([q], [y], marker="o", ms=7, color=INK, mec="white", mew=1.6, zorder=7)
        ax.plot([q + 5], [y], marker="|", ms=9, color=INK, zorder=7)
        if k - q >= 13:
            ax.text(q + 5, y, "  known here", fontsize=7.5, color=INK, va="bottom" if up else "top", zorder=9)
        what = {"sweep_swing": "sweep", "bos": "BOS", "choch": "CHoCH"}[name]
        note(ax, k, f.h[k] if up else f.l[k], f"{what}, {word}", up)
    ax.set_title(f"{when(f.t[k], '%d %B %Y %H:%M')} UTC", loc="left", fontsize=9, color=INK, pad=4)


def filter_panel(ax, f, k):
    a, b = k - 60, min(k + 20, len(f))
    candles(ax, f, a, b)
    x = np.arange(a, b)
    for y in (f.sh, f.sl, f.mid):
        ax.step(np.r_[x, b], np.r_[y[a:b], y[b - 1]], where="post", color=SOFT, lw=1.2 if y is not f.mid else 1.5,
                ls="-" if y is not f.mid else (0, (6, 4)), zorder=2)
    lo, hi = ax.get_ylim()
    lo, hi = min(lo, f.sl[a:b].min()), max(hi, f.sh[a:b].max())
    ax.set_ylim(lo - 0.05 * (hi - lo), hi + 0.10 * (hi - lo))
    for y, s in ((f.sh[b - 1], "H4 swing high"), (f.mid[b - 1], "middle"), (f.sl[b - 1], "H4 swing low")):
        ax.text(b + 0.6, y, s, fontsize=7.5, color=INK, va="center")
    on = f.kill[a:b]
    for i in np.flatnonzero(on):
        ax.axvspan(a + i - 0.5, a + i + 0.5, color=ZONE, alpha=0.14, lw=0, zorder=0)
    trend = {1: "up", -1: "down", 0: "unknown"}[int(f.trend[k])]
    half = "premium: sells only" if f.c[k] > f.mid[k] else "discount: buys only"
    note(ax, k, f.h[k], f"H4 trend {trend}, {half}", True)
    ax.set_title(f"{when(f.t[k], '%d %B %Y %H:%M')} UTC, green bands = kill zones", loc="left", fontsize=9, color=INK, pad=4)


def sheet(f, name, out, seed=20261222, since=0.0):
    """`since`: first event time. The bars before it only warm the rules up."""
    st = sp.structure(f.o, f.h, f.l, f.c, f.atr, sp.PARAMS["n"], sp.PARAMS["sweep_atr"], sp.PARAMS["ob_back"])
    rng = np.random.default_rng(seed)
    fig, axes = plt.subplots(3, 1, figsize=(11, 11.4), dpi=170)
    if name == "filters":
        pick = np.sort(rng.choice(np.flatnonzero(np.isfinite(f.mid) & (np.arange(len(f)) > 300) & (np.arange(len(f)) < len(f) - 40) & (f.t >= since)), 3, replace=False))
        for ax, k in zip(axes, pick):
            filter_panel(ax, f, int(k))
    else:
        ev = sp.events(f)[name]
        ok = np.flatnonzero((ev.k > 300) & (ev.k < len(f) - 40) & (f.t[ev.k] >= since) & np.isfinite(f.atr[ev.k]) & (ev.k - np.maximum(ev.kc, ev.k - 45) <= 45))
        for ax, i in zip(axes, np.sort(rng.choice(ok, 3, replace=False))):
            panel(ax, f, st, name, ev, int(i))
    title, rule = TITLES[name]
    fig.text(0.02, 0.985, title, fontsize=14, color=INK, va="top", weight="bold")
    fig.text(0.02, 0.962, rule, fontsize=9.5, color=SOFT, va="top")
    keys = [Patch(color=UP, label="up candle"), Patch(color=DOWN, label="down candle")]
    if name in ("ob_touch", "fvg_touch"):
        keys.append(Patch(facecolor=ZONE, alpha=0.3, label="zone"))
    if name not in ("ob_touch", "fvg_touch", "filters"):
        keys.append(Line2D([], [], color=SOFT, lw=1.5, ls=(0, (6, 4)), label="level"))
    fig.legend(handles=keys, loc="upper right", bbox_to_anchor=(0.985, 0.99), ncol=4, frameon=False, fontsize=8.5, labelcolor=INK)
    tick = "" if name in ("sweep_level", "ob_touch", "fvg_touch", "filters") else " The small upright mark is where the swing became known (5 closes later)."
    fig.text(0.02, 0.008, "Gold, M15 candles, Dukascopy bid prices. Examples drawn at random (fixed seed), not by result." + tick, fontsize=8, color=SOFT)
    fig.subplots_adjust(left=0.03, right=0.94, top=0.915, bottom=0.05, hspace=0.27)
    path = Path(out) / f"{name}.png"
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


if __name__ == "__main__":
    from gauntlet.market import load
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "examples"
    out.mkdir(exist_ok=True)
    fr = sp.frame(load("XAUUSD").between("2018-12-01", "2020-01-01"), 15)
    for key in TITLES:
        print(sheet(fr, key, out, since=dt.datetime(2019, 1, 1, tzinfo=dt.timezone.utc).timestamp()))
