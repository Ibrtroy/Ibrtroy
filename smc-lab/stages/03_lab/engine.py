"""SMC rule engine, see ../../_shared/SPEC.md. Direction d is +1/-1; zone logic is written once for the
bullish side and applied to d*price (highs and lows swapped for d=-1), which is the spec's exact mirror."""
import os
from collections import deque
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

NY = ZoneInfo("America/New_York")
ENTRIES, STOPS = ("REJ", "MID", "EDGE"), ("ZONE", "SWEEP")
MAX_HOLD_HOURS = 2
TARGETS = ("1R", "2R", "3R", "LIQ", "MM", "OPP_PD", "OPP_CRT", "OPP_ASIA")


def load(symbol, start, end):
    root = os.environ.get("SMC_DATA", "/tmp/claude-0/s/151095562970/scratchpad/data")
    a, z = pd.Timestamp(start), pd.Timestamp(end)
    if z == z.normalize():
        z += pd.Timedelta("23:59:00")
    months = pd.period_range(a, z, freq="M")
    m1 = pd.concat([pd.read_pickle(f"{root}/{symbol}_{p.year}_{p.month:02d}.pkl") for p in months])
    m1 = m1[~m1.index.duplicated()].sort_index()
    return m1.loc[a:z]


def bars(m1, tf_minutes):
    key = m1.index.floor(f"{tf_minutes}min")
    x = m1[["o", "h", "l", "c"]].assign(row=np.arange(len(m1)))
    return x.groupby(key).agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"),
                              first=("row", "first"), last=("row", "last"))


def wilder_atr(h, l, c, n=14):
    pc = np.r_[np.nan, c[:-1]]
    tr = np.fmax(h - l, np.fmax(np.abs(h - pc), np.abs(l - pc)))
    out = np.full(len(c), np.nan)
    if len(c) >= n:
        out[n - 1] = tr[:n].mean()
        for i in range(n, len(c)):
            out[i] = (out[i - 1] * (n - 1) + tr[i]) / n
    return out


def pivot_highs(x, n):
    """True at pivot bar p (knowable only at p+n)."""
    s = pd.Series(x)
    left = s.rolling(n).max().shift(1)
    right = s[::-1].rolling(n).max().shift(1)[::-1]
    return ((s > left) & (s >= right)).to_numpy()


def structure(h, l, c):
    """Close-only breaks of the latest minor pivots. Returns breaks and internal direction after each bar."""
    ph, pl = pivot_highs(h, 5), pivot_highs(-l, 5)
    mh = ml = None
    d = 0
    breaks, dirs = [], np.zeros(len(c), np.int8)
    for t in range(len(c)):
        p = t - 5
        if p >= 0 and ph[p]:
            mh = [h[p], p, False]
        if p >= 0 and pl[p]:
            ml = [l[p], p, False]
        hit = None
        if mh and not mh[2] and c[t] > mh[0]:
            hit, new = mh, 1
        elif ml and not ml[2] and c[t] < ml[0]:
            hit, new = ml, -1
        if hit:
            hit[2] = True
            breaks.append((t, new, "MSS" if d == -new else "BOS", hit[1], hit[0]))
            d = new
        dirs[t] = d
    return breaks, dirs


def sweep_mask(low, close, levels, atr):
    """Bit mask of levels taken by a wick with a close back, in d-space (bullish side)."""
    piv = pivot_highs(-low, 5)
    last = deque(maxlen=5)
    out = np.zeros(len(low), np.int16)
    for t in range(len(low)):
        if t >= 5 and piv[t - 5]:
            last.append(low[t - 5])
        lo, cl = low[t], close[t]
        m = 0
        if any(lo < v < cl for v in last):
            m |= 1
        for bit, lv in zip((2, 4, 8), levels):
            if lo < lv[t] < cl:
                m |= bit
        if len(last) > 1 and abs(last[-1] - last[-2]) <= 0.15 * atr[t] and lo < min(last[-1], last[-2]) < cl:
            m |= 16
        out[t] = m
    return out


def _calendar(b, tf):
    """Per-bar session levels and context (daily bias, CRT, New York hour of the bar close)."""
    idx = b.index.tz_localize("UTC")
    ny = idx.tz_convert(NY).tz_localize(None)
    shifted = ny + pd.Timedelta(hours=7)  # trading day starts 17:00 New York

    def previous(key):
        gid = pd.factorize(key)[0]
        g = b.groupby(gid).agg(h=("h", "max"), l=("l", "min"), c=("c", "last"))
        p = g.shift(1)
        return g, gid, p.h.to_numpy()[gid], p.l.to_numpy()[gid]

    days, did, pdh, pdl = previous(shifted.normalize())
    blocks, bid, h4h, h4l = previous(shifted.floor("4h"))
    c1, c2 = blocks.shift(2), blocks.shift(1)
    bull = (c2.l < c1.l) & (c2.c > c1.l) & (c2.c < c1.h)
    bear = (c2.h > c1.h) & (c2.c > c1.l) & (c2.c < c1.h)
    starts = np.r_[0, np.flatnonzero(np.diff(bid)) + 1]  # first bar of each 4h block

    y, yy = days.shift(1), days.shift(2)
    took_hi = (y.h > yy.h) & (y.c < yy.h)
    took_lo = (y.l < yy.l) & (y.c > yy.l)
    dbias = (took_lo.astype(int) - took_hi.astype(int)).to_numpy()[did]

    asia = np.asarray((ny.hour >= 20) | (ny.hour < 2))
    ah, al = np.full(len(b), np.nan), np.full(len(b), np.nan)
    if asia.any():
        sess = b[asia].groupby((ny[asia] - pd.Timedelta(hours=20)).normalize()).agg(h=("h", "max"), l=("l", "min"))
        sid = np.full(len(b), -1)
        sid[asia] = pd.factorize((ny[asia] - pd.Timedelta(hours=20)).normalize())[0]
        started = np.maximum.accumulate(sid) + 1
        done = started - asia - 1  # index of latest completed session
        ok = done >= 0
        ah[ok], al[ok] = sess.h.to_numpy()[done[ok]], sess.l.to_numpy()[done[ok]]

    hour = np.asarray((idx + pd.Timedelta(minutes=tf)).tz_convert(NY).hour)
    ctx = dict(dbias=dbias, hour=hour, crt=(bull.astype(int) - bear.astype(int)).to_numpy()[bid],
               c1h=c1.h.to_numpy()[bid], c1l=c1.l.to_numpy()[bid], c2start=starts[np.maximum(bid - 1, 0)])
    return dict(pdh=pdh, pdl=pdl, h4h=h4h, h4l=h4l, ah=ah, al=al), ctx


def _htf(m1, b, tf):
    hb = bars(m1, 60)
    _, dirs = structure(hb.h.to_numpy(), hb.l.to_numpy(), hb.c.to_numpy())
    closed = np.searchsorted((hb.index + pd.Timedelta("1h")).values,
                             (b.index + pd.Timedelta(minutes=tf)).values, "right") - 1
    return np.where(closed >= 0, dirs[np.maximum(closed, 0)], 0)


def _first(mask):
    i = int(mask.argmax()) if len(mask) else 0
    return i if len(mask) and mask[i] else -1


def _golden(H, L, C, t, o, L0):
    """Gap zone inside the 0.618-0.79 retracement after an MSS at t: (s, top, bottom, lvl79, H1) or None."""
    h1, touched = H[o:t + 1].max(), False
    for k in range(t + 1, min(t + 101, len(C))):
        if C[k] < L0:
            return None
        if not touched:
            h1 = max(h1, H[k])
            touched = L[k] <= h1 - 0.618 * (h1 - L0)
        elif H[k] > h1:
            return None
        if touched and L[k] > H[k - 2]:
            top, bot = L[k], H[k - 2]
            l79 = h1 - 0.79 * (h1 - L0)
            if l79 <= (top + bot) / 2 <= h1 - 0.618 * (h1 - L0) and top - bot <= h1 - L0:
                return k, top, bot, l79, h1
    return None


def in_htf_ob(zones, opens, d, price, when):
    """Is price inside a 15m order block of direction d that is alive at the 1m bar opening at `when`?"""
    step = pd.Timedelta("15min")
    z = zones[(zones.kind == "OB") & (zones.d == d) & (zones.bottom <= price) & (zones.top >= price)]
    now = when + pd.Timedelta("1min")
    return any(opens[r.birth] + step <= now and (r.death < 0 or opens[r.death] + step > now)
               for r in z.itertuples())


def detect(b, m1, tf):
    """Run the rules on chart bars b built from m1. Returns (trades, events)."""
    n = len(b)
    o_, h, l, c = (b[k].to_numpy() for k in "ohlc")
    first, last = b["first"].to_numpy(), b["last"].to_numpy()
    sp = m1.sp.to_numpy()
    atr = wilder_atr(h, l, c)
    lev, ctx = _calendar(b, tf)
    dbias, hour = ctx["dbias"], ctx["hour"]
    if tf == 1:
        b15 = bars(m1, 15)
        zones15 = detect(b15, m1, 15)[1]["zones"]
        z15 = {d: zones15[(zones15.kind == "OB") & (zones15.d == d)] for d in (1, -1)}
    htf = _htf(m1, b, tf)
    breaks, _ = structure(h, l, c)

    side = {}
    for d, H, L, fill_o, fill_l, levels in (
            (1, h, l, m1.ao.to_numpy(), m1.al.to_numpy(), (lev["pdl"], lev["al"], lev["h4l"])),
            (-1, -l, -h, -m1.o.to_numpy(), -m1.h.to_numpy(), (-lev["pdh"], -lev["ah"], -lev["h4h"]))):
        side[d] = dict(H=H, L=L, C=d * c, O=d * o_, fill_o=fill_o, fill_l=fill_l,
                       pdh=lev["pdh"] if d > 0 else -lev["pdl"], ah=lev["ah"] if d > 0 else -lev["al"],
                       c1=ctx["c1h"] if d > 0 else -ctx["c1l"], minor=np.flatnonzero(pivot_highs(-L, 5)),
                       sweep=sweep_mask(L, d * c, levels, atr), small=pivot_highs(-L, 2),
                       hi100=pd.Series(H).rolling(100, min_periods=1).max().to_numpy(),
                       lo100=pd.Series(L).rolling(100, min_periods=1).min().to_numpy())

    zones, brk_rows, last_mss = [], [], {}
    for t, d, btype, p, level in breaks:
        S = side[d]
        H, L, C, O = S["H"], S["L"], S["C"], S["O"]
        o = t - int(L[p:t + 1][::-1].argmin())
        L0 = L[o]
        prev = last_mss.get(d)
        second = bool(prev and t - prev[0] <= 60 and prev[1] > L0)
        if btype == "MSS":
            last_mss[d] = (t, L0)
        brk_rows.append((t, d, btype, p, level, o, d * L0))
        s = t + 1
        if t - o > 200 or s >= n:
            continue

        ob = next((j for j in range(o, max(o - 11, -1), -1) if C[j] < O[j]), None)
        gaps = L[o + 2:s + 1] - H[o:s - 1]
        gi = int(gaps.argmax()) if len(gaps) else 0
        has_gap = bool(len(gaps) and gaps[gi] > 0)
        idm = ob is not None and any(S["small"][q] and L[q] > H[ob] for q in range(o + 1, t - 1))
        near = max(o - 2, 0), min(o + 2, t) + 1
        marks = S["sweep"][near[0]:near[1]]
        # opposite side of the swept range, frozen at the first bar that swept it
        opp = {key: S[lv][near[0] + int((marks & bit > 0).argmax())] if (marks & bit).any() else np.nan
               for key, lv, bit in (("opp_pd", "pdh", 2), ("opp_asia", "ah", 4))}
        before = S["minor"][S["minor"] < min(p, t - 4)]  # confirmed by t, left of the broken pivot
        eq = bool(len(before) and abs(L[before[-1]] - L0) <= 0.15 * atr[t])
        base = dict(d=d, btype=btype, o=o, L0=L0, s=s, sweep=int(np.bitwise_or.reduce(marks)),
                    hasFVG=has_gap, idm=bool(idm), second=second, eq=eq, mm=2 * d * level - L0, liq=None, **opp)
        if ob is not None and C[s] > L[ob]:
            zones.append(dict(base, kind="OB", top=H[ob], bot=L[ob]))
        if has_gap and C[s] > H[o + gi]:
            zones.append(dict(base, kind="FVG", top=L[o + 2 + gi], bot=H[o + gi]))
        g = _golden(H, L, C, t, o, L0)
        if g:
            zones.append(dict(base, kind="GOLD", s=g[0], top=g[1], bot=g[2], l79=g[3], liq=g[4]))

    # zone life; flipped zones are appended to the list being walked
    for z in zones:
        d, s = z["d"], z["s"]
        C = side[d]["C"]
        u = _first(C[s + 1:s + 101] < z["bot"])
        z["closed_through"] = u >= 0
        z["death"] = s + 1 + u if u >= 0 else (s + 100 if s + 100 < n else -1)
        z["in15"] = tf == 1 and in_htf_ob(z15[d], b15.index, d, d * z["L0"], b.index[z["o"]])
        z["disc"] = bool((z["top"] + z["bot"]) / 2 < (side[d]["hi100"][s] + side[d]["lo100"][s]) / 2)
        if z["closed_through"] and z["kind"] in ("OB", "FVG"):
            f, M = z["death"], side[-d]["L"]
            origin = f - int(M[s:f + 1][::-1].argmin())
            zones.append(dict(d=-d, kind="BB" if z["kind"] == "OB" else "IFVG", top=-z["bot"], bot=-z["top"],
                              s=f, o=origin, L0=M[origin], btype=z["btype"], sweep=0,
                              hasFVG=False, idm=False, second=False, eq=False, mm=np.nan, opp_pd=np.nan,
                              opp_asia=np.nan, liq=None if z["kind"] == "OB" else -z["L0"]))
    zones.sort(key=lambda z: (z["s"], z["d"], z["kind"], z["o"], z["top"]))

    trades, rej_rows = [], []
    for zid, z in enumerate(zones):
        d, s, top, bot = z["d"], z["s"], z["top"], z["bot"]
        S = side[d]
        H, L, C = S["H"], S["L"], S["C"]
        if s + 1 >= n:
            continue
        end = z["death"] if z["death"] >= 0 else n - 1
        mid = (top + bot) / 2
        buf = 0.05 * atr[s]
        common = dict(zid=zid, d=d, kind=z["kind"], btype=z["btype"], sweep=z["sweep"], hasFVG=z["hasFVG"],
                      idm=z["idm"], second=z["second"], eq=z["eq"], disc=z["disc"], in15=z["in15"],
                      htf=int(htf[s]), dbias=int(dbias[s]), mm=d * z["mm"], opp_pd=d * z["opp_pd"],
                      opp_asia=d * z["opp_asia"])

        def add(entry, sig, e, row, price, at_open):
            """e = last closed bar whose data may set the stop and target."""
            spread = sp[last[e]] if d < 0 else 0.0
            if z["kind"] == "GOLD":
                zone, sweep = z["l79"], z["L0"]
            else:
                zone, sweep = bot, min(bot, z["L0"], L[s:e + 1].min())
            liq = z["liq"]  # fixed for GOLD (H1) and IFVG (parent origin)
            if liq is None:
                liq = H[s if z["kind"] == "BB" else z["o"]:e + 1].max()
            crt = int(ctx["crt"][sig]) if z["o"] >= ctx["c2start"][sig] else 0
            trades.append(dict(common, entry=entry, hour=int(hour[sig]), sig=sig, t_sig=b.index[sig], row=row,
                               t_entry=m1.index[row], price=d * price, at_open=at_open, sp=sp[row],
                               stop_ZONE=d * (zone - buf - spread), stop_SWEEP=d * (sweep - buf - spread),
                               liq=d * liq, crt=crt, opp_crt=d * S["c1"][sig] if crt == d else np.nan))

        lw, cl = L[s + 1:end + 1], C[s + 1:end + 1]
        k = _first((lw <= mid) & (cl > top))
        j = _first((cl >= bot) & (cl <= top))
        if k >= 0 and (j < 0 or k < j):
            k += s + 1
            rej_rows.append((zid, k))
            if k + 1 < n:
                r = first[k + 1]
                add("REJ", k, k, r, S["fill_o"][r] + 0.5 * sp[r], True)

        r0 = first[s + 1]
        for entry, limit in (("MID", mid), ("EDGE", top)):
            i = _first(S["fill_l"][r0:last[end] + 1] <= limit)
            if i >= 0:
                r = r0 + i
                fb = int(np.searchsorted(first, r, "right")) - 1
                opened = S["fill_o"][r]
                add(entry, fb, fb - 1, r, min(limit, opened), bool(opened <= limit))

    zrows = [dict(zid=i, d=z["d"], kind=z["kind"],
                  top=z["top"] if z["d"] > 0 else -z["bot"], bottom=z["bot"] if z["d"] > 0 else -z["top"],
                  birth=z["s"], death=z["death"], btype=z["btype"], o=z["o"], L0=z["d"] * z["L0"],
                  sweep=z["sweep"], hasFVG=z["hasFVG"], idm=z["idm"], second=z["second"], eq=z["eq"],
                  disc=z["disc"], in15=z["in15"])
             for i, z in enumerate(zones)]
    piv = [(p, p + k, s_, k, x[p]) for k in (5, 2) for s_, x in ((1, h), (-1, l))
           for p in np.flatnonzero(pivot_highs(s_ * x, k)) if p + k < n]
    events = dict(
        pivots=pd.DataFrame(piv, columns=["bar", "confirm", "side", "n", "price"]),
        breaks=pd.DataFrame(brk_rows, columns=["t", "d", "btype", "p", "level", "o", "L0"]),
        zones=pd.DataFrame(zrows, columns=["zid", "d", "kind", "top", "bottom", "birth", "death", "btype", "o",
                                           "L0", "sweep", "hasFVG", "idm", "second", "eq", "disc", "in15"]),
        rej=pd.DataFrame(rej_rows, columns=["zid", "bar"]),
        bars=pd.DataFrame(dict(lev, atr=atr, sweepLow=side[1]["sweep"], sweepHigh=side[-1]["sweep"],
                               htf=htf, dbias=dbias, crt=ctx["crt"]), index=b.index))
    cols = ["zid", "d", "kind", "btype", "sweep", "hasFVG", "idm", "second", "eq", "disc", "in15", "htf", "dbias",
            "crt", "entry", "hour", "sig", "t_sig", "row", "t_entry", "price", "at_open", "sp", "stop_ZONE",
            "stop_SWEEP", "liq", "mm", "opp_pd", "opp_crt", "opp_asia"]
    return pd.DataFrame(trades, columns=cols), events


def outcomes(trades, m1):
    """Resolve every trade on 1-minute rows; adds net R, exit time, max adverse excursion per cell and
    max favourable excursion before each stop."""
    T = m1.index.values
    n, N = len(T), len(trades)
    sp = m1.sp.to_numpy()
    # exit side in d-space: longs close on bid, shorts on ask
    X = {1: tuple(m1[k].to_numpy() for k in ("o", "h", "l", "c")),
         -1: tuple(-m1[k].to_numpy() for k in ("ao", "al", "ah", "ac"))}
    ny = pd.DatetimeIndex(trades.t_entry).tz_localize("UTC").tz_convert(NY).tz_localize(None)
    friday = (ny.normalize() + pd.to_timedelta((4 - ny.day_of_week) % 7, unit="D") + pd.Timedelta("16:45:00"))
    friday = friday.tz_localize(NY).tz_convert("UTC").tz_localize(None).values
    late = np.asarray((ny.day_of_week == 4) & (ny.hour * 60 + ny.minute >= 16 * 60 + 45))

    R = {(s, g): np.full(N, np.nan) for s in STOPS for g in TARGETS}
    when = {k: np.full(N, np.datetime64("NaT", "ns"), T.dtype) for k in R}
    mfe = {s: np.full(N, np.nan) for s in STOPS}
    mae = {k: np.full(N, np.nan) for k in R}
    fixed = {g: trades[g.lower()].to_numpy(float) if g.lower() in trades else np.full(N, np.nan)
             for g in TARGETS[3:]}
    for i, tr in enumerate(trades.itertuples(index=False)):
        if late[i]:
            continue
        d, r, price = tr.d, tr.row, tr.d * tr.price
        xo, xh, xl, xc = X[d]
        day = T[r] + np.timedelta64(MAX_HOLD_HOURS, "h")
        end = int(np.searchsorted(T, min(day, friday[i])))
        k = None  # time exit as (row, price)
        if end < n:
            if day < friday[i] and T[end] < friday[i]:
                k = end, xo[end] - 0.5 * sp[end]
            else:
                k = end - 1, xc[end - 1] - 0.5 * sp[end - 1]
        hi, lo = xh[r:end], xl[r:end]
        skip = 0 if tr.at_open else 1  # a mid-minute limit fill cannot claim that minute's high
        for s in STOPS:
            stop = d * getattr(tr, "stop_" + s)
            risk = price - stop
            if not (risk > 0 and tr.sp <= 0.2 * risk):
                continue
            i_s = _first(lo <= stop)
            fav = hi[skip:i_s if i_s >= 0 else len(hi)]
            mfe[s][i] = max(fav.max() - price, 0) / risk if len(fav) else 0.0
            for g in TARGETS:
                if g in fixed:
                    target = d * fixed[g][i]
                    if not target - price >= risk:
                        continue
                else:
                    target = price + int(g[0]) * risk
                i_t = _first(hi[skip:] >= target)
                if i_s >= 0 and (i_t < 0 or i_s <= i_t + skip):
                    row = r + i_s
                    seen, at = i_s, min(stop, xo[row])
                    out = at - 0.5 * sp[row]
                elif i_t >= 0:
                    row, out = r + skip + i_t, target
                    seen, at = skip + i_t + 1, price
                elif k:
                    row, out = k
                    seen, at = row + 1 - r if row < end else end - r, out + 0.5 * sp[row]
                else:
                    continue  # data ends before the trade does
                R[s, g][i] = (out - price) / risk
                when[s, g][i] = T[row]
                mae[s, g][i] = max(price - min(at, lo[:seen].min(initial=at)), 0) / risk
    new = {f"R_{s}_{g}": v for (s, g), v in R.items()}
    new.update({f"x_{s}_{g}": v for (s, g), v in when.items()})
    new.update({f"mfe_{s}": v for s, v in mfe.items()})
    new.update({f"mae_R_{s}_{g}": v for (s, g), v in mae.items()})
    return trades.assign(**new)
