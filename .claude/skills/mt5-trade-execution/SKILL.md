---
name: mt5-trade-execution
description: Send, modify and close orders in MetaTrader 5 correctly with MQL5 - MqlTradeRequest, OrderSend, OrderSendAsync, OrderCheck and CTrade; what their true result really means; trade server return codes (10004 requote, 10013 invalid request, 10014 invalid volume, 10016 invalid stops, 10019 no money, 10027 autotrading disabled, 10030 invalid fill) with what to do; filling modes FOK, IOC, BOC and Return by execution mode; stops level, freeze level and volume steps; netting vs hedging, position tickets vs identifiers; OnTradeTransaction. Includes a compiled SafeTrade.mqh helper. Use when someone writes or debugs MT5 order code, sees "invalid stops", "unsupported filling mode" or error 4756, or their EA opens, closes or modifies the wrong position.
---

# MT5 trade execution

Most "my EA does not trade" problems are one of four things: the result was
never read, the filling mode is wrong, the stops or volume break a broker rule,
or the code handles positions as if every account were netting. Facts checked
15 December 2026; sources in [reference.md](reference.md).

Start from [templates/SafeTrade.mqh](templates/SafeTrade.mqh) for market orders:
it refuses to send without a valid stop distance, floors the volume, snaps prices to
the tick grid, checks permissions, stops level and margin, picks the filling mode,
reads the return code and retries only price changes. It compiles with 0 errors and 0 warnings on build 6380; it has not
been run against a live server, so test it on a demo account first.

## What `true` means

| Call | `true` means | Success is |
|---|---|---|
| `OrderSend` | the request passed a basic check and was sent | `result.retcode` 10009 or 10010 (10008 for pending orders) |
| `CTrade::Buy`, `PositionClose`, ... | the same | `ResultRetcode()` as above |
| `OrderSendAsync` | sent, nothing more; retcode is 10008 | the matching `request_id` in `OnTradeTransaction` |
| `OrderCheck` | funds and parameters look right | retcode **0**, not 10009 |

```mql5
if(!trade.PositionClose(ticket) || (trade.ResultRetcode() != TRADE_RETCODE_DONE &&
                                    trade.ResultRetcode() != TRADE_RETCODE_DONE_PARTIAL))
   PrintFormat("close %I64u failed: %u %s", ticket, trade.ResultRetcode(), trade.ResultRetcodeDescription());
```

After `10010 DONE_PARTIAL`, read `result.volume`: the rest was not filled.

## Return codes: what to do

The grouping is engineering judgement; MetaQuotes publishes meanings, not a
retry policy.

| Group | Codes |
|---|---|
| Done | 10009 done, 10010 partial, 10008 placed (pending or async) |
| Retry once or twice with a fresh price | 10004 requote, 10020 price changed |
| Wait for a tick, then decide again | 10021 no quotes, 10029 frozen |
| **Check positions and orders before anything else** | 10012 timeout, 10011 processing error, 10031 no connection, 10023 order state changed, 10039 a close order already exists: something may already have been executed |
| Back off | 10024 too many requests, 10028 locked |
| Not a failure | 10025 no changes, 10036 position already closed |
| Fix the code | 10013 request, 10014 volume, 10015 price, 10016 stops, 10022 expiration, 10030 filling, 10035 order type, 10038 close volume |
| Stop and tell the user | 10006 rejected, 10007 canceled, 10017 trade disabled, 10018 market closed, 10019 no money, 10026 / 10027 autotrading off (server / terminal), 10032 live accounts only, 10033 / 10034 / 10040 limits, 10041 pending activation rejected, 10042-10046 account or symbol restrictions |

Never write `while(!OrderSend(...))`: a permanent error then floods the server.

## Filling mode (10030)

The symbol's **flags** and the order's **values** are different numbers:

| Policy | `SYMBOL_FILLING_MODE` flag | `ENUM_ORDER_TYPE_FILLING` value |
|---|---|---|
| Fill or Kill | 1 | 0 |
| Immediate or Cancel | 2 | 1 |
| Book or Cancel | 4 | 3 |
| Return | none | 2 |

- Market execution: FOK or IOC only if flagged, Return never.
- Exchange execution: FOK or IOC if flagged, Return always.
- Instant and Request execution: FOK, IOC and Return, whatever the flags say.
- Pending orders: `ORDER_FILLING_RETURN`.
- `trade.SetTypeFillingBySymbol(symbol)` picks FOK, else IOC, from the flags. It never
  picks Return and then gives `false`, which is wrong for symbols without flags on
  Exchange, Instant or Request execution: use `SetFilling()` in the template.
- Set it explicitly. MetaQuotes' own pages disagree about the default.

## Prices, stops, volume

- Buy at Ask, sell at Bid. A long position's SL and TP are compared with **Bid**,
  a short's with **Ask**.
- SL, TP and pending prices must be at least `SYMBOL_TRADE_STOPS_LEVEL` points
  away (10016). 0 means no fixed minimum, not "anything goes".
- Inside `SYMBOL_TRADE_FREEZE_LEVEL` you cannot modify, delete or close (10029).
- Round prices to `SYMBOL_TRADE_TICK_SIZE`; on metals and indices this is often
  not `_Point`.
- Floor volume to `SYMBOL_VOLUME_STEP`. Below the minimum, skip the trade; rounding
  up adds risk nobody asked for. `SYMBOL_VOLUME_LIMIT` caps one direction.
- `deviation` is ignored on Market and Exchange execution: it gives **no**
  slippage protection there.
- Some servers refuse SL/TP in the opening request. Then set them with a second
  request, and decide in advance what happens if that one fails.

## Netting and hedging

- Netting: one position per symbol. Hedging: many. Read `ACCOUNT_MARGIN_MODE`.
- On hedging accounts `PositionSelect(symbol)` takes the **lowest ticket**, which may
  belong to another EA. `trade.PositionClose(symbol)` in the standard library closes the
  first position with the CTrade object's own magic number; if you never set one (0),
  that matches manual trades. Loop and act by ticket instead:

```mql5
for(int i = PositionsTotal() - 1; i >= 0; i--)          // downwards: closing shifts the list
  {
   const ulong ticket = PositionGetTicket(i);           // also selects it
   if(ticket == 0 || PositionGetString(POSITION_SYMBOL) != _Symbol || PositionGetInteger(POSITION_MAGIC) != InpMagic)
      continue;
   // act on `ticket` here and check the result
  }
```

- Order = instruction, deal = execution, position = result. One order can create
  several deals.
- `POSITION_TICKET` can change (swap re-opening, netting reversal);
  `POSITION_IDENTIFIER` does not. Join history with the identifier, send requests
  with the ticket.

## OnTradeTransaction

- Several events per request, order **not guaranteed**. Keep the handler short:
  the queue holds 1,024 events and drops the oldest.
- Fills arrive as `TRADE_TRANSACTION_DEAL_ADD`. `TRADE_TRANSACTION_POSITION` is for
  changes not caused by a deal.
- `request` and `result` are only filled for `TRADE_TRANSACTION_REQUEST`.

## Before live money

Run `mql5-code-check` on the source, then test on a demo account with the same
broker and account type as the live one: filling modes, stops level and netting
differ between brokers. Never place, modify or close a live order without the
user's explicit go-ahead.
