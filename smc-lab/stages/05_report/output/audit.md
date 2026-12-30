# Backtest audit, 2026-12-30

| Item | State | Evidence |
|---|---|---|
| Closed bars, no look-ahead | green | cut-data tests on real and made-up bars for rounds 1 and 3; indicator and engine agree on every event |
| Fills | green | 9,270 trades replayed on raw ticks in a second engine, 99.89% same ending; our engine is 0.033 R a trade stricter |
| Costs | green | real bid and ask of each minute, half a spread of slippage on stops, time exits and market entries |
| Swap | green | trades last 2 hours; under 1% last longer, over the daily or holiday close |
| Number of tries counted | green | 936 + 321,120 + 218,592 = 540,648 cells, all written down before each round ran |
| Selection against luck | green | SPA and StepM in round 1, CSCV in rounds 2 and 3, coin-flip search next to round 3 |
| Hidden data opened once | green | never opened: 2017 to 2021 and 2026 |
| Data coverage | green | 120 months, 367 million ticks, no missing month |
| Rules match the lessons | amber | written from 25 transcripts and the site; some terms had to be given exact numbers; the lessons show no dated trades to rebuild |
| Data new to the idea | amber | the owner's other lab tested the same lessons up to 2026-12-29 (reported by the owner, not checked here) |
| One market, one broker | amber | gold on Exness Standard only, the owner's decision |
| Weak spot of the negative result | amber | trades end after 2 hours, so ideas that need a day or more were not tested |
| Indicator on TradingView or Vela | unknown | run only in PineTS |

Repeated use of 2022 to 2025: rounds 2 and 3 were designed after seeing round 1. That can only make a pass easier, and none passed.
