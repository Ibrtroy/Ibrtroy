"""Market data container, loading, spread model and session/news masks."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from .engine import atr_wilder

ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / "data" / "csv"

# Contract size (units per 1.0 lot) and default spread when no ASK sample exists.
# Spread defaults for non-gold symbols are [estimate] typical retail ECN values.
SYMBOLS = {
    "XAUUSD": {"contract": 100.0, "spread": 0.30},
    "XAGUSD": {"contract": 5000.0, "spread": 0.025},
    "EURUSD": {"contract": 100000.0, "spread": 0.00008},
    "USDJPY": {"contract": 100000.0, "spread": 0.009},
    "USA500IDXUSD": {"contract": 10.0, "spread": 0.5},
    "USATECHIDXUSD": {"contract": 1.0, "spread": 2.0},  # fallback only; Dukascopy ASK gives the real spread
    "BTCUSD": {"contract": 1.0, "spread": 50.0},  # fallback only; Dukascopy ASK gives the real spread
}


@dataclass
class Market:
    name: str
    t: np.ndarray  # epoch seconds UTC (bar open)
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    spr: np.ndarray  # spread in price units (ask - bid)
    contract: float
    meta: dict = field(default_factory=dict)
    tf: int = 1  # bar length in minutes

    def __len__(self):
        return len(self.c)

    # derived arrays are cached lazily
    def derived(self):
        if "day" not in self.meta:
            t = self.t.astype(np.int64)
            self.meta["day"] = (t // 86400).astype(np.int64)
            self.meta["hour"] = ((t % 86400) // 3600).astype(np.int64)
            self.meta["minute"] = ((t % 86400) // 60).astype(np.int64)
            self.meta["weekday"] = ((t // 86400 + 3) % 7).astype(np.int64)  # 1970-01-01 was Thursday
            self.meta["atr"] = atr_wilder(self.h, self.l, self.c, 14)
        return self.meta

    def slice(self, mask: np.ndarray, name: str | None = None) -> "Market":
        return Market(name or self.name, self.t[mask], self.o[mask], self.h[mask], self.l[mask],
                      self.c[mask], self.spr[mask], self.contract, tf=self.tf)

    def between(self, start: str, end: str, name: str | None = None) -> "Market":
        a = dt.datetime.fromisoformat(start).replace(tzinfo=dt.timezone.utc).timestamp()
        b = dt.datetime.fromisoformat(end).replace(tzinfo=dt.timezone.utc).timestamp()
        return self.slice((self.t >= a) & (self.t < b), name)

    def with_prices(self, o, h, l, c, spr=None, name=None) -> "Market":
        return replace(self, name=name or self.name, o=o, h=h, l=l, c=c,
                       spr=self.spr if spr is None else spr, meta={})


def resample(m: Market, tf: int) -> Market:
    """M1 -> M`tf` bars aligned to UTC multiples of tf minutes.

    open = first, high = max, low = min, close = last, spread = spread of the last
    minute (the one the close comes from). A bar is labelled by its open time and only
    uses minutes inside it, so no future data leaks into a bar.
    """
    if tf == m.tf:
        return m
    if tf % m.tf:
        raise ValueError(f"cannot resample M{m.tf} to M{tf}")
    key = (m.t.astype(np.int64) // (60 * tf))
    start = np.flatnonzero(np.concatenate([[True], key[1:] != key[:-1]]))
    end = np.concatenate([start[1:], [len(key)]]) - 1
    return Market(m.name, (key[start] * 60 * tf).astype(float), m.o[start],
                  np.maximum.reduceat(m.h, start), np.minimum.reduceat(m.l, start), m.c[end],
                  m.spr[end], m.contract, tf=tf)


def _read_month(csv: Path) -> np.ndarray:
    """CSV rows: epoch_ms, open, high, low, close, volume. Cached as .npz next to the CSV."""
    cache = csv.with_suffix(".npz")
    if cache.exists() and cache.stat().st_mtime >= csv.stat().st_mtime:
        return np.load(cache)["data"]
    import pandas as pd
    if csv.stat().st_size == 0:
        arr = np.empty((0, 6))
    else:
        arr = pd.read_csv(csv, header=None).to_numpy(dtype=float)
        arr[:, 0] /= 1000.0
    np.savez_compressed(cache, data=arr)
    return arr


def _load_side(sym: str, side: str) -> np.ndarray:
    files = sorted((CSV / sym / side).glob("*.csv"))
    if not files:
        return np.empty((0, 6))
    arr = np.vstack([_read_month(f) for f in files])
    arr = arr[np.argsort(arr[:, 0], kind="stable")]
    _, idx = np.unique(arr[:, 0], return_index=True)
    return arr[idx]


def load(sym: str) -> Market:
    """BID OHLC with the real per-bar spread (ASK close - BID close) where ASK exists."""
    bid = _load_side(sym, "BID")
    if not len(bid):
        raise FileNotFoundError(f"no cached data for {sym}; run python -m gauntlet.fetch")
    ask = _load_side(sym, "ASK")
    spr = np.full(len(bid), SYMBOLS[sym]["spread"])
    real = 0
    if len(ask):
        common, ib, ia = np.intersect1d(bid[:, 0], ask[:, 0], return_indices=True)
        spr[ib] = np.maximum(ask[ia, 4] - bid[ib, 4], 0.0)
        real = len(common)
    return Market(sym, bid[:, 0], bid[:, 1], bid[:, 2], bid[:, 3], bid[:, 4], spr,
                  SYMBOLS[sym]["contract"], {"bars_with_real_spread": real, "bars": len(bid)})


# ------------------------------------------------------------------ masks

def first_fridays(days: np.ndarray, weekday: np.ndarray) -> np.ndarray:
    """US Non-Farm Payrolls is released on the first Friday of most months.
    [estimate] The rule is right in most months; the BLS schedule has exceptions."""
    d = days * 86400
    dom = np.array([dt.datetime.fromtimestamp(x, dt.timezone.utc).day for x in np.unique(d)])
    u = np.unique(days)
    first = set(u[(dom <= 7)].tolist())
    return np.isin(days, list(first)) & (weekday == 4)


def masks(m: Market, risk: dict) -> tuple[np.ndarray, np.ndarray]:
    """block: no new baskets/adds. flat: force-close open basket.

    - Rollover: block 20:45-23:15 UTC, flatten from 20:50 UTC (covers 21:00/22:00 DST shift).
    - NFP blackout: 12:00-14:30 UTC on first Fridays.
    - Volatility-spike proxy: bar range > spike_atr x ATR blocks the next 15 bars.
    - Spread freeze: spread > max_spread blocks the bar.
    """
    d = m.derived()
    mi = d["minute"]
    tf = m.tf

    def touches(a, b):  # the bar [mi, mi + tf) overlaps the window [a, b)
        return (mi < b) & (mi + tf > a)

    block = np.zeros(len(m), dtype=np.int8)
    flat = np.zeros(len(m), dtype=np.int8)
    if risk.get("rollover_guard", True):
        block[touches(20 * 60 + 45, 23 * 60 + 15)] = 1
        flat[touches(20 * 60 + 50, 21 * 60 + 30)] = 1
    if risk.get("news_guard", True):
        nfp = first_fridays(d["day"], d["weekday"]) & touches(12 * 60, 14 * 60 + 30)
        block[nfp] = 1
        k = float(risk.get("spike_atr", 4.0))
        spike = np.where((m.h - m.l) > k * np.concatenate([[np.inf], d["atr"][:-1]]))[0]
        for j in range(max(2, int(np.ceil(16 / tf)))):
            idx = spike + j
            block[idx[idx < len(m)]] = 1
    block[m.spr > risk.get("max_spread", 1e9)] = 1
    return block, flat
