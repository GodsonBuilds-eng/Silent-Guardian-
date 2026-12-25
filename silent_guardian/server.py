"""HTTP server: phone telemetry in, WhatsApp replies in, encrypted timelines out.

Routes
------
GET  /health                         liveness probe
POST /api/telemetry                  JSON reading, or an OwnTracks / Traccar payload
POST /api/tick                       heartbeat (the server also ticks itself every minute)
POST /webhooks/twilio                Twilio WhatsApp/SMS inbound webhook (replies YES / Mango ...)
GET  /t/<incident>/<key>             decrypt and show an incident timeline map
GET  /api/incidents                  list incidents (requires INGEST_TOKEN)

Standard library only - no web framework needed.
"""

from __future__ import annotations

import base64
import hmac
import json
import logging
import re
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs
from xml.sax.saxutils import escape

from silent_guardian.agent.guardian import SilentGuardian
from silent_guardian.models import Telemetry
from silent_guardian.response import timeline as tl

log = logging.getLogger(__name__)


def parse_telemetry(body: dict) -> Telemetry:
    """Accept our own format, OwnTracks (``_type: location``) or Traccar-style keys."""
    if body.get("_type") == "location":  # OwnTracks
        return Telemetry(
            ts=datetime.fromtimestamp(int(body["tst"])),
            lat=float(body["lat"]), lon=float(body["lon"]),
            speed_kmh=float(body.get("vel", 0) or 0), battery=float(body.get("batt", 100) or 100),
            accuracy_m=float(body.get("acc", 15) or 15), label=body.get("desc"), source="owntracks",
        )
    lat = body.get("lat", body.get("latitude"))
    lon = body.get("lon", body.get("longitude"))
    if lat is None or lon is None:
        raise ValueError("lat/lon required")
    ts = body.get("ts") or body.get("timestamp")
    if isinstance(ts, (int, float)):
        ts = datetime.fromtimestamp(ts / 1000 if ts > 1e12 else ts)
    elif isinstance(ts, str):
        ts = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
    else:
        ts = datetime.now()
    speed = body.get("speed_kmh")
    if speed is None and body.get("speed") is not None:  # Traccar sends knots
        speed = float(body["speed"]) * 1.852
    return Telemetry(
        ts=ts, lat=float(lat), lon=float(lon), speed_kmh=float(speed or 0),
        battery=float(body.get("battery", body.get("batt", 100)) or 100),
        accuracy_m=float(body.get("accuracy_m", body.get("accuracy", 15)) or 15),
        label=body.get("label"), source=body.get("source", "api"),
    )


def make_handler(guardian: SilentGuardian):
    s = guardian.s

    class Handler(BaseHTTPRequestHandler):
        server_version = "SilentGuardian/1.0"

        def log_message(self, fmt, *args):  # route to logging, not stderr
            log.info("%s - %s", self.address_string(), fmt % args)

        # ---------------------------------------------------------- helpers
        def _send(self, code: int, body: str | bytes, ctype: str = "application/json") -> None:
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(data)

        def _json(self, code: int, obj) -> None:
            self._send(code, json.dumps(obj, default=str))

        def _body(self) -> bytes:
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(min(n, 1_000_000))

        def _authorised(self) -> bool:
            if not s.ingest_token:
                return True
            auth = self.headers.get("Authorization", "")
            if auth.startswith("Basic "):  # OwnTracks / Traccar: any username, password = token
                try:
                    _, _, password = base64.b64decode(auth[6:]).decode().partition(":")
                except ValueError:
                    return False
                return hmac.compare_digest(password, s.ingest_token)
            token = auth.removeprefix("Bearer ") if auth.startswith("Bearer ") else self.headers.get("X-Guardian-Token", "")
            return hmac.compare_digest(token, s.ingest_token)

        # ---------------------------------------------------------- routes
        def do_GET(self):
            if self.path == "/health":
                return self._json(200, {"ok": True, "user": guardian.user,
                                        "learned": guardian.profile is not None})
            m = re.fullmatch(r"/t/(SG-[0-9A-F]{6})/([A-Za-z0-9_\-=]{40,})", self.path)
            if m:
                try:
                    data = tl.read_encrypted(s.timelines_dir, m.group(1), m.group(2))
                except (PermissionError, FileNotFoundError):
                    return self._send(404, "Not found", "text/plain")
                return self._send(200, tl.render_map_html(data), "text/html; charset=utf-8")
            if self.path == "/api/incidents":
                if not self._authorised():
                    return self._json(401, {"error": "unauthorised"})
                return self._json(200, [
                    {k: v for k, v in i.to_dict().items() if k not in ("timeline_key", "timeline_url")}
                    for i in guardian.store.incidents(guardian.user)
                ])
            self._send(404, "Not found", "text/plain")

        def do_POST(self):
            raw = self._body()
            if self.path == "/api/telemetry":
                if not self._authorised():
                    return self._json(401, {"error": "unauthorised"})
                try:
                    body = json.loads(raw or b"{}")
                    if isinstance(body, dict) and body.get("_type") not in (None, "location"):
                        return self._json(200, [])  # other OwnTracks messages (lwt, transition...)
                    items = body if isinstance(body, list) else [body]
                    results = [guardian.ingest(parse_telemetry(b)) for b in items]
                except (ValueError, KeyError, TypeError) as exc:
                    return self._json(400, {"error": str(exc)})
                if isinstance(body, dict) and body.get("_type") == "location":
                    return self._json(200, [])  # OwnTracks expects a JSON array back
                last = results[-1]
                a = last.get("assessment")
                return self._json(200, {
                    "decision": a.decision.value if a else "LEARNING",
                    "score": round(a.score, 3) if a else None,
                    "incident": last.get("incident_id"),
                    "actions": last.get("actions", []),
                })
            if self.path == "/api/tick":
                if not self._authorised():
                    return self._json(401, {"error": "unauthorised"})
                st = guardian.tick()
                return self._json(200, {"actions": st.get("actions", [])})
            if self.path.startswith("/webhooks/twilio"):
                form = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
                if s.validate_twilio_signature and s.twilio_auth_token:
                    from twilio.request_validator import RequestValidator

                    url = s.public_base_url + self.path
                    if not RequestValidator(s.twilio_auth_token).validate(
                            url, form, self.headers.get("X-Twilio-Signature", "")):
                        return self._send(403, "Invalid signature", "text/plain")
                st = guardian.handle_reply(form.get("From", ""), form.get("Body", ""))
                reply = st.get("reply")
                twiml = "<Response>" + (f"<Message>{escape(reply)}</Message>" if reply else "") + "</Response>"
                return self._send(200, '<?xml version="1.0" encoding="UTF-8"?>' + twiml, "application/xml")
            self._send(404, "Not found", "text/plain")

    return Handler


def serve(guardian: SilentGuardian, host: str = "0.0.0.0", port: int = 8080, tick_seconds: int = 60) -> None:
    httpd = ThreadingHTTPServer((host, port), make_handler(guardian))
    stop = threading.Event()

    def ticker():
        while not stop.wait(tick_seconds):
            try:
                st = guardian.tick()
                for a in st.get("actions", []):
                    log.info("tick: %s", a)
            except Exception:
                log.exception("tick failed")

    threading.Thread(target=ticker, daemon=True).start()
    print(f"Silent Guardian listening on http://{host}:{port}  (Ctrl+C to stop)")
    print(f"  Telemetry:  POST {guardian.s.public_base_url}/api/telemetry")
    print(f"  Twilio:     {guardian.s.public_base_url}/webhooks/twilio")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        httpd.server_close()
