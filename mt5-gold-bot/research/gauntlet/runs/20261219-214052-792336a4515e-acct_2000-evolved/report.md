# Gauntlet run `20261219-214052-792336a4515e-acct_2000-evolved`

- Spec `792336a4515e`: family **swing_reversal**, account **acct_2000** (equity $2000, lot 0.01)
- **Verdict: REJECT** (stopped at G1, reason `no_edge`)
- Timeframe M15; risk locked by the account: basket SL 2.0%, daily lock 4.0%
- Optimiser and doctor saw Z1 only (2016-2019 minus stress windows). Never seen by them: Z2 2020-2023, Z3 stress windows, Z4 other markets, Z5 synthetic, and Z6 2024-2026 (sealed).
- Generated 2026-12-19 21:40 UTC; ledger trials so far: 605

## Gates

| Gate | Result | Key numbers |
|---|---|---|
| G0 | PASS | data_ok=True, no_lookahead=True, baskets=213, fixed_lot=True, sl_distance_usd_move=40.000, recent_m1_atr=8.931 |
| G1 | FAIL | n=213, pf=0.940, net=-14.584, win=0.643, exp=-0.068, max_dd_pct=0.026 |
| G2 | not run (fail-closed) | |
| G3 | not run (fail-closed) | |
| G4 | not run (fail-closed) | |
| G5 | not run (fail-closed) | |
| G6 | not run (fail-closed) | |
| G7 | not run (fail-closed) | |
| G8 | not run (fail-closed) | |
| G9 | not run (fail-closed) | |
| G10 | not run (fail-closed) | |
| G11 | not run (fail-closed) | |
| G12 | not run (fail-closed) | |

## Z1 (in-sample) baskets

N=213, PF=0.940, net=$-14.58, win=0.643, max DD=0.026, avg orders/basket=1.00

Costs $91.34 = **0.323** of pre-cost profits (limit 0.5). Payoff (avg win / avg loss) 0.521: needs a win rate of **0.657** to break even, has 0.643.

## Promo illusion index (Z1)

How often a short clip of this strategy would look like the robot videos:

- winning hours 0.643, winning days 0.629, winning weeks 0.593
- longest winning streak 11 baskets (+$11.77)
- full period: $-14.58 (-0.007 of equity), worst basket $-10.96
- **looks like a winner in clips, loses overall**

## Veto scorecard (each filter switched off, both halves of Z1)

| Filter | saved 1st half $ | saved 2nd half $ | blocked baskets | verdict |
|---|---|---|---|---|
| session | 15.6 | 6.4 | 33+24 | earns_its_keep |
| weekdays | 19.0 | 42.5 | 35+35 | earns_its_keep |
| atr_regime | -6.5 | 15.7 | 28+25 | inconsistent_curve_fit_risk |
| news_guard | 0.0 | -0.7 | 0+2 | no_effect |
| rollover_guard | -17.3 | -10.5 | 0+0 | hurts |
| spread_freeze | 0.0 | 0.0 | 0+0 | no_effect |
| daily_lock | 0.0 | 0.0 | 0+0 | no_effect |

a filter stays only if removing it loses money in BOTH halves of Z1. Guards (news, rollover, spread, daily lock) are safety and stay whatever they cost.

## Funnel (all trials of this round)

Trials: 300

| Died at | n |
|---|---|
| G0 | 74 |
| G1 | 226 |

| Reason | n |
|---|---|
| no_edge | 146 |
| cost_dominated | 75 |
| infeasible | 74 |
| low_return | 5 |

| Family @ timeframe | trials |
|---|---|
| breakout@M1 | 22 |
| breakout@M15 | 37 |
| breakout@M60 | 1 |
| mean_revert@M1 | 49 |
| mean_revert@M15 | 10 |
| mean_revert@M60 | 1 |
| orb@M1 | 26 |
| orb@M15 | 33 |
| orb@M60 | 1 |
| swing_reversal@M1 | 1 |
| swing_reversal@M15 | 58 |
| swing_reversal@M60 | 1 |
| trend_pullback@M1 | 13 |
| trend_pullback@M15 | 46 |
| trend_pullback@M60 | 1 |

## Survival score

`(WFA windows + stressed MC paths with PF>=1.15 and DD<=cap) / total`

WFA windows 0/0, MC paths 0/0 -> score **n/a** (MC not reached (failed earlier): score covers WFA windows only)

## Basket blowup scenario

- designed_worst_basket_usd: -40.0
- designed_worst_basket_pct: -0.02
- gap_risk: a gap through the basket stop fills at the open, so loss can exceed the designed SL
- observed_worst_basket_z1: {'pnl': -10.951000000000022, 'mae': -18.524000000000115, 'orders': 1, 'exit': 'time'}
- daily_lock_pct: 0.04
- consecutive_full_stops_to_dd_cap: 10

## Kill switches

- basket stop: close all orders at -2.0% of equity
- daily lock: stop for the day at -4.0% (realised + floating)
- max orders per basket: 1 at a fixed 0.01 lot (no martingale)
- spread freeze: no entries or adds above 0.6 spread
- rollover: no entries 20:45-23:15 UTC, flatten 20:50 UTC
- news: NFP blackout 12:00-14:30 UTC first Friday + volatility-spike block
- account kill: stop the EA if drawdown reaches 20%

No success rate is estimated or implied. Live trading is a human decision only.
