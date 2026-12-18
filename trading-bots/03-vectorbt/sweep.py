"""VectorBT demo: test every fast/slow MA pair on real BTC/USDT 5m data in one vectorized pass.

Data: Binance BTC/USDT 5m candles, 2025-11-24 to 2025-12-04 (copied from Freqtrade's test data).
Run:  ../.venv/bin/python sweep.py
"""

from pathlib import Path

import numpy as np
import pandas as pd
import vectorbt as vbt

DATA = Path(__file__).resolve().parents[1] / "01-freqtrade/user_data/data/binance/BTC_USDT-5m.feather"

df = pd.read_feather(DATA).set_index("date")
close = df["close"]
print(f"Bars: {len(close)}  from {close.index[0]}  to {close.index[-1]}")

windows = np.arange(5, 101, 5)  # 20 windows -> 190 unique (fast < slow) pairs
fast, slow = vbt.MA.run_combs(close, window=windows, r=2, short_names=["fast", "slow"])
entries = fast.ma_crossed_above(slow)
exits = fast.ma_crossed_below(slow)

pf = vbt.Portfolio.from_signals(close, entries, exits, fees=0.001, slippage=0.0005, init_cash=1000, freq="5min")

ret = pf.total_return()
print(f"Combinations tested: {len(ret)}")
print(f"Buy & hold return:   {close.iloc[-1] / close.iloc[0] - 1:+.2%}")
print(f"Median combo return: {ret.median():+.2%}")
print(f"Share of combos > 0: {(ret > 0).mean():.1%}")

print("\nTop 5 combinations (in-sample, not proof of an edge):")
top = ret.sort_values(ascending=False).head(5)
for idx, r in top.items():
    print(f"  fast={idx[0]:>3} slow={idx[1]:>3}  return={r:+.2%}  trades={pf[idx].trades.count()}  maxDD={pf[idx].max_drawdown():.2%}")

print("\nBottom 3:")
for idx, r in ret.sort_values().head(3).items():
    print(f"  fast={idx[0]:>3} slow={idx[1]:>3}  return={r:+.2%}")

best = top.index[0]
print(f"\nFull stats for best combo fast={int(best[0])} slow={int(best[1])}:")
print(pf[best].stats())
