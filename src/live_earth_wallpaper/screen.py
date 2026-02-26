"""Screen resolution detection via macOS NSScreen (PyObjC)."""

from __future__ import annotations

import logging
import subprocess

logger = logging.getLogger(__name__)


def get_screen_resolution() -> tuple[int, int]:
    """Get the main screen resolution in pixels.

    Tries PyObjC NSScreen first, falls back to system_profiler.

    Returns:
        (width, height) in pixels
    """
    try:
        return _get_resolution_pyobjc()
    except Exception:
        logger.debug("PyObjC NSScreen failed, trying system_profiler fallback")

    try:
        return _get_resolution_system_profiler()
    except Exception:
        logger.warning("Could not detect screen resolution, using 1920x1080 default")
        return (1920, 1080)


def _get_resolution_pyobjc() -> tuple[int, int]:
    """Get resolution using PyObjC."""
    from AppKit import NSScreen

    screen = NSScreen.mainScreen()
    frame = screen.frame()
    backing = screen.backingScaleFactor()

    width = int(frame.size.width * backing)
    height = int(frame.size.height * backing)

    logger.info("Screen resolution (PyObjC): %dx%d", width, height)
    return (width, height)


def _get_resolution_system_profiler() -> tuple[int, int]:
    """Fallback: parse system_profiler output."""
    result = subprocess.run(
        ["system_profiler", "SPDisplaysDataType"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    for line in result.stdout.splitlines():
        if "Resolution" in line:
            # e.g., "Resolution: 2560 x 1440 Retina"
            parts = line.split(":")[-1].strip().split()
            width = int(parts[0])
            height = int(parts[2])
            logger.info("Screen resolution (system_profiler): %dx%d", width, height)
            return (width, height)
    raise RuntimeError("Could not parse resolution from system_profiler")
