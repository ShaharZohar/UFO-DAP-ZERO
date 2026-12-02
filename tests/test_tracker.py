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

    def test_flush_cooldown_and_short_track_discarded(self) -> None:
        cfg = DetectorConfig(persistence_frames=2, max_lost_frames=2, cooldown_sec=10.0)
        tracker = MotionTracker(cfg, max_match_dist_px=30.0)
        frame = np.zeros((240, 320, 3), dtype=np.uint8)

        # Short 1-frame track should not emit on flush
        d_short = Detection(bbox=(10, 10, 10, 10), centroid=(15.0, 15.0), area=100.0, brightness_delta=50.0)
        tracker.update([d_short], frame, timestamp=100.0)
        self.assertEqual(tracker.active_track_count, 1)
        self.assertEqual(tracker.flush(), [])
        self.assertEqual(tracker.active_track_count, 0)

        # Persistent track emitted on flush
        for i in range(2):
            d = Detection(bbox=(50 + i * 5, 50, 10, 10), centroid=(55.0 + i * 5, 55.0), area=100.0, brightness_delta=50.0)
            tracker.update([d], frame, timestamp=200.0 + i)
        flushed = tracker.flush()
        self.assertEqual(len(flushed), 1)
        self.assertEqual(flushed[0].frame_count, 2)


if __name__ == "__main__":
    unittest.main()
