# Fixed before any result was seen (2026-12-30)

## Data split
- Train: EURUSD 2022-01 to 2024-12, XAUUSD 2023-01 to 2024-12.
- Validation: EURUSD and XAUUSD 2025.
- Sealed A (seen markets, unseen time): EURUSD and XAUUSD 2026.
- Sealed B (markets never used for any choice): GBPUSD, USDJPY, AUDUSD, USDCAD, GBPJPY, XAGUSD, 2023-01 to 2026-12.
- Sealed data is opened once, for at most 3 frozen cells. One known peek: the EURUSD trade of 2026-12-28 from the example
  pictures is used to check that the detector sees it. It is a detection test, not a performance number.

## Patterns
| ID | Pattern | Zone | Filter |
|---|---|---|---|
| P01 | Shift then order block | OB | MSS |
| P02 | Sweep, shift, order block | OB | MSS, any sweep |
| P03 | Previous-day sweep, shift, order block | OB | MSS, PD sweep |
| P04 | P02 and the leg left a gap | OB | MSS, any sweep, hasFVG |
| P05 | ICT model: sweep, shift, gap | FVG | MSS, any sweep |
| P06 | P02 with inducement above the block | OB | MSS, any sweep, idm |
| P07 | CRT: 4-hour candle 2 closed back inside, shift, order block | OB | MSS, crt equals direction |
| P08 | Second shift | OB | MSS, second |
| P09 | Continuation order block | OB | BOS |
| P10 | Breaker retest | BB | none |
| P11 | Inverted gap retest | IFVG | none |
| P12 | Equal highs/lows, shift through the middle, gap | FVG | MSS, eq |
| P13 | Golden zone gap | GOLD | none |
| P14 | Daily bias, any order block | OB | dbias equals direction |
| P15 | Asia sweep in London hours | OB | MSS, ASIA sweep, London |
| P16 | Sweep and shift at New York open | OB | MSS, any sweep, New York open |
| P17 | Full stack | OB | MSS, any sweep, hasFVG, disc, htf equals direction, London or New York open |
| P18 | 15m zone, 1m sweep and shift | OB | 1m chart only: MSS, any sweep, in15 |
| P19 | Order block in the cheap half | OB | disc |

Grid: every pattern x 3 entries (REJ, MID, EDGE) x 2 stops (ZONE, SWEEP) x 4 targets (1R, 2R, 3R, LIQ) x 2 timeframes (5m, 15m).
P18 runs on 1m only. Extra target OPP for P03, P07 and P15, extra target MM for P12.
Total: 18 x 48 + 24 + 3 x 12 + 12 = 936 cells. This is the number of trials used in every correction.

## Costs
Buy at ask, sell at bid, from the broker's own ticks. Market orders and stops slip half the mean spread of that minute.
A stop jumped by a gap fills at the first price after it. Stop and target in the same minute counts as a stop. No commission
(the archive's plain symbols quote a spread-only feed). Swap is not modelled; the share of trades held past 17:00 is reported.

## Selection on train and validation
A cell is a candidate when, on train: n >= 200, mean net R > 0 on both markets, profit factor >= 1.10, and at least half of
the cells of the same pattern and timeframe have mean net R > 0 (plateau, not a peak). Candidates are ranked by day-clustered t.
On validation the mean net R must stay > 0 pooled. The best 3 at most are frozen.

## Pass or fail on sealed data
Passed only if all hold, on Sealed A and B pooled: mean net R > 0 with a day-clustered bootstrap one-sided 95% bound above 0;
beats the 95th percentile of random entries with the same hours, directions, stop sizes and exits; profit factor >= 1.10;
mean net R > 0 in at least 4 of 6 unseen markets. Deflated Sharpe is computed with all cells tried.
- All hold: "survived". Mean above 0 but a test fails: "unproven". Mean at or below 0: "rejected".

## Reminder
Win rate alone means nothing. With no edge, a target of k R is hit about 1/(1+k) of the time: 50% at 1R, 33% at 2R, 25% at 3R.
Every win rate in the report is shown next to that number.

## Changes
- v1.1 (2026-12-30, before any result was opened): patterns P07 and P12 corrected to match lessons 393 and 379, P18 (421) and
  P19 (383) added, targets OPP and MM added. Trials went from 816 to 936.
