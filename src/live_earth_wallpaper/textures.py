"""NASA texture download manager."""

from __future__ import annotations

import logging
from pathlib import Path

import requests
from PIL import Image

from .config import TEXTURES_DIR

logger = logging.getLogger(__name__)

TEXTURE_URLS = {
    "day": (
        "https://eoimages.gsfc.nasa.gov/images/imagerecords/57000/57752/"
        "land_shallow_topo_2048.jpg"
    ),
    "day_medium": (
        "https://eoimages.gsfc.nasa.gov/images/imagerecords/73000/73909/"
        "world.topo.bathy.200412.3x5400x2700.jpg"
    ),
    "day_high": (
        "https://eoimages.gsfc.nasa.gov/images/imagerecords/73000/73909/"
        "world.topo.bathy.200412.3x5400x2700.jpg"
    ),
    "night": (
        "https://eoimages.gsfc.nasa.gov/images/imagerecords/79000/79765/"
        "dnb_land_ocean_ice.2012.3600x1800.jpg"
    ),
}

# Map texture_resolution config to which day URL to use
_RES_KEY = {
    "low": "day",
    "medium": "day_medium",
    "high": "day_high",
}


def _download(url: str, dest: Path) -> None:
    """Download a file with progress logging."""
    logger.info("Downloading %s ...", url)
    resp = requests.get(url, stream=True, timeout=120)
    resp.raise_for_status()
    total = int(resp.headers.get("content-length", 0))
    downloaded = 0
    with open(dest, "wb") as f:
        for chunk in resp.iter_content(chunk_size=1 << 16):
            f.write(chunk)
            downloaded += len(chunk)
            if total:
                pct = downloaded * 100 // total
                print(f"\r  {pct}% ({downloaded >> 20}/{total >> 20} MB)", end="", flush=True)
    print()
    logger.info("Saved to %s", dest)


def download_textures(resolution: str = "medium") -> None:
    """Download NASA textures if not already present."""
    TEXTURES_DIR.mkdir(parents=True, exist_ok=True)

    day_key = _RES_KEY.get(resolution, "day_medium")
    day_url = TEXTURE_URLS[day_key]
    day_path = TEXTURES_DIR / "day.jpg"

    if not day_path.exists():
        _download(day_url, day_path)
    else:
        logger.info("Day texture already exists: %s", day_path)

    night_path = TEXTURES_DIR / "night.jpg"
    night_url = TEXTURE_URLS["night"]

    if not night_path.exists():
        _download(night_url, night_path)
    else:
        logger.info("Night texture already exists: %s", night_path)


def load_textures() -> tuple[Image.Image, Image.Image]:
    """Load day and night textures, resizing night to match day dimensions."""
    day_path = TEXTURES_DIR / "day.jpg"
    night_path = TEXTURES_DIR / "night.jpg"

    if not day_path.exists() or not night_path.exists():
        raise FileNotFoundError(
            "Textures not found. Run with --setup to download them first."
        )

    day = Image.open(day_path).convert("RGB")
    night = Image.open(night_path).convert("RGB")

    # Resize night to match day dimensions
    if night.size != day.size:
        logger.info("Resizing night texture from %s to %s", night.size, day.size)
        night = night.resize(day.size, Image.LANCZOS)

    return day, night
