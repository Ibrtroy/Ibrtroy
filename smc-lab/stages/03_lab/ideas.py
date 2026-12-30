"""usage: ideas.py search | hidden | final      Round 3, rules in _shared/PREREG.md.
search  2022-2025: writes output/round3_pbo.json, round3_top200.csv and, only if the round stands, $SMC_OUT/round3_grid.pkl and output/frozen3.json
hidden  the frozen cells on the first hidden chunk that is still closed, once: output/round3.json
final   the first survivor on 2026, once: output/final.json"""
import json
import sys
from itertools import combinations, product

import numba as nb
import numpy as np
import pandas as pd

import engine
import evaluate as ev
import search as se

PRICE = ("MOVE30", "MOVE120", "BB20", "OR_LDN", "OR_CMX", "OR_NYSE", "ASIA_BRK", "YDAY_BRK", "ASIA_SWEEP", "YDAY_SWEEP", "X10", "X50",
         "NEWS0830", "NY1000", "QUIET_BRK", "BIG_BAR", "REJ_OB", "REJ_FVG", "REJ_BB", "REJ_IFVG", "SWEEP_SWING")
CLOCK = tuple(f"H{h:02d}" for h in range(24))
SIDES = dict(follow=1, fade=-1)
COMBOS = list(product(PRICE, SIDES, (5, 15))) + list(product(CLOCK, SIDES, (15,)))
EXITS = list(product((0.75, 1.5), (0.5, 1.0, 2.0, 0.0), (30, 60, 120)))  # stop in U, target in R (0 = none), minutes
FAMILIES = (("HI", "LO"), ("H4_WITH", "H4_AGAINST"), ("D_WITH", "D_AGAINST"), ("OPEN_WITH", "OPEN_AGAINST"), ("T18", "T02", "T08", "T12"))
BIT = {k: 1 << i for i, k in enumerate(k for fam in FAMILIES for k in fam)}
FSETS = ["+".join(names) for n in range(3) for fams in combinations(FAMILIES, n) for names in product(*fams)]
WANT = np.array([sum(BIT[k] for k in s.split("+") if k) for s in FSETS], np.int64)
TRIED = 936 + 321_120 + len(COMBOS) * len(FSETS) * len(EXITS)
MIN_N = 200
assert len(FSETS) == 69 and len(COMBOS) * len(FSETS) * len(EXITS) == 218_592


def _ns(index):
    return index.values.astype("datetime64[ns]").astype(np.int64)


def _local(index, zone):
    """Wall clock of naive UTC times in a zone: date and minute of the day."""
    t = index.tz_localize("UTC").tz_convert(zone).tz_localize(None)
    return t.normalize(), np.asarray(t.hour * 60 + t.minute)


def _closed(ends, values, at):
    """Last value whose own bar had ended at each time `at`."""
    i = np.searchsorted(ends, at, "right") - 1
    return np.where(i >= 0, values[np.maximum(i, 0)], np.nan)


def _first(fire, key):
    i = np.flatnonzero(fire)
    return i[np.unique(np.asarray(key)[i], return_index=True)[1]]


def _levels(c, end, step):
    """Close crosses a multiple of `step` that no close crossed in the last 2 hours."""
    k, two = np.floor(c / step).astype(np.int64), 2 * 3600 * 10 ** 9
    last, s = {}, np.zeros(len(c), np.int8)
    for t in np.flatnonzero(np.diff(k)) + 1:
        a, b = k[t - 1], k[t]
        for level in range(min(a, b) + 1, max(a, b) + 1):
            if level not in last or end[t] - last[level] > two:
                s[t] = 1 if b > a else -1
            last[level] = end[t]
    return s


def events(m1, tf):
    """One row per signal. Everything is known at the close of signal bar t; entry is at `row`."""
    b = engine.bars(m1, tf)
    o, h, l, c = (b[k].to_numpy() for k in "ohlc")
    n, step, first = len(b), pd.Timedelta(minutes=tf), b["first"].to_numpy()
    end = b.index + step
    end_ns = _ns(end)
    _, det = engine.detect(b, m1, tf)
    x = det["bars"]

    # context
    hb = engine.bars(m1, 60)
    atr1 = engine.wilder_atr(hb.h.to_numpy(), hb.l.to_numpy(), hb.c.to_numpy())
    hour_end = _ns(hb.index + pd.Timedelta("1h"))
    U = _closed(hour_end, atr1, end_ns)
    vol = _closed(hour_end, atr1 / pd.Series(atr1).rolling(480).median().to_numpy(), end_ns)
    shift = pd.Timedelta("7h")  # the trading day starts 17:00 New York
    ny_start = b.index.tz_localize("UTC").tz_convert(engine.NY).tz_localize(None) + shift
    ny_end = end.tz_localize("UTC").tz_convert(engine.NY).tz_localize(None)
    c4 = pd.Series(c).groupby(ny_start.floor("4h")).last()
    trend4 = np.sign(c4 - c4.ewm(span=20, adjust=False, min_periods=20).mean())
    h4 = _closed(_ns(c4.index + pd.Timedelta("4h")), trend4.to_numpy(), _ns(ny_end + shift))
    day = pd.factorize(ny_start.normalize())[0]
    daily = pd.Series(c).groupby(day).last()
    day_trend = np.sign(daily - daily.rolling(20).mean()).shift(1).to_numpy()[day]
    opn = np.sign(c - o[np.unique(day, return_index=True)[1]][day])
    hour = np.asarray(ny_end.hour)

    found = {}

    def add(name, idx, s):
        """s: array over all bars. A bar that points both ways is no signal."""
        found[name] = idx, s[idx]

    def signed(name, up, down):
        add(name, np.flatnonzero(up ^ down), np.where(up, 1, -1))

    close = pd.Series(c)
    for name, minutes, mult in (("MOVE30", 30, 1.0), ("MOVE120", 120, 1.5)):
        k = minutes // tf
        whole = (b.index.to_series().diff(k) == pd.Timedelta(minutes=minutes)).to_numpy()  # no gap inside
        move = close.diff(k).to_numpy()
        signed(name, whole & (move >= mult * U), whole & (move <= -mult * U))
    mean, sd = close.rolling(20).mean(), close.rolling(20).std(ddof=0)
    signed("BB20", c > (mean + 2 * sd).to_numpy(), c < (mean - 2 * sd).to_numpy())

    for name, zone, a, z, until in (("OR_LDN", "Europe/London", 480, 510, 600), ("OR_CMX", engine.NY, 500, 530, 660),
                                    ("OR_NYSE", engine.NY, 570, 600, 690)):
        date, minute = _local(m1.index, zone)
        inside = (minute >= a) & (minute < z)
        rng = m1[inside].groupby(date[inside]).agg(h=("h", "max"), l=("l", "min"))
        date, minute = _local(end, zone)
        rng = rng.reindex(date)
        window = (minute > z) & (minute <= until)
        up, down = window & (c > rng.h.to_numpy()), window & (c < rng.l.to_numpy())
        add(name, _first(up | down, date), np.where(up, 1, -1))

    minute = np.asarray(ny_end.hour * 60 + ny_end.minute)
    morning = (minute > 120) & (minute <= 660)
    for name, hi, lo, window in (("ASIA", x.ah.to_numpy(), x.al.to_numpy(), morning), ("YDAY", x.pdh.to_numpy(), x.pdl.to_numpy(), True)):
        up, down = window & (c > hi), window & (c < lo)
        add(name + "_BRK", _first(up | down, day), np.where(up, 1, -1))
        up, down = window & (h > hi) & (c < hi) & (c > lo), window & (l < lo) & (c > lo) & (c < hi)
        add(name + "_SWEEP", _first(up ^ down, day), np.where(up, 1, -1))

    for name, size in (("X10", 10), ("X50", 50)):
        s = _levels(c, end_ns, size)
        add(name, np.flatnonzero(s), s)

    date, minute = _local(b.index, engine.NY)
    for name, after in (("NEWS0830", 510), ("NY1000", 600)):
        fire = (minute >= after) & (minute < 17 * 60) & (np.abs(c - o) >= 0.5 * U)
        add(name, _first(fire, date), np.where(c > o, 1, -1))

    hi12, lo12 = pd.Series(h).rolling(12).max(), pd.Series(l).rolling(12).min()
    width = hi12 - lo12
    quiet = (width <= 0.5 * width.rolling(240).median()).shift(1, fill_value=False).to_numpy()
    up, down = quiet & (c > hi12.shift(1).to_numpy()), quiet & (c < lo12.shift(1).to_numpy())
    keep, free = [], 0
    for t in np.flatnonzero(up | down):
        if t >= free:  # the next range must not contain the breakout bar
            keep.append(t)
            free = t + 13
    add("QUIET_BRK", np.array(keep, int), np.where(up, 1, -1))

    big = (h - l) >= 2.5 * np.r_[np.nan, x.atr.to_numpy()[:-1]]  # ATR before the bar itself
    signed("BIG_BAR", big & (c >= h - (h - l) / 4), big & (c <= l + (h - l) / 4))

    rej = det["rej"].merge(det["zones"][["zid", "kind", "d"]], on="zid")
    for kind in ("OB", "FVG", "BB", "IFVG"):
        r = rej[rej.kind == kind]
        up, down = np.zeros(n, bool), np.zeros(n, bool)
        up[r.bar[r.d > 0]], down[r.bar[r.d < 0]] = True, True
        signed("REJ_" + kind, up, down)
    signed("SWEEP_SWING", x.sweepHigh.to_numpy() & 1 > 0, x.sweepLow.to_numpy() & 1 > 0)  # direction of the wick

    name = np.concatenate([np.full(len(i), k) for k, (i, _) in found.items()])
    t = np.concatenate([i for i, _ in found.values()]).astype(int)
    s = np.concatenate([v for _, v in found.values()]).astype(int)
    closed = t + 1 < n
    name, t, s = name[closed], t[closed], s[closed]
    row, at_hour = first[t + 1], hour[t]

    if tf == 15:
        T = _ns(m1.index)
        full = _ns(pd.date_range(m1.index[0].ceil("h"), m1.index[-1], freq="h"))
        r = np.searchsorted(T, full)
        on_time = (r < len(T)) & (T[np.minimum(r, len(T) - 1)] - full <= 5 * 60 * 10 ** 9)
        full, r = full[on_time], r[on_time]
        sig = np.searchsorted(end_ns, full, "right") - 1
        full, r, sig = full[sig >= 0], r[sig >= 0], sig[sig >= 0]
        clock = np.asarray(pd.to_datetime(full).tz_localize("UTC").tz_convert(engine.NY).hour)
        name = np.r_[name, np.array(CLOCK)[clock]]
        t, s, row, at_hour = np.r_[t, sig], np.r_[s, np.ones(len(sig), int)], np.r_[row, r], np.r_[at_hour, clock]

    out = pd.DataFrame(dict(event=name, t=t, s=s, row=row, U=U[t], vol=vol[t], h4=h4[t], day_trend=day_trend[t], opn=opn[t], hour=at_hour))
    return out[out.U.notna()].sort_values(["row", "event"], kind="stable").reset_index(drop=True)


def bits(x, d):
    """Filter flags of each signal for trade direction d."""
    hour = x.hour.to_numpy()
    flags = dict(HI=x.vol.to_numpy() > 1.2, LO=x.vol.to_numpy() < 0.8, T18=(hour >= 18) | (hour < 2), T02=(hour >= 2) & (hour < 8),
                 T08=(hour >= 8) & (hour < 12), T12=(hour >= 12) & (hour < 17))
    for key, col in (("H4", "h4"), ("D", "day_trend"), ("OPEN", "opn")):
        v = x[col].to_numpy()
        flags[key + "_WITH"], flags[key + "_AGAINST"] = v == d, v == -d
    return sum(np.where(flags[k], bit, 0) for k, bit in BIT.items()).astype(np.int64)


STOPS_U = np.array([0.75, 1.5])
TARGETS_R = np.array([0.5, 1.0, 2.0, 0.0])
LIMITS = np.array([30, 60, 120])


@nb.njit(parallel=True, cache=False)
def _walk_exits(rows, d, U, ends, friday, T, o, h, l, c, ao, ah, al, ac, sp):
    """All 24 exits of each trade in one pass over its 1-minute rows. Same rules as engine.outcomes, in d-space."""
    R = np.full((len(rows), 24), np.nan)
    X = np.full((len(rows), 24), -1)
    for i in nb.prange(len(rows)):
        r, long = rows[i], d[i] > 0
        if friday[i] < 0:  # no entry after the Friday close
            continue
        price = (ao[r] if long else -o[r]) + 0.5 * sp[r]
        stop = price - STOPS_U * U[i]
        risk = price - stop
        target = np.empty((2, 3))
        hit_s = np.full(2, -1)
        hit_t = np.full((2, 3), -1)
        for s in range(2):
            for g in range(3):
                target[s, g] = price + TARGETS_R[g] * risk[s]
        for j in range(r, ends[i, 2]):
            high = h[j] if long else -al[j]
            low = l[j] if long else -ah[j]
            for s in range(2):
                if hit_s[s] < 0:
                    if low <= stop[s]:
                        hit_s[s] = j
                    for g in range(3):
                        if hit_t[s, g] < 0 and high >= target[s, g]:
                            hit_t[s, g] = j
            if hit_s[0] >= 0 and hit_s[1] >= 0:
                break
        for s in range(2):
            if not (risk[s] > 0 and sp[r] <= 0.2 * risk[s]):
                continue
            for g in range(4):
                for m in range(3):
                    end = ends[i, m]
                    i_s, i_t = hit_s[s], hit_t[s, g] if g < 3 else -1
                    stopped = 0 <= i_s < end
                    won = 0 <= i_t < end
                    if stopped and (not won or i_s <= i_t):
                        row = i_s
                        out = min(stop[s], o[row] if long else -ao[row]) - 0.5 * sp[row]
                    elif won:
                        row, out = i_t, target[s, g]
                    elif end < len(T):
                        limit = T[r] + LIMITS[m] * 60_000_000_000
                        if limit < friday[i] and T[end] < friday[i]:
                            row = end
                            out = (o[row] if long else -ao[row]) - 0.5 * sp[row]
                        else:
                            row = end - 1
                            out = (c[row] if long else -ac[row]) - 0.5 * sp[row]
                    else:
                        continue  # data ends before the trade does
                    k = s * 12 + g * 3 + m
                    R[i, k] = (out - price) / risk[s]
                    X[i, k] = row
    return R, X


def resolve(m1, rows, d, U):
    """Net R and exit row of every trade (row, direction, U) for the 24 exits, shapes [trade, exit]."""
    T = _ns(m1.index)
    rows = np.asarray(rows, np.int64)
    ny = m1.index[rows].tz_localize("UTC").tz_convert(engine.NY).tz_localize(None)
    friday = ny.normalize() + pd.to_timedelta((4 - ny.day_of_week) % 7, unit="D") + pd.Timedelta("16:45:00")
    friday = _ns(friday.tz_localize(engine.NY).tz_convert("UTC").tz_localize(None))
    late = np.asarray((ny.day_of_week == 4) & (ny.hour * 60 + ny.minute >= 16 * 60 + 45))
    ends = np.stack([np.searchsorted(T, np.minimum(T[rows] + m * 60 * 10 ** 9, friday)) for m in LIMITS], 1)
    prices = (np.ascontiguousarray(m1[k].to_numpy(float)) for k in ("o", "h", "l", "c", "ao", "ah", "al", "ac", "sp"))
    return _walk_exits(rows, np.asarray(d, np.int64), np.asarray(U, float), ends, np.where(late, -1, friday), T, *prices)


def tally(m1, files, first_year):
    """Array [group = event x side x timeframe x filter set, 24 exits, 16 quarters, 5 numbers] and the group names."""
    a = np.zeros((len(COMBOS), len(FSETS), len(EXITS), se.BLOCKS, 5))
    T = _ns(m1.index)
    block = np.minimum((m1.index.year - first_year) * 4 + (m1.index.month - 1) // 3, se.BLOCKS - 1).to_numpy().astype(np.int64)
    for tf, x in files.items():
        x = x.sort_values("row", kind="stable")
        row, names = x.row.to_numpy(), x.event.to_numpy()
        for side, sign in SIDES.items():
            d = x.s.to_numpy() * sign
            R, out = resolve(m1, row, d, x.U.to_numpy())
            mask = bits(x, d)
            for i, (event, s, f) in enumerate(COMBOS):
                if s != side or f != tf:
                    continue
                mine = np.flatnonzero(names == event)
                for k in range(len(EXITS)):
                    j = mine[~np.isnan(R[mine, k])]
                    if len(j):
                        a[i, :, k] = se.walk(mask[j], T[row[j]], T[out[j, k]], R[j, k], block[row[j]], WANT)
    return a.reshape(-1, len(EXITS), se.BLOCKS, 5), [c + (f,) for c in COMBOS for f in FSETS]


def table(a, groups):
    """All cells with enough trades."""
    g, e = np.nonzero(a[..., 0].sum(2) >= MIN_N)
    y = a[g, e].reshape(len(g), 4, 4, 5).sum(2)  # cell, year, number
    n, win, gain, loss, sq = y.sum(1).T
    mean = (gain - loss) / n
    d = pd.DataFrame([groups[i] + EXITS[j] for i, j in zip(g, e)], columns=["event", "side", "tf", "filters", "stop", "target", "limit"])
    return d.assign(n=n.astype(int), win=win / n, mean_R=mean, pf=gain / np.maximum(loss, 1e-9),
                    t=mean / np.sqrt(np.maximum(sq / n - mean ** 2, 1e-12)) * np.sqrt(n), years_pos=(y[..., 2] > y[..., 3]).sum(1))


def judge_space(a, groups):
    """CSCV over the whole space: the numbers of round3_pbo.json and the table of scored cells."""
    assert a.shape[0] * a.shape[1] == 218_592
    res = dict(cells_in_space=a.shape[0] * a.shape[1], **se.cscv(a, pick_by="t"))
    res["stands"] = bool(res["pbo"] < 0.20 and res["hidden_positive"] >= 0.80)
    d = table(a, groups)
    res["cells_with_mean_above_0"] = int((d.mean_R > 0).sum())
    return res, d


def freeze(d):
    """PREREG: best t within 90%, highest win rate first, at most 3 cells, each from another event."""
    plateau = (d.mean_R > 0).groupby([d.event, d.side, d.tf, d.filters]).transform("mean")
    left = d[(d.n >= MIN_N) & (d.mean_R > 0) & (d.pf >= 1.10) & (d.years_pos >= 3) & (plateau >= 0.5)]
    chosen = []
    while len(left) and len(chosen) < 3:
        best = left[left.t >= 0.9 * left.t.max()].win.idxmax()
        chosen.append(best)
        left = left[left.event != d.event[best]]
    return [[r.event, r.side, int(r.tf), r.filters, float(r.stop), float(r.target), int(r.limit)] for r in d.loc[chosen].itertuples()]


def one_open(start, stop):
    keep, free = np.zeros(len(start), bool), np.iinfo(np.int64).min
    for i in range(len(start)):
        if start[i] > free:
            keep[i], free = True, stop[i]
    return keep


def random_means(m1, rows, d, U, k, reps=200, seed=1):
    """Mean R of `reps` random copies: same month, New York hour, side, stop size and exit."""
    rng = np.random.default_rng(seed)
    ny = m1.index.tz_localize("UTC").tz_convert(engine.NY)
    key = np.asarray((ny.year * 100 + ny.month) * 100 + ny.hour)
    pool = pd.Series(np.arange(len(m1))).groupby(key).indices
    fake = np.stack([rng.choice(pool[key[r]], reps) for r in rows])  # trade, copy
    R = resolve(m1, fake.ravel(), np.repeat(d, reps), np.repeat(U, reps))[0][:, k]
    return np.nanmean(R.reshape(fake.shape), 0)


def judge(cells, period, sharpes):
    m1 = engine.load(ev.SYMBOL, *(pd.Period(p, "M").to_timestamp(how=how) for p, how in zip(ev.PERIODS[period], ("s", "e"))))
    T, res = _ns(m1.index), []
    for cell in cells:
        event, side, tf, filters, stop, target, limit = cell
        k = EXITS.index((stop, target, limit))
        x = events(m1, tf)
        x = x[x.event == event]
        d = x.s.to_numpy() * SIDES[side]
        want = WANT[FSETS.index(filters)]
        keep = bits(x, d) & want == want
        x, d = x[keep], d[keep]
        row, U = x.row.to_numpy(), x.U.to_numpy()
        R, out = resolve(m1, row, d, U)
        j = np.flatnonzero(~np.isnan(R[:, k]))
        j = j[one_open(T[row[j]], T[out[j, k]])]
        row, d, U, r = row[j], d[j], U[j], R[j, k]
        if len(r) < 2:
            res.append(dict(cell=cell, n=len(r), verdict="rejected"))
            continue
        sp = m1.sp.to_numpy()[row]
        price = np.where(d > 0, m1.ao.to_numpy()[row] + 0.5 * sp, m1.o.to_numpy()[row] - 0.5 * sp)
        trades = pd.DataFrame(dict(t_entry=m1.index[row], price=price, stop_U=price - d * stop * U, R_U_X=r, mae_R_U_X=np.nan))
        rnd = random_means(m1, row, d, U, k)
        a = dict(cell=cell, **ev.summary(trades, "U", "X"),
                 lower=ev.boot_lower(r, trades.t_entry.dt.date, ev.LEVEL.get(period, 1 - 0.05 / 3)),
                 random95=float(np.quantile(rnd, 0.95)), random_mean=float(rnd.mean()),
                 dsr=ev.deflated_sharpe(r, sharpes, TRIED), dsr_q5=ev.deflated_sharpe(r, sharpes, TRIED + 311))
        passed = a["lower"] > 0 and a["mean_R"] > a["random95"] and a["pf"] >= 1.10
        a["verdict"] = "survived" if passed else "unproven" if a["mean_R"] > 0 else "rejected"
        res.append(a)
    return res


def _read(name, default):
    f = ev.OUT / name
    return json.loads(f.read_text()) if f.exists() and f.read_text().strip() else default


def search():
    if (ev.OUT / "round3.json").exists():
        sys.exit("round 3 already opened its hidden chunk, the search stays as it was")
    m1 = engine.load(ev.SYMBOL, "2022-01-01", "2025-12-31")
    res, d = judge_space(*tally(m1, {tf: events(m1, tf) for tf in (5, 15)}, 2022))
    ev.OUT.mkdir(exist_ok=True)
    (ev.OUT / "round3_pbo.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
    d.sort_values("t", ascending=False).head(200).to_csv(ev.OUT / "round3_top200.csv", index=False, float_format="%.5g")
    if res["stands"]:
        ev.SRC.mkdir(parents=True, exist_ok=True)
        d.to_pickle(ev.SRC / "round3_grid.pkl")
        frozen = freeze(d)
        (ev.OUT / "frozen3.json").write_text(json.dumps(frozen))
        print("frozen:", frozen)
    else:
        (ev.OUT / "frozen3.json").unlink(missing_ok=True)  # a void round leaves nothing to open


def open_once(step):
    done = ev.OUT / ("round3.json" if step == "hidden" else "final.json")
    if done.exists():
        sys.exit(f"{step} was already opened once")
    if step == "hidden":
        cells = _read("frozen3.json", [])
        used = [_read(f"{k}.json", {}).get("period") for k in ev.ROUNDS]
        period = next((h for h in ("h1", "h2", "h3") if h not in used), None)
    else:
        cells = [a["cell"] for a in _read("round3.json", {}).get("cells", []) if a["verdict"] == "survived"][:1]
        period = "final"
    if not cells or not period:
        sys.exit("nothing is frozen, hidden data stays closed")
    res = dict(period=period, trials=TRIED, cells=judge(cells, period, ev.trial_sharpes()[0]))
    done.write_text(json.dumps(res, default=float, indent=1))
    print(json.dumps(res, default=float, indent=1))


def main(step):
    if step == "search":
        search()
    elif step in ("hidden", "final"):
        open_once(step)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
