"""Configuration loading with dataclass defaults."""

from __future__ import annotations

import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Optional

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

APP_NAME = "LiveEarthWallpaper"


def _is_bundled() -> bool:
    """Return True if running inside a macOS .app bundle."""
    return "Contents/Resources" in str(Path(__file__).resolve())


def _is_dev() -> bool:
    """Return True if running from a development repo (editable install)."""
    # In dev, __file__ is inside src/live_earth_wallpaper/ under the repo root.
    # Check for pyproject.toml next to the repo root.
    repo_root = Path(__file__).resolve().parent.parent.parent
    return (repo_root / "pyproject.toml").exists() and not _is_bundled()


def _get_data_dir() -> Path:
    if _is_dev():
        return Path(__file__).resolve().parent.parent.parent / "data"
    return Path.home() / "Library" / "Application Support" / APP_NAME


def _get_cache_dir() -> Path:
    if _is_dev():
        return Path(__file__).resolve().parent.parent.parent / "data" / "cache"
    return Path.home() / "Library" / "Caches" / APP_NAME


def _get_config_dir() -> Path:
    return Path.home() / ".config" / "live-earth-wallpaper"


def _get_log_dir() -> Path:
    if _is_dev():
        return Path(__file__).resolve().parent.parent.parent / "data" / "logs"
    return Path.home() / "Library" / "Logs" / APP_NAME


DATA_DIR = _get_data_dir()
TEXTURES_DIR = DATA_DIR / "textures"
CACHE_DIR = _get_cache_dir()
OUTPUT_DIR = DATA_DIR / "output"
CONFIG_DIR = _get_config_dir()
LOG_DIR = _get_log_dir()

# Config search order: CLI arg > ~/.config/live-earth-wallpaper/config.toml > defaults
DEFAULT_CONFIG_PATH = CONFIG_DIR / "config.toml"

# Keep a reference to repo root for dev convenience (tests, etc.)
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent if _is_dev() else None


@dataclass
class GeneralConfig:
    view_mode: str = "globe"
    update_interval_minutes: int = 30
    set_lockscreen: bool = True


@dataclass
class LocationConfig:
    mode: str = "auto"
    latitude: float = 0.0
    longitude: float = 0.0


@dataclass
class DisplayConfig:
    resolution: str = "auto"
    background_color: str = "#000011"


@dataclass
class ImageryConfig:
    cloud_overlay: bool = True
    cloud_update_interval_hours: int = 3
    texture_resolution: str = "medium"


@dataclass
class TerminatorConfig:
    twilight_degrees: float = 6.0


@dataclass
class AppConfig:
    general: GeneralConfig = field(default_factory=GeneralConfig)
    location: LocationConfig = field(default_factory=LocationConfig)
    display: DisplayConfig = field(default_factory=DisplayConfig)
    imagery: ImageryConfig = field(default_factory=ImageryConfig)
    terminator: TerminatorConfig = field(default_factory=TerminatorConfig)


_SECTION_MAP = {
    "general": GeneralConfig,
    "location": LocationConfig,
    "display": DisplayConfig,
    "imagery": ImageryConfig,
    "terminator": TerminatorConfig,
}


def _merge_section(cls, data: dict):
    """Create a dataclass instance, ignoring unknown keys."""
    valid = {f.name for f in fields(cls)}
    filtered = {k: v for k, v in data.items() if k in valid}
    return cls(**filtered)


def load_config(path: Optional[Path] = None) -> AppConfig:
    """Load configuration from TOML file, falling back to defaults.

    Search order:
      1. Explicit path (--config CLI arg)
      2. ~/.config/live-earth-wallpaper/config.toml
      3. <repo>/config.toml (dev mode only)
      4. Built-in dataclass defaults (no file needed)
    """
    candidates = []
    if path is not None:
        candidates.append(path)
    else:
        candidates.append(DEFAULT_CONFIG_PATH)
        if _REPO_ROOT is not None:
            candidates.append(_REPO_ROOT / "config.toml")

    raw: dict = {}
    for candidate in candidates:
        if candidate.exists():
            raw = tomllib.loads(candidate.read_text())
            break

    kwargs = {}
    for section_name, cls in _SECTION_MAP.items():
        section_data = raw.get(section_name, {})
        kwargs[section_name] = _merge_section(cls, section_data)

    return AppConfig(**kwargs)


def save_config(config: AppConfig, path: Optional[Path] = None) -> Path:
    """Serialize an AppConfig to TOML and write it to disk.

    Args:
        config: The configuration to save
        path: Destination path (default: DEFAULT_CONFIG_PATH)

    Returns:
        The path the config was written to
    """
    if path is None:
        path = DEFAULT_CONFIG_PATH

    path.parent.mkdir(parents=True, exist_ok=True)

    data = asdict(config)
    lines = []
    for section, values in data.items():
        lines.append(f"[{section}]")
        for key, value in values.items():
            if isinstance(value, bool):
                lines.append(f"{key} = {'true' if value else 'false'}")
            elif isinstance(value, str):
                lines.append(f'{key} = "{value}"')
            elif isinstance(value, float):
                lines.append(f"{key} = {value}")
            elif isinstance(value, int):
                lines.append(f"{key} = {value}")
        lines.append("")

    path.write_text("\n".join(lines))
    return path


def ensure_dirs():
    """Create data directories if they don't exist."""
    for d in (TEXTURES_DIR, CACHE_DIR, OUTPUT_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)
