# 06_forward: the record on new prices

One job: follow three fixed cells on prices that did not exist when the rules were written. A paper record, nothing is traded.

## Inputs
- Reference: `../../_shared/PREREG.md`, section "Forward record" (cells, start, numbers of trades, verdicts)
- Working: `../02_data/output/news.csv`, the code of `../03_lab` and `../02_data/fetch_ticks.py` (imported, not copied)
- Ticks and 1-minute bars are downloaded to `$SMC_TICKS` and `$SMC_DATA` when missing, never to git

## Process
1. `python -m pytest -q` in this folder.
2. Once a month, after the month is over: `python forward.py`. It reads finished months only.
3. Commit `output/`.

In a new container (took 74 seconds for five months), from this folder:
```
uv venv --python 3.13 /tmp/fwd/venv
uv pip install --python /tmp/fwd/venv/bin/python numba==0.68.1 numpy==2.5.5 pandas==3.1.2 scipy==1.18.1
SMC_DATA=/tmp/fwd/data SMC_TICKS=/tmp/fwd/ticks /tmp/fwd/venv/bin/python -B forward.py
```

## Outputs
- `output/log.csv`: one line per trade, lines are only added
- `output/forward.json`: per cell the numbers so far and the status

## Check
The run stops if a line already in the log comes out differently, or if `news.csv` has no dates for a year it reads.
2028 needs new dates. A cell is only "recording" until its number of trades is reached; a verdict is never changed.
