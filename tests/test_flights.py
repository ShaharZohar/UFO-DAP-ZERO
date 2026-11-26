"""Unit tests for location/ADS-B flight radar helpers and AI prompt enrichment."""

from __future__ import annotations

import unittest

from ufo_dap_zero.ai.base import format_motion_and_flights
from ufo_dap_zero.sensors.flights import FlightInfo, haversine_km


class TestFlightsAndPrompt(unittest.TestCase):
    def test_haversine_distance(self) -> None:
        # Tel Aviv to Jerusalem ~54 km
        d = haversine_km(32.0853, 34.7818, 31.7683, 35.2137)
        self.assertGreater(d, 45.0)
        self.assertLess(d, 65.0)

    def test_prompt_includes_nearby_flights(self) -> None:
        ctx = {
            "duration_sec": 2.1,
            "velocity_px_per_sec": 42.5,
            "peak_area_px2": 180.0,
            "nearby_flights": [
                FlightInfo(
                    callsign="ELY001",
                    distance_km=8.4,
                    altitude_ft=12500,
                    speed_kts=310,
                    heading_deg=290,
                ).to_dict()
            ],
        }
        text = format_motion_and_flights(ctx)
        self.assertIn("ELY001", text)
        self.assertIn("8.4km", text)
        self.assertIn("12500ft", text)

    def test_prompt_handles_empty_flights(self) -> None:
        ctx = {
            "duration_sec": 1.0,
            "velocity_px_per_sec": 100.0,
            "peak_area_px2": 90.0,
            "nearby_flights": [],
        }
        text = format_motion_and_flights(ctx)
        self.assertIn("None reported", text)


if __name__ == "__main__":
    unittest.main()
