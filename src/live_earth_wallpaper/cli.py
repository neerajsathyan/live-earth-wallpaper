"""Command-line interface for live-earth-wallpaper."""

from __future__ import annotations

import argparse


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        prog="live-earth-wallpaper",
        description="Live Earth day/night wallpaper for macOS",
    )

    parser.add_argument(
        "--preferences",
        action="store_true",
        help="Open the preferences window",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Render once and exit (default: render + set wallpaper)",
    )
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Download NASA textures and exit",
    )
    parser.add_argument(
        "--install-launchd",
        action="store_true",
        help="Install launchd plist for periodic updates",
    )
    parser.add_argument(
        "--uninstall-launchd",
        action="store_true",
        help="Remove launchd plist",
    )
    parser.add_argument(
        "--daemon",
        action="store_true",
        help="Run as a daemon with sleep loop",
    )
    parser.add_argument(
        "--view",
        choices=["globe", "flat"],
        default=None,
        help="Override view mode (globe or flat)",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to config TOML file",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output image path (default: data/output/wallpaper.png)",
    )
    parser.add_argument(
        "--no-wallpaper",
        action="store_true",
        help="Don't set the wallpaper, just render the image",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )

    return parser.parse_args(argv)
