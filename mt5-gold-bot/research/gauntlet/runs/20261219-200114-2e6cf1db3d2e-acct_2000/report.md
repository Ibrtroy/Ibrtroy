# Gauntlet run `20261219-200114-2e6cf1db3d2e-acct_2000`

- Spec `2e6cf1db3d2e`: family **swing_reversal**, account **acct_2000** (equity $2000, lot 0.01)
- **Verdict: REJECT** (stopped at G1)
- Generated 2026-12-19 20:01 UTC; ledger trials so far: 4

## Gates

| Gate | Result | Key numbers |
|---|---|---|
| G0 | PASS | data_ok=True, no_lookahead=True, baskets=2429, sl_distance_usd_move=10.000, recent_m1_atr=1.984, median_spread=0.270 |
| G1 | FAIL | n=2429, pf=0.422, net=-1884.670, win=0.865, exp=-0.776, max_dd_pct=0.945 |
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

N=2429, PF=0.422, net=$-1884.67, win=0.865, max DD=0.945, avg orders/basket=2.24

## Survival score

`(WFA windows + stressed MC paths with PF>=1.15 and DD<=cap) / total`

WFA windows 0/0, MC paths 0/0 -> score **n/a** (MC not reached (failed earlier): score covers WFA windows only)

## Basket blowup scenario

- designed_worst_basket_usd: -40.0
- designed_worst_basket_pct: -0.02
- gap_risk: a gap through the basket stop fills at the open, so loss can exceed the designed SL
- observed_worst_basket_z1: {'pnl': -29.25243563210006, 'mae': -57.86732851448892, 'orders': 3, 'exit': 'sl'}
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
