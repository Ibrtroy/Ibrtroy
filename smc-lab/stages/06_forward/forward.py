"""usage: forward.py      The forward record, rules in _shared/PREREG.md: three fixed cells on finished months from 2026-12-30.
Run once a month. Adds to output/log.csv and writes output/forward.json."""
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

STAGES = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STAGES / "03_lab"))
import engine  # noqa: E402
import evaluate as ev  # noqa: E402
import round4 as r4  # noqa: E402
import round5 as r5  # noqa: E402
from patterns import PATTERNS  # noqa: E402

OUT = Path(__file__).resolve().parent / "output"
DATA = Path(os.environ.setdefault("SMC_DATA", "/tmp/claude-0/s/151095562970/scratchpad/data"))
CELLS = dict(D=(100, 250), O=(300, 800), X=(50, 125))  # trades: futility stop, the one judgement
MULTIPLE = dict(D=2.0, O=2.0, X=r4.LEADS["X50"][3])
COLUMNS = ["cell", "fill_time", "side", "entry", "stop", "target", "exit_time", "exit", "R", "usd", "spread"]
TEXT = ["cell", "fill_time", "side", "exit_time"]


# data: finished months only

def last_month(now):
    return pd.Period(now.tz_convert("UTC").tz_localize(None), "M") - 1


def stale(path, month):
    """Missing, or written while its month was still running."""
    return not path.exists() or path.stat().st_mtime < (month + 1).start_time.timestamp()


def _month(p):
    bars = DATA / f"{ev.SYMBOL}_{p.year}_{p.month:02d}.pkl"
    if stale(bars, p):
        with tempfile.TemporaryDirectory(dir=DATA) as tmp:  # the old file stays until the new one is whole
            subprocess.run([sys.executable, "-B", str(STAGES / "02_data" / "fetch_ticks.py"), ev.SYMBOL, str(p), str(p)],
                           env=dict(os.environ, SMC_DATA=tmp), check=True)
            new = Path(tmp) / bars.name
            if not new.exists():
                sys.exit(f"no ticks for {p} in the broker's archive yet, run again later")
            os.replace(new, bars)
    base = r4._base(p)
    t = Path(f"{base}_t.npy")
    if not r4._have(base) or stale(t, p):
        t.unlink(missing_ok=True)
        r4.fetch(p)


def prepare(months):
    DATA.mkdir(parents=True, exist_ok=True)
    r4.TICKS.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as pool:  # carries a sys.exit of a worker to here, ThreadPool would hang
        list(pool.map(_month, months))


# trades

def cells(m1, ctx, months, since):
    """The three cells as round 4 sets, from the signals decided at or after `since`."""
    x = engine.detect(engine.bars(m1, 5), m1, 5)[0]
    x = x[x.entry == "REJ"]
    x = x[np.asarray(PATTERNS["P10"](x), bool) & (x.t_sig + pd.Timedelta("5min") >= since)]
    lead = r4.lead_signals(m1, "X50")
    lead = lead[lead.dec >= r4._ns(pd.DatetimeIndex([since]))[0]]
    d, o = (r4.lesson_set(x, 5, ("SWEEP",), ("2R",), ctx, months, 1, **exits) for exits in ({}, r5.FREE))
    return dict(D=d, O=o, X=r4.lead_set(lead, "X50", ctx, months, 3))


def final(s, last_tick):
    """Kept trades that can no longer change: everything from the first unresolved signal on waits for the next run."""
    exit_t = s["exit"][:, 0, 0]
    # a stop within a second of the last tick could still fill worse once the next month is there
    waits = ~np.isnan(s["risk"][:, 0]) & (np.isnan(s["R"][:, 0, 0]) | (exit_t > last_tick - r4.SEC))
    cut = int(waits.argmax()) if waits.any() else len(waits)
    return r4.kept(s, np.arange(len(waits)) < cut, 0, 0)


def lines(cell, s, x):
    d, fill = s["meta"].d.to_numpy()[x], s["fill"][x]
    r, risk = s["R"][x, 0, 0], s["risk"][x, 0]
    stamp = lambda t: pd.DatetimeIndex(t.astype("datetime64[ns]")).strftime("%Y-%m-%d %H:%M:%S.%f").str[:-3]
    target = np.full(len(x), np.nan) if np.isinf(MULTIPLE[cell]) else fill + d * MULTIPLE[cell] * risk
    return pd.DataFrame(dict(cell=cell, fill_time=stamp(s["fill_t"][x]), side=np.where(d > 0, "buy", "sell"), entry=fill, stop=fill - d * risk,
                             target=target, exit_time=stamp(s["exit"][x, 0, 0]), exit=fill + d * r * risk, R=r, usd=r * risk,
                             spread=s["spread"][x]), columns=COLUMNS)


def write_log(path, new):
    """The log only grows: each cell's old lines must come out again, its new ones go to the end of the file."""
    if not path.exists():
        text, add = ",".join(COLUMNS) + "\n", new
    else:
        text = path.read_text()
        old = pd.read_csv(path, dtype={k: str for k in TEXT})
        add = []
        for cell in sorted(set(old.cell) | set(new.cell)):
            a, b = old[old.cell == cell], new[new.cell == cell]
            head = b.iloc[:len(a)]
            numbers = [k for k in COLUMNS if k not in TEXT]
            if (len(b) < len(a) or (head[TEXT].to_numpy() != a[TEXT].to_numpy()).any()
                    or not np.isclose(head[numbers].to_numpy(float), a[numbers].to_numpy(float), rtol=0, atol=1e-6, equal_nan=True).all()):
                sys.exit(f"cell {cell}: this run does not give the lines already in the log {path}, nothing was written")
            add.append(b.iloc[len(a):])
        add = pd.concat(add) if add else new
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text + add.sort_values(["fill_time", "cell"]).to_csv(index=False, header=False, float_format="%.12g"))
    os.replace(tmp, path)


def status(s, x, early, last):
    """PREREG: futility on the first `early` trades, one judgement on the first `last`; later trades change neither."""
    if len(x) >= early and s["R"][x[:early], 0, 0].mean() <= 0:
        return "rejected"
    if len(x) < last:
        return "recording"
    x = x[:last]
    a = r4.stats(s, x, 0, 0)
    lower = ev.boot_lower(s["R"][x, 0, 0], s["fill_t"][x] // r4.DAY, 1 - 0.05 / 3)
    if lower > 0 and a["mean_R"] > a["random95"] and a["pf"] >= 1.10:
        return "survived on new prices"
    return "unproven" if a["mean_R"] > 0 else "rejected"


def run(detect="2026-07-01", since="2026-12-30", end=None, out=OUT):
    since = pd.Timestamp(since)
    last = pd.Period(end, "M") if end else last_month(pd.Timestamp.now("UTC"))
    months = pd.period_range(detect[:7], last, freq="M")
    news = r4.read_news(r4.NEWS)
    try:
        r4.check_news(news, months.year)
    except SystemExit as e:
        sys.exit(f"{e}: add them to {r4.NEWS}")
    prepare(months)
    m1 = engine.load(ev.SYMBOL, detect, str(last.end_time.date()))
    sets = cells(m1, r4.context(m1, news), months, since)
    last_tick = r4.load_month(last)[0][-1]
    kept = {cell: final(s, last_tick) for cell, s in sets.items()}

    out.mkdir(parents=True, exist_ok=True)
    before = json.loads((out / "forward.json").read_text())["cells"] if (out / "forward.json").exists() else {}
    write_log(out / "log.csv", pd.concat([lines(c, sets[c], kept[c]) for c in CELLS]))

    res = {}
    day = m1.index[-1]
    read = dict(first_day=str(since.date()), last_day=str(day.date())) if day >= since else dict(first_day=None, last_day=None)
    for cell, (early, judged) in CELLS.items():
        s, x = sets[cell], kept[cell]
        a = r4.stats(s, x, 0, 0)
        verdict = before.get(cell, {}).get("status", "recording")
        res[cell] = dict(read, n=len(x), **{k: a.get(k) for k in ("win", "breakeven", "mean_R", "pf", "random_mean", "random95")},
                         usd_total=float((s["R"][x, 0, 0] * s["risk"][x, 0]).sum()), losing_run=r5.losing_run(s["R"][x, 0, 0]),
                         needed_n=early if len(x) < early else judged,
                         status=verdict if verdict != "recording" else status(s, x, early, judged))  # a verdict is kept
    (out / "forward.json").write_text(json.dumps(dict(detect_from=detect, signals_from=str(since), last_month=str(last), cells=res),
                                                 default=float, indent=1))
    print(pd.DataFrame(res).to_string())


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(__doc__)
    run()
