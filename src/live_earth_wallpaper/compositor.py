"""Day/night blending with terminator mask and cloud overlay."""

from __future__ import annotations

import logging

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)


def blend_day_night(
    day: Image.Image,
    night: Image.Image,
    mask: np.ndarray,
) -> Image.Image:
    """Blend day and night textures using the terminator mask.

    Args:
        day: Day texture (equirectangular, RGB)
        night: Night texture (same size as day, RGB)
        mask: Float32 array (H, W), 1.0=day, 0.0=night

    Returns:
        Blended equirectangular image
    """
    day_arr = np.asarray(day, dtype=np.float32)
    night_arr = np.asarray(night, dtype=np.float32)

    # Expand mask to 3 channels
    mask_3d = mask[:, :, np.newaxis]

    blended = day_arr * mask_3d + night_arr * (1.0 - mask_3d)
    blended = np.clip(blended, 0, 255).astype(np.uint8)

    return Image.fromarray(blended, "RGB")


def overlay_clouds(
    base: Image.Image,
    clouds: Image.Image,
    opacity: float = 0.5,
) -> Image.Image:
    """Overlay a cloud map on the composite image.

    Args:
        base: Base equirectangular composite
        clouds: Cloud map (equirectangular, grayscale or RGB)
        opacity: Cloud opacity (0.0 = transparent, 1.0 = fully opaque)

    Returns:
        Image with cloud overlay
    """
    # Resize clouds to match base if needed
    if clouds.size != base.size:
        clouds = clouds.resize(base.size, Image.LANCZOS)

    clouds_gray = clouds.convert("L")
    cloud_arr = np.asarray(clouds_gray, dtype=np.float32) / 255.0

    base_arr = np.asarray(base, dtype=np.float32)

    # Clouds are white where present: blend toward white
    cloud_color = np.full_like(base_arr, 255.0)
    cloud_mask = (cloud_arr * opacity)[:, :, np.newaxis]

    result = base_arr * (1.0 - cloud_mask) + cloud_color * cloud_mask
    result = np.clip(result, 0, 255).astype(np.uint8)

    return Image.fromarray(result, "RGB")
