"""macOS desktop and lock screen wallpaper setter."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def set_desktop_wallpaper(image_path: Path) -> bool:
    """Set the desktop wallpaper on all screens.

    Tries PyObjC NSWorkspace first, falls back to osascript.

    Args:
        image_path: Absolute path to the wallpaper image

    Returns:
        True if successful
    """
    image_path = image_path.resolve()
    if not image_path.exists():
        raise FileNotFoundError(f"Wallpaper image not found: {image_path}")

    try:
        return _set_desktop_pyobjc(image_path)
    except Exception as e:
        logger.debug("PyObjC desktop setter failed: %s, trying osascript", e)

    return _set_desktop_osascript(image_path)


def _set_desktop_pyobjc(image_path: Path) -> bool:
    """Set wallpaper using PyObjC NSWorkspace."""
    from AppKit import NSScreen, NSWorkspace
    from Foundation import NSURL

    workspace = NSWorkspace.sharedWorkspace()
    url = NSURL.fileURLWithPath_(str(image_path))

    for screen in NSScreen.screens():
        result, error = workspace.setDesktopImageURL_forScreen_options_error_(
            url, screen, {}, None
        )
        if not result:
            logger.error("Failed to set wallpaper for screen: %s", error)
            return False

    logger.info("Desktop wallpaper set via PyObjC: %s", image_path)
    return True


def _set_desktop_osascript(image_path: Path) -> bool:
    """Fallback: set wallpaper using osascript."""
    script = f'''
    tell application "System Events"
        tell every desktop
            set picture to "{image_path}"
        end tell
    end tell
    '''
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.returncode != 0:
        logger.error("osascript wallpaper setter failed: %s", result.stderr)
        return False

    logger.info("Desktop wallpaper set via osascript: %s", image_path)
    return True


def set_lock_screen(image_path: Path) -> bool:
    """Set the lock screen wallpaper by replacing the cached image.

    This replaces the lock screen image at:
    ~/Library/Caches/Desktop Pictures/{UUID}/lockscreen.png

    Args:
        image_path: Path to the wallpaper image

    Returns:
        True if successful
    """
    image_path = image_path.resolve()

    try:
        uuid = _get_user_uuid()
    except Exception as e:
        logger.error("Could not get user UUID: %s", e)
        return False

    lockscreen_dir = Path.home() / "Library" / "Caches" / "Desktop Pictures" / uuid
    if not lockscreen_dir.exists():
        # macOS 14 (Sonoma) and later have no separate lock screen image: the
        # lock screen shows the desktop wallpaper, which is already set.
        logger.debug("No lock screen cache (%s); lock screen follows desktop", lockscreen_dir)
        return True

    lockscreen_path = lockscreen_dir / "lockscreen.png"

    try:
        from PIL import Image

        img = Image.open(image_path)
        img.save(lockscreen_path, "PNG")
        logger.info("Lock screen image set: %s", lockscreen_path)
        return True
    except Exception as e:
        logger.error("Failed to set lock screen: %s", e)
        return False


def _get_user_uuid() -> str:
    """Get the macOS user GeneratedUID via dscl."""
    import getpass

    username = getpass.getuser()
    result = subprocess.run(
        ["dscl", ".", "-read", f"/Users/{username}", "GeneratedUID"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if result.returncode != 0:
        raise RuntimeError(f"dscl failed: {result.stderr}")

    # Output: "GeneratedUID: XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX"
    for line in result.stdout.splitlines():
        if "GeneratedUID" in line:
            return line.split(":")[-1].strip()

    raise RuntimeError("GeneratedUID not found in dscl output")
