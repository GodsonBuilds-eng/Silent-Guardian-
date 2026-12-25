"""Core data types shared by every part of Silent Guardian.

Everything here is a plain dataclass so it can be logged, stored in SQLite as
JSON and passed through the LangGraph state without surprises.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class Decision(str, Enum):
    """What the agent concluded about the latest observation."""

    SAFE = "SAFE"      # matches normal life
    WATCH = "WATCH"    # unusual, keep a closer eye
    ALERT = "ALERT"    # act now: notify trusted contacts


class IncidentStatus(str, Enum):
    OPEN = "OPEN"              # contacts alerted, waiting for verification
    CANCELLED = "CANCELLED"    # user sent the safe word
    ESCALATED = "ESCALATED"    # a trusted contact replied YES -> authorities notified
    DURESS = "DURESS"          # user sent the duress word (looks cancelled, is escalated)
    RESOLVED = "RESOLVED"      # a trusted contact confirmed the user is safe


@dataclass
class Telemetry:
    """One reading from the user's phone (real or simulated).

    ``label`` is an optional reverse-geocoded place name ("Oyigbo Road").
    """

    ts: datetime
    lat: float
    lon: float
    speed_kmh: float = 0.0
    battery: float = 100.0
    accuracy_m: float = 15.0
    label: str | None = None
    source: str = "sim"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["ts"] = self.ts.isoformat()
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Telemetry":
        d = dict(d)
        ts = d["ts"]
        d["ts"] = ts if isinstance(ts, datetime) else datetime.fromisoformat(ts)
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)


@dataclass
class Signal:
    """Evidence produced by one detector.

    polarity +1 = makes the situation look *more* dangerous.
    polarity -1 = an innocent explanation (traffic, market) that lowers risk.
    ``score`` is the detector's confidence in [0, 1]; ``weight`` is how much
    that kind of evidence matters. A suppressor with score 0 still reports
    what it ruled out via ``ruled_out``.
    """

    detector: str
    score: float
    weight: float
    reason: str
    polarity: int = 1
    evidence: dict[str, Any] = field(default_factory=dict)
    ruled_out: str | None = None

    @property
    def strength(self) -> float:
        return max(0.0, min(1.0, self.score)) * max(0.0, min(1.0, self.weight))


@dataclass
class Assessment:
    """The agent's reasoning for one observation."""

    ts: datetime
    score: float                       # 0..1 abnormality
    decision: Decision
    reasons: list[str]
    ruled_out: list[str]
    signals: list[Signal]
    raw_score: float = 0.0             # before innocent explanations were applied

    @property
    def percent(self) -> int:
        return int(round(self.score * 100))


@dataclass
class Contact:
    name: str
    address: str                       # e.g. "whatsapp:+234800..."
    role: str = "trusted"              # trusted | user | authority

    @property
    def masked(self) -> str:
        return mask_address(self.address)


@dataclass
class Incident:
    id: str
    user: str
    opened_at: datetime
    status: IncidentStatus
    score: float
    reasons: list[str]
    ruled_out: list[str]
    last_location: dict[str, Any]
    timeline_key: str                  # per-incident Fernet key (only lives in the link)
    timeline_url: str
    events: list[dict[str, Any]] = field(default_factory=list)
    closed_at: datetime | None = None
    last_update_at: datetime | None = None

    def log(self, ts: datetime, kind: str, detail: str) -> None:
        self.events.append({"ts": ts.isoformat(), "kind": kind, "detail": detail})

    @property
    def is_open(self) -> bool:
        return self.status == IncidentStatus.OPEN

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["opened_at"] = self.opened_at.isoformat()
        d["closed_at"] = self.closed_at.isoformat() if self.closed_at else None
        d["last_update_at"] = self.last_update_at.isoformat() if self.last_update_at else None
        d["status"] = self.status.value
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Incident":
        d = dict(d)
        d["opened_at"] = datetime.fromisoformat(d["opened_at"])
        d["closed_at"] = datetime.fromisoformat(d["closed_at"]) if d.get("closed_at") else None
        d["last_update_at"] = (
            datetime.fromisoformat(d["last_update_at"]) if d.get("last_update_at") else None
        )
        d["status"] = IncidentStatus(d["status"])
        return cls(**d)


@dataclass
class Delivery:
    """Result of handing one message to one channel."""

    channel: str
    recipient: str
    ok: bool
    detail: str = ""


def mask_address(address: str) -> str:
    """Hide most digits of a phone number for logs: whatsapp:+234******0001."""
    prefix, _, number = address.rpartition(":")
    if len(number) <= 6:
        return address
    masked = number[:4] + "*" * (len(number) - 8) + number[-4:]
    return f"{prefix}:{masked}" if prefix else masked
