"""Straddle + grid recovery (martingale) engine, numba. DIAGNOSTIC ONLY.

Nothing built on this module can be promoted: gate G0 rejects lots that grow with depth.
It exists to measure what a grid-recovery EA does to an account (see specs/goldtrap_v1.json).

Rules, extending engine.run_basket (same bar conventions, parity-tested):
- Prices are BID OHLC, ask = bid + spread. `slip` is paid on every fill, commission per lot.
- mode 0 "single": BuyStop at ask + D and SellStop at bid - D, one cancels the other. A new
  straddle goes in at the open of the bar after the previous basket closed.
- mode 1 "dual": the buy side and the sell side each run their own stop order and basket on
  one shared account (two one-sided EAs on two charts).
- mode 2 "sig": market entry at the next open from a signal array (parity with run_basket).
- Same-direction adds: PipStep S1 for the first n1 adds, S2 after that, at most N orders.
  Lot recursion lot_k = round(lot_{k-1} * m, 0.01), never below 0.01.
- Basket target = volume-weighted breakeven +- T, recomputed after every add.
- Kill switch: the basket is closed when its floating loss reaches X * balance at basket open
  (X <= 0 switches it off). It is checked in the pause window too.
- Margin (lev > 0): lots * contract * price / lev on the larger side. An add that needs more
  than the equity is rejected and retried on later bars. Equity <= so * margin closes
  everything and ends the run (stop-out).
- pause[i] = 1: no straddle is placed and pending orders are removed; open baskets go on.
- `unit[i]` turns today's dollars into the price units of each era and `fac[i]` turns P&L
  back into today's dollars; both are known at the open of bar i and fixed at basket open
  (unit = open / REF_PRICE, fac = REF_PRICE / open). The spread stays in real dollars, as
  zones._today does. With unit = the previous bar's ATR and fac = 1 the distances are ATR
  multiples, as in run_basket.

Order inside a bar:
- A basket that is open at the start of the bar: adverse extreme first (adds, then kill
  switch), then the favourable extreme (target), exactly like run_basket.
- The bar in which a stop order triggers follows the MT5 "1 minute OHLC" path (open, low,
  high, close when the bar closed up; open, high, low, close when it closed down), because
  a stop order fills in the direction of the move. If both sides can fill in one bar the
  path decides, so the side the bar closed against wins.
- A target reached after adds on the same bar fills AT the target: the open came before the
  adds, so it cannot be the exit price. (run_basket fills at the open in that case, which
  flatters it a little; with a lot multiplier it would flatter a lot.)
- An add is skipped when the kill level comes before it.
- Bars where no level can be touched are skipped through a fast path that only updates the
  account curve; it gives the same numbers as walking every bar (walk = 1 turns it off).
- tp_next: 0 = the rules above; 1 = no target check on a bar with adds (sensitivity);
  2 = run_basket's own rules, for the parity test only.
"""
from __future__ import annotations

import numpy as np
from numba import njit, prange

REF_PRICE = 3680.0

# per-side state columns (AVG breakeven, VPP dollars per price unit, INV 1/fac, MRG margin in use)
ACT, K, SUML, SUMLE, LAST, LLOT, FAC, ST1, ST2, TPD, OPEN_I, KUSD, MAE, CST, MXL, AVG, VPP, INV, MRG = range(19)
NST = 19

BCOLS = ("open_i", "close_i", "side", "n_orders", "lots", "pnl", "mae", "reason", "avg", "cost", "max_lot")
REASONS = {1: "tp", 2: "kill", 6: "end", 7: "stopout"}
SUMMARY = ("end_i", "balance", "net", "n", "wins", "gp", "gl", "max_dd", "max_dd_pct", "max_float_loss",
           "max_lots", "max_orders", "min_margin_level", "cost", "kills", "stopout", "ruin",
           "sum_bars", "max_bars", "first_kill", "first_half", "first_stopout", "volume", "worst_basket",
           "min_equity", "eq_end")
NS = len(SUMMARY)


@njit(cache=True)
def next_lot(last, m):
    v = np.floor(last * m * 100.0 + 0.5 + 1e-9) / 100.0
    return v if v >= 0.01 else 0.01


def lot_ladder(m: float, n: int, lot0: float = 0.01) -> list[float]:
    out = [lot0]
    for _ in range(n - 1):
        out.append(float(next_lot(out[-1], m)))
    return out


@njit(cache=True, inline="always")
def _float(st, s, bid, spr_i, comm):
    """Floating P&L of side s in today's dollars with the market at `bid`."""
    if st[s, ACT] == 0.0:
        return 0.0
    if s == 0:
        return st[s, VPP] * (bid - st[s, AVG]) - comm * st[s, SUML]
    return st[s, VPP] * (st[s, AVG] - bid - spr_i * st[s, INV]) - comm * st[s, SUML]


@njit(cache=True, inline="always")
def _margin(st):
    """Margin in use: the larger side counts, the other one is hedged."""
    a = st[0, MRG] if st[0, ACT] else 0.0
    b = st[1, MRG] if st[1, ACT] else 0.0
    return a if a > b else b


@njit(cache=True, inline="always")
def _sync(st, s, contract, lev):
    st[s, AVG] = st[s, SUMLE] / st[s, SUML]
    st[s, VPP] = st[s, SUML] * contract * st[s, FAC]
    st[s, MRG] = st[s, FAC] * st[s, SUMLE] * contract / lev if lev > 0 else 0.0


@njit(cache=True, inline="always")
def _open(st, s, i, px, spr_i, slip, u, f, lot0, S1, S2, T, X, bal, contract, comm, lev):
    st[s, :] = 0.0
    st[s, ACT] = 1.0
    st[s, K] = 1.0
    st[s, SUML] = lot0
    st[s, SUMLE] = lot0 * px
    st[s, LAST] = px
    st[s, LLOT] = lot0
    st[s, FAC] = f
    st[s, INV] = 1.0 / f
    st[s, ST1] = S1 * u
    st[s, ST2] = S2 * u
    st[s, TPD] = T * u
    st[s, OPEN_I] = i
    st[s, KUSD] = X * bal if X > 0 else np.inf
    st[s, MAE] = -comm * lot0
    st[s, CST] = lot0 * contract * (spr_i / f + slip / f if s == 0 else slip / f) * f
    st[s, MXL] = lot0
    _sync(st, s, contract, lev)


@njit(cache=True, inline="always")
def _side(st, s, adv, fav, order, o_i, spr_i, slip, N, n1, m, contract, comm, lev, so, bal, tp_next, out):
    """One bar of one basket. out[0] reason, out[1] exit price, out[2] equity at the adverse
    extreme, out[3] bid price of a stop-out, out[4] lots added, out[5] margin in use at the adverse
    extreme. order 0: adverse then target; 1: target then adverse."""
    f = st[s, FAC]
    sp = spr_i * st[s, INV]
    sr = slip * st[s, INV]
    ask_open = o_i + sp
    out[0] = 0.0
    out[2] = np.inf
    out[4] = 0.0
    out[5] = 0.0

    def_tp = order == 1
    if def_tp:
        if _target(st, s, fav, o_i, sp, sr, False, out):
            return
    k0 = st[s, K]
    # ---- grid adds down (long) or up (short) to the adverse extreme
    while st[s, K] < N:
        step = st[s, ST1] if st[s, K] <= n1 else st[s, ST2]
        if step <= 0:
            break
        if s == 0:
            lvl = st[s, LAST] - step
            if adv + sp > lvl:
                break
            fill = (lvl if ask_open > lvl else ask_open) + sr
            unit_cost = sp + sr
            bid_at = fill - sp
        else:
            lvl = st[s, LAST] + step
            if adv < lvl:
                break
            fill = (lvl if o_i < lvl else o_i) - sr
            unit_cost = sr
            bid_at = fill
        if tp_next != 2 and -_float(st, s, lvl - sp if s == 0 else lvl, spr_i, comm) >= st[s, KUSD]:
            break  # the kill switch fires before the price gets here
        nl = next_lot(st[s, LLOT], m)
        if lev > 0:
            eq = bal + _float(st, 0, bid_at, spr_i, comm) + _float(st, 1, bid_at, spr_i, comm)
            need = f * (st[s, SUMLE] + nl * fill) * contract / lev
            if st[1 - s, ACT] and st[1 - s, MRG] > need:
                need = st[1 - s, MRG]
            if eq < need:
                break  # "not enough money": tried again on the next bar
        st[s, CST] += nl * contract * unit_cost * f
        st[s, K] += 1.0
        st[s, SUML] += nl
        st[s, SUMLE] += nl * fill
        st[s, LLOT] = nl
        st[s, LAST] = lvl
        out[4] += nl
        if nl > st[s, MXL]:
            st[s, MXL] = nl
        _sync(st, s, contract, lev)

    # ---- worst point of this basket on this bar
    pa = _float(st, s, adv, spr_i, comm)
    kill_hit = -pa >= st[s, KUSD]
    kill_px = kill_bid = 0.0
    if kill_hit:
        dist = (st[s, KUSD] - comm * st[s, SUML]) / st[s, VPP]
        kill_px = st[s, AVG] - dist if s == 0 else st[s, AVG] + dist
        kill_bid = kill_px if s == 0 else kill_px - sp
    if pa < st[s, MAE]:
        st[s, MAE] = pa
    eq_adv = bal + pa + _float(st, 1 - s, adv, spr_i, comm)
    out[2] = eq_adv
    # ---- broker stop-out, checked against the kill switch by whichever price comes first
    if lev > 0:
        mg = _margin(st)
        out[5] = mg
        if mg > 0 and eq_adv <= so * mg:
            slope = 0.0
            if st[0, ACT]:
                slope += st[0, VPP]
            if st[1, ACT]:
                slope -= st[1, VPP]
            p = adv + (so * mg - eq_adv) / slope if slope != 0 else adv
            if s == 0:
                p = min(max(p, adv), o_i) if slope > 0 else adv
                first_kill = kill_hit and kill_bid >= p
            else:
                p = max(min(p, adv), o_i) if slope < 0 else adv
                first_kill = kill_hit and kill_bid <= p
            if not first_kill:
                out[0] = 7.0
                out[3] = p
                return
    if kill_hit:
        if s == 0:
            out[1] = (kill_px if o_i > kill_px else o_i) - sr
        else:
            out[1] = (kill_px if ask_open < kill_px else ask_open) + sr
        out[0] = 2.0
        return
    added = st[s, K] > k0
    if def_tp or (tp_next == 1 and added):
        return
    _target(st, s, fav, o_i, sp, sr, tp_next == 2 or not added, out)


@njit(cache=True, inline="always")
def _target(st, s, fav, o_i, sp, sr, gap, out):
    """Target check. gap=True: a target already passed at the open fills at the open."""
    if s == 0:
        tp = st[s, AVG] + st[s, TPD]
        if fav >= tp:
            out[0] = 1.0
            out[1] = (o_i if gap and o_i > tp else tp) - sr
            return True
    else:
        tp = st[s, AVG] - st[s, TPD]
        ask_open = o_i + sp
        if fav + sp <= tp:
            out[0] = 1.0
            out[1] = (ask_open if gap and ask_open < tp else tp) + sr
            return True
    return False


@njit(cache=True, inline="always")
def _close(st, s, i, px, reason, spr_i, slip, contract, comm, bk, nb, keep):
    """Book the basket; returns its P&L (today's dollars)."""
    L = st[s, SUML]
    avg = st[s, AVG]
    com = comm * L
    if s == 0:
        pnl = st[s, VPP] * (px - avg) - com
        st[s, CST] += L * contract * slip + com
    else:
        pnl = st[s, VPP] * (avg - px) - com
        st[s, CST] += L * contract * (spr_i + slip) + com
    if pnl < st[s, MAE]:
        st[s, MAE] = pnl
    if keep and nb < len(bk):
        r = bk[nb]
        r[0] = st[s, OPEN_I]
        r[1] = i
        r[2] = 1.0 if s == 0 else -1.0
        r[3] = st[s, K]
        r[4] = L
        r[5] = pnl
        r[6] = st[s, MAE]
        r[7] = reason
        r[8] = avg
        r[9] = st[s, CST]
        r[10] = st[s, MXL]
    return pnl


@njit(cache=True, inline="always")
def _trigger(s, oi, hi, li, ci, lvl, sp, sr):
    """Did the stop order of side s fill on this bar? Returns (fill price or nan, order, adverse, favourable).
    The bar path is open-low-high-close when it closed up, open-high-low-close otherwise."""
    up = ci >= oi
    if s == 0:
        if oi + sp >= lvl:
            return oi + sp + sr, 0, li, hi
        if hi + sp >= lvl:
            return lvl + sr, 1, (min(ci, lvl - sp) if up else li), hi
    else:
        if oi <= lvl:
            return oi - sr, 0, hi, li
        if li <= lvl:
            return lvl - sr, 1, (hi if up else max(ci, lvl)), li
    return np.nan, 0, 0.0, 0.0


@njit(cache=True)
def _core(o, h, l, c, spr, unit, fac, pause, sig, mode, D, S1, S2, n1, m, N, T, X, lot0, contract,
          lev, so, slip, comm, eq0, tp_next, walk, i0, i1, res, bk, keep):
    st = np.zeros((2, NST))
    out = np.zeros(6)
    pon = np.zeros(2, np.int64)
    plv = np.zeros(2)
    pu = np.zeros(2)
    pf = np.zeros(2)
    order = np.zeros(2, np.int64)
    adv = np.zeros(2)
    fav = np.zeros(2)
    live = np.zeros(2, np.int64)
    fill = np.zeros(2)
    bal = eq0
    peak = eq0
    min_eq = eq0
    nb = 0
    wins = 0
    gp = gl = 0.0
    maxdd = maxddp = maxfl = 0.0
    maxl = maxo = 0.0
    minml = np.inf
    cost = 0.0
    kills = 0
    stopped = 0
    ruined = 0
    sumb = 0.0
    maxb = 0.0
    fkill = fhalf = fstop = -1.0
    vol = 0.0
    worst = 0.0
    end = i1 - 1
    dead = False
    eqc = eq0
    fast = False
    up = dn = imx = c0 = sl = vs = so_mg = mgs = 0.0
    ps = 0
    i = i0 - 1
    while True:
        i += 1
        if fast:
            # Run ahead over bars where no level can be touched. The checks are conservative
            # (they may stop early, never late); the account curve is updated exactly.
            hasl = st[0, ACT] == 1.0
            hass = st[1, ACT] == 1.0
            minl = np.inf
            maxa = -np.inf
            emin = np.inf
            while i < i1 - 1:
                if h[i] + spr[i] * imx >= up or l[i] <= dn or pause[i] != ps:
                    break
                sc = spr[i] * vs
                e = np.inf
                if hasl:
                    e = c0 + sl * l[i] - sc
                if hass:
                    e2 = c0 + sl * h[i] - sc
                    if e2 < e:
                        e = e2
                if e <= so_mg:
                    break
                if e < emin:
                    emin = e
                if hasl and l[i] < minl:
                    minl = l[i]
                if hass:
                    a2 = h[i] + spr[i] * st[1, INV]
                    if a2 > maxa:
                        maxa = a2
                eqc = c0 + sl * c[i] - sc
                if eqc < e:
                    e = eqc
                if bal - e > maxfl:
                    maxfl = bal - e
                if e < min_eq:
                    min_eq = e
                dd = peak - e
                if dd > maxdd:
                    maxdd = dd
                if dd > maxddp * peak:
                    maxddp = dd / peak
                if eqc > peak:
                    peak = eqc
                if fhalf < 0 and e <= 0.5 * eq0:
                    fhalf = i - i0
                i += 1
            if hasl and minl < np.inf:
                st[0, MAE] = min(st[0, MAE], st[0, VPP] * (minl - st[0, AVG]) - comm * st[0, SUML])
            if hass and maxa > -np.inf:
                st[1, MAE] = min(st[1, MAE], st[1, VPP] * (st[1, AVG] - maxa) - comm * st[1, SUML])
            if mgs > 0 and emin < np.inf:
                minml = min(minml, emin / mgs)
        if i >= i1:
            break
        j = i - 1 if i > i0 else -1
        for s in range(2):
            live[s] = 0
            if st[s, ACT]:
                live[s] = 1
                order[s] = 0
                adv[s] = l[i] if s == 0 else h[i]
                fav[s] = h[i] if s == 0 else l[i]
        # ---------------------------------------------------- entries
        if mode == 2:
            if live[0] == 0 and live[1] == 0 and j >= i0 and sig[j] != 0 and unit[i] > 0:
                s = 0 if sig[j] > 0 else 1
                f = fac[i]
                sp = spr[i] / f
                px = o[i] + sp + slip / f if s == 0 else o[i] - slip / f
                _open(st, s, i, px, spr[i], slip, unit[i], f, lot0, S1, S2, T, X, bal, contract, comm, lev)
                live[s] = 1
                order[s] = 0
                adv[s] = l[i] if s == 0 else h[i]
                fav[s] = h[i] if s == 0 else l[i]
                vol += lot0
        else:
            flat_all = live[0] == 0 and live[1] == 0
            for s in range(2):
                if (mode == 0 and not flat_all) or live[s] == 1:
                    pon[s] = 0
                    continue
                if pause[i]:
                    pon[s] = 0
                    continue
                if pon[s] == 0:
                    u = unit[i]
                    f = fac[i]
                    sp = spr[i] / f
                    plv[s] = o[i] + sp + D * u if s == 0 else o[i] - D * u
                    pu[s] = u
                    pf[s] = f
                    pon[s] = 1
            fill[0] = np.nan
            fill[1] = np.nan
            for s in range(2):
                if pon[s] == 1 and live[s] == 0:
                    f = pf[s]
                    fill[s], order[s], adv[s], fav[s] = _trigger(s, o[i], h[i], l[i], c[i], plv[s], spr[i] / f, slip / f)
            if mode == 0 and not np.isnan(fill[0]) and not np.isnan(fill[1]):
                # one cancels the other: a gap at the open wins, else the first leg of the path
                if order[0] == 0:
                    fill[1] = np.nan
                elif order[1] == 0:
                    fill[0] = np.nan
                elif c[i] >= o[i]:
                    fill[0] = np.nan
                else:
                    fill[1] = np.nan
            for s in range(2):
                if pon[s] == 1 and live[s] == 0 and not np.isnan(fill[s]):
                    f = pf[s]
                    if lev > 0:
                        need = f * lot0 * fill[s] * contract / lev
                        other = _margin(st)
                        eq = bal + _float(st, 0, o[i], spr[i], comm) + _float(st, 1, o[i], spr[i], comm)
                        if eq < max(need, other):
                            pon[s] = 0
                            continue
                    _open(st, s, i, fill[s], spr[i], slip, pu[s], f, lot0, S1, S2, T, X, bal, contract, comm, lev)
                    live[s] = 1
                    vol += lot0
                    pon[0] = 0 if mode == 0 else pon[0]
                    pon[1] = 0 if mode == 0 else pon[1]
                    pon[s] = 0
        # ---------------------------------------------------- baskets, side whose adverse extreme comes first
        first = 0 if c[i] >= o[i] else 1
        eqm = np.inf
        for q in range(2):
            s = first if q == 0 else 1 - first
            if live[s] == 0:
                continue
            _side(st, s, adv[s], fav[s], order[s], o[i], spr[i], slip, N, n1, m, contract, comm, lev, so,
                  bal, tp_next, out)
            vol += out[4]
            lots = st[0, SUML] * st[0, ACT] + st[1, SUML] * st[1, ACT]
            orders = st[0, K] * st[0, ACT] + st[1, K] * st[1, ACT]
            if lots > maxl:
                maxl = lots
            if orders > maxo:
                maxo = orders
            e = out[2]
            r = int(out[0])
            bal0 = bal
            if r == 7:
                p = out[3]
                for z in range(2):
                    if st[z, ACT]:
                        f = st[z, FAC]
                        px = p - slip / f if z == 0 else p + spr[i] / f + slip / f
                        pnl = _close(st, z, i, px, 7, spr[i], slip, contract, comm, bk, nb, keep)
                        nb += 1
                        bal += pnl
                        cost += st[z, CST]
                        gl -= min(pnl, 0.0)
                        gp += max(pnl, 0.0)
                        wins += 1 if pnl > 0 else 0
                        worst = min(worst, pnl)
                        b = i - st[z, OPEN_I]
                        sumb += b
                        maxb = max(maxb, b)
                        st[z, ACT] = 0.0
                        live[z] = 0
                stopped = 1
                minml = min(minml, e / out[5])
                fstop = i - i0
                eqm = min(eqm, bal)
                maxfl = max(maxfl, bal0 - bal)
                dead = True
                break
            if r != 0:
                pnl = _close(st, s, i, out[1], r, spr[i], slip, contract, comm, bk, nb, keep)
                nb += 1
                if r == 2:
                    kills += 1
                    if fkill < 0:
                        fkill = i - i0
                    # the account never saw the adverse extreme with this basket open
                    bid = out[1] if s == 0 else out[1] - spr[i] / st[s, FAC]
                    st[s, ACT] = 0.0
                    e = bal + pnl + _float(st, 1 - s, bid, spr[i], comm)
                bal += pnl
                cost += st[s, CST]
                if pnl > 0:
                    wins += 1
                    gp += pnl
                else:
                    gl -= pnl
                worst = min(worst, pnl)
                b = i - st[s, OPEN_I]
                sumb += b
                maxb = max(maxb, b)
                st[s, ACT] = 0.0
                live[s] = 0
                if bal <= 0:
                    ruined = 1
                    dead = True
            eqm = min(eqm, e)
            if np.isfinite(e):
                maxfl = max(maxfl, bal0 - e)
            if out[5] > 0 and np.isfinite(e):
                minml = min(minml, e / out[5])
            if dead:
                break
        if not dead and i == i1 - 1:
            for s in range(2):
                if st[s, ACT]:
                    f = st[s, FAC]
                    px = c[i] - slip / f if s == 0 else c[i] + spr[i] / f + slip / f
                    pnl = _close(st, s, i, px, 6, spr[i], slip, contract, comm, bk, nb, keep)
                    nb += 1
                    bal += pnl
                    cost += st[s, CST]
                    if pnl > 0:
                        wins += 1
                        gp += pnl
                    else:
                        gl -= pnl
                    worst = min(worst, pnl)
                    b = i - st[s, OPEN_I]
                    sumb += b
                    maxb = max(maxb, b)
                    st[s, ACT] = 0.0
        # ---------------------------------------------------- account curve
        fl = _float(st, 0, c[i], spr[i], comm) + _float(st, 1, c[i], spr[i], comm)
        eqc = bal + fl
        eqm = min(eqm, eqc)
        maxfl = max(maxfl, -fl)
        if eqm < min_eq:
            min_eq = eqm
        dd = peak - eqm
        if dd > maxdd:
            maxdd = dd
        ddp = dd / peak if peak > 0 else 1.0
        if ddp > maxddp:
            maxddp = ddp
        if eqc > peak:
            peak = eqc
        if fhalf < 0 and eqm <= 0.5 * eq0:
            fhalf = i - i0
        if dead:
            end = i
            break
        # ---------------------------------------------------- levels that can matter from the next bar on
        fast = mode != 2 and not walk
        ps = pause[i]
        up = np.inf
        dn = -np.inf
        imx = 0.0
        flat_all = st[0, ACT] == 0.0 and st[1, ACT] == 0.0
        for s in range(2):
            if st[s, ACT] == 1.0:
                step = (st[s, ST1] if st[s, K] <= n1 else st[s, ST2]) if st[s, K] < N else 0.0
                kd = (st[s, KUSD] - comm * st[s, SUML]) / st[s, VPP]
                imx = max(imx, st[s, INV])
                if s == 0:
                    up = min(up, st[s, AVG] + st[s, TPD])
                    dn = max(dn, st[s, AVG] - kd)
                    if step > 0:
                        dn = max(dn, st[s, LAST] - step)
                else:
                    dn = max(dn, st[s, AVG] - st[s, TPD])
                    up = min(up, st[s, AVG] + kd)
                    if step > 0:
                        up = min(up, st[s, LAST] + step)
            elif mode == 1 or flat_all:
                if pon[s] == 1:
                    imx = max(imx, 1.0 / pf[s])
                    if s == 0:
                        up = min(up, plv[s])
                    else:
                        dn = max(dn, plv[s])
                elif ps == 0:
                    fast = False  # a new order goes in at the next open
        up -= 1e-7
        dn += 1e-7
        c0 = bal
        sl = 0.0
        vs = 0.0
        if st[0, ACT] == 1.0:
            c0 -= st[0, VPP] * st[0, AVG] + comm * st[0, SUML]
            sl += st[0, VPP]
        if st[1, ACT] == 1.0:
            c0 += st[1, VPP] * st[1, AVG] - comm * st[1, SUML]
            sl -= st[1, VPP]
            vs = st[1, VPP] * st[1, INV]
        mgs = _margin(st)
        so_mg = so * mgs * (1 + 1e-9) if mgs > 0 else -np.inf
    res[0] = end
    res[1] = bal
    res[2] = bal - eq0
    res[3] = nb
    res[4] = wins
    res[5] = gp
    res[6] = gl
    res[7] = maxdd
    res[8] = maxddp
    res[9] = maxfl
    res[10] = maxl
    res[11] = maxo
    res[12] = minml
    res[13] = cost
    res[14] = kills
    res[15] = stopped
    res[16] = ruined
    res[17] = sumb
    res[18] = maxb
    res[19] = fkill
    res[20] = fhalf
    res[21] = fstop
    res[22] = vol
    res[23] = worst
    res[24] = min_eq
    res[25] = eqc
    return nb


@njit(parallel=True, cache=True)
def _many(o, h, l, c, spr, unit, fac, pause, sig, P, starts, stops, out):
    """P: one row of 18 parameters per run, starts/stops per run. Fills `out` (runs x NS)."""
    for r in prange(len(starts)):
        p = P[r]
        res = np.zeros(NS)
        bk = np.zeros((0, 11))
        _core(o, h, l, c, spr, unit, fac, pause, sig, int(p[0]), p[1], p[2], p[3], p[4], p[5], p[6], p[7],
              p[8], p[9], p[10], p[11], p[12], p[13], p[14], p[15], int(p[16]), int(p[17]), starts[r], stops[r],
              res, bk, False)
        out[r] = res


PARAMS = ("mode", "D", "S1", "S2", "n1", "m", "N", "T", "X", "lot0", "contract", "lev", "so", "slip", "comm",
          "eq0", "tp_next", "walk")


def params(**kw) -> np.ndarray:
    """One parameter row in the order _many expects (see PARAMS)."""
    d = {"mode": 0, "n1": 5, "lot0": 0.01, "contract": 100.0, "lev": 500.0, "so": 0.5, "slip": 0.05,
         "comm": 0.0, "tp_next": 0, "walk": 0}
    d.update(kw)
    if d.get("S2") is None:
        d["S2"] = 2.0 * d["S1"]
    return np.array([float(d[k]) for k in PARAMS])


def arrays(m, pause: np.ndarray, scale: bool = True):
    """Market arrays for the engine. scale=True expresses every era in today's dollars."""
    o = m.o.astype(np.float64)
    unit = o / REF_PRICE if scale else np.ones(len(o))
    return (o, m.h.astype(np.float64), m.l.astype(np.float64), m.c.astype(np.float64), m.spr.astype(np.float64),
            unit, 1.0 / unit, pause.astype(np.int8), np.zeros(len(o), np.int8))


def run_one(arr, p: np.ndarray, start: int = 0, stop: int | None = None, keep_rows: int = 0):
    """Single run. Returns (summary dict, baskets)."""
    o, h, l, c, spr, unit, fac, pause, sig = arr
    stop = len(c) if stop is None else stop
    res = np.zeros(NS)
    bk = np.zeros((keep_rows, 11))
    nb = _core(o, h, l, c, spr, unit, fac, pause, sig, int(p[0]), *[float(x) for x in p[1:16]], int(p[16]),
               int(p[17]), start, stop, res, bk, keep_rows > 0)
    return dict(zip(SUMMARY, res.tolist())), bk[: min(nb, keep_rows)]


def run_many(arr, P: np.ndarray, starts, stops) -> np.ndarray:
    out = np.zeros((len(P), NS))
    _many(*arr, np.ascontiguousarray(P), np.asarray(starts, np.int64), np.asarray(stops, np.int64), out)
    return out
