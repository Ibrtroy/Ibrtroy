"""Pre-market box breakout on index CFDs (APEX-001 "BOX"), with real bid/ask.

Second-source check of a rule published by a third party (see specs/orb_box_v1.json):
- Box = high/low of the M1 bars 09:00-09:29 New York.
- Signal = first M5 close strictly outside the box, read at 09:35, 09:40 ... 10:30.
- D: market order at the next minute open. L: limit at the broken edge (strict penetration).
  C: first later minute that touches the edge and closes back outside with a body in the
  trade direction, then the next open; cancelled if the opposite edge trades first.
- Stop at the opposite edge, target 3R from the real fill, flat at the 15:55 open.
- One trade per day. Stop wins a tie; a gapped stop fills at the open; a gapped target fills
  at the target.
Differences from the APEX engine, all stricter or closer to a real account: the chart is BID
as in MT5, longs buy at the ask, shorts are stopped and paid out on the ask, and every market
fill pays `slip`. APEX charged one fixed round-trip cost after the fact.

Each session is a dense 416-minute block (09:00-15:55 NY). A minute without ticks is a flat
bar at the last close; sessions with too many of them are dropped (see `sessions`).
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import numpy as np
from numba import njit

from .market import Market
from .smc import ny_clock

T0, T1 = 540, 955            # 09:00 and 15:55 New York, minutes of the day
NB = T1 - T0 + 1             # 416 minutes
STYLES = {"D": 0, "L": 1, "C": 2}
WHY = {0: "no_signal", 1: "stop", 2: "target", 3: "time", 4: "unfilled", 5: "invalidated", 6: "beyond_stop"}
RCOLS = ("signal", "side", "entry_i", "exit_i", "entry", "stop", "risk", "exit", "r", "why", "mfe", "mae", "cost_r")


# ------------------------------------------------------------------ NYSE calendar

def _easter(y: int) -> dt.date:
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    j = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * j) // 451
    month = (h + j - 7 * m + 114) // 31
    return dt.date(y, month, (h + j - 7 * m + 114) % 31 + 1)


def _nth(y, month, wd, n):
    d = dt.date(y, month, 1)
    d += dt.timedelta(days=(wd - d.weekday()) % 7 + 7 * (n - 1))
    return d


def nyse_closed_or_short(y: int) -> set[dt.date]:
    """Full closures and 13:00 early closes, 2016 onwards."""
    D = dt.date
    out = set()

    def observed(d, saturday=True):
        if d.weekday() == 5:
            return d - dt.timedelta(days=1) if saturday else None
        return d + dt.timedelta(days=1) if d.weekday() == 6 else d

    ny = observed(D(y, 1, 1), saturday=False)      # a Saturday New Year is not observed
    if ny:
        out.add(ny)
    out |= {_nth(y, 1, 0, 3), _nth(y, 2, 0, 3), _easter(y) - dt.timedelta(days=2)}
    out.add(_nth(y, 6, 0, 1) - dt.timedelta(days=7))                     # Memorial Day, last Monday of May
    if y >= 2022:
        out.add(observed(D(y, 6, 19)))
    out |= {observed(D(y, 7, 4)), _nth(y, 9, 0, 1), observed(D(y, 12, 25))}
    tg = _nth(y, 11, 3, 4)
    out |= {tg, tg + dt.timedelta(days=1)}                              # Thanksgiving and the short Friday
    for d in (D(y, 7, 3), D(y, 12, 24)):                                # short days before July 4 and Christmas
        if d.weekday() < 5 and (d + dt.timedelta(days=1)).weekday() < 5:
            out.add(d)
    out |= {d for d in (D(2018, 12, 5), D(2025, 1, 9)) if d.year == y}  # days of mourning
    return out


# ------------------------------------------------------------------ dense sessions

@dataclass
class Sessions:
    sym: str
    day: np.ndarray            # NY day number (days since 1970-01-01)
    o: np.ndarray              # (days, 416) BID
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    spr: np.ndarray
    ema: np.ndarray            # (days, 416) sign of EMA50-EMA200 on completed M15 bars, known at each minute's open
    dropped: dict

    def __len__(self):
        return len(self.day)

    @property
    def dates(self):
        return self.day.astype("datetime64[D]")

    def pick(self, mask):
        return Sessions(self.sym, self.day[mask], self.o[mask], self.h[mask], self.l[mask], self.c[mask],
                        self.spr[mask], self.ema[mask], self.dropped)

    def between(self, a: str, b: str):
        """Sessions with a <= date < b."""
        d = self.dates
        return self.pick((d >= np.datetime64(a)) & (d < np.datetime64(b)))

    def scaled(self, f: np.ndarray):
        """Prices of each session times f[day]; the spread keeps its real points."""
        f = f[:, None]
        return Sessions(self.sym, self.day, self.o * f, self.h * f, self.l * f, self.c * f, self.spr, self.ema,
                        self.dropped)


def _ema(x, n):
    a = 2.0 / (n + 1)
    out = np.empty(len(x))
    v = x[0]
    for i, p in enumerate(x):
        v = a * p + (1 - a) * v if i else p
        out[i] = v
    return out


def sessions(m: Market, max_missing: int = 60, max_gap: int = 10) -> Sessions:
    """Regular NYSE days with at most `max_missing` empty minutes in 09:00-15:55 and no hole
    longer than `max_gap` minutes. First and last minute must exist. Quiet minutes without a
    tick are normal on the S&P CFD in 2017-2019; dropping those days would keep only the
    volatile ones, so small holes are filled flat and only outages remove a session."""
    nymin, nyday, dow = ny_clock(m.t)
    # trend filter: M15 closes over the whole feed, a bucket is known once it has ended
    key = m.t.astype(np.int64) // 900
    end = np.flatnonzero(np.concatenate([key[1:] != key[:-1], [True]]))
    c15, k15 = m.c[end], key[end]
    sg = np.sign(_ema(c15, 50) - _ema(c15, 200))
    sg[:200] = 0
    sel = np.flatnonzero((nymin >= T0) & (nymin <= T1) & (dow < 5))
    days, first = np.unique(nyday[sel], return_index=True)
    first = np.concatenate([first, [len(sel)]])
    closed = set()
    for y in range(1970 + int(days[0] // 365.25) - 1, 1970 + int(days[-1] // 365.25) + 2):
        closed |= {(d - dt.date(1970, 1, 1)).days for d in nyse_closed_or_short(y)}
    keep, blocks = [], []
    dropped = {"closed_or_short": 0, "incomplete": 0}
    for a, b, d in zip(first[:-1], first[1:], days):
        if int(d) in closed:
            dropped["closed_or_short"] += 1
            continue
        ix = sel[a:b]
        mi = nymin[ix] - T0
        if mi[0] != 0 or mi[-1] != NB - 1 or NB - len(mi) > max_missing or np.diff(mi).max() > max_gap + 1:
            dropped["incomplete"] += 1
            continue
        pos = np.full(NB, -1)
        pos[mi] = np.arange(len(mi))
        src = np.maximum.accumulate(pos)
        flat = pos < 0
        O, H, L, C, S = (x[ix][src].astype(float) for x in (m.o, m.h, m.l, m.c, m.spr))
        O[flat] = H[flat] = L[flat] = C[flat]
        t0 = int(m.t[ix[0]])
        now = (t0 + 60 * np.arange(NB)) // 900              # bucket of each minute; the last finished one is before it
        e = sg[np.maximum(np.searchsorted(k15, now) - 1, 0)]
        keep.append(d)
        blocks.append((O, H, L, C, S, e))
    arr = [np.array([b[k] for b in blocks]) for k in range(6)]
    return Sessions(m.name, np.array(keep, np.int64), *arr, dropped)


# ------------------------------------------------------------------ engine

@njit(cache=True)
def _one(o, h, l, c, spr, side, j, price, sl, mult, slip, end, limit, r):
    """Manage one position from minute j. `price` is the real fill. Writes exit columns of r."""
    risk = (price - sl) * side
    tgt = price + side * mult * risk
    mfe = mae = 0.0
    why = 3
    px = 0.0
    x = end
    done = False
    for k in range(j, end):
        s = spr[k]
        if side == 1:
            xo, best, worst = o[k], h[k], l[k]
        else:
            xo, best, worst = o[k] + s, l[k] + s, h[k] + s
        at_open = k != j or not limit
        if at_open and (xo - sl) * side <= 0:
            px, why, x, done = xo - side * slip, 1, k, True
            break
        if at_open and (xo - tgt) * side >= 0:
            px, why, x, done = tgt, 2, k, True
            break
        if (worst - sl) * side <= 0:
            px, why, x, done = sl - side * slip, 1, k, True
            break
        if (best - tgt) * side >= 0 and at_open:
            px, why, x, done = tgt, 2, k, True
            break
        mfe = max(mfe, (best - price) * side / risk)
        mae = max(mae, (price - worst) * side / risk)
    if not done:
        xo = o[end] if side == 1 else o[end] + spr[end]
        if (xo - tgt) * side >= 0:
            px, why = tgt, 2
        else:
            px, why = xo - side * slip, (1 if (xo - sl) * side <= 0 else 3)
    r[3] = x
    r[7] = px
    r[8] = (px - price) * side / risk
    r[9] = why
    r[10] = mfe
    r[11] = mae


@njit(cache=True)
def _run(O, H, L, C, S, E, style, mult, slip, spread_mult, delay, use_ema, force, box_a, box_n, step, last, out):
    """force: 0 trade the break, 1/-1 always long/short, 2 opposite side. For a forced side the
    entry minute and the stop distance of the real signal are kept."""
    end = O.shape[1] - 1
    for d in range(O.shape[0]):
        o, h, l, c = O[d], H[d], L[d], C[d]
        spr = S[d] * spread_mult
        r = out[d]
        r[:] = 0.0
        hi = h[box_a: box_a + box_n].max()
        lo = l[box_a: box_a + box_n].min()
        if hi <= lo:
            continue
        sig = -1
        side = 0
        for i in range(box_a + box_n + step, last + 1, step):
            x = c[i - 1]
            if x > hi or x < lo:
                sig = i
                side = 1 if x > hi else -1
                break
        if sig < 0:
            continue
        if use_ema and E[d, sig] != side:
            continue
        r[0] = sig
        r[1] = side
        edge, sl = (hi, lo) if side == 1 else (lo, hi)
        if style == 0:
            j = sig + delay
            price = o[j] + spr[j] + slip if side == 1 else o[j] - slip
        elif style == 1:
            j = -1
            for k in range(sig + delay, last + 1):
                if (l[k] + spr[k] < edge) if side == 1 else (h[k] > edge):
                    j = k
                    break
            if j < 0:
                r[9] = 4
                continue
            price = edge
        else:
            j = -1
            why = 4
            for k in range(sig, last):
                if (l[k] <= sl) if side == 1 else (h[k] >= sl):
                    why = 5
                    break
                if l[k] <= edge <= h[k] and (c[k] - edge) * side > 0 and (c[k] - o[k]) * side > 0:
                    j = k + 1 + delay
                    break
            if j < 0:
                r[9] = why
                continue
            price = o[j] + spr[j] + slip if side == 1 else o[j] - slip
        if (price - sl) * side <= 0:
            r[9] = 6
            continue
        risk = (price - sl) * side
        if force != 0:
            ns = -side if force == 2 else force
            if ns != side:
                price = o[j] + spr[j] + slip if ns == 1 else o[j] - slip
                sl = price - ns * risk
                side = ns
                r[1] = side
        r[2] = j
        r[4] = price
        r[5] = sl
        r[6] = risk
        r[12] = (spr[j] + 2 * slip) / risk
        _one(o, h, l, c, spr, side, j, price, sl, mult, slip, end, style == 1, r)


def run(s: Sessions, style: str = "D", mult: float = 3.0, slip: float = 0.5, spread_mult: float = 1.0,
        delay: int = 0, ema: bool = False, force: int = 0, box: tuple = (0, 30), step: int = 5, last: int = 90):
    """One row per session (columns RCOLS). Rows with side = 0 or why in 4..6 carry no trade (r = 0)."""
    out = np.zeros((len(s), len(RCOLS)))
    if len(s):
        _run(s.o, s.h, s.l, s.c, s.spr, s.ema, STYLES[style], float(mult), float(slip), float(spread_mult),
             int(delay), bool(ema), int(force), box[0], box[1], step, last, out)
    return out


def filled(rows: np.ndarray) -> np.ndarray:
    return np.isin(rows[:, 9], (1, 2, 3))


# ------------------------------------------------------------------ statistics

def block_boot(v: np.ndarray, block: int = 5, draws: int = 10_000, seed: int = 20261222) -> np.ndarray:
    """Circular moving-block bootstrap means of a per-session vector."""
    v = np.asarray(v, float)
    n = len(v)
    rng = np.random.default_rng(seed)
    k = int(np.ceil(n / block))
    out = np.empty(draws)
    for a in range(0, draws, 500):
        b = min(500, draws - a)
        ix = (rng.integers(0, n, (b, k, 1)) + np.arange(block)) % n
        out[a:a + b] = v[ix.reshape(b, -1)[:, :n]].mean(1)
    return out


def summary(rows: np.ndarray) -> dict:
    f = filled(rows)
    r = rows[:, 8]
    t = r[f]
    if not len(t):
        return {"sessions": int(len(rows)), "trades": 0}
    eq = np.concatenate([[0.0], np.cumsum(t)])
    dd = float((np.maximum.accumulate(eq) - eq).max())
    gp, gl = float(t[t > 0].sum()), float(-t[t < 0].sum())
    b = block_boot(r)
    sd = float(t.std(ddof=1)) if len(t) > 1 else 0.0
    return {"sessions": int(len(rows)), "trades": int(f.sum()), "win": float((t > 0).mean()),
            "net_r": float(t.sum()), "r_per_trade": float(t.mean()), "r_per_session": float(r.mean()),
            "ci95": [float(np.quantile(b, 0.025)), float(np.quantile(b, 0.975))],
            "p_one_sided": float((b <= 0).mean()), "pf": gp / gl if gl > 0 else float("inf"), "max_dd_r": dd,
            "sharpe_trade": float(t.mean() / sd) if sd > 0 else 0.0, "long_share": float((rows[f, 1] > 0).mean()),
            "exits": {WHY[k]: int((rows[f, 9] == k).sum()) for k in (1, 2, 3)},
            "median_cost_r": float(np.median(rows[f, 12])), "median_risk_pts": float(np.median(rows[f, 6]))}
