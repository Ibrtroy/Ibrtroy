# smc-lab

A test lab for one trading indicator built from Smart Money Concepts rules. It turns taught rules into exact code,
tests them on gold, on years used for choices and on years never seen, and ships one clean Pine v6 indicator.

| You want to | Go to |
|---|---|
| See the whole pipeline | `CONTEXT.md` |
| Know the exact rules (one definition per concept) | `_shared/SPEC.md` |
| Know what counts as pass or fail, fixed before testing | `_shared/PREREG.md` |
| See which lesson each rule comes from | `stages/01_material/CONTEXT.md` |
| Download and build price bars | `stages/02_data/CONTEXT.md` |
| Run the backtest | `stages/03_lab/CONTEXT.md` |
| Change or check the indicator | `stages/04_indicator/CONTEXT.md` |
| Read the verdict | `stages/05_report/CONTEXT.md` |
| Follow the patterns on new prices, once a month | `stages/06_forward/CONTEXT.md` |

Rules: closed bars only, no look-ahead, real spread on every fill, sealed data is opened once, and a result that
fails is reported as failed. No live orders anywhere in this folder.
