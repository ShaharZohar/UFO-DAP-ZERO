"""Unit tests for SkyMotionDetector."""

from __future__ import annotations

import unittest

import numpy as np

from ufo_dap_zero.config import DetectorConfig
from ufo_dap_zero.vision.detector import SkyMotionDetector


class TestSkyMotionDetector(unittest.TestCase):
    def test_detects_moving_object_and_ignores_sky_mask(self) -> None:
        cfg = DetectorConfig(
            method="absdiff",
            process_scale=0.5,
            sky_mask_bottom_pct=25,
            blur_kernel=3,
            threshold=20,
            min_brightness_delta=15,
            min_area=10,
            max_area=5000,
        )
        detector = SkyMotionDetector(cfg)

        # Static sky frame (dark blue-gray)
        bg = np.full((480, 640, 3), 30, dtype=np.uint8)
        self.assertEqual(detector.detect(bg), [])

        # Add a bright object in the upper sky (y=100) AND a bright object in the masked bottom (y=420)
        frame = bg.copy()
        frame[90:120, 200:230] = 240     # Upper sky -> should be detected
        frame[400:440, 300:340] = 240    # Bottom 25% -> should be masked out

        dets = detector.detect(frame)
        self.assertEqual(len(dets), 1)
        _, cy = dets[0].centroid
        self.assertLess(cy, 360)


if __name__ == "__main__":
    unittest.main()
