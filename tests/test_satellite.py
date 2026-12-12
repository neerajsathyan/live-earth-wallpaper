"""Tests for satellite layer compositing and caching (no network)."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pytest
from PIL import Image

from live_earth_wallpaper import satellite


def _solid(color, size=(360, 180)):
    return Image.new("RGB", size, color)


def _half(color, left=True, size=(360, 180)):
    """Image with `color` on one half and no-data (black) on the other."""
    arr = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    if left:
        arr[:, : size[0] // 2] = color
    else:
        arr[:, size[0] // 2 :] = color
    return Image.fromarray(arr)


def test_valid_alpha_detects_nodata():
    alpha = satellite.valid_alpha(_half((200, 100, 50)), edge_px=0)
    assert alpha[:, :180].min() == 1.0
    assert alpha[:, 180:].max() == 0.0


def test_composite_empty_layer_keeps_base():
    base = _solid((10, 200, 10))
    out, cov = satellite.composite_layers([_solid((0, 0, 0))], base)
    np.testing.assert_array_equal(np.asarray(out), np.asarray(base))
    assert cov.getbbox() is None  # no coverage


def test_composite_priority_first_layer_wins():
    base = _solid((0, 0, 255))
    top = _solid((255, 0, 0))
    second = _solid((0, 255, 0))
    out = np.asarray(satellite.composite_layers([top, second], base)[0])
    assert tuple(out[90, 90]) == (255, 0, 0)


def test_composite_fills_gaps_from_lower_layers():
    base = _solid((0, 0, 255))
    top = _half((255, 0, 0), left=True)
    out, cov = satellite.composite_layers([top], base)
    out, cov = np.asarray(out), np.asarray(cov)
    assert tuple(out[90, 20]) == (255, 0, 0)    # inside top layer's data
    assert tuple(out[90, 340]) == (0, 0, 255)   # gap → base shows through
    assert cov[90, 20] == 255 and cov[90, 340] == 0


def test_composite_resizes_layers():
    base = _solid((0, 0, 255), size=(360, 180))
    top = _solid((255, 0, 0), size=(720, 360))
    out, cov = satellite.composite_layers([top], base)
    assert out.size == cov.size == base.size


def test_fill_with_never_reveals_nodata_black():
    """The wide feather must sit inside the data, so no black bleeds through."""
    fallback = _solid((0, 0, 255), size=(720, 360))
    layer = _half((255, 0, 0), left=True, size=(720, 360))
    out, cov = satellite.fill_with(fallback, [layer])
    out = np.asarray(out).astype(int)
    # Every pixel is a mix of red and blue only: green stays 0 and R + B ≈ 255
    assert np.abs(out[:, :, 0] + out[:, :, 2] - 255).max() <= 3
    cov = np.asarray(cov)
    assert cov[180, 10] == 255 and cov[180, 710] == 0
    assert 0 < cov[180, 340] < 255 or 0 < cov[180, 355] < 255  # feathered edge


@pytest.fixture
def sat_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(satellite, "SAT_PATH", tmp_path / "satellite.jpg")
    monkeypatch.setattr(satellite, "BASE_PATH", tmp_path / "satellite_base.jpg")
    monkeypatch.setattr(satellite, "META_PATH", tmp_path / "satellite.json")
    return tmp_path


def test_fetch_satellite_day_builds_and_caches(sat_cache, monkeypatch):
    calls = []

    def fake_fetch(layer, day, size):
        calls.append((layer, day))
        return _solid((200, 50, 50), size)

    monkeypatch.setattr(satellite, "_fetch_layer", fake_fetch)
    fallback = _solid((0, 0, 255))
    now = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)

    out = satellite.fetch_satellite_day(fallback, ttl_hours=3, now=now)
    assert out is not None
    assert out.image.size == out.coverage.size == fallback.size
    assert np.asarray(out.coverage).min() == 255  # full coverage
    assert satellite.mask_path(sat_cache / "satellite.jpg").exists()
    # today + yesterday for each layer
    assert len(calls) == 2 * len(satellite.LAYERS)
    assert (sat_cache / "satellite.jpg").exists()
    assert (sat_cache / "satellite_base.jpg").exists()

    # Second call within TTL: served from cache, no network
    calls.clear()
    cached = satellite.fetch_satellite_day(fallback, ttl_hours=3, now=now)
    assert calls == []
    assert cached.coverage.size == fallback.size

    # Expired TTL, same day: only today's layers are re-fetched
    satellite.fetch_satellite_day(fallback, ttl_hours=0, now=now)
    assert len(calls) == len(satellite.LAYERS)
    assert all(day == now.date() for _, day in calls)


def test_fetch_satellite_day_offline_returns_none(sat_cache, monkeypatch):
    monkeypatch.setattr(satellite, "_fetch_layer", lambda *a: None)
    assert satellite.fetch_satellite_day(_solid((0, 0, 255)), ttl_hours=3) is None
