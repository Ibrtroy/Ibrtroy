"""The other complete SMC strategies (S2, S3, S4, SMC-X, F1, F2) and the gauntlet adapter for all of them.

S2 = the four conditions named in the videos plus the written rules of Al-murad's Test 2:
an H1 order block in the direction of the H4 trend, bought only in discount and sold only in
premium, entered after an M15 candle that rejects from inside the block on its first visit, stop
just behind the block, target at the nearest opposing liquidity that pays at least 1.5R.
Its repair (specs/smc_repair_v1.json) swaps the block for an H1 fair value gap (`zone`) and keeps
the stop at least one H1 ATR away (`min_stop_atr`).
S3 and S4 = the confluence rule sets of smc_conf.py.
F1 = the complete original structure of smc_full.py, F2 = the continuation model of a video in smc_f2.py;
both enter with limit orders.
SMC-X = one trigger that beat its placebo, traded exactly as it was measured, plus the filters
that passed on the same timeframe. Rules and numbers are frozen in specs/smc_published_v1.json.

Everything is planned on closed bars, sized at a fixed share of the starting equity, and filled
at the next open, or at the limit of an order that price trades through. One position at a time.
Signals are computed separately on each piece of the market (see smc_gold.segments), so nothing
leaks across a hole or a rescaled year.
"""
from __future__ import annotations

import copy

import numpy as np
from numba import njit

from . import smc_conf as cf
from . import smc_f2 as f2
from . import smc_full as sf
from . import smc_gold as sg
from . import smc_parts as sp
from .engine import stats
from .market import Market
from .orb import _one
from .smc import _daily_levels, ny_clock, r_stats
from .smc_gates import THRESH, Result, SMCGauntlet, _pf

S2_PARAMS = {"n": 5, "sweep_atr": 0.15, "ob_back": 20, "max_age": 100, "pd_level": 0.5, "buffer": 0.10,
             "min_rr": 1.5, "liq_age": 240, "sl_spreads": 3.0, "horizon": 14400}
X_PARAMS = {"n": 5, "sweep_atr": 0.15, "ob_back": 20, "max_age": 100, "stop_atr": 1.0, "target_atr": 1.0, "hold": 24}
EXIT = {1: "tp", 2: "sl", 3: "time"}


def make_s2(symbol="XAUUSD", **over) -> dict:
    return {"family": "smc_s2", "symbol": symbol, "tf": 15, "params": dict(S2_PARAMS, **over)}


def make_x(trigger, tf, filters, symbol="XAUUSD", extra_trials=0, **over) -> dict:
    return {"family": "smc_x", "symbol": symbol, "tf": tf, "trigger": trigger, "filters": sorted(filters),
            "extra_trials": extra_trials, "params": dict(X_PARAMS, **over)}


def make_conf(rules, symbol="XAUUSD", extra_trials=0, **over) -> dict:
    return {"family": "smc_conf", "symbol": symbol, "tf": 60, "rules": rules, "extra_trials": extra_trials,
            "params": dict(cf.PARAMS[rules], **over)}


def variant(spec, **over):
    s = copy.deepcopy(spec)
    s["params"].update(over)
    return s


# ------------------------------------------------------------------ signals

@njit(cache=True)
def _liquidity(side, quote, need, kh, x, n, age, extra):
    """Nearest level at least `need` away. x = H1 highs for a long, -lows for a short; a swing
    counts while no later closed H1 bar has gone beyond it."""
    best = np.inf
    for v in extra:
        d = (v - quote) * side
        if d >= need and d < best:
            best = d
    run = -np.inf
    for q in range(kh, max(n, kh - age) - 1, -1):
        if q <= kh - n and x[q] >= run:
            ok = True
            for r in range(1, n + 1):
                if x[q - r] > x[q] or x[q + r] > x[q]:
                    ok = False
                    break
            d = x[q] - quote * side
            if ok and d >= need and d < best:
                best = d
        run = max(run, x[q])
    return best


@njit(cache=True)
def _s2(kc, zside, top, bot, last1, h1, l1, atr1, first, last, o, h, l, c, atr, trend, sh, sl, m_o, m_spr, lv,
        n, max_age, pd_level, buf, min_rr, liq_age, sl_spreads, min_stop):
    """One row per confirmed block: entry minute, side, stop, target, planned distance, creation bar."""
    out = np.zeros((len(kc), 6))
    m = 0
    K, K1 = len(c), len(last1)
    neg = -l1
    for z in range(len(kc)):
        s = zside[z]
        limit = last1[min(kc[z] + max_age, K1 - 1)]
        k = np.searchsorted(first, last1[kc[z]] + 1)
        while k < K and last[k] <= limit and not (l[k] <= top[z] if s > 0 else h[k] >= bot[z]):
            k += 1
        if k >= K or last[k] > limit:
            continue
        while k < K - 1 and (l[k] <= top[z] if s > 0 else h[k] >= bot[z]):       # the first visit
            if (c[k] < bot[z]) if s > 0 else (c[k] > top[z]):
                break
            rng = sh[k] - sl[k]
            cheap = c[k] < sl[k] + pd_level * rng if s > 0 else c[k] > sh[k] - pd_level * rng
            if (c[k] - o[k]) * s > 0 and trend[k] == s and cheap and atr[k] > 0:
                j = first[k + 1]
                quote = m_o[j] + (m_spr[j] if s > 0 else 0.0)
                stop = bot[z] - buf * atr[k] if s > 0 else top[z] + buf * atr[k]
                dist = (quote - stop) * s
                kh = np.searchsorted(last1, j) - 1
                if min_stop > 0 and dist < min_stop * atr1[kh]:
                    dist = min_stop * atr1[kh]
                    stop = quote - s * dist
                if dist >= sl_spreads * m_spr[j]:
                    a, b = (0, 2) if s > 0 else (1, 3)
                    gain = _liquidity(s, quote, min_rr * dist, kh, h1 if s > 0 else neg, n, liq_age,
                                      (lv[a, j], lv[b, j]))
                    if gain < np.inf:
                        out[m, 0], out[m, 1], out[m, 2] = j, s, stop
                        out[m, 3], out[m, 4], out[m, 5] = quote + s * gain, dist, kc[z]
                        m += 1
                break
            k += 1
    return out[:m]


def _pack(j, side, sl, tp, dist, end):
    return {"j": np.asarray(j, np.int64), "side": np.asarray(side, np.int64), "sl": np.asarray(sl, float),
            "tp": np.asarray(tp, float), "dist": np.asarray(dist, float), "end": np.asarray(end, np.int64)}


def s2_signals(m: Market, p: dict) -> dict:
    f1, f = sp.frame(m, 60), sp.frame(m, 15)
    st = sp.structure(f1.o, f1.h, f1.l, f1.c, f1.atr, int(p["n"]), p["sweep_atr"], int(p["ob_back"]))
    z = {"ob": lambda: sp.order_blocks(f1.o, f1.h, f1.l, f1.c, st),
         "fvg": lambda: sp.fair_value_gaps(f1.o, f1.h, f1.l, f1.c)}[p.get("zone", "ob")]()
    nymin, nyday, _ = ny_clock(m.t)
    r = _s2(z["kc"], z["side"], z["top"], z["bot"], f1.last, f1.h, f1.l, f1.atr, f.first, f.last, f.o, f.h, f.l, f.c, f.atr,
            f.trend, f.sh, f.sl, m.o, m.spr, _daily_levels(m, nymin, nyday)[:4], int(p["n"]),
            int(round(p["max_age"])), float(p["pd_level"]), float(p["buffer"]), float(p["min_rr"]),
            int(p["liq_age"]), float(p["sl_spreads"]), float(p.get("min_stop_atr", 0.0)))
    r = r[np.lexsort((-r[:, 5], r[:, 1], r[:, 0]))]              # the youngest block wins a tie
    if len(r):
        r = r[np.r_[True, (np.diff(r[:, 0]) != 0) | (np.diff(r[:, 1]) != 0)]]
    j = r[:, 0].astype(np.int64)
    return _pack(j, r[:, 1], r[:, 2], r[:, 3], r[:, 4], np.minimum(j + int(p["horizon"]), len(m) - 1))


def x_signals(m: Market, spec: dict, slip: float) -> dict:
    p = spec["params"]
    f = sp.frame(m, spec["tf"])
    e = sp.events(f, {k: p[k] for k in ("n", "sweep_atr", "ob_back", "max_age")})[spec["trigger"]]
    keep = np.isfinite(f.atr[e.k]) & (e.k + 1 < len(f))
    flags = sp.filter_flags(f, e.k, e.side)
    for name in spec["filters"]:
        keep &= flags[name] == 1
    k, side = e.k[keep], e.side[keep]
    j = f.first[k + 1]
    fill = m.o[j] + np.where(side > 0, m.spr[j] + slip, -slip)
    a = f.atr[k]
    ends = np.r_[f.first, np.full(int(round(p["hold"])) + 2, len(m) - 1)]
    return _pack(j, side, fill - side * p["stop_atr"] * a, fill + side * p["target_atr"] * a, p["stop_atr"] * a,
                 np.minimum(ends[k + 1 + int(round(p["hold"]))], len(m) - 1))


# ------------------------------------------------------------------ one position at a time

@njit(cache=True)
def _execute(o, h, l, c, spr, j, side, sl, tp, dist, end, limit, risk_usd, slip, delay, contract):
    rows, used = np.zeros((len(j), 10)), np.zeros(len(j), np.int64)
    n = busy = gapped = 0
    free = -1
    r = np.zeros(13)
    for x in range(len(j)):
        i, s = j[x] + delay, side[x]
        if i < free or i >= end[x]:
            busy += 1
            continue
        rests = delay == 0 and not np.isnan(limit[x])             # a late limit is a market order
        price = limit[x] if rests else (o[i] + spr[i] + slip if s > 0 else o[i] - slip)
        risk, gain = (price - sl[x]) * s, (tp[x] - price) * s
        if risk <= 0 or gain <= 0:
            gapped += 1
            continue
        _one(o, h, l, c, spr, s, i, price, sl[x], gain / risk, slip, end[x], rests, r)
        out, why = int(r[3]), int(r[9])
        qty = risk_usd / dist[x]
        pnl = (r[7] - price) * s * qty
        row = rows[n]
        row[0], row[1], row[2], row[3], row[4], row[5] = i, out, s, 1, qty / contract, pnl
        row[6], row[7], row[8] = min(-r[11] * risk * qty, pnl), (2, 1, 3)[why - 1], price
        row[9] = qty * ((0.0 if rests else slip) + (spr[i] if s > 0 else spr[out]) + (slip if why != 2 else 0.0))
        used[n] = x
        n += 1
        free = out if why == 3 else out + 1                      # a time exit frees that minute's open
    return rows[:n], used[:n], busy, gapped


def fill(m: Market, sig: dict, risk_usd: float, slip: float, delay: int = 0):
    """Trades, the signal each one came from, and how many signals were skipped. `sig["price"]`, if
    there, holds the limit of each order."""
    order = np.argsort(sig["j"], kind="stable")
    sig = dict(sig, price=sig.get("price", np.full(len(order), np.nan)))
    rows, used, busy, gapped = _execute(m.o, m.h, m.l, m.c, m.spr, *(sig[k][order] for k in ("j", "side", "sl", "tp", "dist",
                                                                                            "end", "price")),
                                        float(risk_usd), float(slip), int(delay), float(m.contract))
    return rows, order[used], {"in_a_trade": busy, "gapped": gapped}


def execute(m: Market, sig: dict, risk_usd: float, slip: float, delay: int = 0):
    rows, _, skipped = fill(m, sig, risk_usd, slip, delay)
    return rows, rows[:, 5] / risk_usd, skipped


def pieces(m: Market):
    seg = sg.segments(m.t)
    for a, b in zip(seg[:-1], seg[1:]):
        if b - a > 1:
            yield int(a), m.slice(slice(a, b))


def run_event(spec: dict, m: Market, account: dict, *, spread_mult=1.0, slip_mult=1.0, delay=0):
    """Backtest S2, S3, S4, SMC-X, F1 or F2 on one M1 market. Returns (rows, stats, extra) like run_smc."""
    risk, slip = account["risk_pct"] * account["equity"], account["slip"] * slip_mult
    if spread_mult != 1.0:
        m = m.with_prices(m.o, m.h, m.l, m.c, m.spr * spread_mult)
    parts = []
    for off, piece in pieces(m):
        s = {"smc_s2": lambda: s2_signals(piece, spec["params"]), "smc_x": lambda: x_signals(piece, spec, slip),
             "smc_conf": lambda: _pack(*cf.signals(piece, spec)), "smc_full": lambda: sf.setups(piece, spec, slip),
             "smc_f2": lambda: f2.setups(piece, spec, slip)}[spec["family"]]()
        parts.append({k: v + off if k in ("j", "end") else v for k, v in s.items()})
    sig = {k: np.concatenate([q[k] for q in parts]) for k in parts[0]}
    rows, used, skipped = fill(m, sig, risk, slip, delay)
    r = rows[:, 5] / risk
    st = stats(rows, account["equity"])
    st.update(r_stats(r))
    out = {"r": r, "veto": dict(signals=int(len(sig["j"])), **skipped), "tp": sig["tp"][used], "sl": sig["sl"][used],
           "exits": {EXIT[k]: int((rows[:, 7] == k).sum()) for k in EXIT if (rows[:, 7] == k).any()}}
    if "reached" in sig:
        stages = f2.STAGES if spec["family"] == "smc_f2" else ("legs", *sf.STAGES)
        out["reached"] = dict(zip(stages, sig["reached"].sum(0).tolist()))
        out["detail"] = {k[2:]: v[used] for k, v in sig.items() if k.startswith("d_")}
    return rows, st, out


# ------------------------------------------------------------------ random baselines (G2)

def horizon(spec) -> int:
    p = spec["params"]
    if "hold" in p:
        return int(round(p["hold"])) * spec["tf"]
    return int(p.get("horizon", 10 ** 9))


def entry_table(spec: dict, m: Market) -> dict:
    """Every bar open a strategy of this timeframe could have entered at: its minute, the ATR of
    the bar before, the trend side known there, the New York hour and the end of its piece."""
    tf = spec.get("tf", 15)
    out = {k: [] for k in ("j", "atr", "trend", "stop")}
    for off, piece in pieces(m):
        f = sp.frame(piece, tf)
        if spec["family"] == "smc_gold":
            e = sg.ema_known(piece.t[f.first], f.c, int(round(spec["params"]["ema"])))
            side = np.nan_to_num(np.sign(piece.o[f.first] - e)[1:]).astype(np.int64)
        elif spec["family"] == "smc_full":                        # the strategy's own H4 side
            side = sf.zone_side(piece, sf.bars(piece, 5), 240, spec["params"]["n"])[2][:-1]
        elif spec["family"] == "smc_f2":                          # the strategy's own higher timeframe
            side = sf.zone_side(piece, sf.bars(piece, tf), spec["params"]["side_tf"], spec["params"]["n"])[2][:-1]
        else:
            side = f.trend[:-1]
        ok = np.isfinite(f.atr[:-1])
        out["j"].append(f.first[1:][ok] + off)
        out["atr"].append(f.atr[:-1][ok])
        out["trend"].append(side[ok])
        out["stop"].append(np.full(int(ok.sum()), off + len(piece) - 1))
    out = {k: np.concatenate(v) for k, v in out.items()}
    out["hour"] = ny_clock(m.t[out["j"]])[0] // 60
    return out


def profile(spec, rows, extra, tab) -> dict:
    """The strategy's own trades as (bar, stop distance in ATR, target in R), for resampling."""
    bar = np.searchsorted(tab["j"], rows[:, 0], side="right") - 1    # the bar that holds the entry
    if spec["family"] == "smc_gold":
        rr = np.full(len(rows), float(spec["params"]["rr"]))
    else:
        rr = np.abs(extra["tp"] - rows[:, 8]) / np.abs(rows[:, 8] - extra["sl"])
    return {"bar": bar, "rr": rr, "dist": extra["dist"] / tab["atr"][bar]}


@njit(cache=True)
def _random_trades(o, h, l, c, spr, j, side, dist, rr, end, slip):
    out = np.zeros(len(j))
    r = np.zeros(13)
    for x in range(len(j)):
        i, s = j[x], side[x]
        price = o[i] + spr[i] + slip if s > 0 else o[i] - slip
        _one(o, h, l, c, spr, s, i, price, price - s * dist[x], rr[x], slip, end[x], False, r)
        out[x] = r[8]
    return out


def random_trades(m, tab, bar, side, dist, rr, hold, slip):
    """R of market entries at the given bars with a stop of dist x ATR and a target of rr x stop."""
    j = tab["j"][bar]
    return _random_trades(m.o, m.h, m.l, m.c, m.spr, j, side, dist * tab["atr"][bar], rr,
                          np.minimum(j + min(hold, len(m)), tab["stop"][bar]), float(slip))


# ------------------------------------------------------------------ the adapter

class EventGauntlet(SMCGauntlet):
    """Gates G0-G12 for smc_gold, smc_s2, smc_conf, smc_full, smc_f2 and smc_x. Same thresholds as every other candidate."""

    def _run(self, spec, m, **kw):
        if spec["family"] == "smc_gold":
            rows, st, ex = sg.run_gold(spec, m, self.acct, **kw)
        else:
            rows, st, ex = run_event(spec, m, self.acct, **kw)
        ex["dist"] = self.acct["risk_pct"] * self.eq0 / np.maximum(rows[:, 4] * m.contract, 1e-12)
        return rows, st, ex

    def baselines(self, spec, m, rows, extra, runs=None):
        runs = runs or THRESH["g2_runs"]
        tab = entry_table(spec, m)
        prof = profile(spec, rows, extra, tab)
        n, hour = len(rows), tab["hour"]
        slip, hold = self.acct["slip"], horizon(spec)
        out = {}
        for mode in ("R0", "R1"):
            able = np.ones(len(hour), bool) if mode == "R0" else tab["trend"] != 0
            pool = [np.flatnonzero(able & (hour == x)) for x in range(24)]
            pfs = []
            for _ in range(runs):
                k = self.rng.integers(0, n, n)
                u = self.rng.random(n)
                hh = hour[prof["bar"][k]]
                bar = np.array([pool[a][int(b * len(pool[a]))] for a, b in zip(hh, u)])
                side = np.where(self.rng.random(n) < 0.5, 1, -1) if mode == "R0" else tab["trend"][bar]
                pfs.append(_pf(random_trades(m, tab, bar, side.astype(np.int64), prof["dist"][k], prof["rr"][k],
                                             hold, slip)))
            out[mode] = np.array(pfs)
        return out

    @staticmethod
    def neighbours(spec):
        scale, step = {"smc_gold": (("sweep_atr", "sl_buf", "min_sl", "min_confirm", "ema", "rr"),
                                    ("lookback", "confirm_bars")),
                       "smc_s2": (("min_rr", "buffer", "max_age", "sweep_atr"), ("n",)),
                       "smc_conf": (("body_atr", "tol_atr", "lo_pct", "hi_pct", "max_age", "buffer", "stop_atr", "rr",
                                     "min_rr", "hold"), ("n", "window", "max_gap")),
                       "smc_full": (("discount", "tol", "buffer", "min_rr", "wait", "max_age"), ("n", "n5")),
                       "smc_f2": (("buffer", "rr", "horizon"), ("n", "w5", "w1")),
                       "smc_x": (("stop_atr", "target_atr", "hold", "sweep_atr", "max_age"), ("n",))}[spec["family"]]
        p, out = spec["params"], []
        scale, step = (tuple(k for k in keys if p.get(k)) for keys in (scale, step))
        if p.get("min_stop_atr"):
            scale += ("min_stop_atr",)
        for key in scale:
            for f in (0.8, 1.2):
                v = p[key] * f
                out.append((f"{key}x{f}", variant(spec, **{key: round(v) if isinstance(p[key], int) else v})))
        for key in step:
            for d in (-1, 1):
                if p[key] + d > 0:
                    out.append((f"{key}{d:+d}", variant(spec, **{key: p[key] + d})))
        if "pd_level" in p:
            for f in (0.9, 1.1):
                out.append((f"pd_levelx{f}", variant(spec, pd_level=p["pd_level"] * f)))
        return out

    def g5(self, spec, r1, s1, x1):
        """Neighbours whose trades are identical to the candidate's prove nothing: not counted."""
        res, same = [], []
        for name, child in self.neighbours(spec):
            rows, s, _ = self._run(child, self.z.z1)
            if rows.shape == r1.shape and np.array_equal(rows, r1):
                same.append(name)
            else:
                res.append((name, s["pf"], s["n"]))
        share = float(np.mean([r[1] >= THRESH["g5_min_pf"] for r in res])) if res else 0.0
        ok = share >= THRESH["g5_share"]
        return Result("G5", ok, {"neighbours": [(n, round(p, 3), k) for n, p, k in res], "no_effect": same,
                                 "share_pf_ge_0.9": share}, "" if ok else "cliff")

    def g10(self, spec, r1, s1, x1):
        """Unseen markets: ATR rules carry over as they are, dollar rules scale with the M1 ATR."""
        self._access("Z4")
        ref = float(np.median(self.z.z1.derived()["atr"]))
        rows = {}
        for k, m in self.z.z4.items():
            f = float(np.median(m.derived()["atr"])) / ref
            child = spec
            if spec["family"] == "smc_gold":
                p = spec["params"]
                child = variant(spec, max_spread=p["max_spread"] * f, min_gap=p["min_gap"] * f)
            g = EventGauntlet(None, dict(self.acct, slip=float(np.median(m.spr)) * 0.2))
            _, s, _ = g._run(child, m)
            rows[k] = {"n": s["n"], "pf": s["pf"], "avg_r": s["avg_r"], "scale": f}
        good = sum(v["pf"] >= 1 and v["n"] > 0 for v in rows.values())
        ok = good >= min(THRESH["g10_markets"], len(rows)) and len(rows) > 0
        return Result("G10", ok, {"markets": rows, "pf_ge_1": good}, "" if ok else "unseen")
