"""Innocent explanations ("not traffic, not market").

These detectors have polarity -1: when they fire, they *lower* the abnormality
score. When they don't fire they still say what they ruled out, which makes
the alert message far more convincing to the family reading it.
"""

from __future__ import annotations

from silent_guardian.detectors.base import Detector, DetectorContext, register
from silent_guardian.memory.profile import STATIONARY_KMH


@register
class AtHomeExplanation(Detector):
    name = "at_home"
    description = "Phone is at home: nothing to worry about."
    weight = 0.95
    polarity = -1
    runs_on_tick = True

    def evaluate(self, ctx: DetectorContext):
        if ctx.at_home:
            return self.signal(1.0, f"Phone is at {ctx.profile.home.name}")
        return None


@register
class KnownPlaceExplanation(Detector):
    name = "known_place"
    description = "Stopped at a place the user habitually visits (market, church, a friend)."
    weight = 0.70
    polarity = -1
    runs_on_tick = True

    def evaluate(self, ctx: DetectorContext):
        place = ctx.place
        if place is not None and place.kind == "home":
            return None  # handled by AtHomeExplanation
        if place is not None and place.kind == "stop":
            if ctx.latest.speed_kmh > STATIONARY_KMH:
                return None  # just passing the market
            limit = max(place.max_stay_min * 1.5, place.median_stay_min + 15)
            if ctx.stationary_minutes <= limit:
                return self.signal(
                    0.9,
                    f"At {place.name} - a regular stop (seen {place.days_seen} of "
                    f"{ctx.profile.days_learned} days, usually {place.median_stay_min:.0f} min)",
                )
            return self.signal(0.0, "", ruled_out=f"Not a normal {place.name} visit: far longer than usual")
        if place is not None and place.kind == "origin":
            return self.signal(0.8, f"Still at {place.name}")
        names = ", ".join(p.name for p in ctx.profile.places) or "any usual stop"
        return self.signal(0.0, "", ruled_out=f"Not a usual stop: nowhere near {names}")


@register
class TrafficExplanation(Detector):
    name = "traffic"
    description = "Crawling slowly along the usual road - looks like traffic."
    weight = 0.60
    polarity = -1
    runs_on_tick = True

    def evaluate(self, ctx: DetectorContext):
        recent = [t for t in ctx.readings_since(15)
                  if ctx.profile.known_place_at((t.lat, t.lon)) is None]
        if not recent:
            return None
        if ctx.place is not None:
            return None  # at the farm / market / home: not "on the road"
        on_route = ctx.off_corridor_m <= ctx.profile.corridor_width_m
        avg = sum(t.speed_kmh for t in recent) / len(recent)
        moving = sum(t.speed_kmh > STATIONARY_KMH for t in recent) / len(recent)
        crawl_limit = max(3.0, 0.55 * ctx.profile.speed_p50)  # well below normal speed
        crawling = len(recent) >= 8 and 0.5 <= avg <= crawl_limit and moving >= 0.5
        if on_route and crawling:
            return self.signal(0.8, f"Crawling at ~{avg:.0f} km/h on the usual road - looks like traffic")
        why = ("off the usual road" if not on_route else
               "phone completely still, not crawling" if avg < 0.5 else "moving at normal speed")
        if ctx.current is None:
            why = "phone stopped reporting"
        return self.signal(0.0, "", ruled_out=f"Not traffic: {why}")
