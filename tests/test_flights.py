"""Unit tests for location/ADS-B flight radar helpers and AI prompt enrichment."""

from __future__ import annotations

import unittest

from unittest.mock import MagicMock, patch

from ufo_dap_zero.ai.base import format_motion_and_flights
from ufo_dap_zero.sensors import flights as flights_mod
from ufo_dap_zero.sensors.flights import (
    FlightInfo,
    bearing_degrees,
    detect_location_by_ip,
    extrapolate_flight,
    fetch_nearby_flights,
    haversine_km,
)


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

    def test_bearing_and_extrapolate_flight(self) -> None:
        # Northward bearing ~ 0 deg
        b = bearing_degrees(32.0, 34.0, 33.0, 34.0)
        self.assertIn(b, (0, 359, 1))

        f = FlightInfo(
            callsign="TEST1",
            distance_km=10.0,
            altitude_ft=15000,
            speed_kts=360,
            heading_deg=0,
            lat=32.1,
            lon=34.8,
        )
        moved = extrapolate_flight(f, 32.0, 34.8, elapsed_sec=60.0)
        self.assertGreater(moved.lat, f.lat)
        self.assertEqual(extrapolate_flight(f, 32.0, 34.8, elapsed_sec=0.0), f)
        self.assertIn("TEST1", f.summary_line())

    def test_detect_location_by_ip(self) -> None:
        ok_resp = MagicMock()
        ok_resp.json.return_value = {"status": "success", "lat": 32.0853, "lon": 34.7818, "city": "Tel Aviv", "countryCode": "IL"}
        with patch("ufo_dap_zero.sensors.flights.requests.get", return_value=ok_resp):
            loc = detect_location_by_ip()
            self.assertIsNotNone(loc)
            self.assertEqual(loc.label, "Tel Aviv, IL")

        with patch("ufo_dap_zero.sensors.flights.requests.get", side_effect=RuntimeError("offline")):
            self.assertIsNone(detect_location_by_ip())

    def test_fetch_nearby_flights_adsb_lol_and_opensky_fallback(self) -> None:
        flights_mod._FLIGHTS_CACHE = None
        adsb_resp = MagicMock()
        adsb_resp.json.return_value = {
            "ac": [{"lat": 32.1, "lon": 34.8, "flight": "ELY101 ", "alt_baro": 12000, "gs": 280, "track": 90, "t": "B738"}]
        }
        with patch("ufo_dap_zero.sensors.flights.requests.get", return_value=adsb_resp):
            res = fetch_nearby_flights(32.08, 34.78, radius_km=50, force_refresh=True)
            self.assertEqual(len(res), 1)
            self.assertEqual(res[0].callsign, "ELY101")

        # OpenSky fallback when adsb.lol fails
        flights_mod._FLIGHTS_CACHE = None
        opensky_resp = MagicMock()
        opensky_resp.json.return_value = {
            "states": [["icao1", "OSKY1 ", "IL", 0, 0, 34.8, 32.1, 3000.0, False, 150.0, 180.0]]
        }
        with patch("ufo_dap_zero.sensors.flights.requests.get", side_effect=[RuntimeError("adsb down"), opensky_resp]):
            res2 = fetch_nearby_flights(32.08, 34.78, radius_km=50, force_refresh=True)
            self.assertEqual(len(res2), 1)
            self.assertEqual(res2[0].callsign, "OSKY1")


if __name__ == "__main__":
    unittest.main()
