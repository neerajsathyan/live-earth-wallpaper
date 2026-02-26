"""Orthographic globe projection and equirectangular recentering.

Pure numpy/scipy implementation — no cartopy or basemap required.
"""

from __future__ import annotations

import logging

import numpy as np
from PIL import Image
from scipy.ndimage import map_coordinates

logger = logging.getLogger(__name__)


def orthographic_projection(
    equirect: Image.Image,
    center_lat: float,
    center_lon: float,
    output_size: int = 1024,
    background_color: tuple[int, int, int] = (0, 0, 17),
    glow: bool = True,
) -> Image.Image:
    """Project an equirectangular image onto an orthographic globe.

    Args:
        equirect: Source equirectangular image (RGB)
        center_lat: Center latitude in degrees
        center_lon: Center longitude in degrees
        output_size: Diameter of the globe in pixels
        background_color: RGB background color
        glow: Whether to add atmospheric blue glow at globe rim

    Returns:
        Square image of the orthographic globe
    """
    src = np.asarray(equirect, dtype=np.float32)
    h, w, _ = src.shape

    clat = np.radians(center_lat)
    clon = np.radians(center_lon)
    sin_clat, cos_clat = np.sin(clat), np.cos(clat)

    radius = output_size // 2
    out_size = output_size

    # Create output pixel coordinate grid
    y_out = np.arange(out_size, dtype=np.float32) - radius
    x_out = np.arange(out_size, dtype=np.float32) - radius
    xg, yg = np.meshgrid(x_out, y_out)

    # Normalize to unit sphere
    xn = xg / radius
    yn = -yg / radius  # flip Y so north is up
    rho = np.sqrt(xn**2 + yn**2)

    # Mask: pixels inside globe disc
    globe_mask = rho <= 1.0

    # For pixels on the globe, compute lat/lon on the sphere
    # Orthographic inverse: https://mathworld.wolfram.com/OrthographicProjection.html
    c = np.arcsin(np.clip(rho, 0, 1))
    sin_c = np.sin(c)
    cos_c = np.cos(c)

    # Avoid division by zero outside globe and at center (rho=0)
    safe_rho = np.where(rho > 1e-10, rho, 1.0)

    lat = np.arcsin(np.clip(cos_c * sin_clat + yn * sin_c * cos_clat / safe_rho, -1, 1))
    lon = clon + np.arctan2(
        xn * sin_c,
        safe_rho * cos_clat * cos_c - yn * sin_clat * sin_c,
    )

    # Handle center pixel (rho=0) separately
    center_mask = rho < 1e-10
    lat = np.where(center_mask, clat, lat)
    lon = np.where(center_mask, clon, lon)

    # Convert lat/lon to equirectangular texture coordinates
    # lat: pi/2..-pi/2 -> 0..h-1 (top to bottom)
    # lon: -pi..pi -> 0..w-1 (left to right)
    tex_y = (np.pi / 2 - lat) / np.pi * (h - 1)
    tex_x = ((lon + np.pi) % (2 * np.pi)) / (2 * np.pi) * (w - 1)

    # Sample each channel using bilinear interpolation
    output = np.full((out_size, out_size, 3), background_color, dtype=np.float32)

    for ch in range(3):
        sampled = map_coordinates(
            src[:, :, ch],
            [tex_y, tex_x],
            order=1,
            mode="wrap",
        )
        output[:, :, ch] = np.where(globe_mask, sampled, output[:, :, ch])

    # Atmospheric glow effect
    if glow:
        glow_width = 0.08
        glow_color = np.array([100, 150, 255], dtype=np.float32)

        # Outer glow: just beyond the globe edge
        outer_dist = rho - 1.0
        outer_mask = (outer_dist > 0) & (outer_dist < glow_width)
        outer_alpha = np.where(
            outer_mask,
            (1.0 - outer_dist / glow_width) ** 2 * 0.4,
            0.0,
        )

        # Inner rim darkening/blueing
        inner_dist = 1.0 - rho
        inner_mask = globe_mask & (inner_dist < glow_width * 2)
        inner_alpha = np.where(
            inner_mask,
            (1.0 - inner_dist / (glow_width * 2)) ** 3 * 0.3,
            0.0,
        )

        for ch in range(3):
            output[:, :, ch] = (
                output[:, :, ch] * (1 - outer_alpha) + glow_color[ch] * outer_alpha
            )
            output[:, :, ch] = np.where(
                globe_mask,
                output[:, :, ch] * (1 - inner_alpha) + glow_color[ch] * inner_alpha,
                output[:, :, ch],
            )

    output = np.clip(output, 0, 255).astype(np.uint8)
    return Image.fromarray(output, "RGB")


def flat_projection(
    equirect: Image.Image,
    center_lon: float,
    output_size: tuple[int, int] = (1920, 1080),
) -> Image.Image:
    """Recenter an equirectangular map on a given longitude and resize.

    Args:
        equirect: Source equirectangular image
        center_lon: Center longitude in degrees (-180..180)
        output_size: (width, height) of output

    Returns:
        Recentered and resized image
    """
    w, h = equirect.size

    # Calculate pixel shift to center on the given longitude
    # Equirectangular: left edge = -180°, right edge = 180°
    shift = int(round(center_lon / 360.0 * w))

    arr = np.asarray(equirect)
    rolled = np.roll(arr, -shift, axis=1)
    result = Image.fromarray(rolled, equirect.mode)

    if output_size != (w, h):
        result = result.resize(output_size, Image.LANCZOS)

    return result


def place_globe_on_canvas(
    globe: Image.Image,
    canvas_size: tuple[int, int],
    background_color: tuple[int, int, int] = (0, 0, 17),
) -> Image.Image:
    """Center a globe image on a canvas of the given size.

    Args:
        globe: Square globe image
        canvas_size: (width, height) of canvas
        background_color: RGB background color

    Returns:
        Canvas-sized image with globe centered
    """
    canvas_w, canvas_h = canvas_size
    canvas = Image.new("RGB", (canvas_w, canvas_h), background_color)

    globe_size = globe.size[0]

    # Scale globe to fit canvas height with some padding
    target_size = int(min(canvas_w, canvas_h) * 0.9)
    if globe_size != target_size:
        globe = globe.resize((target_size, target_size), Image.LANCZOS)

    x_offset = (canvas_w - target_size) // 2
    y_offset = (canvas_h - target_size) // 2

    canvas.paste(globe, (x_offset, y_offset))
    return canvas
