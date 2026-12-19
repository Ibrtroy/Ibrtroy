"""Data zones and the sealed holdout.

Z1 Discovery   XAUUSD 2016-2019 minus stress windows   optimiser + doctor see everything
Z2 Validation  XAUUSD 2020-2023 minus stress windows   pass/fail + aggregates only
Z3 Stress      fixed crises + auto choppy/volatile months found inside the Z2 span
Z4 Unseen      XAGUSD, EURUSD, USDJPY, US500 (2022-2023), contract normalised to gold risk
Z5 Synthetic   block-bootstrapped / vol-scaled / noisy / gapped markets built from Z2
Z6 Holdout     XAUUSD 2024-01 .. 2026-12, opened only through `exam()`, once per spec
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from functools import cached_property

import numpy as np

from .market import Market, load, resample

STRESS_FIXED = {
    "crash_2013": ("2013-04-01", "2013-07-01"),
    "brexit_2016": ("2016-06-20", "2016-07-04"),
    "covid_2020": ("2020-02-20", "2020-04-15"),
    "ukraine_2022": ("2022-02-21", "2022-03-31"),
}
Z1_SPAN = ("2016-01-01", "2020-01-01")
Z2_SPAN = ("2020-01-01", "2024-01-01")
Z6_SPAN = ("2024-01-01", "2027-01-01")
UNSEEN = ["XAGUSD", "EURUSD", "USDJPY", "USA500IDXUSD"]
UNSEEN_SPAN = ("2022-01-01", "2024-01-01")


def _exclude(m: Market, windows) -> Market:
    keep = np.ones(len(m), bool)
    for a, b in windows:
        import datetime as dt
        ta = dt.datetime.fromisoformat(a).replace(tzinfo=dt.timezone.utc).timestamp()
        tb = dt.datetime.fromisoformat(b).replace(tzinfo=dt.timezone.utc).timestamp()
        keep &= ~((m.t >= ta) & (m.t < tb))
    return m.slice(keep, m.name)


def regime_months(m: Market, k: int = 3) -> dict[str, tuple[str, str]]:
    """Choppiest (lowest directional efficiency) and most volatile (highest ATR/price) months."""
    import datetime as dt
    d = m.derived()
    step = max(1, 60 // m.tf)  # sample roughly hourly whatever the bar length
    months = np.array([dt.datetime.fromtimestamp(x, dt.timezone.utc).strftime("%Y-%m") for x in m.t[::step]])
    idx = np.arange(0, len(m), step)
    out_eff, out_vol = {}, {}
    for mo in np.unique(months):
        sel = idx[months == mo]
        if len(sel) < 200:
            continue
        c = m.c[sel]
        eff = abs(c[-1] - c[0]) / max(np.abs(np.diff(c)).sum(), 1e-12)
        vol = float(np.median(d["atr"][sel] / m.c[sel]))
        out_eff[mo], out_vol[mo] = eff, vol
    chop = sorted(out_eff, key=out_eff.get)[:k]
    volm = sorted(out_vol, key=out_vol.get, reverse=True)[:k]

    def span(mo):
        y, mm = map(int, mo.split("-"))
        nxt = f"{y + (mm == 12)}-{1 if mm == 12 else mm + 1:02d}-01"
        return (f"{mo}-01", nxt)

    res = {f"chop_{mo}": span(mo) for mo in chop}
    res.update({f"vol_{mo}": span(mo) for mo in volm})
    return res


def synthetic(base: Market, seed: int, vol: float = 1.0, noise: float = 0.0, gaps: float = 0.0,
              name: str = "SYN") -> Market:
    """Day-block bootstrap of bar returns from `base`, rebuilt from base's first price.

    vol scales every bar move; noise adds N(0, noise*ATR) to OHLC; gaps inserts
    shock opens of +-3 ATR with probability `gaps` per day."""
    r = np.random.default_rng(seed)
    d = base.derived()
    days = d["day"]
    starts = np.flatnonzero(np.r_[True, days[1:] != days[:-1]])
    ends = np.r_[starts[1:], len(base)]
    order = r.integers(0, len(starts), len(starts))
    pieces = []
    for j in order:
        a, b = starts[j], ends[j]
        ref = base.o[a]
        rel = np.stack([base.o[a:b] - ref, base.h[a:b] - ref, base.l[a:b] - ref, base.c[a:b] - ref,
                        base.spr[a:b]], 1)
        pieces.append(rel)
    price = base.o[0]
    rows = []
    atr_med = float(np.median(d["atr"]))
    for p in pieces:
        q = p.copy()
        q[:, :4] *= vol
        if gaps > 0 and r.random() < gaps:
            q[:, :4] += r.choice([-3, 3]) * atr_med
        q[:, :4] += price
        if noise > 0:
            q[:, :4] += r.normal(0, noise * atr_med, (len(q), 4))
        q[:, 1] = q[:, :4].max(1)
        q[:, 2] = q[:, :4].min(1)
        rows.append(q)
        price = q[-1, 3]
    a = np.vstack(rows)
    t = base.t[0] + 60.0 * base.tf * np.arange(len(a))
    # keep the base's calendar so sessions/rollover masks stay meaningful
    t = base.t[: len(a)] if len(base.t) >= len(a) else t
    return Market(name, t, a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4], base.contract, tf=base.tf)


@dataclass
class Zones:
    gold: Market
    unseen: dict = field(default_factory=dict)
    parent: "Zones | None" = None  # the M1 zones a resampled view was built from
    _views: dict = field(default_factory=dict)
    level: bool = True  # rescale gold zones to today's price level (see _today)

    @cached_property
    def ref_price(self) -> float:
        """Median gold close of the last 20 trading days in the data: today's price level.
        One number about price level only (no strategy P&L), like recent_volatility()."""
        if self.parent is not None:
            return self.parent.ref_price
        d = self.gold.derived()
        last = np.unique(d["day"])[-20:]
        return float(np.median(self.gold.c[np.isin(d["day"], last)]))

    def _today(self, m: Market) -> Market:
        """Express a historical zone in today's dollars.

        The account trades a fixed 0.01 lot today. Gold was ~1,300 in 2016-2019 and is
        ~3x higher now, so every dollar move (and the dollar stop) in old data is ~3x too
        small. One constant factor per zone (ref / median close) fixes the scale while
        keeping % moves, bar shapes and timing identical (no gaps, no direction leak).
        The spread stays in real dollars: it did not triple with the price."""
        if not self.level or not len(m):
            return m
        f = self.ref_price / float(np.median(m.c))
        out = m.with_prices(m.o * f, m.h * f, m.l * f, m.c * f, m.spr, name=m.name)
        out.meta["price_scale"] = f
        return out

    def at(self, tf: int) -> "Zones":
        """The same zones on M`tf` bars (cached). Stress windows are taken from M1 so
        every timeframe is tested on exactly the same calendar."""
        if tf == self.gold.tf:
            return self
        if tf not in self._views:
            self._views[tf] = Zones(resample(self.gold, tf),
                                    {k: resample(v, tf) for k, v in self.unseen.items()}, parent=self,
                                    level=self.level)
        return self._views[tf]

    @cached_property
    def stress_windows(self) -> dict:
        if self.parent is not None:
            return self.parent.stress_windows
        wins = dict(STRESS_FIXED)
        span = self.gold.between(*Z2_SPAN)
        if len(span):
            wins.update(regime_months(span))
        return wins

    @property
    def _min_bars(self) -> int:
        return max(100, 2000 // self.gold.tf)

    @classmethod
    def build(cls, with_unseen: bool = True, level: bool = True) -> "Zones":
        z = cls(load("XAUUSD"), level=level)
        if with_unseen:
            for s in UNSEEN:
                try:
                    z.unseen[s] = load(s).between(*UNSEEN_SPAN, name=s)
                except FileNotFoundError:
                    pass
        return z

    @cached_property
    def z1(self) -> Market:
        return self._today(_exclude(self.gold.between(*Z1_SPAN, name="Z1"), STRESS_FIXED.values()))

    @cached_property
    def z2(self) -> Market:
        return self._today(_exclude(self.gold.between(*Z2_SPAN, name="Z2"), STRESS_FIXED.values()))

    @cached_property
    def z3(self) -> dict[str, Market]:
        out = {}
        for k, (a, b) in self.stress_windows.items():
            m = self._today(self.gold.between(a, b, name=k))
            if len(m) > self._min_bars:
                out[k] = m
        return out

    @cached_property
    def z4(self) -> dict[str, Market]:
        """Unseen markets with contract scaled so 1 lot x median ATR equals gold's in Z1."""
        ref = float(np.median(self.z1.derived()["atr"])) * self.gold.contract
        out = {}
        for s, m in self.unseen.items():
            if len(m) < self._min_bars:
                continue
            a = float(np.median(m.derived()["atr"]))
            mm = Market(s, m.t, m.o, m.h, m.l, m.c, m.spr, ref / a, tf=m.tf)
            out[s] = mm
        return out

    def z5(self, n: int = 12) -> dict[str, Market]:
        base = self.z2
        out = {}
        for i in range(n):
            out[f"boot_{i}"] = synthetic(base, 1000 + i, noise=0.1, name=f"boot_{i}")
        out["vol_x1.5"] = synthetic(base, 2000, vol=1.5, name="vol_x1.5")
        out["vol_x2"] = synthetic(base, 2001, vol=2.0, name="vol_x2")
        out["gaps"] = synthetic(base, 2002, gaps=0.05, name="gaps")
        return out

    def recent_volatility(self, days: int = 20) -> float:
        """Median M1 ATR over the last `days` trading days of ALL data.
        Volatility only (no strategy P&L) so it does not open the holdout."""
        d = self.gold.derived()
        last = np.unique(d["day"])[-days:]
        return float(np.median(d["atr"][np.isin(d["day"], last)]))

    def holdout(self) -> Market:
        raise PermissionError("Z6 is sealed. Use gauntlet.ledger.Ledger.exam(spec, zones).")

    def _holdout_unsealed(self) -> Market:
        return self._today(self.gold.between(*Z6_SPAN, name="Z6"))

    def holdout_fingerprint(self) -> str:
        m = self._holdout_unsealed()
        return hashlib.sha256(np.ascontiguousarray(m.c).tobytes()).hexdigest()[:16] if len(m) else "empty"


def describe(z: Zones) -> dict:
    def info(m):
        import datetime as dt
        if not len(m):
            return {"bars": 0}
        f = lambda x: dt.datetime.fromtimestamp(x, dt.timezone.utc).strftime("%Y-%m-%d")
        return {"bars": len(m), "from": f(m.t[0]), "to": f(m.t[-1]),
                "median_spread": round(float(np.median(m.spr)), 5)}
    return {"Z1": info(z.z1), "Z2": info(z.z2), "Z3": {k: info(v) for k, v in z.z3.items()},
            "Z4": {k: info(v) for k, v in z.z4.items()}, "Z6_fingerprint": z.holdout_fingerprint()}


if __name__ == "__main__":
    print(json.dumps(describe(Zones.build()), indent=1))
