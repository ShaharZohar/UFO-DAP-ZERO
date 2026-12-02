"""Unit tests for main CLI argument parsing and application orchestration."""

from __future__ import annotations

import tempfile
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from ufo_dap_zero.config import AIConfig, AppConfig, LoggingConfig, UIConfig
from ufo_dap_zero.main import main, parse_args, run_app


class TestMain(unittest.TestCase):
    def test_parse_args_defaults_and_overrides(self) -> None:
        defaults = parse_args([])
        self.assertEqual(defaults.config, "config.yaml")
        self.assertEqual(defaults.max_frames, 0)
        self.assertFalse(defaults.web)
        self.assertFalse(defaults.no_tui)
        self.assertIsNone(defaults.source)

        custom = parse_args(["--source", "usb", "--web", "--no-tui", "--max-frames", "15"])
        self.assertEqual(custom.source, "usb")
        self.assertTrue(custom.web)
        self.assertTrue(custom.no_tui)
        self.assertEqual(custom.max_frames, 15)

        vid = parse_args(["--video", "samples/sky_sample.mp4", "--rtsp", "rtsp://cam/1"])
        self.assertEqual(vid.video, "samples/sky_sample.mp4")
        self.assertEqual(vid.rtsp, "rtsp://cam/1")

    def test_main_routes_to_dashboard_or_run_app(self) -> None:
        with patch("ufo_dap_zero.main.load_config", return_value=AppConfig()), \
             patch("ufo_dap_zero.main.DashboardUI") as mock_dash:
            mock_dash.return_value.run.return_value = 0
            rc = main([])
            self.assertEqual(rc, 0)
            mock_dash.return_value.run.assert_called_once()

        with patch("ufo_dap_zero.main.load_config", return_value=AppConfig()), \
             patch("ufo_dap_zero.main.run_app", return_value=0) as mock_run:
            rc = main(["--no-tui", "--max-frames", "2", "--video", "samples/sky_sample.mp4", "--web"])
            self.assertEqual(rc, 0)
            called_cfg = mock_run.call_args.args[0]
            self.assertEqual(called_cfg.camera.source, "video")
            self.assertEqual(called_cfg.camera.video_path, "samples/sky_sample.mp4")
            self.assertTrue(called_cfg.ui.web_enabled)
            self.assertFalse(called_cfg.ui.tui_enabled)
            self.assertEqual(mock_run.call_args.kwargs["max_frames"], 2)

    def test_run_app_headless_processes_max_frames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(
                ai=AIConfig(enabled=False),
                logging=LoggingConfig(base_dir=tmp, min_free_mb=0),
                ui=UIConfig(tui_enabled=False, web_enabled=False),
            )
            fake_cam = MagicMock()
            fake_cam.name = "MOCK:0"
            fake_cam.read.return_value = (True, np.zeros((240, 320, 3), dtype=np.uint8))

            with patch("ufo_dap_zero.main.create_camera", return_value=fake_cam):
                rc = run_app(cfg, max_frames=2)

            self.assertEqual(rc, 0)
            self.assertEqual(fake_cam.read.call_count, 2)
            fake_cam.release.assert_called_once()


if __name__ == "__main__":
    unittest.main()
