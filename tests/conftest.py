from __future__ import annotations

from datetime import date

import pytest

from silent_guardian.agent.guardian import SilentGuardian
from silent_guardian.config import Settings
from silent_guardian.memory import MemoryStore, learn_profile
from silent_guardian.models import Contact
from silent_guardian.simulation import learning_days, simulate_day, telemetry_only

DAY = date(2026, 12, 15)


@pytest.fixture(scope="session")
def history():
    items = []
    days = {}
    for d, events in learning_days(14):
        t = telemetry_only(events)
        items.extend(t)
        days[d.isoformat()] = t
    return items, days


@pytest.fixture(scope="session")
def profile(history):
    return learn_profile("Amara", history[1])


@pytest.fixture
def make_guardian(tmp_path, history, profile):
    """Factory: a guardian with 14 learned days, capturing every sent message."""

    def factory(**overrides) -> SilentGuardian:
        s = Settings(data_dir=tmp_path, channels=["outbox"], **overrides)
        store = MemoryStore(":memory:")
        store.add_many(s.user_name, history[0])
        store.save_profile(s.user_name, profile.to_dict())
        g = SilentGuardian(s, store=store, printer=lambda c, m: None)
        g.sent: list[tuple[Contact, str]] = []  # type: ignore[attr-defined]
        original = g.dispatcher.send

        def capture(contact, message):
            g.sent.append((contact, message))
            return original(contact, message)

        g.dispatcher.send = capture  # type: ignore[method-assign]
        return g

    return factory


def play(g: SilentGuardian, scenario: str, day: date = DAY):
    states = []
    for kind, payload in simulate_day(day, scenario):
        states.append(g.ingest(payload) if kind == "telemetry" else g.tick(payload))
    return states
