# Fixed before any result was seen (2026-12-30)

## Data split (gold only, Exness Standard ticks, symbol XAUUSDm)
- Train: 2022-01 to 2024-12. Every choice is made here.
- Validation: 2025.
- Round chunks, each one opened once and only by its own round: round 1 gets 2017 and 2018, round 2 gets 2019 and 2020, round 3 gets 2021.
- Final gate: 2026. Opened once in the whole project, for one finalist that survived its round chunk.
- A round that freezes nothing opens nothing, and the next round takes the first chunk that is still closed.

## Rounds
The owner asked to keep searching over thousands of patterns and to alternate shown and hidden data, so that luck is ruled out.
- Round 1: the taught patterns below, 936 cells.
- Round 2: wide search. Every combination of up to 3 context filters on every zone kind, with all entries, stops and targets
  (thousands of cells). Shown and hidden blocks alternate: 2022 to 2025 is cut into 16 blocks of 3 months, the best cell is picked on 8 blocks and
  scored on the other 8, over all 12,870 splits (CSCV). The probability of backtest overfitting (PBO) must be below 0.20, else the round is void.
- Round 3: only if round 2 gives nothing: ideas outside the lessons, written here before they are run.
- All trials of all rounds are added up for the Deflated Sharpe. Three rounds share the 5% error, so each round is judged at 98.3%.
- The search ends when a finalist passes the final gate or when round 3 ends. "No pattern survived" is a valid result.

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

## Round 2 search space and rule (written before any result)
- Zone kinds: OB, FVG, GOLD, BB, IFVG. Timeframes 5m and 15m. Entries REJ, MID, EDGE. Stops ZONE, SWEEP. Targets 1R, 2R, 3R, LIQ.
- Filters, at most one from each family and at most 3 in total: break (MSS, BOS); sweep (any, previous day, Asia, 4-hour, swing, equal lows/highs);
  gap in the leg; inducement; second shift; double level (`eq`); half of the range (cheap, expensive); 1-hour direction (with, against);
  daily bias with; CRT with; hour in New York (20-01, 02-04, 08-10, 13-15).
- That is 1,338 filter sets x 240 = 321,120 cells. Cells under 200 trades in 2022 to 2025 are not scored, but the full count is used in the corrections.
- Pick inside a split: on the 8 shown blocks n >= 100, mean net R > 0, profit factor >= 1.10, at least half of the 24 sibling cells (same filters,
  kind and timeframe) positive; then the highest win rate. The pick is scored by mean net R on the 8 hidden blocks.
- PBO is the share of splits where the pick lands at or below the median cell of the hidden blocks. A split with no pick counts as a failure.
  The round is void unless PBO < 0.20 and the pick makes money on the hidden blocks in at least 80% of the splits.
- If the round stands: the round 1 selection rule on all of 2022 to 2025 (positive in at least 3 of 4 years), at most 3 cells, each with a different filter set or kind.
- Hidden chunks are used in the order 2017-2018, 2019-2020, 2021. Each round that froze something opens the first chunk that is still closed.

## Round 3 search space and rule (written after rounds 1 and 2 failed, before round 3 was run)
What the first two rounds showed: the taught signals have no edge even before costs, and tight stops make the spread 7% to 14% of the risk. So round 3 uses
ideas from outside the lessons, keeps the lesson signals only as events, and sizes stops by volatility. Same data, costs, one-open-trade rule, 2-hour limit and Friday close.
- U = 14-period ATR of closed 1-hour bars. Entry at the open of the minute after the signal bar closes. Signals on closed 5m and 15m bars.
- 24 exits: stop 0.75U or 1.5U; target 0.5R, 1R, 2R or none; time limit 30, 60 or 120 minutes.
- Events, each traded both ways (follow and fade): 30-minute move >= 1U; 2-hour move >= 1.5U; close outside 2 deviations of 20 closes; first close outside the
  opening range of London (08:00-08:30 London, until 10:00), COMEX (08:20-08:50 New York, until 11:00) and NYSE (09:30-10:00, until 11:30); first close outside the Asia
  range (until 11:00) and outside yesterday's range; first wick outside with a close back inside, for both; close across a $10 and a $50 level not crossed in the last 2 hours;
  first bar after 08:30 and after 10:00 New York that moved >= 0.5U; first close out of a quiet range (last 12 bars at most half the median of the last 240 such ranges);
  bar of 2.5 ATR closing in its outer quarter; the lesson rejection signals on OB, FVG, BB and IFVG; swing sweep. That is 21 events x 2 sides x 2 timeframes = 84.
- Clock events: long and short at each full New York hour, on 15m only: 48. Total 132.
- Filters, at most one per family and at most 2: volatility (U above 1.2 or below 0.8 of its 480-hour median); 4-hour trend (last closed close against its 20-bar EMA) with or
  against the trade; daily trend (yesterday's close against the mean of 20 daily closes) with or against; price against the day's open with or against; time of day
  (18-02, 02-08, 08-12, 12-17 New York). 69 filter sets. Cells: 132 x 69 x 24 = 218,592.
- Pick inside a split: n >= 100, mean net R > 0, profit factor >= 1.10, half of the 24 sibling cells positive, then the highest t of the mean. (Round 2 picked by win rate;
  t is used here because it asks for reliability.) Same void rule: PBO < 0.20 and the pick makes money on the hidden blocks in at least 80% of the splits.
- Freeze: the same conditions on all of 2022 to 2025, n >= 200, positive in at least 3 of 4 years. Among cells with a t of at least 90% of the best one, the highest win rate
  is taken first (owner's preference). At most 3 cells, each from a different event.

## Round 4: the owner's nine rules (written after round 3, before round 4 was run)
The search was over after round 3. On 2026-12-30 the owner reopened it with nine rules and asked for whole hidden years to be opened once, at the end.
No price of 2017 to 2021 or 2026 had been tested before that decision. Rounds 1 to 3 stay as they are.

1. Stop at least 10 times the spread: at the fill, |fill - stop| >= 10 x (ask - bid) of that tick, else no trade.
2. Entry only after the signal bar has closed: lesson entry REJ only. MID and EDGE are left out, they fill inside a bar.
3. New York open alone: every cell is scored for signals of 08:00 to 10:59 New York (`hour` 8 to 10, as in P16), for the other hours, and for all hours.
4. No big news: scheduled releases of the US jobs report (NFP), the US CPI and the Fed rate decision, from official calendars (`stages/02_data/output/news.csv`).
   No entry from 2 hours before to 2 hours after a release. A trade lasts 2 hours at most, so none is open at a release. Unscheduled Fed moves could not be known and are not removed.
5. Busy and calm days apart: a day (from 17:00 New York) is busy when the mean range of the 5 trading days before it is above the median range of the 60 days before it
   (at least 20 days needed, else the day has no type). Known before the day starts. Every cell is scored for busy days, calm days and all days.
6. Real spread and slippage in every trade, from the raw ticks. Market entry: first tick at least 1 second after the bar closed (none within 5 minutes: no trade), buy at its ask,
   sell at its bid. Stop: longs watch the bid, shorts the ask; the fill is the worse of the tick that reached the stop and the first tick 1 second later. Target: filled at its own price
   when the closing side reaches it. Time exit: first tick at or after 2 hours. Friday 16:45 New York: last tick before it, and no entry after it. The 1 second is an assumption,
   the real delay of the owner's account is not known.
7. Random entry with the same stop and hours: 200 copies of each trade at a random minute of the same month, same New York hour, same day type, outside news, with the same side,
   stop size, target size and rules 1 and 6.
8. Whole years hidden: 2017, 2018, 2019, 2020, 2021 and 2026. Opened once, together, at the end, only for the frozen cells.
9. Every try is counted, and the best result is compared with the best of 200 searches on the random copies (the same cells and the same kept trades, so the same number of tries).

- Seen data: 2022 to 2025. Signals, stops and targets of the lessons as in the SPEC. One open trade at a time per cell.
- Lesson cells: 312 (19 patterns, entry REJ, the timeframes, 2 stops and targets of round 1) x 3 sessions x 3 day types = 2,808.
- Two named leads from round 3, chosen by round 3's own freeze rule on 2022 to 2025: `X50 follow 5m OPEN_WITH+T08, stop 1.5U, target 0.5R, 120 minutes` and
  `NY1000 follow 5m H4_WITH+D_WITH, stop 1.5U, no target, 120 minutes`. Their busy and calm days are shown but not chosen from.
- Tries: 540,648 + 2,808 + 2 = 543,458, and 543,769 with the q5 lab.
- A cell can be frozen when, on 2022 to 2025 under the nine rules: n >= 100, mean net R > 0, profit factor >= 1.10, positive in at least 3 of 4 years, and mean above the
  95th percentile of its random copies. Lessons: among the cells with a day-clustered t of at least 90% of the best one, the highest win rate is taken (owner's preference), then
  once more from another pattern; at most 2. Leads: each one that meets the conditions. So at most 4 cells. If none meets them, nothing is opened and that is the result.
- Hidden years, all six together: "survived" when the one-sided day-clustered bootstrap bound at 98.75% (5% shared by 4 cells) is above 0, the mean is above the 95th percentile of the
  random copies, the profit factor is at least 1.10 and at least 4 of the 6 years are positive. Mean above 0 but a test fails: "unproven". Else "rejected".
- After that nothing hidden is left. Only prices from 2026-12-30 on can test anything again.

## Round 5: the pictured pattern without the 2 hour limit (written after round 4, before round 5 was run)

The owner asked for one test: the default pattern of the indicator, left open until its target. One cell, so nothing is searched and nothing is chosen.

- Cell: Breaker (P10), 5 minutes, REJ entry, SWEEP stop, 2R target. Every signal of 2017-01 to 2026-12, found in one run over all ten years.
- Entry rules, fills, spread and slippage as in round 4 (stop at least 10 times the spread, closed candle, no entry within 2 hours of big news, no entry after Friday 16:45 New York, one open trade at a time).
- Exit: target or stop, nothing else. No 2 hour limit and no Friday close, so a trade can stay open over nights, weekends and news. A price gap over the stop fills at the first price after it.
- A trade that is still open at the last tick of the data is left out and counted.
- Overnight fee: the main result is without it, because the broker lists gold as swap-free under conditions. Next to it stands the result with the fee the broker showed on 2026-12-30 for accounts that pay it:
  1,888.8 points of 0.001 $ for a buy, 0 for a sell, at 17:00 New York on Monday to Friday, three times on Wednesday. It is charged as the same share of the entry price in every year. Fees of earlier years are not known.
- Random entry: 200 copies of each trade as in round 4, same stop and target distance, same exit.
- Two blocks. A: 2022 to 2025, where this pattern became the default. B: 2017 to 2021 and 2026, opened in round 4 for other cells, where this pattern was never measured.
- It passes on old prices only if all of this holds without the fee: mean above 0 in block A and in block B; over all ten years a 95% lower bound (whole days resampled) above 0, a mean above the 95th percentile
  of the random copies, profit factor of at least 1.10 and at least 7 of 10 years positive. Anything else with a mean above 0 is unproven, a mean of 0 or less is rejected.
- Even a pass stays unproven until it is repeated on prices after 2026-12-30, because no hidden year is left.
- Reported next to it, no rule: the same signals with the 2 hour limit, New York open and the rest, busy and calm days, buys and sells, how long trades last, the longest losing run, dollars for 0.01 lot.
- Tries: 543,458 + 1 = 543,459 (543,770 with q5).

## Forward record: new prices only (written 2026-12-30, before any of these prices existed in the lab)

No hidden year is left, so patterns are now judged on prices that did not exist when the rules were fixed. Nothing here is traded, it is a paper record.

- Start: signals from 2026-12-30 00:00 UTC. The last price ever seen before was 2026-12-29 23:59 UTC. Detection always starts at 2026-07-01, so every run finds the same signals.
- Only finished calendar months are read, from the broker's tick archive, once a month.
- Three cells, all fixed now, with the entry rules, fills, spread, slippage and news windows of round 4:

| Cell | What | Trades a week in the past | Stopped as rejected if mean is 0 or less at | Judged once at |
|---|---|---|---|---|
| D | the indicator default: Breaker 5m, SWEEP stop, 2R, 2 hour limit | 4.1 | 100 trades | 250 trades |
| O | the same, open until target or stop | 2.5 | 300 trades | 800 trades |
| X | X50 of round 4 (close through a 50 $ level), 2 hour limit | 1.0 | 50 trades | 125 trades |

- The numbers of trades give an 80% chance to notice a true edge of 0.15 R with the spread of results seen so far and three cells at 5% together. A smaller edge would be missed. Expected time: about 14 months for D, 6 years for O, 2.4 years for X.
- Survived on new prices: at its judging number a cell has a 98.33% lower bound (1 - 0.05 / 3, whole days resampled) above 0, a mean above the 95th percentile of 200 random copies and a profit factor of at least 1.10.
  A mean above 0 without that is unproven, a mean of 0 or less is rejected. Before its number a cell is only "recording", whatever its result looks like.
- Judged and stopped cells keep their verdict. No cell, target, filter or number is changed during the record. A new idea is a new cell with its own start date and counts as one more try.
- The log only grows. A run that finds a different value for a trade already in the log stops with an error.
- A trade that is still open, and every signal after it, waits for the next month.

## Costs
Buy at ask, sell at bid, from the broker's own ticks. Market orders and stops slip half the mean spread of that minute.
A stop jumped by a gap fills at the first price after it. Stop and target in the same minute counts as a stop. No commission
(a Standard account is charged through the spread). Swap is not modelled; the share of trades held past 17:00 is reported. A trade ends at most 2 hours after entry.

## Selection on train and validation
A cell is a candidate when, on train: n >= 200, mean net R > 0 overall and in at least 2 of the 3 years, profit factor >= 1.10, and
at least half of the cells of the same pattern and timeframe have mean net R > 0 (plateau, not a peak).
The owner's preference ranks the candidates: highest win rate after costs. Win rates within 2 points of each other count as equal, then
the smaller median adverse excursion (`mae_R`) wins. On validation the mean net R must stay > 0. The best 3 at most are frozen for the round chunk.
If no cell is a candidate, that is the result, and nothing is opened.

## Pass or fail on a hidden chunk
Passed only if all hold on the round's chunk: mean net R > 0 with a day-clustered bootstrap one-sided 98.3% bound above 0; beats the 95th percentile of
random entries with the same hours, directions, stop sizes and exits; profit factor >= 1.10. The finalist must then pass the same tests on 2026, at 95%.
Deflated Sharpe is computed with all cells tried so far.
- All hold: "survived". Mean above 0 but a test fails: "unproven". Mean at or below 0: "rejected".

## Extra checks (they change no selection rule and no pass rule)
1. Second engine: `nautilus_trader` 1.231.0 replays the same signals on the raw ticks of two train months, 2023-03 (heavy news) and 2024-04, picked before
   any result. Entry, stop, target, exit and R are compared trade by trade. Every difference is explained or fixed before the train table is opened.
2. `arch` 9.0.0: Hansen's SPA (Reality Check) and StepM on the daily net R of all 936 train cells against zero (loss = minus return). Reported next to the
   selection, whatever they say.
3. Cut-data test: the engine runs on data cut at random bars, and every signal before the cut must be identical.
4. The package `smartmoneyconcepts` is not used as a reference (it reads future bars, seen in its source, version 0.0.27).

## What this lab cannot claim
The owner reports that another lab of theirs (q5) already tested the same ChartArabi lessons on XAUUSDm and 35 more markets up to 2026-12-29: 20 readings of the
patterns and 291 variations, and none passed. That report was not checked here. So 2017 to 2021 and 2026 are unseen by this lab's choices, but they are not
new to the idea. Only prices from 2026-12-30 on are truly new. Deflated Sharpe is therefore given twice: with 936 trials and with 1,247 (936 + 20 + 291).

## Reminder
Win rate alone means nothing. With no edge, a target of k R is hit about 1/(1+k) of the time: 50% at 1R, 33% at 2R, 25% at 3R.
Every win rate in the report is shown next to that number.

## Changes
- v1.1 (2026-12-30, before any result was opened): patterns P07 and P12 corrected to match lessons 393 and 379, P18 (421) and
  P19 (383) added, targets OPP and MM added. Trials went from 816 to 936.
- v1.2 (2026-12-30, before any result was opened, owner's decision): gold only on a Standard account; other markets removed; the unseen
  part is now time (2026 and 2017 to 2021) instead of other markets; ranking by win rate after costs, then by smallest adverse move.
  What this gives up: the test can no longer show that the pattern works outside gold.
- v1.3 (2026-12-30, before any result was opened, owner's answers): trades last 2 hours at most; all hours of the day; quality before number of trades;
  results also shown in dollars for 0.01 lot (1 ounce); up to three rounds, each with its own hidden chunk, and 2026 as the one final gate.
- v1.4 (2026-12-30, before any result was opened): extra checks and the q5 disclosure added. No selection or pass rule changed.
- v1.5 (2026-12-30, before any result was opened): round 2 filters, pick rule and cell count written out; a second condition added to PBO (the pick must also make
  money on the hidden blocks in 80% of the splits), which only makes the test harder; the order of the hidden chunks written out.
- Round 1 result (2026-12-30): 936 cells on 2022 to 2024, 77 with a mean above 0, no candidate. SPA p = 1.00, StepM finds no cell better than zero. Nothing frozen, nothing opened.
- Round 2 result (2026-12-30): 321,120 cells, 27,936 with 200 trades. PBO 0.13, but the pick made money on the hidden blocks in only 34% of the splits (needed 80%). Void, nothing opened.
- Bug fixed after rounds 1 and 2 and before any hidden data: `random_means` mixed the side of one trade with the hour of another. It is only used when a hidden chunk is judged, so no result changed.
- v1.6 (2026-12-30): round 3 space and rule written before it was run.
- Round 3 result (2026-12-30): 218,592 cells, 91,971 with 200 trades. PBO 0.14, but the pick made money on the hidden blocks in only 51% of the splits (needed 80%). Void, nothing opened.
  Extra look, not a rule: the same search with coin-flip sides, 5 runs, gave a best t of 2.39 to 3.14. The best real cell has 3.27.
- End of the search as written above: no pattern survived. 2017 to 2021 and 2026 were never opened.
- Independent review (2026-12-30), after the end of the search. No rule or result changed. `evaluate.judge` could not start because of a wrong argument; fixed with a test, it had never run.
  Extra look `power_check.py`: with 10% of the losses of one lesson pattern turned into wins round 1 finds 16 candidates, the round 2 gate notices only 30%.
  Round 2 and 3 cells that met every per-cell rule although the round was void: 136 and 473.
- v1.7 (2026-12-30): round 4 with the owner's nine rules written before it was run. The hidden years are opened together, once, for at most 4 frozen cells.
- Round 4 on 2022 to 2025 (2026-12-30): 571 of 2,808 lesson cells have 100 trades. Best t 1.57; 84% of the random searches do as well or better, so the lessons look like luck.
  Frozen by the rule: P13 5m SWEEP 2R (other hours, calm days), P14 5m SWEEP 3R (all), and both leads, X50 and NY1000. All 688 trades of the four were rebuilt with separate plain code, none differs.
- Before the hidden years were opened: the Sharpe spread used by the Deflated Sharpe is taken from cells with 100 trades or more (cells with 2 trades had made it meaningless). It is not a pass rule.
- Round 4 result (2026-12-30), hidden years opened once: P13 -0.130 R (132 trades), P14 -0.243 R (71), NY1000 -0.089 R (323): rejected. X50 +0.008 R (305 trades, win 62.0%, break-even 61.3%,
  random 95th percentile +0.032): unproven. No pattern survived. Nothing hidden is left. All 831 trades were rebuilt with separate plain code, none differs.
- v1.8 (2026-12-30): round 5, one cell without the 2 hour limit, written before it was run.
- Round 5 result (2026-12-30): 1,327 trades, win 33.1%, break-even 34.4%, mean -0.040 R (A -0.045, B -0.037), random mean -0.045, 95th percentile +0.016, 4 of 10 years positive: rejected, none of the six conditions holds.
  With 0.01 lot the ten years add up to +180 $, all of it from 2026 where stops are wide (-183 $ before). All trades were rebuilt with separate plain code, same numbers.
- v1.9 (2026-12-30): forward record of three fixed cells on prices from 2026-12-30.
- Export for the owner's own model (2026-12-30): candles of all ten years and the tick outcomes of every closed-candle signal on 5m and 15m (25,150) were written out. The outcomes by pattern were not looked at here,
  only the row of round 5 was recomputed as a check (same 1,327 trades). Whatever a model finds in these files must be judged on prices from 2026-12-30 on.
