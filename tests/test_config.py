"""Tests for configuration loading."""

from __future__ import annotations

from live_earth_wallpaper.config import (
    AppConfig,
    GeneralConfig,
    LocationConfig,
    load_config,
)


def test_default_config():
    """Default config should have sensible defaults."""
    config = AppConfig()
    assert config.general.view_mode == "globe"
    assert config.general.update_interval_minutes == 30
    assert config.location.mode == "auto"
    assert config.terminator.twilight_degrees == 6.0


def test_load_config_from_file(tmp_config):
    """Loading from a TOML file should override defaults."""
    config = load_config(tmp_config)
    assert config.location.mode == "manual"
    assert config.location.latitude == 40.0
    assert config.location.longitude == -74.0
    assert config.general.set_lockscreen is False


def test_load_config_missing_file(tmp_path):
    """Loading from a non-existent file should return defaults."""
    config = load_config(tmp_path / "nonexistent.toml")
    assert config.general.view_mode == "globe"
    assert config.location.mode == "auto"


def test_load_config_partial(tmp_path):
    """Loading a partial config should fill in defaults."""
    partial = tmp_path / "partial.toml"
    partial.write_text('[general]\nview_mode = "flat"\n')
    config = load_config(partial)
    assert config.general.view_mode == "flat"
    assert config.general.update_interval_minutes == 30  # default
    assert config.location.mode == "auto"  # default section
