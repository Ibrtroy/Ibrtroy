pass
Second engine: nautilus_trader 1.231.0 on raw ticks, gold, 2023-03 and 2024-04 (`crosscheck_nautilus.py`). Differences only, no profit figure was shown.
- 9,270 trades compared (2,268 signals, REJ and MID, both stops, targets 1R, 2R, LIQ, 5m and 15m). 99.89% ended the same way (stop, target or time).
- Our engine is stricter than the ticks by 0.033 R a trade on average, because it charges half a spread of slippage on every stop and market order.
  With that slippage removed, 1-minute bars alone would flatter the result by 0.006 R a trade (0.011 R on stopped trades).
- Largest gaps explained from the ticks: 5 limit entries whose target was hit inside the entry minute (our rule refuses that profit), one stop jumped by a gap,
  one time exit 17 seconds before the target.
- No engine bug found, so nothing was changed. Entry EDGE was not compared. Two months only.
