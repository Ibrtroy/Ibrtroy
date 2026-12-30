# 03_lab: test the rules on data

One job: turn bars into trades, choose on known years, and open each hidden chunk once.

## Inputs
- Reference: `../../_shared/SPEC.md`, `../../_shared/PREREG.md`
- Working: 1-minute bars from `../02_data` (folder in `SMC_DATA`), trade files in `SMC_OUT`

## Process
1. `python -m pytest -q` in this folder. Every test must pass.
2. `SMC_OUT=.../train python run_grid.py 2022-01-01 2024-12-31 XAUUSDm`, then the same for 2025 into `valid`. Always full dates.
3. Round 1: `evaluate.py train`, `spa.py`, `evaluate.py validate`, then `evaluate.py round1`.
4. Round 2: `search.py`, then `evaluate.py round2`. It opens a hidden chunk only when something is frozen.
5. Round 3: `ideas.py search`, then `ideas.py hidden`, then `ideas.py final`. `placebo.py` repeats the search with coin-flip sides.
6. `evaluate.py final` opens 2026 once, for one survivor of round 1 or 2.
7. Round 4 on raw ticks (folder in `SMC_TICKS`): `round4.py ticks`, `round4.py search`, `round4.py hidden`. The last one has run and refuses to run again.
8. Round 5, one pattern without the 2 hour limit: `round5.py run`. It has run and refuses to run again.
9. Report tables: `indicator_table.py`, `cost_split.py`, `audit_numbers.py`. `power_check.py SHARE` plants an edge and shows whether rounds 1 and 2 notice it.

Do NOT run `run_grid.py` on a hidden chunk before a cell is frozen.

## Outputs
- `output/train_grid.csv`, `candidates.csv`, `validation.csv`, `spa.json`, `round2_pbo.json`, `round3_pbo.json`, `roundN_top200.csv`, `round3_placebo.json`, `round4_grid.csv`, `round4.json`, `frozen4.json`, `round4_hidden.json`, `round5.json`, `indicator_patterns.csv`, `cost_split.csv`, `audit_numbers.json`, `power_check.jsonl`, `roundN.json`, `final.json`
- `output/crosscheck.md`: second engine on raw ticks

## Check
Tests pass, the cross-check is explained, and `../05_report` quotes only numbers that stand in these files.
