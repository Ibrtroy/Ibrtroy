"""Pictures of F1 for checking by eye: the balance against random entries, every comparison on one
scale, and six real trades with the whole structure drawn on them.

Usage: python runs/smc_full/charts.py [all | balance | compare | trades]
The six trades are drawn by numpy default_rng(2026).choice, as registered, never by their result. They
came out as six losses, so two winners are added; those are drawn among the winners and labelled so.
"""
import json
import sys

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402

import run_full as rf
from run_full import HERE, ROOT, se, sf

sys.path.insert(0, str(ROOT / "runs" / "smc_parts"))
from examples import DOWN, GRID, INK, SOFT, UP, ZONE, candles, note, when  # noqa: E402
from gauntlet.smc import _daily_levels, ny_clock  # noqa: E402
from gauntlet.smc_gates import _year  # noqa: E402
from gauntlet.smc_parts import atr_sma  # noqa: E402

DASH = (0, (6, 4))
F1 = json.loads((HERE / "F1.json").read_text())


def load():
    _, doc = rf.registered()
    z = rf.gold()
    rows, _, ex = se.run_event(F1["spec"], z.z1, doc["account"])
    assert len(rows) == F1["n"]
    return z, doc["account"], rows, ex


def bare(ax):
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0, labelsize=9, labelcolor=SOFT)
    ax.set_axisbelow(True)


# ------------------------------------------------------------------ balance

def random_paths(z, acct, rows, ex, runs=400, spec=F1["spec"]):
    """Cumulative R by calendar day of random entries on the side of the strategy: same hours, stops and targets."""
    m, rng = z.z1, np.random.default_rng(5)
    ex = dict(ex, dist=np.abs(rows[:, 8] - ex["sl"]))
    tab = se.entry_table(spec, m)
    prof, hour = se.profile(spec, rows, ex, tab), tab["hour"]
    pool = [np.flatnonzero((tab["trend"] != 0) & (hour == x)) for x in range(24)]
    day = (m.t // 86400).astype(np.int64)
    out = np.zeros((runs, day[-1] - day[0] + 1))
    for p in range(runs):
        k = rng.integers(0, len(rows), len(rows))
        bar = np.array([pool[a][int(b * len(pool[a]))] for a, b in zip(hour[prof["bar"][k]], rng.random(len(rows)))])
        r = se.random_trades(m, tab, bar, tab["trend"][bar].astype(np.int64), prof["dist"][k], prof["rr"][k], se.horizon(spec), acct["slip"])
        np.add.at(out[p], day[tab["j"][bar]] - day[0], r)
    return np.arange(day[0], day[-1] + 1).astype("datetime64[D]"), out.cumsum(1)


def balance(z, acct, rows, ex):
    m, r = z.z1, ex["r"]
    days, paths = random_paths(z, acct, rows, ex)
    lo, mid, hi = np.percentile(paths, [5, 50, 95], axis=0)
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(11, 8.2), dpi=170, gridspec_kw={"height_ratios": [2.6, 1]})
    ax.fill_between(days, lo, hi, color="#e9e9e9", lw=0, zorder=1)
    ax.plot(days, mid, color=SOFT, lw=1.2, zorder=2)
    t = m.t[rows[:, 1].astype(int)].astype("datetime64[s]")
    ax.step(np.r_[days[0], t, days[-1]], np.r_[0, np.cumsum(r), r.sum()], where="post", color=UP, lw=2, zorder=3)
    end = days[-1] + np.timedelta64(40, "D")
    ax.text(end, r.sum(), f"F1: {r.sum():+.1f}R", color=INK, fontsize=10, va="center", weight="bold")
    ax.text(end, mid[-1] - 1.5, "random entries,\nmiddle one", color=SOFT, fontsize=9, va="top")
    ax.text(days[250], hi[250:900].max() + 5, "grey: 90% of the random entries\n(H4 side, same hours, stops and targets)", color=SOFT, fontsize=9, va="bottom")
    ax.axhline(0, color=INK, lw=0.8, zorder=2)
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.set_ylabel("sum of results in R (1R = 1% of the starting balance)", fontsize=9, color=SOFT)
    year = np.array([_year(x) for x in m.t[rows[:, 0].astype(int)]])
    ys = np.arange(2010, 2020)
    s = np.array([r[year == y].sum() for y in ys])
    bx.bar(ys, s, width=0.55, color=np.where(s > 0, UP, DOWN), zorder=3)
    for y, v in zip(ys, s):
        bx.text(y, v + (0.8 if v > 0 else -0.8), f"{v:+.1f}", ha="center", va="bottom" if v > 0 else "top", fontsize=9, color=INK)
    bx.axhline(0, color=INK, lw=0.8, zorder=4)
    bx.set_xticks(ys, [f"{y}\n{(year == y).sum()} trades" for y in ys])
    bx.set_ylim(s.min() - 5, s.max() + 5)
    bx.set_yticks([])
    for a in (ax, bx):
        bare(a)
    ax.set_xlim(days[0], days[-1] + np.timedelta64(560, "D"))
    ax.set_xticks([np.datetime64(f"{y}-01-01") for y in range(2010, 2021)], range(2010, 2021))
    fig.text(0.02, 0.975, "The complete SMC structure made money on gold, but no more than luck can give", fontsize=14, color=INK, va="top", weight="bold")
    fig.text(0.02, 0.942, f"{len(r)} trades, 2010-2019, after spread and slippage: profit factor {F1['pf']:.2f}, {F1['avg_r']:+.2f}R per trade", fontsize=10, color=SOFT, va="top")
    fig.text(0.02, 0.012, "Dukascopy one-minute prices, stress windows left out. Lower part: result of each year in R.", fontsize=8, color=SOFT)
    fig.subplots_adjust(left=0.065, right=0.985, top=0.9, bottom=0.095, hspace=0.16)
    fig.savefig(HERE / "balance.png", facecolor="white")
    plt.close(fig)


# ------------------------------------------------------------------ comparisons

def compare():
    parts, mk = json.loads((HERE / "parts.json").read_text()), json.loads((HERE / "markets.json").read_text())
    names = {"h4_side": "without the H4 side", "liquidity": "without the liquidity", "confirm": "without the M5 confirmation",
             "discount": "without the 50% rule", "ob": "without the order block", "fvg": "without the gap"}
    label = {"F1 USATECHIDXUSD": "Nasdaq 100, 2016-2019", "F1 USA500IDXUSD": "S&P 500, 2016-2019", "F1 BTCUSD": "Bitcoin, 2018-2019"}
    a = [("all eleven rules (F1)", parts["F1"], True)] + [(names[k], parts["without"][k], False) for k in names]
    b = [("gold, 2010-2019", F1["without_costs"], True)] + [(v, mk[k]["without_costs"], False) for k, v in label.items()]
    fig, axes = plt.subplots(2, 1, figsize=(11, 8), dpi=170, sharex=True, gridspec_kw={"height_ratios": [7, 4]})
    for ax, items, head in zip(axes, (a, b), ("Gold 2010-2019 after costs: the whole structure, then with one part removed",
                                              "Before costs: the same eleven rules on four markets")):
        for y, (name, v, main) in enumerate(items):
            w = 1.96 * v["se"]
            ax.plot([v["mean_r"] - w, v["mean_r"] + w], [y, y], color=UP if main else SOFT, lw=2, solid_capstyle="round", zorder=3)
            ax.plot(v["mean_r"], y, "o", ms=9, color=UP if main else SOFT, mec="white", mew=1.6, zorder=4)
            ax.text(-1.18, y, name, fontsize=10, color=INK, va="center", weight="bold" if main else "normal")
            ax.text(0.7, y, f"{v['mean_r']:+.2f}R     {v['n']} trades     PF {v['pf']:.2f}", fontsize=9.5, color=INK, va="center")
        ax.axvline(0, color=INK, lw=0.9, zorder=2)
        ax.set_ylim(len(items) - 0.4, -0.6)
        ax.set_xlim(-1.2, 1.2)
        ax.set_yticks([])
        ax.set_xticks(np.arange(-0.75, 0.51, 0.25), ["-0.75R", "-0.5R", "-0.25R", "0", "+0.25R", "+0.5R"])
        ax.grid(axis="x", color=GRID, lw=0.6)
        bare(ax)
        ax.tick_params(labelbottom=True)
        ax.set_title(head, loc="left", fontsize=10.5, color=INK, pad=6, weight="bold")
    fig.text(0.02, 0.978, "On gold the whole structure is positive, but every line still crosses zero", fontsize=14, color=INK, va="top", weight="bold")
    fig.text(0.02, 0.945, "Dot = average result per trade. Line = 95% range: when it crosses zero, luck alone can explain the result.", fontsize=10, color=SOFT, va="top")
    fig.subplots_adjust(left=0.02, right=0.985, top=0.875, bottom=0.05, hspace=0.27)
    fig.savefig(HERE / "compare.png", facecolor="white")
    plt.close(fig)


# ------------------------------------------------------------------ six trades

def hline(ax, a, b, y, text, dash=True):
    """A level with its name in the empty margin on the right."""
    ax.plot([a, b], [y, y], color=SOFT, lw=1.4, ls=DASH if dash else "-", zorder=5)
    ax.annotate(text, (b, y), (4, 0), textcoords="offset points", fontsize=8, color=INK, va="center", ha="left", zorder=9)


def swing(ax, q, k, y, text, up):
    """The broken swing. Nothing traded beyond it until the break, so its name fits there."""
    ax.plot([q, k], [y, y], color=INK, lw=1.2, zorder=6)
    ax.annotate(text, (q, y), (0, 4 if up else -4), textcoords="offset points", fontsize=8, color=INK, ha="left",
                va="bottom" if up else "top", zorder=9, bbox=dict(facecolor="white", edgecolor="none", pad=0.5, alpha=0.8))


def margins(ax, a, b):
    ax.set_xlim(a - 1, b + 0.13 * (b - a))


def frame_ticks(ax, f, a, b):
    t = np.arange(a + 3, b, max(6, (b - a) // 9))
    ax.set_xticks(t, [when(f.t[i]) for i in t], fontsize=7.5, color=SOFT)


def draw(z, rows, ex, x, path, how="Six trades drawn at random, not by result."):
    m, spec, d = z.z1, F1["spec"], {k: v[x] for k, v in ex["detail"].items()}
    i, out, s = int(rows[x, 0]), int(rows[x, 1]), int(rows[x, 2])
    off, piece = next((a, p) for a, p in se.pieces(m) if a <= i < a + len(p))
    raw = z.base.gold
    f = raw.o[np.searchsorted(raw.t, m.t[i])] / m.o[i]                        # back to the prices of the day
    real = lambda b: b._replace(o=b.o * f, h=b.h * f, l=b.l * f, c=b.c * f)
    tf, b5, bz = int(d["tf"]), sf.bars(piece, 5), sf.bars(piece, int(d["tf"]))
    at = lambda b, t: int(np.searchsorted(b.t, t, side="right") - 1)
    limit, sl, tp, r = rows[x, 8] * f, ex["sl"][x] * f, ex["tp"][x] * f, ex["r"][x]
    buy, up, name = s > 0, s > 0, sf.TARGETS[int(d["target_kind"])]
    zone, leg = "order block" if d["zone_kind"] == sf.BLOCK else "gap", "BOS" if d["name"] == sf.BOS else "CHoCH"
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(11, 11.6), dpi=170, gridspec_kw={"height_ratios": [1, 1.25]})

    # upper chart: the leg on its own timeframe
    st = sf.structure(bz.h, bz.l, bz.c, spec["params"]["n"])
    k, c0 = at(bz, d["leg_break"]), at(bz, d["leg_start"])
    q = int(st["hi_i" if buy else "lo_i"][k - 1])
    g = real(bz)
    ke, kx = at(bz, m.t[i]), at(bz, m.t[out])
    a, b = max(0, min(q, c0) - 8), min(len(bz.t), max(ke + 6, min(kx + 4, ke + 30)))
    top, bot = d["zone_top"] * f, d["zone_bot"] * f
    lo, hi = d["leg_low"] * f, d["leg_high"] * f
    candles(ax, g, a, b, (lo, hi, sl))
    src = c0
    if zone == "gap":
        src = next(j for j in range(c0, k + 1) if np.isclose(bz.l[j + 1] if buy else bz.l[j - 1], d["zone_top"]) and np.isclose(bz.h[j - 1] if buy else bz.h[j + 1], d["zone_bot"]))
    ax.add_patch(Rectangle((src - 0.5, bot), ke - src + 1, top - bot, color=ZONE, alpha=0.25, lw=0, zorder=1))
    margins(ax, a, b)
    swing(ax, q, k, (g.h if buy else g.l)[q], "swing high" if buy else "swing low", up)
    hline(ax, c0, b, (lo + hi) / 2, "half of the leg")
    note(ax, k, g.h[k] if up else g.l[k], f"{leg}: close beyond the swing", up)
    note(ax, src, g.l[src] if up else g.h[src], zone, not up)
    note(ax, ke, g.l[ke] if up else g.h[ke], "entry", not up)
    frame_ticks(ax, g, a, b)
    ax.set_title(f"{'H4' if tf == 240 else 'H1'}: the leg and its zone", loc="left", fontsize=10.5, color=INK, pad=5, weight="bold")

    # lower chart: M5 from the pullback to the exit
    h5 = real(b5)
    jt, jl, jb, jg, jo = (at(b5, d[n]) for n in ("touch", "low_bar", "break", "gap", "order"))
    je, jx = at(b5, m.t[i]), at(b5, m.t[out])
    s5 = sf.structure(b5.h, b5.l, b5.c, spec["params"]["n5"])
    q5 = int(s5["hi_i" if buy else "lo_i"][jb - 1])
    nymin, nyday, _ = ny_clock(piece.t)
    named = _daily_levels(piece, nymin, nyday)[:, b5.first]
    side = named[[1, 3, 5]] if buy else named[[0, 2, 4]]
    sw = sf.mirror(s5) if buy else s5
    hit, live = sf.pools(-b5.l if buy else b5.h, -side if buy else side, sw["hi_i"], sw["hi"], sw["hi_prev"],
                         atr_sma(b5.h, b5.l, b5.c, 14), float(spec["params"]["tol"]))
    end = min(jx + 10, je + 170, len(b5.t))
    last = "low" if buy else "high"
    words = (f"Asia {last}", f"yesterday's {last}", f"London {last}", f"equal {last}s")
    taken = {n: max(t for t in range(jb + 1) if hit[t] >> n & 1) for n in range(4) if int(d["taken"]) >> n & 1}
    a = min(q5, jt, *(j for j in taken.values() if j > jt - 150))
    a, b = max(0, a - int(0.11 * (end - a)) - 5), end
    candles(bx, h5, a, b, (sl, tp, limit))
    margins(bx, a, b)
    price = {n: abs(live[3, j - 1] if n == 3 else side[n, j]) * f for n, j in taken.items() if j >= a}
    row, at_y = 0.024 * np.ptp(bx.get_ylim()), -np.inf
    for n in sorted(price, key=price.get):
        j, v = taken[n], price[n]
        at_y = max(v, at_y + row)                                    # names of close levels stand one above the other
        bx.plot([j - 0.035 * (b - a), j], [v, v], color=SOFT, lw=1.4, ls="-", zorder=5)
        bx.plot(j, v, "x", ms=7, mew=1.8, color=INK, zorder=8)
        bx.annotate(words[n], (j - 0.035 * (b - a), at_y), (-3, 0), textcoords="offset points", fontsize=8, color=INK, ha="right", va="center",
                    zorder=9, bbox=dict(facecolor="white", edgecolor="none", pad=0.5, alpha=0.8))
    early = [words[n] for n, j in taken.items() if j < a]
    if early:
        bx.text(0.0, 0.985, "taken before this window: " + ", ".join(early), transform=bx.transAxes, fontsize=8, color=INK, va="top")
    y = (h5.h if buy else h5.l)[q5]
    bx.plot([q5, jb], [y, y], color=INK, lw=1.2, zorder=6)
    note(bx, jb, h5.h[jb] if up else h5.l[jb], "M5 break", up)
    note(bx, jt, h5.l[jt] if up else h5.h[jt], "zone touched", not up)
    ga, gb = ((h5.h[jg - 1], h5.l[jg + 1]) if buy else (h5.h[jg + 1], h5.l[jg - 1]))
    bx.add_patch(Rectangle((jg - 0.5, ga), je - jg + 1, gb - ga, color=ZONE, alpha=0.45, lw=0, zorder=2))
    stop = min(jx, b - 1)
    bx.axvspan(je - 0.5, stop + 0.5, color="#f4f4f4", lw=0, zorder=0)
    goal = {"leg": "end of the leg", "yesterday": "yesterday's", "asia": "Asia", "london": "London", "equal": "equal"}[name]
    goal += "" if name == "leg" else (" high" if buy else " low") + ("s" if name == "equal" else "")
    for v, text, dash in ((tp, f"target {abs(tp - limit) / abs(limit - sl):.1f}R\n{goal}", True),
                          (limit, "entry", False), (sl, "stop", True)):
        hline(bx, jo + 1, b, v, text, dash)
    bx.plot(je, limit, "o", ms=8, color=INK, mec="white", mew=1.5, zorder=9)
    if jx < b:
        bx.plot(jx, limit + s * r * abs(limit - sl), "s", ms=8, color=INK, mec="white", mew=1.5, zorder=9)
    frame_ticks(bx, h5, a, b)
    word = {1: "target", 2: "stop", 3: "time limit"}[int(rows[x, 7])]
    late = "" if jx < b else f", closed later: {when(m.t[out])}"
    ny = int(ny_clock(np.array([b5.t[jo] + 300.0]))[0][0])
    bx.set_title(f"M5: liquidity, break, limit order at the gap (order {ny // 60:02d}:{ny % 60:02d} New York{late})", loc="left", fontsize=10.5, color=INK, pad=5, weight="bold")
    fig.text(0.02, 0.984, f"Trade {x + 1} of {len(rows)}: {'buy' if buy else 'sell'}, {when(m.t[i], '%d %B %Y')}, {r:+.2f}R ({word})", fontsize=14, color=INK, va="top", weight="bold")
    fig.legend(handles=[Patch(color=UP, label="up candle"), Patch(color=DOWN, label="down candle"), Patch(facecolor=ZONE, alpha=0.4, label="zone / M5 gap")],
               loc="upper right", bbox_to_anchor=(0.985, 0.99), ncol=3, frameon=False, fontsize=8.5, labelcolor=INK)
    fig.text(0.02, 0.008, "Gold, Dukascopy bid prices, UTC. Dot = filled, square = closed, x = liquidity taken, grey = trade open. " + how, fontsize=8, color=SOFT)
    fig.subplots_adjust(left=0.035, right=0.945, top=0.93, bottom=0.045, hspace=0.16)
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
            draw(z, rows, ex, int(x), HERE / "examples" / f"trade_{x + 1:03d}.png")
            print("trade", x + 1)
        won = np.flatnonzero(ex["r"] > 0)                            # the six were all losses, so two winners are added and say so
        for x in np.sort(np.random.default_rng(2026).choice(won, 2, replace=False)):
            draw(z, rows, ex, int(x), HERE / "examples" / f"winner_{x + 1:03d}.png", "Drawn at random among the winners only.")
            print("winner", x + 1)


if __name__ == "__main__":
    main(*sys.argv[1:2])
