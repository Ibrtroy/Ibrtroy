# Gauntlet run `20261219-200114-2e6cf1db3d2e-acct_500`

- Spec `2e6cf1db3d2e`: family **swing_reversal**, account **acct_500** (equity $500, lot 0.01)
- **Verdict: REJECT** (stopped at G0)
- Generated 2026-12-19 20:01 UTC; ledger trials so far: 3

## Gates

| Gate | Result | Key numbers |
|---|---|---|
| G0 | FAIL | data_ok=True, no_lookahead=True, baskets=571, sl_distance_usd_move=2.500, recent_m1_atr=1.984, median_spread=0.270 |
| G1 | not run (fail-closed) | |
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

N=571, PF=0.273, net=$-500.15, win=0.529, max DD=1.000, avg orders/basket=1.85

## Survival score

`(WFA windows + stressed MC paths with PF>=1.15 and DD<=cap) / total`

WFA windows 0/0, MC paths 0/0 -> score **n/a** (MC not reached (failed earlier): score covers WFA windows only)

## Basket blowup scenario

- designed_worst_basket_usd: -10.0
- designed_worst_basket_pct: -0.02
- gap_risk: a gap through the basket stop fills at the open, so loss can exceed the designed SL
- observed_worst_basket_z1: {'pnl': -8.751290532941312, 'mae': -12.22891171651645, 'orders': 4, 'exit': 'sl'}
- daily_lock_pct: 0.04
- consecutive_full_stops_to_dd_cap: 10

## Kill switches

- basket stop: close all orders at -2.0% of equity
- daily lock: stop for the day at -4.0% (realised + floating)
- max orders per basket: 4 at a fixed 0.01 lot (no martingale)
- spread freeze: no entries or adds above 0.6 spread
- rollover: no entries 20:45-23:15 UTC, flatten 20:50 UTC
- news: NFP blackout 12:00-14:30 UTC first Friday + volatility-spike block
- account kill: stop the EA if drawdown reaches 20%

No success rate is estimated or implied. Live trading is a human decision only.
