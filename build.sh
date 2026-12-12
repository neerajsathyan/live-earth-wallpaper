#!/bin/bash
# Build Live Earth Wallpaper as a standalone, signed macOS .app and DMG (Nuitka).
#
# Prerequisites:
#   pip install -e ".[dev]"
#
# Usage:
#   bash build.sh            # standalone .app + DMG (ad-hoc signed unless configured)
#   bash build.sh --dev      # dev build (not standalone, faster iteration)
#
# Trusted distribution (no Gatekeeper warnings on other Macs) needs an Apple
# Developer ID. Set these environment variables:
#
#   SIGN_IDENTITY   "Developer ID Application: Your Name (TEAMID)"
#                   (list yours with: security find-identity -v -p codesigning)
#   NOTARY_PROFILE  name of a notarytool keychain profile, created once with:
#                   xcrun notarytool store-credentials NOTARY_PROFILE \
#                       --apple-id you@example.com --team-id TEAMID
#   BUNDLE_ID       optional, defaults to io.github.neerajsathyan.LiveEarthWallpaper
#
# With SIGN_IDENTITY + NOTARY_PROFILE the app and DMG are signed with the
# hardened runtime, notarized by Apple and stapled, so they open with no
# warnings, even offline.
#
# Compatibility: the app runs on the macOS versions the *building* Python
# supports. Homebrew Python targets the macOS it was built on; for builds you
# distribute, use the python.org "universal2" installer (macOS 11+).

set -euo pipefail

APP_NAME="Live Earth Wallpaper"
EXE_NAME="LiveEarthWallpaper"
DMG_NAME="LiveEarthWallpaper"
BUNDLE_ID="${BUNDLE_ID:-io.github.neerajsathyan.LiveEarthWallpaper}"
SIGN_IDENTITY="${SIGN_IDENTITY:--}"   # "-" = ad-hoc
NOTARY_PROFILE="${NOTARY_PROFILE:-}"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

VERSION="$(sed -n 's/^version *= *"\(.*\)"/\1/p' pyproject.toml | head -1)"
ENTITLEMENTS="packaging/entitlements.plist"
APP="dist/${APP_NAME}.app"
PLIST="${APP}/Contents/Info.plist"

# Use venv python if available, otherwise system python3
if [[ -f ".venv/bin/python" ]]; then
    PYTHON=".venv/bin/python"
elif command -v python3 &>/dev/null; then
    PYTHON="python3"
else
    echo "ERROR: No Python interpreter found"
    exit 1
fi
echo "==> Using Python: $PYTHON ($($PYTHON --version)), version ${VERSION}"

plist_set() {  # plist_set KEY TYPE VALUE   (TYPE: string | bool)
    plutil -replace "$1" "-$2" "$3" "$PLIST"
}

# ---------------------------------------------------------------------------
# 1. Clean previous builds
# ---------------------------------------------------------------------------
echo "==> Cleaning previous builds..."
rm -rf build dist main.build main.dist main.onefile-build

# ---------------------------------------------------------------------------
# 2. Build with Nuitka
# ---------------------------------------------------------------------------
COMMON_ARGS=(
    --macos-create-app-bundle
    "--macos-app-name=${APP_NAME}"
    "--macos-app-version=${VERSION}"
    --macos-app-mode=ui-element           # menu bar app: no Dock icon
    --macos-prohibit-multiple-instances
    "--output-filename=${EXE_NAME}"
    --include-package=live_earth_wallpaper
    --output-dir=dist
)
if [[ -f "assets/AppIcon.icns" ]]; then
    COMMON_ARGS+=("--macos-app-icon=assets/AppIcon.icns")
fi

# ccache: on macOS Nuitka downloads an Intel-only ccache. Under Rosetta it makes
# clang/xcrun start as x86_64, which fails ("unable to load libxcrun ... need
# 'x86_64'") with Command Line Tools that ship arm64 only. Use a native ccache
# when installed (brew install ccache), otherwise build without one.
CCACHE="$(command -v ccache || true)"
if [[ -n "$CCACHE" ]] && lipo -archs "$CCACHE" 2>/dev/null | grep -qw "$(uname -m)"; then
    export NUITKA_CCACHE_BINARY="$CCACHE"
    echo "==> Using ccache: $CCACHE"
else
    COMMON_ARGS+=(--disable-cache=ccache)
    echo "==> ccache: none native (brew install ccache for faster rebuilds)"
fi

if [[ "${1:-}" == "--dev" ]]; then
    echo "==> Building (dev mode — not standalone, faster)..."
    $PYTHON -m nuitka "${COMMON_ARGS[@]}" main.py
else
    echo "==> Building standalone .app with Nuitka..."
    $PYTHON -m nuitka "${COMMON_ARGS[@]}" \
        --standalone \
        --include-package-data=certifi \
        --nofollow-import-to=scipy,matplotlib,tkinter,PyQt5,wx,test,distutils,setuptools,pip,skyfield,jplephem,pytest \
        --remove-output \
        --python-flag=-OO \
        main.py
fi

# Nuitka names the bundle after the script — rename to our app name
for built in dist/main.app "dist/${EXE_NAME}.app"; do
    if [[ -d "$built" && "$built" != "$APP" ]]; then
        rm -rf "$APP"
        mv "$built" "$APP"
    fi
done

if [[ ! -d "$APP" ]]; then
    echo "ERROR: Build failed — ${APP} not found"
    exit 1
fi

# ---------------------------------------------------------------------------
# 3. Info.plist — must be finalised BEFORE signing (signing seals it)
# ---------------------------------------------------------------------------
echo "==> Writing Info.plist..."

# Minimum macOS = the highest minimum of any bundled binary (honest value, so
# older Macs get a clear "requires macOS X" message instead of a crash).
MIN_OS="11.0"
while IFS= read -r -d '' f; do
    if file -b "$f" | grep -q "Mach-O"; then
        v="$(otool -l "$f" 2>/dev/null | awk '/LC_BUILD_VERSION/{b=1} b&&/minos/{print $2; exit}')"
        if [[ -n "$v" ]] && [[ "$(printf '%s\n%s\n' "$MIN_OS" "$v" | sort -V | tail -1)" == "$v" ]]; then
            MIN_OS="$v"
        fi
    fi
done < <(find "${APP}/Contents/MacOS" -type f -print0)
echo "    Minimum macOS: ${MIN_OS}"

plist_set CFBundleIdentifier string "$BUNDLE_ID"
plist_set CFBundleName string "$APP_NAME"
plist_set CFBundleDisplayName string "$APP_NAME"
plist_set CFBundleShortVersionString string "$VERSION"
plist_set CFBundleVersion string "$VERSION"
plist_set LSMinimumSystemVersion string "$MIN_OS"
plist_set LSApplicationCategoryType string "public.app-category.utilities"
plist_set LSUIElement bool true
plist_set NSHighResolutionCapable bool true
plist_set NSHumanReadableCopyright string "MIT License. Imagery: NASA GIBS, NASA Visible Earth."
plist_set NSAppleEventsUsageDescription string \
    "Live Earth Wallpaper uses System Events only as a fallback to set your desktop picture."
plutil -lint "$PLIST" >/dev/null

# Nuitka puts data files (e.g. certifi/cacert.pem) next to the binaries in
# Contents/MacOS, where codesign treats them as unsigned code. Move them to
# Contents/Resources and leave a relative symlink (Apple's recommended layout).
while IFS= read -r -d '' f; do
    if ! file -b "$f" | grep -q "Mach-O"; then
        rel="${f#"${APP}/Contents/MacOS/"}"
        dest="${APP}/Contents/Resources/${rel}"
        mkdir -p "$(dirname "$dest")"
        mv "$f" "$dest"
        reldir="$(dirname "$rel")"
        if [[ "$reldir" == "." ]]; then
            up="."
        else
            up="$(sed -E 's#[^/]+#..#g' <<<"$reldir")"   # ".." per directory level
        fi
        ln -s "${up}/../Resources/${rel}" "$f"
        echo "    Moved data file to Resources: ${rel}"
    fi
done < <(find "${APP}/Contents/MacOS" -type f -print0)

# Strip extended attributes (Finder info, quarantine) that break signing
xattr -cr "$APP"

# ---------------------------------------------------------------------------
# 4. Code signing (inside-out; --deep is deprecated and unreliable)
# ---------------------------------------------------------------------------
if [[ "$SIGN_IDENTITY" == "-" ]]; then
    echo "==> Signing ad-hoc (set SIGN_IDENTITY for a trusted Developer ID build)..."
    # No hardened runtime here: its library validation requires all loaded
    # code to share a Team ID, which ad-hoc signatures don't have, so dyld
    # would refuse to load the bundled Python. (Notarization needs a
    # Developer ID anyway, where the runtime is enabled below.)
    SIGN_ARGS=(--force --sign - --timestamp=none)
else
    echo "==> Signing with: ${SIGN_IDENTITY}"
    SIGN_ARGS=(--force --sign "$SIGN_IDENTITY" --timestamp --options runtime)
fi

MAIN_EXE="${APP}/Contents/MacOS/$(plutil -extract CFBundleExecutable raw "$PLIST")"

# Every nested Mach-O (extension modules, dylibs, Python framework binary)
while IFS= read -r -d '' f; do
    if [[ "$f" != "$MAIN_EXE" ]] && file -b "$f" | grep -q "Mach-O"; then
        codesign "${SIGN_ARGS[@]}" "$f"
    fi
done < <(find "${APP}/Contents" -type f -print0)

# Then the bundle itself (signs the main executable + seals resources)
codesign "${SIGN_ARGS[@]}" --entitlements "$ENTITLEMENTS" "$APP"

echo "==> Verifying signature..."
codesign --verify --strict --deep --verbose=2 "$APP"

# ---------------------------------------------------------------------------
# 5. Notarize the app (Developer ID builds only)
# ---------------------------------------------------------------------------
notarize() {  # notarize PATH (zip or dmg)
    xcrun notarytool submit "$1" --keychain-profile "$NOTARY_PROFILE" --wait
}

CAN_NOTARIZE=false
if [[ "$SIGN_IDENTITY" != "-" && -n "$NOTARY_PROFILE" ]]; then
    CAN_NOTARIZE=true
    echo "==> Notarizing app (this can take a few minutes)..."
    ZIP="dist/${DMG_NAME}-notarize.zip"
    ditto -c -k --keepParent "$APP" "$ZIP"
    notarize "$ZIP"
    rm -f "$ZIP"
    xcrun stapler staple "$APP"
    xcrun stapler validate "$APP"
fi

echo "==> Built: ${APP} ($(du -sh "$APP" | cut -f1))"

# ---------------------------------------------------------------------------
# 6. DMG (skip for dev builds)
# ---------------------------------------------------------------------------
if [[ "${1:-}" == "--dev" ]]; then
    echo "==> Skipping DMG for dev build."
    echo "==> Done! Run with:"
    echo "    \"${MAIN_EXE}\" --once --no-wallpaper"
    exit 0
fi

DMG_PATH="dist/${DMG_NAME}-${VERSION}.dmg"
STAGING="$(mktemp -d)"
trap 'rm -rf "$STAGING"' EXIT

echo "==> Creating DMG..."
ditto "$APP" "$STAGING/${APP_NAME}.app"
ln -s /Applications "$STAGING/Applications"

# ULFO (LZFSE) is ~20-30% smaller than UDZO and supported on macOS 10.11+
hdiutil create \
    -volname "$APP_NAME" \
    -srcfolder "$STAGING" \
    -ov -format ULFO \
    "$DMG_PATH"

if [[ "$SIGN_IDENTITY" != "-" ]]; then
    codesign --force --sign "$SIGN_IDENTITY" --timestamp "$DMG_PATH"
fi
if $CAN_NOTARIZE; then
    echo "==> Notarizing DMG..."
    notarize "$DMG_PATH"
    xcrun stapler staple "$DMG_PATH"
fi

echo "==> Gatekeeper assessment:"
spctl --assess --type execute --verbose=2 "$APP" 2>&1 || \
    echo "    (expected for ad-hoc builds — set SIGN_IDENTITY and NOTARY_PROFILE for a trusted build)"

echo "==> Done!"
echo "    App: ${APP} ($(du -sh "$APP" | cut -f1))"
echo "    DMG: ${DMG_PATH} ($(du -sh "$DMG_PATH" | cut -f1))"
