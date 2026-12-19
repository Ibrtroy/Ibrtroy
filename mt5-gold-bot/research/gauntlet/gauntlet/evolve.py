"""Evolution loop: gauntlet -> doctor -> children -> population -> lineage.

Every child is a recorded trial, so the Deflated Sharpe hurdle (G12) rises with
the number of attempts. Parents are chosen by tournament on the score
(furthest gate reached, then Z1 profit factor).
"""
from __future__ import annotations

import copy
import random
from dataclasses import dataclass, field

from . import doctor
from .gates import Gauntlet
from .spec import (FAMILY_BASKET, FAMILY_DEFAULTS, SEED_SWING_BASKET, TIMEFRAMES, lock_risk, mutate, retime, spec_hash,
                   tf_of)


@dataclass
class Member:
    spec: dict
    hash: str
    generation: int
    score: float
    furthest: str
    verdict: str
    report: object = None
    history: list = field(default_factory=list)


def evaluate(spec, zones, account, ledger, parent=None, generation=0, note="", seed=7, history=None):
    h = spec_hash(spec)
    tid = ledger.new_trial(spec, h, parent, generation, account["name"], note)
    g = Gauntlet(zones, account, ledger, tid, seed=seed)
    rep = g.run(spec)
    ledger.finish(tid, rep.furthest, rep.verdict, rep.score(), rep.z1_stats.get("sharpe", 0.0), rep.reason)
    return Member(spec, h, generation, rep.score(), rep.furthest, rep.verdict, rep,
                  (history or []) + [rep.furthest]), tid


def seeds(timeframes=TIMEFRAMES) -> list[dict]:
    """Every family on every timeframe, same basket and filters as the locked seed."""
    out = []
    for tf in timeframes:
        for fam, p in FAMILY_DEFAULTS.items():
            s = copy.deepcopy(SEED_SWING_BASKET)
            s["family"], s["params"] = fam, dict(p)
            fb = FAMILY_BASKET.get(fam, {})
            for k, v in fb.items():
                if k != "time_stop_minutes":
                    s["basket"][k] = v
            s = retime(s, tf) if tf != 1 else dict(s, tf=1)
            if "time_stop_minutes" in fb:
                s["basket"]["time_stop"] = max(1, fb["time_stop_minutes"] // tf)
            if fam == "session_drift":
                # the signal IS a clock time: a session filter would delete it. Sunday 23:15 = Monday's
                # Asian open, so weekday 6 is in.
                s["filters"]["session"] = [0, 24]
                s["filters"]["weekdays"] = [0, 1, 2, 3, 4, 6]
            out.append(s)
    return out


def evolve(zones, account, ledger, budget=300, children=4, pop_size=6, seed=0, log=print,
           timeframes=TIMEFRAMES):
    """Niched evolution (v1 spent 295 of 304 trials on one family).

    Each family keeps its own population of `pop_size`. Every round the family with the
    fewest trials so far gets the next parent, so each family gets roughly 1/5 of the
    budget (the plan's floor is 15%) whatever the scores say."""
    rng = random.Random(seed)
    fams = list(FAMILY_DEFAULTS)
    niche: dict[str, list[Member]] = {f: [] for f in fams}
    spent = {f: 0 for f in fams}
    used = 0

    def place(m):
        f = m.spec["family"]
        spent[f] += 1
        niche[f] = sorted(niche[f] + [m], key=lambda x: x.score, reverse=True)[:pop_size]

    queue = seeds(timeframes)
    rng.shuffle(queue)
    queue.sort(key=lambda s: fams.index(s["family"]))
    # interleave so a small budget still touches every family first
    by_f = {f: [q for q in queue if q["family"] == f] for f in fams}
    order = [by_f[f][i] for i in range(max(len(v) for v in by_f.values())) for f in fams if i < len(by_f[f])]
    for s in order:
        if used >= budget:
            break
        if ledger.seen(spec_hash(lock_risk(s, account))):
            continue
        m, tid = evaluate(lock_risk(s, account), zones, account, ledger, note="seed")
        place(m)
        used += 1
        log(f"[seed] {s['family']:<15} M{s.get('tf', 1):<3} {m.hash} -> {m.furthest} {m.verdict} "
            f"({m.report.reason}) score={m.score:.2f}")
    stale = 0
    while used < budget and stale < 50:
        fam = min(fams, key=lambda f: (spent[f], rng.random()))
        pool = niche[fam]
        if not pool:
            spent[fam] += 1  # nothing to breed here; do not block the others
            stale += 1
            continue
        parent = max(rng.sample(pool, min(3, len(pool))), key=lambda x: x.score)
        blinded = doctor.blind(parent.report.results)
        props = doctor.propose(parent.spec, blinded, parent.report.z1_baskets, zones.at(tf_of(parent.spec)).z1,
                               rng, parent.history)
        props = [doctor.Proposal(lock_risk(p.spec, account), p.why) for p in props]
        fresh = [p for p in props if not ledger.seen(spec_hash(p.spec))]
        tries = 0
        while not fresh and tries < 10:
            j = lock_risk(mutate(parent.spec, "jitter", rng), account)
            if not ledger.seen(spec_hash(j)):
                fresh = [doctor.Proposal(j, "jitter (all proposals already tried)")]
            tries += 1
        if not fresh:
            spent[fam] += 1
            stale += 1
            continue
        stale = 0
        for p in fresh[:children]:
            if used >= budget:
                break
            if ledger.seen(spec_hash(p.spec)):  # two proposals in one batch can land on the same spec
                continue
            m, tid = evaluate(p.spec, zones, account, ledger, parent.hash, parent.generation + 1,
                              note=p.why, seed=rng.randrange(1 << 30), history=parent.history)
            ledger.diagnose(tid, f"parent {parent.hash} failed {parent.furthest} ({parent.report.reason}); "
                                 f"change: {p.why}")
            used += 1
            place(m)
            log(f"[g{m.generation}] {m.spec['family']:<15} M{tf_of(m.spec):<3} {m.hash} <- {parent.hash} | "
                f"{p.why[:60]} -> {m.furthest} {m.verdict} ({m.report.reason}) score={m.score:.2f}")
    allm = [m for v in niche.values() for m in v]
    return sorted(allm, key=lambda x: x.score, reverse=True)
