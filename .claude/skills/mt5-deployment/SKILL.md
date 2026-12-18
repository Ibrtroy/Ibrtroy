---
name: mt5-deployment
description: Run and publish MetaTrader 5 Expert Advisors - the four permission checks (terminal, program, account, server), OnInit return codes and OnDeinit reasons, rebuilding state after a restart, global variables and files, WebRequest allow-list, MetaTrader VPS migration rules (automated trading is always on there, no DLLs, what moves and what does not), build updates that change behaviour, and the MQL5 Market rules and pre-publication checks with the error each one causes (not enough money, invalid volume, invalid stops, array out of range, zero divide). Use when someone moves an EA to live or a VPS, asks why it stopped trading after a restart, or submits a product to the MQL5 Market.
---

# Running and publishing MT5 EAs

Facts checked 15 December 2026; sources in [reference.md](reference.md).

## Permissions: check all four, name the one that fails

| Check | False means |
|---|---|
| `TerminalInfoInteger(TERMINAL_TRADE_ALLOWED)` | the Algo Trading button is off |
| `MQLInfoInteger(MQL_TRADE_ALLOWED)` | off in this EA's own settings |
| `AccountInfoInteger(ACCOUNT_TRADE_EXPERT)` | the server forbids EAs on this account |
| `AccountInfoInteger(ACCOUNT_TRADE_ALLOWED)` | no connection, investor password, or account disabled |

`TradingAllowed()` in `mt5-trade-execution/templates/SafeTrade.mqh` does this.

## Start and stop

- `OnInit` returns `INIT_FAILED` (the EA is removed), `INIT_PARAMETERS_INCORRECT`
  (bad inputs; the optimiser skips the set) or `INIT_SUCCEEDED`.
- Changing symbol, timeframe or inputs runs `OnDeinit` and `OnInit` but does **not**
  reload the EA: global and static variables keep old values. Reset them in `OnInit`.
- `OnDeinit` is cut off after 2.5 seconds. Do not leave important saves for it.
- Reasons worth logging: 1 removed, 3 chart change, 5 inputs, 6 account, 9 terminal
  closed.

## Surviving a restart

Rebuild state from the server, in this order, every time `OnInit` runs:

1. Open positions with your symbol and magic number.
2. Pending orders with your magic number.
3. Today's deals (`HistorySelect`), for daily loss and trade counts.
4. Only then, files or global variables for what the server cannot know (a trailing
   peak, a disabled flag).

It must be safe to run twice. Terminal global variables are deleted four weeks after
the last access; `GlobalVariablesFlush()` forces a save. Build 6380 fixed a bug in
saving existing global variables when new ones are added, so do not trust them alone
on older builds.

## MetaTrader VPS

- **On the VPS automated trading is always allowed**, even if it is off in the
  terminal or in the EA. Every EA on a migrated chart can trade. Remove the ones that
  should not before you migrate.
- Migration switches off local algo trading to prevent double trading. Turning it back
  on runs the EA twice.
- It moves charts with an EA, their indicators, inputs and the WebRequest list. It does
  **not** move scripts or charts without an EA. Files and global variables are not on
  the published list: assume they stay behind.
- One-way sync, only when you ask for it: after editing the EA, migrate again.
- No DLLs: the program stops at the first call. Detect the VPS with
  `TerminalInfoInteger(TERMINAL_VPS)`.
- If the subscription lapses, the hosted data is deleted. Keep stops on the server.

## WebRequest

Only URLs the user has listed (Tools > Options > Expert Advisors), blocking, not from
indicators, not in the tester. Use short timeouts, handle -1 (5200 bad URL, 5201 no
connection, 5202 timeout), never send account data the user has not agreed to, and
never let a failed request stop position management.

## Updates

Terminals update themselves. Build 6380 (3 December 2026) changed the layout of
inherited structs with `pack(N)` (binary files and DLL exchange), several built-in
indicators at extreme settings, matrix spectrum results and tester calculations.
After an update: recompile, rerun one known backtest, compare.

## MQL5 Market

The automatic checks come from the official article and can be run at home first:

| Test | Failure |
|---|---|
| Deposit of 1 USD: no order without a margin check | 10019 not enough money |
| Volume min, max, step | 10014 invalid volume |
| `SYMBOL_VOLUME_LIMIT`, `ACCOUNT_LIMIT_ORDERS` | 10034, 10033 |
| Stops and freeze level | 10016, 10029 |
| Modify only when something changes | 10025 no changes |
| W1, MN1, short history, symbol switch | array out of range, zero divide |
| Custom indicators embedded as resources; no DLL, no imported EX5 | rejected |
| Indicators on 10 years of M1 | too slow |

Compile as **X64 Regular**; AVX builds cannot be uploaded and MetaEditor may default
to AVX2 since build 5800.

Listing rules: no promise of profit, no backtest shown as real results, no external or
messenger links, no behaviour that depends on account number, type or server name, no
own licensing system, English inputs and screenshots, minimum price 30 USD, 20%
commission. Do not help anyone disguise a martingale, fake a track record, or special-case
the validator's account.

## Go-live checklist

1. `mql5-code-check` clean, compiled with 0 errors and 0 warnings.
2. Weeks on a demo account with the same broker, account type and symbol suffix.
3. Unique magic number; smallest volume first.
4. A maximum loss in the EA and a stop loss on the server for every position.
5. Phone alerts for errors, and a person who knows how to switch it off.
6. The user, not the assistant, turns live trading on.
