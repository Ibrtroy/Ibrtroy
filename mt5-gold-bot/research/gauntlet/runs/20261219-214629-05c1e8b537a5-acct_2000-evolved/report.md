# Gauntlet run `20261219-214629-05c1e8b537a5-acct_2000-evolved`

- Spec `05c1e8b537a5`: family **trend_pullback**, account **acct_2000** (equity $2000, lot 0.01)
- **Verdict: REJECT** (stopped at G7, reason `regime_decay`)
- Timeframe M15; risk locked by the account: basket SL 2.0%, daily lock 4.0%
- Optimiser and doctor saw Z1 only (2016-2019 minus stress windows). Never seen by them: Z2 2020-2023, Z3 stress windows, Z4 other markets, Z5 synthetic, and Z6 2024-2026 (sealed).
- Generated 2026-12-19 21:46 UTC; ledger trials so far: 905

## Gates

| Gate | Result | Key numbers |
|---|---|---|
| G0 | PASS | data_ok=True, no_lookahead=True, baskets=371, fixed_lot=True, sl_distance_usd_move=40.000, recent_m1_atr=8.931 |
| G1 | PASS | n=371, pf=1.252, net=515.069, win=0.501, exp=1.388, max_dd_pct=0.117 |
| G2 | PASS | strategy_net=515.069, random_p95=377.985, random_median=-217.093, percentile_vs_random=0.970, runs=200 |
| G3 | PASS | pf_spread_x1.5=1.193, pf_spread_x2.5_slip_x3=0.790, net_x1.5=392.153, net_x2.5=-187.621 |
| G4 | PASS | net_delay1=624.779, pf_delay1=1.308 |
| G5 | PASS | neighbours=9, positive_share=1.000, min_pf=1.040 |
| G6 | PASS | windows=7, positive_share=0.714, median_exp=0.364 |
| G7 | FAIL | pf_z2=1.054, net_z2=119.068, n_z2=324, edge_kept=0.213, dd_z2=0.135 |
| G8 | not run (fail-closed) | |
| G9 | not run (fail-closed) | |
| G10 | not run (fail-closed) | |
| G11 | not run (fail-closed) | |
| G12 | not run (fail-closed) | |

## Z1 (in-sample) baskets

N=371, PF=1.252, net=$515.07, win=0.501, max DD=0.117, avg orders/basket=1.00

Costs $251.65 = **0.093** of pre-cost profits (limit 0.5). Payoff (avg win / avg loss) 1.246: needs a win rate of **0.445** to break even, has 0.501.

## Promo illusion index (Z1)

How often a short clip of this strategy would look like the robot videos:

- winning hours 0.501, winning days 0.500, winning weeks 0.479
- longest winning streak 10 baskets (+$129.98)
- full period: $515.07 (0.258 of equity), worst basket $-47.66
- **clips look worse than the full period**

## Veto scorecard (each filter switched off, both halves of Z1)

| Filter | saved 1st half $ | saved 2nd half $ | blocked baskets | verdict |
|---|---|---|---|---|
| session | 201.0 | 60.6 | 55+39 | earns_its_keep |
| weekdays | 455.9 | 68.9 | 282+289 | earns_its_keep |
| atr_regime | 262.8 | -36.8 | 169+182 | inconsistent_curve_fit_risk |
| news_guard | -12.6 | 5.1 | 6+6 | inconsistent_curve_fit_risk |
| rollover_guard | 71.2 | 250.4 | 9+7 | earns_its_keep |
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
- observed_worst_basket_z1: {'pnl': -47.66213576755308, 'mae': -48.553875944562606, 'orders': 1, 'exit': 'sl'}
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
