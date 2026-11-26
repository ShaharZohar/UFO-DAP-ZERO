"""Optional lightweight Flask web viewer for browsing logged events on LAN."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any, Dict, List


_HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>UFO-DAP-ZERO Dashboard</title>
  <style>
    body { font-family: system-ui, sans-serif; background: #0d1117; color: #e6edf3; margin: 16px; }
    h1 { font-size: 1.2rem; margin: 0 0 12px 0; }
    .layout { display: grid; grid-template-columns: 380px 1fr; gap: 18px; align-items: start; }
    @media (max-width: 860px) { .layout { grid-template-columns: 1fr; } }
    .radar-box { background: #08120d; border: 1px solid #1b432c; border-radius: 10px; padding: 12px; position: sticky; top: 12px; }
    canvas { display: block; margin: 0 auto 10px auto; border-radius: 50%; background: radial-gradient(circle, #0b1f14 0%, #050d09 100%); box-shadow: 0 0 20px rgba(0,255,120,0.15); }
    .flist { max-height: 200px; overflow-y: auto; font-family: ui-monospace, monospace; font-size: 0.78rem; }
    .frow { padding: 5px 6px; border-bottom: 1px solid #132d1e; cursor: pointer; display: flex; justify-content: space-between; }
    .frow:hover, .frow.active { background: #143622; color: #fff; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(270px, 1fr)); gap: 12px; }
    .card { background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 10px; }
    .card.anomaly { border-color: #f85149; }
    .thumbs { display: flex; gap: 8px; margin-bottom: 8px; }
    .thumbs img { height: 95px; object-fit: cover; border-radius: 4px; border: 1px solid #30363d; }
    .badge { display: inline-block; padding: 2px 6px; border-radius: 4px; font-size: 0.72rem; font-weight: 600; }
    .badge.anom { background: #da3633; color: #fff; }
    .badge.norm { background: #238636; color: #fff; }
    .badge.pend { background: #9e6a03; color: #fff; }
    pre { background: #0d1117; padding: 6px; border-radius: 4px; font-size: 0.7rem; overflow-x: auto; max-height: 130px; }
    a { color: #58a6ff; }
  </style>
</head>
<body>
  <h1>UFO-DAP-ZERO &mdash; Live Radar &amp; Captured Events ({{ events|length }})</h1>
  <div class="layout">
    <div class="radar-box">
      <div style="display:flex;justify-content:space-between;font-size:0.8rem;margin-bottom:8px;color:#8be9a8;">
        <strong>LIVE RADAR</strong>
        <span id="loc">Locating...</span>
      </div>
      <canvas id="scope" width="320" height="320"></canvas>
      <div id="sel" style="font-size:0.8rem;margin-bottom:8px;color:#fff;font-family:ui-monospace,monospace;">Select a flight</div>
      <div class="flist" id="list"></div>
    </div>
    <div class="grid">
      {% for ev in events %}
      <div class="card {% if ev.ai.is_anomaly %}anomaly{% endif %}">
        <div class="thumbs">
          <a href="/files/{{ ev.date }}/{{ ev.folder }}/crop.jpg" target="_blank">
            <img src="/files/{{ ev.date }}/{{ ev.folder }}/crop.jpg" alt="crop">
          </a>
          <a href="/files/{{ ev.date }}/{{ ev.folder }}/full_frame.jpg" target="_blank">
            <img src="/files/{{ ev.date }}/{{ ev.folder }}/full_frame.jpg" alt="full">
          </a>
        </div>
        <div>
          {% if ev.ai.is_anomaly %}
            <span class="badge anom">ANOMALY</span>
          {% elif ev.ai.status == 'pending_ai' %}
            <span class="badge pend">PENDING AI</span>
          {% else %}
            <span class="badge norm">{{ ev.ai.classification|upper }}</span>
          {% endif %}
          <strong>{{ ev.ai.classification }}</strong> ({{ "%.2f"|format(ev.ai.confidence|default(0)) }})
        </div>
        <p style="font-size:0.82rem;margin:6px 0;">{{ ev.ai.description }}</p>
        <div style="font-size:0.74rem;color:#8b949e;">
          {{ ev.timestamp }} &bull; {{ ev.motion.velocity_px_per_sec }} px/s &bull; {{ ev.motion.duration_sec }}s
        </div>
        <details style="margin-top:6px;">
          <summary style="cursor:pointer;font-size:0.74rem;">metadata.json</summary>
          <pre>{{ ev.raw_json }}</pre>
        </details>
      </div>
      {% endfor %}
    </div>
  </div>
  <script>
    const cvs = document.getElementById('scope'), ctx = cvs.getContext('2d');
    const cx = cvs.width/2, cy = cvs.height/2, R = 142;
    let flights = [], radiusKm = 50, selIdx = 0, sweep = 0;

    async function poll() {
      try {
        const res = await fetch('/api/flights');
        const data = await res.json();
        flights = data.flights || [];
        radiusKm = data.radius_km || 50;
        document.getElementById('loc').textContent = data.lat != null ? `${data.lat.toFixed(2)}, ${data.lon.toFixed(2)} (${radiusKm}km)` : 'Location not set';
        renderList();
      } catch {}
    }

    function renderList() {
      const list = document.getElementById('list');
      list.innerHTML = flights.length ? flights.map((f, i) =>
        `<div class="frow ${i===selIdx?'active':''}" onclick="selIdx=${i};renderList();updateSel();">
          <span><b>${f.callsign}</b></span><span>${f.distance_km}km &bull; ${f.altitude_ft ?? '?'}ft</span>
        </div>`
      ).join('') : '<div style="color:#6b8f77">No flights in range</div>';
      updateSel();
    }

    function updateSel() {
      const f = flights[selIdx];
      document.getElementById('sel').innerHTML = f ?
        `<b>${f.callsign}</b> (${f.aircraft_type||'Aircraft'}) &bull; ${f.distance_km}km @ ${f.bearing_deg}&deg;<br>Alt: ${f.altitude_ft??'?'}ft &bull; Spd: ${f.speed_kts??'?'}kt &bull; Hdg: ${f.heading_deg??'?'}&deg;` :
        'No aircraft selected';
    }

    function draw() {
      ctx.clearRect(0, 0, cvs.width, cvs.height);
      ctx.strokeStyle = 'rgba(40, 220, 110, 0.28)';
      ctx.lineWidth = 1;
      [0.33, 0.66, 1].forEach(k => { ctx.beginPath(); ctx.arc(cx, cy, R*k, 0, Math.PI*2); ctx.stroke(); });
      ctx.beginPath(); ctx.moveTo(cx-R, cy); ctx.lineTo(cx+R, cy); ctx.moveTo(cx, cy-R); ctx.lineTo(cx, cy+R); ctx.stroke();

      const rad = (sweep - 90) * Math.PI / 180;
      const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, R);
      grad.addColorStop(0, 'rgba(0,255,120,0.04)');
      grad.addColorStop(1, 'rgba(0,255,120,0.32)');
      ctx.fillStyle = grad;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R, rad - 0.35, rad); ctx.closePath(); ctx.fill();
      ctx.strokeStyle = '#4aff91'; ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(rad)*R, cy + Math.sin(rad)*R); ctx.stroke();

      flights.forEach((f, i) => {
        const bRad = (f.bearing_deg - 90) * Math.PI / 180;
        const d = Math.min(1, Math.max(0.08, f.distance_km / radiusKm)) * R;
        const x = cx + Math.cos(bRad) * d, y = cy + Math.sin(bRad) * d;
        const isSel = i === selIdx;
        ctx.fillStyle = isSel ? '#ffd43b' : '#ff4d4d';
        ctx.beginPath(); ctx.arc(x, y, isSel ? 5 : 3.8, 0, Math.PI*2); ctx.fill();
        if (f.heading_deg != null) {
          const hRad = (f.heading_deg - 90) * Math.PI / 180;
          ctx.strokeStyle = ctx.fillStyle; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + Math.cos(hRad)*12, y + Math.sin(hRad)*12); ctx.stroke();
        }
        ctx.fillStyle = isSel ? '#ffd43b' : '#e6edf3'; ctx.font = '10px monospace'; ctx.fillText(f.callsign, x + 6, y + 3);
      });
      sweep = (sweep + 1.8) % 360;
      requestAnimationFrame(draw);
    }

    poll(); setInterval(poll, 5000); draw();
  </script>
</body>
</html>"""


def _scan_events(base_dir: Path, limit: int = 60) -> List[Dict[str, Any]]:
    if not base_dir.exists():
        return []
    dirs = sorted(
        (p for p in base_dir.glob("*/event_*") if p.is_dir()),
        key=lambda p: (p.parent.name, p.name),
        reverse=True,
    )[:limit]

    events: List[Dict[str, Any]] = []
    for d in dirs:
        meta_file = d / "metadata.json"
        if not meta_file.exists():
            continue
        try:
            raw_text = meta_file.read_text(encoding="utf-8")
            data = json.loads(raw_text)
        except Exception:
            continue
        events.append(
            {
                "date": d.parent.name,
                "folder": d.name,
                "timestamp": data.get("timestamp", ""),
                "motion": data.get("motion", {}),
                "ai": data.get("ai_verdict", {}),
                "raw_json": raw_text,
            }
        )
    return events


_RADAR_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>UFO-DAP-ZERO Flight Radar</title>
  <style>
    body { margin: 0; background: #050a08; color: #b6f5c8; font-family: ui-monospace, monospace; display: flex; flex-direction: column; align-items: center; padding: 14px; }
    header { display: flex; gap: 16px; align-items: center; margin-bottom: 10px; font-size: 0.9rem; }
    a { color: #3fb950; }
    .wrap { display: flex; flex-wrap: wrap; gap: 18px; align-items: flex-start; justify-content: center; }
    canvas { border-radius: 50%; background: radial-gradient(circle, #0b1f14 0%, #050d09 100%); box-shadow: 0 0 24px rgba(0,255,120,0.18); cursor: pointer; }
    .panel { width: 280px; background: #0a1410; border: 1px solid #1b432c; border-radius: 8px; padding: 12px; font-size: 0.85rem; }
    .row { padding: 6px; border-bottom: 1px solid #132d1e; cursor: pointer; }
    .row:hover, .row.active { background: #143622; }
  </style>
</head>
<body>
  <header>
    <strong>UFO-DAP-ZERO LIVE RADAR</strong>
    <span id="loc">Locating...</span>
    <a href="/">[Event Logs]</a>
  </header>
  <div class="wrap">
    <canvas id="scope" width="420" height="420"></canvas>
    <div class="panel">
      <div id="sel" style="margin-bottom:10px;color:#fff;">Click a blip or flight</div>
      <div id="list"></div>
    </div>
  </div>
  <script>
    const cvs = document.getElementById('scope'), ctx = cvs.getContext('2d');
    const cx = cvs.width/2, cy = cvs.height/2, R = 185;
    let flights = [], radiusKm = 50, selIdx = 0, sweep = 0, lastFetch = 0;

    async function poll() {
      try {
        const res = await fetch('/api/flights');
        const data = await res.json();
        flights = data.flights || [];
        radiusKm = data.radius_km || 50;
        document.getElementById('loc').textContent = data.lat != null ? `${data.lat.toFixed(2)}, ${data.lon.toFixed(2)} (${radiusKm}km)` : 'Location not set';
        lastFetch = performance.now();
        renderList();
      } catch {}
    }

    function renderList() {
      const list = document.getElementById('list');
      list.innerHTML = flights.length ? flights.map((f, i) =>
        `<div class="row ${i===selIdx?'active':''}" onclick="selIdx=${i};renderList();updateSel();">
          <b>${f.callsign}</b> &bull; ${f.distance_km}km &bull; ${f.altitude_ft ?? '?'}ft
        </div>`
      ).join('') : '<div style="color:#6b8f77">No flights in range</div>';
      updateSel();
    }

    function updateSel() {
      const f = flights[selIdx];
      document.getElementById('sel').innerHTML = f ?
        `<b>${f.callsign}</b> (${f.aircraft_type||'Aircraft'})<br>Dist: ${f.distance_km} km @ ${f.bearing_deg}&deg;<br>Alt: ${f.altitude_ft??'?'} ft &bull; Spd: ${f.speed_kts??'?'} kt &bull; Hdg: ${f.heading_deg??'?'}&deg;` :
        'No aircraft selected';
    }

    function draw() {
      ctx.clearRect(0, 0, cvs.width, cvs.height);
      ctx.strokeStyle = 'rgba(40, 220, 110, 0.25)';
      ctx.lineWidth = 1;
      [0.33, 0.66, 1].forEach(k => { ctx.beginPath(); ctx.arc(cx, cy, R*k, 0, Math.PI*2); ctx.stroke(); });
      ctx.beginPath(); ctx.moveTo(cx-R, cy); ctx.lineTo(cx+R, cy); ctx.moveTo(cx, cy-R); ctx.lineTo(cx, cy+R); ctx.stroke();

      // Rotating sweep wedge
      const rad = (sweep - 90) * Math.PI / 180;
      const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, R);
      grad.addColorStop(0, 'rgba(0,255,120,0.05)');
      grad.addColorStop(1, 'rgba(0,255,120,0.35)');
      ctx.fillStyle = grad;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R, rad - 0.35, rad); ctx.closePath(); ctx.fill();
      ctx.strokeStyle = '#4aff91'; ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(rad)*R, cy + Math.sin(rad)*R); ctx.stroke();

      // Extrapolate & draw blips
      const dt = (performance.now() - lastFetch) / 1000;
      flights.forEach((f, i) => {
        const bRad = (f.bearing_deg - 90) * Math.PI / 180;
        const d = Math.min(1, Math.max(0.08, f.distance_km / radiusKm)) * R;
        const x = cx + Math.cos(bRad) * d, y = cy + Math.sin(bRad) * d;
        const isSel = i === selIdx;
        ctx.fillStyle = isSel ? '#ffd43b' : '#4aff91';
        ctx.beginPath(); ctx.arc(x, y, isSel ? 5.5 : 4, 0, Math.PI*2); ctx.fill();
        if (f.heading_deg != null) {
          const hRad = (f.heading_deg - 90) * Math.PI / 180;
          ctx.strokeStyle = ctx.fillStyle; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + Math.cos(hRad)*14, y + Math.sin(hRad)*14); ctx.stroke();
        }
        ctx.fillStyle = isSel ? '#ffd43b' : '#b6f5c8'; ctx.font = '11px monospace'; ctx.fillText(f.callsign, x + 7, y + 3);
      });
      sweep = (sweep + 1.8) % 360;
      requestAnimationFrame(draw);
    }

    poll(); setInterval(poll, 5000); draw();
  </script>
</body>
</html>"""


def start_web_viewer(
    base_dir: Path,
    host: str = "0.0.0.0",
    port: int = 8080,
    location_cfg: Any = None,
) -> threading.Thread:
    """Lazy-import Flask and run the local log + radar viewer on a daemon thread."""
    from flask import Flask, jsonify, render_template_string, send_from_directory
    from ..sensors import detect_location_by_ip, fetch_nearby_flights

    # Silence Werkzeug request logs so they don't corrupt the TUI
    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    app = Flask("ufo_dap_zero_web")
    resolved_base = base_dir.resolve()

    @app.route("/")
    def index():
        events = _scan_events(resolved_base)
        return render_template_string(_HTML_TEMPLATE, events=events)

    @app.route("/radar")
    def radar():
        return _RADAR_HTML

    @app.route("/api/flights")
    def api_flights():
        if location_cfg is None:
            return jsonify({"lat": None, "lon": None, "radius_km": 50, "flights": []})
        if location_cfg.latitude is None or location_cfg.longitude is None:
            res = detect_location_by_ip()
            if res is not None:
                location_cfg.latitude = res.lat
                location_cfg.longitude = res.lon
                location_cfg.source = "ip"
        if location_cfg.latitude is None or location_cfg.longitude is None:
            return jsonify({"lat": None, "lon": None, "radius_km": location_cfg.radius_km, "flights": []})
        flights = fetch_nearby_flights(
            location_cfg.latitude,
            location_cfg.longitude,
            radius_km=location_cfg.radius_km,
            limit=12,
        )
        return jsonify({
            "lat": location_cfg.latitude,
            "lon": location_cfg.longitude,
            "radius_km": location_cfg.radius_km,
            "flights": [f.to_dict() for f in flights],
        })

    @app.route("/api/events")
    def api_events():
        events = _scan_events(resolved_base)
        return jsonify(
            [
                {
                    "date": e["date"],
                    "folder": e["folder"],
                    "timestamp": e["timestamp"],
                    "motion": e["motion"],
                    "ai_verdict": e["ai"],
                }
                for e in events
            ]
        )

    @app.route("/files/<date>/<folder>/<filename>")
    def serve_file(date: str, folder: str, filename: str):
        target_dir = (resolved_base / date / folder).resolve()
        if not str(target_dir).startswith(str(resolved_base)):
            return ("Forbidden", 403)
        return send_from_directory(str(target_dir), filename)

    thread = threading.Thread(
        target=lambda: app.run(host=host, port=port, debug=False, use_reloader=False),
        name="web-viewer",
        daemon=True,
    )
    thread.start()
    return thread
