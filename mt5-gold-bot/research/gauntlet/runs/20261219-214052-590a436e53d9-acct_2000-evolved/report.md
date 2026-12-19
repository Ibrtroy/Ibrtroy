# Gauntlet run `20261219-214052-590a436e53d9-acct_2000-evolved`

- Spec `590a436e53d9`: family **orb**, account **acct_2000** (equity $2000, lot 0.01)
- **Verdict: REJECT** (stopped at G1, reason `low_return`)
- Timeframe M15; risk locked by the account: basket SL 2.0%, daily lock 4.0%
- Optimiser and doctor saw Z1 only (2016-2019 minus stress windows). Never seen by them: Z2 2020-2023, Z3 stress windows, Z4 other markets, Z5 synthetic, and Z6 2024-2026 (sealed).
- Generated 2026-12-19 21:40 UTC; ledger trials so far: 605

## Gates

| Gate | Result | Key numbers |
|---|---|---|
| G0 | PASS | data_ok=True, no_lookahead=True, baskets=221, fixed_lot=True, sl_distance_usd_move=40.000, recent_m1_atr=8.931 |
| G1 | FAIL | n=221, pf=1.189, net=40.470, win=0.670, exp=0.183, max_dd_pct=0.021 |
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

N=221, PF=1.189, net=$40.47, win=0.670, max DD=0.021, avg orders/basket=1.00

Costs $79.95 = **0.259** of pre-cost profits (limit 0.5). Payoff (avg win / avg loss) 0.587: needs a win rate of **0.630** to break even, has 0.670.

## Promo illusion index (Z1)

How often a short clip of this strategy would look like the robot videos:

- winning hours 0.670, winning days 0.670, winning weeks 0.650
- longest winning streak 10 baskets (+$13.37)
- full period: $40.47 (0.020 of equity), worst basket $-12.97
- **clips and the full period agree**

## Veto scorecard (each filter switched off, both halves of Z1)

| Filter | saved 1st half $ | saved 2nd half $ | blocked baskets | verdict |
|---|---|---|---|---|
| session | 0.0 | 0.0 | 0+0 | no_effect |
| weekdays | 67.0 | 41.2 | 74+97 | earns_its_keep |
| atr_regime | 18.4 | 64.1 | 208+174 | earns_its_keep |
| news_guard | 7.7 | -3.8 | 6+2 | inconsistent_curve_fit_risk |
| rollover_guard | 0.0 | 0.0 | 0+0 | no_effect |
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
- observed_worst_basket_z1: {'pnl': -12.96699999999987, 'mae': -14.277000000000044, 'orders': 1, 'exit': 'time'}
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
