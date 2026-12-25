"""The 2-minute judges' demo: Learn -> Normal days -> Danger day -> Verify."""

from __future__ import annotations

import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

from silent_guardian.agent.graph import HAVE_LANGGRAPH
from silent_guardian.agent.guardian import SilentGuardian
from silent_guardian.config import Settings
from silent_guardian.memory import MemoryStore
from silent_guardian.models import Contact, Decision, Telemetry
from silent_guardian.response import timeline as tl
from silent_guardian.simulation import learning_days, simulate_day, telemetry_only
from silent_guardian.ui import UI

DAY_15 = date(2026, 12, 15)


class DemoWorld:
    """Learns once, then hands out independent guardians sharing that memory."""

    def __init__(self, settings: Settings, ui: UI):
        self.s = settings
        self.ui = ui
        self.history: list[Telemetry] = []
        self.profile_body: dict | None = None
        self.show_messages = True
        self._last_text: str | None = None
        self._same: list[str] = []

    def _printer(self, contact: Contact, text: str) -> None:
        if not self.show_messages:
            return
        if text == self._last_text:  # same broadcast to the next contact: one line, not a panel
            self.ui.print(f"            (same message also sent to {contact.name} {contact.masked})", "dim")
            return
        self._last_text = text
        self.ui.message(contact, text)

    def learn(self) -> SilentGuardian:
        for _, events in learning_days(14):
            self.history.extend(telemetry_only(events))
        g = self.fork()
        profile = g.learn()
        self.profile_body = profile.to_dict()
        return g

    def fork(self) -> SilentGuardian:
        store = MemoryStore(":memory:")
        store.add_many(self.s.user_name, self.history)
        if self.profile_body:
            store.save_profile(self.s.user_name, self.profile_body)
        return SilentGuardian(self.s, store=store, printer=self._printer)


def play_day(g: SilentGuardian, ui: UI, scenario: str, every_min: int = 20,
             stop_after_alert: bool = False, show: bool = True, day: date = DAY_15) -> list:
    """Stream one simulated day through the agent, printing the interesting minutes."""
    last_decision = None
    last_print: datetime | None = None
    seen: set[str] = set()
    states = []
    for kind, payload in simulate_day(day, scenario):
        st = g.ingest(payload) if kind == "telemetry" else g.tick(payload)
        states.append(st)
        a = st.get("assessment")
        if a is None or not show:
            if stop_after_alert and st.get("incident_id"):
                break
            continue
        now = st["now"]
        keys = {s.detector if s.polarity > 0 else s.reason.split(" - ")[0].split(" at ~")[0]
                for s in a.signals if s.score > 0 and s.detector != "at_home"}
        new = keys - seen
        seen |= keys
        alerting = any(x.startswith(("ALERT", "update sent")) for x in st.get("actions", []))
        periodic = last_print is None or now - last_print >= timedelta(minutes=every_min)
        incident_open = g.open_incident() is not None
        if alerting or (not incident_open and (a.decision != last_decision or new or (periodic and a.decision != Decision.SAFE))):
            t = st.get("telemetry")
            where = f"{t.label or '?'} · {t.speed_kmh:.0f} km/h · 🔋{t.battery:.0f}%" if t else "📵 no signal"
            ui.decision(now.strftime("%H:%M"), a, where)
            last_decision, last_print = a.decision, now
            for x in st.get("actions", []):
                if x.startswith(("ALERT", "update sent")):
                    ui.print(f"            >> {x}", "bold red")
        if stop_after_alert and st.get("incident_id"):
            break
    return states


def run_demo(fast: bool = False, base: Settings | None = None) -> int:
    ui = UI(fast=fast)
    base = base or Settings.from_env()
    data_dir = Path(base.data_dir) / "demo"
    shutil.rmtree(data_dir, ignore_errors=True)
    s = base.with_overrides(data_dir=data_dir)
    world = DemoWorld(s, ui)

    ui.banner("SILENT GUARDIAN — Dubai Create AI Agents Championship · Best Societal AI Agent",
              "From Nigeria to Dubai: safety should not depend on being able to scream.")
    ui.print(f"Agent engine: {'LangGraph' if HAVE_LANGGRAPH else 'built-in graph runner'} · "
             f"narrator: {s.narrator} · channels: {', '.join(s.channels)}", "dim")
    ui.pause(1.5)

    # ------------------------------------------------------------ 1. LEARN
    ui.section("PART 1 · LEARN — 14 days of Amara's normal life")
    ui.print("Simulating 14 evenings of GPS from Amara's phone (1 reading / minute)...")
    g = world.learn()
    p = g.profile
    ui.print(f"Learned from {len(world.history):,} readings, {p.days_learned} days "
             f"({p.learned_from} → {p.learned_to}):", "bold")
    ui.bullets(p.describe())
    ui.pause(3)

    # ------------------------------------------------------------ 2. NORMAL DAYS
    ui.section("PART 2 · DAY 15 REHEARSALS — unusual is not the same as dangerous")
    for scenario, title in [
        ("normal", "An ordinary evening"),
        ("market", "A long market visit (22 min stop)"),
        ("traffic", "Heavy traffic on Oyigbo Road (an hour-long crawl)"),
    ]:
        ui.print(f"\n▶ {title}", "bold")
        states = play_day(world.fork(), ui, scenario, every_min=25)
        peak = max((st["assessment"].score for st in states if st.get("assessment")), default=0)
        alerted = any(st.get("incident_id") for st in states)
        ui.print(f"  Result: {'ALERT' if alerted else 'no alert'} · peak abnormality {peak:.0%}",
                 "bold red" if alerted else "bold green")
        ui.pause(1.5)

    # ------------------------------------------------------------ 3. DANGER
    ui.section("PART 3 · DANGER DAY — Amara is taken off-route")
    ui.print("5:15pm off Oyigbo Road at speed · 5:35pm held still near Eleme Junction · "
             "battery collapsing · then the phone is switched off.", "dim")
    ui.pause(1.5)
    danger = world.fork()
    play_day(danger, ui, "danger", every_min=10)
    inc = danger.open_incident()
    if inc is None:
        ui.print("No incident was opened - check thresholds.", "bold red")
        return 1

    timeline = tl.read_encrypted(s.timelines_dir, inc.id, inc.timeline_key)
    map_path = s.maps_dir / f"{inc.id}.html"
    map_path.parent.mkdir(parents=True, exist_ok=True)
    map_path.write_text(tl.render_map_html(timeline), encoding="utf-8")
    ui.print(f"\nEncrypted timeline: {s.timelines_dir / (inc.id + '.enc')} "
             f"({len(timeline['points'])} points, key only in the family's link)", "dim")
    ui.print(f"Map of the incident: {map_path.resolve()}", "bold")
    ui.pause(2)

    # ------------------------------------------------------------ 4. VERIFY
    ui.section("PART 4 · VERIFY — three ways the story can end")
    mum = s.trusted_contacts[0]

    def branch(title: str, sender: str, text: str) -> None:
        ui.print(f"\n▶ {title}", "bold")
        world.show_messages = False
        g2 = world.fork()
        play_day(g2, ui, "danger", show=False)
        world.show_messages = True
        st = g2.handle_reply(sender, text, now=datetime.combine(DAY_15, datetime.min.time()) + timedelta(hours=18, minutes=20))
        who = "Amara" if sender == s.user_address else mum.name
        ui.print(f'  {who} replies: "{text}"')
        if st.get("reply"):
            ui.print(f"  Guardian answers {who}: {st['reply']}", "cyan")
        for x in st.get("actions", []):
            ui.print(f"  >> {x}", "bold")
        ui.pause(2)

    branch("A · Amara is fine and sends the safe word", s.user_address, s.safe_word)
    branch(f"B · {mum.name} cannot reach Amara and replies YES", mum.address, "YES")
    branch("C · Amara is forced to 'cancel' and sends the DURESS word", s.user_address, s.duress_word)

    ui.section("DEMO COMPLETE")
    ui.print("Silent Guardian remembered, reasoned and acted — even when Amara could not.", "bold")
    ui.print(f"Open the incident map in a browser: {map_path.resolve()}")
    return 0
