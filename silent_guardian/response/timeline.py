"""Encrypted incident timelines and the map page that shows them.

Each incident gets its own random Fernet (AES-128-CBC + HMAC-SHA256) key.
The timeline is encrypted with it and written to disk; the key itself is
*only* placed in the link sent to trusted contacts. Whoever holds the link
can read the timeline; someone who steals the server's disk cannot.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from silent_guardian.memory.profile import LifeProfile
from silent_guardian.models import Telemetry


def new_key() -> str:
    return Fernet.generate_key().decode()


def build_timeline(user: str, incident_id: str, readings: list[Telemetry],
                   profile: LifeProfile | None, reasons: list[str]) -> dict[str, Any]:
    return {
        "incident": incident_id,
        "user": user,
        "reasons": reasons,
        "points": [
            {"ts": t.ts.isoformat(), "lat": round(t.lat, 6), "lon": round(t.lon, 6),
             "speed_kmh": round(t.speed_kmh, 1), "battery": round(t.battery), "label": t.label}
            for t in readings
        ],
        "normal_route": [list(p) for p in profile.route] if profile else [],
        "places": [
            {"name": p.name, "lat": p.lat, "lon": p.lon, "kind": p.kind}
            for p in ([profile.origin, profile.home, *profile.places] if profile else [])
        ],
    }


def write_encrypted(directory: Path, incident_id: str, key: str, timeline: dict[str, Any]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{incident_id}.enc"
    path.write_bytes(Fernet(key.encode()).encrypt(json.dumps(timeline).encode()))
    return path


def read_encrypted(directory: Path, incident_id: str, key: str) -> dict[str, Any]:
    path = directory / f"{incident_id}.enc"
    try:
        return json.loads(Fernet(key.encode()).decrypt(path.read_bytes()))
    except (InvalidToken, ValueError) as exc:
        raise PermissionError("Wrong timeline key") from exc


def render_map_html(tl: dict[str, Any]) -> str:
    """A self-contained Leaflet page: normal route (blue), today's path (red), last point."""
    pts = tl["points"]
    rows = "".join(
        f"<tr><td>{html.escape(p['ts'][11:16])}</td><td>{html.escape(p.get('label') or '')}</td>"
        f"<td>{p['speed_kmh']}</td><td>{p['battery']}%</td></tr>"
        for p in pts[::-1][:60]
    )
    reasons = "".join(f"<li>{html.escape(r)}</li>" for r in tl.get("reasons", []))
    data = json.dumps(tl)
    title = f"Silent Guardian - {html.escape(tl['user'])} - {html.escape(tl['incident'])}"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
 body{{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#0f1115;color:#e8e8e8}}
 header{{padding:14px 18px;background:#b3261e}} header h1{{margin:0;font-size:18px}}
 header p{{margin:4px 0 0;opacity:.9;font-size:13px}}
 #map{{height:58vh}} main{{padding:12px 18px}} ul{{margin:6px 0 14px 18px;padding:0}}
 table{{border-collapse:collapse;width:100%;font-size:13px}} td,th{{padding:4px 8px;border-bottom:1px solid #2a2d35;text-align:left}}
 .legend span{{display:inline-block;width:14px;height:4px;margin:0 6px 2px 12px;vertical-align:middle}}
</style></head><body>
<header><h1>🚨 {html.escape(tl['user'])} - incident {html.escape(tl['incident'])}</h1>
<p class="legend">Encrypted timeline <span style="background:#4f8cff"></span>normal route
<span style="background:#ff4d4d"></span>today</p></header>
<div id="map"></div>
<main><h3>Why the agent raised the alarm</h3><ul>{reasons}</ul>
<h3>Latest readings</h3><table><tr><th>Time</th><th>Place</th><th>km/h</th><th>Battery</th></tr>{rows}</table></main>
<script>
const tl = {data};
const map = L.map('map');
L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png',{{maxZoom:19,attribution:'&copy; OpenStreetMap'}}).addTo(map);
const today = tl.points.map(p => [p.lat, p.lon]);
const bounds = [];
if (tl.normal_route.length) {{ const r = L.polyline(tl.normal_route,{{color:'#4f8cff',weight:5,opacity:.6}}).addTo(map); bounds.push(...tl.normal_route); }}
if (today.length) {{ L.polyline(today,{{color:'#ff4d4d',weight:4}}).addTo(map); bounds.push(...today);
  const last = tl.points[tl.points.length-1];
  L.circleMarker([last.lat,last.lon],{{radius:10,color:'#fff',fillColor:'#ff1f1f',fillOpacity:1}}).addTo(map)
   .bindPopup('Last seen '+last.ts.slice(11,16)+'<br>'+(last.label||'')+'<br>battery '+last.battery+'%').openPopup(); }}
tl.places.forEach(p => L.marker([p.lat,p.lon]).addTo(map).bindTooltip(p.name));
if (bounds.length) map.fitBounds(bounds,{{padding:[30,30]}}); else map.setView([4.87,7.13],12);
</script></body></html>"""
