"""Unit tests for MotionTracker persistence, velocity, and peak-frame capture."""

from __future__ import annotations

import unittest

import numpy as np

from ufo_dap_zero.config import DetectorConfig
from ufo_dap_zero.vision.detector import Detection
from ufo_dap_zero.vision.tracker import MotionTracker


class TestMotionTracker(unittest.TestCase):
    def test_persistence_and_velocity(self) -> None:
        cfg = DetectorConfig(persistence_frames=3, max_lost_frames=2, cooldown_sec=0.0)
        tracker = MotionTracker(cfg)
        frame = np.zeros((480, 640, 3), dtype=np.uint8)

        # 3 consecutive detections moving 20px/sec horizontally
        for i in range(3):
            det = Detection(
                bbox=(100 + i * 20, 100, 20, 20),
                centroid=(110.0 + i * 20, 110.0),
                area=400.0,
                brightness_delta=80.0 + i * 10,
            )
            events = tracker.update([det], frame, timestamp=1000.0 + i * 1.0)
            self.assertEqual(events, [])

        # Lose object for max_lost_frames + 1 frames -> emits event
        emitted = []
        for j in range(3):
            emitted.extend(tracker.update([], frame, timestamp=1003.0 + j * 1.0))

        self.assertEqual(len(emitted), 1)
        ev = emitted[0]
        self.assertEqual(ev.frame_count, 3)
        self.assertAlmostEqual(ev.duration_sec, 2.0, places=2)
        self.assertAlmostEqual(ev.velocity_px_per_sec, 20.0, places=1)
        self.assertEqual(ev.peak_bbox, (140, 100, 20, 20))


if __name__ == "__main__":
    unittest.main()
