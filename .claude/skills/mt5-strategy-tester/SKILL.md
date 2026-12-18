---
name: mt5-strategy-tester
description: Run MetaTrader 5 Strategy Tester backtests and optimisations that mean something - what each modelling mode simulates (every tick, real ticks, 1 minute OHLC, open prices only, math), why SL and TP fill without slippage in the fast modes, delays, forward periods, optimisation criteria, OnTester, TesterStatistics, the terminal64 /config ini file and .set syntax, what does not work in the tester - and judge the results with a tool that reads the optimisation XML export, finds lucky spikes, unused inputs and whether the backtest ranking survived the forward period. Use when someone tests or optimises an EA, picks parameters from a results table, automates the tester, or asks why live results differ from the backtest.
allowed-tools: Bash(python ${CLAUDE_SKILL_DIR}/scripts/mt5_opt.py *)
---

# MT5 Strategy Tester

An optimisation always produces a best row. The question is whether that row is
skill or luck. Facts checked 15 December 2026; sources in
[reference.md](reference.md).

## Tool: read the optimisation export

In the terminal: Optimization Results (or Forward Results) tab, right click,
**Export to XML**.

```bash
python ${CLAUDE_SKILL_DIR}/scripts/mt5_opt.py plateau results.xml --min-trades 30
python ${CLAUDE_SKILL_DIR}/scripts/mt5_opt.py forward results.forward.xml --top 10
```

- `plateau` ranks by the optimisation criterion (`--by profit` to change that) and
  compares each top pass's **profit** with the passes one step away in each numeric
  input. If the typical neighbour earns under half as much, it is marked SPIKE. It names
  inputs that never changed the result and leaves them out of the comparison.
- `forward` shows the rank correlation between back-test and forward results and
  how the best back-test passes did afterwards.

Reading the export yourself: `Result` is the **criterion** (often the final
balance), not the profit. In a forward file every statistic belongs to the
forward period. A profit factor of 0 next to a profit means "no losing trades",
usually a tiny sample.

## Modelling modes

| ini `Model` | Mode | What is simulated |
|---|---|---|
| 4 | Every tick based on real ticks | the broker's stored ticks; minutes that disagree with the M1 bar are replaced by generated ticks |
| 0 | Every tick | ticks **generated** from M1 bars |
| 1 | 1 minute OHLC | four prices per minute, in a fixed sequence an EA can exploit by accident |
| 2 | Open prices only | one `OnTick` per bar; for logic that only acts at bar open |
| 3 | Math calculations | no prices; only OnInit, OnTester, OnDeinit |

- In modes 1 and 2, SL, TP and pending orders fill **exactly** at the requested
  price: no slippage. Never accept a result from them without a real-tick run.
- If the broker has no real ticks, the tester silently falls back to generated
  ones. Check the real-tick percentage in the report.
- Delay: use random (`ExecutionMode=-1`). The official example ini uses `1` and
  calls it random; by the key's own definition that is a 1 ms delay.

## A test plan that holds up

1. Optimise few inputs with wide steps in mode 1 or 2 for speed, on the older part
   of the data.
2. Set Forward to 1/3 or 1/4. MT5 re-tests only the best passes there (top 10%,
   25% after a genetic search, at least 256).
3. Choose from the **back-test** using the plateau check. Choosing the best forward
   pass turns the forward period into training data.
4. Re-run the choice on real ticks with random delay.
5. Report the number of passes tried along with the result. For a significance test
   that accounts for them, see `claude-trading-skills` (backtest-auditor).
6. Run on demo before live.

Repeat old baselines after a terminal update: build 6380 (3 December 2026) fixed
commission, swap, stop-out and the M1 OHLC price sequence in the tester, so
results can differ from older builds.

## Custom criterion

```mql5
double OnTester()
  {
   if(TesterStatistics(STAT_TRADES) < 100)
      return -1.0e6;                                                // too few trades: must rank BELOW every loser
   const double dd = TesterStatistics(STAT_EQUITY_DDREL_PERCENT);   // largest PERCENT drawdown
   return dd > 0.0 ? TesterStatistics(STAT_PROFIT) / dd : 0.0;
  }
```

- Larger is better, so returning 0 for "not enough trades" would rank an untested pass
  above every losing one.
- `STAT_EQUITYDD_PERCENT` is the percentage at the largest *money* drawdown;
  `STAT_EQUITY_DDREL_PERCENT` is the largest percentage. Use the second for risk.
- `STAT_PROFIT_FACTOR` is `DBL_MAX` without a losing trade: guard against it.
- Reject impossible input sets with `INIT_PARAMETERS_INCORRECT`, not `INIT_FAILED`.

## What differs from live

Not executed in the tester: `WebRequest`, sockets, `SendMail`,
`SendNotification`, `Alert`, `MessageBox`. `Print` is skipped during optimisation
outside `OnInit`. `TimeLocal`, `TimeGMT` and `TimeTradeServer` are equal, so session
and daylight-saving logic based on the GMT offset is **not** tested. Terminal
global variables are separate copies.

## Automating runs

Since build 6060 the terminal has an official MCP server with tester tools
(`tester_run_backtest`, `tester_run_optimization`, `tester_get_report`). Prefer it
when the user has enabled it. It also exposes **trading** tools, so connect it to a
demo account and do not call those without explicit permission.

Without MCP, use `terminal64.exe /config:C:\path\test.ini`:

```ini
[Tester]
Expert=MyFolder\MyEA
ExpertParameters=MyEA.set
Symbol=EURUSD
Period=H1
Model=4
ExecutionMode=-1
Optimization=0
FromDate=2023.01.01
ToDate=2026.01.01
Deposit=10000
Currency=USD
Leverage=1:100
Report=reports\MyEA.htm
ReplaceReport=1
ShutdownTerminal=1
```

`Report` is relative to the platform folder and its subfolder must already exist.
Optimising needs a `.set` file with lines such as `Lots=0.1||0.01||0.01||1.0||Y`
(value, start, step, stop, optimise). `ForwardMode`: 0 off, 1 half, 2 third,
3 quarter, 4 custom date. This starts the user's terminal: ask first, and never
close one that is running live EAs.
