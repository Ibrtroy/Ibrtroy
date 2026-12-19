# Gauntlet run `20261219-214629-c1c82bbcd637-acct_2000-evolved`

- Spec `c1c82bbcd637`: family **orb**, account **acct_2000** (equity $2000, lot 0.01)
- **Verdict: REJECT** (stopped at G6, reason `unstable`)
- Timeframe M15; risk locked by the account: basket SL 2.0%, daily lock 4.0%
- Optimiser and doctor saw Z1 only (2016-2019 minus stress windows). Never seen by them: Z2 2020-2023, Z3 stress windows, Z4 other markets, Z5 synthetic, and Z6 2024-2026 (sealed).
- Generated 2026-12-19 21:46 UTC; ledger trials so far: 905

## Gates

| Gate | Result | Key numbers |
|---|---|---|
| G0 | PASS | data_ok=True, no_lookahead=True, baskets=224, fixed_lot=True, sl_distance_usd_move=40.000, recent_m1_atr=8.931 |
| G1 | PASS | n=224, pf=1.401, net=601.982, win=0.531, exp=2.687, max_dd_pct=0.062 |
| G2 | PASS | strategy_net=601.982, random_p95=257.692, random_median=-103.804, percentile_vs_random=1.000, runs=200 |
| G3 | PASS | pf_spread_x1.5=1.358, pf_spread_x2.5_slip_x3=1.237, net_x1.5=545.368, net_x2.5=107.694 |
| G4 | PASS | net_delay1=597.456, pf_delay1=1.379 |
| G5 | PASS | neighbours=9, positive_share=0.889, min_pf=0.906 |
| G6 | FAIL | windows=7, positive_share=0.429, median_exp=-1.160 |
| G7 | not run (fail-closed) | |
| G8 | not run (fail-closed) | |
| G9 | not run (fail-closed) | |
| G10 | not run (fail-closed) | |
| G11 | not run (fail-closed) | |
| G12 | not run (fail-closed) | |

## Z1 (in-sample) baskets

N=224, PF=1.401, net=$601.98, win=0.531, max DD=0.062, avg orders/basket=1.00

Costs $144.05 = **0.066** of pre-cost profits (limit 0.5). Payoff (avg win / avg loss) 1.236: needs a win rate of **0.447** to break even, has 0.531.

## Promo illusion index (Z1)

How often a short clip of this strategy would look like the robot videos:

- winning hours 0.531, winning days 0.534, winning weeks 0.547
- longest winning streak 8 baskets (+$88.84)
- full period: $601.98 (0.301 of equity), worst basket $-47.19
- **clips and the full period agree**

## Veto scorecard (each filter switched off, both halves of Z1)

| Filter | saved 1st half $ | saved 2nd half $ | blocked baskets | verdict |
|---|---|---|---|---|
| session | 67.4 | 0.0 | 4+0 | inconsistent_curve_fit_risk |
| weekdays | -13.4 | -15.6 | 49+62 | hurts |
| trend_filter | 116.8 | -116.7 | 32+30 | inconsistent_curve_fit_risk |
| atr_regime | 273.2 | 78.9 | 119+109 | earns_its_keep |
| news_guard | 36.5 | 6.8 | 6+2 | earns_its_keep |
| rollover_guard | -24.3 | -102.6 | 0+0 | hurts |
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

WFA windows 3/7, MC paths 0/0 -> score **0.429** (MC not reached (failed earlier): score covers WFA windows only)

## Basket blowup scenario

- designed_worst_basket_usd: -40.0
- designed_worst_basket_pct: -0.02
- gap_risk: a gap through the basket stop fills at the open, so loss can exceed the designed SL
- observed_worst_basket_z1: {'pnl': -45.984576510696115, 'mae': -47.91471804304365, 'orders': 1, 'exit': 'sl'}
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
