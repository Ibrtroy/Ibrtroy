"""usage: round5.py run      Round 5, rules in _shared/PREREG.md: one cell, no 2 hour limit. Writes output/round5.json, once."""
import json
import sys

import numpy as np
import pandas as pd

import engine
import evaluate as ev
import round4 as r4
from patterns import PATTERNS

OUT = ev.OUT
MONTHS = pd.period_range("2017-01", "2026-12", freq="M")
FREE = dict(hold=None, friday_close=False, following=3)
TRIED, TRIED_Q5 = 543_459, 543_770
FEE_RATE = 1888.8 * 0.001 / 3541.116  # of the entry price, per night, buys only


def fee(fill_t, exit_t, d, price):
    """$ per ounce: one night for each Monday to Friday 17:00 New York with fill < 17:00 <= exit, Wednesday three."""
    first, last = (r4._trading_day(t).astype("datetime64[ns]").astype("datetime64[D]") for t in (fill_t, exit_t))
    nights = np.busday_count(first, last) + 2 * np.busday_count(first, last, weekmask="Wed")
    return np.where(np.asarray(d) > 0, FEE_RATE * np.asarray(price) * nights, 0.0)


def losing_run(r):
    run = best = 0
    for lost in r < 0:
        run = run + 1 if lost else 0
        best = max(best, run)
    return best


def open_trades(fill_t, still, last):
    """Trades without an end; only those filled in the last 3 months of the data may be left out."""
    month = fill_t[still].astype("datetime64[ns]").astype("datetime64[M]")
    end = int((month >= np.datetime64(str(last - 2), "M")).sum())
    if end < len(month):
        raise RuntimeError(f"{len(month) - end} trades still open although filled before the last 3 months of the data")
    return dict(at_end_of_data=end, others=0)


def few(s, x):
    a = r4.stats(s, x, 0, 0)
    r, risk = s["R"][x, 0, 0], s["risk"][x, 0]
    return dict({k: a.get(k) for k in ("n", "win", "breakeven", "mean_R", "usd")}, usd_total=float((r * risk).sum()))


def describe(s, x):
    if not len(x):
        return dict(n=0)
    start, end = s["fill_t"][x], s["exit"][x, 0, 0]
    stopped = ~np.isnan(s["slip_stop"][x, 0, 0])
    hours = (end - start) / (3600 * r4.SEC)
    return dict(r4.stats(s, x, 0, 0), usd_total=few(s, x)["usd_total"], target=float((~stopped).mean()), stopped=float(stopped.mean()),
                hours_median=float(np.median(hours)), hours_mean=float(hours.mean()),
                over_17=float((r4._trading_day(end) > r4._trading_day(start)).mean()), losing_run=losing_run(s["R"][x, 0, 0]))


def with_fee(s, x):
    """(the same trades after the overnight fee, their R)"""
    if not len(x):
        return dict(n=0), np.zeros(0)
    start, risk = s["fill_t"][x], s["risk"][x, 0]
    r = s["R"][x, 0, 0] - fee(start, s["exit"][x, 0, 0], s["meta"].d.to_numpy()[x], s["fill"][x]) / risk
    loss = -r[r < 0].sum()
    yearly = pd.Series(r).groupby(start.astype("datetime64[ns]").astype("datetime64[Y]")).mean()
    return dict(n=len(r), win=float((r > 0).mean()), mean_R=float(r.mean()), pf=float(r[r > 0].sum() / loss) if loss else np.inf,
                usd=float((r * risk).mean()), usd_total=float((r * risk).sum()), years_pos=int((yearly > 0).sum())), r


def run():
    done = OUT / "round5.json"
    if done.exists():
        sys.exit("round 5 was already run once")
    news = r4.read_news(r4.NEWS)
    r4.check_news(news, MONTHS.year)
    sharpes = ev.trial_sharpes()[0]
    m1 = engine.load(ev.SYMBOL, "2017-01-01", "2026-12-31")
    x = engine.detect(engine.bars(m1, 5), m1, 5)[0]
    x = x[x.entry == "REJ"]
    x = x[np.asarray(PATTERNS["P10"](x), bool)]
    ctx = r4.context(m1, news)
    s, two = (r4.lesson_set(x, 5, ("SWEEP",), ("2R",), ctx, MONTHS, 1, **exits) for exits in (FREE, {}))

    still = ~np.isnan(s["risk"][:, 0]) & np.isnan(s["R"][:, 0, 0])
    opened = open_trades(s["fill_t"], still, m1.index[-1].to_period("M"))

    def cut(s):
        x = r4.kept(s, np.ones(len(s["type"]), bool), 0, 0)
        year = s["fill_t"][x].astype("datetime64[ns]").astype("datetime64[Y]").astype(int) + 1970
        a = (year >= 2022) & (year <= 2025)
        return x, year, dict(A=x[a], B=x[~a], ALL=x)

    x, year, blocks = cut(s)
    res = dict(tries=TRIED, tries_q5=TRIED_Q5, removed=s["removed"], still_open=opened,
               copies_still_open=float(s["copy_open"][x, 0, 0].mean()), copies_nan=float(np.isnan(s["R_copy"][x, 0, 0]).mean()),
               blocks={k: describe(s, i) for k, i in blocks.items()})
    res["years"] = {str(y): {k: v for k, v in few(s, x[year == y]).items() if k in ("n", "win", "mean_R", "usd", "usd_total")}
                    for y in np.unique(year)}
    buy = s["meta"].d.to_numpy() > 0
    splits = dict(NY=r4.masks(s, "NY", "ALL"), REST=r4.masks(s, "REST", "ALL"), busy=s["type"] == 1, calm=s["type"] == 0, buy=buy, sell=~buy)
    res["splits"] = {k: few(s, x[m[x]]) for k, m in splits.items()}

    r, day = s["R"][x, 0, 0], pd.Series(s["fill_t"][x] // r4.DAY)
    res["with_fee"] = {k: with_fee(s, i)[0] for k, i in blocks.items()}
    res["with_fee"]["ALL"]["lower"] = ev.boot_lower(with_fee(s, x)[1], day, 0.95)
    res["two_hours"] = {k: few(two, i) for k, i in cut(two)[2].items()}

    a, b, all_ = (res["blocks"][k] for k in ("A", "B", "ALL"))
    all_.update(lower=ev.boot_lower(r, day, 0.95), dsr=ev.deflated_sharpe(r, sharpes, TRIED), dsr_q5=ev.deflated_sharpe(r, sharpes, TRIED_Q5))
    res["conditions"] = {name: bool(v) for name, v in (
        ("mean_A_above_0", a.get("mean_R", 0) > 0), ("mean_B_above_0", b.get("mean_R", 0) > 0), ("lower_95_above_0", all_["lower"] > 0),
        ("above_random_95", all_["mean_R"] > all_["random95"]), ("pf_1_10", all_["pf"] >= 1.10), ("7_of_10_years", all_["years_pos"] >= 7))}
    res["verdict"] = "passed on old prices" if all(res["conditions"].values()) else "unproven" if all_["mean_R"] > 0 else "rejected"
    OUT.mkdir(exist_ok=True)
    done.write_text(json.dumps(res, default=float, indent=1))
    print(json.dumps(res, default=float, indent=1))


if __name__ == "__main__":
    run() if sys.argv[1:] == ["run"] else sys.exit(__doc__)
