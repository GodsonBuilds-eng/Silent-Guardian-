"""Example plug-in detector: known danger hotspots.

Communities often know where kidnappings happen. This detector raises risk
when the phone is inside a user-defined "unsafe zone".

Enable it:
    GUARDIAN_PLUGINS=examples.plugins.unsafe_zones
    UNSAFE_ZONES="4.8233,7.0570,800,Eleme Junction;4.8000,7.0000,500,Old quarry road"

Format: lat,lon,radius_m,name separated by ';'
"""

from __future__ import annotations

import os

from silent_guardian.detectors import Detector, register
from silent_guardian.geo import haversine_m


def _zones() -> list[tuple[float, float, float, str]]:
    zones = []
    for chunk in os.environ.get("UNSAFE_ZONES", "").split(";"):
        parts = [p.strip() for p in chunk.split(",")]
        if len(parts) >= 4:
            zones.append((float(parts[0]), float(parts[1]), float(parts[2]), ",".join(parts[3:])))
    return zones


@register
class UnsafeZoneDetector(Detector):
    name = "unsafe_zone"
    description = "Phone is inside a community-reported danger hotspot (UNSAFE_ZONES)."
    weight = 0.45
    runs_on_tick = True

    def evaluate(self, ctx):
        t = ctx.latest
        if t is None or ctx.at_home:
            return None
        for lat, lon, radius, name in _zones():
            d = haversine_m((t.lat, t.lon), (lat, lon))
            if d <= radius:
                return self.signal(1.0, f"Inside reported danger zone: {name}", zone=name, distance_m=round(d))
        return None
