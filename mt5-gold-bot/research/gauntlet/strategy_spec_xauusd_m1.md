# Strategy Spec: XAUUSD M1 Basket / Swing-Reversal Scalper

Source: spec pasted by the user on 2026-12-19, locked here before any test. Corrections made before
implementation are listed at the end. The machine-readable version is `SEED_SWING_BASKET` in
`gauntlet/spec.py` (hash in each `runs/<id>/spec_lock.json`).

## 1. Market & Execution Scope
- Symbol: XAUUSD, timeframe M1. Optional regime tags (volatility, session).
- Execution model: basket / scaling-in on local swing reversals. **No martingale**: fixed lot per order.
- Parity target: the Python engine is aligned to MT5 Strategy Tester (checked later on a Windows VPS, gate G13).

## 2. Signal & Basket Logic
- Trigger: fractal swing high/low of `swing_n` bars each side, confirmed `swing_n` bars later, with wick
  rejection (`wick` share of the bar range) and RSI exhaustion (`rsi_lo` / `100 - rsi_lo`) on the pivot bar.
- Basket: first order at the next bar's open; adds only if price moves against the last order by
  `step_atr` x ATR(14) and the bar is not blocked (spread, news, rollover).
- Hard cap: `max_basket_orders` = 4 (allowed 1-5).
- Exit: basket TP at `tp_atr` x ATR from the average entry; **mandatory basket stop** at `sl_pct` of equity;
  time stop `time_stop` bars; flatten before rollover; no new entries/adds during news blackout.

## 3. Risk & Kill Switches
- Worst-case basket loss = `sl_pct` (2.0%) of equity, plus gap risk through the stop.
- Daily lock: `daily_dd_pct` (4%) realised + floating, then no trading until the next UTC day.
- Spread freeze: no entries/adds when spread > `max_spread`.
- Account kill switch: stop at 20% drawdown. Correlation check before promotion (portfolio-judge, G14).

## 4. Validation Gates (fail-closed)
Implemented as G0-G12 in `gauntlet/gates.py` (13 gates: the spec's 7 plus random-entry benchmark, execution
delay, stress windows, unseen markets, synthetic markets and the Deflated Sharpe), then EXAM on the sealed
holdout, then G13 MT5 parity and G14 portfolio judge. Thresholds: `THRESH` in `gates.py`.

## 5. Reporting Contract
- Verdict: PASS | CONDITIONAL | REJECT. Never a "win rate" or "success rate" claim.
- Survival / robustness score = (WFA windows + stressed Monte Carlo paths with PF >= 1.15 and DD <= cap) / total,
  always with the exact N.
- Sample size, IS / OOS / WFA metrics, basket blowup scenario, kill switches, top failure modes.

## Corrections applied before implementation (2026-12-19)
1. The pasted spec assumed Windows 11 + local MT5. The user's laptop is in repair and MT5 does not run in this
   Linux cloud session, so research runs in Python here and MT5 Strategy Tester runs later on a Windows VPS.
2. The MT5 MCP servers it suggested (ariadng, Qoyyuum, Cloudmeru) need a running Windows MT5; not usable here.
   FiveSocket (read only) is used for broker parity. Withdrawn on 2026-12-22: the demo feed is generated, not the
   gold market (`runs/fivesocket/feed_check.json`). Parity needs bars from a real broker account.
3. The suggested skills (vectorbt-backtesting-skills, claude-trading-skills) were not verified and were not
   installed.
4. M1 history comes from Dukascopy (BID + ASK per minute, so the spread is real per bar), not from an MCP that
   returns 1,000 bars per call.
5. Grid step and TP are expressed in ATR units instead of fixed points: gold moved from ~1,060$ (2016) to
   ~3,680$ (December 2026, Dukascopy; the 4,000$ first written here came from the demo feed), so fixed points
   would mean a different strategy in each year.
6. News blackout: only NFP (first Friday rule) is computed, plus a volatility-spike proxy. CPI and FOMC need an
   official calendar file; that gap is open and listed in the README.
7. Account $500 feasibility [analysis]: 0.01 lot = 1 oz, so 4 orders = 4$ per 1$ move; a 2% stop is 10$, i.e.
   a 2.5$ adverse move for the full basket, against a recent M1 ATR of several dollars. Gate G0 tests this.
