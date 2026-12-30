"""PREREG patterns P01..P19 and the one-open-trade rule."""
import numpy as np


def _ob(x, btype="MSS"):
    return (x.kind == "OB") & (x.btype == btype)


def _swept(x, bit=31):
    return (x.sweep & bit) != 0


def _london(x):
    return x.hour.between(2, 4)


def _new_york(x):
    return x.hour.between(8, 10)


PATTERNS = {
    "P01": lambda x: _ob(x),
    "P02": lambda x: _ob(x) & _swept(x),
    "P03": lambda x: _ob(x) & _swept(x, 2),
    "P04": lambda x: _ob(x) & _swept(x) & x.hasFVG,
    "P05": lambda x: (x.kind == "FVG") & (x.btype == "MSS") & _swept(x),
    "P06": lambda x: _ob(x) & _swept(x) & x.idm,
    "P07": lambda x: _ob(x) & (x.crt == x.d),
    "P08": lambda x: _ob(x) & x.second,
    "P09": lambda x: _ob(x, "BOS"),
    "P10": lambda x: x.kind == "BB",
    "P11": lambda x: x.kind == "IFVG",
    "P12": lambda x: (x.kind == "FVG") & (x.btype == "MSS") & x["eq"],  # x.eq would be the pandas method
    "P13": lambda x: x.kind == "GOLD",
    "P14": lambda x: (x.kind == "OB") & (x.dbias == x.d),
    "P15": lambda x: _ob(x) & _swept(x, 4) & _london(x),
    "P16": lambda x: _ob(x) & _swept(x) & _new_york(x),
    "P17": lambda x: _ob(x) & _swept(x) & x.hasFVG & x.disc & (x.htf == x.d) & (_london(x) | _new_york(x)),
    "P18": lambda x: _ob(x) & _swept(x) & x.in15,  # 1m runs only
    "P19": lambda x: (x.kind == "OB") & x.disc,
}
OPP = {"P03": "OPP_PD", "P07": "OPP_CRT", "P15": "OPP_ASIA"}


def cell_trades(trades, pattern, entry, stop, target):
    """Trades of one cell of one market and timeframe, one open at a time."""
    if target == "OPP":
        target = OPP[pattern]
    r, out = f"R_{stop}_{target}", f"x_{stop}_{target}"
    x = trades[PATTERNS[pattern](trades) & (trades.entry == entry) & trades[r].notna()]
    x = x.sort_values(["row", "zid"], kind="stable")
    keep = np.zeros(len(x), bool)
    free = None
    for i, (start, stop_at) in enumerate(zip(x.t_entry.values, x[out].values)):
        if free is None or start > free:
            keep[i], free = True, stop_at
    return x[keep]
