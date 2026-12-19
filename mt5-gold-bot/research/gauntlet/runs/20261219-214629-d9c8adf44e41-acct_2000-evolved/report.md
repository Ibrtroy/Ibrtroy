# Gauntlet run `20261219-214629-d9c8adf44e41-acct_2000-evolved`

- Spec `d9c8adf44e41`: family **breakout**, account **acct_2000** (equity $2000, lot 0.01)
- **Verdict: REJECT** (stopped at G7, reason `regime_decay`)
- Timeframe M15; risk locked by the account: basket SL 2.0%, daily lock 4.0%
- Optimiser and doctor saw Z1 only (2016-2019 minus stress windows). Never seen by them: Z2 2020-2023, Z3 stress windows, Z4 other markets, Z5 synthetic, and Z6 2024-2026 (sealed).
- Generated 2026-12-19 21:46 UTC; ledger trials so far: 905

## Gates

| Gate | Result | Key numbers |
|---|---|---|
| G0 | PASS | data_ok=True, no_lookahead=True, baskets=295, fixed_lot=True, sl_distance_usd_move=40.000, recent_m1_atr=8.931 |
| G1 | PASS | n=295, pf=1.447, net=783.967, win=0.512, exp=2.658, max_dd_pct=0.137 |
| G2 | PASS | strategy_net=783.967, random_p95=340.491, random_median=-217.086, percentile_vs_random=1.000, runs=200 |
| G3 | PASS | pf_spread_x1.5=1.409, pf_spread_x2.5_slip_x3=1.080, net_x1.5=722.089, net_x2.5=66.318 |
| G4 | PASS | net_delay1=510.907, pf_delay1=1.279 |
| G5 | PASS | neighbours=8, positive_share=1.000, min_pf=1.314 |
| G6 | PASS | windows=7, positive_share=0.714, median_exp=1.178 |
| G7 | FAIL | pf_z2=1.061, net_z2=126.514, n_z2=249, edge_kept=0.136, dd_z2=0.140 |
| G8 | not run (fail-closed) | |
| G9 | not run (fail-closed) | |
| G10 | not run (fail-closed) | |
| G11 | not run (fail-closed) | |
| G12 | not run (fail-closed) | |

## Z1 (in-sample) baskets

N=295, PF=1.447, net=$783.97, win=0.512, max DD=0.137, avg orders/basket=1.00

Costs $185.23 = **0.070** of pre-cost profits (limit 0.5). Payoff (avg win / avg loss) 1.380: needs a win rate of **0.420** to break even, has 0.512.

## Promo illusion index (Z1)

How often a short clip of this strategy would look like the robot videos:

- winning hours 0.512, winning days 0.500, winning weeks 0.534
- longest winning streak 15 baskets (+$410.68)
- full period: $783.97 (0.392 of equity), worst basket $-50.73
- **clips look worse than the full period**

## Veto scorecard (each filter switched off, both halves of Z1)

| Filter | saved 1st half $ | saved 2nd half $ | blocked baskets | verdict |
|---|---|---|---|---|
| session | 126.4 | -44.0 | 30+11 | inconsistent_curve_fit_risk |
| weekdays | 307.0 | 221.7 | 184+206 | earns_its_keep |
| atr_regime | -47.8 | 437.8 | 137+147 | inconsistent_curve_fit_risk |
| news_guard | 110.7 | 208.5 | 20+14 | earns_its_keep |
| rollover_guard | 16.1 | -35.6 | 0+1 | inconsistent_curve_fit_risk |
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

WFA windows 4/7, MC paths 0/0 -> score **0.571** (MC not reached (failed earlier): score covers WFA windows only)

## Basket blowup scenario

- designed_worst_basket_usd: -40.0
- designed_worst_basket_pct: -0.02
- gap_risk: a gap through the basket stop fills at the open, so loss can exceed the designed SL
- observed_worst_basket_z1: {'pnl': -49.79016111759938, 'mae': -51.31215575758324, 'orders': 1, 'exit': 'sl'}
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
