"""Small, dependency-free geometry helpers (good enough at city scale)."""

from __future__ import annotations

import math
from typing import Iterable, Sequence

EARTH_RADIUS_M = 6_371_000.0

LatLon = tuple[float, float]


def haversine_m(a: LatLon, b: LatLon) -> float:
    """Great-circle distance in metres."""
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(h))


def _to_xy(p: LatLon, ref_lat: float) -> tuple[float, float]:
    """Equirectangular projection in metres around ``ref_lat``."""
    x = math.radians(p[1]) * EARTH_RADIUS_M * math.cos(math.radians(ref_lat))
    y = math.radians(p[0]) * EARTH_RADIUS_M
    return x, y


def point_segment_distance_m(p: LatLon, a: LatLon, b: LatLon) -> float:
    px, py = _to_xy(p, p[0])
    ax, ay = _to_xy(a, p[0])
    bx, by = _to_xy(b, p[0])
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def distance_to_polyline_m(p: LatLon, line: Sequence[LatLon]) -> float:
    if not line:
        return math.inf
    if len(line) == 1:
        return haversine_m(p, line[0])
    return min(point_segment_distance_m(p, line[i], line[i + 1]) for i in range(len(line) - 1))


def distance_to_points_m(p: LatLon, points: Iterable[LatLon]) -> float:
    return min((haversine_m(p, q) for q in points), default=math.inf)


def interpolate(a: LatLon, b: LatLon, t: float) -> LatLon:
    return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t


def polyline_length_m(line: Sequence[LatLon]) -> float:
    return sum(haversine_m(line[i], line[i + 1]) for i in range(len(line) - 1))


def point_along(line: Sequence[LatLon], distance_m: float) -> LatLon:
    """The point ``distance_m`` metres along a polyline (clamped to its end)."""
    remaining = distance_m
    for i in range(len(line) - 1):
        seg = haversine_m(line[i], line[i + 1])
        if remaining <= seg:
            return interpolate(line[i], line[i + 1], remaining / seg if seg else 0.0)
        remaining -= seg
    return line[-1]


def centroid(points: Sequence[LatLon]) -> LatLon:
    return (sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points))


def offset_m(p: LatLon, north_m: float, east_m: float) -> LatLon:
    """Move a point by metres north/east (used for GPS noise)."""
    dlat = north_m / EARTH_RADIUS_M
    dlon = east_m / (EARTH_RADIUS_M * math.cos(math.radians(p[0])))
    return p[0] + math.degrees(dlat), p[1] + math.degrees(dlon)


def maps_link(lat: float, lon: float) -> str:
    return f"https://maps.google.com/?q={lat:.5f},{lon:.5f}"
