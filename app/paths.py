"""
paths.py
--------
Resolves paths to bundled resources (ffmpeg.exe, ffprobe.exe, the
default Whisper model) so the app works identically:

  - in dev mode (running `python app/main.py` from source), and
  - as a frozen, single-file PyInstaller .exe, where bundled files
    are unpacked at runtime into a temp folder (`sys._MEIPASS`).

This is what lets the built .exe be truly standalone: no PATH lookup,
no "please install ffmpeg" — everything the app needs travels inside
the .exe itself.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _base_dir() -> Path:
    """Directory that bundled resources are unpacked/located relative to."""
    if getattr(sys, "frozen", False):
        # Running as a PyInstaller onefile exe: bundled data lives here.
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    # Running from source: app/ is one level below the project root.
    return Path(__file__).resolve().parent.parent


def _exe_name(name: str) -> str:
    return f"{name}.exe" if sys.platform == "win32" else name


def find_ffmpeg() -> str:
    """Returns a usable path to ffmpeg — bundled copy if present,
    otherwise falls back to PATH (dev-mode convenience)."""
    bundled = _base_dir() / "bin" / _exe_name("ffmpeg")
    if bundled.exists():
        return str(bundled)
    return "ffmpeg"


def find_ffprobe() -> str:
    bundled = _base_dir() / "bin" / _exe_name("ffprobe")
    if bundled.exists():
        return str(bundled)
    return "ffprobe"


def bundled_model_dir(model_size: str) -> Path | None:
    """Returns the path to a bundled CTranslate2 Whisper model directory
    for `model_size`, if one was baked into the build. Returns None if
    not bundled (the app will then download it from Hugging Face on
    first use, same as any other faster-whisper install)."""
    candidate = _base_dir() / "models" / f"whisper-{model_size}-ct2"
    return candidate if candidate.exists() else None


def find_icon_png() -> Path | None:
    """Returns the app's custom logo (PNG) for use as the in-window/
    taskbar icon via Tk's `iconphoto`. Works both in dev mode (reading
    straight from app/assets) and in a frozen build (bundled via
    PyInstaller --add-data, see BUILD.bat)."""
    candidate = _base_dir() / "app" / "assets" / "icon.png"
    if candidate.exists():
        return candidate
    # Frozen onedir/onefile layouts sometimes flatten to base_dir/assets.
    alt = _base_dir() / "assets" / "icon.png"
    return alt if alt.exists() else None


def find_icon_ico() -> Path | None:
    """Returns the app's .ico (used by installer.iss / the built .exe
    itself on Windows). Not needed at runtime by the Tk app, but kept
    alongside the PNG resolver for symmetry and for tools that want it."""
    candidate = _base_dir() / "app" / "assets" / "icon.ico"
    if candidate.exists():
        return candidate
    alt = _base_dir() / "assets" / "icon.ico"
    return alt if alt.exists() else None


def find_icon_icns() -> Path | None:
    """Returns the app's .icns (the macOS equivalent of .ico — used by
    BUILD_macos.sh's `pyinstaller --icon` and by the .app bundle itself).
    Not needed at runtime by the Tk app, same as find_icon_ico() above."""
    candidate = _base_dir() / "app" / "assets" / "icon.icns"
    if candidate.exists():
        return candidate
    alt = _base_dir() / "assets" / "icon.icns"
    return alt if alt.exists() else None


def bundled_ov_model_dir(model_size: str) -> Path | None:
    """OpenVINO Whisper model baked into a Pro build (used for NPU and
    Intel GPU). None when it wasn't bundled; transcriber.py then downloads
    it from Hugging Face once."""
    candidate = _base_dir() / "models" / f"whisper-{model_size}-ov"
    return candidate if candidate.exists() else None


def user_data_dir(app_name: str = "TranPose Studio") -> Path:
    """Per-user folder for settings and the Pro licence file:
    %APPDATA%\\TranPose Studio on Windows, ~/Library/Application Support/
    TranPose Studio on macOS, ~/.local/share/TranPose Studio elsewhere."""
    import os
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return root / app_name


def find_manual_pdf(edition: str) -> Path | None:
    """The user manual that ships with the app (Help > User manual)."""
    name = f"TranPose_Studio_{'Pro' if edition == 'pro' else 'Lite'}_Manual.pdf"
    for candidate in (_base_dir() / "docs" / name, _base_dir().parent / "docs" / name):
        if candidate.exists():
            return candidate
    return None


def find_icon_png_for(edition: str) -> Path | None:
    """Edition icon (with LITE/PRO badge) if bundled, else the plain icon."""
    for base in (_base_dir() / "app" / "assets", _base_dir() / "assets"):
        candidate = base / f"icon_{edition}.png"
        if candidate.exists():
            return candidate
    return find_icon_png()


def find_store_json() -> Path | None:
    """store.json with the Gumroad product IDs (Pro builds; written by tools/build.py)."""
    for candidate in (_base_dir() / "app" / "store.json", _base_dir() / "store.json"):
        if candidate.exists():
            return candidate
    return None
