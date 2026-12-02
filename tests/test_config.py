"""Unit tests for configuration dataclasses and YAML loader/saver."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import yaml

from ufo_dap_zero.config import (
    AIConfig,
    AppConfig,
    CameraConfig,
    CloudAIConfig,
    DetectorConfig,
    LocationConfig,
    LoggingConfig,
    OllamaConfig,
    SensorHooksConfig,
    UIConfig,
    load_config,
    save_config,
)


class TestConfig(unittest.TestCase):
    def test_load_config_none_and_missing_returns_defaults(self) -> None:
        cfg_none = load_config(None)
        self.assertIsInstance(cfg_none, AppConfig)
        self.assertEqual(cfg_none.camera.source, "auto")
        self.assertEqual(cfg_none.detector.method, "absdiff")
        self.assertEqual(cfg_none.ai.provider, "ollama")
        self.assertEqual(cfg_none.logging.min_free_mb, 500)
        self.assertEqual(cfg_none.ui.web_port, 8080)
        self.assertIsNone(cfg_none.location.latitude)

        with tempfile.TemporaryDirectory() as tmp:
            cfg_missing = load_config(Path(tmp) / "does_not_exist.yaml")
            self.assertEqual(cfg_missing, AppConfig())

    def test_load_config_empty_yaml_returns_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.yaml"
            path.write_text("", encoding="utf-8")
            cfg = load_config(path)
            self.assertEqual(cfg, AppConfig())

    def test_load_config_partial_and_ignores_unknown_keys(self) -> None:
        raw = {
            "unknown_top_level": 123,
            "camera": {"source": "usb", "fps": 10, "extra_cam_key": "ignored"},
            "detector": {"method": "mog2", "threshold": 30},
            "ai": {
                "enabled": False,
                "provider": "gemini",
                "ollama": {"base_url": "http://10.0.0.2:11434", "bad_key": True},
                "cloud": {"model": "gemini-2.5-flash", "unknown": 1},
            },
            "logging": {
                "base_dir": "custom_logs",
                "sensor_hooks": {"adsb_enabled": True, "bogus_hook": True},
            },
            "ui": {"web_enabled": True, "web_port": 9090},
            "location": {"latitude": 32.08, "longitude": 34.78, "source": "manual"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.yaml"
            path.write_text(yaml.safe_dump(raw), encoding="utf-8")
            cfg = load_config(path)

        self.assertEqual(cfg.camera.source, "usb")
        self.assertEqual(cfg.camera.fps, 10)
        self.assertEqual(cfg.camera.width, 640)  # preserved default
        self.assertEqual(cfg.detector.method, "mog2")
        self.assertEqual(cfg.detector.threshold, 30)
        self.assertFalse(cfg.ai.enabled)
        self.assertEqual(cfg.ai.provider, "gemini")
        self.assertEqual(cfg.ai.ollama.base_url, "http://10.0.0.2:11434")
        self.assertEqual(cfg.ai.cloud.model, "gemini-2.5-flash")
        self.assertEqual(cfg.logging.base_dir, "custom_logs")
        self.assertTrue(cfg.logging.sensor_hooks.adsb_enabled)
        self.assertFalse(cfg.logging.sensor_hooks.imu_enabled)
        self.assertTrue(cfg.ui.web_enabled)
        self.assertEqual(cfg.ui.web_port, 9090)
        self.assertEqual(cfg.location.latitude, 32.08)
        self.assertEqual(cfg.location.longitude, 34.78)

    def test_save_config_round_trip(self) -> None:
        cfg = AppConfig(
            camera=CameraConfig(source="rtsp", rtsp_url="rtsp://cam/live", fps=6),
            detector=DetectorConfig(method="mog2", min_area=40),
            ai=AIConfig(
                enabled=True,
                provider="openai_compatible",
                ollama=OllamaConfig(model="gemma4:31b"),
                cloud=CloudAIConfig(model="gpt-4o-mini"),
            ),
            logging=LoggingConfig(
                base_dir="/tmp/ufo_logs",
                sensor_hooks=SensorHooksConfig(adsb_enabled=True),
            ),
            ui=UIConfig(web_enabled=True, web_port=8081),
            location=LocationConfig(latitude=51.5, longitude=-0.12, label="London"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "saved.yaml"
            save_config(cfg, path)
            reloaded = load_config(path)
        self.assertEqual(cfg, reloaded)


if __name__ == "__main__":
    unittest.main()
