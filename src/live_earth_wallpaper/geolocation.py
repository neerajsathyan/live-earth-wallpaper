"""IP-based geolocation with file caching (24hr TTL)."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import requests

from .config import CACHE_DIR, USER_AGENT

logger = logging.getLogger(__name__)

CACHE_FILE = CACHE_DIR / "geolocation.json"
CACHE_TTL = 24 * 3600  # 24 hours

# Free IP geolocation APIs (no key required)
# HTTPS providers first; ip-api.com's free tier is HTTP-only so it is last.
_APIS = [
    {
        "url": "https://ipwho.is/?fields=latitude,longitude",
        "lat_key": "latitude",
        "lon_key": "longitude",
    },
    {
        "url": "https://ipapi.co/json/",
        "lat_key": "latitude",
        "lon_key": "longitude",
    },
    {
        "url": "http://ip-api.com/json/?fields=lat,lon",
        "lat_key": "lat",
        "lon_key": "lon",
    },
]


def get_location() -> tuple[float, float]:
    """Get current geographic location via IP geolocation.

    Returns cached result if within TTL.

    Returns:
        (latitude, longitude)
    """
    cached = _load_cache()
    if cached is not None:
        return cached

    for api in _APIS:
        try:
            resp = requests.get(api["url"], timeout=10, headers={"User-Agent": USER_AGENT})
            resp.raise_for_status()
            data = resp.json()
            lat = float(data[api["lat_key"]])
            lon = float(data[api["lon_key"]])
            logger.info("Geolocation: lat=%.2f, lon=%.2f", lat, lon)
            _save_cache(lat, lon)
            return (lat, lon)
        except Exception as e:
            logger.debug("Geolocation API %s failed: %s", api["url"], e)
            continue

    logger.warning("All geolocation APIs failed, defaulting to 0,0")
    return (0.0, 0.0)


def _load_cache() -> tuple[float, float] | None:
    """Load cached geolocation if within TTL."""
    if not CACHE_FILE.exists():
        return None

    try:
        data = json.loads(CACHE_FILE.read_text())
        if time.time() - data.get("timestamp", 0) < CACHE_TTL:
            logger.debug("Using cached geolocation: lat=%.2f, lon=%.2f", data["lat"], data["lon"])
            return (data["lat"], data["lon"])
    except (json.JSONDecodeError, KeyError):
        pass

    return None


def _save_cache(lat: float, lon: float) -> None:
    """Save geolocation to cache file."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    data = {"lat": lat, "lon": lon, "timestamp": time.time()}
    CACHE_FILE.write_text(json.dumps(data))
