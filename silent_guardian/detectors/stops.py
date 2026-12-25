"""Stopping for too long - on the road, or at a place, longer than usual."""

from __future__ import annotations

from silent_guardian.detectors.base import Detector, DetectorContext, ramp, register


@register
class ProlongedStopDetector(Detector):
    name = "prolonged_stop"
    description = "Phone has been still far longer than normal stops on this commute."
    weight = 0.50
    runs_on_tick = True

    def evaluate(self, ctx: DetectorContext):
        p = ctx.profile
        if ctx.at_home or not ctx.departed_today or not p.in_commute_window(ctx.now):
            return None
        if ctx.place is not None and ctx.place.kind == "origin":
            return None
        mins = ctx.stationary_minutes
        if ctx.place is not None:  # a habitual stop such as the market
            start = max(ctx.place.max_stay_min * 1.3, ctx.place.median_stay_min + 10)
            full = start * 2
            if mins <= start:
                return None
            return self.signal(
                ramp(mins, start, full),
                f"Still at {ctx.place.name} after {mins:.0f} min - usually {ctx.place.median_stay_min:.0f} min",
                stationary_min=round(mins),
            )
        start = p.max_road_stop_min * 1.5
        full = max(15.0, p.max_road_stop_min * 3)
        if mins <= start:
            return None
        return self.signal(
            ramp(mins, start, full),
            f"Stopped {mins:.0f} mins, no movement (normal road stops last <= {p.max_road_stop_min:.0f} min)",
            stationary_min=round(mins),
        )
