import pytest

from conftest import play
from silent_guardian.models import IncidentStatus


@pytest.mark.parametrize("scenario", ["normal", "market", "traffic"])
def test_innocent_days_do_not_alert(make_guardian, scenario):
    g = make_guardian()
    states = play(g, scenario)
    assert g.open_incident() is None
    assert not g.sent
    peak = max(s["assessment"].score for s in states if s.get("assessment"))
    assert peak < 0.4


def test_danger_day_alerts_with_reasons(make_guardian):
    g = make_guardian()
    states = play(g, "danger")
    inc = g.open_incident()
    assert inc is not None and inc.status == IncidentStatus.OPEN
    assert inc.opened_at.hour == 17  # caught before the usual 6pm arrival
    text = " ".join(inc.reasons)
    assert "Off-route" in text and "Stopped" in text
    assert any("Not traffic" in r for r in inc.ruled_out)
    alerts = [m for c, m in g.sent if "SILENT GUARDIAN ALERT" in m]
    assert len(alerts) == 3  # one per trusted contact
    assert "Eleme Junction" in alerts[0]
    assert g.s.safe_word not in alerts[0]  # the safe word is never revealed
    # phone switched off afterwards -> exactly one "went silent" update
    silent = [m for c, m in g.sent if "SILENT (switched off" in m]
    assert len(silent) == 3
    assert any(s.get("assessment") and s["assessment"].score > 0.9 for s in states)


def test_phone_dying_on_usual_road_is_watch_not_alert(make_guardian):
    g = make_guardian()
    states = play(g, "phone_off")
    assert g.open_incident() is None
    assert any(s.get("decision") == "WATCH" for s in states)


def test_alert_requires_persistence(make_guardian):
    quick = make_guardian()
    play(quick, "danger")
    patient = make_guardian(alert_persistence=6, instant_alert_threshold=0.99)
    play(patient, "danger")
    gap = patient.open_incident().opened_at - quick.open_incident().opened_at
    assert gap.total_seconds() >= 4 * 60  # waited for more confirming readings
