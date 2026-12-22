"""Does an SMC concept add anything beyond a look-alike? Placebo-controlled test of each part.

Every event is traded the same way: enter at the next bar's open, stop 1 ATR, target 1 ATR,
close after 24 bars, walked on the M1 path with the real spread and slippage (stop first on a tie).
- Candle events (sweeps, BOS, CHoCH) are compared with the 20 most similar candles (range,
  close location, body, in ATR) of the same year and New York hour that are not such events.
- Zone events (order block, FVG) are compared with zones of the same height and distance drawn
  from 20 random bars of the same year and hour, with nothing behind them.
- Filters are judged on the pooled events: excess over the placebo when the filter agrees minus
  the excess when it does not.
One-sided p-values come from a bootstrap of whole weeks, corrected with Holm over the 18 tests.
Pass = corrected p < 0.05 and a positive mean after costs. Frozen in specs/smc_parts_v1.json.
"""
from __future__ import annotations

import numpy as np
from numba import njit

from .market import Market
from .orb import _one
from .smc import ny_clock
from .smc_parts import (FILTERS, PARAMS, TRIGGERS, Events, Frame, _structure, atr_sma, events, filter_flags,
                        frame, zones)

HOLD = 24
N_PLACEBO = 20
MIN_PLACEBO = 5
DRAWS = 10_000
SEED = 20261222


# ------------------------------------------------------------------ the measured trade

@njit(cache=True)
def _outcomes(o, h, l, c, spr, scale, first, atr, slip, target, hold):
    K = len(atr)
    out = np.full((2, K), np.nan)
    r = np.zeros(13)
    for k in range(K - 1 - hold):
        a = atr[k]
        if not a > 0:
            continue
        j = first[k + 1]
        end = first[k + 1 + hold]
        s = slip * scale[j]
        _one(o, h, l, c, spr, 1, j, o[j] + spr[j] + s, o[j] + spr[j] + s - a, target, s, end, False, r)
        out[0, k] = r[8]
        _one(o, h, l, c, spr, -1, j, o[j] - s, o[j] - s + a, target, s, end, False, r)
        out[1, k] = r[8]
    return out


def outcomes(f: Frame, scale, slip, target=1.0, hold=HOLD):
    """Net R of a trade taken after each bar: row 0 long, row 1 short. `scale` (per M1 bar)
    expresses today's dollar costs in that era's prices."""
    m = f.m
    return _outcomes(m.o, m.h, m.l, m.c, m.spr * scale, scale, f.first, f.atr, float(slip), float(target), hold)


@njit(cache=True)
def _exits(o, h, l, c, spr, scale, first, atr, slip, target, hold, k, side):
    out = np.empty(len(k), np.int64)
    r = np.zeros(13)
    for x in range(len(k)):
        j, d, s = first[k[x] + 1], side[x], slip * scale[first[k[x] + 1]]
        price = o[j] + spr[j] + s if d > 0 else o[j] - s
        _one(o, h, l, c, spr, d, j, price, price - d * atr[k[x]], target, s, first[k[x] + 1 + hold], False, r)
        out[x] = int(r[3])
    return out


def exit_minutes(f: Frame, scale, slip, k, side, target=1.0, hold=HOLD):
    """M1 bar in which the trade of each event ends (the same walk as `outcomes`)."""
    m = f.m
    return _exits(m.o, m.h, m.l, m.c, m.spr * scale, scale, f.first, f.atr, float(slip), float(target), hold, k, side)


def nights(t_in, t_out):
    """New York closes (17:00, when brokers charge swap) between entry and exit. Calendar nights:
    a weekend counts three, as the triple charge on Wednesday does over a week."""
    day = lambda t: (lambda c: c[1] + (c[0] >= 1020))(ny_clock(t))
    return day(np.asarray(t_out, float)) - day(np.asarray(t_in, float))


def usable(f: Frame, start, stop, gaps, hold=HOLD):
    """Bars whose whole trade lies inside [start, stop) and outside every excluded window."""
    K = len(f)
    ok = np.zeros(K, bool)
    n = max(K - 1 - hold, 0)
    entry, exit_ = f.t[1:n + 1], f.t[1 + hold:n + 1 + hold]
    good = np.isfinite(f.atr[:n]) & (entry >= start) & (exit_ < stop)
    for a, b in gaps:
        good &= ~((entry < b) & (exit_ >= a))
    ok[:n] = good
    return ok


# ------------------------------------------------------------------ matching

def years(t):
    return t.astype(np.int64).astype("datetime64[s]").astype("datetime64[Y]").astype(np.int64) + 1970


def cells(f: Frame):
    """Year and New York hour of the moment the bar closes."""
    return years(f.t + 60.0 * f.tf) * 24 + f.nymin // 60


def shape(f: Frame, ok):
    """Range, close location and body in ATR units, each divided by its spread over usable bars.
    The three numbers fix the whole candle, wicks included."""
    rng = f.h - f.l
    atr = np.where(np.isfinite(f.atr) & (f.atr > 0), f.atr, 1.0)
    loc = np.divide(2 * f.c - f.h - f.l, rng, out=np.zeros(len(f)), where=rng > 0)
    X = np.column_stack([rng / atr, loc, (f.c - f.o) / atr])
    return X / np.maximum(X[ok].std(0), 1e-12)


def _pools(cell, keep):
    """Usable bars grouped by cell: (sorted cell ids, starts, bars)."""
    bars = np.flatnonzero(keep)
    bars = bars[np.argsort(cell[bars], kind="stable")]
    ids, start = np.unique(cell[bars], return_index=True)
    return ids, np.r_[start, len(bars)], bars


@njit(cache=True)
def _nearest(k, cell_ix, start, bars, X, hold, q):
    out = np.full((len(k), q), -1, np.int64)
    best = np.empty(q)
    for i in range(len(k)):
        if cell_ix[i] < 0:
            continue
        best[:] = np.inf
        for z in range(start[cell_ix[i]], start[cell_ix[i] + 1]):
            b = bars[z]
            if abs(b - k[i]) <= hold:
                continue
            d = 0.0
            for x in range(X.shape[1]):
                d += (X[b, x] - X[k[i], x]) ** 2
            if d < best[q - 1]:
                p = q - 1
                while p > 0 and best[p - 1] > d:
                    best[p] = best[p - 1]
                    out[i, p] = out[i, p - 1]
                    p -= 1
                best[p] = d
                out[i, p] = b
    return out


def _cell_index(ids, c):
    ix = np.searchsorted(ids, c)
    ix = np.minimum(ix, len(ids) - 1)
    return np.where(ids[ix] == c, ix, -1)


def match_candles(f: Frame, ok, k, side, hold=HOLD, q=N_PLACEBO):
    """The q most similar non-event candles of each event's year and hour (-1 where missing).
    The side needs no treatment: event and placebo are traded in the same direction."""
    cell = cells(f)
    keep = ok.copy()
    keep[k] = False
    ids, start, bars = _pools(cell, keep)
    return _nearest(k, _cell_index(ids, cell[k]), start, bars, shape(f, ok), hold, q)


@njit(cache=True)
def _zone_twins(h, l, c, atr, ok, k, side, kc, top, bot, cell_ix, start, bars, hold, q, tries, seed, max_age):
    np.random.seed(seed)
    n, K = len(k), len(c)
    out_c = np.full((n, q), -1, np.int64)
    out_t = np.full((n, q), -1, np.int64)
    for i in range(n):
        if cell_ix[i] < 0:
            continue
        pool = bars[start[cell_ix[i]]:start[cell_ix[i] + 1]].copy()
        s = side[i]
        height = (top[i] - bot[i]) / atr[kc[i]]
        dist = (c[kc[i]] - top[i] if s > 0 else bot[i] - c[kc[i]]) / atr[kc[i]]
        got = 0
        for z in range(min(tries, len(pool))):
            x = np.random.randint(z, len(pool))
            b = pool[x]
            pool[x] = pool[z]
            if s > 0:
                hi = c[b] - dist * atr[b]
                lo = hi - height * atr[b]
            else:
                lo = c[b] + dist * atr[b]
                hi = lo + height * atr[b]
            t = -1
            for j in range(b + 1, min(K, b + max_age + 1)):
                if s > 0:
                    if l[j] <= hi:
                        if c[j] >= lo:
                            t = j
                        break
                elif h[j] >= lo:
                    if c[j] <= hi:
                        t = j
                    break
            if t < 0 or not ok[t] or abs(t - k[i]) <= hold:
                continue
            out_c[i, got] = b
            out_t[i, got] = t
            got += 1
            if got == q:
                break
    return out_c, out_t


def match_zones(f: Frame, ok, e: Events, made, hold=HOLD, q=N_PLACEBO, seed=SEED, max_age=PARAMS["max_age"]):
    """Zones of the same height and distance (in ATR) at random bars of the creation bar's year
    and hour, none of which created such a zone. Returns creation bars and first-touch bars."""
    cell = cells(f)
    keep = ok.copy()
    keep[made] = False
    ids, start, bars = _pools(cell, keep)
    return _zone_twins(f.h, f.l, f.c, f.atr, ok, e.k, e.side, e.kc, e.top, e.bot, _cell_index(ids, cell[e.kc]),
                       start, bars, hold, q, 6 * q, seed, max_age)


# ------------------------------------------------------------------ statistics

def holm(p: dict) -> dict:
    out, top = {}, 0.0
    for i, k in enumerate(sorted(p, key=p.get)):
        top = max(top, min(1.0, (len(p) - i) * p[k]))
        out[k] = top
    return out


def week_boot(v, flag, week, draws=DRAWS, seed=SEED):
    """Bootstrap of whole weeks. If every flag is 1: means of v. Otherwise the mean of v where
    flag = 1 minus the mean where flag = 0."""
    _, w = np.unique(week, return_inverse=True)
    W = w.max() + 1
    s1, n1 = np.bincount(w, v * flag, W), np.bincount(w, flag, W)
    s0, n0 = np.bincount(w, v * (1 - flag), W), np.bincount(w, 1 - flag, W)
    rng = np.random.default_rng(seed)
    out = np.empty(draws)
    for a in range(0, draws, 1000):
        b = min(1000, draws - a)
        C = rng.multinomial(W, np.full(W, 1.0 / W), size=b).astype(float)
        x = (C @ s1) / np.maximum(C @ n1, 1)
        if n0.sum():
            x -= (C @ s0) / np.maximum(C @ n0, 1)
        out[a:a + b] = x
    return out


def _summary(v, flag, week, net, draws, seed):
    b = week_boot(v, flag, week, draws, seed)
    on = flag == 1
    est = float(v[on].mean() - (v[~on].mean() if (~on).any() else 0.0))
    return {"n": int(on.sum()), "mean_net": float(net[on].mean()), "diff": est,
            "ci95": [float(np.quantile(b, 0.025)), float(np.quantile(b, 0.975))],
            "p": float(((b <= 0).sum() + 1) / (draws + 1)), "z": est / max(float(b.std()), 1e-12)}


# ------------------------------------------------------------------ the study

def measure(f: Frame, ok, scale, slip, seed=SEED, p=PARAMS, hold=HOLD, q=N_PLACEBO) -> dict:
    """Per trigger: one row per event with its own net R, its placebos' mean and the week."""
    R1, R2 = outcomes(f, scale, slip, 1.0, hold), outcomes(f, scale, slip, 2.0, hold)
    week = ((f.t // 86400).astype(np.int64) + 3) // 7
    yr = years(f.t)
    out = {}
    for name, e in events(f, p).items():
        zone = name.endswith("touch")
        sel = ok[e.k] & (ok[np.maximum(e.kc, 0)] if zone else True)
        e = Events(*(getattr(e, x)[sel] for x in ("k", "side", "kc", "top", "bot")))
        if zone:
            _, twin = match_zones(f, ok, e, zones(f, name, p)["kc"], hold, q, seed, p["max_age"])
        else:
            twin = match_candles(f, ok, e.k, e.side, hold, q)
        row = np.where(e.side > 0, 0, 1)
        have = twin >= 0
        enough = have.sum(1) >= min(MIN_PLACEBO, q)
        r = {}
        for tag, R in (("", R1), ("2r", R2)):
            tw = np.where(have, R[row[:, None], np.maximum(twin, 0)], 0.0)
            r["net" + tag] = R[row, e.k][enough]
            r["placebo" + tag] = (tw.sum(1) / np.maximum(have.sum(1), 1))[enough]
        k, side = e.k[enough], e.side[enough]
        j = f.first[k + 1]
        out[name] = dict(k=k, side=side, week=week[k + 1], year=yr[k + 1], dropped=int((~enough).sum()),
                         nights=nights(f.m.t[j], f.m.t[exit_minutes(f, scale, slip, k, side, 1.0, hold)]),
                         net_usd=r["net"] * f.atr[k] / scale[j], **r)
    return out


def study(m: Market, start=None, stop=None, gaps=(), scale=None, slip=0.05, tfs=(15, 60), draws=DRAWS,
          seed=SEED, p=PARAMS, filters=FILTERS, prior=None, server=False) -> dict:
    """Every trigger and filter on each timeframe of one market. Keys look like 'bos@M15' and
    'trend@H1'. `prior` holds the p-values of tests already spent on the same question: they stay
    in the Holm correction. nights and *_usd describe the holding cost, swap is in no result."""
    scale = np.ones(len(m)) if scale is None else scale
    res = {}
    for tf in tfs:
        f = frame(m, tf, server=server)
        ok = usable(f, m.t[0] if start is None else start, m.t[-1] + 1 if stop is None else stop, gaps)
        ok &= np.isfinite(f.mid) & (f.trend != 0)                 # warm-up: the H4 filters must be known
        tag = f"@H{tf // 60}" if tf % 60 == 0 else f"@M{tf}"
        rows = measure(f, ok, scale, slip, seed, p)
        pool = []
        for name in TRIGGERS:
            r = rows[name]
            d = r["net"] - r["placebo"]
            s = _summary(d, np.ones(len(d)), r["week"], r["net"], draws, seed)
            s.update(mean_placebo=float(r["placebo"].mean()), win=float((r["net"] > 0).mean()),
                     mean_net_2r=float(r["net2r"].mean()), diff_2r=float((r["net2r"] - r["placebo2r"]).mean()),
                     long_share=float((r["side"] > 0).mean()), dropped=r["dropped"],
                     nights=float(r["nights"].mean()), mean_net_usd=float(r["net_usd"].mean()),
                     swap_to_zero_usd=(float(r["net_usd"].sum() / max(r["nights"].sum(), 1))
                                       if r["net_usd"].sum() > 0 else None),
                     by_year={int(y): [int((r["year"] == y).sum()), round(float(d[r["year"] == y].mean()), 4)]
                              for y in np.unique(r["year"])})
            res[name + tag] = s
            pool.append((r["k"], r["side"], d, r["net"], r["week"]))
        k, side, d, net, week = (np.concatenate(x) for x in zip(*pool))
        flags = filter_flags(f, k, side)
        for name in filters:
            flag = flags[name]
            known = np.isfinite(flag)
            s = _summary(d[known], flag[known], week[known], net[known], draws, seed)
            on = known & (flag == 1)
            s.update(share=float(on.sum() / known.sum()), excess_on=float(d[on].mean()),
                     excess_off=float(d[known & (flag == 0)].mean()))
            res[name + tag] = s
    adj = holm({**{("prior", k): v for k, v in (prior or {}).items()}, **{k: v["p"] for k, v in res.items()}})
    for k, v in res.items():
        v["p_holm"] = adj[k]
        v["passed"] = bool(adj[k] < 0.05 and v["mean_net"] > 0)
    return res


# ------------------------------------------------------------------ the test of the test

@njit(cache=True)
def _walk(nbars, minute, sigma, base, push, push_bars, seed, window):
    np.random.seed(seed)
    n = nbars * 15
    o, h, l, c = np.empty(n), np.empty(n), np.empty(n), np.empty(n)
    O, H, L, C = np.empty(nbars), np.empty(nbars), np.empty(nbars), np.empty(nbars)
    x = base
    drift, left = 0.0, 0
    for k in range(nbars):
        for i in range(15 * k, 15 * k + 15):
            s = sigma * (0.6 + np.exp(-((minute[i] / 60 - 14.5) / 3) ** 2))
            o[i] = x
            x += s * np.random.normal() + (drift if left > 0 else 0.0)
            c[i] = x
            h[i] = max(o[i], x) + 0.5 * s * np.random.exponential()
            l[i] = min(o[i], x) - 0.5 * s * np.random.exponential()
        a, b = 15 * k, 15 * k + 15
        O[k], H[k], L[k], C[k] = o[a], h[a:b].max(), l[a:b].min(), x
        left -= 1
        if push != 0.0 and k > 40:
            w = max(0, k + 1 - window)
            atr = atr_sma(H[w:k + 1], L[w:k + 1], C[w:k + 1], 14)
            sw = _structure(O[w:k + 1], H[w:k + 1], L[w:k + 1], C[w:k + 1], atr, 5, 0.15, 20)[0]
            if sw[-1] != 0:
                drift, left = sw[-1] * push * atr[-1] / 15, push_bars
    return o, h, l, c


def random_market(days: int, seed: int, push: float = 0.0, push_bars: int = 10) -> Market:
    """A driftless M1 random walk with a daily volatility cycle, weekdays only. With push > 0 each
    M15 swing sweep is followed by push x ATR per bar in its direction: a planted SMC edge."""
    t = 1325462400.0 + 60.0 * np.arange(days * 1440)              # Monday 2012-01-02
    t = t[((t // 86400 + 3) % 7) < 5]
    o, h, l, c = _walk(len(t) // 15, (t % 86400) // 60, 0.26, 1300.0, push, push_bars, seed, 300)
    return Market("RND", t, o, h, l, c, np.full(len(t), 0.10), 100.0)
