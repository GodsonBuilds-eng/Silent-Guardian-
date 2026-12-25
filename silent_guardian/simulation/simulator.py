"""A minute-by-minute phone simulator.

``simulate_day`` returns a list of ``(kind, payload)`` events where kind is
"telemetry" (payload: Telemetry) or "tick" (payload: datetime, emitted when the
phone is silent). Scenarios:

normal   - the usual commute (some days include a market stop)
market   - a long market visit: unusual stop, but at a known place
traffic  - a long crawl on the usual road: late, but clearly traffic
danger   - taken off-route at speed, held still, battery drained, phone killed
phone_off- phone dies on the usual road (tests "silence" without other evidence)
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Iterator

from silent_guardian.geo import LatLon, haversine_m, offset_m, point_along, polyline_length_m
from silent_guardian.models import Telemetry
from silent_guardian.simulation.routes import OYIGBO, World

SCENARIOS = ("normal", "market", "traffic", "danger", "phone_off")
Event = tuple[str, object]


@dataclass
class _Phone:
    world: World
    rng: random.Random
    ts: datetime
    pos: LatLon
    battery: float
    events: list[Event]
    silent: bool = False

    def emit(self, speed: float, label: str | None, drain: float, noise_m: float = 10.0) -> None:
        self.battery = max(1.0, self.battery - drain)
        if self.silent:
            self.events.append(("tick", self.ts))
        else:
            lat, lon = offset_m(self.pos, self.rng.gauss(0, noise_m), self.rng.gauss(0, noise_m))
            self.events.append(("telemetry", Telemetry(
                ts=self.ts, lat=lat, lon=lon, speed_kmh=max(0.0, speed),
                battery=round(self.battery, 1), accuracy_m=noise_m, label=label, source="sim",
            )))
        self.ts += timedelta(minutes=1)

    def stay(self, minutes: int, label: str | None, drain: float = 0.03) -> None:
        for _ in range(max(0, minutes)):
            self.emit(0.0, label, drain, noise_m=6.0)

    def travel(self, line: list[LatLon], labels: list[str], kmh_mean: float, kmh_sd: float,
               start_m: float = 0.0, end_m: float | None = None, drain: float = 0.07,
               junction_stops: int = 0) -> None:
        length = polyline_length_m(line)
        end_m = length if end_m is None else min(end_m, length)
        stops = sorted(self.rng.uniform(start_m + 300, max(start_m + 301, end_m - 300))
                       for _ in range(junction_stops))
        d = start_m
        while d < end_m:
            if stops and d >= stops[0]:
                stops.pop(0)
                self.stay(self.rng.randint(2, 4), _label_at(line, labels, d), drain=0.05)
                continue
            speed = max(3.0, self.rng.gauss(kmh_mean, kmh_sd))
            d = min(end_m, d + speed * 1000 / 60)
            self.pos = point_along(line, d)
            self.emit(speed, _label_at(line, labels, d), drain)


def _label_at(line: list[LatLon], labels: list[str], d: float) -> str:
    acc = 0.0
    for i in range(len(line) - 1):
        seg = haversine_m(line[i], line[i + 1])
        if d <= acc + seg:
            return labels[i + 1] if d > acc + seg * 0.5 else labels[i]
        acc += seg
    return labels[-1]


def simulate_day(day: date, scenario: str = "normal", seed: int | None = None,
                 world: World = OYIGBO, market: bool | None = None) -> list[Event]:
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario {scenario!r}; choose from {SCENARIOS}")
    rng = random.Random(seed if seed is not None else day.toordinal())
    w = world
    line = [p.point for p in w.route]
    labels = [p.label for p in w.route]
    start = datetime.combine(day, time(16, 30))
    battery = rng.gauss(45, 2) if scenario == "danger" else rng.gauss(80, 5)
    ph = _Phone(w, rng, start, w.origin.point, battery, [])

    depart = datetime.combine(day, time(17, 0)) + timedelta(minutes=rng.gauss(0, 4))
    ph.stay(int((depart - start).total_seconds() // 60), w.origin.label)

    market = bool(market)
    stop_at = w.habitual_stop_at_m
    road = lambda a, b, **kw: ph.travel(line, labels, 10.5, 2.0, a, b, **kw)  # noqa: E731

    if scenario == "danger":
        road(0, w.diverge_at_m, junction_stops=1)
        path = [ph.pos, *[p.point for p in w.danger_path]]
        path_labels = ["Unknown road", *[p.label for p in w.danger_path]]
        ph.travel(path, path_labels, 45, 4, drain=0.08)
        ph.stay(5, w.danger_path[-1].label, drain=0.3)
        for _ in range(22):  # held still; phone screen / GPS hammered -> battery collapses
            ph.emit(0.0, w.danger_path[-1].label, drain=1.5, noise_m=6.0)
        ph.silent = True  # phone switched off
    elif scenario == "phone_off":
        road(0, w.diverge_at_m, junction_stops=1)
        ph.silent = True
    elif scenario == "traffic":
        road(0, stop_at - 3000, junction_stops=1)
        ph.travel(line, labels, 4.0, 1.0, stop_at - 3000, stop_at + 1000)  # ~1 hour crawl
        road(stop_at + 1000, None)
    else:
        road(0, stop_at, junction_stops=1)
        if scenario == "market":
            ph.stay(22, w.habitual_stop.label)
        elif market:
            ph.stay(int(rng.gauss(15, 2)), w.habitual_stop.label)
        road(stop_at, None, junction_stops=1)

    end = datetime.combine(day, time(18, 45))
    if not ph.silent:
        ph.pos = w.home.point if scenario != "danger" else ph.pos
    while ph.ts <= end:
        if ph.silent:
            ph.emit(0.0, None, 0.0)
        else:
            ph.stay(1, w.home.label)
    return ph.events


def learning_days(n: int = 14, first_day: date = date(2026, 12, 1), world: World = OYIGBO,
                  seed: int = 7) -> Iterator[tuple[date, list[Event]]]:
    """N ordinary days; the market is visited on days 3, 6, 10 and 13."""
    market_days = {3, 6, 10, 13}
    for i in range(n):
        d = first_day + timedelta(days=i)
        yield d, simulate_day(d, "normal", seed=seed * 1000 + i, world=world, market=(i + 1) in market_days)


def telemetry_only(events: list[Event]) -> list[Telemetry]:
    return [p for k, p in events if k == "telemetry"]  # type: ignore[misc]
