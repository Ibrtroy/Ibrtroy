---
name: mql5-code-check
description: Compile MQL5 from the command line and find the bugs the MetaEditor compiler accepts silently - an indicator handle used as a price, CopyBuffer results ignored, orders sent in endless retry loops, SYMBOL_FILLING_MODE compared with ORDER_FILLING constants, OrderCheck compared with 10009, positions closed while counting upwards, missing magic-number, volume, stops-level and margin checks, full recalculation in indicators, and leftover MQL4 calls with their MQL5 replacements. Includes a tested linter for .mq5 and .mqh files and a compile-log reader, because MetaEditor's exit code is reversed. Use when someone asks to review, lint, compile or debug an Expert Advisor, indicator or script, or an AI assistant has just written MQL5 code.
allowed-tools: Bash(python ${CLAUDE_SKILL_DIR}/scripts/mql5_lint.py *)
---

# MQL5 code check

"0 errors, 0 warnings" only means the code is valid MQL5. This function compiles
cleanly on build 6380 and is wrong twice:

```mql5
void OnTick()
  {
   double ma = iMA(_Symbol, _Period, 20, 0, MODE_SMA, PRICE_CLOSE);   // a handle (10, 11, ...), not a price
   double b[];
   CopyBuffer(1, 0, 0, 1, b);                                          // result ignored
  }
```

Facts checked 15 December 2026; sources in [reference.md](reference.md).

## 1. Lint

```bash
python ${CLAUDE_SKILL_DIR}/scripts/mql5_lint.py check MyEA.mq5
python ${CLAUDE_SKILL_DIR}/scripts/mql5_lint.py check path/to/MQL5/Experts/MyProject --strict
```

It follows the project's own includes, skips comments, strings and
`#ifdef __MQL4__` code, and never runs anything. Exit code 1 means errors (with
`--strict`, warnings too).

| Level | Examples |
|---|---|
| error | handle used as a value, `while(!trade.Buy())`, filling enums mixed, `OrderCheck` compared with 10009, forward loop that closes positions, filling values stored then compared, trading or `WebRequest` in an indicator, `ArraySetAsSeries` before `SetIndexBuffer`, MQL4 calls |
| warning | result or `CopyBuffer` ignored, return code never read, no magic number, no volume / stops-level / margin check, hard-coded filling, handle created in `OnTick`, `OrdersTotal()` used for open trades, timer not killed |
| info | `PositionSelect` on hedging accounts, `WebRequest` in the tester, DLL imports |

It is a text check, not a compiler. Known limits: closing positions in a counting
`while` loop, values passed through several functions, code built by macros, and checks
that live in a library it cannot see. Give it the `.mq5`, not a single include file.
Read the code as well; a clean report is not approval to trade.

## 2. Compile

If the user has enabled MetaEditor's official MCP server (build 6060 or later:
Tools > Options > MCP), use its `compile_file` and `syntax_check` tools.
Otherwise, in PowerShell:

```powershell
$f = "C:\path\MyEA.mq5"
Start-Process "C:\Program Files\MetaTrader 5\MetaEditor64.exe" -ArgumentList "/compile:`"$f`"", "/log" -Wait
python <path to this skill>\scripts\mql5_lint.py log "C:\path\MyEA.log"
```

- **The exit code is reversed**: 1 after a successful compile, 0 after a failed one
  (tested on build 6380). Always read the log.
- `/log` writes `MyEA.log` beside the source, in UTF-16. `/utf8` (build 6380+)
  writes UTF-8. The log reader accepts both.
- `/s` checks syntax only. `/include:"...\MQL5"` sets the folder that contains
  `Include`.
- The log names the CPU target. Since build 5800 MetaEditor may default to AVX2; the
  Market accepts only `X64 Regular`.
- Delete the old `.log` first, so a crash cannot leave yesterday's success behind.

## 3. Report

Give each finding with file and line, what happens on a real account, and the fix.
Put the ones that can lose money first: wrong volume, no stop, retry loops, acting
on positions the EA does not own. For broader EA design, use the `trading-studio`
plugin's `mql5-ea-builder` and `mql5-ea-reviewer`.
