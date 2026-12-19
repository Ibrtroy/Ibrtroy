# Gauntlet run `20261219-205531-1a221c6bbcc2-acct_2000-evolved`

- Spec `1a221c6bbcc2`: family **swing_reversal**, account **acct_2000** (equity $2000, lot 0.01)
- **Verdict: REJECT** (stopped at G5)
- Generated 2026-12-19 20:55 UTC; ledger trials so far: 304

## Gates

| Gate | Result | Key numbers |
|---|---|---|
| G0 | PASS | data_ok=True, no_lookahead=True, baskets=224, sl_distance_usd_move=13.333, recent_m1_atr=1.984, median_spread=0.270 |
| G1 | PASS | n=224, pf=6.942, net=59.849, win=0.991, exp=0.267, max_dd_pct=0.009 |
| G2 | PASS | strategy_net=59.849, random_p95=-60.180, random_median=-164.780, percentile_vs_random=1.000, runs=200 |
| G3 | PASS | pf_spread_x1.5=1.732, pf_spread_x2.5_slip_x3=0.047, net_x1.5=30.651, net_x2.5=-111.635 |
| G4 | PASS | net_delay1=48.418, pf_delay1=3.312 |
| G5 | FAIL | neighbours=15, positive_share=0.933, min_pf=0.575 |
| G6 | not run (fail-closed) | |
| G7 | not run (fail-closed) | |
| G8 | not run (fail-closed) | |
| G9 | not run (fail-closed) | |
| G10 | not run (fail-closed) | |
| G11 | not run (fail-closed) | |
| G12 | not run (fail-closed) | |

## Z1 (in-sample) baskets

N=224, PF=6.942, net=$59.85, win=0.991, max DD=0.009, avg orders/basket=1.71

## Survival score

`(WFA windows + stressed MC paths with PF>=1.15 and DD<=cap) / total`

WFA windows 0/0, MC paths 0/0 -> score **n/a** (MC not reached (failed earlier): score covers WFA windows only)

## Basket blowup scenario

- designed_worst_basket_usd: -40.0
- designed_worst_basket_pct: -0.02
- gap_risk: a gap through the basket stop fills at the open, so loss can exceed the designed SL
- observed_worst_basket_z1: {'pnl': -8.790833484356881, 'mae': -17.310833484356635, 'orders': 3, 'exit': 'time'}
- daily_lock_pct: 0.04
- consecutive_full_stops_to_dd_cap: 10

## Kill switches

- basket stop: close all orders at -2.0% of equity
- daily lock: stop for the day at -4.0% (realised + floating)
- max orders per basket: 3 at a fixed 0.01 lot (no martingale)
- spread freeze: no entries or adds above 0.6 spread
- rollover: no entries 20:45-23:15 UTC, flatten 20:50 UTC
- news: NFP blackout 12:00-14:30 UTC first Friday + volatility-spike block
- account kill: stop the EA if drawdown reaches 20%

No success rate is estimated or implied. Live trading is a human decision only.
