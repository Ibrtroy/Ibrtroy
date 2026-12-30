"""usage: PINETS_HOME=<dir with pinets> parity_check.py START END MINUTES
Runs the engine and the indicator on the same gold bars and compares every break, zone and signal. Exit code 1 on any difference."""
import json, os, subprocess, sys, tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "03_lab"))
import engine

start, end, tf = sys.argv[1], sys.argv[2], int(sys.argv[3])
m1 = engine.load("XAUUSDm", start, end)
b = engine.bars(m1, tf)
t = b.index.values.astype("datetime64[ms]").astype("int64")
with tempfile.TemporaryDirectory() as d:
    b.assign(time=t)[["time", "o", "h", "l", "c"]].to_csv(f"{d}/bars.csv", index=False)
    subprocess.run(["node", str(HERE / "parity_export.mjs"), f"{d}/bars.csv", f"{d}/ev.json", str(tf)], check=True)
    pine = json.loads(Path(f"{d}/ev.json").read_text())
ev = engine.detect(b, m1, tf)[1]
z = ev["zones"][ev["zones"].kind != "GOLD"].set_index("zid")
r = lambda x: round(float(x), 3)
mine = dict(
    breaks=Counter((int(t[x.t]), x.btype, x.d, r(x.level)) for x in ev["breaks"].itertuples()),
    zones=Counter((int(t[x.birth]), x.kind, x.d, r(x.top), r(x.bottom)) for x in z.itertuples()),
    flags=Counter((int(t[x.birth]), x.kind, r(x.top), x.sweep, x.btype, bool(x.hasFVG), bool(x.idm)) for x in z[z.kind.isin(["OB", "FVG"])].itertuples()),
    signals=Counter((int(t[x.bar]), z.kind[x.zid], z.d[x.zid], r(z.top[x.zid]), r(z.bottom[x.zid])) for x in ev["rej"].itertuples() if x.zid in z.index))
of = lambda e: [x for x in pine if x["e"] == e]
theirs = dict(
    breaks=Counter((x["time"], x["type"], x["dir"], r(x["pivot"])) for x in of("break")),
    zones=Counter((x["time"], x["kind"], x["dir"], r(x["top"]), r(x["bottom"])) for x in of("zone")),
    flags=Counter((x["time"], x["kind"], r(x["top"]), x["sweep"], x["type"], x["gap"], x["idm"]) for x in of("zone") if x["kind"] in ("OB", "FVG")),
    signals=Counter((x["time"], x["kind"], x["dir"], r(x["top"]), r(x["bottom"])) for x in of("signal")))
bad = 0
for k in mine:
    a, c = sum((mine[k] - theirs[k]).values()), sum((theirs[k] - mine[k]).values())
    bad += a + c
    print(f"{k}: engine {sum(mine[k].values())}, indicator {sum(theirs[k].values())}, only engine {a}, only indicator {c}")
sys.exit(bad > 0)
