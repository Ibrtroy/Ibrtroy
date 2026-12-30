# Backtest audit, 2026-12-30

| Item | State | Evidence |
|---|---|---|
| Closed bars, no look-ahead | green | cut-data tests on real and made-up bars for rounds 1 and 3; indicator and engine agree on every event |
| Fills | green | 9,270 trades replayed on raw ticks in a second engine, 99.89% same ending; our engine is 0.033 R a trade stricter. 164 trades of 3 cells rebuilt from 1-minute bars by an independent reviewer, all equal. Round 4 runs on raw ticks with a 1 second delay; all 688 seen and 831 hidden trades of its frozen cells rebuilt with separate plain code, none differs. Round 5: all 1,327 trades rebuilt the same way, same count, win rate, mean and dollars |
| Costs | green | real bid and ask of each minute, half a spread of slippage on stops, time exits and market entries |
| Number of tries counted | green | 936 + 321,120 + 218,592 + 2,808 + 2 + 1 = 543,459 cells, all written down before each round ran |
| Selection against luck | green | SPA and StepM in round 1, CSCV in rounds 2 and 3, coin-flip search next to round 3, 200 random searches in round 4 (84% of them do as well as the lessons) |
| Hidden years | green | 2017 to 2021 and 2026 opened once, on 2026-12-30, for 4 cells frozen in git before (commits a75d0db and 81a1301, result 6736d90). None survived. Nothing hidden is left |
| Data coverage | green | 120 months, 367 million ticks, no missing month |
| Power of round 1 | green | turning 10% of the losses of one lesson pattern into wins gives 16 candidates; the real market gives 0 |
| Power of round 2 | amber | the gate notices the same plant only at 30%. Its failure is weak evidence that no filter mix works. The rule was not changed after the fact |
| Small samples | amber | 429 of 936 round 1 cells have fewer than 200 trades; P03, P06 and P15 have no cell with 200, so they are unproven, not rejected |
| Swap | amber | not charged in rounds 1 to 4; round 5 shows both (the owner's account is swap-free, by the owner's word). 1.4% of round 1 trades last over 2 hours (daily or holiday close), 2.1% cross 17:00 New York. Charging it can only make results worse |
| Targets of shorts | amber | liquidity and opposite-side targets of shorts are not moved by the spread, slightly strict for shorts; the spec is silent |
| Plateau rule | amber | rounds 2 and 3 count only sibling cells with 200 trades, the PREREG says all 24. It is easier to pass, and nothing passed |
| Rules match the lessons | amber | written from 25 transcripts and the site; some terms had to be given exact numbers; the lessons show no dated trades to rebuild |
| Random entry, same stop, hours and day type | green | 18 of 571 lesson cells beat the 95th percentile of 200 random copies; luck alone gives about 29 |
| Big news | green | releases from official calendars; the median minute range of gold at the release is 6 to 13 times that of other days |
| Delay of 1 second | amber | an assumption, the delay of the owner's account is not known |
| Data new to the idea | amber | the owner's other lab tested the same lessons up to 2026-12-29 (reported by the owner, not checked here) |
| One market, one broker | amber | gold on Exness Standard only, the owner's decision |
| Weak spot of the negative result | amber | trades end after 2 hours in rounds 1 to 4; without that limit only one pattern was tested (round 5, rejected) |
| Indicator on TradingView or Vela | unknown | run only in PineTS |

Repeated use of 2022 to 2025: rounds 2 to 4 were designed after seeing round 1. That can only make a pass easier. The hidden years were used once and none passed.
