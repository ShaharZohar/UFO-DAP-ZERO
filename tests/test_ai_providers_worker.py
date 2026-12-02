"""Unit tests for OllamaVisionProvider, CloudVisionProvider, and AIWorker."""

from __future__ import annotations

import base64
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from ufo_dap_zero.ai.cloud_provider import CloudVisionProvider
from ufo_dap_zero.ai.ollama_provider import OllamaVisionProvider
from ufo_dap_zero.ai.worker import AIJob, AIWorker, create_provider
from ufo_dap_zero.config import AIConfig, CloudAIConfig, LocationConfig, OllamaConfig
from ufo_dap_zero.sensors.flights import FlightInfo


class TestOllamaVisionProvider(unittest.TestCase):
    def test_classify_posts_base64_and_parses_verdict(self) -> None:
        cfg = OllamaConfig(base_url="http://127.0.0.1:11434/", model="llava")
        provider = OllamaVisionProvider(cfg, timeout_sec=15)
        self.assertEqual(provider.name, "ollama:llava")

        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "response": '{"classification": "bird", "confidence": 0.91, "description": "Gull", "is_anomaly": false}'
        }
        with patch("ufo_dap_zero.ai.ollama_provider.requests.post", return_value=mock_resp) as post_mock:
            verdict = provider.classify(b"crop", b"full", {"duration_sec": 1.2})

        self.assertEqual(verdict.classification, "bird")
        self.assertAlmostEqual(verdict.confidence, 0.91)
        self.assertEqual(verdict.provider, "ollama:llava")
        args, kwargs = post_mock.call_args
        self.assertEqual(args[0], "http://127.0.0.1:11434/api/generate")
        self.assertEqual(
            kwargs["json"]["images"],
            [base64.b64encode(b"crop").decode("ascii"), base64.b64encode(b"full").decode("ascii")],
        )

    def test_classify_propagates_http_error(self) -> None:
        provider = OllamaVisionProvider(OllamaConfig())
        mock_resp = MagicMock()
        mock_resp.raise_for_status.side_effect = requests.HTTPError("500")
        with patch("ufo_dap_zero.ai.ollama_provider.requests.post", return_value=mock_resp):
            with self.assertRaises(requests.HTTPError):
                provider.classify(b"a", b"b", {})


class TestCloudVisionProvider(unittest.TestCase):
    def test_missing_api_key_raises(self) -> None:
        provider = CloudVisionProvider(CloudAIConfig(api_key_env="MISSING_TEST_KEY"))
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(RuntimeError):
                provider.classify(b"a", b"b", {})

    def test_openai_compatible_call(self) -> None:
        cfg = CloudAIConfig(
            endpoint_url="https://api.openai.com/v1/chat/completions",
            api_key_env="TEST_AI_KEY",
            model="gpt-4o-mini",
        )
        provider = CloudVisionProvider(cfg, provider_type="openai_compatible")
        self.assertEqual(provider.name, "openai_compatible:gpt-4o-mini")

        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "choices": [{"message": {"content": '{"classification":"aircraft","confidence":0.8,"description":"Plane","is_anomaly":false}'}}]
        }
        with patch.dict("os.environ", {"TEST_AI_KEY": "sk-test"}), \
             patch("ufo_dap_zero.ai.cloud_provider.requests.post", return_value=mock_resp) as post_mock:
            verdict = provider.classify(b"c", b"f", {})

        self.assertEqual(verdict.classification, "aircraft")
        self.assertEqual(post_mock.call_args.kwargs["headers"]["Authorization"], "Bearer sk-test")

    def test_gemini_call_rewrites_default_openai_url(self) -> None:
        cfg = CloudAIConfig(
            endpoint_url="https://api.openai.com/v1/chat/completions",
            api_key_env="TEST_GEMINI_KEY",
            model="gemini-2.5-flash",
        )
        provider = CloudVisionProvider(cfg, provider_type="gemini")
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": '{"classification":"satellite","confidence":0.7,"description":"Sat","is_anomaly":false}'}]}}]
        }
        with patch.dict("os.environ", {"TEST_GEMINI_KEY": "gk-test"}), \
             patch("ufo_dap_zero.ai.cloud_provider.requests.post", return_value=mock_resp) as post_mock:
            verdict = provider.classify(b"c", b"f", {})

        self.assertEqual(verdict.classification, "satellite")
        called_url = post_mock.call_args.args[0]
        self.assertIn("generativelanguage.googleapis.com", called_url)
        self.assertIn("gemini-2.5-flash:generateContent", called_url)
        self.assertEqual(post_mock.call_args.kwargs["headers"]["x-goog-api-key"], "gk-test")


class TestAIWorker(unittest.TestCase):
    def test_create_provider_variants(self) -> None:
        self.assertIsNone(create_provider(AIConfig(enabled=False)))
        self.assertIsInstance(create_provider(AIConfig(provider="ollama")), OllamaVisionProvider)
        self.assertIsInstance(create_provider(AIConfig(provider="openai_compatible")), CloudVisionProvider)
        self.assertIsInstance(create_provider(AIConfig(provider="gemini")), CloudVisionProvider)
        with self.assertRaises(ValueError):
            create_provider(AIConfig(provider="unknown"))

    def test_disabled_worker_emits_disabled_immediately(self) -> None:
        received = []
        worker = AIWorker(
            AIConfig(enabled=False),
            on_verdict=lambda d, v, fl: received.append((d, v, fl)),
        )
        ok = worker.submit(AIJob("e1", Path("logs/e1"), b"c", b"f", {}))
        self.assertTrue(ok)
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0][1].status, "disabled")

    def test_worker_processes_job_with_adsb_and_handles_errors(self) -> None:
        done = threading.Event()
        results = []

        def on_verdict(ev_dir, verdict, flights):
            results.append((ev_dir, verdict, flights))
            if len(results) >= 2:
                done.set()

        cfg = AIConfig(enabled=True, provider="ollama", max_queue_size=4)
        loc = LocationConfig(latitude=32.08, longitude=34.78, radius_km=40)
        worker = AIWorker(cfg, on_verdict=on_verdict, location_cfg=loc, adsb_enabled=True)

        fake_flight = FlightInfo(
            callsign="ELY123", distance_km=5.0, altitude_ft=10000, speed_kts=250, heading_deg=90
        )
        worker.provider = MagicMock()
        worker.provider.name = "ollama:mock"
        worker.provider.classify.side_effect = [
            MagicMock(
                classification="aircraft", confidence=0.9, description="Jet", is_anomaly=False,
                status="classified", provider="ollama:mock", error="",
            ),
            RuntimeError("timeout"),
        ]

        with patch("ufo_dap_zero.ai.worker.fetch_nearby_flights", return_value=[fake_flight]):
            worker.start()
            worker.submit(AIJob("e1", Path("logs/e1"), b"c", b"f", {}))
            worker.submit(AIJob("e2", Path("logs/e2"), b"c", b"f", {}))
            self.assertTrue(done.wait(timeout=3.0))
            worker.stop()

        self.assertEqual(results[0][1].classification, "aircraft")
        self.assertEqual(results[0][2][0]["callsign"], "ELY123")
        self.assertEqual(results[1][1].status, "pending_ai")
        self.assertIn("timeout", results[1][1].error)

    def test_queue_full_returns_false_and_emits_pending(self) -> None:
        received = []
        cfg = AIConfig(enabled=True, provider="ollama", max_queue_size=1)
        worker = AIWorker(cfg, on_verdict=lambda d, v, fl: received.append(v))
        # Do not start thread so queue stays full
        self.assertTrue(worker.submit(AIJob("e1", Path("logs/e1"), b"c", b"f", {})))
        self.assertFalse(worker.submit(AIJob("e2", Path("logs/e2"), b"c", b"f", {})))
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].status, "pending_ai")
        self.assertEqual(received[0].error, "AI queue full")


if __name__ == "__main__":
    unittest.main()
