# 02_data: ticks to 1-minute bid/ask bars

One job: download broker ticks and keep 1-minute bars with real bid, ask and spread.

## Inputs
- Source: Exness public tick archive, `https://ticks.ex2archive.com/ticks/` (gold on a Standard account: `XAUUSDm`).

## Process
1. `SMC_DATA=<folder> python fetch_ticks.py XAUUSDm 2017-01 2026-12`. Finished months are skipped.
2. `SMC_DATA=<folder> python coverage.py` writes the coverage table.

## Outputs
- Bars go to `$SMC_DATA`, never to git. `output/coverage.csv` is committed.

## Check
Each month has about 28,000 to 33,000 minutes, ask is never below bid, and no month is missing.
