"""Shared fixtures for tests."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image


@pytest.fixture
def synthetic_day():
    """Create a synthetic day texture (blue ocean, green land pattern)."""
    h, w = 180, 360
    img = Image.new("RGB", (w, h), (30, 80, 180))  # ocean blue
    arr = np.array(img)
    # Add some "land" patches
    arr[40:60, 80:120] = [34, 139, 34]   # green patch
    arr[70:100, 200:280] = [34, 139, 34]  # another patch
    return Image.fromarray(arr)


@pytest.fixture
def synthetic_night():
    """Create a synthetic night texture (dark with city lights)."""
    h, w = 180, 360
    img = Image.new("RGB", (w, h), (2, 2, 10))  # dark
    arr = np.array(img)
    # City light clusters
    arr[50:55, 90:95] = [255, 220, 100]
    arr[80:85, 250:260] = [255, 220, 100]
    return Image.fromarray(arr)


@pytest.fixture
def synthetic_clouds():
    """Create a synthetic cloud map."""
    h, w = 180, 360
    arr = np.zeros((h, w), dtype=np.uint8)
    # Some cloud bands
    arr[30:50, :] = 180
    arr[110:130, :] = 200
    return Image.fromarray(arr, "L")


@pytest.fixture
def tmp_config(tmp_path):
    """Create a temporary config TOML file."""
    config_content = """
[general]
view_mode = "globe"
update_interval_minutes = 30
set_lockscreen = false

[location]
mode = "manual"
latitude = 40.0
longitude = -74.0

[display]
resolution = "800x600"
background_color = "#000011"

[imagery]
cloud_overlay = false

[terminator]
twilight_degrees = 6.0
"""
    config_path = tmp_path / "config.toml"
    config_path.write_text(config_content)
    return config_path
