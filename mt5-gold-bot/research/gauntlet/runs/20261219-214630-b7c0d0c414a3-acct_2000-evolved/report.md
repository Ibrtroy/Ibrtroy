# Gauntlet run `20261219-214630-b7c0d0c414a3-acct_2000-evolved`

- Spec `b7c0d0c414a3`: family **mean_revert**, account **acct_2000** (equity $2000, lot 0.01)
- **Verdict: REJECT** (stopped at G1, reason `low_return`)
- Timeframe M15; risk locked by the account: basket SL 2.0%, daily lock 4.0%
- Optimiser and doctor saw Z1 only (2016-2019 minus stress windows). Never seen by them: Z2 2020-2023, Z3 stress windows, Z4 other markets, Z5 synthetic, and Z6 2024-2026 (sealed).
- Generated 2026-12-19 21:46 UTC; ledger trials so far: 905

## Gates

| Gate | Result | Key numbers |
|---|---|---|
| G0 | PASS | data_ok=True, no_lookahead=True, baskets=210, fixed_lot=True, sl_distance_usd_move=40.000, recent_m1_atr=8.931 |
| G1 | FAIL | n=210, pf=1.292, net=391.078, win=0.567, exp=1.862, max_dd_pct=0.067 |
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

N=210, PF=1.292, net=$391.08, win=0.567, max DD=0.067, avg orders/basket=1.00

Costs $113.78 = **0.063** of pre-cost profits (limit 0.5). Payoff (avg win / avg loss) 0.988: needs a win rate of **0.503** to break even, has 0.567.

## Promo illusion index (Z1)

How often a short clip of this strategy would look like the robot videos:

- winning hours 0.565, winning days 0.563, winning weeks 0.563
- longest winning streak 8 baskets (+$97.84)
- full period: $391.08 (0.196 of equity), worst basket $-48.32
- **clips and the full period agree**

## Veto scorecard (each filter switched off, both halves of Z1)

| Filter | saved 1st half $ | saved 2nd half $ | blocked baskets | verdict |
|---|---|---|---|---|
| session | 73.2 | 68.3 | 18+17 | earns_its_keep |
| weekdays | 91.8 | 147.1 | 59+75 | earns_its_keep |
| atr_regime | 382.1 | 132.7 | 44+53 | earns_its_keep |
| news_guard | 72.1 | 56.3 | 19+17 | earns_its_keep |
| rollover_guard | -86.7 | 82.7 | 1+2 | inconsistent_curve_fit_risk |
| spread_freeze | 0.0 | 0.0 | 0+0 | no_effect |
| daily_lock | 0.0 | 0.0 | 0+0 | no_effect |

a filter stays only if removing it loses money in BOTH halves of Z1. Guards (news, rollover, spread, daily lock) are safety and stay whatever they cost.

## Funnel (all trials of this round)

Trials: 300

| Died at | n |
|---|---|
| G0 | 76 |
| G1 | 131 |
| G5 | 22 |
| G6 | 25 |
| G7 | 46 |

| Reason | n |
|---|---|
| no_edge | 107 |
| infeasible | 76 |
| regime_decay | 46 |
| unstable | 25 |
| low_return | 24 |
| cliff | 22 |

| Family @ timeframe | trials |
|---|---|
| breakout@M15 | 52 |
| mean_revert@M15 | 46 |
| orb@M15 | 53 |
| session_drift@M1 | 1 |
| session_drift@M15 | 70 |
| session_drift@M60 | 1 |
| swing_reversal@M15 | 41 |
| trend_pullback@M15 | 36 |

## Survival score

`(WFA windows + stressed MC paths with PF>=1.15 and DD<=cap) / total`

WFA windows 0/0, MC paths 0/0 -> score **n/a** (MC not reached (failed earlier): score covers WFA windows only)

## Basket blowup scenario

- designed_worst_basket_usd: -40.0
- designed_worst_basket_pct: -0.02
- gap_risk: a gap through the basket stop fills at the open, so loss can exceed the designed SL
- observed_worst_basket_z1: {'pnl': -48.32488583592658, 'mae': -63.254272525979104, 'orders': 1, 'exit': 'sl'}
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
