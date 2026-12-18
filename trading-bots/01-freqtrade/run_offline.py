"""Run Freqtrade with no access to the exchange API.

Freqtrade loads the exchange's market list (api.binance.com/exchangeInfo) at
startup, even for a backtest. In a network-restricted sandbox that call fails.
This wrapper replaces ccxt's load_markets with a static market list for the
pairs in config.json, then hands control to the normal freqtrade CLI.

On a machine with internet access you do not need this file: run
    freqtrade backtesting -c config.json --userdir user_data --strategy SampleStrategy

Usage:
    python run_offline.py backtesting -c config.json --userdir user_data --strategy SampleStrategy
"""

import sys

import ccxt
import ccxt.async_support as ccxt_async


def _spot_market(base: str, quote: str, tick: float, step: float, min_amount: float) -> dict:
    return {
        "id": f"{base}{quote}",
        "symbol": f"{base}/{quote}",
        "base": base,
        "quote": quote,
        "settle": None,
        "baseId": base,
        "quoteId": quote,
        "settleId": None,
        "type": "spot",
        "spot": True,
        "margin": False,
        "swap": False,
        "future": False,
        "option": False,
        "active": True,
        "contract": False,
        "linear": None,
        "inverse": None,
        "contractSize": None,
        "taker": 0.001,
        "maker": 0.001,
        "precision": {"amount": step, "price": tick},
        "limits": {
            "amount": {"min": min_amount, "max": 9000000.0},
            "price": {"min": tick, "max": 1000000.0},
            "cost": {"min": 5.0, "max": 9000000.0},
            "leverage": {"min": None, "max": None},
        },
        "info": {},
    }


# Tick and lot sizes match Binance spot filters for these pairs.
STATIC_MARKETS = [
    _spot_market("BTC", "USDT", tick=0.01, step=0.00001, min_amount=0.00001),
    _spot_market("XRP", "USDT", tick=0.0001, step=0.1, min_amount=0.1),
    _spot_market("ETH", "USDT", tick=0.01, step=0.0001, min_amount=0.0001),
]


async def _load_markets_async(self, reload=False, params=None):
    return self.set_markets(STATIC_MARKETS)


def _load_markets_sync(self, reload=False, params=None):
    return self.set_markets(STATIC_MARKETS)


ccxt_async.binance.load_markets = _load_markets_async
ccxt.binance.load_markets = _load_markets_sync

if __name__ == "__main__":
    from freqtrade.main import main

    main(sys.argv[1:])
