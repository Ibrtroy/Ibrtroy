"""Slow, line-by-line Python port of SMC_Gold.mq5 (MQL5 CodeBase 77639, Ali Rajput, open source).

Only used to check gauntlet/smc_gold.py. Function names, order of calls and state variables
follow the MQL5 source; everything around them is a tiny terminal fed with M1 bid bars:
- a tick is the open of an M1 bar (OnTick) followed by its high/low (server side stop/target);
- the server closes a position at the open tick before the expert sees that tick;
- inside a minute the stop comes before the target;
- market orders pay `slip`; stops pay `slip`; targets fill at the target price.
Two research settings differ from the live code and are the same in the fast engine: risk is
1% of the STARTING balance with unrounded volume, and the trend EMA starts from the mean of its
first `ema` closes and blocks trades before that (the live code has years of history).
"""
from __future__ import annotations

InpSwingLookback, InpConfirmBars, InpATRPeriod = 5, 3, 14
InpMinSweepATR, InpSLBufferATR, InpMinSLATR, InpMinConfirmATR = 0.15, 0.10, 0.50, 0.30
InpTrendEMA, InpRewardRatio = 50, 2.0
InpMaxSpread, InpMinSLToSpread, MinGap = 0.60, 3.0, 0.05      # points x 0.01
ChartSeconds = 900                                           # the chart the expert sits on


class Terminal:
    def __init__(self, t, o, h, l, c, spr, nymin, risk_usd, slip, delay=0):
        self.t, self.o, self.h, self.l, self.c, self.spr, self.nymin = t, o, h, l, c, spr, nymin
        self.risk_usd, self.slip, self.delay = risk_usd, slip, delay
        self.trades = []
        self.pos = None
        self.order = None
        # chart (M15) and H1 bars seen so far: lists of [open_time, open, high, low, close]
        self.m15, self.h1 = [], []
        self.ema, self.h1_closed = None, []
        # expert state
        self.g_swingHigh = self.g_swingLow = 0.0
        self.g_swingHighUsed = self.g_swingLowUsed = True
        self.g_pendActive = self.g_pendIsBuy = False
        self.g_obHigh = self.g_obLow = self.g_sweepExtreme = 0.0
        self.g_pendBars = 0
        self.g_lastBarTime = 0

    # ------------------------------------------------------------- series access, index 0 = forming bar
    def iOpen(self, k): return self.m15[-1 - k][1]
    def iHigh(self, k): return self.m15[-1 - k][2]
    def iLow(self, k): return self.m15[-1 - k][3]
    def iClose(self, k): return self.m15[-1 - k][4]

    def GetATR(self):
        """iATR buffer of the last closed bar: mean of its last 14 true ranges."""
        if len(self.m15) < InpATRPeriod + 2:
            return 0.0
        s = 0.0
        for k in range(1, InpATRPeriod + 1):
            pc = self.iClose(k + 1)
            s += max(self.iHigh(k), pc) - min(self.iLow(k), pc)
        return s / InpATRPeriod

    # ------------------------------------------------------------- expert functions
    def IsNewBar(self):
        t = self.m15[-1][0]
        if t == self.g_lastBarTime:
            return False
        self.g_lastBarTime = t
        return True

    def TrendAllows(self, isBuy):
        if self.ema is None:
            return False
        cl = self.h1[-1][4]
        k = 2.0 / (InpTrendEMA + 1)
        ema0 = cl * k + self.ema * (1 - k)                    # buffer 0 includes the forming bar
        return cl > ema0 if isBuy else cl < ema0

    def MarketOpenForEntry(self):
        return not (16 * 60 + 45 <= self.nymin[self.i] < 18 * 60)

    def UpdateSwingPoints(self):
        need = InpSwingLookback * 2 + 5
        if len(self.m15) < need:
            return
        pivot = InpSwingLookback + 1
        isHigh = isLow = True
        for k in range(1, InpSwingLookback + 1):
            if self.iHigh(pivot - k) > self.iHigh(pivot) or self.iHigh(pivot + k) > self.iHigh(pivot):
                isHigh = False
            if self.iLow(pivot - k) < self.iLow(pivot) or self.iLow(pivot + k) < self.iLow(pivot):
                isLow = False
        if isHigh:
            self.g_swingHigh = self.iHigh(pivot)
            self.g_swingHighUsed = False
        if isLow:
            self.g_swingLow = self.iLow(pivot)
            self.g_swingLowUsed = False

    def CheckForSweep(self):
        atr = self.GetATR()
        if atr <= 0.0:
            return
        hi1, lo1, op1, cl1 = self.iHigh(1), self.iLow(1), self.iOpen(1), self.iClose(1)
        if (not self.g_swingHighUsed and self.g_swingHigh > 0.0
                and hi1 > self.g_swingHigh + InpMinSweepATR * atr and cl1 < self.g_swingHigh):
            self.g_swingHighUsed = True
            if self.TrendAllows(False):
                self.g_pendActive, self.g_pendIsBuy = True, False
                self.g_obHigh, self.g_obLow = max(op1, cl1), min(op1, cl1)
                self.g_sweepExtreme, self.g_pendBars = hi1, 0
            return
        if (not self.g_swingLowUsed and self.g_swingLow > 0.0
                and lo1 < self.g_swingLow - InpMinSweepATR * atr and cl1 > self.g_swingLow):
            self.g_swingLowUsed = True
            if self.TrendAllows(True):
                self.g_pendActive, self.g_pendIsBuy = True, True
                self.g_obHigh, self.g_obLow = max(op1, cl1), min(op1, cl1)
                self.g_sweepExtreme, self.g_pendBars = lo1, 0

    def CheckConfirmation(self):
        self.g_pendBars += 1
        if self.g_pendBars > InpConfirmBars:
            self.g_pendActive = False
            return
        cl1 = self.iClose(1)
        if (cl1 <= self.g_obHigh) if self.g_pendIsBuy else (cl1 >= self.g_obLow):
            return
        self.g_pendActive = False
        atr = self.GetATR()
        if atr <= 0.0:
            return
        if self.iHigh(1) - self.iLow(1) < InpMinConfirmATR * atr:
            return
        self.OpenTrade(self.g_pendIsBuy, atr)

    def OpenTrade(self, isBuy, atr):
        if not self.MarketOpenForEntry():
            return
        spread = self.spr[self.i]
        if spread > InpMaxSpread:
            return
        bid = self.o[self.i]
        price = bid + spread if isBuy else bid
        sl = self.g_sweepExtreme - InpSLBufferATR * atr if isBuy else self.g_sweepExtreme + InpSLBufferATR * atr
        slDist = price - sl if isBuy else sl - price
        if slDist < InpMinSLATR * atr or slDist < spread * InpMinSLToSpread:
            return
        self.order = dict(isBuy=isBuy, sl=sl, qty=self.risk_usd / slDist, at=self.i + self.delay)

    def OnTick(self):
        if not self.IsNewBar():
            return
        if self.pos is not None or self.order is not None:    # a sent order is a position to come
            return
        self.UpdateSwingPoints()
        if self.g_pendActive:
            self.CheckConfirmation()
        else:
            self.CheckForSweep()

    # ------------------------------------------------------------- the server
    def fill(self, i):
        od, self.order = self.order, None
        fill = self.o[i] + self.spr[i] + self.slip if od["isBuy"] else self.o[i] - self.slip
        risk = max(fill - od["sl"] if od["isBuy"] else od["sl"] - fill, MinGap)
        self.pos = dict(isBuy=od["isBuy"], entry=fill, qty=od["qty"], i=i,
                        sl=fill - risk if od["isBuy"] else fill + risk,
                        tp=fill + InpRewardRatio * risk if od["isBuy"] else fill - InpRewardRatio * risk)

    def close(self, i, px, why):
        p, self.pos = self.pos, None
        pnl = (px - p["entry"] if p["isBuy"] else p["entry"] - px) * p["qty"]
        self.trades.append((p["i"], i, 1 if p["isBuy"] else -1, p["entry"], p["qty"], pnl, why))

    def server_open(self, i):
        p = self.pos
        if p is None:
            return
        px = self.o[i] if p["isBuy"] else self.o[i] + self.spr[i]
        if (px <= p["sl"]) if p["isBuy"] else (px >= p["sl"]):
            self.close(i, px - self.slip if p["isBuy"] else px + self.slip, "sl")
        elif (px >= p["tp"]) if p["isBuy"] else (px <= p["tp"]):
            self.close(i, p["tp"], "tp")

    def server_range(self, i):
        p = self.pos
        if p is None:
            return
        s = 0.0 if p["isBuy"] else self.spr[i]
        hi, lo = self.h[i] + s, self.l[i] + s
        if (lo <= p["sl"]) if p["isBuy"] else (hi >= p["sl"]):
            self.close(i, p["sl"] - self.slip if p["isBuy"] else p["sl"] + self.slip, "sl")
        elif (hi >= p["tp"]) if p["isBuy"] else (lo <= p["tp"]):
            self.close(i, p["tp"], "tp")

    def new_minute(self, i):
        """Start or extend the forming bars with the first tick of minute i."""
        for bars, sec in ((self.m15, ChartSeconds), (self.h1, 3600)):
            t = int(self.t[i]) // sec * sec
            if not bars or bars[-1][0] != t:
                if bars and bars is self.h1:
                    self.close_h1(bars[-1][4])
                bars.append([t, self.o[i], self.o[i], self.o[i], self.o[i]])
            else:
                b = bars[-1]
                b[2], b[3], b[4] = max(b[2], self.o[i]), min(b[3], self.o[i]), self.o[i]

    def close_h1(self, cl):
        if self.ema is None:
            self.h1_closed.append(cl)
            if len(self.h1_closed) == InpTrendEMA:
                self.ema = sum(self.h1_closed) / InpTrendEMA
        else:
            k = 2.0 / (InpTrendEMA + 1)
            self.ema = cl * k + self.ema * (1 - k)

    def end_minute(self, i):
        for bars in (self.m15, self.h1):
            b = bars[-1]
            b[2], b[3], b[4] = max(b[2], self.h[i]), min(b[3], self.l[i]), self.c[i]

    def run(self):
        n = len(self.c)
        for i in range(n):
            self.i = i
            self.new_minute(i)
            if self.pos is not None and i == n - 1:           # the data ends: closed at the last open
                self.server_open(i)
                if self.pos is not None:
                    p = self.pos
                    px = self.o[i] - self.slip if p["isBuy"] else self.o[i] + self.spr[i] + self.slip
                    self.close(i, px, "end")
                break
            self.server_open(i)
            if self.order is not None and self.order["at"] == i:
                self.fill(i)
            self.OnTick()
            if self.order is not None and self.order["at"] == i:
                self.fill(i)
            self.server_range(i)
            self.end_minute(i)
        return self.trades
