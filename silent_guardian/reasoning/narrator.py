"""Writes the messages people actually read.

``TemplateNarrator`` is deterministic and always available. ``ClaudeNarrator``
(``NARRATOR=claude``) asks Claude for a short, calm, human summary to put on
top of the alert - and silently falls back to the template on any problem,
because an alert must never be blocked by an API call.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from silent_guardian.config import EMERGENCY_NUMBERS
from silent_guardian.geo import maps_link
from silent_guardian.models import Assessment, Incident

if TYPE_CHECKING:
    from silent_guardian.config import Settings

log = logging.getLogger(__name__)


def _where(loc: dict) -> str:
    label = loc.get("label") or "Unknown area"
    return f"{label} ({maps_link(loc['lat'], loc['lon'])})"


class TemplateNarrator:
    name = "template"

    def __init__(self, settings: "Settings"):
        self.s = settings

    # -------------------------------------------------------------- alert
    def summary(self, inc: Incident, a: Assessment) -> str:
        return ""

    def alert(self, inc: Incident, a: Assessment) -> str:
        s = self.s
        loc = inc.last_location
        at = inc.opened_at.strftime("%I:%M %p")
        reasons = "\n".join(f"- {r}" for r in a.reasons if not r.startswith("(explained)"))
        ruled = "\n".join(f"- {r}" for r in a.ruled_out)
        summary = self.summary(inc, a)
        parts = [
            "🚨 SILENT GUARDIAN ALERT 🚨",
            f"{s.user_name} did not arrive home.",
        ]
        if summary:
            parts.append(summary)
        parts += [
            f"Last location: {_where(loc)} at {at}",
            f"Abnormal: {a.percent}% vs {s.user_name}'s normal life",
            f"Why:\n{reasons}",
        ]
        if ruled:
            parts.append(f"Ruled out:\n{ruled}")
        parts += [
            f"Encrypted timeline: {inc.timeline_url}",
            f"Reply YES to alert police. Reply SAFE if you have reached {s.user_name}. "
            f"Reply STATUS for the latest location.",
            f"(Ref {inc.id})",
        ]
        return "\n\n".join(parts)

    def update(self, inc: Incident, what: str) -> str:
        return (f"Silent Guardian update ({inc.id}): {what}\n"
                f"Last location: {_where(inc.last_location)}\n"
                f"Timeline: {inc.timeline_url}\nReply YES to alert police.")

    # -------------------------------------------------------------- verification
    def cancelled(self, inc: Incident) -> str:
        return (f"✅ Silent Guardian: {self.s.user_name} confirmed they are safe using their safe word. "
                f"Alert {inc.id} is cancelled. Thank you for watching over them.")

    def resolved(self, inc: Incident, by: str) -> str:
        return f"✅ Silent Guardian: {by} confirmed {self.s.user_name} is safe. Alert {inc.id} closed."

    def escalated_contacts(self, inc: Incident, by: str) -> str:
        return (f"🚔 Silent Guardian: {by} asked for police help. Authorities have been sent "
                f"{self.s.user_name}'s timeline and last location. {self._numbers()}")

    def authority(self, inc: Incident, by: str, duress: bool = False) -> str:
        s = self.s
        trigger = (f"{s.user_name} sent their DURESS code - they may be with the attacker. "
                   f"Do not contact them directly." if duress
                   else f"Trusted contact {by} confirmed {s.user_name} is missing.")
        reasons = "\n".join(f"- {r}" for r in inc.reasons if not r.startswith("(explained)"))
        return (f"EMERGENCY - possible abduction / missing person ({inc.id})\n"
                f"Person: {s.user_name}\n{trigger}\n"
                f"Last location: {_where(inc.last_location)} "
                f"at {inc.last_location.get('ts', '')}\n"
                f"Evidence ({int(inc.score * 100)}% abnormal):\n{reasons}\n"
                f"Encrypted timeline: {inc.timeline_url}")

    def duress_contacts(self, inc: Incident) -> str:
        return (f"⚠️ Silent Guardian ({inc.id}): {self.s.user_name} sent a message that LOOKS like an "
                f"'I'm safe' but is their secret DURESS code. They are likely NOT safe and may be "
                f"watched. Authorities have been alerted. Do NOT reply to or call {self.s.user_name}. "
                f"{self._numbers()}")

    def fake_cancel_ack(self) -> str:
        return "Okay. Alert cancelled. Glad you are safe."

    def status(self, inc: Incident) -> str:
        return (f"Silent Guardian {inc.id} is {inc.status.value}. Last location: "
                f"{_where(inc.last_location)} at {inc.last_location.get('ts', '')}. "
                f"Timeline: {inc.timeline_url}")

    def _numbers(self) -> str:
        nums = EMERGENCY_NUMBERS.get(self.s.country, {})
        return "Emergency numbers: " + ", ".join(f"{k} {v}" for k, v in nums.items()) if nums else ""


class ClaudeNarrator(TemplateNarrator):
    """Adds a 2-3 sentence human summary written by Claude to the alert."""

    name = "claude"

    def __init__(self, settings: "Settings"):
        super().__init__(settings)
        import anthropic  # imported lazily so the package works without it

        self._client = anthropic.Anthropic().with_options(timeout=20.0, max_retries=1)

    def summary(self, inc: Incident, a: Assessment) -> str:
        s = self.s
        evidence = "\n".join(f"- {r}" for r in a.reasons)
        ruled = "\n".join(f"- {r}" for r in a.ruled_out) or "- none"
        prompt = (
            f"You write the opening lines of an emergency WhatsApp alert sent to the family of "
            f"{s.user_name}. A safety agent that has learned {s.user_name}'s normal daily routine "
            f"believes something is wrong.\n\nEvidence ({a.percent}% abnormal):\n{evidence}\n\n"
            f"Innocent explanations ruled out:\n{ruled}\n\n"
            f"Last known place: {inc.last_location.get('label') or 'unknown'}.\n\n"
            "Write 2-3 short, calm, plain sentences a worried parent can understand instantly: "
            "what is different from normal, and why it is not ordinary traffic or a usual stop. "
            "No greeting, no emojis, no instructions, no invented facts."
        )
        try:
            resp = self._client.beta.messages.create(
                model=s.claude_model,
                max_tokens=1024,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": "low"},
                messages=[{"role": "user", "content": prompt}],
            )
            if resp.stop_reason == "refusal":
                return ""
            text = "".join(b.text for b in resp.content if b.type == "text").strip()
            return text[:600]
        except Exception as exc:  # never let the LLM block an alert
            log.warning("Claude narrator unavailable, using template: %s", exc)
            return ""


def build_narrator(settings: "Settings") -> TemplateNarrator:
    if settings.narrator == "claude":
        try:
            return ClaudeNarrator(settings)
        except Exception as exc:
            log.warning("Could not start Claude narrator (%s); using template.", exc)
    return TemplateNarrator(settings)
