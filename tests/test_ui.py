"""Unit tests for TUI, Web viewer, and Dashboard UI."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from rich.panel import Panel

from ufo_dap_zero.config import AppConfig, LocationConfig, LoggingConfig
from ufo_dap_zero.sensors.flights import FlightInfo
from ufo_dap_zero.ui.dashboard import DashboardUI, get_local_ip
from ufo_dap_zero.ui.tui import AppState, TerminalUI
from ufo_dap_zero.ui.web import _scan_events, start_web_viewer


class TestTUI(unittest.TestCase):
    def test_app_state_update_and_snapshot(self) -> None:
        state = AppState()
        state.update(camera_name="USB:0", fps=7.5, paused=True, unknown_attr=123)
        snap = state.snapshot()
        self.assertEqual(snap["camera_name"], "USB:0")
        self.assertEqual(snap["fps"], 7.5)
        self.assertTrue(snap["paused"])
        self.assertNotIn("unknown_attr", snap)

    def test_terminal_ui_render(self) -> None:
        state = AppState(camera_name="FILE:sky.mp4", fps=8.0, web_url="http://127.0.0.1:8080")
        tui = TerminalUI(state, refresh_hz=20)
        self.assertEqual(tui.refresh_hz, 10)  # clamped to [1, 10]
        panel_live = tui._render()
        self.assertIsInstance(panel_live, Panel)

        state.update(paused=True, web_url="")
        panel_paused = tui._render()
        self.assertIsInstance(panel_paused, Panel)


class TestWebViewer(unittest.TestCase):
    def test_scan_events_handles_empty_valid_and_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.assertEqual(_scan_events(base / "missing"), [])

            ev1 = base / "2026-11-25" / "event_100000_aaa"
            ev1.mkdir(parents=True)
            (ev1 / "metadata.json").write_text(
                json.dumps({"timestamp": "2026-11-25T10:00:00", "motion": {}, "ai_verdict": {"is_anomaly": False}}),
                encoding="utf-8",
            )
            ev2 = base / "2026-11-25" / "event_100500_bad"
            ev2.mkdir(parents=True)
            (ev2 / "metadata.json").write_text("{corrupt json", encoding="utf-8")

            events = _scan_events(base)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["folder"], "event_100000_aaa")

    def test_start_web_viewer_routes_via_flask_test_client(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ev = base / "2026-11-25" / "event_100000_aaa"
            ev.mkdir(parents=True)
            (ev / "crop.jpg").write_bytes(b"jpegdata")
            (ev / "metadata.json").write_text(
                json.dumps({
                    "timestamp": "2026-11-25T10:00:00",
                    "motion": {"velocity_px_per_sec": 12.0, "duration_sec": 1.0},
                    "ai_verdict": {"classification": "bird", "confidence": 0.9, "description": "Bird", "is_anomaly": False},
                }),
                encoding="utf-8",
            )

            captured_app = {}

            class FakeThread:
                def __init__(self, target=None, name=None, daemon=None):
                    # Extract Flask app from closure in start_web_viewer
                    for cell in (target.__closure__ or ()):
                        if hasattr(cell.cell_contents, "test_client"):
                            captured_app["app"] = cell.cell_contents

                def start(self):
                    pass

            loc = LocationConfig(latitude=32.08, longitude=34.78, radius_km=50)
            flight = FlightInfo(callsign="ELY1", distance_km=5.0, altitude_ft=10000, speed_kts=300, heading_deg=90)
            with patch("ufo_dap_zero.ui.web.threading.Thread", FakeThread), \
                 patch("ufo_dap_zero.sensors.fetch_nearby_flights", return_value=[flight]):
                start_web_viewer(base, location_cfg=loc)
                client = captured_app["app"].test_client()

                self.assertEqual(client.get("/").status_code, 200)
                self.assertEqual(client.get("/radar").status_code, 200)
                ev_res = client.get("/api/events")
                self.assertEqual(ev_res.status_code, 200)
                self.assertEqual(len(ev_res.get_json()), 1)

                fl_res = client.get("/api/flights")
                self.assertEqual(fl_res.status_code, 200)
                self.assertEqual(fl_res.get_json()["flights"][0]["callsign"], "ELY1")

                file_res = client.get("/files/2026-11-25/event_100000_aaa/crop.jpg")
                self.assertEqual(file_res.status_code, 200)
                self.assertEqual(file_res.data, b"jpegdata")


class TestDashboardUI(unittest.TestCase):
    def test_get_local_ip_fallback(self) -> None:
        with patch("ufo_dap_zero.ui.dashboard.socket.socket", side_effect=OSError("no net")):
            self.assertEqual(get_local_ip(), "127.0.0.1")

    def test_render_main_and_load_log_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ev = base / "2026-11-25" / "event_100000_xyz"
            ev.mkdir(parents=True)
            (ev / "metadata.json").write_text(json.dumps({"event_id": "xyz"}), encoding="utf-8")

            cfg = AppConfig(logging=LoggingConfig(base_dir=tmp))
            ui = DashboardUI(cfg, Path(tmp) / "config.yaml", run_capture_fn=MagicMock())
            self.assertIsInstance(ui._render_main(), Panel)
            cfg.ui.web_enabled = True
            self.assertIsInstance(ui._render_main(), Panel)

            entries = ui._load_log_entries()
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["event_id"], "xyz")

    def test_find_sample_videos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            vid = Path(tmp) / "demo.mp4"
            vid.write_bytes(b"mp4")
            ui = DashboardUI(AppConfig(), "config.yaml", run_capture_fn=MagicMock())
            with patch("ufo_dap_zero.ui.dashboard.Path.home", return_value=Path(tmp)):
                found = ui._find_sample_videos()
            self.assertTrue(any(p.name == "demo.mp4" for p in found))


if __name__ == "__main__":
    unittest.main()
