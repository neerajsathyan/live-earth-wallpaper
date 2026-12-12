# Live Earth Wallpaper

A macOS menu bar application that renders a live Earth day/night view as your desktop wallpaper and lock screen, centered on your geolocation.

By default the day side is **near-real-time satellite imagery** from NASA's VIIRS instruments (NOAA-20 / NOAA-21), refreshed every few hours, so the clouds, storms, snow cover and smoke you see are the actual ones from the last day. Night is NASA Black Marble city lights, blended through a real-time solar terminator, with a live cloud map over the night side. Renders either an orthographic globe or a flat map projection.

Inspired by [blairw/liveworldmap](https://github.com/blairw/liveworldmap).

## Features

- **Live satellite view** — true-colour NASA VIIRS imagery from the last ~24 hours (today's passes on top of yesterday's), via [NASA GIBS](https://www.earthdata.nasa.gov/engage/open-data-services-software/earthdata-developer-portal/gibs-api)
- **Seasonal fallback** — cloud-free Blue Marble mode uses the image for the *current month* (correct snow cover and vegetation), also used to fill polar night
- Real-time day/night terminator (analytic solar position, ±0.02°)
- Orthographic globe projection with atmospheric glow, or flat map view
- Live cloud overlay from [clouds.matteason.co.uk](https://clouds.matteason.co.uk) on the night side (updated every ~3 hours)
- **Small disk footprint** — ~10 MB of data in total, bounded; old files are cleaned up automatically
- Auto-detects your location via IP geolocation (or set manually)
- Sets both desktop wallpaper and lock screen on macOS
- **Menu bar app** — lives in the macOS status bar with a globe icon
- **Automatic updates** — built-in timer updates wallpaper at a configurable interval (default: every 30 minutes)
- Native settings window accessible from the menu bar
- **Launch at Login** toggle (uses macOS's native Login Items, macOS 13+)
- Standalone .app bundle compiled to native binary — no Python installation required
- Hardened-runtime code signing and notarization support for a trusted, warning-free install

## Installation

### Option A: Download the DMG (recommended)

1. Download `LiveEarthWallpaper-1.1.0.dmg` from the [Releases](https://github.com/neerajsathyan/live-earth-wallpaper/releases) page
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
3. NASA imagery downloads automatically on first run (~3.5 MB base textures, then ~4-6 MB of satellite imagery a day)
4. The wallpaper is set immediately and updates every 30 minutes

### Menu Bar

Click the globe icon in the menu bar to access:

- **Last updated** — shows when the wallpaper was last rendered
- **Update Now** — immediately renders and sets the wallpaper
- **Preferences...** — opens the settings window to configure all options
- **Launch at Login** — start automatically when you log in (app bundle only)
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
source = "satellite"             # "satellite" (live NASA VIIRS) or "blue_marble" (cloud-free, current month)
satellite_update_interval_hours = 3
cloud_overlay = true
cloud_update_interval_hours = 3
texture_resolution = "medium"    # "low" (2048px), "medium" (4096px), or "high" (5400px, for 5K/6K displays)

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

### Disk usage

Everything the app stores is bounded and replaced in place — nothing accumulates over time:

| File | Size |
|------|------|
| Current month's Blue Marble + night lights | ~3.4 MB |
| Satellite composite + base layer (+ small masks) | ~5-6 MB |
| Cloud map | ~1.4 MB |
| Rendered wallpaper (one JPEG, alternating name) | ~0.3-1 MB |
| Logs (rotated) | ≤ 2 MB |

Older versions stored a 16 MB solar ephemeris, full-size PNG wallpapers and multi-MB logs; these are removed automatically on first launch.

## How It Works

Each render cycle follows this pipeline:

1. **Load textures** — NASA Blue Marble for the current month (day) and Black Marble (night)
2. **Satellite imagery** (default) — Today's and yesterday's VIIRS swaths from NOAA-21 and NOAA-20 are stacked freshest-first; gaps (polar night, areas not yet imaged today) fall back to Blue Marble with a feathered edge
3. **Compute subsolar point** — Where the sun is directly overhead (NOAA/Meeus solar position algorithm)
4. **Generate terminator mask** — Great-circle distance from each pixel to the subsolar point, with a smooth cosine twilight gradient
5. **Blend day/night** — Weighted blend using the terminator mask
6. **Overlay clouds** (optional) — Live cloud map, drawn on the night side and wherever there is no satellite coverage (the satellite day side already shows real clouds)
7. **Project** — Orthographic globe (centered on your location) or recentered flat map
8. **Set wallpaper** — Desktop via PyObjC `NSWorkspace` (on macOS 14+ the lock screen follows the desktop picture)

## Imagery Sources

| Layer | Source | Updated | Download |
|-------|--------|---------|----------|
| Day (satellite) | [NASA GIBS](https://gibs.earthdata.nasa.gov) — VIIRS NOAA-21 / NOAA-20 Corrected Reflectance (True Color) | every few hours | ~1-3 MB per layer |
| Day (fallback) | [NASA Blue Marble Next Generation](https://visibleearth.nasa.gov/collection/1484/blue-marble), monthly | monthly | ~2.5 MB |
| Night | [NASA Black Marble](https://visibleearth.nasa.gov/images/79765) | static | ~0.8 MB |
| Clouds | [clouds.matteason.co.uk](https://clouds.matteason.co.uk) | every ~3 hours | ~1.4 MB |

Satellite imagery: NASA Global Imagery Browse Services (GIBS), part of NASA's Earth Science Data and Information System (ESDIS).

## Building the .app Bundle

Uses [Nuitka](https://nuitka.net/) to compile the Python code to a native, self-contained app bundle — users don't need Python installed:

```bash
# Install build dependencies
pip install -e ".[dev]"

# Build standalone .app + DMG
bash build.sh

# Or dev build (faster iteration, not standalone)
bash build.sh --dev
```

The built app and DMG will be in `dist/`.

### Signed & notarized (trusted) builds

Without a Developer ID the app is ad-hoc signed: it runs on the Mac that built it, but on other Macs Gatekeeper will block it ("cannot be opened because the developer cannot be verified"). To produce a build that opens with no warnings anywhere:

1. Join the [Apple Developer Program](https://developer.apple.com/programs/) and create a **Developer ID Application** certificate (Xcode → Settings → Accounts → Manage Certificates).
2. Store notarization credentials once (use an [app-specific password](https://support.apple.com/102654)):
   ```bash
   xcrun notarytool store-credentials LEW_NOTARY --apple-id you@example.com --team-id TEAMID
   ```
3. Build:
   ```bash
   SIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)" \
   NOTARY_PROFILE=LEW_NOTARY \
   bash build.sh
   ```

The script signs every binary inside-out with the hardened runtime and a minimal set of entitlements ([packaging/entitlements.plist](packaging/entitlements.plist)), notarizes and staples both the app and the DMG, and runs a Gatekeeper check.

**macOS compatibility:** the app runs on the macOS versions supported by the Python used to build it (`LSMinimumSystemVersion` is set automatically from the bundled binaries). Homebrew's Python targets the macOS it was built on; for builds you distribute, use the [python.org](https://www.python.org/downloads/macos/) universal2 installer to create the venv.

## Project Structure

```
live-earth-wallpaper/
├── pyproject.toml
├── main.py                  # Nuitka entry point
├── build.sh                 # Build script (Nuitka → .app + DMG)
├── config.example.toml
├── assets/                  # App icon
├── packaging/               # Hardened-runtime entitlements
├── src/live_earth_wallpaper/
│   ├── __main__.py          # Entry point, render pipeline
│   ├── cli.py               # Argument parsing
│   ├── config.py            # Config + path resolution
│   ├── solar.py             # Subsolar point + terminator mask
│   ├── projection.py        # Orthographic globe + flat map
│   ├── compositor.py        # Day/night blending + cloud overlay
│   ├── satellite.py         # NASA GIBS VIIRS live imagery + compositing
│   ├── clouds.py            # Cloud map fetcher with caching
│   ├── geolocation.py       # IP-based location with caching
│   ├── preferences.py       # Menu bar app, settings window, update timer
│   ├── wallpaper.py         # macOS wallpaper + lock screen setter
│   ├── textures.py          # Monthly Blue Marble + night texture manager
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
