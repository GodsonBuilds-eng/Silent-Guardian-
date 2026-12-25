"""Battery behaviour: sudden drain, or a dying phone that is not moving."""

from __future__ import annotations

from silent_guardian.detectors.base import Detector, DetectorContext, ramp, register


@register
class BatteryDetector(Detector):
    name = "battery"
    description = "Abnormally fast battery drain, or low battery while stationary away from home."
    weight = 0.35

    def evaluate(self, ctx: DetectorContext):
        t = ctx.current
        p = ctx.profile
        if not t or ctx.at_home or not p.in_commute_window(ctx.now):
            return None

        score, parts = 0.0, []
        window = ctx.readings_since(20)
        if len(window) >= 2:
            hours = (window[-1].ts - window[0].ts).total_seconds() / 3600
            if hours >= 10 / 60:
                rate = (window[0].battery - window[-1].battery) / hours
                limit = p.battery_drain_mean + 3 * p.battery_drain_std
                if rate > limit:
                    score = max(score, ramp(rate, limit, limit * 3))
                    parts.append(f"battery draining {rate:.0f} %/h (normal {p.battery_drain_mean:.0f} %/h)")

        if t.battery < 20 and ctx.stationary_minutes >= 5:
            score = max(score, ramp(20 - t.battery, 0, 10) * 0.6 + 0.4)
            parts.append(f"battery low ({t.battery:.0f}%) + phone not moving")

        if not parts:
            return None
        return self.signal(score, "Battery: " + ", ".join(parts), battery=t.battery)
