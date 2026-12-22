"""A slow robot for the complete SMC chain. It receives one minute at a time and keeps what it knows in
plain lists, so it cannot see the future. Written from the rule table of specs/smc_full_v1.json, not
from gauntlet/smc_full.py, and used only to check that file: in the tests on simulated prices, and in
runs/smc_full/run_full.py on two real years.

Prices of a sell are held with a minus sign, so every rule is written once, for a buy."""
import datetime as dt
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
WINDOWS = ((120, 300), (420, 600))
ASIA, YESTERDAY, LONDON, EQUAL, LEG = range(5)


def view(bar, s):
    o, h, l, c = bar
    return bar if s > 0 else (-o, -l, -h, -c)


class Chart:
    """Closed candles of one timeframe, with the swings, breaks and side read from them."""

    def __init__(self, tf, n):
        self.tf, self.n, self.key, self.now = tf, n, None, None
        self.bars, self.swings, self.broken = [], [], set()
        self.side = self.broke = 0
        self.pending = None                                        # a break waits one bar to become a leg

    def swing(self, kind, back=0):
        found = [s for s in self.swings[-6:] if s[0] == kind]
        return found[-1 - back] if len(found) > back else None

    def close(self):
        self.bars.append(tuple(self.now))
        k = len(self.bars) - 1
        q, a = k - self.n, k - 2 * self.n + 1
        if a >= 0:
            window = self.bars[a:k + 1]
            if self.bars[q][1] == max(b[1] for b in window):
                self.put(1, self.bars[q][1], q)
            elif self.bars[q][2] == min(b[2] for b in window):
                self.put(-1, self.bars[q][2], q)
        self.broke = 0
        price = self.bars[k][3]
        for kind in (1, -1):
            s = self.swing(kind)
            if s and s not in self.broken and (price - s[1]) * kind > 0:
                self.broken.add(s)
                self.broke = self.side = kind
                break
        waiting, self.pending = self.pending, (self.broke, k, self.swing(self.broke)[2]) if self.broke else None
        return waiting

    def put(self, kind, level, q):
        if self.swings and self.swings[-1][0] == kind:
            if (level - self.swings[-1][1]) * kind > 0:
                self.swings[-1] = (kind, level, q)
        else:
            self.swings.append((kind, level, q))


class Days:
    """Ranges that have a name: yesterday (UTC, a short Sunday belongs to Monday), Asia, London."""

    def __init__(self):
        self.asia, self.london, self.groups, self.day = {}, {}, [], None

    @staticmethod
    def clock(t):
        x = dt.datetime.fromtimestamp(t, NY)
        return x.hour * 60 + x.minute, x.date().toordinal()

    def levels(self, minute, day, t):
        """(high, low) of Asia, yesterday and London as known just before this minute trades."""
        d = int(t) // 86400
        g = self.groups
        same = bool(g) and (d == self.day or (d == self.day + 1 and g[-1][2] == {self.day} and self.sunday(self.day) and g[-1][3] < 360))
        prev = (g[-2] if len(g) > 1 else None) if same else (g[-1] if g else None)
        return (self.asia.get(day - 1), prev and (prev[0], prev[1]), self.london.get(day) if minute >= 300 else None)

    @staticmethod
    def sunday(d):
        return (d + 3) % 7 == 6

    def add(self, minute, day, t, h, l):
        d, g = int(t) // 86400, self.groups
        merge = g and d == self.day + 1 and g[-1][2] == {self.day} and self.sunday(self.day) and g[-1][3] < 360
        if g and (d == self.day or merge):
            g[-1][0], g[-1][1] = max(g[-1][0], h), min(g[-1][1], l)
            g[-1][2].add(d)
            g[-1][3] += 1
        else:
            g.append([h, l, {d}, 1])
            del g[:-3]
        self.day = d
        for book, on in ((self.asia, minute >= 1200), (self.london, 120 <= minute < 300)):
            if on:
                old = book.get(day, (h, l))
                book[day] = (max(old[0], h), min(old[1], l))


class Pool:
    """Liquidity on one side, prices signed so that it lies above."""

    def __init__(self):
        self.value, self.live = [None] * 4, [False] * 4
        self.before, self.last = None, None

    def close(self, high, named, chart, kind, tol):
        hit = set()
        for q, v in enumerate(named):
            if v != self.value[q]:
                self.value[q] = v
                self.live[q] = v is not None and not (self.before is not None and self.before > v)
        for q in range(4):
            if self.live[q] and high > self.value[q]:
                hit.add(q)
                self.live[q] = False
        new, old = chart.swing(kind), chart.swing(kind, 1)
        if new and new != self.last:
            self.last = new
            if old and tol is not None and abs(new[1] - old[1]) <= tol:
                self.value[EQUAL], self.live[EQUAL] = max(new[1] * kind, old[1] * kind), True
        self.before = high
        return hit

    def open_levels(self):
        return [self.value[q] for q in range(4) if self.live[q]]


class Leg:
    def __init__(self, chart, s, k, q, rules):
        at = lambda i: view(chart.bars[i], s)
        low_bar = min(range(q + 1, k), key=lambda i: (at(i)[2], -i))
        self.low = min(at(i)[2] for i in range(low_bar, k + 1))
        self.run = max(at(i)[1] for i in range(low_bar + 1, k + 2))
        self.block = [at(low_bar)[1]] if rules["ob"] else []
        gaps = [at(i + 1)[2] for i in range(max(low_bar, 1), k + 1)
                if at(i - 1)[1] < at(i + 1)[2] and at(i)[3] > at(i)[0]
                and all(at(r)[2] > at(i + 1)[2] for r in range(i + 2, k + 2))]
        self.gaps = gaps if rules["fvg"] else []                   # those that are still open
        self.valid = at(k + 1)[2] >= self.low and bool(self.block + self.gaps) and (bool(gaps) or not rules["need_gap"])
        self.chart, self.s, self.k = chart, s, k
        self.touched = self.confirmed = None
        self.taken, self.order = False, None
        self.dead = False


class Robot:
    def __init__(self, spec, slip):
        p = self.p = spec["params"]
        self.rules, self.slip = spec["rules"], slip
        self.m5, self.h1, self.h4 = Chart(5, p["n5"]), Chart(60, p["n"]), Chart(240, p["n"])
        self.days, self.legs = Days(), []
        self.above, self.below = Pool(), Pool()                    # highs, and lows with a minus sign
        self.i, self.tr, self.named = -1, [], (None, None, None)
        self.trade, self.trades, self.last = None, [], None

    # -------------------------------------------------------------- closed candles

    def close_candles(self, t):
        new = []
        for chart in (self.h4, self.h1):
            key = int(t) // (60 * chart.tf)
            if chart.key is not None and key != chart.key:
                broke = chart.close()
                if broke:
                    s, k, q = broke
                    leg = Leg(chart, s, k, q, self.rules)
                    if leg.valid:
                        new.append(leg)
        key = int(t) // 300
        if self.m5.key is not None and key != self.m5.key:
            self.m5.close()
            self.on_m5((self.m5.key + 1) * 300)
            self.legs = [x for x in self.legs if not x.dead]
        self.legs += new

    def on_m5(self, closing_time):
        bars, j = self.m5.bars, len(self.m5.bars) - 1
        o, h, l, c = bars[j]
        if j:
            y = bars[j - 1][3]
            self.tr = (self.tr + [max(h, y) - min(l, y)])[-14:]
        atr = sum(self.tr) / 14 if len(self.tr) == 14 else None
        tol = None if atr is None else self.p["tol"] * atr
        highs = [x and x[0] for x in self.named]
        lows = [x and -x[1] for x in self.named]
        hit = {-1: self.above.close(h, highs, self.m5, 1, tol), 1: self.below.close(-l, lows, self.m5, -1, tol)}
        minute = self.days.clock(closing_time)[0]
        self.open_hours = any(a <= minute < b for a, b in WINDOWS) or not self.rules["hours"]
        for leg in self.legs:
            self.step(leg, j, atr, hit[leg.s])

    def step(self, leg, j, atr, hit):
        s, p, rules = leg.s, self.p, self.rules
        o, h, l, c = view(self.m5.bars[j], s)
        if l < leg.low or leg.chart.side != s or (rules["h4_side"] and self.h4.side != s):
            leg.dead = True
            return
        if leg.order and j - leg.order["bar"] >= p["wait"]:
            leg.order = None
        if leg.touched is None:
            if h > leg.run:
                leg.run, leg.taken = h, False
            leg.taken = leg.taken or bool(hit)
            half = leg.low + p["discount"] * (leg.run - leg.low)
            good = [z for z in leg.block + leg.gaps if z <= half]
            if good and l <= max(good):
                leg.touched, leg.low_bar, leg.lowest = j, j, l
            leg.gaps = [z for z in leg.gaps if l > z]              # price has been there: not open any more
        else:
            if h >= leg.run:
                leg.dead = True
                return
            leg.taken = leg.taken or bool(hit)
            if l <= leg.lowest:
                leg.low_bar, leg.lowest = j, l
            if leg.confirmed is not None and not leg.order:
                self.place(leg, j, atr)
            leg.confirmed = None
            if not leg.order and (self.m5.broke == s or not rules["confirm"]) and (leg.taken or not rules["liquidity"]):
                leg.confirmed = j
        if len(leg.chart.bars) - 1 >= leg.k + p["max_age"]:
            leg.dead = True

    def place(self, leg, d, atr):
        at = lambda i: view(self.m5.bars[i], leg.s)
        for i in range(leg.confirmed, max(leg.low_bar, 1) - 1, -1):
            edge = at(i + 1)[2]
            if at(i - 1)[1] < edge and at(i)[3] > at(i)[0] and all(at(r)[2] > edge for r in range(i + 2, d + 1)):
                break
        else:
            return
        stop = leg.lowest - self.p["buffer"] * atr
        need = edge + self.p["min_rr"] * (edge - stop)
        levels = self.above.open_levels() if leg.s > 0 else self.below.open_levels()
        paying = sorted(v for v in levels if v >= need and v > at(d)[1])
        target = paying[0] if paying else leg.run
        if target >= need and self.open_hours:
            leg.order = {"bar": d, "limit": edge, "stop": stop, "target": target}

    # -------------------------------------------------------------- minutes

    def minute(self, t, o, h, l, c, spread):
        self.i += 1
        self.close_candles(t)
        ny, day = self.days.clock(t)
        if int(t) // 300 != self.m5.key:
            self.named = self.days.levels(ny, day, t)
        self.last = (o, spread, self.trade and dict(self.trade), len(self.trades))
        blocked = self.manage(o, h, l, spread)
        ready = []
        for leg in self.legs:
            if not leg.order:
                continue
            x = leg.order
            ask, s = spread if leg.s > 0 else 0.0, leg.s
            low, high = view((o, h, l, c), s)[2], view((o, h, l, c), s)[1]
            if low + ask <= x["limit"] - self.slip:
                ready.append(leg)
            elif high - (spread - ask) >= x["target"]:
                leg.order = None
        ready.sort(key=lambda x: (-x.chart.tf, -x.k))
        for leg in ready:
            leg.dead = True
            if not self.trade and not blocked:
                x = leg.order
                self.trade = {"fill": self.i, "side": leg.s, "limit": leg.s * x["limit"], "stop": leg.s * x["stop"],
                              "target": leg.s * x["target"]}
                blocked = self.manage(o, h, l, spread, first=True)
        self.legs = [x for x in self.legs if not x.dead]
        for chart in (self.m5, self.h1, self.h4):
            key = int(t) // (60 * chart.tf)
            if key != chart.key:
                chart.key, chart.now = key, [o, h, l, c]
            else:
                chart.now[1], chart.now[2], chart.now[3] = max(chart.now[1], h), min(chart.now[2], l), c
        self.days.add(ny, day, t, h, l)

    def leave(self, price, why):
        x = self.trade
        x.update(exit=self.i, why=why, r=(price - x["limit"]) * x["side"] / abs(x["limit"] - x["stop"]))
        self.trades.append(x)
        self.trade = None
        return why != "time"

    def at_time(self, o, spread):
        """The last open of a trade that ran out of time."""
        s, x = self.trade["side"], self.trade
        price = o if s > 0 else o + spread
        if (price - x["target"]) * s >= 0:
            return self.leave(x["target"], "target")
        return self.leave(price - s * self.slip, "stop" if (price - x["stop"]) * s <= 0 else "time")

    def manage(self, o, h, l, spread, first=False):
        """Returns True if the trade ended in this minute in a way that blocks a new one."""
        x = self.trade
        if not x:
            return False
        s, cost = x["side"], 0.0 if x["side"] > 0 else spread
        opening, best, worst = o + cost, (h if s > 0 else l) + cost, (l if s > 0 else h) + cost
        if not first and self.i - x["fill"] >= self.p["horizon"]:
            return self.at_time(o, spread)
        if not first and (opening - x["stop"]) * s <= 0:
            return self.leave(opening - s * self.slip, "stop")
        if not first and (opening - x["target"]) * s >= 0:
            return self.leave(x["target"], "target")
        if (worst - x["stop"]) * s <= 0:
            return self.leave(x["stop"] - s * self.slip, "stop")
        if not first and (best - x["target"]) * s >= 0:
            return self.leave(x["target"], "target")
        return False

    def finish(self):
        """The data ends: an open trade leaves at the open of the last minute."""
        o, spread, before, n = self.last
        self.trades, self.trade = self.trades[:n], before
        if self.trade:
            self.at_time(o, spread)
        return self.trades
