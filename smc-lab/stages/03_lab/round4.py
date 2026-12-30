"""usage: round4.py ticks | search | hidden      Round 4, the owner's nine rules in _shared/PREREG.md.
ticks   download the raw ticks of 2022-2025 into $SMC_TICKS (finished months are skipped)
search  2022-2025: writes output/round4_grid.csv, round4.json and frozen4.json
hidden  the frozen cells on 2017-2021 and 2026 together, once: output/round4_hidden.json"""
import json
import os
import subprocess
import sys
import zipfile
from multiprocessing import Pool
from pathlib import Path

import numba as nb
import numpy as np
import pandas as pd

import engine
import evaluate as ev
import ideas
from patterns import PATTERNS, OPP

OUT = ev.OUT
TICKS = Path(os.environ.get("SMC_TICKS", "/tmp/claude-0/s/151095562970/scratchpad/ticks"))
SEEN = pd.period_range("2022-01", "2025-12", freq="M")
HIDDEN = pd.period_range("2017-01", "2021-12", freq="M").append(pd.period_range("2026-01", "2026-12", freq="M"))
NEWS = Path(__file__).resolve().parent.parent / "02_data" / "output" / "news.csv"  # date,time (New York),kind
SEC, DAY = 10 ** 9, 86_400 * 10 ** 9
MULT, PRICE, DIST = 0, 1, 2  # how a target is given: multiple of the risk, price, distance from the fill
COPIES, EPS = 200, 1e-9
FOREVER = 2 ** 62  # ns; added to a time of this century it still fits int64
TRIED, TRIED_Q5 = 543_458, 543_769
SESSIONS, DAYS = ("ALL", "NY", "REST"), ("ALL", "busy", "calm")
LEADS = {"X50": (5, "OPEN_WITH+T08", 1.5, 0.5), "NY1000": (5, "H4_WITH+D_WITH", 1.5, np.inf)}  # tf, filters, stop U, target R


def _read(name, default):
    f = OUT / name
    return json.loads(f.read_text()) if f.exists() and f.read_text().strip() else default


# ticks

def _base(p):
    return TICKS / f"{ev.SYMBOL}_{p.year}_{p.month:02d}"


def _have(base):
    return all(Path(f"{base}_{k}.npy").exists() for k in ("t", "bid", "ask"))


def convert(zip_path, base):
    """Broker csv to three arrays: ns UTC, bid and ask in 0.001 $, sorted by time."""
    with zipfile.ZipFile(zip_path) as z:
        x = pd.read_csv(z.open(z.namelist()[0]), usecols=["Timestamp", "Bid", "Ask"])
    t = pd.to_datetime(x.Timestamp.str.slice(0, 23), format="%Y-%m-%d %H:%M:%S.%f").to_numpy().astype("datetime64[ns]").astype(np.int64)
    order = np.argsort(t, kind="stable")
    for key, a in (("bid", x.Bid), ("ask", x.Ask), ("t", None)):  # t last
        a = t[order] if a is None else np.rint(a.to_numpy()[order] * 1000).astype(np.int32)
        tmp = f"{base}_{key}.{os.getpid()}.tmp.npy"
        np.save(tmp, a)
        os.replace(tmp, f"{base}_{key}.npy")


def fetch(p):
    """One month of ticks. A month outside 2022-2025 is downloaded only when cells are frozen."""
    if p not in SEEN and not _read("frozen4.json", []):
        sys.exit(f"{p} is hidden and nothing is frozen")
    base = _base(p)
    if _have(base):
        return f"have {p}"
    name = f"Exness_{ev.SYMBOL}_{p.year}_{p.month:02d}.zip"
    z = TICKS / f"{os.getpid()}_{name}"
    url = f"https://ticks.ex2archive.com/ticks/{ev.SYMBOL}/{p.year}/{p.month:02d}/{name}"
    try:
        if subprocess.run(["curl", "-sf", "--retry", "4", "-m", "900", "-o", str(z), url]).returncode:
            raise RuntimeError(f"download failed: {url}")
        convert(z, base)
    finally:
        z.unlink(missing_ok=True)
    return f"ok {p}"


def download(months):
    TICKS.mkdir(parents=True, exist_ok=True)
    with Pool(3) as pool:
        for line in pool.imap(fetch, months):
            print(line, flush=True)


def load_month(p):
    return tuple(np.load(f"{_base(p)}_{k}.npy") for k in ("t", "bid", "ask"))


# rules 1, 2 and 6 on ticks

@nb.njit(parallel=True, cache=False)
def _walk(T, bid, ask, dec, d, friday, close, hold_ns, stop, stop_is_price, tgt, mode):
    """One pass over the ticks of each trade for all its stops and targets. Prices times d, so a long and a short read alike."""
    n, S, G, N = len(dec), stop.shape[1], tgt.shape[2], len(T)
    fill, slip_in, spread = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    fill_t = np.full(n, -1)
    risk = np.full((n, S), np.nan)
    R, slip_stop = np.full((n, S, G), np.nan), np.full((n, S, G), np.nan)
    ex = np.full((n, S, G), -1)
    for i in nb.prange(n):
        i0 = np.searchsorted(T, dec[i] + SEC)
        if i0 >= N or T[i0] > dec[i] + 300 * SEC or T[i0] >= friday[i]:
            continue
        side = bid if d[i] > 0 else ask  # the side that closes
        enter = ask if d[i] > 0 else bid
        price = enter[i0] / 1000.0
        fill[i], fill_t[i], spread[i] = price, T[i0], (ask[i0] - bid[i0]) / 1000.0
        before = np.searchsorted(T, dec[i], side="right") - 1
        if before >= 0:
            slip_in[i] = d[i] * (price - enter[before] / 1000.0)
        entry = d[i] * price
        sl, tp = np.full(S, np.nan), np.full((S, G), np.nan)
        live = np.zeros((S, G), np.bool_)
        left = 0
        for s in range(S):
            sl[s] = d[i] * stop[i, s] if stop_is_price else entry - stop[i, s]
            k = entry - sl[s]
            if not (k > 0 and k >= 10 * spread[i] - EPS):
                continue
            risk[i, s] = k
            for g in range(G):
                v = tgt[i, s, g]
                if mode[g] == MULT:
                    tp[s, g] = entry + v * k
                elif mode[g] == DIST:
                    tp[s, g] = entry + v
                elif d[i] * v - entry >= k - EPS:
                    tp[s, g] = d[i] * v
                if not np.isnan(tp[s, g]):
                    live[s, g] = True
                    left += 1
        hold = fill_t[i] + hold_ns
        limit = min(hold, close[i])
        j = i0 + 1
        lo, hi = -np.inf, np.inf
        stale = True
        while left > 0 and j < N and T[j] < limit:
            if stale:  # nearest open stop and target
                lo, hi = -np.inf, np.inf
                for s in range(S):
                    for g in range(G):
                        if live[s, g]:
                            lo, hi = max(lo, sl[s]), min(hi, tp[s, g])
                stale = False
            v = d[i] * (side[j] / 1000.0)
            if v <= lo + EPS or v >= hi - EPS:
                stale = True
                for s in range(S):
                    stopped = v <= sl[s] + EPS
                    out, when = v, T[j]
                    if stopped:  # the worse of this tick and the first one a second later
                        k = j + 1
                        while k < N and T[k] < T[j] + SEC:
                            k += 1
                        if k < N and T[k] < close[i]:
                            out, when = min(v, d[i] * (side[k] / 1000.0)), T[k]
                    for g in range(G):
                        if live[s, g] and (stopped or v >= tp[s, g] - EPS):
                            R[i, s, g] = ((out if stopped else tp[s, g]) - entry) / risk[i, s]
                            ex[i, s, g] = when if stopped else T[j]
                            if stopped:
                                slip_stop[i, s, g] = sl[s] - out
                            live[s, g] = False
                            left -= 1
            j += 1
        if left > 0 and j < N:  # without a tick after the limit the trade cannot be finished
            e = j if hold < close[i] and T[j] < close[i] else j - 1
            out = d[i] * (side[e] / 1000.0)
            for s in range(S):
                for g in range(G):
                    if live[s, g]:
                        R[i, s, g] = (out - entry) / risk[i, s]
                        ex[i, s, g] = T[e]
    return fill, fill_t, slip_in, spread, risk, R, ex, slip_stop


def _ny(t):
    return pd.DatetimeIndex(np.asarray(t, np.int64).astype("datetime64[ns]")).tz_localize("UTC").tz_convert(engine.NY).tz_localize(None)


def _ns(x):
    return np.asarray(x.values if hasattr(x, "values") else x).astype("datetime64[ns]").astype(np.int64)


def _utc(ny):
    return _ns(ny.tz_localize(engine.NY).tz_convert("UTC").tz_localize(None))


def walk(ticks, dec, d, stop, stop_is_price, tgt, mode, hold=7200 * SEC, friday_close=True):
    """hold None: no time exit. Friday 16:45 always ends new entries, and open trades only if friday_close."""
    ny = _ny(dec)
    friday = _utc(ny.normalize() + pd.to_timedelta((4 - ny.day_of_week) % 7, unit="D") + pd.Timedelta("16:45:00"))
    out = _walk(*(np.ascontiguousarray(a) for a in ticks), np.asarray(dec, np.int64), np.asarray(d, np.int64), friday,
                friday if friday_close else np.full_like(friday, FOREVER), FOREVER if hold is None else hold,
                np.ascontiguousarray(stop, float), stop_is_price, np.ascontiguousarray(tgt, float), np.asarray(mode, np.int64))
    return dict(zip(("fill", "fill_t", "slip_in", "spread", "risk", "R", "exit", "slip_stop"), out))


def resolve(dec, d, stop, stop_is_price, tgt, mode, allowed, following=None, **exits):
    """walk() month by month (New York month of the decision), with the first week of the next month joined,
    or `following` whole months."""
    empty = np.zeros(0, np.int64)
    res = walk((empty, empty, empty), dec, d, stop, stop_is_price, tgt, mode)  # all "no trade"
    month = np.asarray(_ny(dec).to_period("M").astype(str))
    for p in allowed:
        i = np.flatnonzero(month == str(p))
        if not len(i):
            continue
        ticks = load_month(p)
        if following is not None:
            parts = [ticks]
            for k in range(1, following + 1):
                if p + k not in allowed:
                    break
                parts.append(load_month(p + k))
            ticks = tuple(np.concatenate(a) for a in zip(*parts))
        elif p + 1 in allowed:
            more = load_month(p + 1)
            cut = np.searchsorted(more[0], _ns(pd.DatetimeIndex([(p + 1).start_time]))[0] + 7 * DAY)
            ticks = tuple(np.concatenate([a, b[:cut]]) for a, b in zip(ticks, more))
        for key, a in walk(ticks, dec[i], d[i], stop[i], stop_is_price, tgt[i], mode, **exits).items():
            res[key][i] = a
    return res


# rules 4, 5 and 7

def read_news(path):
    x = pd.read_csv(path)
    return np.sort(_utc(pd.DatetimeIndex(pd.to_datetime(x.date + " " + x.time, format="%Y-%m-%d %H:%M"))))


def check_news(news, years):
    """A year without releases would silently switch rule 4 off."""
    missing = set(years) - set(pd.DatetimeIndex(news.astype("datetime64[ns]")).year)
    if missing:
        sys.exit(f"news file has no releases for {sorted(missing)}")


def blocked(t, news):
    """Within 2 hours of a release, edges included."""
    i = np.searchsorted(news, t - 7200 * SEC)
    return (i < len(news)) & (news[np.minimum(i, len(news) - 1)] <= t + 7200 * SEC) if len(news) else np.zeros(len(t), bool)


def _trading_day(t):
    return _ns((_ny(t) + pd.Timedelta("7h")).normalize())


def day_types(m1):
    """(trading days, 1 busy / 0 calm / -1 none), each from the days before it only."""
    g = m1[["h", "l"]].groupby(_trading_day(_ns(m1.index))).agg(dict(h="max", l="min"))
    r = (g.h - g.l).to_numpy()
    types = np.full(len(r), -1, np.int8)
    for i in range(20, len(r)):
        types[i] = r[i - 5:i].mean() > np.median(r[max(i - 60, 0):i])
    return g.index.to_numpy(), types


def type_of(t, dt):
    days, types = dt
    key = _trading_day(t)
    i = np.minimum(np.searchsorted(days, key), len(days) - 1)
    return np.where(days[i] == key, types[i], -1)


def ny_parts(t):
    ny = _ny(t)
    return np.asarray(ny.hour), np.asarray(ny.year * 100 + ny.month)


def context(m1, news):
    return dict(minutes=_ns(m1.index), days=day_types(m1), news=news)


def draw(minutes, dt, news, dec, seed=1):
    """For each decision time 200 minutes of the same month, New York hour and day type, outside news; -1 if there is none."""
    def key(t):
        hour, month = ny_parts(t)
        return month * 1000 + hour * 10 + type_of(t, dt) + 1

    pool = minutes[~blocked(minutes, news)]
    groups = pd.Series(pool).groupby(key(pool)).indices
    rng = np.random.default_rng(seed)
    out = np.full((len(dec), COPIES), -1, np.int64)
    for i, k in enumerate(key(dec)):
        if k in groups:
            out[i] = pool[rng.choice(groups[k], COPIES)]
    return out


def build(meta, stop, stop_is_price, tgt, mode, ctx, allowed, seed=1, **exits):
    """Signals (meta: dec, d, hour) to trades and their copies under all nine rules but the session and day-type cuts."""
    mode = np.asarray(mode, np.int64)
    news = ctx["news"]
    meta = meta.reset_index(drop=True)
    order = np.lexsort((meta.zid if "zid" in meta else meta.index, meta.dec))
    ok = order[~blocked(meta.dec.to_numpy()[order], news)]
    removed = dict(signals=len(meta), news=len(meta) - len(ok))
    meta, stop, tgt = meta.iloc[ok].reset_index(drop=True), np.asarray(stop, float)[ok], np.asarray(tgt, float)[ok]
    dec, d = meta.dec.to_numpy(np.int64), meta.d.to_numpy(np.int64)
    s = resolve(dec, d, stop, stop_is_price, tgt, mode, allowed, **exits)
    late = (s["fill_t"] >= 0) & blocked(s["fill_t"], news)  # rule 4 at the fill too
    removed["news"] += int(late.sum())
    for key in ("R", "slip_stop", "risk", "fill", "slip_in", "spread"):
        s[key][late] = np.nan
    removed["no_fill"] = int((s["fill_t"] < 0).sum())
    removed["rule1"] = (np.isnan(s["risk"]) & ((s["fill_t"] >= 0) & ~late)[:, None]).sum(0).tolist()
    removed["no_exit_or_target_too_near"] = (~np.isnan(s["risk"]) & np.isnan(s["R"][:, :, 0])).sum(0).tolist()  # column 0 of each stop

    n, S, G = s["R"].shape
    dist = np.full((n, S, G), np.nan)
    for g in range(G):
        v = tgt[:, :, g]
        dist[:, :, g] = v * s["risk"] if mode[g] == MULT else d[:, None] * (v - s["fill"][:, None]) if mode[g] == PRICE else v
    dist[np.isnan(s["R"])] = np.nan
    picks = draw(ctx["minutes"], ctx["days"], news, dec, seed)
    dist = np.repeat(dist, COPIES, 0)
    c = resolve(picks.ravel(), np.repeat(d, COPIES), np.repeat(s["risk"], COPIES, 0), False, dist, np.full(G, DIST), allowed, **exits)
    shut = (c["fill_t"] >= 0) & blocked(c["fill_t"], news)
    still = ~np.isnan(c["risk"])[:, :, None] & ~np.isnan(dist) & np.isnan(c["R"]) & ~shut[:, None, None]  # open at the last tick
    s["copy_open"] = np.moveaxis(still.reshape(n, COPIES, S, G), 1, 3)
    c["R"][shut] = np.nan
    s["R_copy"] = np.moveaxis(c["R"].reshape(n, COPIES, S, G), 1, 3).astype(np.float32)
    s["copy_day"] = (c["fill_t"] // DAY).reshape(n, COPIES).astype(np.int32)
    s.update(meta=meta, type=type_of(dec, ctx["days"]), removed=removed)
    return s


# cells

def masks(s, session, day):
    hour = s["meta"].hour.to_numpy()
    ny = (hour >= 8) & (hour <= 10)
    m = dict(ALL=np.ones(len(hour), bool), NY=ny, REST=~ny)[session]
    return m if day == "ALL" else m & (s["type"] == (day == "busy"))


def kept(s, mask, i, g):
    """Signals of one cell after all filters, one open trade at a time."""
    x = np.flatnonzero(mask & ~np.isnan(s["R"][:, i, g]))
    return x[ideas.one_open(s["fill_t"][x], s["exit"][x, i, g])]


def day_t(r, day):
    """evaluate.day_t without pandas: it runs once per cell and copy."""
    if len(r) < 2:
        return np.nan
    e = np.bincount(day - day.min(), r - r.mean())
    v = (e ** 2).sum()
    return r.mean() / (np.sqrt(v) / len(r)) if v > 0 else np.nan


def stats(s, x, i, g):
    r = s["R"][x, i, g]
    if not len(r):
        return dict(n=0)
    t, risk = s["fill_t"][x], s["risk"][x, i]
    gain, loss = r[r > 0].sum(), -r[r < 0].sum()
    win = gain / (r > 0).sum() if gain else 0.0
    lose = loss / (r < 0).sum() if loss else 0.0
    yearly = pd.Series(r).groupby(t.astype("datetime64[ns]").astype("datetime64[Y]")).mean()
    slip = s["slip_stop"][x, i, g]
    rc = s["R_copy"][x, i, g]
    count = (~np.isnan(rc)).sum(0)
    rnd = np.nansum(rc, 0)[count > 0] / count[count > 0]
    return dict(n=len(r), win=(r > 0).mean(), mean_R=r.mean(), pf=gain / loss if loss else np.inf, t=day_t(r, t // DAY),
                years_pos=int((yearly > 0).sum()), risk=np.median(risk), usd=(r * risk).mean(), usd_worst=(r * risk).min(),
                breakeven=lose / (win + lose) if win + lose else np.nan, slip_in=s["slip_in"][x].mean(),
                slip_stop=slip[~np.isnan(slip)].mean() if (~np.isnan(slip)).any() else np.nan, spread=s["spread"][x].mean(),
                random_mean=rnd.mean() if len(rnd) else np.nan, random95=np.quantile(rnd, 0.95) if len(rnd) else np.nan)


def luck(items):
    """Rule 9. items: (R, day, R copies [trade, copy], copy days) of each cell. Best real t against the best t of each copy."""
    real = -np.inf
    best = np.full(COPIES, -np.inf)
    for r, day, rc, cday in items:
        real = np.fmax(real, day_t(r, day))
        for c in range(COPIES):
            ok = ~np.isnan(rc[:, c])
            best[c] = np.fmax(best[c], day_t(rc[ok, c].astype(float), cday[ok, c]))
    return float(real), best.tolist(), (1 + int((best >= real).sum())) / (COPIES + 1)


def score(sets):
    """All 2808 lesson cells, the leads in the same 9 cuts, and the items of rule 9."""
    rows, items = [], []

    def add(kind, name, tf, stop, target, s, pattern_mask, i, g):
        for session in SESSIONS:
            for day in DAYS:
                x = kept(s, pattern_mask & masks(s, session, day), i, g)
                a = dict(type=kind, pattern=name, tf=tf, stop=stop, target=target, session=session, day=day, **stats(s, x, i, g))
                rows.append(a)
                if kind == "lesson" and len(x) >= 100:
                    items.append((s["R"][x, i, g], s["fill_t"][x] // DAY, s["R_copy"][x, i, g], s["copy_day"][x]))

    flags = {}
    for p, tf, entry, stop, target in ev.cells():
        if entry != "REJ":
            continue
        s = sets[f"lesson_{tf}m"]
        if (p, tf) not in flags:
            flags[p, tf] = np.asarray(PATTERNS[p](s["meta"]), bool)
        g = engine.TARGETS.index(OPP[p] if target == "OPP" else target)
        add("lesson", p, tf, stop, target, s, flags[p, tf], engine.STOPS.index(stop), g)
    for name, (tf, _, stop, target) in LEADS.items():
        s = sets[f"lead_{name}"]
        add("lead", name, tf, f"{stop}U", "none" if np.isinf(target) else f"{target}R", s, np.ones(len(s["meta"]), bool), 0, 0)
    return pd.DataFrame(rows), items


def freeze(d):
    """PREREG round 4: at most 2 lesson patterns (best t within 90%, highest win rate) and each lead that qualifies."""
    ok = d[(d.n >= 100) & (d.mean_R > 0) & (d.pf >= 1.10) & (d.years_pos >= 3) & (d.mean_R > d.random95)]
    left, chosen = ok[ok.type == "lesson"], []
    while len(left) and len(chosen) < 2:
        best = left[left.t >= 0.9 * left.t.max()].win.idxmax()
        chosen.append(best)
        left = left[left.pattern != d.pattern[best]]
    chosen += ok[(ok.type == "lead") & (ok.session == "ALL") & (ok.day == "ALL")].index.tolist()
    return d.loc[chosen, ["type", "pattern", "tf", "stop", "target", "session", "day"]].to_dict("records")


# signals

def lesson_inputs(meta, tf, stops, targets):
    """Decision time, stop prices, targets and their modes of rows of an engine trade table."""
    dec = _ns(meta.t_sig + pd.Timedelta(minutes=tf))
    stop = np.stack([meta["stop_" + s].to_numpy(float) for s in stops], 1)
    mode = [MULT if g[0].isdigit() else PRICE for g in targets]
    one = [np.full(len(meta), float(g[0])) if g[0].isdigit() else meta[g.lower()].to_numpy(float) for g in targets]
    return dec, stop, np.repeat(np.stack(one, 1)[:, None, :], len(stops), 1), mode


def lesson_set(x, tf, stops, targets, ctx, allowed, seed, **exits):
    meta = x.reset_index(drop=True)
    meta["dec"], stop, tgt, mode = lesson_inputs(meta, tf, stops, targets)
    return build(meta, stop, True, tgt, mode, ctx, allowed, seed, **exits)


def lead_signals(m1, name):
    """Round 3 events of a lead, all filters of its name applied; stop is a distance."""
    tf, filters, stop, target = LEADS[name]
    x = ideas.events(m1, tf)
    x = x[x.event == name]
    d = x.s.to_numpy() * ideas.SIDES["follow"]
    want = sum(ideas.BIT[k] for k in filters.split("+"))
    keep = ideas.bits(x, d) & want == want
    x, d = x[keep], d[keep]
    close = engine.bars(m1, tf).index[x.t.to_numpy()] + pd.Timedelta(minutes=tf)
    return pd.DataFrame(dict(dec=_ns(close), d=d, hour=x.hour.to_numpy(), dist=stop * x.U.to_numpy()))


def lead_set(meta, name, ctx, allowed, seed):
    target = LEADS[name][3]
    return build(meta, meta.dist.to_numpy()[:, None], False, np.full((len(meta), 1, 1), target), [MULT], ctx, allowed, seed)


def make_sets(m1, ctx):
    a, b = ev.read("train"), ev.read("valid")
    sets = {}
    for seed, tf in enumerate((1, 5, 15)):
        x = pd.concat([a[tf], b[tf]], ignore_index=True)
        x = x[x.entry == "REJ"]
        if tf == 1:
            x = x[PATTERNS["P18"](x)]
        sets[f"lesson_{tf}m"] = lesson_set(x, tf, engine.STOPS, engine.TARGETS, ctx, SEEN, seed)
        print(f"lesson {tf}m resolved", flush=True)
    for seed, name in enumerate(LEADS, 3):
        sets[f"lead_{name}"] = lead_set(lead_signals(m1, name), name, ctx, SEEN, seed)
        print(f"lead {name} resolved", flush=True)
    return sets


# the two steps

def _write(name, data):
    OUT.mkdir(exist_ok=True)
    (OUT / name).write_text(json.dumps(data, default=float, indent=1))


def search():
    if (OUT / "round4_hidden.json").exists():
        sys.exit("the hidden years are open, the search stays as it was")
    news = read_news(NEWS)
    cache = ev.SRC / "round4_sets.pkl"
    if cache.exists() and cache.stat().st_mtime > max(Path(f).stat().st_mtime for f in (NEWS, __file__)):
        sets = pd.read_pickle(cache)
    else:
        m1 = engine.load(ev.SYMBOL, "2022-01-01", "2025-12-31")
        check_news(news, m1.index.year)
        sets = make_sets(m1, context(m1, news))
        ev.SRC.mkdir(parents=True, exist_ok=True)
        pd.to_pickle(sets, cache)
    d, items = score(sets)
    real, copies, p = luck(items)
    frozen = freeze(d)
    d[["t", "n"]][d.n >= 2].to_pickle(ev.SRC / "round4_grid.pkl")  # counted by evaluate.trial_sharpes
    OUT.mkdir(exist_ok=True)
    d.to_csv(OUT / "round4_grid.csv", index=False, float_format="%.5g")
    slips = {k: np.concatenate([s[k][~np.isnan(s[k])].ravel() for s in sets.values()]) for k in ("slip_in", "slip_stop", "spread")}
    res = dict(tries=TRIED, tries_q5=TRIED_Q5, removed={k: s["removed"] for k, s in sets.items()},
               lesson_cells=int((d.type == "lesson").sum()), cells_with_100=len(items), real_best_t=real, luck_p=p, copy_best_t=copies,
               mean_slip={k: float(v.mean()) if len(v) else None for k, v in slips.items()},
               leads=d[d.type == "lead"].to_dict("records"), frozen=frozen)
    _write("round4.json", res)
    _write("frozen4.json", frozen)
    print(json.dumps({k: res[k] for k in ("removed", "lesson_cells", "cells_with_100", "real_best_t", "luck_p", "mean_slip", "frozen")}, indent=1))


def judge(cell, chunks, sharpes):
    """One frozen cell on all hidden years together."""
    parts = []
    for seed, (m1, ctx, signals, since, allowed) in enumerate(chunks):
        if cell["type"] == "lesson":
            p, tf, stop, target = cell["pattern"], cell["tf"], cell["stop"], cell["target"]
            x = signals[tf]
            x = x[np.asarray(PATTERNS[p](x), bool) & (x.t_sig >= since)]
            column = OPP[p] if target == "OPP" else target
        else:
            x = lead_signals(m1, cell["pattern"])
            x = x[x.dec >= _ns(pd.DatetimeIndex([since]))[0]]
        hour = x.hour.to_numpy()
        dec = x.dec.to_numpy() if cell["type"] == "lead" else _ns(x.t_sig + pd.Timedelta(minutes=cell["tf"]))
        keep = np.ones(len(x), bool)
        if cell["session"] != "ALL":
            keep &= ((hour >= 8) & (hour <= 10)) == (cell["session"] == "NY")
        if cell["day"] != "ALL":
            keep &= type_of(dec, ctx["days"]) == (cell["day"] == "busy")
        x = x[keep]
        parts.append(lead_set(x, cell["pattern"], ctx, allowed, seed) if cell["type"] == "lead"
                     else lesson_set(x, cell["tf"], (cell["stop"],), (column,), ctx, allowed, seed))
    s = {k: np.concatenate([p[k] for p in parts]) for k in ("fill_t", "slip_in", "spread", "risk", "R", "exit", "slip_stop", "R_copy", "type")}
    s["meta"] = pd.concat([p["meta"][["hour"]] for p in parts], ignore_index=True)
    x = kept(s, np.ones(len(s["type"]), bool), 0, 0)
    a = dict(cell=cell, removed=[p["removed"] for p in parts], **stats(s, x, 0, 0))
    if len(x) < 2:
        return dict(a, verdict="rejected")
    r, t = s["R"][x, 0, 0], s["fill_t"][x]
    day = pd.Series(t // DAY)
    year = t.astype("datetime64[ns]").astype("datetime64[Y]").astype(int) + 1970
    split = {name: m[x] for name, m in (("busy", s["type"] == 1), ("calm", s["type"] == 0), ("NY", masks(s, "NY", "ALL")), ("REST", masks(s, "REST", "ALL")))}
    a.update(lower=ev.boot_lower(r, day, 1 - 0.05 / 4), dsr=ev.deflated_sharpe(r, sharpes, TRIED), dsr_q5=ev.deflated_sharpe(r, sharpes, TRIED_Q5),
             year_mean_R={str(y): float(r[year == y].mean()) for y in np.unique(year)},
             split={k: dict(n=int(m.sum()), mean_R=float(r[m].mean()) if m.any() else None) for k, m in split.items()})
    passed = a["lower"] > 0 and a["mean_R"] > a["random95"] and a["pf"] >= 1.10 and a["years_pos"] >= 4
    a["verdict"] = "survived" if passed else "unproven" if a["mean_R"] > 0 else "rejected"
    return a


def hidden():
    if (OUT / "round4_hidden.json").exists():
        sys.exit("the hidden years were already opened once")
    frozen = _read("frozen4.json", [])
    if not frozen:
        sys.exit("nothing is frozen, hidden data stays closed")
    news = read_news(NEWS)
    check_news(news, HIDDEN.year)
    sharpes = ev.trial_sharpes()[0]
    download(HIDDEN.append(SEEN[:1]))  # 2022-01 ends the trades of 2021-12
    chunks = []
    for start, end, since, allowed in (("2017-01-01", "2021-12-31", "2017-01-01", HIDDEN.append(SEEN[:1])),  # 2022-01 ends the last trades
                                       ("2025-07-01", "2026-12-31", "2026-01-01", HIDDEN)):
        m1 = engine.load(ev.SYMBOL, start, end)
        signals = {}
        for tf in {c["tf"] for c in frozen if c["type"] == "lesson"}:
            x = engine.detect(engine.bars(m1, tf), m1, tf)[0]
            signals[tf] = x[x.entry == "REJ"]
        chunks.append((m1, context(m1, news), signals, pd.Timestamp(since), allowed))
    res = dict(trials=TRIED, trials_q5=TRIED_Q5, cells=[judge(c, chunks, sharpes) for c in frozen])
    _write("round4_hidden.json", res)
    print(json.dumps(res, default=float, indent=1))


def main(step):
    if step == "ticks":
        download(SEEN)
    elif step == "search":
        search()
    elif step == "hidden":
        hidden()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
