"""Near-real-time satellite imagery from NASA GIBS.

Builds a global true-colour day texture from the VIIRS instruments on the
NOAA-21 and NOAA-20 polar-orbiting satellites. Each satellite images the whole
day side of the planet once per day; GIBS publishes the swaths within a few
hours of acquisition.

Layer stack (top wins where it has data):
    1. today's NOAA-21 swaths     (freshest, partial: fills in through the day)
    2. today's NOAA-20 swaths
    3. yesterday's NOAA-21 swaths (complete except polar night)
    4. yesterday's NOAA-20 swaths
    5. Blue Marble for the current month (fills polar night / missing data)

Where no layer has data, the Blue Marble shows through with a wide feathered
edge, and a coverage mask is returned so the renderer can draw the live cloud
map there (otherwise those areas would look unnaturally cloud-free).

Disk usage is bounded to two JPEGs and two small masks in the cache directory:
    satellite_base.jpg (+ _mask.png) — layers 3-5, rebuilt once per UTC day
    satellite.jpg      (+ _mask.png) — final composite, rebuilt every refresh
"""

from __future__ import annotations

import io
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageChops, ImageFilter

from .config import CACHE_DIR, USER_AGENT

logger = logging.getLogger(__name__)

GIBS_WMS = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"

# Freshest / highest-priority first. (Suomi-NPP stopped publishing in late 2026.)
LAYERS = (
    "VIIRS_NOAA21_CorrectedReflectance_TrueColor",
    "VIIRS_NOAA20_CorrectedReflectance_TrueColor",
)

SAT_PATH = CACHE_DIR / "satellite.jpg"
BASE_PATH = CACHE_DIR / "satellite_base.jpg"
META_PATH = CACHE_DIR / "satellite.json"

# Coverage masks are smooth, so they are stored at reduced resolution.
MASK_SCALE = 4

JPEG_QUALITY = 90

# GIBS fills areas with no data with pure black; JPEG noise keeps it below this.
NODATA_THRESHOLD = 10
# Erode valid regions by this many pixels (strips JPEG ringing at swath edges)
# then feather by the same amount so seams between satellite passes blend.
EDGE_PX = 2
# Where satellite data meets the Blue Marble fill: holes narrower than about
# 6 * CLOSE (fraction of image width) are closed first — isolated dark pixels
# and tiny gaps would otherwise grow into blobs — then the edge is feathered
# over roughly 4 * FILL_FEATHER (≈ 4 degrees).
CLOSE = 1 / 700
FILL_FEATHER = 1 / 360


@dataclass
class SatelliteImage:
    image: Image.Image     # RGB equirectangular true-colour day texture
    coverage: Image.Image  # 'L' mask, same size: 255 = satellite data, 0 = fill


def mask_path(path: Path) -> Path:
    return path.with_name(path.stem + "_mask.png")


# ---------------------------------------------------------------------------
# Compositing (pure functions — unit tested)
# ---------------------------------------------------------------------------

def valid_mask(layer: Image.Image, threshold: int = NODATA_THRESHOLD,
               edge_px: int = EDGE_PX) -> Image.Image:
    """8-bit 'L' alpha: 255 where the layer has imagery, 0 where it is empty."""
    arr = np.asarray(layer.convert("RGB"))
    mask = Image.fromarray(((arr.max(axis=2) > threshold) * 255).astype(np.uint8), "L")
    del arr
    if edge_px > 0:
        mask = mask.filter(ImageFilter.MinFilter(2 * edge_px + 1))
        mask = mask.filter(ImageFilter.GaussianBlur(edge_px))
    return mask


def valid_alpha(layer: Image.Image, threshold: int = NODATA_THRESHOLD,
                edge_px: int = EDGE_PX) -> np.ndarray:
    """Float32 (H, W) alpha: 1 where the layer has imagery, 0 where it is empty."""
    return np.asarray(valid_mask(layer, threshold, edge_px), dtype=np.float32) / 255.0


def composite_layers(
    layers: list[Image.Image],
    base: Image.Image,
    coverage: Image.Image | None = None,
) -> tuple[Image.Image, Image.Image]:
    """Stack layers (highest priority first) over base, using only valid pixels.

    Returns (image, coverage) where coverage is the union of the layers'
    valid masks (and of the incoming `coverage`, if given).
    """
    out = base.convert("RGB")
    cov = coverage if coverage is not None else Image.new("L", base.size, 0)
    for layer in reversed(layers):
        if layer.size != base.size:
            layer = layer.resize(base.size, Image.BILINEAR)
        mask = valid_mask(layer)
        if mask.getbbox() is None:  # layer has no data at all
            continue
        out = Image.composite(layer.convert("RGB"), out, mask)
        cov = ImageChops.lighter(cov, mask)
    return out, cov


def soften(mask: Image.Image, radius: int, close_radius: int = 0) -> Image.Image:
    """Close small holes, erode by ~2*radius, then feather by radius.

    Blur + threshold gives O(1)-per-pixel dilation/erosion (rank filters of
    these radii would be far too slow at 4-5K resolution).
    """
    if close_radius > 0:
        mask = mask.filter(ImageFilter.GaussianBlur(close_radius)).point(lambda v: 255 if v > 8 else 0)
    if radius <= 0:
        return mask
    eroded = mask.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: 255 if v >= 250 else 0)
    return eroded.filter(ImageFilter.GaussianBlur(radius))


def fill_with(fallback: Image.Image, layers: list[Image.Image]) -> tuple[Image.Image, Image.Image]:
    """Composite layers over `fallback`, widening the satellite/fill transition.

    Layers are first stacked directly over the fallback (so no-data black can
    never show), then cross-faded with the plain fallback through a softened
    coverage mask, turning the hard swath edge into a gradual transition.
    """
    fallback = fallback.convert("RGB")
    sat, cov = composite_layers(layers, fallback)
    w = fallback.size[0]
    cov = soften(cov, max(1, round(w * FILL_FEATHER)), max(1, round(w * CLOSE)))
    return Image.composite(sat, fallback, cov), cov


def data_fraction(img: Image.Image) -> float:
    """Fraction of pixels with satellite data (for logging)."""
    arr = np.asarray(img.convert("RGB"))
    return float((arr.max(axis=2) > NODATA_THRESHOLD).mean())


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------

def _fetch_layer(layer: str, day: date, size: tuple[int, int]) -> Image.Image | None:
    """Download one global layer for a UTC date. Returns None on failure."""
    params = {
        "SERVICE": "WMS",
        "REQUEST": "GetMap",
        "VERSION": "1.3.0",
        "LAYERS": layer,
        "STYLES": "",
        "CRS": "EPSG:4326",
        "BBOX": "-90,-180,90,180",
        "WIDTH": str(size[0]),
        "HEIGHT": str(size[1]),
        "FORMAT": "image/jpeg",
        "TIME": day.isoformat(),
    }
    try:
        resp = requests.get(GIBS_WMS, params=params, timeout=(10, 120),
                            headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        if not resp.headers.get("Content-Type", "").startswith("image/"):
            # WMS errors come back as XML with HTTP 200
            raise ValueError(resp.text[:200])
        img = Image.open(io.BytesIO(resp.content)).convert("RGB")
        logger.info("GIBS %s %s: %d KB, %.0f%% coverage",
                    layer.split("_")[1], day, len(resp.content) // 1024, data_fraction(img) * 100)
        return img
    except Exception as e:  # noqa: BLE001
        logger.warning("GIBS fetch failed (%s, %s): %s", layer, day, e)
        return None


def _fetch_day(day: date, size: tuple[int, int]) -> list[Image.Image]:
    """Fetch all LAYERS for a date in parallel, preserving priority order."""
    with ThreadPoolExecutor(max_workers=len(LAYERS)) as pool:
        results = list(pool.map(lambda layer: _fetch_layer(layer, day, size), LAYERS))
    return [img for img in results if img is not None]


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

def _load_meta() -> dict:
    try:
        return json.loads(META_PATH.read_text())
    except (OSError, ValueError):
        return {}


def _save_meta(meta: dict) -> None:
    META_PATH.write_text(json.dumps(meta))


def _save(sat: SatelliteImage, path: Path) -> None:
    """Atomically write the image (JPEG) and its coverage mask (small PNG)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    sat.image.save(tmp, "JPEG", quality=JPEG_QUALITY, optimize=True)
    os.replace(tmp, path)

    w, h = sat.coverage.size
    small = sat.coverage.resize((w // MASK_SCALE, h // MASK_SCALE), Image.BILINEAR)
    mtmp = mask_path(path).with_suffix(".part")
    small.save(mtmp, "PNG", optimize=True)
    os.replace(mtmp, mask_path(path))


def _open_cached(path: Path, size: tuple[int, int]) -> SatelliteImage | None:
    try:
        img = Image.open(path).convert("RGB")
        cov = Image.open(mask_path(path)).convert("L")
    except OSError:
        return None
    if img.size != size:
        img = img.resize(size, Image.LANCZOS)
    return SatelliteImage(img, cov.resize(size, Image.BILINEAR))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def fetch_satellite_day(
    fallback: Image.Image,
    ttl_hours: float = 3,
    now: datetime | None = None,
) -> SatelliteImage | None:
    """Return a near-real-time true-colour equirectangular day texture.

    Args:
        fallback: Blue Marble texture used where no recent imagery exists.
                  Its size sets the output size.
        ttl_hours: How long a composite is reused before re-downloading.
        now: Override the current time (tests).

    Returns:
        SatelliteImage the size of `fallback`, or None if no satellite data
        could be obtained (caller should then use the Blue Marble texture).
    """
    now = now or datetime.now(timezone.utc)
    size = fallback.size
    today = now.date()
    yesterday = today - timedelta(days=1)
    meta = _load_meta()

    # 1. Fresh final composite in cache?
    final = meta.get("final", {})
    if (
        SAT_PATH.exists()
        and time.time() - final.get("timestamp", 0) < ttl_hours * 3600
        and final.get("size") == list(size)
    ):
        cached = _open_cached(SAT_PATH, size)
        if cached is not None:
            logger.debug("Using cached satellite composite")
            return cached

    # 2. Base layer (yesterday's full coverage over Blue Marble), once per day
    base: SatelliteImage | None = None
    base_meta = meta.get("base", {})
    if (
        BASE_PATH.exists()
        and base_meta.get("date") == today.isoformat()
        and base_meta.get("size") == list(size)
    ):
        base = _open_cached(BASE_PATH, size)

    if base is None:
        logger.info("Building satellite base layer from %s imagery...", yesterday)
        yday_layers = _fetch_day(yesterday, size)
        if yday_layers:
            base = SatelliteImage(*fill_with(fallback, yday_layers))
            del yday_layers
            _save(base, BASE_PATH)
            meta["base"] = {"date": today.isoformat(), "size": list(size)}
            _save_meta(meta)
        elif BASE_PATH.exists():
            logger.info("Using stale satellite base layer")
            base = _open_cached(BASE_PATH, size)

    # 3. Today's swaths on top
    logger.info("Fetching today's (%s) satellite swaths...", today)
    today_layers = _fetch_day(today, size)

    if base is None and not today_layers:
        if SAT_PATH.exists():
            logger.warning("Satellite imagery unavailable; using stale composite")
            return _open_cached(SAT_PATH, size)
        logger.warning("Satellite imagery unavailable; falling back to Blue Marble")
        return None

    if base is not None:
        result = SatelliteImage(*composite_layers(today_layers, base.image, base.coverage))
    else:
        result = SatelliteImage(*fill_with(fallback, today_layers))
    _save(result, SAT_PATH)
    meta["final"] = {"timestamp": time.time(), "size": list(size)}
    _save_meta(meta)
    logger.info("Satellite composite updated (%.0f%% coverage)",
                np.asarray(result.coverage).mean() / 2.55)
    return result
