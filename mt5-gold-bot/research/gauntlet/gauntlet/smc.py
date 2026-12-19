"""Strategy A v1 (SMC / original ICT school): signal state machine + M1 order engine.

Every rule follows the frozen interpretations in specs/smc_a_v1.json:
H4 close-break trend and premium/discount, Asia/PDH-PDL sweep on 5m, MSS within 12 bars,
FVG limit at the near edge until the session ends, stop beyond the sweep extreme + buffer,
target = opposite liquidity >= 2R (two readings), split + break-even, 2 setups/day,
stop after 2 losses/day, Friday close. Signals use 5m/H1/H4 bars resampled from M1 bid;
fills and exits use M1 bid plus the real spread (ask = bid + spread).

Output rows use the basket engine's 10 columns (engine.COLS) so stats() works unchanged:
open_i, close_i, side, n_orders, lots, pnl, mae, reason, avg (entry), cost.
"""
from __future__ import annotations

import copy
import datetime as dt
from zoneinfo import ZoneInfo

import numpy as np
from numba import njit

from .engine import stats
from .market import Market, masks, resample

NY = ZoneInfo("America/New_York")
VETO = ("placed", "no_mss", "no_fvg", "trend", "pd", "sl_nonpos", "sl_max", "rcost", "tp", "busy",
        "caps", "late")
EXIT = {1: "tp", 2: "sl", 3: "be", 4: "friday", 5: "end", 6: "tp+be"}
AH = 160  # max active H1 pivots per side (5 days of H1 fractals is far below this)

BASE_PARAMS = {"buffer": 0.0, "buffer_pct": 0.0, "max_sl": 0.0, "max_sl_pct": 0.0, "split_sl": 0.0,
               "min_rr": 2.0, "rcost": 0.10, "mss_window": 12, "fractal_n": 2, "slip": None}
SYMBOL_PARAMS = {
    "XAUUSD": {"buffer": 1.5, "max_sl": 10.0, "split_sl": 5.0},
    # buffer_pct is set from the BTC reference price (30 $ today) when the spec is built
    "BTCUSD": {"max_sl_pct": 0.003, "slip": 5.0},
}
# filter switches (ablation); names differ from the params so variant() is unambiguous
# repair-round options (absent from frozen specs; these defaults reproduce the frozen reading)
REPAIR_PARAMS = {"sweep_bars": 1, "lvl_london": False, "lvl_h1": False, "fvg_after": 0, "pd_level": 0.5,
                 "h1_days": 5.0, "entry_depth": 0.0}
# tp_mode: lit = nearest liquidity must be >= min_rr; skip = first liquidity >= min_rr;
# fixed = a liquidity level >= min_rr must exist (permission), the target is min_rr x stop
TP_MODES = {"lit": 0, "skip": 1, "fixed": 2}
USE_ALL = {"trend": True, "pd": True, "rcost_gate": True, "sl_gate": True, "caps": True, "news": True}


def make_spec(symbol: str, tp_mode: str = "lit", be: bool = False, days: str = "weekdays",
              cost_mode: str = "literal", inducement: bool = False, ref_price: float | None = None,
              **over) -> dict:
    p = dict(BASE_PARAMS, **SYMBOL_PARAMS[symbol])
    if symbol == "BTCUSD":
        if not ref_price:
            raise ValueError("BTC needs ref_price for the 30 $ buffer")
        p["buffer_pct"] = round(30.0 / ref_price, 8)
    p.update(over)
    return {"family": "smc_a", "symbol": symbol, "tp_mode": tp_mode, "be": bool(be), "days": days,
            "cost_mode": cost_mode, "inducement": bool(inducement), "params": p, "use": dict(USE_ALL),
            "tf": 1}


# ------------------------------------------------------------------ clocks and bars

def ny_clock(t: np.ndarray):
    """NY wall-clock minute of day, day id and weekday (Mon=0) for UTC epoch seconds.
    The UTC offset is constant inside each UTC hour (DST switches at 06/07 UTC)."""
    ti = t.astype(np.int64)
    hours = ti // 3600
    uh, inv = np.unique(hours, return_inverse=True)
    off = np.array([dt.datetime.fromtimestamp(int(x) * 3600, NY).utcoffset().total_seconds()
                    for x in uh], dtype=np.int64)
    loc = ti + off[inv]
    day = loc // 86400
    return (loc % 86400) // 60, day, (day + 3) % 7


@njit(cache=True)
def asof_fractals(h, l, n):
    """Level of the last strict fractal high / low (n bars each side) confirmed by the
    close of the previous bar, i.e. known when each bar opens."""
    m = len(h)
    fh = np.full(m, np.nan)
    fl = np.full(m, np.nan)
    lh = np.nan
    ll = np.nan
    for j in range(m):
        q = j - 1 - n
        if q - n >= 0:
            ish = True
            isl = True
            for r in range(1, n + 1):
                if not (h[q] > h[q - r] and h[q] > h[q + r]):
                    ish = False
                if not (l[q] < l[q - r] and l[q] < l[q + r]):
                    isl = False
            if ish:
                lh = h[q]
            if isl:
                ll = l[q]
        fh[j] = lh
        fl[j] = ll
    return fh, fl


@njit(cache=True)
def h4_state(h, l, c, n):
    """Trend (+1/-1/0) and last confirmed swing high/low after each H4 bar closes.
    Trend flips on a CLOSE beyond the last confirmed swing; wicks do not count."""
    m = len(c)
    tr = np.zeros(m, np.int64)
    sh = np.full(m, np.nan)
    sl = np.full(m, np.nan)
    lh = np.nan
    ll = np.nan
    state = 0
    for k in range(m):
        q = k - n
        if q - n >= 0:
            ish = True
            isl = True
            for r in range(1, n + 1):
                if not (h[q] > h[q - r] and h[q] > h[q + r]):
                    ish = False
                if not (l[q] < l[q - r] and l[q] < l[q + r]):
                    isl = False
            if ish:
                lh = h[q]
            if isl:
                ll = l[q]
        if not np.isnan(lh) and c[k] > lh:
            state = 1
        elif not np.isnan(ll) and c[k] < ll:
            state = -1
        tr[k] = state
        sh[k] = lh
        sl[k] = ll
    return tr, sh, sl


def _h1_pivots(m: Market, n: int = 2):
    hb = resample(m, 60)
    h, l, t = hb.h, hb.l, hb.t
    if len(h) < 2 * n + 1:
        e = np.empty(0)
        return e, e, e, e, e, e
    q = np.arange(n, len(h) - n)
    ish = np.ones(len(q), bool)
    isl = np.ones(len(q), bool)
    for r in range(1, n + 1):
        ish &= (h[q] > h[q - r]) & (h[q] > h[q + r])
        isl &= (l[q] < l[q - r]) & (l[q] < l[q + r])
    qh, ql = q[ish], q[isl]
    return (h[qh], t[qh + n] + 3600.0, t[qh].astype(float),
            l[ql], t[ql + n] + 3600.0, t[ql].astype(float))


def _daily_levels(m: Market, nymin, nyday):
    """Per M1 bar: Asia H/L (NY 20:00-24:00 of the previous NY day), PDH/PDL (previous UTC
    day, a Sunday stub of < 6 h merged into Monday), London H/L (02:00-05:00 NY today, from
    05:00). NaN where unknown."""
    t = m.t.astype(np.int64)
    ud = t // 86400
    uniq, counts = np.unique(ud, return_counts=True)
    key = uniq.copy()
    stub = ((uniq + 3) % 7 == 6) & (counts < 360)
    key[stub] = uniq[stub] + 1
    gkey = key[np.searchsorted(uniq, ud)]
    newg = np.r_[True, gkey[1:] != gkey[:-1]]
    gs = np.flatnonzero(newg)
    dh = np.maximum.reduceat(m.h, gs)
    dl = np.minimum.reduceat(m.l, gs)
    gi = np.cumsum(newg) - 1
    pdh = np.where(gi > 0, dh[np.maximum(gi - 1, 0)], np.nan)
    pdl = np.where(gi > 0, dl[np.maximum(gi - 1, 0)], np.nan)

    d0 = int(nyday.min())
    e = (nyday - d0).astype(np.int64)
    nd = int(e.max()) + 2

    def window_hl(sel):
        hi = np.full(nd, -np.inf)
        lo = np.full(nd, np.inf)
        np.maximum.at(hi, e[sel], m.h[sel])
        np.minimum.at(lo, e[sel], m.l[sel])
        hi[np.isinf(hi)] = np.nan
        lo[np.isinf(lo)] = np.nan
        return hi, lo

    ah, al = window_hl(nymin >= 20 * 60)
    asia_hi = np.where(e >= 1, ah[np.maximum(e - 1, 0)], np.nan)
    asia_lo = np.where(e >= 1, al[np.maximum(e - 1, 0)], np.nan)
    lh, ll = window_hl((nymin >= 120) & (nymin < 300))
    ldn_hi = np.where(nymin >= 300, lh[e], np.nan)
    ldn_lo = np.where(nymin >= 300, ll[e], np.nan)
    return np.vstack([asia_hi, asia_lo, pdh, pdl, ldn_hi, ldn_lo])


def prepare(m: Market) -> dict:
    """Everything that does not depend on the spec's parameters (cached per market)."""
    if "smc_prep" in m.meta:
        return m.meta["smc_prep"]
    nymin, nyday, nydow = ny_clock(m.t)
    key = m.t.astype(np.int64) // 300
    newb = np.r_[True, key[1:] != key[:-1]]
    k5 = np.cumsum(newb) - 1
    i5f = np.flatnonzero(newb)
    i5l = np.r_[i5f[1:], len(key)] - 1
    b5 = resample(m, 5)
    lv = _daily_levels(m, nymin, nyday)[:, i5f]
    b4 = resample(m, 240)
    tr4, sh4, sl4 = h4_state(b4.h, b4.l, b4.c, 2)
    tc5 = b5.t + 300.0
    idx = np.searchsorted(b4.t + 14400.0, tc5, side="right") - 1
    ok = idx >= 0
    trend5 = np.where(ok, tr4[np.maximum(idx, 0)], 0).astype(np.int64)
    sh5 = np.where(ok, sh4[np.maximum(idx, 0)], np.nan)
    sl5 = np.where(ok, sl4[np.maximum(idx, 0)], np.nan)
    block, _ = masks(m, {"rollover_guard": False, "news_guard": True, "spike_atr": 4.0,
                         "max_spread": 1e12})
    prep = dict(nymin=nymin.astype(np.int64), nyday=nyday.astype(np.int64), nydow=nydow.astype(np.int64),
                k5=k5.astype(np.int64), i5f=i5f.astype(np.int64), i5l=i5l.astype(np.int64),
                o5=b5.o, h5=b5.h, l5=b5.l, c5=b5.c, tc5=tc5, m5min=nymin[i5f].astype(np.int64),
                m5day=nyday[i5f].astype(np.int64), m5dow=nydow[i5f].astype(np.int64), lv=lv,
                trend5=trend5, sh5=sh5, sl5=sl5, piv=_h1_pivots(m), block=block.astype(np.int8))
    m.meta["smc_prep"] = prep
    return prep


# ------------------------------------------------------------------ the engine

@njit(cache=True)
def _simulate(o, h, l, c, spr, k5, nymin, nyday, nydow, block,
              i5l, h5, l5, c5, tc5, m5min, m5day, m5dow, fl5, fh5, lv, trend5, sh5, sl5,
              ph_l, ph_c, ph_p, pl_l, pl_c, pl_p,
              buffer, buffer_pct, max_sl, max_sl_pct, split_sl, rcost, min_rr, tp_mode, be,
              mss_window, lot, qty, slip, days_all, friday_close,
              u_trend, u_pd, u_rcost, u_maxsl, u_caps, u_news, delay, inducement,
              sweep_bars, lvl_london, lvl_h1, fvg_after, pd_level, h1_days, entry_depth):
    n = len(c)
    n5 = len(c5)
    cap = n5 // 12 + 1000
    rec = np.zeros((cap, 10))
    rmul = np.zeros(cap)
    nrec = 0
    veto = np.zeros(12, np.int64)
    slog = np.zeros((cap, 10))  # 5m idx, side, limit, sl, tp1, dist, filled, trend, tp2, split
    ns = 0
    lvl_cur = np.full(6, np.nan)
    lvl_cons = np.zeros(6, np.bool_)
    sw_on = np.zeros(2, np.bool_)
    sw_bar = np.zeros(2, np.int64)
    sw_ext = np.zeros(2)
    sw_ses = np.zeros(2, np.int64)
    sw_day = np.zeros(2, np.int64)
    sw_lvl = np.zeros(2)
    sw_rec = np.zeros(2, np.bool_)
    sw_mss = np.full(2, -1, np.int64)
    ahl = np.zeros(AH)
    ahp = np.zeros(AH)
    ahc = np.zeros(AH)
    nah = 0
    all_ = np.zeros(AH)
    alp = np.zeros(AH)
    alc = np.zeros(AH)
    nal = 0
    php = 0
    plp = 0
    cand = np.zeros(6 + 2 * AH)

    pend = False
    p_side = 0
    p_px = 0.0
    p_sl = 0.0
    p_tp1 = 0.0
    p_tp2 = 0.0
    p_split = False
    p_end = 0
    p_start = 0
    p_day = 0
    p_from = 0
    p_dist = 0.0
    p_arm = True
    p_ind = np.nan
    p_mss = 0
    p_sid = 0

    pos = False
    s_side = 0
    s_ent = 0.0
    s_sl = 0.0
    s_tp1 = 0.0
    s_tp2 = 0.0
    s_o1 = False
    s_o2 = False
    s_n = 0
    s_open = 0
    s_mae = 0.0
    s_cost = 0.0
    s_pnl = 0.0
    s_risk = 0.0
    s_dist = 0.0
    s_be = False
    s_tp_hit = False
    s_stop_be = False
    s_stop_loss = False

    cur_day = -1
    nfill = 0
    nloss = 0
    for i in range(n):
        if nyday[i] != cur_day:
            cur_day = nyday[i]
            nfill = 0
            nloss = 0
        # ================= the 5m bar that just closed (known before bar i opens)
        if i > 0 and k5[i] != k5[i - 1]:
            j = k5[i - 1]
            tcl = tc5[j]
            mm = m5min[j]
            # inducement arming for a waiting order (variant)
            if pend and not p_arm and j >= p_mss + 2:
                q = j - 1
                if p_side == -1:
                    if not np.isnan(p_ind) and h5[j] > p_ind:
                        p_arm = True
                    elif h5[q] > h5[q - 1] and h5[q] > h5[j] and h5[q] < p_px:
                        p_ind = h5[q]
                else:
                    if not np.isnan(p_ind) and l5[j] < p_ind:
                        p_arm = True
                    elif l5[q] < l5[q - 1] and l5[q] < l5[j] and l5[q] > p_px:
                        p_ind = l5[q]
            # level instances and their first penetration
            for k in range(6):
                v = lv[k, j]
                same = (v == lvl_cur[k]) or (np.isnan(v) and np.isnan(lvl_cur[k]))
                if not same:
                    lvl_cur[k] = v
                    lvl_cons[k] = False
            ses = 0
            if mm >= 90 and mm < 300:
                ses = 1
            elif mm >= 390 and mm < 600:
                ses = 2
            if (not days_all) and m5dow[j] >= 5:
                ses = 0
            # outermost level first taken by this bar inside a sweep window (-inf / +inf: none)
            pen_b = -np.inf
            pen_u = np.inf
            for m3 in range(3):
                k = 2 * m3
                v = lvl_cur[k]
                if not np.isnan(v) and not lvl_cons[k] and h5[j] > v:
                    lvl_cons[k] = True
                    if ses > 0 and (k < 4 or (lvl_london and ses == 2)) and v > pen_b:
                        pen_b = v
                k = 2 * m3 + 1
                v = lvl_cur[k]
                if not np.isnan(v) and not lvl_cons[k] and l5[j] < v:
                    lvl_cons[k] = True
                    if ses > 0 and (k < 5 or (lvl_london and ses == 2)) and v < pen_u:
                        pen_u = v
            # H1 pivot pools: add confirmed, drop consumed or older than 5 days
            while php < len(ph_l) and ph_c[php] <= tcl:
                if nah < AH:
                    ahl[nah] = ph_l[php]
                    ahp[nah] = ph_p[php]
                    ahc[nah] = ph_c[php]
                    nah += 1
                php += 1
            while plp < len(pl_l) and pl_c[plp] <= tcl:
                if nal < AH:
                    all_[nal] = pl_l[plp]
                    alp[nal] = pl_p[plp]
                    alc[nal] = pl_c[plp]
                    nal += 1
                plp += 1
            if lvl_h1 and ses > 0:
                # an H1 swing known before this bar opened and taken by it is a liquidity raid
                for q in range(nah):
                    if ahc[q] <= tcl - 300.0 and h5[j] > ahl[q] and ahl[q] > pen_b:
                        pen_b = ahl[q]
                for q in range(nal):
                    if alc[q] <= tcl - 300.0 and l5[j] < all_[q] and all_[q] < pen_u:
                        pen_u = all_[q]
            w = 0
            for q in range(nah):
                if ahp[q] >= tcl - h1_days * 86400.0 and not (h5[j] > ahl[q]):
                    ahl[w] = ahl[q]
                    ahp[w] = ahp[q]
                    ahc[w] = ahc[q]
                    w += 1
            nah = w
            w = 0
            for q in range(nal):
                if alp[q] >= tcl - h1_days * 86400.0 and not (l5[j] < all_[q]):
                    all_[w] = all_[q]
                    alp[w] = alp[q]
                    alc[w] = alc[q]
                    w += 1
            nal = w
            # sweep state: a raid must close back inside within sweep_bars 5m bars
            # (sweep_bars = 1: the raiding bar itself, the frozen reading)
            for d in range(2):
                pv = pen_b if d == 0 else pen_u
                newpen = pv > -np.inf if d == 0 else pv < np.inf
                ext_now = h5[j] if d == 0 else l5[j]
                back = (c5[j] < pv) if d == 0 else (c5[j] > pv)
                if newpen and (sweep_bars > 1 or back):
                    if sw_on[d] and not sw_rec[d]:
                        if (d == 0 and pv > sw_lvl[d]) or (d == 1 and pv < sw_lvl[d]):
                            sw_lvl[d] = pv          # the same raid takes a further level
                    else:
                        if sw_on[d]:
                            veto[1] += 1            # replaced before any shift
                        sw_on[d] = True
                        sw_bar[d] = j
                        sw_lvl[d] = pv
                        sw_ext[d] = ext_now
                        sw_rec[d] = False
                        sw_mss[d] = -1
                        sw_ses[d] = ses
                        sw_day[d] = m5day[j]
                elif sw_on[d] and ((d == 0 and h5[j] > sw_ext[d]) or (d == 1 and l5[j] < sw_ext[d])):
                    sw_ext[d] = ext_now
                    if sw_mss[d] >= 0:
                        sw_on[d] = False            # new extreme after the shift: structure failed
                        veto[2] += 1
                        continue
                if sw_on[d] and not sw_rec[d]:
                    if (d == 0 and c5[j] < sw_lvl[d]) or (d == 1 and c5[j] > sw_lvl[d]):
                        sw_rec[d] = True
                    elif j - sw_bar[d] + 1 >= sweep_bars:
                        sw_on[d] = False            # the breakout held: not a sweep
            # market structure shift -> FVG -> filters -> order
            for d in range(2):
                if not sw_on[d] or not sw_rec[d] or sw_bar[d] == j:
                    continue
                if sw_mss[d] < 0:
                    if j - sw_bar[d] > mss_window:
                        sw_on[d] = False
                        veto[1] += 1
                        continue
                    lvl = fl5[j] if d == 0 else fh5[j]
                    if np.isnan(lvl):
                        continue
                    if (d == 0 and not (c5[j] < lvl)) or (d == 1 and not (c5[j] > lvl)):
                        continue
                    sw_mss[d] = j
                side = -1 if d == 0 else 1
                s = sw_bar[d]
                P = np.nan
                for k in range(j, s + 1, -1):
                    if d == 0:
                        if l5[k - 2] > h5[k]:
                            near = h5[k]
                            ok = True
                            for q in range(k + 1, j + 1):
                                if h5[q] >= near:
                                    ok = False
                                    break
                            if ok:
                                # entry_depth 0 = near edge (frozen); 0.5 = consequent encroachment
                                P = near + entry_depth * (l5[k - 2] - near)
                                break
                    else:
                        if h5[k - 2] < l5[k]:
                            near = l5[k]
                            ok = True
                            for q in range(k + 1, j + 1):
                                if l5[q] <= near:
                                    ok = False
                                    break
                            if ok:
                                P = near - entry_depth * (near - h5[k - 2])
                                break
                if np.isnan(P):
                    if j - sw_mss[d] < fvg_after:
                        continue                    # wait for a gap after the shift
                    sw_on[d] = False
                    veto[2] += 1
                    continue
                sw_on[d] = False
                if u_trend and trend5[j] != side:
                    veto[3] += 1
                    continue
                if u_pd:
                    # pd_level 0.5 = the range midpoint (frozen); 0.62 = ICT optimal-trade-entry depth
                    lo_ = sl5[j] + pd_level * (sh5[j] - sl5[j])
                    hi_ = sh5[j] - pd_level * (sh5[j] - sl5[j])
                    if np.isnan(lo_) or (side == -1 and not (P > lo_)) or (side == 1 and not (P < hi_)):
                        veto[4] += 1
                        continue
                bufv = buffer if buffer_pct <= 0 else buffer_pct * P
                SL = sw_ext[d] + bufv if side == -1 else sw_ext[d] - bufv
                dist = (SL - P) if side == -1 else (P - SL)
                if dist <= 0:
                    veto[5] += 1
                    continue
                msl = max_sl if max_sl_pct <= 0 else max_sl_pct * P
                if u_maxsl and dist > msl:
                    veto[6] += 1
                    continue
                if u_rcost and spr[i5l[j]] > rcost * dist:
                    veto[7] += 1
                    continue
                nc = 0
                if side == -1:
                    for k in (1, 3, 5):
                        if k == 5 and sw_ses[d] != 2:
                            continue
                        v = lvl_cur[k]
                        if not np.isnan(v) and not lvl_cons[k] and v < P:
                            cand[nc] = v
                            nc += 1
                    for q in range(nal):
                        if all_[q] < P:
                            cand[nc] = all_[q]
                            nc += 1
                else:
                    for k in (0, 2, 4):
                        if k == 4 and sw_ses[d] != 2:
                            continue
                        v = lvl_cur[k]
                        if not np.isnan(v) and not lvl_cons[k] and v > P:
                            cand[nc] = v
                            nc += 1
                    for q in range(nah):
                        if ahl[q] > P:
                            cand[nc] = ahl[q]
                            nc += 1
                tp1 = np.nan
                tp2 = np.nan
                if nc > 0:
                    dd = np.abs(cand[:nc] - P)
                    order = np.argsort(dd)
                    need = min_rr * dist
                    first = -1
                    if tp_mode == 0:
                        if dd[order[0]] >= need:
                            first = 0
                    else:
                        for q in range(nc):
                            if dd[order[q]] >= need:
                                first = q
                                break
                    if first >= 0:
                        if tp_mode == 2:
                            tp1 = P - need if side == -1 else P + need
                        else:
                            tp1 = cand[order[first]]
                            for q in range(first + 1, nc):
                                if dd[order[q]] > dd[order[first]] + 1e-9:
                                    tp2 = cand[order[q]]
                                    break
                if np.isnan(tp1):
                    veto[8] += 1
                    continue
                if pend or pos:
                    veto[9] += 1
                    continue
                if u_caps and (nfill >= 2 or nloss >= 2):
                    veto[10] += 1
                    continue
                end = 300 if sw_ses[d] == 1 else 600
                if m5day[j] != sw_day[d] or mm + 5 >= end:
                    veto[11] += 1
                    continue
                pend = True
                p_side = side
                p_px = P
                p_sl = SL
                p_tp1 = tp1
                p_tp2 = tp2
                p_split = split_sl > 0 and dist <= split_sl and not np.isnan(tp2)
                p_end = end
                p_start = 120 if sw_ses[d] == 1 else 420
                p_day = sw_day[d]
                p_from = i + delay
                p_dist = dist
                p_mss = j
                p_arm = not inducement
                p_ind = np.nan
                veto[0] += 1
                if ns < cap:
                    slog[ns, 0] = j
                    slog[ns, 1] = side
                    slog[ns, 2] = P
                    slog[ns, 3] = SL
                    slog[ns, 4] = tp1
                    slog[ns, 5] = dist
                    slog[ns, 7] = trend5[j]
                    slog[ns, 8] = tp2
                    slog[ns, 9] = 1.0 if p_split else 0.0
                    p_sid = ns
                    ns += 1
        # ================= Friday close (21:00 Cairo = 14:00 NY)
        fri = friday_close and nydow[i] == 4 and nymin[i] >= 840
        if fri and pend:
            pend = False
        if fri and pos:
            nopen = (1 if s_o1 else 0) + (1 if s_o2 else 0)
            if s_side == -1:
                px = o[i] + spr[i]
                s_pnl += (s_ent - px) * qty * nopen
                s_cost += spr[i] * qty * nopen
            else:
                px = o[i]
                s_pnl += (px - s_ent) * qty * nopen
            rec[nrec, 0] = s_open
            rec[nrec, 1] = i
            rec[nrec, 2] = s_side
            rec[nrec, 3] = s_n
            rec[nrec, 4] = lot * s_n
            rec[nrec, 5] = s_pnl
            rec[nrec, 6] = min(s_mae, s_pnl)
            rec[nrec, 7] = 4
            rec[nrec, 8] = s_ent
            rec[nrec, 9] = s_cost
            rmul[nrec] = s_pnl / s_risk
            nrec += 1
            if s_pnl < -0.1 * s_risk:
                nloss += 1
            pos = False
        # ================= pending limit order
        if pend:
            if nyday[i] != p_day or nymin[i] >= p_end:
                pend = False
            elif (i >= p_from and p_arm and nymin[i] >= p_start and not (u_news and block[i] == 1)
                  and not (nymin[i] >= 500 and nymin[i] < 525)):
                filled = False
                fpx = 0.0
                if p_side == -1:
                    if h[i] >= p_px:
                        filled = True
                        fpx = o[i] if o[i] >= p_px else p_px
                else:
                    if l[i] + spr[i] <= p_px:
                        filled = True
                        ao = o[i] + spr[i]
                        fpx = ao if ao <= p_px else p_px
                if filled:
                    pend = False
                    pos = True
                    s_side = p_side
                    s_ent = fpx
                    s_sl = p_sl
                    s_tp1 = p_tp1
                    s_tp2 = p_tp2
                    s_n = 2 if p_split else 1
                    s_o1 = True
                    s_o2 = p_split
                    s_open = i
                    s_mae = 0.0
                    s_pnl = 0.0
                    s_cost = spr[i] * qty * s_n if p_side == 1 else 0.0
                    s_dist = p_dist
                    s_risk = p_dist * qty * s_n
                    s_be = False
                    s_tp_hit = False
                    s_stop_be = False
                    s_stop_loss = False
                    nfill += 1
                    slog[p_sid, 6] = 1
        # ================= open position (on the fill bar only the stop can trigger)
        if pos:
            fb = i == s_open
            if s_side == -1:
                xo = o[i] + spr[i]
                xh = h[i] + spr[i]
                xl = l[i] + spr[i]
                adverse = xh - s_ent
                favour = s_ent - xl
            else:
                xo = o[i]
                xh = h[i]
                xl = l[i]
                adverse = s_ent - xl
                favour = xh - s_ent
            nopen = (1 if s_o1 else 0) + (1 if s_o2 else 0)
            fl_now = s_pnl - adverse * qty * nopen
            if fl_now < s_mae:
                s_mae = fl_now
            move_be = False
            hit_sl = (xh >= s_sl) if s_side == -1 else (xl <= s_sl)
            if hit_sl:
                if s_side == -1:
                    px = max(s_sl, xo) + slip
                    s_pnl += (s_ent - px) * qty * nopen
                    s_cost += (spr[i] + slip) * qty * nopen
                else:
                    px = min(s_sl, xo) - slip
                    s_pnl += (px - s_ent) * qty * nopen
                    s_cost += slip * qty * nopen
                if abs(s_sl - s_ent) < 1e-12:
                    s_stop_be = True
                else:
                    s_stop_loss = True
                s_o1 = False
                s_o2 = False
            elif not fb:
                if s_o1:
                    hit1 = (xl <= s_tp1) if s_side == -1 else (xh >= s_tp1)
                    if hit1:
                        if s_side == -1:
                            px = xo if xo <= s_tp1 else s_tp1
                            s_pnl += (s_ent - px) * qty
                            s_cost += spr[i] * qty
                        else:
                            px = xo if xo >= s_tp1 else s_tp1
                            s_pnl += (px - s_ent) * qty
                        s_o1 = False
                        s_tp_hit = True
                        if s_o2:
                            move_be = True
                if s_o2:
                    hit2 = (xl <= s_tp2) if s_side == -1 else (xh >= s_tp2)
                    if hit2:
                        if s_side == -1:
                            px = xo if xo <= s_tp2 else s_tp2
                            s_pnl += (s_ent - px) * qty
                            s_cost += spr[i] * qty
                        else:
                            px = xo if xo >= s_tp2 else s_tp2
                            s_pnl += (px - s_ent) * qty
                        s_o2 = False
                        s_tp_hit = True
                if be and not s_be and favour >= s_dist:
                    move_be = True
                    s_be = True
            if move_be and (s_o1 or s_o2):
                s_sl = s_ent
            if not s_o1 and not s_o2:
                reason = 2
                if s_tp_hit and (s_stop_be or s_stop_loss):
                    reason = 6
                elif s_tp_hit:
                    reason = 1
                elif s_stop_be:
                    reason = 3
                rec[nrec, 0] = s_open
                rec[nrec, 1] = i
                rec[nrec, 2] = s_side
                rec[nrec, 3] = s_n
                rec[nrec, 4] = lot * s_n
                rec[nrec, 5] = s_pnl
                rec[nrec, 6] = min(s_mae, s_pnl)
                rec[nrec, 7] = reason
                rec[nrec, 8] = s_ent
                rec[nrec, 9] = s_cost
                rmul[nrec] = s_pnl / s_risk
                nrec += 1
                if s_pnl < -0.1 * s_risk:
                    nloss += 1
                pos = False
    if pos:
        nopen = (1 if s_o1 else 0) + (1 if s_o2 else 0)
        i = n - 1
        if s_side == -1:
            px = c[i] + spr[i]
            s_pnl += (s_ent - px) * qty * nopen
            s_cost += spr[i] * qty * nopen
        else:
            px = c[i]
            s_pnl += (px - s_ent) * qty * nopen
        rec[nrec, 0] = s_open
        rec[nrec, 1] = i
        rec[nrec, 2] = s_side
        rec[nrec, 3] = s_n
        rec[nrec, 4] = lot * s_n
        rec[nrec, 5] = s_pnl
        rec[nrec, 6] = min(s_mae, s_pnl)
        rec[nrec, 7] = 5
        rec[nrec, 8] = s_ent
        rec[nrec, 9] = s_cost
        rmul[nrec] = s_pnl / s_risk
        nrec += 1
    return rec[:nrec], rmul[:nrec], veto, slog[:ns]


def run_smc(spec: dict, m: Market, account: dict, *, spread_mult: float = 1.0, slip_mult: float = 1.0,
            delay: int = 0):
    """Backtest Strategy A on one M1 market. Returns (rows, stats, extra)."""
    if m.tf != 1:
        raise ValueError("the SMC engine runs on M1 data")
    pr = prepare(m)
    p = spec["params"]
    u = spec["use"]
    n_frac = int(p["fractal_n"])
    fh5, fl5 = asof_fractals(pr["h5"], pr["l5"], n_frac)
    diag = spec.get("cost_mode") == "diagnostic"
    spr = np.zeros(len(m)) if diag else m.spr * spread_mult
    slip = (account.get("slip", 0.05) if p.get("slip") is None else p["slip"]) * slip_mult
    if diag:
        slip = 0.0
    piv = pr["piv"]
    days_all = spec.get("days", "weekdays") == "all"
    rows, rmul, veto, slog = _simulate(
        m.o, m.h, m.l, m.c, spr, pr["k5"], pr["nymin"], pr["nyday"], pr["nydow"], pr["block"],
        pr["i5l"], pr["h5"], pr["l5"], pr["c5"], pr["tc5"], pr["m5min"], pr["m5day"], pr["m5dow"],
        fl5, fh5, pr["lv"], pr["trend5"], pr["sh5"], pr["sl5"], *piv,
        float(p["buffer"]), float(p["buffer_pct"]), float(p["max_sl"]), float(p["max_sl_pct"]),
        float(p["split_sl"]), float(p["rcost"]), float(p["min_rr"]), TP_MODES[spec["tp_mode"]],
        bool(spec["be"]), int(p["mss_window"]), float(account["lot"]), float(account["lot"] * m.contract),
        float(slip), days_all, not days_all,
        bool(u["trend"]), bool(u["pd"]), bool(u["rcost_gate"] and not diag), bool(u["sl_gate"]), bool(u["caps"]),
        bool(u["news"]), int(delay), bool(spec.get("inducement", False)),
        int(p.get("sweep_bars", 1)), bool(p.get("lvl_london", False)), bool(p.get("lvl_h1", False)),
        int(p.get("fvg_after", 0)), float(p.get("pd_level", 0.5)), float(p.get("h1_days", 5.0)),
        float(p.get("entry_depth", 0.0)))
    st = stats(rows, account["equity"])
    extra = {"r": rmul, "veto": dict(zip(VETO, veto.tolist())), "setups": slog,
             "exits": {EXIT[k]: int((rows[:, 7] == k).sum()) for k in EXIT} if len(rows) else {}}
    st.update(r_stats(rmul))
    return rows, st, extra


def r_stats(r: np.ndarray) -> dict:
    if not len(r):
        return {"avg_r": 0.0, "sum_r": 0.0, "win_r": 0.0}
    return {"avg_r": float(r.mean()), "sum_r": float(r.sum()), "win_r": float((r > 0).mean())}


def variant(spec: dict, **kw) -> dict:
    s = copy.deepcopy(spec)
    for k, v in kw.items():
        if k in s["params"] and k in s["use"]:
            raise KeyError(f"ambiguous variant key {k}")
        if k in s["params"] or k in REPAIR_PARAMS:
            s["params"][k] = v
        elif k in s["use"]:
            s["use"][k] = v
        else:
            s[k] = v
    return s
