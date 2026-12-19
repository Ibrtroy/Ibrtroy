# Gauntlet run `20261219-213913-a332bb754333-acct_2000`

- Spec `a332bb754333`: family **swing_reversal**, account **acct_2000** (equity $2000, lot 0.01)
- **Verdict: REJECT** (stopped at G1, reason `cost_dominated`)
- Timeframe M1; risk locked by the account: basket SL 2.0%, daily lock 4.0%
- Optimiser and doctor saw Z1 only (2016-2019 minus stress windows). Never seen by them: Z2 2020-2023, Z3 stress windows, Z4 other markets, Z5 synthetic, and Z6 2024-2026 (sealed).
- Generated 2026-12-19 21:39 UTC; ledger trials so far: 305

## Gates

| Gate | Result | Key numbers |
|---|---|---|
| G0 | PASS | data_ok=True, no_lookahead=True, baskets=2429, fixed_lot=True, sl_distance_usd_move=10.000, recent_m1_atr=1.984 |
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

Costs $1975.93 = **0.678** of pre-cost profits (limit 0.5). Payoff (avg win / avg loss) 0.066: needs a win rate of **0.938** to break even, has 0.865.

## Promo illusion index (Z1)

How often a short clip of this strategy would look like the robot videos:

- winning hours 0.860, winning days 0.721, winning weeks 0.404
- longest winning streak 52 baskets (+$41.67)
- full period: $-1884.67 (-0.942 of equity), worst basket $-40.28
- **looks like a winner in clips, loses overall**

## Veto scorecard (each filter switched off, both halves of Z1)

| Filter | saved 1st half $ | saved 2nd half $ | blocked baskets | verdict |
|---|---|---|---|---|
| session | 646.7 | 740.9 | 804+828 | earns_its_keep |
| news_guard | 271.9 | 353.7 | 328+277 | earns_its_keep |
| rollover_guard | -37.5 | -1.2 | 1+0 | hurts |
| spread_freeze | 0.0 | 0.0 | 0+0 | no_effect |
| daily_lock | -1.4 | -0.7 | 1+0 | hurts |

a filter stays only if removing it loses money in BOTH halves of Z1. Guards (news, rollover, spread, daily lock) are safety and stay whatever they cost.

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
