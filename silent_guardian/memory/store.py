"""Long-term memory: a local SQLite database.

Holds raw telemetry, the learned life profile, incidents and the agent's
decision log. Nothing leaves the device unless an alert is sent.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from silent_guardian.models import Assessment, Incident, IncidentStatus, Telemetry

SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry (
    user TEXT NOT NULL,
    ts TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    speed_kmh REAL,
    battery REAL,
    accuracy_m REAL,
    label TEXT,
    source TEXT
);
CREATE INDEX IF NOT EXISTS ix_telemetry_user_ts ON telemetry(user, ts);

CREATE TABLE IF NOT EXISTS profiles (
    user TEXT PRIMARY KEY,
    learned_at TEXT NOT NULL,
    body TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    user TEXT NOT NULL,
    status TEXT NOT NULL,
    opened_at TEXT NOT NULL,
    body TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decisions (
    user TEXT NOT NULL,
    ts TEXT NOT NULL,
    decision TEXT NOT NULL,
    score REAL NOT NULL,
    reasons TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class MemoryStore:
    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)

    # ------------------------------------------------------------------ telemetry
    def add_telemetry(self, user: str, t: Telemetry) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO telemetry VALUES (?,?,?,?,?,?,?,?,?)",
                (user, t.ts.isoformat(), t.lat, t.lon, t.speed_kmh, t.battery,
                 t.accuracy_m, t.label, t.source),
            )

    def add_many(self, user: str, items: list[Telemetry]) -> None:
        with self._lock, self._db:
            self._db.executemany(
                "INSERT INTO telemetry VALUES (?,?,?,?,?,?,?,?,?)",
                [(user, t.ts.isoformat(), t.lat, t.lon, t.speed_kmh, t.battery,
                  t.accuracy_m, t.label, t.source) for t in items],
            )

    def telemetry(self, user: str, since: datetime | None = None,
                  until: datetime | None = None) -> list[Telemetry]:
        q = "SELECT * FROM telemetry WHERE user = ?"
        args: list[Any] = [user]
        if since:
            q += " AND ts >= ?"
            args.append(since.isoformat())
        if until:
            q += " AND ts <= ?"
            args.append(until.isoformat())
        q += " ORDER BY ts"
        with self._lock:
            rows = self._db.execute(q, args).fetchall()
        return [self._row_to_telemetry(r) for r in rows]

    def last_telemetry(self, user: str, before: datetime | None = None) -> Telemetry | None:
        q = "SELECT * FROM telemetry WHERE user = ?"
        args: list[Any] = [user]
        if before:
            q += " AND ts <= ?"
            args.append(before.isoformat())
        q += " ORDER BY ts DESC LIMIT 1"
        with self._lock:
            row = self._db.execute(q, args).fetchone()
        return self._row_to_telemetry(row) if row else None

    def iter_days(self, user: str) -> Iterator[tuple[str, list[Telemetry]]]:
        """Yield (YYYY-MM-DD, readings) for each day of stored history."""
        by_day: dict[str, list[Telemetry]] = {}
        for t in self.telemetry(user):
            by_day.setdefault(t.ts.date().isoformat(), []).append(t)
        yield from sorted(by_day.items())

    @staticmethod
    def _row_to_telemetry(r: sqlite3.Row) -> Telemetry:
        return Telemetry(
            ts=datetime.fromisoformat(r["ts"]), lat=r["lat"], lon=r["lon"],
            speed_kmh=r["speed_kmh"] or 0.0, battery=r["battery"] if r["battery"] is not None else 100.0,
            accuracy_m=r["accuracy_m"] or 15.0, label=r["label"], source=r["source"] or "",
        )

    # ------------------------------------------------------------------ profile
    def save_profile(self, user: str, body: dict[str, Any]) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO profiles VALUES (?,?,?)",
                (user, datetime.now().isoformat(), json.dumps(body)),
            )

    def load_profile(self, user: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT body FROM profiles WHERE user = ?", (user,)).fetchone()
        return json.loads(row["body"]) if row else None

    # ------------------------------------------------------------------ incidents
    def save_incident(self, inc: Incident) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO incidents VALUES (?,?,?,?,?)",
                (inc.id, inc.user, inc.status.value, inc.opened_at.isoformat(),
                 json.dumps(inc.to_dict())),
            )

    def get_incident(self, incident_id: str) -> Incident | None:
        with self._lock:
            row = self._db.execute("SELECT body FROM incidents WHERE id = ?", (incident_id,)).fetchone()
        return Incident.from_dict(json.loads(row["body"])) if row else None

    def open_incident(self, user: str) -> Incident | None:
        with self._lock:
            row = self._db.execute(
                "SELECT body FROM incidents WHERE user = ? AND status = ? ORDER BY opened_at DESC LIMIT 1",
                (user, IncidentStatus.OPEN.value),
            ).fetchone()
        return Incident.from_dict(json.loads(row["body"])) if row else None

    def incidents(self, user: str | None = None) -> list[Incident]:
        q, args = "SELECT body FROM incidents", []
        if user:
            q, args = q + " WHERE user = ?", [user]
        with self._lock:
            rows = self._db.execute(q + " ORDER BY opened_at DESC", args).fetchall()
        return [Incident.from_dict(json.loads(r["body"])) for r in rows]

    # ------------------------------------------------------------------ decisions
    def log_decision(self, user: str, a: Assessment) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO decisions VALUES (?,?,?,?,?)",
                (user, a.ts.isoformat(), a.decision.value, a.score, json.dumps(a.reasons)),
            )

    def recent_decisions(self, user: str, limit: int = 10) -> list[tuple[str, float]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT decision, score FROM decisions WHERE user = ? ORDER BY ts DESC LIMIT ?",
                (user, limit),
            ).fetchall()
        return [(r["decision"], r["score"]) for r in rows]

    # ------------------------------------------------------------------ key/value
    def get(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set(self, key: str, value: str) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, value))

    def clear_runtime_state(self, user: str) -> None:
        """Forget decisions/incidents but keep learned history (used between demo scenes)."""
        with self._lock, self._db:
            self._db.execute("DELETE FROM decisions WHERE user = ?", (user,))

    def close(self) -> None:
        with self._lock:
            self._db.close()
