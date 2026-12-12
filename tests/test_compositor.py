"""Tests for compositor module."""

from __future__ import annotations

import numpy as np
from PIL import Image

from live_earth_wallpaper.compositor import blend_day_night, overlay_clouds


def test_blend_full_day(synthetic_day, synthetic_night):
    """All-day mask should produce the day texture."""
    h, w = 180, 360
    mask = np.ones((h, w), dtype=np.float32)
    result = blend_day_night(synthetic_day, synthetic_night, mask)
    assert result.size == synthetic_day.size
    # Result should match day image
    np.testing.assert_array_equal(np.array(result), np.array(synthetic_day))


def test_blend_full_night(synthetic_day, synthetic_night):
    """All-night mask should produce the night texture."""
    h, w = 180, 360
    mask = np.zeros((h, w), dtype=np.float32)
    result = blend_day_night(synthetic_day, synthetic_night, mask)
    np.testing.assert_array_equal(np.array(result), np.array(synthetic_night))


def test_blend_half(synthetic_day, synthetic_night):
    """0.5 mask should produce a blend of day and night."""
    h, w = 180, 360
    mask = np.full((h, w), 0.5, dtype=np.float32)
    result = blend_day_night(synthetic_day, synthetic_night, mask)

    day_arr = np.array(synthetic_day, dtype=np.float32)
    night_arr = np.array(synthetic_night, dtype=np.float32)
    expected = ((day_arr * 0.5 + night_arr * 0.5)).astype(np.uint8)

    np.testing.assert_array_almost_equal(
        np.array(result, dtype=np.float32),
        expected.astype(np.float32),
        decimal=0,
    )


def test_overlay_clouds_transparent(synthetic_day, synthetic_clouds):
    """Zero opacity clouds should not change the image."""
    result = overlay_clouds(synthetic_day, synthetic_clouds, opacity=0.0)
    np.testing.assert_array_equal(np.array(result), np.array(synthetic_day))


def test_overlay_clouds_visible(synthetic_day, synthetic_clouds):
    """Non-zero opacity clouds should change the image where clouds are present."""
    result = overlay_clouds(synthetic_day, synthetic_clouds, opacity=0.5)
    result_arr = np.array(result)
    day_arr = np.array(synthetic_day)
    # Should not be identical
    assert not np.array_equal(result_arr, day_arr)


def test_overlay_clouds_resize():
    """Clouds of different size should be resized to match base."""
    base = Image.new("RGB", (200, 100), (50, 100, 150))
    clouds = Image.new("L", (400, 200), 128)
    result = overlay_clouds(base, clouds, opacity=0.5)
    assert result.size == base.size


def test_overlay_clouds_weight_limits_to_masked_area(synthetic_day, synthetic_clouds):
    """A zero weight suppresses clouds; weight=1 matches the unweighted overlay."""
    h, w = 180, 360
    weight = np.zeros((h, w), dtype=np.float32)
    weight[:, w // 2 :] = 1.0
    result = np.array(overlay_clouds(synthetic_day, synthetic_clouds, 0.5, weight=weight))
    full = np.array(overlay_clouds(synthetic_day, synthetic_clouds, 0.5))
    day = np.array(synthetic_day)
    np.testing.assert_array_equal(result[:, : w // 2], day[:, : w // 2])
    np.testing.assert_array_equal(result[:, w // 2 :], full[:, w // 2 :])
