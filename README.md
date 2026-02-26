# Live Earth Wallpaper

A macOS app that renders a live Earth day/night view as your desktop wallpaper and lock screen, centered on your geolocation.

Uses NASA Blue Marble (day) and Black Marble (night) imagery, blended with a real-time solar terminator and optional live cloud overlay. Renders either an orthographic globe or a flat map projection.

Inspired by [blairw/liveworldmap](https://github.com/blairw/liveworldmap).

## Features

- Real-time day/night terminator calculated via Skyfield ephemeris
- Orthographic globe projection with atmospheric glow, or flat map view
- Live cloud overlay from [clouds.matteason.co.uk](https://clouds.matteason.co.uk) (updated every ~3 hours)
- Auto-detects your location via IP geolocation (or set manually)
- Sets both desktop wallpaper and lock screen on macOS
- Periodic updates via launchd or daemon mode

## Requirements

- macOS
- Python 3.10+

## Installation

```bash
git clone <repo-url>
cd live-earth-wallpaper
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Quick Start

```bash
# 1. Download NASA textures (~11 MB)
python -m live_earth_wallpaper --setup

# 2. Render a globe and set it as your wallpaper
python -m live_earth_wallpaper --once

# 3. Or just render without changing your wallpaper
python -m live_earth_wallpaper --once --no-wallpaper
```

The rendered image is saved to `data/output/wallpaper.png`.

## Usage

```
python -m live_earth_wallpaper [options]

Options:
  --setup               Download NASA textures and exit
  --once                Render once and exit
  --daemon              Run continuously with a sleep loop
  --install-launchd     Install a launchd agent for periodic updates
  --uninstall-launchd   Remove the launchd agent
  --view {globe,flat}   Override the view mode
  --config PATH         Path to a TOML config file
  --output PATH         Output image path
  --no-wallpaper        Render the image without setting it as wallpaper
  -v, --verbose         Enable verbose logging
```

### Automatic Updates

Install a launchd agent to update the wallpaper on a schedule (default: every 30 minutes):

```bash
python -m live_earth_wallpaper --install-launchd
```

Logs are written to `/tmp/live-earth-wallpaper.log`. To stop:

```bash
python -m live_earth_wallpaper --uninstall-launchd
```

## Configuration

Copy `config.example.toml` to `config.toml` and edit to taste:

```toml
[general]
view_mode = "globe"              # "globe" or "flat"
update_interval_minutes = 30
set_lockscreen = true

[location]
mode = "auto"                    # "auto" (IP geolocation) or "manual"
latitude = 0.0
longitude = 0.0

[display]
resolution = "auto"              # "auto" or "WIDTHxHEIGHT" (e.g. "2560x1440")
background_color = "#000011"

[imagery]
cloud_overlay = true
cloud_update_interval_hours = 3
texture_resolution = "medium"    # "low", "medium", or "high"

[terminator]
twilight_degrees = 6.0           # Width of the day/night transition zone
```

## How It Works

Each render cycle follows this pipeline:

1. **Load textures** - NASA Blue Marble (day) and Black Marble (night)
2. **Compute subsolar point** - Where the sun is directly overhead, via Skyfield
3. **Generate terminator mask** - Great-circle distance from each pixel to the subsolar point, with a smooth cosine twilight gradient
4. **Blend day/night** - Weighted blend using the terminator mask
5. **Overlay clouds** (optional) - Live cloud imagery composited on top
6. **Project** - Orthographic globe (centered on your location) or recentered flat map
7. **Set wallpaper** - Desktop via PyObjC `NSWorkspace`, lock screen via cached image replacement

## Imagery Sources

| Layer | Source | Size |
|-------|--------|------|
| Day | [NASA Blue Marble](https://visibleearth.nasa.gov/images/73909) | ~7 MB |
| Night | [NASA Black Marble](https://visibleearth.nasa.gov/images/79765) | ~4 MB |
| Clouds | [clouds.matteason.co.uk](https://clouds.matteason.co.uk) | ~2 MB |

## Project Structure

```
live-earth-wallpaper/
├── pyproject.toml
├── config.example.toml
├── src/live_earth_wallpaper/
│   ├── __main__.py          # Entry point, render pipeline
│   ├── cli.py               # Argument parsing
│   ├── config.py            # TOML config with dataclass defaults
│   ├── solar.py             # Subsolar point + terminator mask
│   ├── projection.py        # Orthographic globe + flat map
│   ├── compositor.py        # Day/night blending + cloud overlay
│   ├── clouds.py            # Cloud map fetcher with caching
│   ├── geolocation.py       # IP-based location with caching
│   ├── wallpaper.py         # macOS wallpaper + lock screen setter
│   ├── textures.py          # NASA texture downloader
│   ├── screen.py            # Screen resolution detection
│   └── scheduler.py         # launchd plist management
├── data/                    # Runtime data (gitignored)
└── tests/
```

## Running Tests

```bash
pip install -e ".[dev]"
pytest
```

## License

MIT
