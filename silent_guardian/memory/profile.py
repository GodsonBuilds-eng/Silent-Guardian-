"""Learning "normal life" from history.

Given N days of phone telemetry the learner extracts:

* where the day starts (origin, e.g. the farm) and ends (home)
* the usual route, as a corridor of points plus a tolerance width
* usual departure / arrival times (mean and spread)
* places the user habitually stops at (the market) and how long they stay
* how long ordinary stops on the road last (traffic, junctions)
* normal speeds and normal battery drain

The result is a ``LifeProfile`` that detectors compare live readings against.
"""

from __future__ import annotations

import statistics
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Iterable, Sequence

from silent_guardian.geo import LatLon, centroid, haversine_m
from silent_guardian.models import Telemetry

STATIONARY_KMH = 2.0
STAY_RADIUS_M = 80.0
MIN_STAY_MIN = 3.0
PLACE_MERGE_M = 150.0


def minutes_of_day(ts: datetime) -> float:
    return ts.hour * 60 + ts.minute + ts.second / 60


def fmt_minutes(m: float) -> str:
    m = int(round(m)) % (24 * 60)
    h, mm = divmod(m, 60)
    suffix = "am" if h < 12 else "pm"
    return f"{(h % 12) or 12}:{mm:02d}{suffix}"


def _percentile(values: Sequence[float], q: float, default: float = 0.0) -> float:
    if not values:
        return default
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def _std(values: Sequence[float], floor: float) -> float:
    return max(floor, statistics.pstdev(values)) if len(values) > 1 else floor


@dataclass
class Stay:
    start: datetime
    end: datetime
    lat: float
    lon: float
    labels: list[str] = field(default_factory=list)

    @property
    def minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60

    @property
    def point(self) -> LatLon:
        return self.lat, self.lon


@dataclass
class Place:
    name: str
    lat: float
    lon: float
    kind: str = "stop"           # origin | home | stop
    radius_m: float = 150.0
    days_seen: int = 0
    median_stay_min: float = 0.0
    max_stay_min: float = 0.0

    @property
    def point(self) -> LatLon:
        return self.lat, self.lon


@dataclass
class LifeProfile:
    user: str
    days_learned: int
    learned_from: str
    learned_to: str
    origin: Place
    home: Place
    places: list[Place]
    route: list[LatLon]
    corridor: list[LatLon]
    corridor_width_m: float
    depart_mean_min: float
    depart_std_min: float
    arrive_mean_min: float
    arrive_std_min: float
    commute_mean_min: float
    speed_p50: float
    speed_p95: float
    speed_max: float
    max_road_stop_min: float
    battery_drain_mean: float     # % per hour while commuting
    battery_drain_std: float
    route_labels: list[str] = field(default_factory=list)

    # ------------------------------------------------------------------ helpers
    @property
    def window_start_min(self) -> float:
        return self.depart_mean_min - max(30.0, 3 * self.depart_std_min)

    @property
    def window_end_min(self) -> float:
        return self.arrive_mean_min + max(90.0, 4 * self.arrive_std_min)

    def in_commute_window(self, ts: datetime) -> bool:
        return self.window_start_min <= minutes_of_day(ts) <= self.window_end_min

    def known_place_at(self, p: LatLon) -> Place | None:
        best, best_d = None, float("inf")
        for place in [self.origin, self.home, *self.places]:
            d = haversine_m(p, place.point)
            if d <= place.radius_m and d < best_d:
                best, best_d = place, d
        return best

    def describe(self) -> list[str]:
        road = " -> ".join([self.origin.name, *self.route_labels, self.home.name])
        lines = [
            f"Normal route: {road}",
            f"Leaves {self.origin.name} ~{fmt_minutes(self.depart_mean_min)} "
            f"(+/-{self.depart_std_min:.0f} min), arrives {self.home.name} "
            f"~{fmt_minutes(self.arrive_mean_min)} (+/-{self.arrive_std_min:.0f} min)",
            f"Commute takes ~{self.commute_mean_min:.0f} min; route corridor "
            f"+/-{self.corridor_width_m:.0f} m ({len(self.corridor)} learned points)",
            f"Speeds: typical {self.speed_p50:.0f} km/h, 95th pct {self.speed_p95:.0f} km/h, "
            f"max ever {self.speed_max:.0f} km/h",
            f"Ordinary road stops last up to {self.max_road_stop_min:.0f} min (traffic, junctions)",
            f"Battery drain on the way home: {self.battery_drain_mean:.1f} %/h "
            f"(+/-{self.battery_drain_std:.1f})",
        ]
        for p in self.places:
            lines.append(
                f"Habitual stop: {p.name} - seen {p.days_seen} of {self.days_learned} days, "
                f"usually {p.median_stay_min:.0f} min (max {p.max_stay_min:.0f})"
            )
        return lines

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "LifeProfile":
        d = dict(d)
        d["origin"] = Place(**d["origin"])
        d["home"] = Place(**d["home"])
        d["places"] = [Place(**p) for p in d["places"]]
        d["route"] = [tuple(p) for p in d["route"]]
        d["corridor"] = [tuple(p) for p in d["corridor"]]
        return cls(**d)


# ---------------------------------------------------------------------- learning
def find_stays(readings: Sequence[Telemetry]) -> list[Stay]:
    """Group consecutive stationary readings into stays of >= MIN_STAY_MIN."""
    stays: list[Stay] = []
    group: list[Telemetry] = []

    def flush() -> None:
        if len(group) >= 2:
            minutes = (group[-1].ts - group[0].ts).total_seconds() / 60
            if minutes >= MIN_STAY_MIN:
                lat, lon = centroid([(g.lat, g.lon) for g in group])
                stays.append(Stay(group[0].ts, group[-1].ts, lat, lon,
                                  [g.label for g in group if g.label]))

    for t in readings:
        if t.speed_kmh <= STATIONARY_KMH and (
            not group or haversine_m((t.lat, t.lon), (group[0].lat, group[0].lon)) <= STAY_RADIUS_M
        ):
            group.append(t)
        else:
            flush()
            group = [t] if t.speed_kmh <= STATIONARY_KMH else []
    flush()
    return stays


def _common_label(labels: Iterable[str], fallback: str) -> str:
    labels = [l for l in labels if l]
    return statistics.mode(labels) if labels else fallback


def _downsample(points: Iterable[LatLon], grid_deg: float = 0.0003) -> list[LatLon]:
    """De-duplicate points onto a ~30 m grid, preserving order."""
    seen: set[tuple[int, int]] = set()
    out: list[LatLon] = []
    for lat, lon in points:
        key = (round(lat / grid_deg), round(lon / grid_deg))
        if key not in seen:
            seen.add(key)
            out.append((lat, lon))
    return out


def learn_profile(user: str, days: dict[str, list[Telemetry]]) -> LifeProfile:
    """Build a LifeProfile from {date: readings}. Days without a commute are skipped."""
    origins: list[Stay] = []
    homes: list[Stay] = []
    mid_stays: list[tuple[str, Stay]] = []
    commutes: list[tuple[str, list[Telemetry]]] = []
    departs, arrives, durations, drains = [], [], [], []

    for day, readings in sorted(days.items()):
        readings = sorted(readings, key=lambda t: t.ts)
        stays = find_stays(readings)
        if len(stays) < 2:
            continue
        origin, home = stays[0], stays[-1]
        if haversine_m(origin.point, home.point) < 500:
            continue  # stayed put all day: no commute to learn from
        commute = [t for t in readings if origin.end <= t.ts <= home.start]
        if len(commute) < 3:
            continue
        origins.append(origin)
        homes.append(home)
        mid_stays.extend((day, s) for s in stays[1:-1])
        commutes.append((day, commute))
        departs.append(minutes_of_day(origin.end))
        arrives.append(minutes_of_day(home.start))
        mins = (home.start - origin.end).total_seconds() / 60
        durations.append(mins)
        if mins > 0:
            drains.append((commute[0].battery - commute[-1].battery) / (mins / 60))

    if not commutes:
        raise ValueError("Not enough history to learn a routine (need days with a commute).")

    origin_place = Place(
        _common_label((l for s in origins for l in s.labels), "Origin"),
        *centroid([s.point for s in origins]), kind="origin", radius_m=200, days_seen=len(origins),
    )
    home_place = Place(
        _common_label((l for s in homes for l in s.labels), "Home"),
        *centroid([s.point for s in homes]), kind="home", radius_m=200, days_seen=len(homes),
    )

    # Cluster intermediate stays into places; keep those seen on 2+ days.
    clusters: list[list[tuple[str, Stay]]] = []
    for day, stay in mid_stays:
        for cl in clusters:
            if haversine_m(stay.point, centroid([s.point for _, s in cl])) <= PLACE_MERGE_M:
                cl.append((day, stay))
                break
        else:
            clusters.append([(day, stay)])

    places: list[Place] = []
    road_stops: list[float] = []
    for i, cl in enumerate(clusters):
        days_seen = len({d for d, _ in cl})
        mins = [s.minutes for _, s in cl]
        if days_seen >= 2 and statistics.median(mins) >= 8:
            places.append(Place(
                _common_label((l for _, s in cl for l in s.labels), f"Place #{i + 1}"),
                *centroid([s.point for _, s in cl]), kind="stop", radius_m=150,
                days_seen=days_seen, median_stay_min=statistics.median(mins), max_stay_min=max(mins),
            ))
        else:
            road_stops.extend(mins)  # short, scattered stops = traffic / junctions

    moving = [t for _, c in commutes for t in c if t.speed_kmh > STATIONARY_KMH]
    speeds = [t.speed_kmh for t in moving] or [0.0]
    corridor = _downsample((t.lat, t.lon) for _, c in commutes for t in c)

    # Corridor width: how far each day strays from the *other* days' points.
    deviations: list[float] = []
    for day, c in commutes:
        others = _downsample((t.lat, t.lon) for d, cc in commutes if d != day for t in cc)
        if not others:
            continue
        for t in c[::5]:
            deviations.append(min(haversine_m((t.lat, t.lon), o) for o in others))
    width = max(150.0, min(600.0, 2.5 * _percentile(deviations, 0.95, 60.0)))

    median_day = sorted(zip(durations, commutes), key=lambda x: x[0])[len(durations) // 2][1][1]
    route = _downsample(((t.lat, t.lon) for t in median_day), grid_deg=0.002)
    route_labels: list[str] = []
    for t in median_day:
        if t.label and t.label not in route_labels and t.label not in (origin_place.name, home_place.name):
            if t.speed_kmh > STATIONARY_KMH:
                route_labels.append(t.label)

    return LifeProfile(
        user=user,
        days_learned=len(commutes),
        learned_from=commutes[0][0],
        learned_to=commutes[-1][0],
        origin=origin_place,
        home=home_place,
        places=places,
        route=route,
        corridor=corridor,
        corridor_width_m=width,
        depart_mean_min=statistics.mean(departs),
        depart_std_min=_std(departs, 3.0),
        arrive_mean_min=statistics.mean(arrives),
        arrive_std_min=_std(arrives, 5.0),
        commute_mean_min=statistics.mean(durations),
        speed_p50=_percentile(speeds, 0.5),
        speed_p95=_percentile(speeds, 0.95),
        speed_max=max(speeds),
        max_road_stop_min=max(5.0, _percentile(road_stops, 0.95, 5.0)),
        battery_drain_mean=statistics.mean(drains) if drains else 5.0,
        battery_drain_std=_std(drains, 1.0) if drains else 2.0,
        route_labels=route_labels,
    )
