# 02_data: ticks to 1-minute bid/ask bars

One job: download broker ticks and keep 1-minute bars with real bid, ask and spread.

## Inputs
- Source: Exness public tick archive, `https://ticks.ex2archive.com/ticks/` (gold on a Standard account: `XAUUSDm`).

## Process
1. `SMC_DATA=<folder> python fetch_ticks.py XAUUSDm 2017-01 2026-12`. Finished months are skipped.
2. `SMC_DATA=<folder> python coverage.py` writes the coverage table.
3. `python news.py <folder of saved official pages>` writes the release times of NFP, CPI and the Fed decision (New York time).

## Outputs
- Bars go to `$SMC_DATA`, never to git. `output/coverage.csv` and `output/news.csv` are committed.

## Check
Each month has about 28,000 to 33,000 minutes, ask is never below bid, and no month is missing.
News: 12 jobs reports, 12 CPI and 8 Fed decisions a year (2020 has 7 Fed meetings, 2025 lost one of each report to the shutdown). The 2027 dates come from the White House schedule. On 2022 to 2025 the median one-minute range
of gold at the release is $10.27 (NFP), $11.13 (CPI) and $7.70 (Fed), against $1.72 at 08:30 and $0.59 at 14:00 on other days.
