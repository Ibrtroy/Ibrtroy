---
name: mql4-to-mql5
description: Port MetaTrader 4 Expert Advisors, indicators and scripts (MQL4, .mq4) to MetaTrader 5 (MQL5) without changing what the strategy does - mapping of Ask, Bid, OrderSend, OrderSelect loops, OrderClose, MarketInfo, AccountBalance, iMA values to handles, IndicatorCounted, SetIndexStyle, time and object functions; the order / deal / position model; array direction; uninitialised variables; and a check that old and new versions trade alike. Uses a linter that lists 105 common MQL4 names with line and replacement. Use when someone wants to convert, migrate or port an MT4 EA or indicator to MT5, gets "undeclared identifier" errors from old code, or their broker is dropping MT4.
allowed-tools: Bash(python ${CLAUDE_SKILL_DIR}/../mql5-code-check/scripts/mql5_lint.py *)
---

# Porting MQL4 to MQL5

MetaQuotes no longer sells MT4 licences and puts new features only in MT5, though
MT4 still receives fixes (build 1490, 2 October 2026). A port that compiles is the
easy half; the hard half is making it trade the same. Facts checked
15 December 2026; sources in [reference.md](reference.md).

## Steps

1. **Write down the rules** of the old EA: signal and which bar it reads, stops,
   sizing, filters, what it does with an existing trade. Confirm with the user.
2. **Copy** the file to `.mq5`. Never edit the only copy of the `.mq4`.
3. **List the leftovers:**

   ```bash
   python ${CLAUDE_SKILL_DIR}/../mql5-code-check/scripts/mql5_lint.py check MyEA.mq5
   ```

4. Replace trading code first (below), then indicators, then the rest.
5. Compile with `mql5-code-check`, lint again.
6. **Compare** both versions (last section).

## What changed

| MQL4 | MQL5 |
|---|---|
| `init`, `start`, `deinit` | `OnInit`, `OnTick` / `OnCalculate` / `OnStart`, `OnDeinit(const int reason)`. A leftover `start()` compiles and **never runs** |
| `Ask`, `Bid`, `RefreshRates()` | `MqlTick t; SymbolInfoTick(_Symbol, t)`, each time you need a price |
| `Bars`, `Point`, `Digits` | `Bars(_Symbol, _Period)`, `_Point`, `_Digits` |
| `Close[i]`, `Time[i]` | `iClose(_Symbol, _Period, i)`, or `CopyClose` with `ArraySetAsSeries(a, true)` |
| `iMA(..., shift)` returns a value | `iMA(...)` returns a **handle**: create in `OnInit`, read with `CopyBuffer` |
| `OrderSend(sym, cmd, ...)` returns a ticket | `CTrade` or `OrderSend(request, result)`; read the return code |
| `OrderSelect` over `MODE_TRADES` | two loops: `PositionGetTicket(i)` for open trades, `OrderGetTicket(i)` for pending orders |
| `OrderSelect` over `MODE_HISTORY` | `HistorySelect(from, to)`, then `HistoryDealGetTicket(i)` |
| `OrderClose`, `OrderModify` | `trade.PositionClose(ticket)`, `trade.PositionModify(ticket, sl, tp)` |
| `MarketInfo(s, MODE_MINLOT)` | `SymbolInfoDouble(s, SYMBOL_VOLUME_MIN)`; stop level: `SymbolInfoInteger(s, SYMBOL_TRADE_STOPS_LEVEL)` |
| `AccountBalance()`, `AccountEquity()` | `AccountInfoDouble(ACCOUNT_BALANCE)`, `(ACCOUNT_EQUITY)` |
| `IndicatorCounted()` | `prev_calculated` in `OnCalculate` |
| `SetIndexStyle`, `SetIndexLabel` | `PlotIndexSetInteger`, `PlotIndexSetString` |
| `ObjectCreate(name, type, window, ...)` | `ObjectCreate(0, name, type, window, ...)`: chart ID first |
| `TimeHour(t)` | `MqlDateTime d; TimeToStruct(t, d); d.hour` |

The linter knows 105 common MQL4 names; the build 6380 compiler rejects every one of
them. Anything rarer shows up as a compiler error, so fix those too.

## Traps that compile

- **Handles.** `double ma = iMA(...)` compiles and compares prices with the number
  10. Also drop the old `shift` argument: the bar index moves to `CopyBuffer`.
- **`OrdersTotal()` counts pending orders only.** Open trades are `PositionsTotal()`.
  `if(OrdersTotal() == 0) trade.Buy(...)` compiles, sees 0 forever and can buy on
  **every tick**. Search for it first.
- **Wrapper functions** that create a handle and read it in the same call can return
  nothing on first use, because the indicator is still calculating.
- **Array direction.** In MQL5 indicator buffers index 0 is the **oldest** bar. Set
  `ArraySetAsSeries` explicitly, after `SetIndexBuffer`.
- **Local variables are not zeroed** in MQL5. Initialise every one.
- **Out-of-range array access stops the program**; non-strict MQL4 carried on.
- **One MQL4 order is now an order, a deal and a position.** Profit, commission and
  swap of a closed trade are spread over its deals (join on `DEAL_POSITION_ID`).
- **Netting accounts**: an opposite order reduces or reverses the position instead of
  opening a second trade. Hedge and grid EAs need a hedging account.
- **`TRADE_TRANSACTION_*` and several position tickets**: see `mt5-trade-execution`.

## Is it the same strategy?

1. Test both on the same broker, symbol, dates, deposit and spread. Export both
   trade lists.
2. Match trades by open time and direction. Explain every missing, extra or shifted
   trade; do not accept "about the same profit".
3. Small price and swap differences are normal: the platforms have separate servers,
   history and tick models. Different *signals* are not normal: look first at the
   bar index, indicator warm-up and server time zone.
4. Run on demo before replacing a live MT4 EA, and never run both live on the same
   signals by accident.

If the user has the source as `.ex4` only, stop: ask for the `.mq4` from the author.
Do not decompile other people's programs.
