"""Day/night blending with terminator mask and cloud overlay.

Blending is done with Pillow's C-level ``Image.composite`` on 8-bit images
rather than float32 numpy arrays: a 5400x2700 RGB texture is 44 MB as uint8 but
175 MB per intermediate as float32, which matters for a background app.
"""

from __future__ import annotations

import logging

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

# Clouds on the night side are only faintly lit (moonlight / city glow).
NIGHT_CLOUD_COLOR = (88, 96, 114)
DAY_CLOUD_COLOR = (255, 255, 255)


def mask_to_l(mask: np.ndarray) -> Image.Image:
    """Float [0, 1] (H, W) mask → 8-bit 'L' image."""
    tmp = np.clip(mask, 0.0, 1.0)  # one float temp, then in-place
    tmp *= 255.0
    tmp += 0.5
    return Image.fromarray(tmp.astype(np.uint8), "L")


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
    return Image.composite(day.convert("RGB"), night.convert("RGB"), mask_to_l(mask))


def overlay_clouds(
    base: Image.Image,
    clouds: Image.Image,
    opacity: float = 0.5,
    weight: np.ndarray | None = None,
    day_mask: np.ndarray | None = None,
) -> Image.Image:
    """Overlay a cloud map on the composite image.

    Args:
        base: Base equirectangular composite
        clouds: Cloud map (equirectangular, grayscale or RGB)
        opacity: Cloud opacity (0.0 = transparent, 1.0 = fully opaque)
        weight: Optional float32 (H, W) array in [0, 1] scaling the overlay per
            pixel — e.g. ``1 - day_mask`` to draw clouds only on the night side
            when the day side already comes from real satellite imagery.
        day_mask: Optional terminator mask (1=day). When given, clouds are
            white in daylight and dim blue-grey at night; otherwise white.

    Returns:
        Image with cloud overlay
    """
    if clouds.size != base.size:
        clouds = clouds.resize(base.size, Image.BILINEAR)

    alpha = np.asarray(clouds.convert("L"), dtype=np.float32)
    alpha *= opacity
    if weight is not None:
        alpha *= weight
    np.clip(alpha, 0.0, 255.0, out=alpha)
    alpha += 0.5
    alpha_img = Image.fromarray(alpha.astype(np.uint8), "L")
    del alpha

    if day_mask is None:
        color = Image.new("RGB", base.size, DAY_CLOUD_COLOR)
    else:
        # Per-channel lookup tables: mask 0 → night colour, 255 → day colour
        m = mask_to_l(day_mask)
        color = Image.merge("RGB", [
            m.point([round(n + (d - n) * i / 255) for i in range(256)])
            for n, d in zip(NIGHT_CLOUD_COLOR, DAY_CLOUD_COLOR)
        ])

    return Image.composite(color, base.convert("RGB"), alpha_img)
