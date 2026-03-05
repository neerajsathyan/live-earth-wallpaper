"""launchd plist generation, install, and uninstall."""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from pathlib import Path

from .config import LOG_DIR

logger = logging.getLogger(__name__)

PLIST_LABEL = "com.live-earth-wallpaper"
PLIST_DIR = Path.home() / "Library" / "LaunchAgents"
PLIST_PATH = PLIST_DIR / f"{PLIST_LABEL}.plist"


def _get_executable_args() -> list[str]:
    """Determine the right executable and arguments for the launchd plist.

    Handles three contexts:
      1. Running inside a .app bundle → use the bundle's binary
      2. Installed entry point (pip install) → use `live-earth-wallpaper`
      3. Development (venv) → use sys.executable -m live_earth_wallpaper
    """
    exe = sys.executable

    # Inside a .app bundle: the binary is the executable itself
    if ".app/Contents/MacOS" in exe:
        return [exe]

    # Check for installed entry point
    entry_point = shutil.which("live-earth-wallpaper")
    if entry_point:
        return [entry_point]

    # Fallback: python -m
    return [exe, "-m", "live_earth_wallpaper"]


def _generate_plist(interval_minutes: int) -> str:
    """Generate a launchd plist XML string."""
    exe_args = _get_executable_args()
    interval_seconds = interval_minutes * 60

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_out = LOG_DIR / "live-earth-wallpaper.log"
    log_err = LOG_DIR / "live-earth-wallpaper.err"

    args_xml = "\n".join(f"        <string>{a}</string>" for a in exe_args)
    args_xml += "\n        <string>--once</string>"

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{PLIST_LABEL}</string>

    <key>ProgramArguments</key>
    <array>
{args_xml}
    </array>

    <key>StartInterval</key>
    <integer>{interval_seconds}</integer>

    <key>RunAtLoad</key>
    <true/>

    <key>StandardOutPath</key>
    <string>{log_out}</string>

    <key>StandardErrorPath</key>
    <string>{log_err}</string>
</dict>
</plist>
"""


def install_launchd(interval_minutes: int = 30) -> None:
    """Install (or update) the launchd plist.

    Args:
        interval_minutes: How often to update the wallpaper
    """
    # Unload existing if present
    if PLIST_PATH.exists():
        subprocess.run(
            ["launchctl", "unload", str(PLIST_PATH)],
            capture_output=True,
        )

    PLIST_DIR.mkdir(parents=True, exist_ok=True)

    plist_content = _generate_plist(interval_minutes)
    PLIST_PATH.write_text(plist_content)
    logger.info("Plist written to %s", PLIST_PATH)

    result = subprocess.run(
        ["launchctl", "load", str(PLIST_PATH)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        logger.error("Failed to load plist: %s", result.stderr)
        raise RuntimeError(f"launchctl load failed: {result.stderr}")

    log_dir = LOG_DIR
    logger.info(
        "Installed launchd agent: %s (interval: %d min)",
        PLIST_LABEL,
        interval_minutes,
    )
    print(f"Installed: {PLIST_PATH}")
    print(f"Wallpaper will update every {interval_minutes} minutes.")
    print(f"Logs: {log_dir}")


def uninstall_launchd() -> None:
    """Unload and remove the launchd plist."""
    if not PLIST_PATH.exists():
        logger.info("No plist found at %s", PLIST_PATH)
        print("Nothing to uninstall.")
        return

    subprocess.run(
        ["launchctl", "unload", str(PLIST_PATH)],
        capture_output=True,
    )
    PLIST_PATH.unlink()
    logger.info("Uninstalled launchd agent: %s", PLIST_LABEL)
    print(f"Removed: {PLIST_PATH}")
