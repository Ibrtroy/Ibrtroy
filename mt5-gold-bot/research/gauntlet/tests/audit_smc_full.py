"""Reads finished trades against the words of specs/smc_full_v1.json, sentence by sentence, from the
minutes alone.

The fast code and the slow robot agreed on every trade while both had missed two sentences of the
registration, because one reader wrote both. This file does not trade. It takes each trade and asks
of every sentence: is it true here? Breaks of structure come from the robot's chart, which the library
check covers. Everything is read as a buy; a sell has a minus sign."""
import numpy as np
import pandas as pd

import ref_smc_full as ref
from gauntlet import smc_exec as se
from gauntlet import smc_full as sf


class Candles:
    def __init__(self, m, tf):
        key = (m.t // (60 * tf)).astype(np.int64)
        self.first = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
        self.last = np.r_[self.first[1:], len(key)] - 1
        self.t = key[self.first] * 60.0 * tf
        self.o, self.c = m.o[self.first], m.c[self.last]
        self.h, self.l = np.maximum.reduceat(m.h, self.first), np.minimum.reduceat(m.l, self.first)

    def view(self, s):
        return (self.o, self.h, self.l, self.c) if s > 0 else (-self.o, -self.l, -self.h, -self.c)

    def at(self, t):
        return int(np.searchsorted(self.t, t, side="right") - 1)


class Story:
    """What a chart reader knows about one unbroken piece of minutes."""

    def __init__(self, m, spec, slip):
        self.m, self.p, self.rules, self.slip = m, spec["params"], spec["rules"], slip
        self.c = {tf: Candles(m, tf) for tf in (5, 60, 240)}
        self.side, self.broke, self.swing, self.before, last = {}, {}, {}, {}, []
        for tf, b in self.c.items():
            chart, seen, before = ref.Chart(tf, self.p["n5"] if tf == 5 else self.p["n"]), [], []
            for bar in zip(b.o.tolist(), b.h.tolist(), b.l.tolist(), b.c.tolist()):
                chart.now = bar
                chart.close()
                q = chart.swing(chart.broke)[2] if chart.broke else -1
                seen.append((chart.side, chart.broke, q))
                before.append(next((x[1] for x in chart.swings[:-7:-1] if x[0] == -chart.broke and x[2] < q), np.nan))
                if tf == 5:
                    last.append([chart.swing(k, back) for k in (1, -1) for back in (0, 1)])
            self.side[tf], self.broke[tf], self.swing[tf] = np.array(seen, np.int64).T
            self.before[tf] = np.array(before)                         # the swing on the other side before the broken one
        b = self.c[5]
        r = np.maximum(b.h[1:], b.c[:-1]) - np.minimum(b.l[1:], b.c[:-1])
        self.atr = np.r_[np.nan, pd.Series(r).rolling(14).mean().to_numpy()]
        self.levels(last)

    def levels(self, last):
        """Which level is alive at each M5 close and which one trades for the first time in the bar:
        Asia, yesterday, London, last equal pair. Signed so that they lie above the price."""
        m, b, J = self.m, self.c[5], len(self.c[5].t)
        ny = pd.to_datetime(m.t, unit="s", utc=True).tz_convert("America/New_York")
        minute = np.asarray(ny.hour * 60 + ny.minute)
        date = np.asarray((ny.tz_localize(None) - pd.Timestamp("1970-01-01")).days)
        utc = (m.t // 86400).astype(np.int64)
        size = dict(zip(*np.unique(utc, return_counts=True)))
        merge = {d: d + 1 for d, n in size.items() if (d + 3) % 7 == 6 and n < 360 and d + 1 in size}
        day = pd.Series(utc).replace(merge).to_numpy()
        late, morning, after = minute >= 1200, (minute >= 120) & (minute < 300), minute >= 300
        find = lambda table, key: pd.Series(key).map(table).to_numpy(float)
        self.live, self.hit = {}, {}
        for s in (1, -1):
            top = pd.Series(m.h if s > 0 else -m.l)
            days = top.groupby(day).max()
            asia, london = top[late].groupby(date[late]).max(), top[morning].groupby(date[morning]).max()
            value = [find(asia, date - 1), find(days.shift(1), day), np.where(after, find(london, date), np.nan)]
            since = [date, day, date * 2 + after]                       # the stretch in which the level stands
            live, hit = np.full((4, J), np.nan), np.zeros(J, np.int64)
            for x, (v, seg) in enumerate(zip(value, since)):
                high = top.groupby(seg).cummax().to_numpy()              # highest price since the level stands
                f, z = b.first, b.last
                earlier = np.where((f > 0) & (seg[f] == seg[np.maximum(f - 1, 0)]), high[np.maximum(f - 1, 0)], -np.inf)
                level = v[f]
                hit |= np.where((earlier <= level) & (high[z] > level), 1 << x, 0)
                live[x] = np.where(high[z] <= level, level, np.nan)
            pair, seen = np.nan, None
            h = b.view(s)[1]
            for j in range(J):
                if h[j] > pair:
                    hit[j] |= 8
                    pair = np.nan
                new, old = last[j][:2] if s > 0 else last[j][2:]
                if new and new != seen:
                    seen = new
                    if old and abs(new[1] - old[1]) <= self.p["tol"] * self.atr[j]:
                        pair = max(new[1] * s, old[1] * s)
                live[3, j] = pair
            self.live[s], self.hit[s] = live, hit

    def check(self, i, out, s, limit, stop, target, d):
        """The sentences that are not true for one trade. Prices are signed by the side."""
        p, rules, m, b, z = self.p, self.rules, self.m, self.c[5], self.c[int(d["tf"])]
        O, H, L, C = z.view(s)
        o, h, l, c = b.view(s)
        mh, ml = (m.h, m.l) if s > 0 else (-m.l, -m.h)
        pay, get = (m.spr, 0 * m.spr) if s > 0 else (0 * m.spr, m.spr)     # a buy pays the spread at the entry, a sell at the exit
        same = lambda x, y: bool(np.isclose(x, y, rtol=0, atol=1e-7))
        low_of = lambda x: x.min() if len(x) else np.inf
        high_of = lambda x: x.max() if len(x) else -np.inf
        false = []
        true = lambda words, ok: None if ok else false.append(words)
        tf, n = int(d["tf"]), p["n"]
        k, a = z.at(d["leg_break"]), z.at(d["leg_start"])
        q = int(self.swing[tf][k])
        true("1 the break is a first close beyond a swing", self.broke[tf][k] == s and C[k] > H[q])
        true("1 the swing is the highest of its ten candles", H[q] == H[q - n + 1:q + n + 1].max() and q + n <= k)
        between = L[q + 1:k]
        true("3 the leg starts at the lowest candle between the swing and the break", a == q + 1 + np.flatnonzero(between == between.min())[-1])
        low, older = L[a:k + 1].min(), s * self.before[tf][k]
        true("1 BOS above the swing low before the broken high, CHoCH below it", d["name"] == (sf.BOS if low > older else sf.CHOCH if low < older else 0))
        read = int(np.searchsorted(b.first, z.last[k + 1] + 1))          # the first M5 bar after the leg is known
        touch, brk, gap, order = (b.at(d[x]) for x in ("touch", "break", "gap", "order"))
        fill = int(np.searchsorted(b.last, i))
        true("6-7 touch, then break, then order, then fill", read <= touch < brk == order - 1 and order < fill <= order + p["wait"])
        first_run = H[a + 1:k + 2].max()
        run = max(first_run, h[read:touch + 1].max())
        lows, highs = (d["leg_low"], d["leg_high"]) if s > 0 else (-d["leg_high"], -d["leg_low"])
        true("3-4 the leg runs from its lowest to its highest price", same(low, lows) and same(run, highs))
        turn = read + int(np.argmax(h[read:touch + 1])) if run > first_run else read      # the pullback starts here
        true("10 the low of the leg did not trade", L[k + 1] >= low and low_of(l[read:fill]) >= low)
        true("10 the high of the leg did not trade after the touch", high_of(h[touch + 1:fill]) < run)
        closes = b.last[read:fill]
        for x, on in ((240, rules["h4_side"]), (tf, True)):
            known = np.searchsorted(self.c[x].last, closes, side="right") - 1
            true(f"2 {'H4' if x == 240 else 'the zone timeframe'} points this way until the fill", not on or (self.side[x][known] == s).all())
        true("10 the leg is not older than its limit", int(np.searchsorted(z.last, i)) <= k + p["max_age"])

        gaps = [x for x in range(max(a, 1), k + 1) if H[x - 1] < L[x + 1] and C[x] > O[x]]
        still = lambda x, bar: low_of(ml[z.last[x + 1] + 1:b.first[bar]]) > L[x + 1]        # no later low has touched it
        true("3 the leg left an open gap", not rules["need_gap"] or any(still(x, read) for x in gaps))
        zones = [(H[a], L[a], sf.BLOCK)] * rules["ob"] + [(L[x + 1], H[x - 1], sf.GAP) for x in gaps if rules["fvg"] and still(x, touch)]
        cheap = [x for x in zones if x[0] <= low + p["discount"] * (run - low) + 1e-9]
        near, far = (d["zone_top"], d["zone_bot"]) if s > 0 else (-d["zone_bot"], -d["zone_top"])
        best = max(cheap, default=(np.nan,) * 3, key=lambda x: (x[0], x[2] == sf.BLOCK))
        true("3-4 the zone is the highest cheap edge, and a gap is still open", same(best[0], near) and same(best[1], far) and best[2] == d["zone_kind"])
        true("6 the zone is touched for the first time in this pullback", l[touch] <= near and low_of(l[turn:touch]) > near)

        took = int(np.bitwise_or.reduce(self.hit[s * -1][turn:brk + 1]))
        true("5 liquidity traded for the first time in this pullback", took == int(d["taken"]) and (took > 0 or not rules["liquidity"]))
        true("6 M5 closes beyond its last swing", not rules["confirm"] or self.broke[5][brk] == s)
        lowest = l[touch:order + 1].min()
        bottom = touch + np.flatnonzero(l[touch:order + 1] == lowest)[-1]
        fits = [x for x in range(max(bottom, 1), brk + 1) if h[x - 1] < l[x + 1] and c[x] > o[x] and low_of(l[x + 2:order + 1]) > l[x + 1]]
        true("7 the limit is the edge of the newest open M5 gap of the move", bool(fits) and fits[-1] == gap and same(l[gap + 1], limit))
        ny = pd.Timestamp(b.t[order] + 300, unit="s", tz="UTC").tz_convert("America/New_York")
        clock = ny.hour + ny.minute / 60
        true("11 the order is placed in the hours", not rules["hours"] or 2 <= clock < 5 or 7 <= clock < 10)
        true("8 the stop is 0.1 ATR below the pullback", same(lowest - p["buffer"] * self.atr[order], stop))
        need = limit + p["min_rr"] * (limit - stop)
        above = [v for v in self.live[s][:, order] if v > h[order] and v >= need]
        true("9 the target is the nearest level that pays, else the high of the leg", same(min(above) if above else run, target) and target >= need)
        go = b.last[order] + 1
        through = ml + pay <= limit - self.slip
        true("7 the fill is the first minute that trades through the limit", through[i] and not through[go:i].any())
        true("10 the target did not trade before the fill", high_of((mh - get)[go:i]) < target)
        true("8-9 the trade ends at the first touch of stop or target, or in time",
             low_of((ml - get)[i:out]) > stop and high_of((mh - get)[i + 1:out]) < target and out - i <= p["horizon"])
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
