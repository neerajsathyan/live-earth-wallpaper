"""Subsolar point calculation and terminator mask (numpy).

The subsolar point is computed analytically with the NOAA / Meeus low-precision
solar position algorithm (accurate to ~0.01°, far below one wallpaper pixel).
This avoids shipping and caching a 16 MB JPL ephemeris file.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timezone

import numpy as np

logger = logging.getLogger(__name__)

_UNIX_EPOCH_JD = 2440587.5
_J2000_JD = 2451545.0


def _julian_day(dt: datetime) -> float:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp() / 86400.0 + _UNIX_EPOCH_JD


def subsolar_point(dt: datetime | None = None) -> tuple[float, float]:
    """Return (latitude, longitude) in degrees of the subsolar point.

    Naive datetimes are treated as UTC. If dt is None, uses the current time.
    """
    if dt is None:
        dt = datetime.now(timezone.utc)

    jd = _julian_day(dt)
    t = (jd - _J2000_JD) / 36525.0  # Julian centuries since J2000

    # Geometric mean longitude and mean anomaly of the sun (degrees)
    l0 = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360.0
    m = math.radians(357.52911 + t * (35999.05029 - 0.0001537 * t))

    # Equation of centre → true longitude
    c = (
        math.sin(m) * (1.914602 - t * (0.004817 + 0.000014 * t))
        + math.sin(2 * m) * (0.019993 - 0.000101 * t)
        + math.sin(3 * m) * 0.000289
    )
    true_long = l0 + c

    # Apparent longitude (nutation + aberration) and true obliquity
    omega = math.radians(125.04 - 1934.136 * t)
    app_long = math.radians(true_long - 0.00569 - 0.00478 * math.sin(omega))
    eps0 = 23.0 + (26.0 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60.0) / 60.0
    eps = math.radians(eps0 + 0.00256 * math.cos(omega))

    # Equatorial coordinates of the sun
    decl = math.asin(math.sin(eps) * math.sin(app_long))
    ra = math.degrees(math.atan2(math.cos(eps) * math.sin(app_long), math.cos(app_long)))

    # Greenwich mean sidereal time (degrees)
    d = jd - _J2000_JD
    gmst = (280.46061837 + 360.98564736629 * d + 0.000387933 * t * t - t ** 3 / 38710000.0) % 360.0

    lon = (ra - gmst + 180.0) % 360.0 - 180.0
    return math.degrees(decl), lon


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
    # Python-float scalars keep the arrays float32 (NumPy 2 promotes float32
    # arrays to float64 when combined with np.float64 scalars).
    slat = math.radians(subsolar_lat)
    slon = math.radians(subsolar_lon)

    # Lat column / lon row (equirectangular: lat top-to-bottom, lon left-to-right).
    # Broadcasting avoids materialising full-size lat/lon grids.
    lats = np.linspace(np.pi / 2, -np.pi / 2, height, dtype=np.float32)[:, np.newaxis]
    lons = np.linspace(-np.pi, np.pi, width, dtype=np.float32)[np.newaxis, :]

    # Cosine of the great-circle angle from each pixel to the subsolar point.
    # Day: > 0, night: < 0, terminator: 0. Computed in place in one buffer.
    mask = (np.cos(lats) * math.cos(slat)) * np.cos(lons - slon)
    mask += np.sin(lats) * math.sin(slat)
    np.clip(mask, -1.0, 1.0, out=mask)

    if twilight_deg <= 0:
        return (mask > 0).astype(np.float32)

    # Twilight zone: map [-cos_tw, cos_tw] → [0, 1], then cosine-smooth.
    cos_tw = math.cos(math.pi / 2 - math.radians(twilight_deg))
    mask += cos_tw
    mask *= 1.0 / (2.0 * cos_tw)
    np.clip(mask, 0.0, 1.0, out=mask)
    mask *= math.pi
    np.cos(mask, out=mask)
    mask *= -0.5
    mask += 0.5  # (1 - cos(x)) / 2
    return mask
