"""NASA base texture management.

Day texture: Blue Marble Next Generation, one image per calendar month, so snow
cover and vegetation match the current season. Only the current month's image
is kept on disk (~2.5 MB); it is swapped automatically when the month changes.

Night texture: VIIRS Black Marble city lights (~0.8 MB).
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import requests
from PIL import Image

from .config import TEXTURES_DIR, USER_AGENT

logger = logging.getLogger(__name__)

_MONTH_NAMES = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)

# NASA moved Visible Earth assets from eoimages.gsfc.nasa.gov to
# assets.science.nasa.gov; keep the legacy host as a fallback.
_BMNG_RECORD_IDS = (
    "73000/73938", "73000/73967", "73000/73992", "74000/74017",
    "74000/74042", "76000/76487", "74000/74092", "74000/74117",
    "74000/74142", "74000/74167", "74000/74192", "73000/73909",
)

NIGHT_URLS = (
    "https://assets.science.nasa.gov/content/dam/science/esd/eo/images/"
    "imagerecords/79000/79765/dnb_land_ocean_ice.2012.3600x1800.jpg",
    "https://eoimages.gsfc.nasa.gov/images/imagerecords/79000/79765/"
    "dnb_land_ocean_ice.2012.3600x1800.jpg",
)

NIGHT_PATH = TEXTURES_DIR / "night.jpg"

# Working equirectangular width for each texture_resolution setting.
# None = use the native 5400x2700 Blue Marble resolution. 4096 px already
# exceeds what a 1440p display can show; "high" is for 5K/6K displays.
RESOLUTION_WIDTH = {"low": 2048, "medium": 4096, "high": None}


def day_urls(month: int) -> tuple[str, ...]:
    """Mirror URLs for the Blue Marble image of the given month (1-12)."""
    name = _MONTH_NAMES[month - 1]
    fname = f"world.topo.bathy.2004{month:02d}.3x5400x2700.jpg"
    return (
        "https://assets.science.nasa.gov/content/dam/science/esd/eo/images/"
        f"bmng/bmng-topography-bathymetry/{name}/{fname}",
        f"https://eoimages.gsfc.nasa.gov/images/imagerecords/{_BMNG_RECORD_IDS[month - 1]}/{fname}",
    )


def day_path(month: int) -> Path:
    return TEXTURES_DIR / f"day_{month:02d}.jpg"


def _current_month() -> int:
    return datetime.now(timezone.utc).month


def _download(urls: tuple[str, ...], dest: Path) -> None:
    """Download the first URL that works to dest (atomically)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    last_error: Exception | None = None
    for url in urls:
        try:
            logger.info("Downloading %s ...", url)
            with requests.get(url, stream=True, timeout=(10, 120),
                              headers={"User-Agent": USER_AGENT}) as resp:
                resp.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=1 << 16):
                        f.write(chunk)
            # Validate before committing — a truncated or HTML response must
            # not replace a good texture.
            with Image.open(tmp) as im:
                im.verify()
            os.replace(tmp, dest)
            logger.info("Saved %s (%d KB)", dest.name, dest.stat().st_size // 1024)
            return
        except Exception as e:  # noqa: BLE001 — try the next mirror
            last_error = e
            logger.warning("Download failed from %s: %s", url, e)
            tmp.unlink(missing_ok=True)
    raise RuntimeError(f"Could not download {dest.name}: {last_error}")


def _prune_other_months(keep: Path) -> None:
    """Delete day textures for other months, plus the legacy single texture."""
    for p in TEXTURES_DIR.glob("day*.jpg"):
        if p != keep:
            logger.info("Removing unused texture %s", p.name)
            p.unlink(missing_ok=True)


def textures_present(month: int | None = None) -> bool:
    month = month or _current_month()
    return day_path(month).exists() and NIGHT_PATH.exists()


def download_textures(resolution: str = "medium", month: int | None = None) -> None:
    """Ensure the current month's day texture and the night texture exist.

    `resolution` is accepted for backward compatibility; the downloaded file is
    always the 5400x2700 original and is downscaled in memory when needed.
    """
    month = month or _current_month()
    TEXTURES_DIR.mkdir(parents=True, exist_ok=True)

    dpath = day_path(month)
    if not dpath.exists():
        _download(day_urls(month), dpath)
    if not NIGHT_PATH.exists():
        _download(NIGHT_URLS, NIGHT_PATH)

    _prune_other_months(keep=dpath)


def load_textures(
    resolution: str = "medium",
    size: tuple[int, int] | None = None,
) -> tuple[Image.Image, Image.Image]:
    """Load day and night textures at a common size.

    Args:
        resolution: texture_resolution setting (low/medium/high)
        size: explicit (width, height) override

    Downloads the current month's texture first if it is missing (e.g. the
    month just rolled over). If that fails, falls back to any day texture
    already on disk so the wallpaper keeps updating offline.
    """
    month = _current_month()
    dpath = day_path(month)
    if not dpath.exists() or not NIGHT_PATH.exists():
        try:
            download_textures(month=month)
        except Exception as e:  # noqa: BLE001
            logger.warning("Could not fetch textures for month %d: %s", month, e)
            fallbacks = sorted(TEXTURES_DIR.glob("day*.jpg"))
            if fallbacks and NIGHT_PATH.exists():
                dpath = fallbacks[0]
                logger.info("Using existing texture %s", dpath.name)
            else:
                raise FileNotFoundError(
                    "Textures not found and could not be downloaded. "
                    "Check your internet connection, or run with --setup."
                ) from e

    day = Image.open(dpath).convert("RGB")
    night = Image.open(NIGHT_PATH).convert("RGB")

    if size is None:
        width = RESOLUTION_WIDTH.get(resolution)
        if width:
            size = (width, width // 2)
        else:
            size = day.size

    if day.size != size:
        day = day.resize(size, Image.LANCZOS)
    if night.size != size:
        night = night.resize(size, Image.LANCZOS)

    return day, night
