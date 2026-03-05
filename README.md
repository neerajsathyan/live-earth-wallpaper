# Live Earth Wallpaper

A macOS menu bar application that renders a live Earth day/night view as your desktop wallpaper and lock screen, centered on your geolocation.

Uses NASA Blue Marble (day) and Black Marble (night) imagery, blended with a real-time solar terminator and optional live cloud overlay. Renders either an orthographic globe or a flat map projection.

Inspired by [blairw/liveworldmap](https://github.com/blairw/liveworldmap).

## Features

- Real-time day/night terminator calculated via Skyfield ephemeris
- Orthographic globe projection with atmospheric glow, or flat map view
- Live cloud overlay from [clouds.matteason.co.uk](https://clouds.matteason.co.uk) (updated every ~3 hours)
- Auto-detects your location via IP geolocation (or set manually)
- Sets both desktop wallpaper and lock screen on macOS
- **Menu bar app** — lives in the macOS status bar with a globe icon
- **Automatic updates** — built-in timer updates wallpaper at a configurable interval (default: every 30 minutes)
- Native settings window accessible from the menu bar
- Standalone .app bundle compiled to native binary — no Python installation required

## Installation

### Option A: Download the DMG (recommended)

1. Download `LiveEarthWallpaper-1.0.0.dmg` from the [Releases](https://github.com/neerajsathyan/live-earth-wallpaper/releases) page
2. Open the DMG and drag **Live Earth Wallpaper** to your Applications folder
3. Launch the app — it appears in the menu bar and starts updating your wallpaper

### Option B: Install with pip

Requires Python 3.10+ and macOS.

```bash
pip install live-earth-wallpaper
```

### Option C: Install from source

```bash
git clone <repo-url>
cd live-earth-wallpaper
pip install .
```

## Quick Start

### Standalone App (.app bundle)

1. Launch **Live Earth Wallpaper** from Applications
2. A globe icon appears in your menu bar
3. NASA textures (~11 MB) download automatically on first run
4. The wallpaper is set immediately and updates every 30 minutes

### Menu Bar

Click the globe icon in the menu bar to access:

- **Last updated** — shows when the wallpaper was last rendered
- **Update Now** — immediately renders and sets the wallpaper
- **Preferences...** — opens the settings window to configure all options
- **Quit** — stops the app and removes it from the menu bar

The app runs silently in the background — no Dock icon, just the menu bar.

### CLI

The app also works as a command-line tool for scripting and one-off renders:

```bash
# Launch the menu bar app (same as double-clicking)
live-earth-wallpaper

# Render once and set wallpaper, then exit
live-earth-wallpaper --once

# Just render without changing your wallpaper
live-earth-wallpaper --once --no-wallpaper

# Open the settings window
live-earth-wallpaper --preferences

# Download textures manually (happens automatically on first run)
live-earth-wallpaper --setup
```

## CLI Reference

```
live-earth-wallpaper [options]

Options:
  --preferences         Open the settings window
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

When launched without any flags, the app starts as a menu bar application with automatic wallpaper updates.

## Configuration

You can configure settings in two ways:

1. **Settings window** — click the menu bar icon and select "Preferences...", or run `live-earth-wallpaper --preferences`
2. **TOML config file** — edit `~/.config/live-earth-wallpaper/config.toml` directly (or copy `config.example.toml`)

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

All settings are optional — sensible defaults are used when no config file is present.

## Data Locations

| What | Path |
|------|------|
| Config | `~/.config/live-earth-wallpaper/config.toml` |
| Textures | `~/Library/Application Support/LiveEarthWallpaper/textures/` |
| Cache | `~/Library/Caches/LiveEarthWallpaper/` |
| Output | `~/Library/Application Support/LiveEarthWallpaper/output/` |
| Logs | `~/Library/Logs/LiveEarthWallpaper/` |

When running from a development checkout, all data is stored in `data/` under the repo root instead.

## How It Works

Each render cycle follows this pipeline:

1. **Load textures** — NASA Blue Marble (day) and Black Marble (night)
2. **Compute subsolar point** — Where the sun is directly overhead, via Skyfield
3. **Generate terminator mask** — Great-circle distance from each pixel to the subsolar point, with a smooth cosine twilight gradient
4. **Blend day/night** — Weighted blend using the terminator mask
5. **Overlay clouds** (optional) — Live cloud imagery composited on top
6. **Project** — Orthographic globe (centered on your location) or recentered flat map
7. **Set wallpaper** — Desktop via PyObjC `NSWorkspace`, lock screen via cached image replacement

## Imagery Sources

| Layer | Source | Size |
|-------|--------|------|
| Day | [NASA Blue Marble](https://visibleearth.nasa.gov/images/73909) | ~7 MB |
| Night | [NASA Black Marble](https://visibleearth.nasa.gov/images/79765) | ~4 MB |
| Clouds | [clouds.matteason.co.uk](https://clouds.matteason.co.uk) | ~2 MB |

## Building the .app Bundle

Uses [Nuitka](https://nuitka.net/) to compile Python to a native binary — no Python interpreter bundled:

```bash
# Install build dependencies
pip install -e ".[dev]"

# Build standalone .app + DMG (~68 MB)
bash build.sh

# Or dev build (faster iteration, not standalone)
bash build.sh --dev
```

The built app and DMG will be in `dist/`.

## Project Structure

```
live-earth-wallpaper/
├── pyproject.toml
├── main.py                  # Nuitka entry point
├── build.sh                 # Build script (Nuitka → .app + DMG)
├── config.example.toml
├── assets/                  # App icon
├── src/live_earth_wallpaper/
│   ├── __main__.py          # Entry point, render pipeline
│   ├── cli.py               # Argument parsing
│   ├── config.py            # Config + path resolution
│   ├── solar.py             # Subsolar point + terminator mask
│   ├── projection.py        # Orthographic globe + flat map
│   ├── compositor.py        # Day/night blending + cloud overlay
│   ├── clouds.py            # Cloud map fetcher with caching
│   ├── geolocation.py       # IP-based location with caching
│   ├── preferences.py       # Menu bar app, settings window, update timer
│   ├── wallpaper.py         # macOS wallpaper + lock screen setter
│   ├── textures.py          # NASA texture downloader
│   ├── screen.py            # Screen resolution detection
│   └── scheduler.py         # launchd plist management
└── tests/
```

## Development

```bash
git clone <repo-url>
cd live-earth-wallpaper
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## License

MIT
