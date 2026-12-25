"""Where is the phone, and how is it moving, compared with the learned route?"""

from __future__ import annotations

from silent_guardian.detectors.base import Detector, DetectorContext, ramp, register
from silent_guardian.geo import haversine_m


@register
class OffRouteDetector(Detector):
    name = "off_route"
    description = "Phone is outside the learned route corridor and not at a known place."
    weight = 0.60
    runs_on_tick = True

    def evaluate(self, ctx: DetectorContext):
        t = ctx.latest
        p = ctx.profile
        if not t or ctx.place is not None or not p.in_commute_window(ctx.now):
            return None
        width = p.corridor_width_m
        d = ctx.off_corridor_m
        if d <= width:
            return None
        home_km = haversine_m((t.lat, t.lon), p.home.point) / 1000
        road = " -> ".join([p.origin.name, *p.route_labels, p.home.name])
        where = f" near {t.label}" if t.label else ""
        return self.signal(
            ramp(d, width, width * 3),
            f"Off-route{where}: {d / 1000:.1f} km from the usual {road} ({home_km:.1f} km from {p.home.name})",
            off_corridor_m=round(d), corridor_width_m=round(width),
        )


@register
class SpeedAnomalyDetector(Detector):
    name = "speed_anomaly"
    description = "Moving much faster than ever seen on this commute (e.g. forced into a vehicle)."
    weight = 0.25

    def evaluate(self, ctx: DetectorContext):
        t = ctx.current
        p = ctx.profile
        if not t or not p.in_commute_window(ctx.now):
            return None
        threshold = max(25.0, p.speed_max * 1.25)
        if t.speed_kmh <= threshold:
            return None
        return self.signal(
            ramp(t.speed_kmh, threshold, threshold * 1.6),
            f"Moving at {t.speed_kmh:.0f} km/h - faster than ever seen on this route "
            f"(max {p.speed_max:.0f} km/h)",
            speed_kmh=t.speed_kmh,
        )
