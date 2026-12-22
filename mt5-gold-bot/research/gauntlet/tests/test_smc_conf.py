"""S3 and S4, the two complete rule sets of github.com/Yousuf6273/smc-backtester, written again from
their published definitions. Hand-made candles with known answers, then a second implementation
that is fed one closed bar at a time, so it cannot see the future."""
import numpy as np
import pytest

from gauntlet import smc_conf as cf
from gauntlet import smc_exec as se
from gauntlet import smc_parts as sp
from gauntlet import smc_placebo as pb

# swing length 1: a high at 1, a low at 3, first break at 5, higher high and higher low, break at 10,
# then a close under the higher low at 12
WALK = np.array([(50, 51, 49, 50), (50, 54, 50, 53), (53, 53.5, 51, 51.5), (51.5, 52, 48, 49), (49, 53, 48.5, 52.5),
                 (52.5, 55, 52, 54.5), (54.5, 58, 54, 57), (57, 57.5, 53, 53.5), (53.5, 54, 50, 51),
                 (51, 56, 50.5, 55.5), (55.5, 59, 55, 58.5), (58.5, 59.5, 57, 57.5), (57.5, 58, 49, 49.5),
                 (49.5, 50, 47, 48)], float)


def cols(rows):
    return tuple(np.asarray(rows, float)[:, i].copy() for i in range(4))


def at(a):
    return {int(k): int(a[k]) for k in np.flatnonzero(a)}


def test_breaks_are_named_by_the_trend_of_the_labels():
    o, h, l, c = cols(WALK)
    st = cf.structure(h, l, c, 1)
    assert at(st["choch"]) == {5: 1, 12: -1} and at(st["bos"]) == {10: 1}
    # the break flips the trend for its own bar only: the labels (HH, HL) rule again on the next one
    assert st["trend"][12] == -1 and st["trend"][13] == 1
    assert (st["hi"][11], st["hi_i"][11], st["lo"][11], st["lo_i"][11]) == (58, 6, 50, 8)
    assert np.isnan(st["hi"][1]) and st["hi"][2] == 54                 # known one bar after the pivot


def test_a_tie_is_not_a_swing():
    o, h, l, c = cols([(9, 10, 8, 9), (9, 12, 8, 11), (11, 12, 9, 10), (10, 11, 8.5, 9), (9, 10, 8, 9)])
    assert np.isnan(cf.structure(h, l, c, 1)["hi"]).all()


def test_order_block_is_the_last_opposite_candle_before_the_displacement():
    o, h, l, c = cols(WALK)
    st, atr = cf.structure(h, l, c, 1), np.ones(len(c))
    z = cf.order_blocks(o, h, l, c, atr, st, body_atr=1.5, max_gap=3)
    assert list(zip(z["kc"], z["side"], z["top"], z["bot"])) == [(5, 1, 52, 48), (10, 1, 54, 50), (12, -1, 59, 55)]
    assert len(cf.order_blocks(o, h, l, c, atr, st, body_atr=10, max_gap=3)["kc"]) == 0      # no displacement
    assert len(cf.order_blocks(o, h, l, c, atr, st, body_atr=1.5, max_gap=1)["kc"]) == 0     # block too far back


def test_a_zone_signals_once_and_its_failure_still_moves_the_stop_zone():
    # zone 8-10, known at bar 0: visited at 2, closed through at 4, retested from below at 6
    h, l, c = (np.array(x, float) for x in ([12, 12, 11, 11, 9, 7.9, 8.2, 9], [11, 10.5, 9.5, 9, 7, 7, 7.5, 7.5],
                                            [11, 11, 9.7, 9, 7.5, 7.8, 7.9, 8]))
    z = {"kc": np.array([0]), "side": np.array([1]), "top": np.array([10.0]), "bot": np.array([8.0])}
    long, short, top, bot = cf.visits(h, l, c, z, 300)
    assert at(long) == {2: 1} and not short.any()
    assert np.flatnonzero(np.isfinite(top)).tolist() == [2, 6] and top[6] == 10 and bot[6] == 8
    assert np.flatnonzero(np.isfinite(cf.visits(h, l, c, z, 5)[2])).tolist() == [2]          # too old at bar 6
    c2 = c.copy()
    c2[2] = 7.9                                                                              # closes through it at once
    assert not cf.visits(h, l, c2, z, 300)[0].any()


def test_gaps_need_no_candle_colour():
    o, h, l, c = cols([(10, 11, 9, 10), (12, 13, 10, 11), (12, 14, 11.5, 13), (9, 10, 8, 9), (9, 9.5, 8, 9)])
    z = cf.gaps(h, l)
    assert list(zip(z["kc"], z["side"], z["top"], z["bot"])) == [(2, 1, 11.5, 11), (4, -1, 11.5, 9.5)]


def test_retracement_band_follows_the_latest_leg():
    hi, lo = np.array([110.0, 110, 110, np.nan]), np.array([100.0, 100, 100, 100])
    c = np.array([103.0, 104, 107, 103])
    up = cf.retracement(c, hi, lo, np.array([9, 9, 9, 9]), np.array([5, 5, 5, 5]), 0.62, 0.79)
    assert at(up[0]) == {0: 1} and not up[1].any() and up[2][0] == pytest.approx(103.8) and up[3][0] == pytest.approx(102.1)
    dn = cf.retracement(c, hi, lo, np.array([5, 5, 5, 5]), np.array([9, 9, 9, 9]), 0.62, 0.79)
    assert at(dn[1]) == {2: 1} and not dn[0].any() and dn[3][2] == pytest.approx(106.2)


def test_sweeps_use_the_finished_day_and_the_finished_session():
    n = 31
    t = 1262563200.0 + 3600.0 * np.arange(n)                       # Monday 4 January 2010, 00:00 UTC
    h, l, c = np.full(n, 105.0), np.full(n, 95.0), np.full(n, 100.0)
    l[3], h[15] = 90.0, 112.0                                      # 03:00: nothing finished yet. 15:00: over London's 105
    l[26], c[26] = 89.5, 91.0                                      # 02:00 next day: under yesterday's low, closed above it
    h[30], c[30] = 105.5, 104.0                                    # over the finished 21-24 session high, back inside
    st = cf.structure(h, l, c, 1)
    long, short = cf.sweeps(t, h, l, c, np.full(n, 1.0), st, 0.0)
    assert at(long) == {26: 1} and at(short) == {15: 1, 30: 1}


def test_equal_lows_count_only_after_the_second_one_is_confirmed():
    t = 1262563200.0 + 3600.0 * np.arange(7)
    l = np.array([98, 95, 97, 95.1, 97, 94.9, 96])
    h, c = l + 3, l + 1.5
    st = cf.structure(h, l, c, 1)
    atr = np.full(7, 1.0)
    assert at(cf.sweeps(t, h, l, c, atr, st, 0.25)[0]) == {5: 1}   # 95.05, known at the close of bar 4
    assert not cf.sweeps(t, h, l, c, atr, st, 0.05)[0].any()       # 0.1 apart is not equal at this tolerance


# ------------------------------------------------------------------ one bar at a time

class Stream:
    """The same rules for a robot that only ever receives the bar that has just closed."""

    def __init__(self, p):
        self.p, self.bars, self.atr, self.trs = p, [], None, 0
        self.high = self.low = None                                # (price, pivot)
        self.hl = self.ll = ""
        self.spent = {"high": True, "low": True}
        self.trend, self.obs, self.fvgs, self.seen = 0, [], [], set()
        self.eqh = self.eql = None
        self.day = self.sess = None
        self.out = []

    def swing(self, k, i, sign):
        n = self.p["n"]
        v = [sign * b[i] for b in self.bars[k - 2 * n:k + 1]]
        return len(v) == 2 * n + 1 and k >= 2 * n and all(v[n] > x for q, x in enumerate(v) if q != n)

    def block(self, slot, key, h, l):
        """Track the running block of bars; return the extremes of the one before it."""
        cur = getattr(self, slot)
        if cur is None:
            cur = {"key": key, "h": h, "l": l, "prev": None}
        elif cur["key"] != key:
            cur = {"key": key, "h": h, "l": l, "prev": (cur["h"], cur["l"])}
        else:
            cur["h"], cur["l"] = max(cur["h"], h), min(cur["l"], l)
        setattr(self, slot, cur)
        return cur["prev"]

    def zone_events(self, zones, k, h, l, c):
        long = short = False
        box = None
        for z in list(zones):
            if z["born"] == k:
                continue
            if k - z["born"] > self.p["max_age"]:
                zones.remove(z)
                continue
            lo_side = z["side"] > 0
            if z["state"] == "ok":
                if (c < z["bot"]) if lo_side else (c > z["top"]):
                    z["state"] = "failed"
                elif not z["used"] and ((l <= z["top"]) if lo_side else (h >= z["bot"])):
                    z["used"], box = True, z
                    long, short = long or lo_side, short or not lo_side
            elif (c > z["top"]) if lo_side else (c < z["bot"]):
                zones.remove(z)
            elif not z["again"] and ((h >= z["bot"]) if lo_side else (l <= z["top"])):
                z["again"], box = True, z
        return long, short, (box["top"], box["bot"]) if box else (np.nan, np.nan)

    def push(self, t, o, h, l, c):
        p, k = self.p, len(self.bars)
        prev_c = self.bars[-1][3] if k else None
        self.bars.append((o, h, l, c))
        tr = h - l if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
        self.atr = tr if self.atr is None else self.atr + (tr - self.atr) / 14
        atr = self.atr if k >= 13 else np.nan
        old_eqh, old_eql = self.eqh, self.eql
        tol = p["tol_atr"] * (0 if np.isnan(atr) else atr)
        q = k - p["n"]
        if self.swing(k, 1, 1):
            x = self.bars[q][1]
            if self.high:
                self.hl = "HH" if x > self.high[0] else "LH"
                if abs(x - self.high[0]) <= tol:
                    self.eqh = (x + self.high[0]) / 2
            self.high, self.spent["high"] = (x, q), False
        if self.swing(k, 2, -1):
            x = self.bars[q][2]
            if self.low:
                self.ll = "HL" if x > self.low[0] else "LL"
                if abs(x - self.low[0]) <= tol:
                    self.eql = (x + self.low[0]) / 2
            self.low, self.spent["low"] = (x, q), False
        self.trend = {("HH", "HL"): 1, ("LH", "LL"): -1}.get((self.hl, self.ll), self.trend)
        bos = choch = 0
        for name, ref, s in (("high", self.high, 1), ("low", self.low, -1)):
            if ref and not self.spent[name] and (c - ref[0]) * s > 0:
                self.spent[name] = True
                if self.trend == s:
                    bos = s
                else:
                    choch = s
                self.trend = s
        d = bos or choch
        start = (self.low if d > 0 else self.high) if d else None
        if start:
            self.new_block(k, d, start[1])
        if k >= 2 and l > self.bars[k - 2][1]:
            self.fvgs.append(dict(side=1, top=l, bot=self.bars[k - 2][1], born=k, state="ok", used=False, again=False))
        elif k >= 2 and h < self.bars[k - 2][2]:
            self.fvgs.append(dict(side=-1, top=self.bars[k - 2][2], bot=h, born=k, state="ok", used=False, again=False))
        ob, gap = self.zone_events(self.obs, k, h, l, c), self.zone_events(self.fvgs, k, h, l, c)
        hour = int(t % 86400 // 3600)
        yday = self.block("day", int(t // 86400), h, l)
        sess = self.block("sess", 0 if hour < 7 else 1 if hour < 12 else 2 if hour < 21 else 3, h, l)
        lows = [x for x in (yday and yday[1], sess and sess[1], old_eql) if x is not None]
        highs = [x for x in (yday and yday[0], sess and sess[0], old_eqh) if x is not None]
        band, ote, cheap, dear = (np.nan, np.nan), (False, False), False, False
        if self.high and self.low:
            H, L = self.high[0], self.low[0]
            if H != L:
                pos = (c - L) / (H - L)
                cheap, dear = pos < 0.5, pos > 0.5
            if H > L and self.high[1] > self.low[1]:
                band = (H - p["lo_pct"] * (H - L), H - p["hi_pct"] * (H - L))
                ote = (band[1] <= c <= band[0], False)
            elif H > L:
                band = (L + p["hi_pct"] * (H - L), L + p["lo_pct"] * (H - L))
                ote = (False, band[1] <= c <= band[0])
        self.out.append(dict(
            t=t, atr=atr, hour=hour, ob=ob, fvg=gap, ote=(*ote, band), choch=(choch > 0, choch < 0),
            sweep=(any(l < x < c for x in lows), any(h > x > c for x in highs)), cheap=(cheap, dear),
            hi=self.high[0] if self.high else np.nan, lo=self.low[0] if self.low else np.nan))

    def new_block(self, k, d, start):
        sign = lambda q: np.sign(self.bars[q][3] - self.bars[q][0])
        size = lambda q: abs(self.bars[q][3] - self.bars[q][0])
        push = [q for q in range(start + 1, k + 1) if sign(q) == d and q >= 13 and size(q) >= self.p["body_atr"] * self.atrs[q]]
        if not push:
            return
        j = push[-1]
        back = range(j - 1, max(start - 1, 0, j - self.p["max_gap"]) - 1, -1)
        for q in back:
            if sign(q) == d:
                continue
            if sign(q) == -d and (q, d) not in self.seen:
                self.seen.add((q, d))
                self.obs.append(dict(side=d, top=self.bars[q][1], bot=self.bars[q][2], born=k, state="ok", used=False,
                                     again=False))
            return

    def run(self, t, o, h, l, c, atrs):
        self.atrs = atrs                                           # its own past values, checked below
        for row in zip(t, o, h, l, c):
            self.push(*map(float, row))
            a = self.out[-1]["atr"]
            assert (np.isnan(a) and np.isnan(atrs[len(self.out) - 1])) or a == pytest.approx(atrs[len(self.out) - 1])
        return self.out


def decide(out, k, rules, p):
    """Side and stop zone at the close of bar k from the stream's memory of the last bars."""
    w = out[max(0, k - p["window"] + 1):k + 1]
    now = out[k]
    names = ("ob", "fvg", "ote") if rules == "ob_fvg_ote" else ("sweep", "choch")
    for s in (0, 1):
        if now["hour"] not in (7, 8, 9, 12, 13, 14) or not all(any(b[n][s] for b in w) for n in names):
            continue
        if rules == "sweep_choch" and not now["cheap"][s]:
            continue
        if rules == "sweep_choch":
            return (1, -1)[s], now["hi"], now["lo"]
        last = [[b[n][2] for b in w if np.isfinite(b[n][2][0])][-1:] for n in names]
        boxes = [x[0] for x in last if x]
        return (1, -1)[s], max(b[0] for b in boxes), min(b[1] for b in boxes)
    return 0, np.nan, np.nan


@pytest.fixture(scope="module")
def hours():
    m = pb.random_market(420, seed=9).between("2012-01-01", "2013-01-01")
    return m, sp.frame(m, 60)


@pytest.mark.parametrize("rules,over", [("ob_fvg_ote", {}), ("ob_fvg_ote", {"n": 3, "window": 8, "body_atr": 0.8, "max_age": 60}),
                                        ("sweep_choch", {}), ("sweep_choch", {"n": 3, "window": 9, "tol_atr": 0.5})])
def test_bar_by_bar_against_a_second_implementation(hours, rules, over):
    m, f = hours
    spec = se.make_conf(rules, **over)
    full = {**cf.PARAMS["ob_fvg_ote"], **cf.PARAMS["sweep_choch"], **spec["params"]}
    b = cf.bars(f.t, f.o, f.h, f.l, f.c, spec)
    out = Stream(full).run(f.t, f.o, f.h, f.l, f.c, b["atr"])
    for name in b["fired"]:
        for s in (0, 1):
            want = [x[name][s] for x in out]
            assert np.array_equal(b["fired"][name][s], want), (name, s)
            assert sum(want) > 5, name
    got = [decide(out, k, rules, full) for k in range(len(f))]
    side = np.array([g[0] for g in got])
    assert np.array_equal(b["side"], side)
    k = np.flatnonzero(side)
    assert np.allclose(b["top"][k], [got[i][1] for i in k]) and np.allclose(b["bot"][k], [got[i][2] for i in k])
    if over:
        assert (side > 0).sum() > 3 and (side < 0).sum() > 3


def test_orders_are_built_from_the_signal_bar_and_the_next_open(hours):
    m, f = hours
    for rules, over in (("ob_fvg_ote", {"n": 3, "window": 8, "body_atr": 0.8}), ("sweep_choch", {"n": 3, "window": 9})):
        spec = se.make_conf(rules, **over)
        p, b = spec["params"], cf.bars(f.t, f.o, f.h, f.l, f.c, spec)
        j, side, sl, tp, dist, end = cf.signals(m, spec)
        k = np.searchsorted(f.first, j) - 1
        assert len(j) > 6 and np.array_equal(f.first[k + 1], j) and np.array_equal(b["side"][k], side)
        own = 0
        for x, i in enumerate(k):
            s, a = side[x], b["atr"][i]
            quote = m.o[j[x]] + (m.spr[j[x]] if s > 0 else 0)
            edge = b["bot"][i] if s > 0 else b["top"][i]
            behind = (quote - edge) * s > 0
            own += behind
            want = edge - s * p["buffer"] * a if behind else quote - s * p["stop_atr"] * a
            assert sl[x] == pytest.approx(want) and dist[x] == pytest.approx((quote - want) * s) and dist[x] > 0
            goal = 2.0 * dist[x]
            if rules == "sweep_choch":
                far = ((b["hi"][i] if s > 0 else b["lo"][i]) - quote) * s
                goal = far if far >= 1.5 * dist[x] else goal
            assert tp[x] == pytest.approx(quote + s * goal)
            assert end[x] == (f.first[i + 49] if i + 49 < len(f) else len(m) - 1)
        assert own > len(j) / 2
