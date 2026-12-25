"""Timeline encryption, server endpoints, plug-ins and the graph fallback."""

import json
import threading
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from conftest import play
from silent_guardian.agent.graph import MiniGraph
from silent_guardian.detectors import Detector, build_detectors, register, registered
from silent_guardian.models import Signal
from silent_guardian.reasoning import combine
from silent_guardian.response import timeline as tl
from silent_guardian.server import make_handler, parse_telemetry


def test_timeline_encryption_roundtrip(tmp_path):
    key = tl.new_key()
    tl.write_encrypted(tmp_path, "SG-ABC123", key, {"points": [1, 2, 3]})
    assert b"points" not in (tmp_path / "SG-ABC123.enc").read_bytes()
    assert tl.read_encrypted(tmp_path, "SG-ABC123", key) == {"points": [1, 2, 3]}
    with pytest.raises(PermissionError):
        tl.read_encrypted(tmp_path, "SG-ABC123", tl.new_key())


def test_map_html_escapes_labels():
    html = tl.render_map_html({"incident": "SG-1", "user": "<b>x</b>", "reasons": ["<script>"],
                               "points": [], "normal_route": [], "places": []})
    assert "<script>" not in html.split("<script src")[0] and "&lt;script&gt;" in html


def test_noisy_or_and_explanations():
    risk = [Signal("a", 1.0, 0.5, "a"), Signal("b", 1.0, 0.5, "b")]
    score, raw = combine(risk)
    assert raw == pytest.approx(0.75)
    score, _ = combine(risk + [Signal("home", 1.0, 0.8, "home", polarity=-1)])
    assert score == pytest.approx(0.75 * 0.2)


def test_parse_owntracks_and_traccar():
    t = parse_telemetry({"_type": "location", "lat": 4.9, "lon": 7.2, "tst": 1767200000, "batt": 55, "vel": 12})
    assert (t.lat, t.battery, t.speed_kmh, t.source) == (4.9, 55, 12, "owntracks")
    t = parse_telemetry({"latitude": 4.9, "longitude": 7.2, "speed": 10, "timestamp": "2026-12-15T17:00:00"})
    assert t.speed_kmh == pytest.approx(18.52)
    with pytest.raises(ValueError):
        parse_telemetry({"lat": 1})


def test_custom_detector_plugin(make_guardian):
    @register
    class AlwaysWorried(Detector):
        name = "test_always_worried"
        weight = 0.99

        def evaluate(self, ctx):
            return self.signal(1.0, "test detector says panic")

    try:
        assert "test_always_worried" in registered()
        g = make_guardian()
        g.detectors = build_detectors()
        play(g, "normal")
        inc = g.open_incident()
        assert inc is not None and "test detector says panic" in inc.reasons
        g2 = make_guardian(disabled_detectors=["test_always_worried"])
        play(g2, "normal")
        assert g2.open_incident() is None
    finally:
        from silent_guardian.detectors import base

        base._REGISTRY.pop("test_always_worried", None)


def test_broken_detector_does_not_crash(make_guardian):
    class Broken(Detector):
        name = "broken"

        def evaluate(self, ctx):
            raise RuntimeError("boom")

    g = make_guardian()
    g.detectors.append(Broken())
    play(g, "normal")  # must not raise


def test_minigraph_matches_langgraph(make_guardian):
    from silent_guardian.agent import graph as graph_mod

    g = make_guardian()
    real_cls, real_have = graph_mod.StateGraph, graph_mod.HAVE_LANGGRAPH
    try:
        graph_mod.HAVE_LANGGRAPH = False
        g.graph = graph_mod.build_graph(g)
        assert isinstance(g.graph, MiniGraph)
        play(g, "danger")
        assert g.open_incident() is not None
    finally:
        graph_mod.StateGraph, graph_mod.HAVE_LANGGRAPH = real_cls, real_have


def test_http_server_end_to_end(make_guardian):
    g = make_guardian(validate_twilio_signature=False)
    play(g, "danger")
    inc = g.open_incident()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(g))
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        health = json.loads(urllib.request.urlopen(base + "/health").read())
        assert health["learned"] is True

        page = urllib.request.urlopen(f"{base}/t/{inc.id}/{inc.timeline_key}").read().decode()
        assert "Eleme Junction" in page
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"{base}/t/{inc.id}/{tl.new_key()}")

        form = urllib.parse.urlencode({"From": g.s.trusted_contacts[0].address, "Body": "STATUS"}).encode()
        xml = urllib.request.urlopen(base + "/webhooks/twilio", data=form).read().decode()
        assert "<Message>" in xml and inc.id in xml

        req = urllib.request.Request(base + "/api/telemetry", method="POST",
                                     data=json.dumps({"lat": 4.82, "lon": 7.05, "ts": "2026-12-15T18:47:00",
                                                      "battery": 5}).encode())
        out = json.loads(urllib.request.urlopen(req).read())
        assert out["incident"] == inc.id
    finally:
        httpd.shutdown()


def test_ingest_token_required(make_guardian):
    g = make_guardian(ingest_token="secret")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(g))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/api/telemetry"
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(urllib.request.Request(url, data=b"{}", method="POST"))
        assert e.value.code == 401
    finally:
        httpd.shutdown()


def test_example_plugins_load(monkeypatch, make_guardian):
    from silent_guardian.channels import base as ch_base
    from silent_guardian.detectors import base as det_base, load_plugins

    monkeypatch.setenv("UNSAFE_ZONES", "4.8233,7.0570,800,Eleme Junction")
    try:
        load_plugins("examples.plugins.unsafe_zones,examples.plugins.telegram_channel")
        assert "unsafe_zone" in registered()
        assert "telegram" in ch_base.registered_channels()
        g = make_guardian()
        g.detectors = build_detectors()
        play(g, "danger")
        inc = g.open_incident()
        assert any("danger zone: Eleme Junction" in r for r in inc.reasons)
    finally:
        det_base._REGISTRY.pop("unsafe_zone", None)
        ch_base._CHANNELS.pop("telegram", None)
