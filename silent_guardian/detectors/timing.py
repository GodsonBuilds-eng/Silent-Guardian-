"""Time-based signals: running late, and the phone going silent."""

from __future__ import annotations

from silent_guardian.detectors.base import Detector, DetectorContext, ramp, register
from silent_guardian.memory.profile import fmt_minutes, minutes_of_day


@register
class LateArrivalDetector(Detector):
    name = "late_arrival"
    description = "Past the usual arrival time and still not home."
    weight = 0.40
    runs_on_tick = True

    def evaluate(self, ctx: DetectorContext):
        p = ctx.profile
        if ctx.at_home or not p.in_commute_window(ctx.now):
            return None
        if ctx.place is not None and ctx.place.kind == "origin" and not ctx.departed_today:
            return None  # still at the farm: working late, not missing
        grace = max(15.0, 2 * p.arrive_std_min)
        late = minutes_of_day(ctx.now) - p.arrive_mean_min
        if late <= grace:
            return None
        return self.signal(
            ramp(late, grace, grace + 40),
            f"{late:.0f} min past usual arrival ({fmt_minutes(p.arrive_mean_min)}) and not home",
            minutes_late=round(late),
        )


@register
class SignalLossDetector(Detector):
    name = "signal_loss"
    description = "Phone stopped reporting mid-commute (switched off, destroyed, or out of signal)."
    weight = 0.50
    runs_on_tick = True

    def evaluate(self, ctx: DetectorContext):
        p = ctx.profile
        if ctx.current is not None or ctx.latest is None:
            return None  # we just heard from the phone
        if ctx.at_home or not p.in_commute_window(ctx.now) or not ctx.departed_today:
            return None
        gap = ctx.minutes_since_last_reading
        if gap <= 8:
            return None
        return self.signal(
            ramp(gap, 8, 25),
            f"Phone went silent {gap:.0f} min ago (last seen {ctx.latest.ts:%I:%M %p})",
            silent_min=round(gap),
        )
