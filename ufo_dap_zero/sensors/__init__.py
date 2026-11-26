"""Sensor integrations: location resolution (manual/IP/GPS) and nearby ADS-B flights."""

from __future__ import annotations

from .flights import FlightInfo, LocationResult, detect_location_by_ip, fetch_nearby_flights

__all__ = [
    "FlightInfo",
    "LocationResult",
    "detect_location_by_ip",
    "fetch_nearby_flights",
]
