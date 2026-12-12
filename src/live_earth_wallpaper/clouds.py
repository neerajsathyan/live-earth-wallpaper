"""Cloud map fetcher with caching."""

from __future__ import annotations

import logging
import time
from pathlib import Path

import requests
from PIL import Image

from .config import CACHE_DIR, USER_AGENT

logger = logging.getLogger(__name__)

CLOUD_URL = "https://clouds.matteason.co.uk/images/4096x2048/clouds.jpg"
CLOUD_CACHE = CACHE_DIR / "clouds.jpg"
CLOUD_META = CACHE_DIR / "clouds_meta.txt"


def fetch_clouds(ttl_hours: int = 3) -> Image.Image | None:
    """Fetch the latest cloud map, using cache if fresh.

    Args:
        ttl_hours: Cache freshness in hours

    Returns:
        Cloud map as PIL Image, or None if fetch failed
    """
    ttl_seconds = ttl_hours * 3600

    # Check cache freshness
    if CLOUD_CACHE.exists() and CLOUD_META.exists():
        try:
            cached_time = float(CLOUD_META.read_text().strip())
            if time.time() - cached_time < ttl_seconds:
                logger.debug("Using cached cloud map (age: %.0f min)",
                             (time.time() - cached_time) / 60)
                return Image.open(CLOUD_CACHE).convert("L")
        except (ValueError, OSError):
            pass

    # Download fresh cloud map
    try:
        logger.info("Downloading cloud map...")
        resp = requests.get(CLOUD_URL, timeout=(10, 60),
                            headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()

        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CLOUD_CACHE.with_suffix(".part")
        tmp.write_bytes(resp.content)
        Image.open(tmp).verify()  # don't replace a good cache with a bad download
        tmp.replace(CLOUD_CACHE)
        CLOUD_META.write_text(str(time.time()))

        logger.info("Cloud map downloaded (%d KB)", len(resp.content) // 1024)
        return Image.open(CLOUD_CACHE).convert("L")

    except Exception as e:
        logger.warning("Failed to download cloud map: %s", e)

        # Fall back to stale cache if available
        if CLOUD_CACHE.exists():
            logger.info("Using stale cached cloud map")
            return Image.open(CLOUD_CACHE).convert("L")

        return None
