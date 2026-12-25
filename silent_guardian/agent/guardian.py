"""SilentGuardian: the agent. Owns memory, detectors, channels and the graph."""

from __future__ import annotations

import logging
import secrets
import threading
from datetime import datetime, timedelta
from typing import Any, Callable

from silent_guardian.agent.graph import GuardianState, build_graph
from silent_guardian.channels import Dispatcher
from silent_guardian.config import Settings
from silent_guardian.detectors import DetectorContext, build_detectors, load_plugins
from silent_guardian.geo import haversine_m
from silent_guardian.memory import LifeProfile, MemoryStore, learn_profile
from silent_guardian.models import (
    Assessment,
    Contact,
    Decision,
    Incident,
    IncidentStatus,
    Telemetry,
)
from silent_guardian.reasoning import assess, build_narrator
from silent_guardian.response import timeline as tl
from silent_guardian.response.verification import Intent, classify, identify

log = logging.getLogger(__name__)

RECENT_MINUTES = 90


class SilentGuardian:
    def __init__(self, settings: Settings | None = None, store: MemoryStore | None = None,
                 printer: Callable[[Contact, str], None] | None = None):
        self.s = settings or Settings.from_env()
        self.s.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = store or MemoryStore(self.s.db_path)
        load_plugins()
        self.detectors = build_detectors(self.s.disabled_detectors)
        self.dispatcher = Dispatcher(self.s, printer=printer)
        self.narrator = build_narrator(self.s)
        self.graph = build_graph(self)
        self._lock = threading.RLock()
        self._profile: LifeProfile | None = None
        self._streak = 0  # consecutive ALERT-level assessments

    # ================================================================ public API
    @property
    def user(self) -> str:
        return self.s.user_name

    @property
    def profile(self) -> LifeProfile | None:
        if self._profile is None:
            body = self.store.load_profile(self.user)
            if body:
                self._profile = LifeProfile.from_dict(body)
        return self._profile

    def learn(self, until: datetime | None = None) -> LifeProfile:
        """(Re)learn normal life from all stored history (optionally before ``until``)."""
        # Never learn an emergency as "normal": skip any day an incident was opened.
        incident_days = {i.opened_at.date().isoformat() for i in self.store.incidents(self.user)}
        days = {d: r for d, r in self.store.iter_days(self.user)
                if d not in incident_days
                and (until is None or datetime.fromisoformat(d).date() < until.date())}
        profile = learn_profile(self.user, days)
        self.store.save_profile(self.user, profile.to_dict())
        self._profile = profile
        return profile

    def ingest(self, t: Telemetry) -> GuardianState:
        """Feed one phone reading through Observe -> Detect -> Decide -> Act."""
        return self._run({"event": "telemetry", "now": t.ts, "telemetry": t})

    def tick(self, now: datetime | None = None) -> GuardianState:
        """Heartbeat with no new reading - lets the agent notice silence."""
        return self._run({"event": "tick", "now": now or datetime.now(), "telemetry": None})

    def handle_reply(self, sender: str, text: str, now: datetime | None = None) -> GuardianState:
        """Feed an inbound message (WhatsApp/SMS) through Verify."""
        return self._run({"event": "reply", "now": now or datetime.now(), "sender": sender, "text": text})

    def open_incident(self) -> Incident | None:
        return self.store.open_incident(self.user)

    def reset_runtime(self) -> None:
        self._streak = 0
        self.store.clear_runtime_state(self.user)

    def _run(self, state: GuardianState) -> GuardianState:
        state.setdefault("actions", [])
        with self._lock:
            return self.graph.invoke(state)

    # ================================================================ graph nodes
    def node_observe(self, st: GuardianState) -> dict[str, Any]:
        now, t = st["now"], st.get("telemetry")
        actions = list(st.get("actions", []))
        if t is not None:
            self.store.add_telemetry(self.user, t)
        if self.profile is None:
            days = sum(1 for _ in self.store.iter_days(self.user))
            if days > self.s.min_learning_days:
                try:
                    self.learn(until=now)
                    actions.append(f"learned normal life from {self._profile.days_learned} days")
                except ValueError:
                    pass
            if self.profile is None:
                actions.append(f"learning normal life (day {days}, need {self.s.min_learning_days}+)")
                return {"learning": True, "actions": actions}
        recent = self.store.telemetry(self.user, since=now - timedelta(minutes=RECENT_MINUTES), until=now)
        return {"learning": False, "recent": recent, "actions": actions}

    def node_detect(self, st: GuardianState) -> dict[str, Any]:
        ctx = DetectorContext(
            now=st["now"], profile=self.profile, settings=self.s,
            current=st.get("telemetry"), recent=st.get("recent", []), incident=self.open_incident(),
        )
        is_tick = st.get("event") == "tick"
        signals = []
        for d in self.detectors:
            if is_tick and not d.runs_on_tick:
                continue
            try:
                sig = d.evaluate(ctx)
            except Exception:  # one broken plug-in must never take the guardian down
                log.exception("Detector %s failed", d.name)
                continue
            if sig is not None:
                signals.append(sig)
        return {"signals": signals}

    def node_decide(self, st: GuardianState) -> dict[str, Any]:
        a = assess(st["now"], st.get("signals", []), self.s.watch_threshold, self.s.alert_threshold)
        if a.decision == Decision.ALERT:
            self._streak += 1
            if a.score < self.s.instant_alert_threshold and self._streak < self.s.alert_persistence:
                a.decision = Decision.WATCH  # wait for one more confirming reading
                a.reasons.append("(confirming on next reading before alerting)")
        else:
            self._streak = 0
        self.store.log_decision(self.user, a)
        return {"assessment": a, "decision": a.decision.value}

    def route_after_decide(self, st: GuardianState) -> str:
        if self.open_incident() is not None:
            return "update"
        return "alert" if st["decision"] == Decision.ALERT.value else "monitor"

    def node_monitor(self, st: GuardianState) -> dict[str, Any]:
        a: Assessment = st["assessment"]
        return {"actions": [*st.get("actions", []), f"{a.decision.value} {a.percent}% - keep watching"]}

    def node_alert(self, st: GuardianState) -> dict[str, Any]:
        a: Assessment = st["assessment"]
        inc = self._create_incident(st["now"], a)
        msg = self.narrator.alert(inc, a)
        deliveries = self.dispatcher.broadcast(self.s.trusted_contacts, msg)
        inc.log(st["now"], "alert", f"sent to {len(self.s.trusted_contacts)} trusted contacts")
        inc.last_update_at = st["now"]
        self.store.save_incident(inc)
        ok = sum(d.ok for d in deliveries)
        return {"incident_id": inc.id,
                "actions": [*st.get("actions", []),
                            f"ALERT {a.percent}% - incident {inc.id} opened, {ok} deliveries"]}

    def node_update(self, st: GuardianState) -> dict[str, Any]:
        inc = self.open_incident()
        now = st["now"]
        a: Assessment = st["assessment"]
        actions = list(st.get("actions", []))
        t = st.get("telemetry")
        news, urgent = None, False
        if t is not None:
            moved = haversine_m((t.lat, t.lon), (inc.last_location["lat"], inc.last_location["lon"]))
            inc.last_location = self._loc(t)
            if moved > 300:
                news = f"phone moved {moved / 1000:.1f} km" + (f" to {t.label}" if t.label else "")
            if a.score < 0.2 and any(s.detector == "at_home" and s.score > 0 for s in a.signals):
                news = f"phone is now at {self.profile.home.name} (alert stays open until safe word)"
                urgent = not any(e["kind"] == "phone_home" for e in inc.events)
                if urgent:
                    inc.log(now, "phone_home", news)
        elif any(s.detector == "signal_loss" and s.score > 0 for s in a.signals):
            if not any(e["kind"] == "phone_silent" for e in inc.events):
                news, urgent = "phone has gone SILENT (switched off or out of signal)", True
                inc.log(now, "phone_silent", news)
        inc.score = max(inc.score, a.score)
        self._write_timeline(inc, now)
        due = inc.last_update_at is None or now - inc.last_update_at >= timedelta(minutes=self.s.update_interval_min)
        if news and (due or urgent):
            self.dispatcher.broadcast(self.s.trusted_contacts, self.narrator.update(inc, news))
            inc.last_update_at = now
            inc.log(now, "update", news)
            actions.append(f"update sent: {news}")
        self.store.save_incident(inc)
        actions.append(f"incident {inc.id} open - {a.percent}%")
        return {"incident_id": inc.id, "actions": actions}

    def node_verify(self, st: GuardianState) -> dict[str, Any]:
        now, text = st["now"], st.get("text", "")
        sender = identify(st.get("sender", ""), self.s.user_address, self.s.trusted_contacts)
        intent = classify(text, sender, self.s.safe_word, self.s.duress_word)
        inc = self.open_incident()
        actions = list(st.get("actions", []))
        reply: str | None = None

        if intent == Intent.DURESS:
            if inc is None:  # duress word works as a silent panic button at any time
                inc = self._create_incident(now, None, reason=f"{self.user} sent their duress code")
            inc.status = IncidentStatus.DURESS
            inc.log(now, "duress", "duress word received from user")
            self.dispatcher.broadcast(self.s.trusted_contacts, self.narrator.duress_contacts(inc))
            self.dispatcher.send(self._authority(), self.narrator.authority(inc, self.user, duress=True))
            reply = self.narrator.fake_cancel_ack()
            actions.append(f"DURESS - looked like a cancel, actually escalated {inc.id}")
        elif inc is None:
            reply = (f"No active Silent Guardian alert for {self.user}." if intent != Intent.UNKNOWN
                     else None)
            actions.append(f"reply from {sender.name} ignored: no open incident")
        elif intent == Intent.SAFE_WORD:
            inc.status = IncidentStatus.CANCELLED
            inc.log(now, "cancelled", "safe word received from user")
            self.dispatcher.broadcast(self.s.trusted_contacts, self.narrator.cancelled(inc))
            reply = "Safe word accepted. Alert cancelled - your family has been told you are safe."
            actions.append(f"safe word - incident {inc.id} cancelled")
        elif intent == Intent.ESCALATE:
            inc.status = IncidentStatus.ESCALATED
            inc.log(now, "escalated", f"{sender.name} replied YES")
            self.dispatcher.send(self._authority(), self.narrator.authority(inc, sender.name))
            others = [c for c in self.s.trusted_contacts if c is not sender.contact]
            self.dispatcher.broadcast(others, self.narrator.escalated_contacts(inc, sender.name))
            reply = "Police alerted with the timeline and last location. Stay reachable."
            actions.append(f"{sender.name} said YES - authorities notified for {inc.id}")
        elif intent == Intent.CONTACT_SAFE:
            inc.status = IncidentStatus.RESOLVED
            inc.log(now, "resolved", f"{sender.name} confirmed user is safe")
            others = [c for c in self.s.trusted_contacts if c is not sender.contact]
            self.dispatcher.broadcast(others, self.narrator.resolved(inc, sender.name))
            reply = f"Thank you. Alert closed. {self.user} is marked safe."
            actions.append(f"{sender.name} confirmed safe - incident {inc.id} resolved")
        elif intent == Intent.STATUS:
            reply = self.narrator.status(inc)
            actions.append(f"status sent to {sender.name}")
        else:
            reply = ("Reply YES to alert police, SAFE if you have reached them, or STATUS."
                     if sender.contact and not sender.is_user else None)
            actions.append(f"unrecognised reply from {sender.name}")

        if inc is not None:
            if inc.status != IncidentStatus.OPEN and inc.closed_at is None:
                inc.closed_at = now if inc.status in (IncidentStatus.CANCELLED, IncidentStatus.RESOLVED) else None
            self.store.save_incident(inc)
            if intent in (Intent.SAFE_WORD, Intent.CONTACT_SAFE):
                self._streak = 0
        return {"reply": reply, "incident_id": inc.id if inc else None, "actions": actions}

    # ================================================================ helpers
    @staticmethod
    def _loc(t: Telemetry) -> dict[str, Any]:
        return {"lat": t.lat, "lon": t.lon, "label": t.label, "battery": t.battery,
                "ts": t.ts.strftime("%I:%M %p")}

    def _authority(self) -> Contact:
        return self.s.authority or Contact("Police desk (simulated)", "authority:police", "authority")

    def _create_incident(self, now: datetime, a: Assessment | None, reason: str = "") -> Incident:
        last = self.store.last_telemetry(self.user, before=now)
        key = tl.new_key()
        inc_id = f"SG-{secrets.token_hex(3).upper()}"
        inc = Incident(
            id=inc_id, user=self.user, opened_at=now, status=IncidentStatus.OPEN,
            score=a.score if a else 1.0,
            reasons=a.reasons if a else [reason],
            ruled_out=a.ruled_out if a else [],
            last_location=self._loc(last) if last else {"lat": 0.0, "lon": 0.0, "label": "unknown", "ts": ""},
            timeline_key=key,
            timeline_url=f"{self.s.public_base_url}/t/{inc_id}/{key}",
        )
        inc.log(now, "opened", reason or f"abnormal score {a.percent if a else 100}%")
        self._write_timeline(inc, now)
        self.store.save_incident(inc)
        return inc

    def _write_timeline(self, inc: Incident, now: datetime) -> None:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if self.profile:
            start = max(start, now - timedelta(hours=4))
        readings = self.store.telemetry(self.user, since=start, until=now)
        body = tl.build_timeline(self.user, inc.id, readings, self.profile, inc.reasons)
        body["events"] = inc.events
        tl.write_encrypted(self.s.timelines_dir, inc.id, inc.timeline_key, body)
