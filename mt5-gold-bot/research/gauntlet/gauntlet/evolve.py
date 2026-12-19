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
from .spec import FAMILY_DEFAULTS, SEED_SWING_BASKET, spec_hash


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
    ledger.finish(tid, rep.furthest, rep.verdict, rep.score(), rep.z1_stats.get("sharpe", 0.0))
    return Member(spec, h, generation, rep.score(), rep.furthest, rep.verdict, rep,
                  (history or []) + [rep.furthest]), tid


def seeds() -> list[dict]:
    out = [copy.deepcopy(SEED_SWING_BASKET)]
    for fam, p in FAMILY_DEFAULTS.items():
        if fam == "swing_reversal":
            continue
        s = copy.deepcopy(SEED_SWING_BASKET)
        s["family"], s["params"] = fam, dict(p)
        out.append(s)
    return out


def evolve(zones, account, ledger, budget=300, children=4, pop_size=20, seed=0, log=print):
    rng = random.Random(seed)
    pop: list[Member] = []
    used = 0
    for s in seeds():
        if used >= budget:
            break
        m, tid = evaluate(s, zones, account, ledger, note="seed")
        pop.append(m)
        used += 1
        log(f"[seed] {s['family']:<15} {m.hash} -> {m.furthest} {m.verdict} score={m.score:.2f}")
    while used < budget and pop:
        k = min(3, len(pop))
        parent = max(rng.sample(pop, k), key=lambda x: x.score)
        blinded = doctor.blind(parent.report.results)
        props = doctor.propose(parent.spec, blinded, parent.report.z1_baskets, zones.z1, rng, parent.history)
        fresh = [p for p in props if not ledger.seen(spec_hash(p.spec))]
        if not fresh:
            from .spec import mutate
            fresh = [doctor.Proposal(mutate(parent.spec, "jitter", rng), "jitter (all proposals already tried)")]
        for p in fresh[:children]:
            if used >= budget:
                break
            if ledger.seen(spec_hash(p.spec)):  # two proposals in one batch can land on the same spec
                continue
            m, tid = evaluate(p.spec, zones, account, ledger, parent.hash, parent.generation + 1,
                              note=p.why, seed=rng.randrange(1 << 30), history=parent.history)
            ledger.diagnose(tid, f"parent {parent.hash} failed {parent.furthest}; change: {p.why}")
            used += 1
            pop.append(m)
            log(f"[g{m.generation}] {m.spec['family']:<15} {m.hash} <- {parent.hash} | {p.why[:70]} "
                f"-> {m.furthest} {m.verdict} score={m.score:.2f}")
        pop = sorted(pop, key=lambda x: x.score, reverse=True)[:pop_size]
    return sorted(pop, key=lambda x: x.score, reverse=True)
