---
name: mt5-indicators
description: Write custom MetaTrader 5 indicators in MQL5 that are fast, correct and do not repaint - indicator_buffers vs indicator_plots, SetIndexBuffer, OnCalculate forms, prev_calculated, ArraySetAsSeries direction, EMPTY_VALUE, using another indicator through a handle with BarsCalculated and CopyBuffer, errors 4806 and 4807, why one slow indicator freezes a whole symbol, and the causes of repainting with fixes. Includes a compiled indicator template. Use when someone writes or fixes an MT5 indicator, sees arrows that disappear, wrong or empty lines, "array out of range", or reads an indicator from an EA.
---

# MT5 custom indicators

Start from [templates/ClosedBarEma.mq5](templates/ClosedBarEma.mq5): two plots, a
hidden calculation buffer fed by another indicator's handle, incremental
calculation, and arrows that appear only on closed bars. It compiles with 0 errors
and 0 warnings on build 6380. Facts checked 15 December 2026; sources in
[reference.md](reference.md).

## Skeleton rules

- `#property indicator_buffers` counts **every** array bound with `SetIndexBuffer`;
  `#property indicator_plots` counts what is drawn. Candles use 4 buffers for 1 plot.
- Helper arrays bound as `INDICATOR_CALCULATIONS` come after the drawn ones.
- Buffers have no size in `OnInit`: reading them there is "array out of range".
- New buffer elements can hold anything. Write every bar, including gaps
  (`EMPTY_VALUE`, the default; change it with `PLOT_EMPTY_VALUE`).
- Call `ArraySetAsSeries` **after** `SetIndexBuffer`, and also on `time`, `close` and
  the other `OnCalculate` arrays: do not rely on their default direction.

## prev_calculated

It is what you returned last time. On most ticks it equals `rates_total`, and it
goes back to 0 when history loads or gaps are filled, so 0 is not only "first run".

```mql5
int start = prev_calculated > 0 ? prev_calculated - 1 : 0;   // redo the bar that was still forming
for(int i = start; i < rates_total; i++) { /* oldest to newest */ }
return rates_total;                                          // 0 = "not ready", forces a full recalculation
```

Without it every tick recalculates the whole history. All indicators on a symbol
share **one thread** that also processes that symbol's ticks, so one slow indicator
stalls every chart of the symbol.

## Reading another indicator

1. Create the handle in `OnInit`; fail with `INIT_FAILED` on `INVALID_HANDLE`.
2. Wait until `BarsCalculated(handle) >= rates_total`; otherwise return 0.
3. Check the `CopyBuffer` count. Inside an indicator it returns -1 at once while data
   is being built; an EA or script waits up to a timeout.
4. `CopyBuffer` writes oldest to newest. In a plain array the newest value is last.
5. Error 4806 usually means "not ready, try on the next tick". 4807 is a bug: a wrong
   or released handle. Set the variable to `INVALID_HANDLE` after `IndicatorRelease`.

## Repainting

| Cause | Fix |
|---|---|
| Signal read from the forming bar | draw and alert only for `i < rates_total - 1` |
| Pattern needs N later bars (fractals, ZigZag) | say so; mark it when confirmed, N bars late |
| Unfinished higher-timeframe bar | use the last **closed** higher-timeframe bar |
| Different values after a restart | make the full calculation and the incremental one give the same numbers |

Test: attach the indicator, let some bars form, take a screenshot, then change
timeframe and back. Every old arrow must be in the same place.

Tell the user plainly when an indicator repaints by design. A backtest that reads
repainted values is worthless.

## Not allowed in indicators

`OrderSend`, `OrderCheck`, `OrderCalcMargin`, `WebRequest` (error 4014), sockets,
`Sleep`, `MessageBox`. Put trading and network code in an EA or a service.

## After a terminal update

Build 6380 (3 December 2026) corrected several built-in indicators at extreme
parameters, including RSI, Stochastic, TRIX, DEMA/TEMA, AMA, FRAMA, VIDYA, Williams %R
and SAR. If a comparison with old values fails there, check the build before the code.

Finish with `mql5-code-check`.
