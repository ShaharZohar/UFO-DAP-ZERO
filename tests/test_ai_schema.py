"""Unit tests for strict AI JSON schema parsing and fallback."""

from __future__ import annotations

import unittest

from ufo_dap_zero.ai.base import parse_verdict_json, pending_verdict


class TestAISchema(unittest.TestCase):
    def test_parses_markdown_wrapped_json_and_clamps(self) -> None:
        raw = """```json
        {"classification": "aircraft", "confidence": 1.42, "description": "Jet contrail", "is_anomaly": false}
        ```"""
        verdict = parse_verdict_json(raw, provider="ollama:llava")
        self.assertEqual(verdict.classification, "aircraft")
        self.assertEqual(verdict.confidence, 1.0)
        self.assertFalse(verdict.is_anomaly)
        self.assertEqual(verdict.status, "classified")

    def test_unknown_classification_maps_to_unidentified(self) -> None:
        raw = '{"classification": "ufo_orb", "confidence": 0.88, "description": "Glowing orb", "is_anomaly": true}'
        verdict = parse_verdict_json(raw, provider="gemini:flash")
        self.assertEqual(verdict.classification, "unidentified")
        self.assertTrue(verdict.is_anomaly)

    def test_pending_verdict_status(self) -> None:
        v = pending_verdict(provider="ollama:llava", error="Connection refused")
        self.assertEqual(v.status, "pending_ai")
        self.assertFalse(v.is_anomaly)


if __name__ == "__main__":
    unittest.main()
