"""usage: audit_numbers.py      Numbers of the audit that no search step writes: hold times in round 1, and cells that met every
per-cell freeze rule in rounds 2 and 3 although the round itself was void. Writes output/audit_numbers.json."""
import json

import pandas as pd

import engine
import evaluate as ev
import ideas
import search as se


def met_rules(d, siblings):
    plateau = (d.mean_R > 0).groupby([d[k] for k in siblings]).transform("mean")
    return int(((d.n >= 200) & (d.mean_R > 0) & (d.pf >= 1.10) & (d.years_pos >= 3) & (plateau >= 0.5)).sum())


def trading_day(t):
    return (t.dt.tz_localize("UTC").dt.tz_convert(engine.NY) + pd.Timedelta("7h")).dt.date


if __name__ == "__main__":
    train, valid = ev.read("train"), ev.read("valid", (5, 15))
    n = over = crossed = 0
    for cell in ev.cells():
        x, s, g = ev.trades_of(train, cell)
        out = x[f"x_{s}_{g}"]
        n += len(x)
        over += int((out - x.t_entry > pd.Timedelta("2h")).sum())
        crossed += int((trading_day(out) != trading_day(x.t_entry)).sum())
    both = {tf: pd.concat([train[tf], valid[tf]], ignore_index=True) for tf in valid}
    for x in both.values():
        x["row"] = x.t_entry.rank(method="dense").astype(int)  # rows of two files on one time line, as in search.py
    round2 = se.table(*se.tally(both, (2022, 2025)))
    m1 = engine.load(ev.SYMBOL, "2022-01-01", "2025-12-31")
    round3 = ideas.table(*ideas.tally(m1, {tf: ideas.events(m1, tf) for tf in (5, 15)}, 2022))
    for d, name in ((round2, "round2_pbo.json"), (round3, "round3_pbo.json")):
        assert len(d) == json.loads((ev.OUT / name).read_text())["cells"], name
    res = dict(round1_trades=n, held_over_2h=over / n, held_past_17_new_york=crossed / n,
               round2_cells=len(round2), round2_met_cell_rules=met_rules(round2, ["pattern", "tf"]),
               round3_cells=len(round3), round3_met_cell_rules=met_rules(round3, ["event", "side", "tf", "filters"]))
    (ev.OUT / "audit_numbers.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
