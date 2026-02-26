"""Subsolar point calculation (Skyfield) and terminator mask (numpy)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from skyfield.api import Loader, wgs84

from .config import CACHE_DIR

logger = logging.getLogger(__name__)

_loader: Loader | None = None
_ephemeris = None


def _get_ephemeris():
    """Load Skyfield ephemeris, caching in data/cache/."""
    global _loader, _ephemeris
    if _ephemeris is None:
        cache_dir = CACHE_DIR / "skyfield"
        cache_dir.mkdir(parents=True, exist_ok=True)
        _loader = Loader(str(cache_dir))
        _ephemeris = _loader("de421.bsp")
    return _ephemeris, _loader


def subsolar_point(dt: datetime | None = None) -> tuple[float, float]:
    """Return (latitude, longitude) of the subsolar point at the given time.

    If dt is None, uses current UTC time.
    """
    eph, loader = _get_ephemeris()
    ts = loader.timescale()

    if dt is None:
        dt = datetime.now(timezone.utc)

    t = ts.from_datetime(dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt)

    earth = eph["earth"]
    sun = eph["sun"]

    astrometric = earth.at(t).observe(sun)
    subpoint = wgs84.subpoint(astrometric)

    return subpoint.latitude.degrees, subpoint.longitude.degrees


def terminator_mask(
    height: int,
    width: int,
    subsolar_lat: float,
    subsolar_lon: float,
    twilight_deg: float = 6.0,
) -> np.ndarray:
    """Compute a day/night mask for an equirectangular texture.

    Returns a float32 array of shape (height, width) where:
      1.0 = full day
      0.0 = full night
      Values between = twilight transition (smooth cosine gradient)

    Parameters:
        height, width: texture dimensions
        subsolar_lat, subsolar_lon: subsolar point in degrees
        twilight_deg: width of the twilight transition zone in degrees
    """
    # Convert subsolar point to radians
    slat = np.radians(subsolar_lat)
    slon = np.radians(subsolar_lon)

    # Create lat/lon grids (equirectangular: lat top-to-bottom, lon left-to-right)
    lats = np.linspace(np.pi / 2, -np.pi / 2, height, dtype=np.float32)
    lons = np.linspace(-np.pi, np.pi, width, dtype=np.float32)
    lon_grid, lat_grid = np.meshgrid(lons, lats)

    # Great-circle angular distance from each pixel to subsolar point
    cos_angle = (
        np.sin(lat_grid) * np.sin(slat)
        + np.cos(lat_grid) * np.cos(slat) * np.cos(lon_grid - slon)
    )

    # Clamp for numerical safety
    cos_angle = np.clip(cos_angle, -1.0, 1.0)

    # At the terminator, cos_angle = 0 (angle = 90°)
    # Day: cos_angle > 0, Night: cos_angle < 0
    if twilight_deg <= 0:
        mask = (cos_angle > 0).astype(np.float32)
    else:
        # Twilight zone: smooth cosine transition
        # Map cos_angle to [0, 1] over the twilight range
        tw_rad = np.radians(twilight_deg)
        # cos_angle at edges of twilight zone
        cos_tw = np.cos(np.pi / 2 - tw_rad)  # positive threshold
        # Normalize: -cos_tw..cos_tw -> 0..1
        mask = (cos_angle + cos_tw) / (2 * cos_tw)
        mask = np.clip(mask, 0.0, 1.0)
        # Apply cosine smoothing for natural-looking gradient
        mask = ((1 - np.cos(mask * np.pi)) / 2).astype(np.float32)

    return mask
