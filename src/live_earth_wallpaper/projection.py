"""Orthographic globe projection and equirectangular recentering.

Pure numpy implementation — no cartopy, basemap, or scipy required.
"""

from __future__ import annotations

import logging
import math

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)


def _bilinear_sample(
    image_2d: np.ndarray, coords_y: np.ndarray, coords_x: np.ndarray,
) -> np.ndarray:
    """Bilinear interpolation with edge wrapping.

    Equivalent to scipy.ndimage.map_coordinates(image_2d, [coords_y, coords_x],
    order=1, mode="wrap") but implemented in pure numpy.
    """
    h, w = image_2d.shape

    y0 = np.floor(coords_y).astype(np.intp)
    x0 = np.floor(coords_x).astype(np.intp)
    dy = coords_y - y0
    dx = coords_x - x0

    # Wrap around edges
    y0 = y0 % h
    y1 = (y0 + 1) % h
    x0 = x0 % w
    x1 = (x0 + 1) % w

    # Four corner values
    v00 = image_2d[y0, x0]
    v01 = image_2d[y0, x1]
    v10 = image_2d[y1, x0]
    v11 = image_2d[y1, x1]

    # Bilinear blend
    return v00 * (1 - dy) * (1 - dx) + v01 * (1 - dy) * dx + v10 * dy * (1 - dx) + v11 * dy * dx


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
    # Keep the source as uint8 (sampling upcasts only the sampled pixels)
    src = np.asarray(equirect.convert("RGB"))
    h, w, _ = src.shape

    # Python floats (not np.float64) so the grids below stay float32
    clat = math.radians(center_lat)
    clon = math.radians(center_lon)
    sin_clat, cos_clat = math.sin(clat), math.cos(clat)

    # Add padding so the atmospheric glow isn't clipped
    padding = int(output_size * 0.12) if glow else 0
    radius = output_size // 2
    out_size = output_size + 2 * padding
    center = out_size // 2

    output = np.zeros((out_size, out_size, 4), dtype=np.uint8)
    x_out = (np.arange(out_size, dtype=np.float32) - center)[np.newaxis, :]

    # Render in horizontal strips to bound peak memory (~25 temporaries per pixel)
    strip = max(1, (1 << 18) // out_size)
    for y0 in range(0, out_size, strip):
        y1 = min(out_size, y0 + strip)
        y_out = (np.arange(y0, y1, dtype=np.float32) - center)[:, np.newaxis]
        output[y0:y1] = _ortho_strip(
            src, h, w, x_out, y_out, radius, sin_clat, cos_clat, clat, clon, glow,
        )

    return Image.fromarray(output, "RGBA")


def _ortho_strip(src, h, w, x_out, y_out, radius, sin_clat, cos_clat, clat, clon, glow):
    """Render rows of the orthographic globe. Returns uint8 (rows, cols, 4)."""
    xg, yg = np.broadcast_arrays(x_out, y_out)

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

    # Sample each channel using bilinear interpolation (RGBA output)
    output = np.zeros(xn.shape + (4,), dtype=np.float32)

    for ch in range(3):
        sampled = _bilinear_sample(src[:, :, ch], tex_y, tex_x)
        output[:, :, ch] = np.where(globe_mask, sampled, 0.0)

    # Alpha channel: fully opaque on globe, transparent outside
    alpha = np.where(globe_mask, 255.0, 0.0)

    # Atmospheric glow effect
    if glow:
        glow_width = 0.18
        glow_color = np.array([100, 160, 255], dtype=np.float32)

        # Outer glow: soft halo just beyond the globe edge
        outer_dist = rho - 1.0
        outer_mask = (outer_dist > 0) & (outer_dist < glow_width)
        outer_alpha = np.where(
            outer_mask,
            np.clip(1.0 - outer_dist / glow_width, 0, 1) ** 2.0 * 0.7,
            0.0,
        )

        # Inner rim: atmospheric blue fringe along the limb
        inner_width = glow_width * 3
        inner_dist = 1.0 - rho
        inner_mask = globe_mask & (inner_dist < inner_width)
        inner_alpha = np.where(
            inner_mask,
            np.clip(1.0 - inner_dist / inner_width, 0, 1) ** 2.0 * 0.55,
            0.0,
        )

        for ch in range(3):
            # Outer glow on transparent pixels
            output[:, :, ch] = (
                output[:, :, ch] * (1 - outer_alpha) + glow_color[ch] * outer_alpha
            )
            # Inner rim bluing on globe pixels
            output[:, :, ch] = np.where(
                globe_mask,
                output[:, :, ch] * (1 - inner_alpha) + glow_color[ch] * inner_alpha,
                output[:, :, ch],
            )

        # Make outer glow pixels visible in alpha
        alpha = np.where(outer_mask, np.maximum(alpha, outer_alpha * 255), alpha)

    output[:, :, 3] = alpha
    return np.clip(output, 0, 255).astype(np.uint8)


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

    # Use alpha channel for compositing if available
    if globe.mode == "RGBA":
        canvas.paste(globe, (x_offset, y_offset), globe)
    else:
        canvas.paste(globe, (x_offset, y_offset))
    return canvas
