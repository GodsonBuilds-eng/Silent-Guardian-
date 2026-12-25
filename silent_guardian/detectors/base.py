"""The detector plug-in contract.

A detector looks at the current situation (``DetectorContext``) and returns a
``Signal`` - or ``None`` when it has nothing to say. Register it with
``@register`` and it is picked up automatically. See FEATURES.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import cached_property
from typing import TYPE_CHECKING, Callable, ClassVar

from silent_guardian.geo import distance_to_points_m, haversine_m
from silent_guardian.memory.profile import STATIONARY_KMH, STAY_RADIUS_M, LifeProfile, Place
from silent_guardian.models import Incident, Signal, Telemetry

if TYPE_CHECKING:
    from silent_guardian.config import Settings


@dataclass
class DetectorContext:
    now: datetime
    profile: LifeProfile
    settings: "Settings"
    current: Telemetry | None                # None when the event is a heartbeat tick
    recent: list[Telemetry] = field(default_factory=list)   # last ~90 min, oldest first
    incident: Incident | None = None

    # ---- derived facts, computed once and shared by all detectors ----------
    @cached_property
    def latest(self) -> Telemetry | None:
        return self.current or (self.recent[-1] if self.recent else None)

    @cached_property
    def minutes_since_last_reading(self) -> float:
        if not self.latest:
            return float("inf")
        return (self.now - self.latest.ts).total_seconds() / 60

    @cached_property
    def place(self) -> Place | None:
        t = self.latest
        return self.profile.known_place_at((t.lat, t.lon)) if t else None

    @cached_property
    def at_home(self) -> bool:
        return self.place is not None and self.place.kind == "home"

    @cached_property
    def off_corridor_m(self) -> float:
        t = self.latest
        if not t:
            return 0.0
        return distance_to_points_m((t.lat, t.lon), self.profile.corridor)

    @cached_property
    def stationary_minutes(self) -> float:
        """How long the phone has been (nearly) still, up to the latest reading."""
        if not self.recent:
            return 0.0
        anchor = self.recent[-1]
        start = anchor
        for t in reversed(self.recent):
            if t.speed_kmh > STATIONARY_KMH or haversine_m((t.lat, t.lon), (anchor.lat, anchor.lon)) > STAY_RADIUS_M:
                break
            start = t
        return (anchor.ts - start.ts).total_seconds() / 60

    @cached_property
    def departed_today(self) -> bool:
        """Has the user left the origin during this commute window?"""
        return any(
            haversine_m((t.lat, t.lon), self.profile.origin.point) > self.profile.origin.radius_m
            for t in self.recent
        )

    def readings_since(self, minutes: float) -> list[Telemetry]:
        cutoff = self.now - timedelta(minutes=minutes)
        return [t for t in self.recent if t.ts >= cutoff]


class Detector:
    """Base class. Subclasses set ``name``/``weight`` and implement ``evaluate``."""

    name: ClassVar[str] = "detector"
    description: ClassVar[str] = ""
    weight: ClassVar[float] = 0.3
    polarity: ClassVar[int] = 1          # -1 for "innocent explanation" detectors
    runs_on_tick: ClassVar[bool] = False  # also evaluate on heartbeats with no new reading

    def evaluate(self, ctx: DetectorContext) -> Signal | None:  # pragma: no cover
        raise NotImplementedError

    def signal(self, score: float, reason: str, ruled_out: str | None = None, **evidence) -> Signal:
        return Signal(
            detector=self.name, score=max(0.0, min(1.0, score)), weight=self.weight,
            reason=reason, polarity=self.polarity, evidence=evidence, ruled_out=ruled_out,
        )


_REGISTRY: dict[str, type[Detector]] = {}


def register(cls: type[Detector]) -> type[Detector]:
    if cls.name in _REGISTRY and _REGISTRY[cls.name] is not cls:
        raise ValueError(f"Detector name already registered: {cls.name}")
    _REGISTRY[cls.name] = cls
    return cls


def registered() -> dict[str, type[Detector]]:
    return dict(_REGISTRY)


def build_detectors(disabled: list[str] | None = None) -> list[Detector]:
    disabled = set(disabled or [])
    return [cls() for name, cls in sorted(_REGISTRY.items()) if name not in disabled]


def ramp(value: float, start: float, full: float) -> float:
    """0 at ``start``, 1 at ``full``, linear in between."""
    if full == start:
        return 1.0 if value >= full else 0.0
    return max(0.0, min(1.0, (value - start) / (full - start)))


DetectorFactory = Callable[[], Detector]
