#!/bin/bash
# Build Live Earth Wallpaper as a native macOS .app bundle and DMG using Nuitka.
#
# Prerequisites:
#   pip install -e ".[dev]"
#
# Usage:
#   bash build.sh          # build .app + DMG
#   bash build.sh --dev    # dev build (not standalone, faster iteration)

set -euo pipefail

APP_NAME="Live Earth Wallpaper"
DMG_NAME="LiveEarthWallpaper"
VERSION="1.0.0"
BUNDLE_ID="com.live-earth-wallpaper"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

# Use venv python if available, otherwise system python3
if [[ -f ".venv/bin/python" ]]; then
    PYTHON=".venv/bin/python"
elif command -v python3 &>/dev/null; then
    PYTHON="python3"
elif command -v python &>/dev/null; then
    PYTHON="python"
else
    echo "ERROR: No Python interpreter found"
    exit 1
fi
echo "==> Using Python: $PYTHON"

# ---------------------------------------------------------------------------
# 1. Clean previous builds
# ---------------------------------------------------------------------------
echo "==> Cleaning previous builds..."
rm -rf build dist main.build main.dist main.onefile-build

# ---------------------------------------------------------------------------
# 2. Build with Nuitka
# ---------------------------------------------------------------------------
NUITKA_ARGS=(
    --standalone
    --macos-create-app-bundle
    "--macos-app-name=${APP_NAME}"
    --macos-app-version="${VERSION}"
    --include-package=live_earth_wallpaper
    --include-package-data=skyfield
    --include-package-data=certifi
    --nofollow-import-to=scipy,matplotlib,tkinter,PyQt5,wx,test,distutils,setuptools,pip
    --output-dir=dist
    --remove-output
    --python-flag=-OO
)

# Add icon if it exists
if [[ -f "assets/AppIcon.icns" ]]; then
    NUITKA_ARGS+=("--macos-app-icon=assets/AppIcon.icns")
fi

if [[ "${1:-}" == "--dev" ]]; then
    echo "==> Building (dev mode — not standalone, faster)..."
    $PYTHON -m nuitka \
        --macos-create-app-bundle \
        "--macos-app-name=${APP_NAME}" \
        --include-package=live_earth_wallpaper \
        --output-dir=dist \
        main.py
else
    echo "==> Building standalone .app with Nuitka..."
    $PYTHON -m nuitka "${NUITKA_ARGS[@]}" main.py
fi

# Nuitka outputs to dist/main.app — rename to our app name
if [[ -d "dist/main.app" ]]; then
    mv "dist/main.app" "dist/${APP_NAME}.app"
fi

if [[ ! -d "dist/${APP_NAME}.app" ]]; then
    echo "ERROR: Build failed — dist/${APP_NAME}.app not found"
    exit 1
fi

# ---------------------------------------------------------------------------
# 3. Patch Info.plist with additional keys
# ---------------------------------------------------------------------------
PLIST="dist/${APP_NAME}.app/Contents/Info.plist"
echo "==> Patching Info.plist..."

# Menu bar app — no Dock icon
/usr/libexec/PlistBuddy -c "Add :LSUIElement bool true" "$PLIST" 2>/dev/null || \
    /usr/libexec/PlistBuddy -c "Set :LSUIElement true" "$PLIST"

# High-resolution support
/usr/libexec/PlistBuddy -c "Add :NSHighResolutionCapable bool true" "$PLIST" 2>/dev/null || \
    /usr/libexec/PlistBuddy -c "Set :NSHighResolutionCapable true" "$PLIST"

# Apple Events usage description
/usr/libexec/PlistBuddy -c "Add :NSAppleEventsUsageDescription string 'Live Earth Wallpaper needs Apple Events to set your desktop.'" "$PLIST" 2>/dev/null || \
    /usr/libexec/PlistBuddy -c "Set :NSAppleEventsUsageDescription 'Live Earth Wallpaper needs Apple Events to set your desktop.'" "$PLIST"

# Bundle identifier
/usr/libexec/PlistBuddy -c "Add :CFBundleIdentifier string ${BUNDLE_ID}" "$PLIST" 2>/dev/null || \
    /usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier ${BUNDLE_ID}" "$PLIST"

# Display name
/usr/libexec/PlistBuddy -c "Add :CFBundleDisplayName string '${APP_NAME}'" "$PLIST" 2>/dev/null || \
    /usr/libexec/PlistBuddy -c "Set :CFBundleDisplayName '${APP_NAME}'" "$PLIST"

echo "==> Built: dist/${APP_NAME}.app"
du -sh "dist/${APP_NAME}.app"

# ---------------------------------------------------------------------------
# 4. Create DMG (skip for dev builds)
# ---------------------------------------------------------------------------
if [[ "${1:-}" == "--dev" ]]; then
    echo "==> Skipping DMG for dev build."
    echo "==> Done! Run with:"
    echo "    ./dist/${APP_NAME}.app/Contents/MacOS/main --once --no-wallpaper"
    exit 0
fi

DMG_PATH="dist/${DMG_NAME}-${VERSION}.dmg"
STAGING="/tmp/dmg-staging-$$"

echo "==> Creating DMG..."
rm -rf "$STAGING"
mkdir -p "$STAGING"
cp -r "dist/${APP_NAME}.app" "$STAGING/"
ln -s /Applications "$STAGING/Applications"

hdiutil create \
    -volname "$APP_NAME" \
    -srcfolder "$STAGING" \
    -ov -format UDZO \
    "$DMG_PATH"

rm -rf "$STAGING"

echo "==> Done!"
echo "    App: dist/${APP_NAME}.app"
echo "    DMG: ${DMG_PATH}"
echo "    Size: $(du -sh "dist/${APP_NAME}.app" | cut -f1)"
