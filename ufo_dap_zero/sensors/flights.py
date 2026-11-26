"""Lightweight IP geolocation and nearby ADS-B flight radar lookup."""

from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Tuple

import requests

# Simple in-memory cache so burst events don't hammer public ADS-B APIs
_FLIGHTS_CACHE: Tuple[float, Tuple[float, float, int], List["FlightInfo"]] | None = None
_CACHE_TTL_SEC = 20.0


@dataclass
class LocationResult:
    lat: float
    lon: float
    source: str  # manual | ip | gps
    label: str = ""


@dataclass
class FlightInfo:
    callsign: str
    distance_km: float
    altitude_ft: Optional[int]
    speed_kts: Optional[int]
    heading_deg: Optional[int]
    bearing_deg: int = 0
    aircraft_type: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def summary_line(self) -> str:
        alt = f"{self.altitude_ft}ft" if self.altitude_ft is not None else "?ft"
        spd = f"{self.speed_kts}kt" if self.speed_kts is not None else "?kt"
        return f"{self.callsign} {self.distance_km:.1f}km {alt} {spd}"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS84 coordinates in km."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def bearing_degrees(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    """Initial compass bearing in degrees [0, 359] from point 1 to point 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return int(round(math.degrees(math.atan2(y, x)))) % 360


def extrapolate_flight(
    f: FlightInfo,
    obs_lat: float,
    obs_lon: float,
    elapsed_sec: float,
) -> FlightInfo:
    """Dead-reckon a flight's position over elapsed_sec using speed_kts and heading_deg."""
    if (
        elapsed_sec <= 0
        or f.lat is None
        or f.lon is None
        or f.speed_kts is None
        or f.heading_deg is None
    ):
        return f
    # 1 knot = 0.000514444 km/s
    dist_moved_km = f.speed_kts * 0.000514444 * elapsed_sec
    hdg_rad = math.radians(f.heading_deg)
    dlat = (dist_moved_km * math.cos(hdg_rad)) / 111.0
    dlon = (dist_moved_km * math.sin(hdg_rad)) / max(10.0, 111.0 * math.cos(math.radians(f.lat)))
    new_lat = f.lat + dlat
    new_lon = f.lon + dlon
    return FlightInfo(
        callsign=f.callsign,
        distance_km=round(haversine_km(obs_lat, obs_lon, new_lat, new_lon), 1),
        altitude_ft=f.altitude_ft,
        speed_kts=f.speed_kts,
        heading_deg=f.heading_deg,
        bearing_deg=bearing_degrees(obs_lat, obs_lon, new_lat, new_lon),
        aircraft_type=f.aircraft_type,
        lat=round(new_lat, 4),
        lon=round(new_lon, 4),
    )


def detect_location_by_ip(timeout_sec: float = 4.0) -> Optional[LocationResult]:
    """Approximate current lat/lon from public IP geolocation (no API key required)."""
    try:
        resp = requests.get(
            "http://ip-api.com/json/?fields=status,lat,lon,city,countryCode",
            timeout=timeout_sec,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("status") == "success":
            lat = round(float(data["lat"]), 5)
            lon = round(float(data["lon"]), 5)
            city = data.get("city", "")
            cc = data.get("countryCode", "")
            label = f"{city}, {cc}".strip(", ")
            return LocationResult(lat=lat, lon=lon, source="ip", label=label)
    except Exception:
        pass
    return None


def fetch_nearby_flights(
    lat: float,
    lon: float,
    radius_km: int = 50,
    limit: int = 5,
    timeout_sec: float = 4.0,
    force_refresh: bool = False,
) -> List[FlightInfo]:
    """Fetch nearby ADS-B aircraft from adsb.lol (with OpenSky fallback)."""
    global _FLIGHTS_CACHE
    now = time.monotonic()
    key = (round(lat, 3), round(lon, 3), radius_km)
    if not force_refresh and _FLIGHTS_CACHE is not None:
        ts, cached_key, cached_flights = _FLIGHTS_CACHE
        if cached_key == key and (now - ts) < _CACHE_TTL_SEC:
            return cached_flights[:limit]

    flights = _query_adsb_lol(lat, lon, radius_km, timeout_sec)
    if flights is None:
        flights = _query_opensky(lat, lon, radius_km, timeout_sec)
    if flights is None:
        flights = []

    flights.sort(key=lambda f: f.distance_km)
    _FLIGHTS_CACHE = (now, key, flights)
    return flights[:limit]


def _query_adsb_lol(
    lat: float,
    lon: float,
    radius_km: int,
    timeout_sec: float,
) -> Optional[List[FlightInfo]]:
    radius_nm = max(1, min(250, int(radius_km * 0.539957)))
    url = f"https://api.adsb.lol/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{radius_nm}"
    try:
        resp = requests.get(url, timeout=timeout_sec)
        resp.raise_for_status()
        data = resp.json()
        out: List[FlightInfo] = []
        for ac in data.get("ac") or []:
            alat = ac.get("lat")
            alon = ac.get("lon")
            if alat is None or alon is None:
                continue
            dist = haversine_km(lat, lon, float(alat), float(alon))
            if dist > radius_km:
                continue
            callsign = str(ac.get("flight") or ac.get("hex") or "UNKNOWN").strip()
            alt_raw = ac.get("alt_baro")
            alt_ft = int(alt_raw) if isinstance(alt_raw, (int, float)) else None
            gs = ac.get("gs")
            spd_kts = int(round(float(gs))) if isinstance(gs, (int, float)) else None
            trk = ac.get("track")
            hdg = int(round(float(trk))) if isinstance(trk, (int, float)) else None
            ac_type = str(ac.get("t") or "").strip()
            out.append(
                FlightInfo(
                    callsign=callsign,
                    distance_km=round(dist, 1),
                    altitude_ft=alt_ft,
                    speed_kts=spd_kts,
                    heading_deg=hdg,
                    bearing_deg=bearing_degrees(lat, lon, float(alat), float(alon)),
                    aircraft_type=ac_type,
                    lat=round(float(alat), 4),
                    lon=round(float(alon), 4),
                )
            )
        return out
    except Exception:
        return None


def _query_opensky(
    lat: float,
    lon: float,
    radius_km: int,
    timeout_sec: float,
) -> Optional[List[FlightInfo]]:
    dlat = radius_km / 111.0
    dlon = radius_km / max(10.0, 111.0 * math.cos(math.radians(lat)))
    url = (
        "https://opensky-network.org/api/states/all"
        f"?lamin={lat - dlat:.4f}&lamax={lat + dlat:.4f}"
        f"&lomin={lon - dlon:.4f}&lomax={lon + dlon:.4f}"
    )
    try:
        resp = requests.get(url, timeout=timeout_sec)
        resp.raise_for_status()
        data = resp.json()
        out: List[FlightInfo] = []
        for st in data.get("states") or []:
            if len(st) < 11 or st[5] is None or st[6] is None:
                continue
            alon, alat = float(st[5]), float(st[6])
            dist = haversine_km(lat, lon, alat, alon)
            if dist > radius_km:
                continue
            callsign = str(st[1] or st[0] or "UNKNOWN").strip()
            alt_m = st[7] if st[7] is not None else st[13]
            alt_ft = int(round(float(alt_m) * 3.28084)) if isinstance(alt_m, (int, float)) else None
            vel_ms = st[9]
            spd_kts = int(round(float(vel_ms) * 1.94384)) if isinstance(vel_ms, (int, float)) else None
            hdg = int(round(float(st[10]))) if isinstance(st[10], (int, float)) else None
            out.append(
                FlightInfo(
                    callsign=callsign,
                    distance_km=round(dist, 1),
                    altitude_ft=alt_ft,
                    speed_kts=spd_kts,
                    heading_deg=hdg,
                    bearing_deg=bearing_degrees(lat, lon, alat, alon),
                    lat=round(alat, 4),
                    lon=round(alon, 4),
                )
            )
        return out
    except Exception:
        return None
