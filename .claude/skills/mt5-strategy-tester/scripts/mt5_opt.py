#!/usr/bin/env python3
"""Read MetaTrader 5 optimisation exports (XML) and show which results are likely to be luck.

  mt5_opt.py plateau results.xml [--top 10] [--min-trades 30] [--by profit]
  mt5_opt.py forward results.forward.xml [--top 10] [--min-trades 30]
  mt5_opt.py --self-test

plateau: ranks by the optimisation criterion (or --by profit) and compares the profit of each top pass with its
neighbours (same inputs, one numeric input one step away).
forward: checks whether the back-test ranking said anything about the forward period.
In the terminal: Optimization Results tab > right click > Export to XML. No network calls.
Exit codes: 0 = report printed, 2 = the file could not be used.
"""
from __future__ import annotations

import argparse
import math
import statistics
import sys
import xml.etree.ElementTree as ET
from typing import NamedTuple

SS = "{urn:schemas-microsoft-com:office:spreadsheet}"
STATS = ["Profit", "Expected Payoff", "Profit Factor", "Recovery Factor", "Sharpe Ratio", "Custom", "Equity DD %", "Trades"]
SPIKE_SHARE = 0.5      # a pass whose typical neighbour earns under half of its profit is called a spike
PRESELECT_MIN = 256    # MT5 sends at least this many passes to the forward period (all of them if fewer exist)


class Pass(NamedTuple):
    number: int
    back: float | None          # back-test criterion ("Result" or "Back Result")
    forward: float | None       # forward criterion, None in a plain optimisation file or for an empty cell
    stats: dict[str, float]     # in a forward file these describe the FORWARD period
    inputs: tuple[str, ...]


class Report(NamedTuple):
    title: str
    input_names: list[str]
    passes: list[Pass]
    is_forward: bool


def number(text: str) -> float | None:
    try:
        v = float(text)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def parse(raw: bytes) -> Report:
    if b"<!DOCTYPE" in raw[:4096].replace(b"\0", b""):
        raise ValueError("DOCTYPE found: not a MetaTrader export")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError(f"not valid XML ({exc}); export with 'Export to XML', not 'Open XML' via Excel") from None
    rows = []
    for row in root.iter(f"{SS}Row"):
        cells: list[str] = []
        for cell in row.iter(f"{SS}Cell"):
            index = cell.get(f"{SS}Index")
            if index:                                        # Excel skips empty cells with ss:Index
                cells += [""] * (min(int(index), 2000) - 1 - len(cells))
            data = cell.find(f"{SS}Data")
            cells.append((data.text or "").strip() if data is not None else "")
        rows.append(cells)
    if not rows:
        raise ValueError("no table found: not a MetaTrader optimisation export")
    head = rows[0]
    is_forward = head[:3] == ["Pass", "Forward Result", "Back Result"]
    lead = 3 if is_forward else 2
    if not (is_forward or head[:2] == ["Pass", "Result"]) or head[lead:lead + len(STATS)] != STATS:
        raise ValueError(f"unexpected columns {head[:11]}: need an English-language optimisation export")
    names = head[lead + len(STATS):]
    passes = []
    for r in rows[1:]:
        if not any(r):
            continue
        r = r + [""] * (len(head) - len(r))
        num = number(r[0])
        stats = {k: number(v) for k, v in zip(STATS, r[lead:], strict=False)}
        if num is None or stats["Profit"] is None or stats["Trades"] is None:
            continue
        passes.append(Pass(int(num), number(r[lead - 1]), number(r[1]) if is_forward else None,
                           {k: v if v is not None else 0.0 for k, v in stats.items()}, tuple(r[lead + len(STATS):len(head)])))
    if not passes:
        raise ValueError("the export has no finished passes")
    title = next((e.text or "" for e in root.iter("{urn:schemas-microsoft-com:office:office}Title")), "")
    return Report(title.strip(), names, passes, is_forward)


# ---------------------------------------------------------------- plateau
def axes(rep: Report) -> list[list[float] | None]:
    """Sorted distinct values of each numeric input; None for true/false and text inputs."""
    out: list[list[float] | None] = []
    for i in range(len(rep.input_names)):
        vals = [number(p.inputs[i]) for p in rep.passes]
        out.append(sorted(set(vals)) if all(v is not None for v in vals) else None)
    return out


def neighbours(rep: Report) -> dict[int, list[Pass]]:
    """Pass number -> tested passes that differ in one numeric input by one tested step.

    Inputs that never change the result are skipped, and so are neighbours that made exactly the same trades:
    both would make a lucky spike look like a plateau."""
    idle = idle_inputs(rep)
    ax = [None if name in idle else a for name, a in zip(rep.input_names, axes(rep), strict=True)]

    def key(p: Pass) -> tuple:
        return tuple(a.index(number(p.inputs[i])) if a is not None else p.inputs[i] for i, a in enumerate(ax))
    table = {key(p): p for p in rep.passes}
    out = {}
    for p in rep.passes:                                     # duplicates of one input set share their neighbours
        k, near = key(p), []
        for i, a in enumerate(ax):
            if a is None or len(a) < 2:
                continue
            near += [table[q] for d in (-1, 1) if (q := (*k[:i], k[i] + d, *k[i + 1:])) in table]
        mine = (p.stats["Profit"], p.stats["Trades"])
        out[p.number] = [n for n in near if (n.stats["Profit"], n.stats["Trades"]) != mine]
    return out


def verdict(p: Pass, near: list[Pass]) -> tuple[str, float | None]:
    if len(near) < 2:
        return "unknown (too few different neighbours)", None
    med = statistics.median(n.stats["Profit"] for n in near)
    if p.stats["Profit"] <= 0:
        return "loses", med
    if med < SPIKE_SHARE * p.stats["Profit"]:
        return "SPIKE", med
    if min(n.stats["Profit"] for n in near) < 0:
        return "mixed (a neighbour loses)", med
    return "plateau", med


def idle_inputs(rep: Report) -> list[str]:
    """Inputs that were varied but never changed the result."""
    out = []
    for i, name in enumerate(rep.input_names):
        groups: dict[tuple, list[Pass]] = {}
        for p in rep.passes:
            groups.setdefault(p.inputs[:i] + p.inputs[i + 1:], []).append(p)
        varied = [g for g in groups.values() if len({p.inputs[i] for p in g}) > 1]
        if varied and all(len({(p.stats["Profit"], p.stats["Trades"]) for p in g}) == 1 for g in varied):
            out.append(name)
    return out


def describe(rep: Report, p: Pass) -> str:
    return ", ".join(f"{n}={v}" for n, v in zip(rep.input_names, p.inputs, strict=True))


def header(rep: Report, min_trades: int) -> None:
    n = len(rep.passes)
    profitable = sum(p.stats["Profit"] > 0 for p in rep.passes)
    distinct = len({(p.stats["Profit"], p.stats["Trades"]) for p in rep.passes})
    thin = sum(p.stats["Trades"] < min_trades for p in rep.passes)
    period = "forward period" if rep.is_forward else "back-test"
    print(f"{rep.title or 'optimisation'}: {n} passes, {distinct} distinct results")
    print(f"profitable in the {period}: {profitable} of {n} ({profitable / n:.0%}); "
          f"under {min_trades} trades: {thin} of {n}")


def show_plateau(rep: Report, top: int, min_trades: int, by: str) -> None:
    if rep.is_forward:
        raise ValueError("this is a forward export; use the 'forward' command (plateau needs the back-test export)")
    header(rep, min_trades)
    near = neighbours(rep)
    grid = math.prod(len({p.inputs[i] for p in rep.passes}) for i in range(len(rep.input_names))) or 1
    if len(rep.passes) < 0.9 * grid:
        print(f"tested {len(rep.passes)} of {grid} combinations seen (genetic search or a partial run): some neighbours "
              "were never tested")
    for name in idle_inputs(rep):
        print(f"input '{name}' never changed the result: check that the EA uses it, then stop optimising it")
    pool = [p for p in rep.passes if p.stats["Trades"] >= min_trades]
    if not pool:
        print(f"no pass has {min_trades} trades or more: nothing here is worth ranking; test a longer period")
        return
    pool.sort(key=lambda p: p.stats["Profit"] if by == "profit" or p.back is None else p.back, reverse=True)
    name = "profit" if by == "profit" else "optimisation result"
    print(f"\ntop {min(top, len(pool))} by {name} with at least {min_trades} trades:")
    print(f"{'pass':>6} {'result':>14} {'profit':>12} {'neighbours':>12} {'tested':>6} {'trades':>6} {'DD %':>6}  verdict")
    tally = {"SPIKE": 0, "plateau": 0}
    for p in pool[:top]:
        v, med = verdict(p, near[p.number])
        tally[v] = tally.get(v, 0) + 1
        result = "-" if p.back is None else format(p.back, ",.2f")
        print(f"{p.number:>6} {result:>14} {p.stats['Profit']:>12,.2f} {'-' if med is None else format(med, ',.2f'):>12} "
              f"{len(near[p.number]):>6} {p.stats['Trades']:>6.0f} {p.stats['Equity DD %']:>6.1f}  {v}")
        print(f"{'':>6} {describe(rep, p)}")
    print(f"\n{tally['plateau']} plateau, {tally['SPIKE']} spike. 'neighbours' is the median profit one step away in each "
          "input.")
    print("note: a plateau lowers the risk of curve fitting, it does not prove an edge; confirm on a forward period")


# ---------------------------------------------------------------- forward
def ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=xs.__getitem__)
    out, i = [0.0] * len(xs), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return out


def spearman(a: list[float], b: list[float]) -> float | None:
    """Rank correlation; None when one side has no variation."""
    ra, rb = ranks(a), ranks(b)
    ma, mb = statistics.fmean(ra), statistics.fmean(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb, strict=True))
    va, vb = sum((x - ma) ** 2 for x in ra), sum((y - mb) ** 2 for y in rb)
    return cov / math.sqrt(va * vb) if va and vb else None


def show_forward(rep: Report, top: int, min_trades: int) -> None:
    if not rep.is_forward:
        raise ValueError("this export has no forward columns; run the optimisation with Forward enabled and export the "
                         "Forward Results tab")
    header(rep, min_trades)
    both = [p for p in rep.passes if p.back is not None and p.forward is not None]
    if len(rep.passes) > len(both):
        print(f"{len(rep.passes) - len(both)} passes have an empty back or forward result and are left out")
    if len(both) < 10:
        raise ValueError("fewer than 10 passes with both results: too few to compare")
    rho = spearman([p.back for p in both], [p.forward for p in both])
    if rho is None:
        print("rank correlation back vs forward: not defined (all results are equal)")
    else:
        meaning = ("the back-test ranking did not carry over" if rho < 0.2 else
                   "weak link" if rho < 0.5 else "the ranking largely carried over")
        print(f"rank correlation back vs forward: {rho:+.2f} over {len(both)} passes ({meaning})")
    if len(rep.passes) >= PRESELECT_MIN:
        print("note: MT5 re-tests only the best passes forward (top 10%, or 25% after a genetic search, at least "
              f"{PRESELECT_MIN}), so this list may be pre-selected and the correlation is measured among the winners only")
    by_back = sorted(both, key=lambda p: p.back, reverse=True)
    place = {p.number: i for i, p in enumerate(sorted(both, key=lambda p: p.forward, reverse=True), 1)}
    k = max(5, len(both) // 10)
    won = sum(p.stats["Profit"] > 0 for p in by_back[:k])
    print(f"of the {k} best back-test passes, {won} made money in the forward period; median forward profit "
          f"{statistics.median(p.stats['Profit'] for p in by_back[:k]):,.2f} (all passes: "
          f"{statistics.median(p.stats['Profit'] for p in both):,.2f})")
    print(f"\ntop {min(top, len(both))} by back-test result:")
    print(f"{'pass':>6} {'back':>14} {'forward':>14} {'fwd rank':>9} {'fwd profit':>12} {'fwd trades':>10}")
    for p in by_back[:top]:
        flag = "  few trades" if p.stats["Trades"] < min_trades else ""
        print(f"{p.number:>6} {p.back:>14,.2f} {p.forward:>14,.2f} {place[p.number]:>5}/{len(both):<3} "
              f"{p.stats['Profit']:>12,.2f} {p.stats['Trades']:>10.0f}{flag}")
        print(f"{'':>6} {describe(rep, p)}")
    print("\nnote: picking the best FORWARD pass turns the forward period into training data; pick from the back-test, then "
          "check forward once")


# ---------------------------------------------------------------- self-test
def workbook(head: list[str], rows: list[list]) -> bytes:
    def cell(v) -> str:
        kind = "Number" if isinstance(v, (int, float)) and not isinstance(v, bool) else "String"
        return f'<Cell><Data ss:Type="{kind}">{str(v).lower() if isinstance(v, bool) else v}</Data></Cell>'
    body = "".join("<Row>" + "".join(map(cell, r)) + "</Row>" for r in [head, *rows])
    return ('<?xml version="1.0" encoding="UTF-8"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" '
            'xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"><DocumentProperties xmlns="urn:schemas-microsoft-com:'
            'office:office"><Title>EA EURUSD,H1</Title></DocumentProperties><Worksheet ss:Name="T"><Table>'
            f"{body}</Table></Worksheet></Workbook>").encode()


def self_test() -> None:
    head = ["Pass", "Result", *STATS, "Fast", "Slow", "Filter"]
    rows, n = [], 0
    for fast in (5, 10, 15, 20):
        for slow in (50, 100, 150):
            for flt in (True, False):
                profit = 100.0 + fast                     # smooth surface
                if (fast, slow, flt) == (10, 100, True):
                    profit = 5000.0                       # one lucky spike
                rows.append([n, 10000 + profit, profit, 1, 1.5, 1, 1, 0, 5.0, 60, fast, slow, flt])
                n += 1
    for r in rows:
        r[2] += r[11] / 10                                # Slow matters a little, Filter does not
    rep = parse(workbook(head, rows))
    assert rep.title == "EA EURUSD,H1" and rep.input_names == ["Fast", "Slow", "Filter"] and not rep.is_forward
    near = neighbours(rep)
    spike = next(p for p in rep.passes if p.stats["Profit"] > 5000)
    assert {p.inputs for p in near[spike.number]} == {("5", "100", "true"), ("15", "100", "true"), ("10", "50", "true"),
                                                      ("10", "150", "true")}
    assert verdict(spike, near[spike.number])[0] == "SPIKE"
    flat = next(p for p in rep.passes if p.inputs == ("20", "50", "false"))
    assert verdict(flat, near[flat.number])[0] == "plateau"
    assert verdict(flat, near[flat.number][:1])[0].startswith("unknown")
    same = parse(workbook(head, [[i, 1, 50.0, 1, 1, 1, 1, 0, 1, 40, f, s, True] for i, (f, s) in
                                 enumerate((f, s) for f in (1, 2) for s in (1, 2))]))
    assert idle_inputs(same) == ["Fast", "Slow"] and idle_inputs(rep) == []
    # review cases: idle inputs must not turn a spike into a plateau; duplicate input sets must not crash
    idle = parse(workbook(head, [[i, 1, 5000.0 if f == 15 else 50.0, 1, 1, 1, 1, 0, 1, 40, f, s, True] for i, (f, s) in
                                 enumerate((f, s) for f in (5, 10, 15, 20) for s in (1, 2, 3))]))
    best = next(p for p in idle.passes if p.stats["Profit"] == 5000)
    assert idle_inputs(idle) == ["Slow"] and verdict(best, neighbours(idle)[best.number])[0] == "SPIKE"
    twice = parse(workbook(head, [[i, 1, 10.0 * i, 1, 1, 1, 1, 0, 1, 40, f, 1, True] for i, f in enumerate([0.1, "0.10", 0.2])]))
    assert set(neighbours(twice)) == {0, 1, 2}
    assert ranks([10, 20, 20, 5]) == [2, 3.5, 3.5, 1]
    assert abs(spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1) < 1e-12 and spearman([1, 1], [1, 2]) is None
    assert abs(spearman([1, 2, 3, 4, 5], [5, 6, 7, 8, 7]) - 0.8207826816681233) < 1e-12     # scipy.stats.spearmanr
    fwd = parse(workbook(["Pass", "Forward Result", "Back Result", *STATS, "Fast"],
                         [[1, "", 10, 5.0, 1, 1, 1, 1, 0, 1, 40, 3], [2, 7, 9, 5.0, 1, 1, 1, 1, 0, 1, 40, 4]]))
    assert fwd.is_forward and fwd.passes[0].forward is None and fwd.passes[1].back == 9
    for bad in (b"<a/>", b"not xml", b'<!DOCTYPE a [<!ENTITY b "c">]><a/>', workbook(["Pass", "Gewinn"], [[1, 2]])):
        try:
            parse(bad)
        except ValueError:
            continue
        raise AssertionError(bad[:40])
    print("mt5_opt self-test passed")


def main() -> int:
    ap = argparse.ArgumentParser(description="MetaTrader 5 optimisation export analyser")
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    for name, text in (("plateau", "compare top passes with their neighbours"),
                       ("forward", "compare the back-test ranking with the forward period")):
        s = sub.add_parser(name, help=text)
        s.add_argument("file")
        s.add_argument("--top", type=int, default=10)
        s.add_argument("--min-trades", type=int, default=30)
        if name == "plateau":
            s.add_argument("--by", choices=("result", "profit"), default="result",
                           help="rank by the optimisation criterion (default) or by profit")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        return 0
    if not a.cmd:
        ap.print_help()
        return 2
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    try:
        if a.top < 1 or a.min_trades < 0:
            raise ValueError("--top must be at least 1 and --min-trades 0 or more")
        with open(a.file, "rb") as fh:
            rep = parse(fh.read())
        if a.cmd == "plateau":
            show_plateau(rep, a.top, a.min_trades, a.by)
        else:
            show_forward(rep, a.top, a.min_trades)
        return 0
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
