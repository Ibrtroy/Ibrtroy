"""SQLite ledger: every trial, gate result, diagnosis and zone access is recorded.

The trial count feeds the Deflated Sharpe gate, so every extra attempt makes the
bar higher. The holdout is opened only via `exam()`, once per spec hash.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "gauntlet.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS trials(
  id INTEGER PRIMARY KEY, hash TEXT, parent TEXT, generation INT, spec TEXT,
  account TEXT, created TEXT, furthest_gate TEXT, verdict TEXT, score REAL,
  sharpe REAL, note TEXT);
CREATE TABLE IF NOT EXISTS gates(
  trial_id INT, gate TEXT, passed INT, metrics TEXT);
CREATE TABLE IF NOT EXISTS diagnoses(
  trial_id INT, created TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS zone_access(
  trial_id INT, zone TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS holdout_access(
  hash TEXT, created TEXT, fingerprint TEXT, result TEXT);
"""


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


class Ledger:
    def __init__(self, path: Path | str = DB):
        self.path = Path(path)
        self.db = sqlite3.connect(self.path)
        self.db.executescript(SCHEMA)
        cols = [r[1] for r in self.db.execute("PRAGMA table_info(trials)")]
        if "reason" not in cols:  # v2: one reason code per dead trial
            self.db.execute("ALTER TABLE trials ADD COLUMN reason TEXT")
            self.db.commit()

    def new_trial(self, spec: dict, h: str, parent: str | None, generation: int, account: str,
                  note: str = "") -> int:
        cur = self.db.execute(
            "INSERT INTO trials(hash,parent,generation,spec,account,created,note) VALUES(?,?,?,?,?,?,?)",
            (h, parent, generation, json.dumps(spec, sort_keys=True), account, now(), note))
        self.db.commit()
        return cur.lastrowid

    def gate(self, trial_id: int, gate: str, passed: bool, metrics: dict) -> None:
        self.db.execute("INSERT INTO gates VALUES(?,?,?,?)",
                        (trial_id, gate, int(passed), json.dumps(metrics, default=float)))
        self.db.commit()

    def access(self, trial_id: int, zone: str) -> None:
        self.db.execute("INSERT INTO zone_access VALUES(?,?,?)", (trial_id, zone, now()))
        self.db.commit()

    def finish(self, trial_id: int, furthest: str, verdict: str, score: float, sharpe: float,
               reason: str = "") -> None:
        self.db.execute("UPDATE trials SET furthest_gate=?, verdict=?, score=?, sharpe=?, reason=? WHERE id=?",
                        (furthest, verdict, score, sharpe, reason, trial_id))
        self.db.commit()

    def funnel(self, since_id: int = 0) -> dict:
        """How many trials died at each gate and why (the Logger view)."""
        rows = self.db.execute("SELECT furthest_gate, COALESCE(reason,''), spec FROM trials WHERE id>?",
                               (since_id,)).fetchall()
        by_gate, by_reason, by_family = {}, {}, {}
        for g, r, sp in rows:
            by_gate[g] = by_gate.get(g, 0) + 1
            by_reason[r or "unrecorded"] = by_reason.get(r or "unrecorded", 0) + 1
            spd = json.loads(sp)
            key = f"{spd['family']}@M{spd.get('tf', 1)}"
            by_family[key] = by_family.get(key, 0) + 1
        return {"trials": len(rows), "furthest_gate": by_gate, "reason": by_reason, "family_tf": by_family}

    def diagnose(self, trial_id: int, text: str) -> None:
        self.db.execute("INSERT INTO diagnoses VALUES(?,?,?)", (trial_id, now(), text))
        self.db.commit()

    def n_trials(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM trials").fetchone()[0]

    def sharpe_variance(self) -> float | None:
        rows = [r[0] for r in self.db.execute("SELECT sharpe FROM trials WHERE sharpe IS NOT NULL")]
        if len(rows) < 5:
            return None
        m = sum(rows) / len(rows)
        return sum((x - m) ** 2 for x in rows) / (len(rows) - 1)

    def seen(self, h: str) -> bool:
        return self.db.execute("SELECT 1 FROM trials WHERE hash=? LIMIT 1", (h,)).fetchone() is not None

    def zone_counts(self) -> dict:
        return dict(self.db.execute("SELECT zone, COUNT(*) FROM zone_access GROUP BY zone").fetchall())

    def trials(self) -> list[dict]:
        cols = [d[1] for d in self.db.execute("PRAGMA table_info(trials)")]
        return [dict(zip(cols, r)) for r in self.db.execute("SELECT * FROM trials ORDER BY id")]

    def gate_rows(self, trial_id: int) -> list[dict]:
        return [{"gate": g, "passed": bool(p), "metrics": json.loads(m)} for g, p, m in
                self.db.execute("SELECT gate,passed,metrics FROM gates WHERE trial_id=?", (trial_id,))]

    # ---------------------------------------------------------------- holdout
    def exam_used(self, h: str) -> bool:
        return self.db.execute("SELECT 1 FROM holdout_access WHERE hash=?", (h,)).fetchone() is not None

    def record_exam(self, h: str, fingerprint: str, result: dict) -> None:
        if self.exam_used(h):
            raise PermissionError(f"holdout already used for spec {h}")
        self.db.execute("INSERT INTO holdout_access VALUES(?,?,?,?)",
                        (h, now(), fingerprint, json.dumps(result, default=float)))
        self.db.commit()

    def export_jsonl(self, path: Path) -> None:
        with open(path, "w") as f:
            for t in self.trials():
                t["gates"] = self.gate_rows(t["id"])
                f.write(json.dumps(t, default=float) + "\n")
