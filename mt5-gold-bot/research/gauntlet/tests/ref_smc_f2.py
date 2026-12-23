"""A slow robot for F2. It receives one minute at a time and keeps what it knows in plain lists, so it
cannot see the future. Written from the rule table of specs/smc_f2_v1.json, not from gauntlet/smc_f2.py,
and used only to check that file. How a trade ends is taken over from the robot of F1.

Prices of a sell are held with a minus sign, so every rule is written once, for a buy."""
import ref_smc_full as ref
from ref_smc_full import WINDOWS, Chart, Days, view


class Half:
    """One direction: the lows that can be taken, the search after a sweep and the waiting order."""

    def __init__(self, s):
        self.s, self.levels, self.search, self.order = s, [], None, None


class Robot(ref.Robot):
    def __init__(self, spec, slip):
        self.p, self.slip = spec["params"], slip
        self.m15, self.clock = Chart(self.p["side_tf"], self.p["n"]), Days.clock
        self.m5, self.m1, self.now5, self.key5 = [], [], None, None      # closed M5 candles, all minutes, the open candle
        self.tr, self.halves = [], (Half(1), Half(-1))
        self.i, self.trade, self.trades, self.last = -1, None, [], None

    def session(self, t):
        minute, day = self.clock(t)
        return next(((day, x) for x, (a, b) in enumerate(WINDOWS) if a <= minute < b), None)

    # -------------------------------------------------------------- what the last minute changed, read before the next one trades

    def think(self, t):
        if int(t) // (60 * self.m15.tf) != self.m15.key:
            self.m15.close()
        closed = int(t) // 300 != self.key5
        if closed:
            self.m5.append(tuple(self.now5))
            if len(self.m5) > 1:
                (_, h, l, _), y = self.m5[-1][1], self.m5[-2][1][3]
                self.tr = (self.tr + [max(h, y) - min(l, y)])[-14:]
        for half in self.halves:
            self.after_minute(half)
            if closed:
                self.after_candle(half)

    def after_minute(self, half):
        s, j = half.s, self.i
        t, bar = self.m1[j]
        _, h, l, c = view(bar, s)
        gone = [x for x in half.levels if l < x["price"]]
        half.levels = [x for x in half.levels if l >= x["price"]]
        gone = [x["price"] for x in gone if x["valid"]]
        if gone and self.session(t) and not half.order:                  # rule 3
            half.search = {"level": max(gone), "sweep": j, "low": None, "broke": False}
        x = half.search
        if not x:
            return
        if x["low"] is None or l <= x["low"]:                            # a new extreme starts the search again
            half.order = None
            x.update(low=l, broke=False, candle=len(self.m5) - (int(t) // 300 != self.key_now), swing=self.last_high(s, j))
        x["broke"] = x["broke"] or (x["swing"] is not None and c > x["swing"])        # rule 4
        if x["broke"] and not half.order and x["candle"] < len(self.m5) and len(self.tr) == 14 and self.m15.side == s:
            edge = view(self.m5[x["candle"]][1], s)[1]                   # rule 5
            if c > edge:
                stop = x["low"] - self.p["buffer"] * sum(self.tr) / 14
                half.order = {"limit": edge, "stop": stop, "target": edge + self.p["rr"] * (edge - stop), "session": self.session(t)}

    def last_high(self, s, j):
        """The last M1 high before the extreme: higher than its neighbours, and both have closed."""
        w = self.p["w1"]
        high = lambda q: view(self.m1[q][1], s)[1]
        for q in range(j - w, max(w - 1, j - 400), -1):
            if all(high(q) > high(q - r) and high(q) > high(q + r) for r in range(1, w + 1)):
                return high(q)
        return None

    def after_candle(self, half):                                        # rule 2
        w, s = self.p["w5"], half.s
        q, at = len(self.m5) - 1 - w, lambda i, k: view(self.m5[i][1], s)[k]
        today = self.clock(self.m5[-1][0])[1]
        half.levels = [x for x in half.levels if x["day"] == today]
        if q < w:
            return
        if all(at(q, 1) > at(q + r, 1) for r in range(-w, w + 1) if r):
            for x in half.levels:
                x["valid"] = x["valid"] or x["candle"] < q
        if all(at(q, 2) < at(q + r, 2) for r in range(-w, w + 1) if r) and self.clock(self.m5[q][0])[1] == today:
            half.levels.append({"price": at(q, 2), "candle": q, "day": today, "valid": False})

    # -------------------------------------------------------------- minutes

    def minute(self, t, o, h, l, c, spread):
        if self.m1:
            self.key_now = int(t) // 300
            self.think(t)
        self.i += 1
        if self.m1 and self.clock(t)[1] != self.clock(self.m1[-1][0])[1]:
            for half in self.halves:
                half.levels = []
        self.last = (o, spread, self.trade and dict(self.trade), len(self.trades))
        blocked, here = self.manage(o, h, l, spread), self.session(t)
        for half in self.halves:
            x, s = half.order, half.s
            if not here or (self.m1 and here != self.session(self.m1[-1][0])):
                half.search = half.order = x = None                      # rule 8
            if not x:
                continue
            _, high, low, _ = view((o, h, l, c), s)
            ask = spread if s > 0 else 0.0
            if low + ask <= x["limit"] - self.slip:
                half.search = half.order = None                          # rule 9
                if not self.trade and not blocked:
                    self.trade = {"fill": self.i, "side": s, **{k: s * x[k] for k in ("limit", "stop", "target")}}
                    blocked = self.manage(o, h, l, spread, first=True)
            elif high - (spread - ask) >= x["target"]:
                half.search = half.order = None
        self.m1.append((t, (o, h, l, c)))
        if int(t) // 300 != self.key5:
            self.key5, self.now5 = int(t) // 300, [t, [o, h, l, c]]
        else:
            b = self.now5[1]
            b[1], b[2], b[3] = max(b[1], h), min(b[2], l), c
        key = int(t) // (60 * self.m15.tf)
        if key != self.m15.key:
            self.m15.key, self.m15.now = key, [o, h, l, c]
        else:
            b = self.m15.now
            b[1], b[2], b[3] = max(b[1], h), min(b[2], l), c
