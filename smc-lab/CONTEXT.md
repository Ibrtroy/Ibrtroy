# Pipeline

1. `stages/01_material`: lessons to rules. Check: every rule in `_shared/SPEC.md` names its lesson.
2. `stages/02_data`: broker ticks to 1-minute bid/ask bars. Check: `output/coverage.csv`.
3. `stages/03_lab`: engine, tests, pattern grid, unseen markets. Check: tests pass, `output/check.md`.
4. `stages/04_indicator`: one Pine v6 indicator, same rules. Check: parity with the engine, `output/check.md`.
5. `stages/05_report`: the verdict in Arabic. Check: a person reads it.

A stage reads only its own contract, `_shared/`, and the previous stage's `output/`.
