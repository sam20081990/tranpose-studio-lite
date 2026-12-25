#!/usr/bin/env bash
# =============================================================================
#  BUILD_macos.sh
#  Builds the standalone macOS apps and packages each into a .dmg:
#    dist/Lite/TranPose Studio Lite.app  ->  TranPose Studio Lite.dmg   (free)
#
#  ffmpeg + the default Whisper model are bundled inside the app, so once
#  it's built, the app needs NOTHING else installed to run: no Python, no
#  ffmpeg, no pip packages, no internet (beyond the one-time build itself).
#
#  Run this ONCE, on a Mac, with an internet connection. The build machine
#  needs Python 3.10+ and Xcode Command Line Tools (for codesign/hdiutil,
#  which ship with macOS already) — the finished .app/.dmg need neither.
#
#  IMPORTANT — architecture: this produces a build native to whatever Mac
#  you run it on. Built on Apple Silicon (M1/M2/M3/M4) -> arm64-only.
#  Built on an Intel Mac -> x86_64-only. It will NOT run on the other
#  architecture. A true universal2 (both-in-one) build is possible with
#  PyInstaller but needs a more involved multi-arch process (building on
#  both architectures and combining with `lipo`) that this script doesn't
#  attempt — build on whichever architecture your users actually have, or
#  build twice (once per Mac type) if you need to support both.
# =============================================================================
set -euo pipefail
cd "$(dirname "$0")"

EDITIONS=(lite)
ARCH="$(uname -m)"   # arm64 or x86_64 — reported directly in the summary at the end

echo "=== [1/6] Checking prerequisites ==="
if ! command -v python3 &>/dev/null; then
    echo
    echo "python3 was not found on PATH."
    echo "Install it from https://www.python.org/downloads/macos/ (or via Homebrew:"
    echo "  brew install python@3.12"
    echo "), then re-run this script."
    echo
    exit 1
fi
echo "Using $(python3 --version) ($ARCH)"

echo "=== [2/6] Creating an isolated build environment ==="
python3 -m venv .buildenv
source .buildenv/bin/activate
python3 -m pip install --upgrade pip >/dev/null

echo "=== [3/6] Installing build dependencies (one-time, build machine only) ==="
pip install pyinstaller faster-whisper tkinterdnd2 huggingface_hub

echo "=== [4/6] Preparing ffmpeg ==="
mkdir -p bin
# Already have ffmpeg + ffprobe sitting in bin/? Use those and skip
# acquiring new ones — the drop-in spot: put your own ffmpeg/ffprobe
# binaries (no .exe extension on macOS) in the "bin" folder next to this
# script before running it, and this step becomes a no-op.
if [[ -x "bin/ffmpeg" && -x "bin/ffprobe" ]]; then
    echo "Found existing bin/ffmpeg and bin/ffprobe — using those, skipping acquisition."
else
    echo "No ffmpeg found in bin/ — acquiring one via Homebrew..."
    if ! command -v brew &>/dev/null; then
        echo
        echo "Homebrew isn't installed, and that's the easiest way to get a"
        echo "correctly-built ffmpeg for this Mac. Either:"
        echo "  (a) install Homebrew (https://brew.sh) and re-run this script, or"
        echo "  (b) place your own ffmpeg + ffprobe binaries directly into the"
        echo "      \"bin\" folder next to this script, then re-run."
        echo
        exit 1
    fi
    if ! brew list ffmpeg &>/dev/null; then
        brew install ffmpeg
    fi
    FFMPEG_BIN="$(brew --prefix ffmpeg)/bin"
    cp "$FFMPEG_BIN/ffmpeg" bin/ffmpeg
    cp "$FFMPEG_BIN/ffprobe" bin/ffprobe
    chmod +x bin/ffmpeg bin/ffprobe
    echo "Copied ffmpeg/ffprobe from Homebrew into bin/."
fi

# Homebrew's ffmpeg is linked to other Homebrew libraries, so a copy of it
# only runs on Macs that have the same Homebrew packages installed. Warn
# before building something that would fail on a customer's Mac.
if command -v otool &>/dev/null; then
    if otool -L bin/ffmpeg bin/ffprobe | grep -Eq '/opt/homebrew|/usr/local/(Cellar|opt)'; then
        echo
        echo "WARNING: bin/ffmpeg depends on Homebrew libraries, so the app would"
        echo "         only convert files on Macs that also have Homebrew's ffmpeg."
        echo "         For apps you give to others, put a self-contained (static)"
        echo "         ffmpeg and ffprobe for $ARCH in bin/ and run this again."
        echo
    fi
fi

mkdir -p docs/LICENSES
if [[ ! -f docs/LICENSES/FFmpeg-LICENSE.txt ]]; then
    echo "NOTE: copy your ffmpeg build's licence to docs/LICENSES/FFmpeg-LICENSE.txt before selling."
fi

echo "=== [5/6] Building the apps (downloads the \"base\" model once, ~140MB) ==="
for ED in "${EDITIONS[@]}"; do
    python3 tools/build.py --edition "$ED"
done

echo "=== [6/6] Signing (ad hoc) and packaging the .dmg files ==="
BUILT=()
for ED in "${EDITIONS[@]}"; do
    TITLE="$( [[ "$ED" == pro ]] && echo Pro || echo Lite )"
    APP_NAME="TranPose Studio $TITLE"
    APP="dist/$TITLE/$APP_NAME.app"
    if [[ ! -d "$APP" ]]; then
        echo
        echo "Build did not produce $APP — scroll up for the PyInstaller error."
        echo
        exit 1
    fi
    # Ad-hoc self-sign so macOS doesn't flag the raw .app as "damaged" the
    # instant it's built. This is NOT the same as a real Developer ID
    # signature — see the notarization note below.
    codesign --force --deep --sign - "$APP" 2>/dev/null || true

    echo "--- Packaging $APP_NAME.dmg ---"
    rm -rf dist/dmg_staging
    mkdir -p dist/dmg_staging
    cp -R "$APP" "dist/dmg_staging/"
    ln -s /Applications "dist/dmg_staging/Applications"
    rm -f "$APP_NAME.dmg"
    hdiutil create -volname "$APP_NAME" -srcfolder dist/dmg_staging -ov -format UDZO "$APP_NAME.dmg"
    rm -rf dist/dmg_staging
    if [[ -f "$APP_NAME.dmg" ]]; then BUILT+=("$APP_NAME.dmg"); fi
done

echo
if [[ ${#BUILT[@]} -eq ${#EDITIONS[@]} ]]; then
    echo "================================================================"
    echo "  SUCCESS  (built for: $ARCH)"
    echo "  Packaged for distribution as:"
    for f in "${BUILT[@]}"; do echo "    $f"; done
    echo
    echo "  Send a .dmg to anyone on the SAME architecture Mac ($ARCH)."
    echo "  Opening it shows the app next to an Applications shortcut —"
    echo "  drag one onto the other to install."
    echo
    echo "  IMPORTANT — first launch on another person's Mac:"
    echo "  This build is only ad-hoc signed, not notarized by Apple (that"
    echo "  requires a paid \$99/year Apple Developer account). Without"
    echo "  notarization, Gatekeeper will refuse to open it with a plain"
    echo "  double-click the first time, showing \"cannot be opened because"
    echo "  the developer cannot be verified\" (or \"is damaged\" on newer"
    echo "  macOS, which is a misleading way of saying the same thing)."
    echo "  The one-time workaround: right-click (or Control-click) the app"
    echo "  -> Open -> Open, instead of double-clicking. After that first"
    echo "  approval, it opens normally from then on."
    echo "================================================================"
else
    echo "Packaging did not produce every .dmg — scroll up for the hdiutil error."
fi
