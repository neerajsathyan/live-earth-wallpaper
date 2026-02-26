"""Tests for projection module."""

from __future__ import annotations

import numpy as np
from PIL import Image

from live_earth_wallpaper.projection import (
    flat_projection,
    orthographic_projection,
    place_globe_on_canvas,
)


def test_orthographic_output_size(synthetic_day):
    """Orthographic projection should produce a square image."""
    result = orthographic_projection(synthetic_day, 0.0, 0.0, output_size=256, glow=False)
    assert result.size == (256, 256)
    assert result.mode == "RGB"


def test_orthographic_has_globe_content(synthetic_day):
    """Globe should have non-background content in the center."""
    bg = (0, 0, 17)
    result = orthographic_projection(synthetic_day, 0.0, 0.0, output_size=128, background_color=bg, glow=False)
    arr = np.array(result)
    center = arr[64, 64]
    # Center should NOT be the background color (it's the texture)
    assert not np.array_equal(center, bg)


def test_orthographic_background_in_corners(synthetic_day):
    """Corners should be background color (outside globe disc)."""
    bg = (0, 0, 17)
    result = orthographic_projection(synthetic_day, 0.0, 0.0, output_size=128, background_color=bg, glow=False)
    arr = np.array(result)
    corner = arr[0, 0]
    assert np.array_equal(corner, bg)


def test_flat_projection_size(synthetic_day):
    """Flat projection should produce the requested output size."""
    result = flat_projection(synthetic_day, 0.0, output_size=(200, 100))
    assert result.size == (200, 100)


def test_flat_projection_roll(synthetic_day):
    """Flat projection with different center_lon should shift the image."""
    result_0 = np.array(flat_projection(synthetic_day, 0.0, output_size=(360, 180)))
    result_90 = np.array(flat_projection(synthetic_day, 90.0, output_size=(360, 180)))
    # They should be different (rolled)
    assert not np.array_equal(result_0, result_90)


def test_place_globe_on_canvas():
    """Globe should be centered on a larger canvas."""
    globe = Image.new("RGB", (100, 100), (255, 0, 0))
    canvas = place_globe_on_canvas(globe, (400, 300), (0, 0, 0))
    assert canvas.size == (400, 300)
    # Center pixel should be red (or close to it after resize)
    arr = np.array(canvas)
    center = arr[150, 200]
    assert center[0] > 200  # should be reddish
