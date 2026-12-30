pass
Rule tests: 32 of 32 (PineTS 0.13.2, Node 22).
Parity with the engine on gold: 5m 2024-10 to 2024-12: 835 breaks, 2,618 zones, 441 signals. 15m 2024-04 to 2024-12: 877 breaks, 2,685 zones, 494 signals. Zero differences.
Found on the way: `ta.highest` inside an `and` was skipped on some bars (Pine v6 evaluates `and` lazily) and gave wrong pivots. Fixed, with a test.
Not checked: compiled on TradingView itself, live bars, real alerts.
Default since 2026-12-30: Breaker with the Sweep stop, the pattern closest to break-even on 15m. The settings say that nothing is proven. The rule tests name their own pattern.
After the review of 2026-12-30: a data gap over the 2 hours closes at the first price after it, as in the engine (new test); default spread 0.25, the mean of 2026. 25 of 25 tests and both parity runs repeated, zero differences.
Owner's rules added on 2026-12-30: stop at least 10 times the spread, no entry from 2 hours before to 2 hours after the jobs report, inflation and the Fed decision. 32 of 32 tests and both parity runs repeated, zero differences.
Limits: the news list holds 2026 and 2027 only. The stop rule is judged at the signal close and again at the fill, so an alert can come for a trade that the fill then refuses.
