# 04_indicator: one clean Pine v6 indicator

One job: draw the current idea with the same rules as the engine, on TradingView and on Vela.

## Inputs
- Reference: `../../_shared/SPEC.md`
- Working: `../03_lab/output/` for the default pattern, once a verdict exists

## Process
1. Change `smc_sniper_path.pine`. Rules come from the spec, never from a guess.
2. `PINETS_HOME=<folder with npm package pinets> node --test rules.test.mjs`
3. `PINETS_HOME=... SMC_DATA=... python parity_check.py 2024-10-01 2024-12-31 5`, then 15 minutes. Train years only.

## Outputs
- `smc_sniper_path.pine`, `output/preview.png`, `output/check.md`

## Check
All rule tests pass and the parity check shows zero differences. Then a person opens it on the chart.
