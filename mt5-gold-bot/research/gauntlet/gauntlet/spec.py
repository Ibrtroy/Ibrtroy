"""Strategy spec (JSON-serialisable dict), hashing, running and mutation operators."""
from __future__ import annotations

import copy
import hashlib
import json
import random

import numpy as np

from . import signals
from .engine import run_basket, stats
from .market import Market, masks

# First candidate: the pasted strategy_spec_xauusd_m1.md, locked before any test.
SEED_SWING_BASKET = {
    "family": "swing_reversal",
    "params": {"swing_n": 5, "wick": 0.5, "rsi_len": 14, "rsi_lo": 30},
    "filters": {"session": [7, 20], "trend_len": 0, "atr_regime": [0.0, 99.0],
                "weekdays": [0, 1, 2, 3, 4]},
    "basket": {"max_orders": 4, "step_atr": 1.5, "tp_atr": 1.0, "sl_pct": 0.02,
               "time_stop": 240},
    "risk": {"daily_dd_pct": 0.04, "max_spread": 0.6, "rollover_guard": True,
             "news_guard": True, "spike_atr": 4.0},
}

FAMILY_DEFAULTS = {
    "swing_reversal": {"swing_n": 5, "wick": 0.5, "rsi_len": 14, "rsi_lo": 30},
    "breakout": {"lookback": 60},
    "trend_pullback": {"fast": 20, "slow": 80},
    "mean_revert": {"bb_len": 60, "bb_k": 2.5, "rsi_len": 14, "rsi_lo": 25},
    "orb": {"start_min": 7 * 60, "length": 30},
    # long after the rollover window, held ~14h to before the US day session
    "session_drift": {"entry_min": 23 * 60 + 15, "side": 1},
}
# basket settings a family starts from when it differs from the swing seed
FAMILY_BASKET = {"session_drift": {"max_orders": 1, "tp_atr": 12.0, "time_stop_minutes": 14 * 60}}

# Risk is NOT searchable (lesson from the video review: the risk layer is fixed and the
# optimiser cannot buy profit with more risk). sl_pct and daily_dd_pct come from the
# account's "risk_lock" in config/accounts.json and overwrite whatever a spec says.
RISK_LOCK_DEFAULT = {"sl_pct": 0.02, "daily_dd_pct": 0.04}
TIMEFRAMES = (1, 15, 60)

# Search ranges: (min, max, is_int). Used by neighbours and mutations.
RANGES = {
    "swing_n": (2, 20, True), "wick": (0.2, 0.8, False), "rsi_len": (5, 30, True),
    "rsi_lo": (10, 45, False), "lookback": (10, 480, True), "fast": (5, 100, True),
    "slow": (20, 600, True), "bb_len": (20, 480, True), "bb_k": (1.0, 4.0, False),
    "start_min": (0, 1380, True), "length": (5, 120, True), "entry_min": (0, 1425, True),
    "max_orders": (1, 5, True), "step_atr": (0.3, 6.0, False), "tp_atr": (0.3, 12.0, False),
    "time_stop": (4, 1440, True),
}


def risk_lock(account: dict) -> dict:
    return dict(RISK_LOCK_DEFAULT, **account.get("risk_lock", {}))


def lock_risk(spec: dict, account: dict) -> dict:
    """Return a copy of spec with the account's locked risk written in."""
    s = copy.deepcopy(spec)
    lk = risk_lock(account)
    s["basket"]["sl_pct"] = lk["sl_pct"]
    s["risk"]["daily_dd_pct"] = lk["daily_dd_pct"]
    s.setdefault("tf", 1)
    return s


def tf_of(spec: dict) -> int:
    return int(spec.get("tf", 1))


def spec_hash(spec: dict) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]


def build_signal(spec: dict, m: Market, delay_shift: int = 0) -> np.ndarray:
    d = m.derived()
    fam = spec["family"]
    fn = signals.FAMILIES[fam]
    if fam in ("orb", "session_drift"):
        sig = fn(m.o, m.h, m.l, m.c, spec["params"], d["minute"], d["day"])
    else:
        sig = fn(m.o, m.h, m.l, m.c, spec["params"])
    return signals.apply_filters(sig, m.c, d["atr"], d["hour"], d["weekday"], spec["filters"], m.tf)


def run(spec: dict, m: Market, account: dict, *, spread_mult: float = 1.0, slip: float | None = None,
        delay: int = 0, sig: np.ndarray | None = None, entry_bar_exits: bool = True):
    """Backtest one spec on one market. Returns (baskets, stats).
    Risk (basket SL, daily lock) always comes from the account's risk lock."""
    if tf_of(spec) != m.tf:
        raise ValueError(f"spec is M{tf_of(spec)} but market {m.name} is M{m.tf}")
    d = m.derived()
    b, r = spec["basket"], spec["risk"]
    lk = risk_lock(account)
    spr = m.spr * spread_mult
    mk = m if spread_mult == 1.0 else m.with_prices(m.o, m.h, m.l, m.c, spr)
    block, flat = masks(mk, r)
    if sig is None:
        sig = build_signal(spec, m)
    slip_v = account.get("slip", 0.05) if slip is None else slip
    out = run_basket(m.o, m.h, m.l, m.c, spr, d["atr"], sig.astype(np.int8), block, flat, d["day"],
                     int(b["max_orders"]), float(b["step_atr"]), float(b["tp_atr"]), float(lk["sl_pct"]),
                     float(account["lot"]), float(m.contract), int(b["time_stop"]), float(slip_v),
                     float(account.get("comm_per_lot", 0.0)), float(account["equity"]),
                     float(lk["daily_dd_pct"]), float(r["max_spread"] * spread_mult), int(delay),
                     bool(entry_bar_exits))
    return out, stats(out, account["equity"])


def clip(name: str, v):
    lo, hi, is_int = RANGES[name]
    v = min(max(v, lo), hi)
    return int(round(v)) if is_int else round(float(v), 4)


def neighbours(spec: dict, pct: float = 0.2) -> list[tuple[str, dict]]:
    """Every numeric parameter nudged by -pct and +pct (one at a time)."""
    out = []
    for sect in ("params", "basket"):
        for k, v in spec[sect].items():
            if k not in RANGES or k == "max_orders":
                continue
            for s in (-pct, pct):
                nv = clip(k, v * (1 + s))
                if nv == v:
                    nv = clip(k, v + (1 if RANGES[k][2] else 0.01) * (1 if s > 0 else -1))
                if nv == v:
                    continue
                child = copy.deepcopy(spec)
                child[sect][k] = nv
                out.append((f"{k}{'+' if s > 0 else '-'}{int(pct * 100)}%", child))
    return out


def retime(spec: dict, tf: int) -> dict:
    """Move a spec to another timeframe keeping its wall-clock meaning where it has one:
    time stop and trend EMA are converted from bars to the same number of minutes."""
    s = copy.deepcopy(spec)
    old = tf_of(s)
    s["tf"] = tf
    b = s["basket"]
    b["time_stop"] = clip("time_stop", b["time_stop"] * old / tf)
    tl = int(s["filters"].get("trend_len", 0))
    if tl:
        s["filters"]["trend_len"] = max(20, int(tl * old / tf))
    if s["family"] == "orb":
        s["params"]["length"] = clip("length", max(s["params"]["length"], 2 * tf))
        s["params"]["start_min"] = int(s["params"]["start_min"] // tf * tf)
    if s["family"] == "session_drift":
        s["params"]["entry_min"] = int(s["params"]["entry_min"] // tf * tf)
    return s


def mutate(spec: dict, op: str, rng: random.Random, **kw) -> dict:
    """Named mutation operators used by the doctor."""
    s = copy.deepcopy(spec)
    if op == "jitter":
        sect = rng.choice(["params", "basket"])
        keys = [k for k in s[sect] if k in RANGES]
        k = rng.choice(keys)
        s[sect][k] = clip(k, s[sect][k] * rng.uniform(0.7, 1.3))
    elif op == "set":
        if kw["key"] in ("sl_pct", "daily_dd_pct"):
            raise ValueError("risk is locked; it cannot be mutated")
        s[kw["section"]][kw["key"]] = kw["value"]
    elif op == "tf":
        s = retime(s, int(kw["tf"]))
    elif op == "session":
        s["filters"]["session"] = list(kw["session"])
    elif op == "drop_hours":
        h0, h1 = s["filters"]["session"]
        s["filters"]["session"] = list(kw["session"]) if "session" in kw else [h0, h1]
    elif op == "trend_filter":
        s["filters"]["trend_len"] = int(kw.get("length", 600))
    elif op == "atr_regime":
        s["filters"]["atr_regime"] = list(kw["band"])
    elif op == "weekdays":
        s["filters"]["weekdays"] = list(kw["days"])
    elif op == "family":
        fam = kw["family"]
        s["family"] = fam
        s["params"] = dict(FAMILY_DEFAULTS[fam])
        if fam == "session_drift":
            s["params"]["entry_min"] = int(s["params"]["entry_min"] // tf_of(s) * tf_of(s))
    elif op == "flip":
        s["params"]["side"] = -int(s["params"]["side"])
    else:
        raise ValueError(op)
    return s
