"""Bar-level basket engine (numba).

Execution model (conservative, documented so MT5 parity can be checked):
- Prices are BID OHLC; ask = bid + spread[i] for the same bar.
- A signal computed on the CLOSE of bar i is executed at the OPEN of bar i+1+delay.
- Inside a bar the ADVERSE extreme is processed first (grid adds, then basket SL),
  then the favourable extreme (basket TP). If both SL and TP fit in one bar, SL wins.
- Gaps: a stop or add that is already through the level at the open fills at the open.
- Every fill pays `slip` against the trader. Commission is per lot, round trip.
- Fixed lot per order, NO martingale: lots never grow with the number of adds.
- Basket SL = sl_pct x equity at basket open (USD). Basket TP = tp_atr x ATR from the
  volume-weighted average entry. Grid step = step_atr x ATR (ATR of the bar before entry).
- `block[i]` forbids new baskets and adds on bar i (news / rollover / spread freeze).
- `flat[i]` force-closes an open basket at the close of bar i (pre-rollover flatten).
- Daily lock: if realised + floating P&L for the UTC day falls below -daily_dd_pct x
  equity at day start, the basket is closed and no new basket opens until the next day.
- entry_bar_exits=False skips stop/target checks on the entry bar (vectorbt's rule); it is
  only used by the cross-check. The gauntlet always checks the entry bar.
- Ruin: once equity <= 0 the run stops (a broker stop-out would have closed the account).

Basket record columns (see COLS): open_i, close_i, side, n_orders, lots, pnl, mae, reason, avg, cost.
`cost` is what the basket paid to trade (spread + slippage + commission, USD), so
pnl + cost is the result before costs.
Reasons: 1 TP, 2 SL, 3 time stop, 4 flatten, 5 daily lock, 6 end of data.
"""
from __future__ import annotations

import numpy as np
from numba import njit

COLS = ("open_i", "close_i", "side", "n_orders", "lots", "pnl", "mae", "reason", "avg", "cost")
REASONS = {1: "tp", 2: "sl", 3: "time", 4: "flatten", 5: "daily_lock", 6: "eod"}


@njit(cache=True)
def atr_wilder(h, l, c, n):
    out = np.empty(len(c))
    out[0] = h[0] - l[0]
    a = 1.0 / n
    for i in range(1, len(c)):
        tr = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        out[i] = out[i - 1] + a * (tr - out[i - 1])
    return out


@njit(cache=True)
def run_basket(o, h, l, c, spr, atr, sig, block, flat, day,
               max_orders, step_atr, tp_atr, sl_pct, lot, contract,
               time_stop, slip, comm_per_lot, eq0, daily_dd_pct, max_spread, delay, entry_bar_exits=True):
    n = len(o)
    out = np.zeros((n // 2 + 2, 10))
    nb = 0
    eq = eq0
    in_b = False
    side = 0
    k = 0
    sum_l = 0.0
    sum_le = 0.0
    open_i = 0
    sl_usd = 0.0
    tp_dist = 0.0
    step = 0.0
    last_add = 0.0
    mae = 0.0
    day_eq = eq0
    cur_day = -1
    locked = False
    pending = -1
    pend_side = 0
    cst = 0.0

    for i in range(n):
        if day[i] != cur_day:
            cur_day = day[i]
            day_eq = eq
            locked = False

        # ---- entry at the open of bar i
        if (not in_b) and pending == i and (not locked) and block[i] == 0 and spr[i] <= max_spread:
            a = atr[i - 1] if i > 0 else atr[i]
            if a > 0:
                side = pend_side
                if side > 0:
                    price = o[i] + spr[i] + slip
                    cst = lot * contract * (spr[i] + slip)
                else:
                    price = o[i] - slip
                    cst = lot * contract * slip
                k = 1
                sum_l = lot
                sum_le = lot * price
                last_add = price
                open_i = i
                sl_usd = sl_pct * eq
                tp_dist = tp_atr * a
                step = step_atr * a
                mae = -comm_per_lot * lot
                in_b = True
        if pending <= i:
            pending = -1

        exit_p = 0.0
        pnl = 0.0
        reason = 0
        if in_b and (entry_bar_exits or i != open_i):
            comm = 0.0
            if side > 0:
                adv = l[i]  # worst bid
                while k < max_orders and block[i] == 0 and step > 0 and (adv + spr[i]) <= last_add - step:
                    lvl = last_add - step
                    ask_open = o[i] + spr[i]
                    fill = lvl if ask_open > lvl else ask_open
                    fill += slip
                    cst += lot * contract * (spr[i] + slip)
                    k += 1
                    sum_l += lot
                    sum_le += lot * fill
                    last_add = lvl
                avg = sum_le / sum_l
                comm = comm_per_lot * sum_l
                pnl_adv = sum_l * contract * (adv - avg) - comm
                if pnl_adv < mae:
                    mae = pnl_adv
                sl_price = avg - (sl_usd - comm) / (sum_l * contract)
                if adv <= sl_price:
                    exit_p = (sl_price if o[i] > sl_price else o[i]) - slip
                    reason = 2
                else:
                    tp_price = avg + tp_dist
                    if h[i] >= tp_price:
                        exit_p = (tp_price if o[i] < tp_price else o[i]) - slip
                        reason = 1
                if reason == 0:
                    if flat[i] == 1:
                        reason = 4
                    elif i - open_i >= time_stop:
                        reason = 3
                    else:
                        float_c = sum_l * contract * (c[i] - avg) - comm
                        if (eq - day_eq) + float_c <= -daily_dd_pct * day_eq:
                            reason = 5
                    if reason != 0:
                        exit_p = c[i] - slip
                if reason != 0:
                    pnl = sum_l * contract * (exit_p - avg) - comm
                    cst += sum_l * contract * slip + comm
            else:
                adv = h[i] + spr[i]  # worst ask
                while k < max_orders and block[i] == 0 and step > 0 and h[i] >= last_add + step:
                    lvl = last_add + step
                    fill = lvl if o[i] < lvl else o[i]
                    fill -= slip
                    cst += lot * contract * slip
                    k += 1
                    sum_l += lot
                    sum_le += lot * fill
                    last_add = lvl
                avg = sum_le / sum_l
                comm = comm_per_lot * sum_l
                pnl_adv = sum_l * contract * (avg - adv) - comm
                if pnl_adv < mae:
                    mae = pnl_adv
                sl_price = avg + (sl_usd - comm) / (sum_l * contract)
                ask_open = o[i] + spr[i]
                if adv >= sl_price:
                    exit_p = (sl_price if ask_open < sl_price else ask_open) + slip
                    reason = 2
                else:
                    tp_price = avg - tp_dist
                    if l[i] + spr[i] <= tp_price:
                        exit_p = (tp_price if ask_open > tp_price else ask_open) + slip
                        reason = 1
                if reason == 0:
                    if flat[i] == 1:
                        reason = 4
                    elif i - open_i >= time_stop:
                        reason = 3
                    else:
                        float_c = sum_l * contract * (avg - (c[i] + spr[i])) - comm
                        if (eq - day_eq) + float_c <= -daily_dd_pct * day_eq:
                            reason = 5
                    if reason != 0:
                        exit_p = c[i] + spr[i] + slip
                if reason != 0:
                    pnl = sum_l * contract * (avg - exit_p) - comm
                    cst += sum_l * contract * (spr[i] + slip) + comm
            if reason == 0 and i == n - 1:
                reason = 6
                comm = comm_per_lot * sum_l
                if side > 0:
                    exit_p = c[i] - slip
                    pnl = sum_l * contract * (exit_p - avg) - comm
                    cst += sum_l * contract * slip + comm
                else:
                    exit_p = c[i] + spr[i] + slip
                    pnl = sum_l * contract * (avg - exit_p) - comm
                    cst += sum_l * contract * (spr[i] + slip) + comm
            if reason != 0:
                if pnl < mae:
                    mae = pnl
                out[nb, 0] = open_i
                out[nb, 1] = i
                out[nb, 2] = side
                out[nb, 3] = k
                out[nb, 4] = sum_l
                out[nb, 5] = pnl
                out[nb, 6] = mae
                out[nb, 7] = reason
                out[nb, 8] = avg
                out[nb, 9] = cst
                nb += 1
                eq += pnl
                in_b = False
                if reason == 5:
                    locked = True
                if eq <= 0:
                    break  # account ruined: nothing left to trade

        # ---- signal on the close of bar i
        if (not in_b) and pending == -1 and sig[i] != 0 and i + 1 + delay < n:
            pending = i + 1 + delay
            pend_side = sig[i]
    return out[:nb]


def stats(b: np.ndarray, eq0: float) -> dict:
    """Summary metrics from basket records. DD includes intra-basket floating loss (MAE).

    Cost and payoff diagnostics (added after the video review, see README):
    - cost_share = total trading cost / sum of positive pre-cost basket results.
      Above 0.5 the strategy mostly pays the broker.
    - payoff = average win / average loss; breakeven_win = 1 / (1 + payoff) is the win
      rate needed to break even. A high win rate means nothing below that line.
    """
    n = len(b)
    if n == 0:
        return {"n": 0, "net": 0.0, "pf": 0.0, "win": 0.0, "exp": 0.0, "sharpe": 0.0,
                "max_dd_usd": 0.0, "max_dd_pct": 0.0, "avg_orders": 0.0, "cost": 0.0,
                "cost_share": 0.0, "payoff": 0.0, "breakeven_win": 1.0, "worst_basket": 0.0}
    pnl = b[:, 5]
    gp, gl = pnl[pnl > 0].sum(), -pnl[pnl < 0].sum()
    eq = eq0 + np.concatenate([[0.0], np.cumsum(pnl)])
    peak = np.maximum.accumulate(eq)
    trough = np.minimum(eq[1:], eq[:-1] + b[:, 6])  # worst point inside each basket
    dd = peak[:-1] - trough
    dd_pct = dd / np.maximum(peak[:-1], 1e-9)
    sd = pnl.std(ddof=1) if n > 1 else 0.0
    cost = b[:, 9] if b.shape[1] > 9 else np.zeros(n)
    pre = pnl + cost
    pre_gp = pre[pre > 0].sum()
    wins, losses = pnl[pnl > 0], -pnl[pnl < 0]
    aw = float(wins.mean()) if len(wins) else 0.0
    al = float(losses.mean()) if len(losses) else 0.0
    payoff = aw / al if al > 0 else float("inf")
    return {
        "n": int(n),
        "net": float(pnl.sum()),
        "pf": float(gp / gl) if gl > 0 else (float("inf") if gp > 0 else 0.0),
        "win": float((pnl > 0).mean()),
        "exp": float(pnl.mean()),
        "sharpe": float(pnl.mean() / sd) if sd > 0 else 0.0,
        "max_dd_usd": float(dd.max()),
        "max_dd_pct": float(dd_pct.max()),
        "avg_orders": float(b[:, 3].mean()),
        "cost": float(cost.sum()),
        "cost_share": float(cost.sum() / pre_gp) if pre_gp > 0 else float("inf"),
        "avg_win": aw,
        "avg_loss": al,
        "payoff": payoff,
        "breakeven_win": 1.0 / (1.0 + payoff) if np.isfinite(payoff) else 0.0,
        "worst_basket": float(pnl.min()),
    }
