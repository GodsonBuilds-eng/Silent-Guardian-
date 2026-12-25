from silent_guardian.geo import distance_to_polyline_m, haversine_m
from silent_guardian.memory import LifeProfile


def test_haversine_known_distance():
    # Port Harcourt -> Lagos is roughly 435 km as the crow flies
    d = haversine_m((4.8156, 7.0498), (6.5244, 3.3792))
    assert 420_000 < d < 450_000


def test_polyline_distance_zero_on_line():
    line = [(4.90, 7.20), (4.88, 7.14)]
    assert distance_to_polyline_m((4.89, 7.17), line) < 5


def test_profile_learns_routine(profile):
    assert profile.days_learned == 14
    assert profile.origin.name == "Farm"
    assert profile.home.name == "Home"
    assert 16 * 60 + 50 <= profile.depart_mean_min <= 17 * 60 + 10
    assert 17 * 60 + 40 <= profile.arrive_mean_min <= 18 * 60 + 15
    assert "Oyigbo Road" in profile.route_labels
    names = [p.name for p in profile.places]
    assert "Oyigbo Market" in names
    market = next(p for p in profile.places if p.name == "Oyigbo Market")
    assert market.days_seen == 4


def test_profile_roundtrip(profile):
    again = LifeProfile.from_dict(profile.to_dict())
    assert again.home.point == profile.home.point
    assert again.corridor == profile.corridor


def test_profile_needs_history():
    import pytest

    from silent_guardian.memory import learn_profile

    with pytest.raises(ValueError):
        learn_profile("x", {})


def test_learning_mode_before_enough_days(tmp_path):
    from silent_guardian import Settings, SilentGuardian
    from silent_guardian.simulation import learning_days

    g = SilentGuardian(Settings(data_dir=tmp_path, channels=["outbox"]))
    _, events = next(learning_days(1))
    st = g.ingest(events[0][1])
    assert st["learning"] is True
    assert "learning normal life" in st["actions"][-1]
    assert haversine_m((0, 0), (0, 0)) == 0
