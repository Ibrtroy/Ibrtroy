"""Reads finished F2 trades against the words of specs/smc_f2_v1.json, sentence by sentence, from the
minutes alone. It does not trade: it takes each trade and asks of every sentence, is it true here?
The M15 side comes from the robot's chart, which the library check of F1 covers. Everything is read as a
buy; a sell has a minus sign."""
import numpy as np
import pandas as pd

import ref_smc_full as ref
from audit_smc_full import Candles
from gauntlet import smc_exec as se


class Story:
    """What a chart reader knows about one unbroken piece of minutes."""

    def __init__(self, m, spec, slip):
        self.m, self.p, self.slip = m, spec["params"], slip
        self.b, x = Candles(m, 5), Candles(m, self.p["side_tf"])
        chart, side = ref.Chart(self.p["side_tf"], self.p["n"]), []
        for bar in zip(x.o.tolist(), x.h.tolist(), x.l.tolist(), x.c.tolist()):
            chart.now = bar
            chart.close()
            side.append(chart.side)
        known = np.searchsorted(x.last, np.arange(len(m)), side="right") - 1
        self.side = np.where(known >= 0, np.array(side)[known], 0)
        b = self.b
        r = np.maximum(b.h[1:], b.c[:-1]) - np.minimum(b.l[1:], b.c[:-1])
        self.atr = np.r_[np.nan, pd.Series(r).rolling(14).mean().to_numpy()]
        ny = pd.to_datetime(m.t, unit="s", utc=True).tz_convert("America/New_York")
        clock = np.asarray(ny.hour + ny.minute / 60)
        self.date = np.asarray((ny.tz_localize(None) - pd.Timestamp("1970-01-01")).days)
        self.window = np.where((clock >= 2) & (clock < 5), 1, np.where((clock >= 7) & (clock < 10), 2, 0))
        self.taken = {s: self.levels(s) for s in (1, -1)}

    def turns(self, x, w):
        """Candles higher than the w candles on each side."""
        ok = np.zeros(len(x), bool)
        if len(x) > 2 * w:
            ok[w:-w] = np.all([(x[w:-w] > x[w - r:-w - r]) & (x[w:-w] > np.r_[x, 0][w + r:len(x) - w + r]) for r in range(1, w + 1)], axis=0)
        return ok

    def levels(self, s):
        """{minute: (price, M5 candle)} of the nearest valid low that trades for the first time in it."""
        b, w = self.b, self.p["w5"]
        _, h, l, _ = b.view(s)
        low = self.m.l if s > 0 else -self.m.h
        highs, out = np.flatnonzero(self.turns(h, w)), {}
        for q in np.flatnonzero(self.turns(-l, w)):
            x = np.searchsorted(highs, q, side="right")
            if x == len(highs):
                continue
            known, day = b.last[q + w], self.date[b.first[q]]
            end = known + 1 + np.searchsorted(self.date[known + 1:known + 1500], day, side="right")
            under = np.flatnonzero(low[known + 1:end] < l[q])
            if len(under):
                i = int(known + 1 + under[0])
                if highs[x] + w < len(b.last) and b.last[highs[x] + w] < i and (i not in out or out[i][0] < l[q]):
                    out[i] = (l[q], q)
        return out

    def check(self, i, out, s, limit, stop, target, d):
        """The sentences that are not true for one trade. Prices are signed by the side."""
        p, m, b, taken = self.p, self.m, self.b, self.taken[s]
        _, h5, _, _ = b.view(s)
        h, l, c = (m.h, m.l, m.c) if s > 0 else (-m.l, -m.h, -m.c)
        pay, get = (m.spr, 0 * m.spr) if s > 0 else (0 * m.spr, m.spr)     # a buy pays the spread at the entry, a sell at the exit
        same = lambda x, y: bool(np.isclose(x, y, rtol=0, atol=1e-7))
        false = []
        true = lambda words, ok: None if ok else false.append(words)
        sweep, low, brk, order = (int(np.searchsorted(m.t, d[k])) for k in ("sweep", "low", "break", "order"))
        true("sweep, then low, then break, then order, then fill", sweep <= low <= brk <= order < i)
        true("2 the level is the nearest valid M5 low of the day", sweep in taken and same(taken[sweep][0], s * d["level"])
             and b.t[taken[sweep][1]] == d["level_bar"])
        true("9 no later level was taken before the order", not any(x in taken for x in range(sweep + 1, order + 1)))
        here = self.window[sweep:i + 1]
        true("3 and 8 from the sweep to the fill everything lies in one session", here[0] > 0 and (here == here[0]).all()
             and self.date[sweep] == self.date[i])
        lowest = l[sweep:i].min()
        true("4 the low is the lowest since the sweep", l[low] == lowest and (l[low + 1:i] > lowest).all())
        a = max(low - 400, 0)
        peaks = np.flatnonzero(self.turns(h[a:low + 1], p["w1"])) + a
        true("4 the last M1 high before the low", len(peaks) > 0 and same(h[peaks[-1]], s * d["swing"]))
        true("4 the first M1 close beyond it", len(peaks) > 0 and c[brk] > h[peaks[-1]] and (c[low:brk] <= h[peaks[-1]]).all())
        q = int(np.searchsorted(b.last, low))
        true("5 the limit is the high of the M5 candle that made the low", same(h5[q], limit) and l[b.first[q]:b.last[q] + 1].min() == lowest)
        ready = lambda x: x >= b.last[q] and c[x] > h5[q] and self.side[x] == s
        true("1 and 5 the first close outside that candle, once it has closed, with the M15 side", ready(order) and not any(map(ready, range(brk, order))))
        done = int(np.searchsorted(b.last, order, side="right")) - 1
        true("6 the stop is 0.1 ATR below the low", same(lowest - p["buffer"] * self.atr[done], stop))
        true("7 the target is five times the risk", same(limit + p["rr"] * (limit - stop), target))
        through = l + pay <= limit - self.slip
        true("8 the fill is the first minute that trades through the limit", through[i] and not through[order + 1:i].any())
        true("8 the target did not trade before the fill", ((h - get)[order + 1:i] < target).all())
        true("9 the trade ends at the first touch of stop or target, or in time",
             ((l - get)[i:out] > stop).all() and ((h - get)[i + 1:out] < target).all() and out - i <= p["horizon"])
        return false


def audit(m, spec, rows, ex, slip):
    """{sentence: number of trades for which it is false}, and the number of trades read."""
    false, read = {}, 0
    for a, piece in se.pieces(m):
        inside = np.flatnonzero((rows[:, 0] >= a) & (rows[:, 0] < a + len(piece)))
        if not len(inside):
            continue
        story = Story(piece, spec, slip)
        for x in inside:
            s = int(rows[x, 2])
            for words in story.check(int(rows[x, 0]) - a, int(rows[x, 1]) - a, s, s * rows[x, 8], s * ex["sl"][x], s * ex["tp"][x],
                                     {k: v[x] for k, v in ex["detail"].items()}):
                false[words] = false.get(words, 0) + 1
            read += 1
    if (rows[1:, 0] < rows[:-1, 1]).any():
        false["one position at a time"] = int((rows[1:, 0] < rows[:-1, 1]).sum())
    return false, read
