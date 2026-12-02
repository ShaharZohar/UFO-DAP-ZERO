"""Unit tests for rolling disk-space guard."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ufo_dap_zero.storage.disk_guard import enforce_disk_guard


class TestDiskGuard(unittest.TestCase):
    def _make_event(self, base: Path, date: str, name: str, is_anomaly: bool, size_kb: int = 128) -> Path:
        ev_dir = base / date / name
        ev_dir.mkdir(parents=True, exist_ok=True)
        (ev_dir / "full_frame.jpg").write_bytes(b"x" * (size_kb * 1024))
        (ev_dir / "metadata.json").write_text(
            json.dumps({"ai_verdict": {"is_anomaly": is_anomaly}}),
            encoding="utf-8",
        )
        return ev_dir

    def test_deletes_oldest_non_anomaly_preserves_anomalies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            old_norm = self._make_event(base, "2026-11-24", "event_010000_a", is_anomaly=False, size_kb=1024)
            old_anom = self._make_event(base, "2026-11-24", "event_020000_b", is_anomaly=True, size_kb=1024)
            new_norm = self._make_event(base, "2026-11-25", "event_030000_c", is_anomaly=False, size_kb=1024)

            deleted = enforce_disk_guard(base, min_free_mb=100, simulated_free_mb=99.5)
            self.assertEqual(deleted, [old_norm])
            self.assertFalse(old_norm.exists())
            self.assertTrue(old_anom.exists())
            self.assertTrue(new_norm.exists())

    def test_disabled_or_sufficient_space_and_corrupt_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.assertEqual(enforce_disk_guard(base, min_free_mb=0, simulated_free_mb=1.0), [])
            self.assertEqual(enforce_disk_guard(base, min_free_mb=100, simulated_free_mb=200.0), [])

            corrupt_ev = base / "2026-11-24" / "event_010000_bad"
            corrupt_ev.mkdir(parents=True)
            (corrupt_ev / "metadata.json").write_text("{bad", encoding="utf-8")
            deleted = enforce_disk_guard(base, min_free_mb=100, simulated_free_mb=50.0)
            self.assertEqual(deleted, [corrupt_ev])
            self.assertFalse(corrupt_ev.parent.exists())  # empty date dir cleaned up


if __name__ == "__main__":
    unittest.main()
