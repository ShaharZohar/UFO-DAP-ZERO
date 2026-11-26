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
  <title>UFO-DAP-ZERO Logs</title>
  <style>
    body { font-family: system-ui, sans-serif; background: #0d1117; color: #e6edf3; margin: 16px; }
    h1 { font-size: 1.25rem; margin-bottom: 12px; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 14px; }
    .card { background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 10px; }
    .card.anomaly { border-color: #f85149; }
    .thumbs { display: flex; gap: 8px; margin-bottom: 8px; }
    .thumbs img { height: 100px; object-fit: cover; border-radius: 4px; border: 1px solid #30363d; }
    .badge { display: inline-block; padding: 2px 6px; border-radius: 4px; font-size: 0.75rem; font-weight: 600; }
    .badge.anom { background: #da3633; color: #fff; }
    .badge.norm { background: #238636; color: #fff; }
    .badge.pend { background: #9e6a03; color: #fff; }
    pre { background: #0d1117; padding: 6px; border-radius: 4px; font-size: 0.72rem; overflow-x: auto; max-height: 140px; }
    a { color: #58a6ff; }
  </style>
</head>
<body>
  <h1>UFO-DAP-ZERO &mdash; Recent Events ({{ events|length }})</h1>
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
      <p style="font-size:0.85rem;margin:6px 0;">{{ ev.ai.description }}</p>
      <div style="font-size:0.75rem;color:#8b949e;">
        {{ ev.timestamp }} &bull; {{ ev.motion.velocity_px_per_sec }} px/s &bull; {{ ev.motion.duration_sec }}s
      </div>
      <details style="margin-top:6px;">
        <summary style="cursor:pointer;font-size:0.75rem;">metadata.json</summary>
        <pre>{{ ev.raw_json }}</pre>
      </details>
    </div>
    {% endfor %}
  </div>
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


def start_web_viewer(base_dir: Path, host: str = "0.0.0.0", port: int = 8080) -> threading.Thread:
    """Lazy-import Flask and run the local log viewer on a daemon thread."""
    from flask import Flask, jsonify, render_template_string, send_from_directory

    # Silence Werkzeug request logs so they don't corrupt the TUI
    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    app = Flask("ufo_dap_zero_web")
    resolved_base = base_dir.resolve()

    @app.route("/")
    def index():
        events = _scan_events(resolved_base)
        return render_template_string(_HTML_TEMPLATE, events=events)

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
