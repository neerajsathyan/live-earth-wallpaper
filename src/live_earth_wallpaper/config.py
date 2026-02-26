"""Configuration loading with dataclass defaults."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Optional

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = PROJECT_DIR / "data"
TEXTURES_DIR = DATA_DIR / "textures"
CACHE_DIR = DATA_DIR / "cache"
OUTPUT_DIR = DATA_DIR / "output"

DEFAULT_CONFIG_PATH = PROJECT_DIR / "config.toml"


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
    """Load configuration from TOML file, falling back to defaults."""
    if path is None:
        path = DEFAULT_CONFIG_PATH

    raw: dict = {}
    if path.exists():
        raw = tomllib.loads(path.read_text())

    kwargs = {}
    for section_name, cls in _SECTION_MAP.items():
        section_data = raw.get(section_name, {})
        kwargs[section_name] = _merge_section(cls, section_data)

    return AppConfig(**kwargs)


def ensure_dirs():
    """Create data directories if they don't exist."""
    for d in (TEXTURES_DIR, CACHE_DIR, OUTPUT_DIR):
        d.mkdir(parents=True, exist_ok=True)
