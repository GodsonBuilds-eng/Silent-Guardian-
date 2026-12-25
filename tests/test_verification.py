from datetime import datetime

from conftest import DAY, play
from silent_guardian.models import IncidentStatus

LATER = datetime.combine(DAY, datetime.min.time()).replace(hour=18, minute=20)


def _alerted(make_guardian):
    g = make_guardian()
    play(g, "danger")
    assert g.open_incident() is not None
    g.sent.clear()
    return g


def test_safe_word_from_user_cancels(make_guardian):
    g = _alerted(make_guardian)
    inc_id = g.open_incident().id
    st = g.handle_reply(g.s.user_address, "  mango ", now=LATER)
    assert g.open_incident() is None
    assert g.store.get_incident(inc_id).status == IncidentStatus.CANCELLED
    assert "cancelled" in st["reply"].lower()
    assert all("confirmed they are safe" in m for _, m in g.sent)


def test_safe_word_from_someone_else_does_not_cancel(make_guardian):
    g = _alerted(make_guardian)
    g.handle_reply(g.s.trusted_contacts[1].address, "Mango", now=LATER)
    g.handle_reply("whatsapp:+15550001111", "Mango", now=LATER)
    assert g.open_incident() is not None


def test_contact_yes_escalates_to_authority(make_guardian):
    g = _alerted(make_guardian)
    mum = g.s.trusted_contacts[0]
    st = g.handle_reply(mum.address, "YES", now=LATER)
    inc = g.store.get_incident(st["incident_id"])
    assert inc.status == IncidentStatus.ESCALATED
    authority = [m for c, m in g.sent if c.role == "authority"]
    assert authority and "EMERGENCY" in authority[0]
    others = [c.name for c, m in g.sent if c.role != "authority"]
    assert mum.name not in others and len(others) == 2


def test_duress_word_fakes_cancel_but_escalates(make_guardian):
    g = _alerted(make_guardian)
    st = g.handle_reply(g.s.user_address, "Pawpaw", now=LATER)
    assert st["reply"] == "Okay. Alert cancelled. Glad you are safe."
    inc = g.store.get_incident(st["incident_id"])
    assert inc.status == IncidentStatus.DURESS
    assert any(c.role == "authority" and "DURESS" in m for c, m in g.sent)
    assert sum("DURESS code" in m for c, m in g.sent if c.role == "trusted") == 3


def test_duress_word_is_a_panic_button_without_incident(make_guardian):
    g = make_guardian()
    st = g.handle_reply(g.s.user_address, "pawpaw", now=LATER)
    assert st["incident_id"] is not None
    assert g.store.get_incident(st["incident_id"]).status == IncidentStatus.DURESS


def test_contact_safe_resolves_and_status_reports(make_guardian):
    g = _alerted(make_guardian)
    friend = g.s.trusted_contacts[2]
    st = g.handle_reply(friend.address, "status", now=LATER)
    assert "Eleme Junction" in st["reply"]
    st = g.handle_reply(friend.address, "SAFE", now=LATER)
    assert g.store.get_incident(st["incident_id"]).status == IncidentStatus.RESOLVED


def test_reply_without_incident(make_guardian):
    g = make_guardian()
    st = g.handle_reply(g.s.trusted_contacts[0].address, "YES", now=LATER)
    assert "No active" in st["reply"]
    assert not g.sent
