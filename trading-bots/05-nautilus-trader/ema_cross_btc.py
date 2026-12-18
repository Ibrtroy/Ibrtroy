"""NautilusTrader demo: event-driven long/short backtest (1x margin) of the built-in EMACross strategy on BTC/USDT 5m bars.

Data: Binance BTC/USDT 5m candles, 2025-11-24 to 2025-12-04 (copied from Freqtrade's test data).
Run:  ../.venv/bin/python ema_cross_btc.py
"""

from decimal import Decimal
from pathlib import Path

import pandas as pd

from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.examples.strategies.ema_cross import EMACross, EMACrossConfig
from nautilus_trader.model.currencies import USDT
from nautilus_trader.model.data import Bar, BarType
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Money
from nautilus_trader.test_kit.providers import TestInstrumentProvider

DATA = Path(__file__).resolve().parents[1] / "01-freqtrade/user_data/data/binance/BTC_USDT-5m.feather"


def load_bars(bar_type: BarType, instrument) -> list[Bar]:
    # Built by hand: BarDataWrangler rejects pandas 3's read-only arrays.
    df = pd.read_feather(DATA)
    step_ns = 5 * 60 * 1_000_000_000
    bars = []
    for row in df.itertuples(index=False):
        ts_close = int(row.date.value) + step_ns  # candle timestamps are open times
        bars.append(
            Bar(
                bar_type=bar_type,
                open=instrument.make_price(row.open),
                high=instrument.make_price(row.high),
                low=instrument.make_price(row.low),
                close=instrument.make_price(row.close),
                volume=instrument.make_qty(row.volume),
                ts_event=ts_close,
                ts_init=ts_close,
            )
        )
    return bars


def main() -> None:
    engine = BacktestEngine(BacktestEngineConfig(logging=LoggingConfig(log_level="ERROR")))

    venue = Venue("BINANCE")
    engine.add_venue(
        venue=venue,
        oms_type=OmsType.NETTING,
        account_type=AccountType.MARGIN,  # EMACross flips long/short, so spot cash cannot hold it
        base_currency=USDT,
        starting_balances=[Money(10_000, USDT)],
        default_leverage=Decimal(1),
    )

    instrument = TestInstrumentProvider.btcusdt_binance()
    engine.add_instrument(instrument)

    bar_type = BarType.from_str(f"{instrument.id}-5-MINUTE-LAST-EXTERNAL")
    bars = load_bars(bar_type, instrument)
    engine.add_data(bars)
    print(f"Loaded {len(bars)} bars for {instrument.id}")

    strategy = EMACross(
        EMACrossConfig(
            instrument_id=instrument.id,
            bar_type=bar_type,
            trade_size=Decimal("0.05"),
            fast_ema_period=20,
            slow_ema_period=60,
        )
    )
    engine.add_strategy(strategy)

    engine.run()

    with pd.option_context("display.max_rows", 100, "display.max_columns", None, "display.width", 200):
        print("\n=== Account report ===")
        print(engine.trader.generate_account_report(venue).tail(3))
        print("\n=== Positions (last 5) ===")
        positions = engine.trader.generate_positions_report()
        print(f"Closed positions: {len(positions)}")
        if len(positions):
            print(positions[["side", "quantity", "avg_px_open", "avg_px_close", "realized_pnl"]].tail(5))

    engine.dispose()


if __name__ == "__main__":
    main()
