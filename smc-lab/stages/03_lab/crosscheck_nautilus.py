"""Execution check (PREREG extra check 1): replay the engine's REJ and MID trades on raw ticks in nautilus_trader.

Reports only DIFFERENCES between the two engines. crosscheck.csv holds per-trade R: it is not for pattern selection.
Fills seen in Nautilus 1.231.0 (asserted in selfcheck): a resting stop-market that price jumps over fills at the
first tick beyond it, not at the stop; a resting limit jumped over fills at the limit; an order already through the
market when it is sent fills at the market.
"""
import heapq
import math
import os
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig, RiskEngineConfig
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.enums import AccountType, AssetClass, OmsType, OrderSide, TimeInForce
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import Cfd
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.persistence.wranglers import QuoteTickDataWrangler
from nautilus_trader.trading.strategy import Strategy

import engine

SYMBOL, MONTHS = "XAUUSDm", ("2023-03", "2024-04")
TICKS = Path(os.environ.get("SMC_TICKS", "/tmp/claude-0/s/151095562970/scratchpad/work/ticks"))
OUT = Path(__file__).parent / "output" / "crosscheck.csv"
NY = ZoneInfo("America/New_York")
CELLS = [(s, g) for s in engine.STOPS for g in ("1R", "2R", "LIQ")]
ONE = Quantity.from_int(1)  # 1 ounce = 0.01 lot
VENUE = Venue("SIM")
IID = InstrumentId(Symbol(SYMBOL), VENUE)
INSTRUMENT = Cfd(instrument_id=IID, raw_symbol=Symbol(SYMBOL), asset_class=AssetClass.COMMODITY, quote_currency=USD,
                 price_precision=3, size_precision=0, price_increment=Price.from_str("0.001"),
                 size_increment=ONE, ts_event=0, ts_init=0)

def rnd(x, up):
    """3-decimal price that triggers on exactly the same ticks as the unrounded level."""
    return Price(math.ceil(x * 1000 - 1e-6) / 1000 if up else math.floor(x * 1000 + 1e-6) / 1000, 3)


class Replay(Strategy):
    """Independent orders: one entry per signal, one stop + target pair per cell, told apart by client order id."""

    def __init__(self, signals):
        super().__init__()
        self.todo = sorted(signals, key=lambda s: s["place"])
        self.i, self.deadlines, self.seq = 0, [], 0
        self.book, self.entry, self.exit = {}, {}, {}

    def on_start(self):
        self.subscribe_quote_ticks(IID)

    def send(self, order, obj, role):
        self.book[order.client_order_id] = (obj, role)
        self.submit_order(order)

    def on_quote_tick(self, tick):
        now, f = tick.ts_event, self.order_factory
        while self.i < len(self.todo) and self.todo[self.i]["place"] <= now:
            s = self.todo[self.i]
            self.i += 1
            side = OrderSide.BUY if s["d"] > 0 else OrderSide.SELL
            if s["limit"] is None:
                order = f.market(IID, side, ONE)
            else:
                order = f.limit(IID, side, ONE, rnd(s["limit"], s["d"] < 0), time_in_force=TimeInForce.GTD,
                                expire_time=pd.Timestamp(s["expire"], tz="UTC"))
            self.send(order, s, "entry")
        while self.deadlines and self.deadlines[0][0] <= now:
            c = heapq.heappop(self.deadlines)[2]
            if c["key"] in self.exit:
                continue
            for o in c["orders"]:
                if not o.is_closed:
                    self.cancel_order(o)
            self.send(f.market(IID, OrderSide.SELL if c["d"] > 0 else OrderSide.BUY, ONE), c, "time")

    def on_order_filled(self, event):
        obj, role = self.book[event.client_order_id]
        price, ts, f = event.last_px.as_double(), event.ts_event, self.order_factory
        if role != "entry":
            assert obj["key"] not in self.exit, "two exits for one trade"
            self.exit[obj["key"]] = (ts, price, role)
            for o in obj["orders"]:
                if o.client_order_id != event.client_order_id and not o.is_closed:
                    self.cancel_order(o)
            return
        self.entry[obj["id"]] = (ts, price)
        fill = pd.Timestamp(ts, tz="UTC").tz_convert(NY)
        friday = (fill.normalize() + pd.Timedelta(days=(4 - fill.dayofweek) % 7)).replace(hour=16, minute=45)
        deadline = min(ts + engine.MAX_HOLD_HOURS * 3_600_000_000_000, friday.value)
        d = obj["d"]
        side = OrderSide.SELL if d > 0 else OrderSide.BUY
        for c in obj["cells"]:
            stop = f.stop_market(IID, side, ONE, rnd(c["stop"], d < 0))  # sell stop: bid, buy stop: ask
            target = f.limit(IID, side, ONE, rnd(c["target"], d > 0))
            c["orders"] = (stop, target)
            self.seq += 1
            heapq.heappush(self.deadlines, (deadline, self.seq, c))
            self.send(stop, c, "stop")
            if c["key"] not in self.exit:
                self.send(target, c, "target")

    def on_order_rejected(self, event):
        raise RuntimeError(event.reason)


def simulate(signals, ticks):
    bt = BacktestEngine(BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True),
                                             risk_engine=RiskEngineConfig(bypass=True)))
    bt.add_venue(VENUE, OmsType.NETTING, AccountType.MARGIN, [Money(1e9, USD)], base_currency=USD,
                 default_leverage=Decimal(100), reject_stop_orders=False, support_gtd_orders=True)
    bt.add_instrument(INSTRUMENT)
    strategy = Replay(signals)
    bt.add_strategy(strategy)
    bt.add_data(ticks)
    bt.run()
    entry, exit_ = strategy.entry, strategy.exit
    bt.dispose()
    return entry, exit_


def wrangle(frame):
    return QuoteTickDataWrangler(INSTRUMENT).process(frame, default_volume=1_000_000)


def selfcheck():
    """A long bought at 100.2 with stop 98, target 105: price jumps over the stop. And a resting limit jumped over."""
    idx = pd.date_range("2023-03-01 10:00", periods=2, freq="s", tz="UTC")
    ticks = wrangle(pd.DataFrame(dict(bid_price=[100.0, 90.0], ask_price=[100.2, 90.2]), index=idx))
    base = dict(d=1, place=idx[0].value, expire=idx[1].value + 10 ** 12)
    cell = dict(key="a", d=1, stop=98.0, target=105.0)
    entry, exit_ = simulate([dict(base, id="m", limit=None, cells=[cell]),
                             dict(base, id="l", limit=95.0, cells=[])], ticks)
    assert entry["m"][1] == 100.2 and exit_["a"][1:] == (90.0, "stop") and entry["l"][1] == 95.0, (entry, exit_)


def read_ticks(month):
    y, m = month.split("-")
    with zipfile.ZipFile(TICKS / f"{y}_{m}" / "t.zip") as z:
        d = pd.read_csv(z.open(z.namelist()[0]), usecols=["Timestamp", "Bid", "Ask"])
    d.index = pd.DatetimeIndex(pd.to_datetime(d.pop("Timestamp"), utc=True, format="ISO8601")).as_unit("ns")
    d.columns = ["bid_price", "ask_price"] if d.columns[0] == "Bid" else ["ask_price", "bid_price"]
    return d.sort_index(kind="stable")


def signals_of(month):
    """Engine trades of the month as orders for Nautilus, with the engine's result per cell."""
    start = pd.Period(month) - 1
    m1 = engine.load(SYMBOL, f"{start}-01", pd.Period(month).end_time.normalize())
    m1.index = m1.index.as_unit("ns")
    T = m1.index.asi8
    signals = []
    for tf in (5, 15):
        b = engine.bars(m1, tf)
        trades, events = engine.detect(b, m1, tf)
        trades = engine.outcomes(trades, m1)
        zones = events["zones"].set_index("zid")
        for i, t in enumerate(trades.to_dict("records")):
            if t["entry"] not in ("REJ", "MID") or t["t_entry"].strftime("%Y-%m") != month:
                continue
            d, row, price = int(t["d"]), int(t["row"]), float(t["price"])
            cells = []
            for stop_name, g in CELLS:
                R = t[f"R_{stop_name}_{g}"]
                if np.isnan(R):
                    continue
                stop = float(t[f"stop_{stop_name}"])
                risk = d * (price - stop)
                target = float(t["liq"]) if g == "LIQ" else price + d * int(g[0]) * risk
                x_time = t[f"x_{stop_name}_{g}"]
                xr = int(m1.index.get_loc(x_time))
                px = price + d * R * risk
                o, adverse, favour = ((m1.o.iat[xr], m1.l.iat[xr], m1.h.iat[xr]) if d > 0
                                      else (m1.ao.iat[xr], m1.ah.iat[xr], m1.al.iat[xr]))
                half = 0.5 * m1.sp.iat[xr]
                stop_fill = d * min(d * stop, d * o) - d * half
                if abs(px - target) < 1e-6:
                    kind = "target"
                elif d * (adverse - stop) <= 0 and abs(px - stop_fill) < 1e-6:
                    kind = "stop"
                else:
                    kind = "time"
                both = kind == "stop" and d * (favour - target) >= 0 and (t["at_open"] or xr > row)
                cells.append(dict(key=f"{month}/{tf}/{i}/{stop_name}/{g}", d=d, stop=stop, target=target,
                                  stop_name=stop_name, target_name=g, risk=risk, R=float(R), x=px, kind=kind,
                                  x_row_ts=int(T[xr]), both=bool(both), half=float(half)))
            if not cells:
                continue
            sig = dict(id=f"{month}/{tf}/{i}", month=month, tf=tf, entry=t["entry"], d=d, price=price,
                       at_open=bool(t["at_open"]), row_ts=int(T[row]), limit=None, place=int(T[row]), expire=None,
                       cells=cells)
            if t["entry"] == "MID":
                z = zones.loc[t["zid"]]
                born, death = int(z.birth), int(z.death)
                end = death if death >= 0 else len(b) - 1
                sig.update(limit=float((z.top + z.bottom) / 2), place=b.index[born + 1].value,
                           expire=(b.index[end] + pd.Timedelta(minutes=tf)).value)
            signals.append(sig)
    return signals


def reason_of(s, c, entry_px, ts, exit_px, kind, d_pnl):
    """Why the two engines differ on one trade."""
    d = s["d"]
    minute = 60_000_000_000
    if kind != c["kind"]:
        if not s["at_open"] and kind == "target" and ts // minute * minute == s["row_ts"]:
            return "limit fill timing"
        if c["both"] and kind == "target":
            return "same minute stop and target"
        if "time" in (kind, c["kind"]):
            return "time exit"
        return "BUG?"
    if abs(d_pnl) / c["risk"] < 0.005:
        return "none"
    from_entry = d * (entry_px - s["price"])
    if abs(from_entry) >= abs(d_pnl - from_entry):
        return "market entry slippage" if s["entry"] == "REJ" else "limit fill price"
    if kind == "stop":
        return ("stop slippage larger than half spread" if d * (c["stop"] - exit_px) > c["half"]
                else "stop slippage smaller than half spread")
    return "time exit price" if kind == "time" else "target fill price"


def run_month(month):
    signals = signals_of(month)
    d = read_ticks(month)
    # the ticks must be the ones the 1-minute bars were built from
    low = d.bid_price.groupby(d.index.floor("min").tz_localize(None)).min()
    m1 = engine.load(SYMBOL, f"{month}-01", pd.Period(month).end_time.normalize())
    assert low.index.equals(m1.index) and np.allclose(low.values, m1.l.values), "ticks do not match the bars"
    entry, exits = simulate(signals, wrangle(d))
    rows = []
    for s in signals:
        for c in s["cells"]:
            row = dict(id=c["key"], month=month, tf=s["tf"], entry=s["entry"], stop=c["stop_name"],
                       target=c["target_name"], side=s["d"], entry_time=pd.Timestamp(s["row_ts"]),
                       stop_price=c["stop"], target_price=c["target"], entry_engine=s["price"],
                       exit_time_engine=pd.Timestamp(c["x_row_ts"]), exit_price_engine=c["x"], R_engine=c["R"],
                       outcome_engine=c["kind"])
            if s["id"] not in entry or c["key"] not in exits:
                rows.append(dict(row, reason="BUG? no fill in Nautilus"))
                continue
            entry_ts, entry_px = entry[s["id"]]
            ts, exit_px, kind = exits[c["key"]]
            pnl_t = s["d"] * (exit_px - entry_px)
            d_pnl = s["d"] * (c["x"] - s["price"]) - pnl_t
            risk_t = s["d"] * (entry_px - c["stop"])
            R_t = pnl_t / risk_t if risk_t > 0 else np.nan  # filled beyond its own stop: no R at the real fill
            rows.append(dict(row, entry_fill_ticks=pd.Timestamp(entry_ts), entry_ticks=entry_px,
                             exit_time_ticks=pd.Timestamp(ts), exit_price_ticks=exit_px, R_ticks=R_t,
                             outcome_ticks=kind, entry_diff=s["d"] * (entry_px - s["price"]), pnl_diff=d_pnl,
                             risk_engine=c["risk"], R_diff=c["R"] - R_t, R_diff_same_risk=d_pnl / c["risk"],
                             reason=reason_of(s, c, entry_px, ts, exit_px, kind, d_pnl)))
    return rows


def explain(r, ticks):
    """One large difference, with the raw ticks around the tick-side exit and the engine's exit minute."""
    side = "long" if r.side > 0 else "short"
    print(f"\n{r.id} {r.entry} {side} stop {r.stop_price:.3f} target {r.target_price:.3f} | {r.reason} | "
          f"R diff {r.R_diff:+.3f} (same risk {r.R_diff_same_risk:+.3f}), ${r.pnl_diff:+.3f}")
    print(f"  engine: in {r.entry_engine:.3f} at {r.entry_time}, {r.outcome_engine} {r.exit_price_engine:.3f} "
          f"in minute {r.exit_time_engine}")
    print(f"  ticks : in {r.entry_ticks:.3f} at {r.entry_fill_ticks}, {r.outcome_ticks} "
          f"{r.exit_price_ticks:.3f} at {r.exit_time_ticks}")
    for name, at in (("entry", r.entry_fill_ticks), ("exit", r.exit_time_ticks)):
        i = ticks.index.searchsorted(at.tz_localize("UTC"))
        near = ticks.iloc[max(i - 2, 0):i + 2]
        print(f"  {name} ticks:", "; ".join(f"{t:%d %H:%M:%S.%f} {b:.3f}/{a:.3f}"
                                            for t, b, a in zip(near.index, near.bid_price, near.ask_price)))
    m = ticks.loc[r.exit_time_engine.tz_localize("UTC"):
                  (r.exit_time_engine + pd.Timedelta("59.999999s")).tz_localize("UTC")]
    print(f"  engine exit minute: {len(m)} ticks, bid {m.bid_price.min():.3f}..{m.bid_price.max():.3f}, "
          f"ask {m.ask_price.min():.3f}..{m.ask_price.max():.3f}, mean spread {(m.ask_price - m.bid_price).mean():.3f}")


def stats(x, name):
    print(f"  {name:<28} mean {x.R_diff.mean():+.4f}   same-risk {x.R_diff_same_risk.mean():+.4f}")


def main():
    selfcheck()
    with ProcessPoolExecutor(2) as pool:
        x = pd.DataFrame([r for rows in pool.map(run_month, MONTHS) for r in rows])
    OUT.parent.mkdir(exist_ok=True)
    x.to_csv(OUT, index=False)
    ok = x[x.R_diff_same_risk.notna()]
    sig = ok.assign(s=ok.id.str.rsplit("/", n=2).str[0]).drop_duplicates("s")
    print(f"hold {engine.MAX_HOLD_HOURS} h")
    print(f"compared: {len(ok)} trade-cells from {len(sig)} signals; not filled in Nautilus: {len(x) - len(ok)}; "
          f"filled beyond own stop (no own-risk R): {int(ok.R_diff.isna().sum())}")
    print(f"same outcome (stop/target/time): {(ok.outcome_engine == ok.outcome_ticks).mean():.4%}")
    print("entry difference in $, per signal, positive = ticks paid more than the engine:")
    for name, g in [("all", sig)] + list(sig.groupby("entry")):
        print(f"  {name:<4} mean {g.entry_diff.mean():+.4f} median {g.entry_diff.median():+.4f}")
    print("R difference, engine minus ticks (positive = 1-minute engine flatters):")
    stats(ok, "overall")
    for col in ("month", "tf", "entry", "stop", "target"):
        for name, g in ok.groupby(col):
            stats(g, f"{col} {name}")
    stats(ok[ok.outcome_engine == "stop"], "engine exit was a stop")
    print("part of the overall same-risk mean by reason (sums to it):")
    for name, g in ok.groupby("reason"):
        note = f"   ({len(g)} trade-cells)" if name in ("BUG?", "same minute stop and target", "limit fill timing",
                                                        "time exit") else ""
        print(f"  {name:<40} {g.R_diff_same_risk.sum() / len(ok):+.5f}{note}")
    # 10 largest, one per distinct fill pair so six cells of one signal do not repeat
    big = ok.loc[ok.R_diff_same_risk.abs().sort_values(ascending=False).index]
    big = big.drop_duplicates(["entry_fill_ticks", "exit_time_ticks", "side"]).head(10)
    bugs = ok[ok.reason == "BUG?"].head(5)
    cache = {m: read_ticks(m) for m in MONTHS}
    print("\n10 largest differences:")
    for r in big.itertuples():
        explain(r, cache[r.month])
    if len(bugs):
        print("\nunexplained (BUG?) examples:")
        for r in bugs.itertuples():
            explain(r, cache[r.month])


if __name__ == "__main__":
    sys.exit(main())
