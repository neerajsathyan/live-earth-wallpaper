"""Tests for solar calculations."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np

from live_earth_wallpaper.solar import subsolar_point, terminator_mask


def test_subsolar_point_returns_valid_coords():
    """Subsolar point should return lat in [-90, 90] and lon in [-180, 180]."""
    dt = datetime(2024, 6, 21, 12, 0, 0, tzinfo=timezone.utc)
    lat, lon = subsolar_point(dt)
    assert -90 <= lat <= 90
    assert -180 <= lon <= 180


def test_subsolar_point_june_solstice():
    """Around June solstice, subsolar latitude should be near +23.5°."""
    dt = datetime(2024, 6, 21, 12, 0, 0, tzinfo=timezone.utc)
    lat, lon = subsolar_point(dt)
    assert 20 < lat < 25  # near Tropic of Cancer


def test_subsolar_point_december_solstice():
    """Around December solstice, subsolar latitude should be near -23.5°."""
    dt = datetime(2024, 12, 21, 12, 0, 0, tzinfo=timezone.utc)
    lat, lon = subsolar_point(dt)
    assert -25 < lat < -20  # near Tropic of Capricorn


def test_terminator_mask_shape():
    """Mask should have the requested shape."""
    mask = terminator_mask(180, 360, 0.0, 0.0)
    assert mask.shape == (180, 360)
    assert mask.dtype == np.float32


def test_terminator_mask_range():
    """Mask values should be in [0, 1]."""
    mask = terminator_mask(180, 360, 23.5, 0.0, twilight_deg=6.0)
    assert mask.min() >= 0.0
    assert mask.max() <= 1.0


def test_terminator_mask_day_night_split():
    """With subsolar at equator, roughly half should be day, half night."""
    mask = terminator_mask(180, 360, 0.0, 0.0, twilight_deg=0.0)
    day_frac = (mask > 0.5).sum() / mask.size
    # Should be approximately 50% day
    assert 0.4 < day_frac < 0.6


def test_terminator_mask_no_twilight():
    """Without twilight, mask should be binary (0 or 1)."""
    mask = terminator_mask(180, 360, 0.0, 0.0, twilight_deg=0.0)
    unique = np.unique(mask)
    assert set(unique) == {0.0, 1.0}


def test_subsolar_point_march_equinox():
    """At the March equinox the sun is overhead at the equator."""
    dt = datetime(2024, 3, 20, 3, 6, 0, tzinfo=timezone.utc)  # equinox instant
    lat, _ = subsolar_point(dt)
    assert abs(lat) < 0.05


def test_subsolar_longitude_follows_utc_noon():
    """Near 12:00 UTC the sun is overhead near Greenwich (± equation of time)."""
    dt = datetime(2024, 6, 13, 12, 0, 0, tzinfo=timezone.utc)  # EoT ≈ 0 mid-June
    _, lon = subsolar_point(dt)
    assert abs(lon) < 0.5


def test_subsolar_point_naive_datetime_is_utc():
    aware = datetime(2025, 1, 1, 6, 0, tzinfo=timezone.utc)
    naive = datetime(2025, 1, 1, 6, 0)
    assert subsolar_point(aware) == subsolar_point(naive)
