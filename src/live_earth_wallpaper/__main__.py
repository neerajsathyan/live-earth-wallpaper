"""Entry point and render pipeline orchestration."""

from __future__ import annotations

import logging
import subprocess
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .cli import parse_args
from .config import (
    AppConfig,
    LOG_DIR,
    OUTPUT_DIR,
    cleanup_legacy_files,
    ensure_dirs,
    load_config,
    output_paths,
)

logger = logging.getLogger("live_earth_wallpaper")


def _setup_logging(verbose: bool = False):
    """Configure console + rotating file logging."""
    level = logging.DEBUG if verbose else logging.INFO
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(level)

    # Console handler
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    root.addHandler(console)

    # File handler (rotating, 1 MB, 1 backup — at most ~2 MB on disk)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_file = LOG_DIR / "live-earth-wallpaper.log"
    file_handler = RotatingFileHandler(
        log_file, maxBytes=1024 * 1024, backupCount=1,
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)


def render(config: AppConfig, view_override: str | None = None) -> Path:
    """Execute the full render pipeline and return the output image path.

    Pipeline:
      1. Load base textures (current month's Blue Marble + night lights)
      2. Optionally replace the day texture with live satellite imagery
      3. Compute subsolar point + terminator mask
      4. Blend day/night
      5. Optionally overlay live clouds
      6. Project (globe or flat)
      7. Save output as JPEG
    """
    import numpy as np

    from .clouds import fetch_clouds
    from .compositor import blend_day_night, overlay_clouds
    from .geolocation import get_location
    from .projection import flat_projection, orthographic_projection, place_globe_on_canvas
    from .screen import get_screen_resolution
    from .solar import subsolar_point, terminator_mask
    from .textures import load_textures

    # 1. Load textures
    logger.info("Loading textures...")
    day, night = load_textures(resolution=config.imagery.texture_resolution)
    tex_w, tex_h = day.size
    logger.info("Texture size: %dx%d", tex_w, tex_h)

    # 2. Live satellite imagery for the day side
    coverage = None  # float (H, W): 1 where the day side is real satellite data
    if config.imagery.source == "satellite":
        from .satellite import fetch_satellite_day
        logger.info("Updating satellite imagery...")
        sat = fetch_satellite_day(
            day, ttl_hours=config.imagery.satellite_update_interval_hours,
        )
        if sat is not None:
            day = sat.image
            coverage = np.asarray(sat.coverage, dtype=np.float32) / 255.0
            del sat

    # 3. Compute subsolar point + terminator mask
    ss_lat, ss_lon = subsolar_point()
    logger.info("Subsolar point: lat=%.2f, lon=%.2f", ss_lat, ss_lon)
    mask = terminator_mask(
        tex_h, tex_w, ss_lat, ss_lon,
        twilight_deg=config.terminator.twilight_degrees,
    )

    # 4. Blend day/night
    logger.info("Blending day/night textures...")
    composite = blend_day_night(day, night, mask)
    del day, night

    # 5. Optionally overlay clouds
    if config.imagery.cloud_overlay:
        logger.info("Fetching cloud overlay...")
        cloud_img = fetch_clouds(ttl_hours=config.imagery.cloud_update_interval_hours)
        if cloud_img is not None:
            # Satellite imagery already shows real clouds on the day side, so
            # draw the live cloud map only at night and where there is no
            # satellite coverage (Blue Marble fill).
            weight = None
            if coverage is not None:
                coverage *= mask
                weight = np.subtract(1.0, coverage, out=coverage)
            composite = overlay_clouds(
                composite, cloud_img, opacity=0.4, weight=weight, day_mask=mask,
            )
        else:
            logger.info("No cloud data available, skipping overlay")

    # 6. Get location
    if config.location.mode == "auto":
        logger.info("Detecting location...")
        center_lat, center_lon = get_location()
    else:
        center_lat = config.location.latitude
        center_lon = config.location.longitude
    logger.info("Center: lat=%.2f, lon=%.2f", center_lat, center_lon)

    # 7. Get screen resolution
    if config.display.resolution == "auto":
        screen_w, screen_h = get_screen_resolution()
    else:
        parts = config.display.resolution.lower().split("x")
        screen_w, screen_h = int(parts[0]), int(parts[1])
    logger.info("Screen resolution: %dx%d", screen_w, screen_h)

    # Parse background color
    bg_hex = config.display.background_color.lstrip("#")
    bg_color = tuple(int(bg_hex[i:i+2], 16) for i in (0, 2, 4))

    # 8. Project
    view_mode = view_override or config.general.view_mode

    if view_mode == "globe":
        logger.info("Rendering orthographic globe...")
        globe_size = min(screen_w, screen_h)
        globe = orthographic_projection(
            composite, center_lat, center_lon,
            output_size=globe_size,
            background_color=bg_color,
            glow=True,
        )
        del composite
        result = place_globe_on_canvas(globe, (screen_w, screen_h), bg_color)
        del globe
    else:
        logger.info("Rendering flat map...")
        result = flat_projection(composite, center_lon, (screen_w, screen_h))
        del composite

    return save_output(result)


def save_output(image) -> Path:
    """Save the rendered wallpaper and delete the previous one.

    Saved as high-quality JPEG (typically 5-10x smaller than PNG). Two
    alternating filenames are used so macOS sees a new URL each time and
    actually reloads the picture; only one file is ever kept on disk.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    paths = output_paths()
    existing = [p for p in paths if p.exists()]
    current = max(existing, key=lambda p: p.stat().st_mtime) if existing else paths[1]
    output_path = paths[0] if current == paths[1] else paths[1]

    tmp = output_path.with_suffix(".part")
    image.convert("RGB").save(tmp, "JPEG", quality=92, optimize=True, progressive=True)
    tmp.replace(output_path)

    for p in paths:
        if p != output_path:
            p.unlink(missing_ok=True)

    logger.info("Saved: %s (%d KB)", output_path, output_path.stat().st_size // 1024)
    return output_path


def _auto_setup(config: AppConfig):
    """Download textures if missing (first run, or a new month)."""
    from .textures import download_textures, textures_present

    freed = cleanup_legacy_files()
    if freed:
        logger.info("Removed obsolete files from older versions (%.1f MB freed)", freed / 1e6)

    if textures_present():
        return

    logger.info("Downloading NASA base textures (~3.5 MB)...")
    download_textures(resolution=config.imagery.texture_resolution)
    logger.info("Textures downloaded successfully!")


def main():
    args = parse_args()

    _setup_logging(verbose=args.verbose)

    ensure_dirs()

    config_path = Path(args.config) if args.config else None
    config = load_config(config_path)

    # Handle --preferences
    if args.preferences:
        from .preferences import open_app
        open_app()
        return

    # Handle --setup
    if args.setup:
        from .textures import download_textures
        logger.info("Downloading NASA textures...")
        download_textures(resolution=config.imagery.texture_resolution)
        logger.info("Setup complete!")
        return

    # Handle --install-launchd / --uninstall-launchd
    if args.install_launchd:
        from .scheduler import install_launchd
        install_launchd(config.general.update_interval_minutes)
        return

    if args.uninstall_launchd:
        from .scheduler import uninstall_launchd
        uninstall_launchd()
        return

    # If no actionable CLI flags, launch menu bar app
    has_action = args.once or args.daemon or args.output or args.no_wallpaper or args.view
    if not has_action:
        from .preferences import open_app
        open_app()
        return

    # Auto-download textures on first run
    _auto_setup(config)

    # Handle --daemon
    if args.daemon:
        logger.info("Starting daemon mode (interval: %d min)", config.general.update_interval_minutes)
        while True:
            try:
                output_path = render(config, view_override=args.view)
                if not args.no_wallpaper:
                    _set_wallpapers(config, output_path)
            except Exception:
                logger.exception("Render cycle failed")
            interval = config.general.update_interval_minutes * 60
            logger.info("Sleeping %d minutes...", config.general.update_interval_minutes)
            time.sleep(interval)
        return

    # Default: render once
    output_path = Path(args.output) if args.output else None

    rendered_path = render(config, view_override=args.view)

    if output_path and output_path != rendered_path:
        import shutil
        shutil.copy2(rendered_path, output_path)
        rendered_path = output_path

    if args.once and args.no_wallpaper:
        # Just open the rendered image
        logger.info("Opening rendered image...")
        subprocess.run(["open", str(rendered_path)])
        return

    if not args.no_wallpaper:
        _set_wallpapers(config, rendered_path)

    if args.once:
        logger.info("Done (--once mode)")
    else:
        logger.info("Done")


def _set_wallpapers(config: AppConfig, image_path: Path):
    """Set desktop and optionally lock screen wallpaper."""
    from .wallpaper import set_desktop_wallpaper, set_lock_screen

    logger.info("Setting desktop wallpaper...")
    if set_desktop_wallpaper(image_path):
        logger.info("Desktop wallpaper set successfully")
    else:
        logger.error("Failed to set desktop wallpaper")

    if config.general.set_lockscreen:
        logger.info("Setting lock screen...")
        if set_lock_screen(image_path):
            logger.info("Lock screen set successfully")
        else:
            logger.warning("Failed to set lock screen (may require restart)")


if __name__ == "__main__":
    main()
