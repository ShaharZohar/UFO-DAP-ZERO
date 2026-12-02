"""Unit tests for EventLogger."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from ufo_dap_zero.ai.base import AIVerdict
from ufo_dap_zero.config import LoggingConfig, SensorHooksConfig
from ufo_dap_zero.storage.logger import EventLogger
from ufo_dap_zero.vision.tracker import MotionEvent


class TestEventLogger(unittest.TestCase):
    def _make_event(self, event_id: str = "abc12345") -> MotionEvent:
        frame = np.full((240, 320, 3), 50, dtype=np.uint8)
        return MotionEvent(
            event_id=event_id,
            started_at=1700000000.0,
            ended_at=1700000002.0,
            duration_sec=2.0,
            velocity_px_per_sec=15.5,
            centroid_path=[(100.0, 80.0), (131.0, 80.0)],
            peak_bbox=(120, 70, 24, 24),
            peak_frame=frame,
            peak_area=576.0,
            max_brightness_delta=45.0,
            frame_count=3,
        )

    def test_save_event_writes_images_and_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = LoggingConfig(
                base_dir=tmp,
                min_free_mb=0,
                sensor_hooks=SensorHooksConfig(adsb_enabled=True),
            )
            logger = EventLogger(cfg)
            ev_dir, crop_bytes, full_bytes, stats = logger.save_event(
                self._make_event(), camera_source="USB:0"
            )

            self.assertTrue((ev_dir / "full_frame.jpg").exists())
            self.assertTrue((ev_dir / "crop.jpg").exists())
            self.assertTrue((ev_dir / "metadata.json").exists())
            self.assertGreater(len(crop_bytes), 0)
            self.assertGreater(len(full_bytes), 0)
            self.assertEqual(stats["duration_sec"], 2.0)

            meta = json.loads((ev_dir / "metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["event_id"], "abc12345")
            self.assertEqual(meta["camera_source"], "USB:0")
            self.assertEqual(meta["ai_verdict"]["status"], "pending_ai")
            self.assertTrue(meta["sensors"]["adsb"]["enabled"])

    def test_save_manual_snapshot_creates_snap_event(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logger = EventLogger(LoggingConfig(base_dir=tmp, min_free_mb=0))
            frame = np.zeros((120, 160, 3), dtype=np.uint8)
            ev_dir = logger.save_manual_snapshot(frame, "CSI:IMX219")
            self.assertTrue(ev_dir.name.endswith("_snap"))
            meta = json.loads((ev_dir / "metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["event_id"], "snap")

    def test_update_ai_verdict_and_missing_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logger = EventLogger(LoggingConfig(base_dir=tmp, min_free_mb=0))
            ev_dir, _, _, _ = logger.save_event(self._make_event(), "FILE:test.mp4")

            verdict = AIVerdict(
                classification="aircraft",
                confidence=0.95,
                description="Commercial jet",
                is_anomaly=False,
                status="classified",
                provider="ollama:llava",
            )
            flights = [{"callsign": "ELY001", "distance_km": 4.2}]
            logger.update_ai_verdict(ev_dir, verdict, nearby_flights=flights)

            meta = json.loads((ev_dir / "metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["ai_verdict"]["classification"], "aircraft")
            self.assertEqual(meta["sensors"]["adsb"]["nearest_aircraft"]["callsign"], "ELY001")
            self.assertEqual(len(meta["sensors"]["adsb"]["nearby_flights"]), 1)

            # Missing metadata.json should be a safe no-op
            logger.update_ai_verdict(Path(tmp) / "nonexistent", verdict)


if __name__ == "__main__":
    unittest.main()
