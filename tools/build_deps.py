"""Gets the two outside tools the Windows build needs. BUILD.bat calls this.

    python tools/build_deps.py ffmpeg    # puts ffmpeg.exe + ffprobe.exe into bin/
    python tools/build_deps.py inno      # finds Inno Setup, or gets a private copy
    python tools/build_deps.py installer Lite    # compiles installer.iss with it

ffmpeg: your own copies in bin/ are used if both are there. Inno Setup: an installed
copy is used wherever it is (any drive, all users or just you). Whatever is missing is
downloaded once, as a fixed version checked against its SHA-256. Inno Setup is then
unpacked into tools/inno-setup/, which needs no admin rights and doesn't change the PC.

Uses only Python's standard library, so it runs before anything is installed.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# When changing a version, update its SHA-256 too.
# The "essentials" build has everything app/converter.py encodes with (REQUIRED_ENCODERS).
FFMPEG_NAME = "ffmpeg-9.1-essentials_build"
FFMPEG_URL = f"https://github.com/GyanD/codexffmpeg/releases/download/9.1/{FFMPEG_NAME}.zip"
FFMPEG_SHA256 = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"
REQUIRED_ENCODERS = ("libx264", "aac", "flac", "pcm_s16le")

INNO_URL = "https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe"
INNO_SHA256 = "8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0"
INNO_MIN = (6, 3)                                # installer.iss uses "x64compatible", new in 6.3
INNO_LOCAL = ROOT / "tools" / "inno-setup"


class DepError(Exception):
    pass


def say(text: str) -> None:
    print(text, flush=True)          # flush: keeps the order right around curl's and ISCC's output


def download(url: str, sha256: str, dest: Path) -> None:
    # Windows' own curl first: it uses Windows' certificates and proxy settings.
    curl = shutil.which("curl")
    ok = bool(curl) and subprocess.run([curl, "-fL", "--retry", "2", "-o", str(dest), url]).returncode == 0
    if not ok:
        try:
            with urllib.request.urlopen(url, timeout=60) as r, open(dest, "wb") as f:
                shutil.copyfileobj(r, f)
        except OSError as e:
            raise DepError(f"Could not download {url}\n({e})\nCheck your internet connection, then run this again.")
    with open(dest, "rb") as f:
        actual = hashlib.file_digest(f, "sha256").hexdigest() if hasattr(hashlib, "file_digest") \
            else hashlib.sha256(f.read()).hexdigest()
    if actual != sha256:
        raise DepError(f"The file downloaded from {url} is not the expected one (SHA-256 {actual}).\n"
                       "Run this again.")


# ---- ffmpeg ----

def missing_encoders(listing: str) -> list[str]:
    """Which REQUIRED_ENCODERS are not in the output of `ffmpeg -encoders`."""
    have = set(re.findall(r"^\s*[VAS][A-Z.]{5}\s+(\S+)", listing, re.M))
    return [e for e in REQUIRED_ENCODERS if e not in have]


def ensure_ffmpeg(root: Path = ROOT) -> None:
    bin_dir = root / "bin"
    exes = [bin_dir / "ffmpeg.exe", bin_dir / "ffprobe.exe"]
    if all(e.is_file() for e in exes):
        say("Using the ffmpeg.exe and ffprobe.exe already in bin\\.")
    else:
        say("Downloading ffmpeg (one time, about 115 MB) ...")
        bin_dir.mkdir(exist_ok=True)
        licence = root / "docs" / "LICENSES" / "FFmpeg-LICENSE.txt"
        licence.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="tranpose-build-") as tmp:
            zip_path = Path(tmp) / "ffmpeg.zip"
            download(FFMPEG_URL, FFMPEG_SHA256, zip_path)
            with zipfile.ZipFile(zip_path) as z:
                for member, dest in (("LICENSE", licence), ("bin/ffmpeg.exe", exes[0]), ("bin/ffprobe.exe", exes[1])):
                    part = dest.with_name(dest.name + ".part")
                    with z.open(f"{FFMPEG_NAME}/{member}") as src, open(part, "wb") as out:
                        shutil.copyfileobj(src, out)
                    os.replace(part, dest)       # so a stopped run never leaves half a file
    try:
        run = subprocess.run([str(exes[0]), "-hide_banner", "-encoders"], capture_output=True, text=True,
                             errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise DepError(f"bin\\ffmpeg.exe does not run on this PC ({e}).\n"
                       "Delete bin\\ffmpeg.exe and run this again to download a working one.")
    missing = missing_encoders(run.stdout)
    if missing:
        raise DepError(f"bin\\ffmpeg.exe can't encode {', '.join(missing)}, which TranPose Studio needs.\n"
                       "Delete bin\\ffmpeg.exe and run this again to download one that can.")
    if not (root / "docs" / "LICENSES" / "FFmpeg-LICENSE.txt").is_file():
        say("NOTE: you supplied your own ffmpeg. Copy its licence to docs\\LICENSES\\FFmpeg-LICENSE.txt "
            "before you publish or sell the installers.")


# ---- Inno Setup ----

def parse_version(text: str) -> tuple[int, int] | None:
    m = re.match(r"(\d+)\.(\d+)", text or "")
    return (int(m[1]), int(m[2])) if m else None


def registry_installs() -> list[tuple[tuple[int, int], Path]]:
    """(version, folder) of each installed Inno Setup. Windows records the folder on
    whichever drive was chosen, for installs for all users (64 or 32-bit) or just one."""
    import winreg
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    found = []
    for hive, view in ((winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
                       (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
                       (winreg.HKEY_CURRENT_USER, 0)):
        try:
            parent = winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with parent:
            for i in range(winreg.QueryInfoKey(parent)[0]):
                try:
                    name = winreg.EnumKey(parent, i)
                    if not re.match(r"Inno Setup .*_is1$", name):
                        continue
                    with winreg.OpenKey(parent, name) as k:
                        version = parse_version(winreg.QueryValueEx(k, "DisplayVersion")[0])
                        folder = winreg.QueryValueEx(k, "InstallLocation")[0]
                except OSError:
                    continue
                if version and folder:
                    found.append((version, Path(folder)))
    return found


def usual_parents() -> list[Path]:
    """Where a copy that Windows has no record of (moved by hand, portable) tends to be."""
    parents = []
    if os.environ.get("LOCALAPPDATA"):
        parents.append(Path(os.environ["LOCALAPPDATA"]) / "Programs")
    import ctypes
    kernel32 = ctypes.windll.kernel32
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        drive = f"{letter}:\\"
        if kernel32.GetDriveTypeW(drive) == 3:   # DRIVE_FIXED: skip empty, network and USB drives
            parents += [Path(drive), Path(drive) / "Program Files", Path(drive) / "Program Files (x86)"]
    return parents


def pick_iscc(installs: list[tuple[tuple[int, int], Path]], parents: list[Path], local: Path) -> Path | None:
    """The newest usable ISCC.exe: installed ones first, then loose folders, then our own copy."""
    too_old = {folder for version, folder in installs if version < INNO_MIN}
    folders = [folder for version, folder in sorted(installs, key=lambda x: x[0], reverse=True)
               if version >= INNO_MIN]
    loose = []
    for parent in parents:
        try:
            for d in parent.iterdir():
                m = re.match(r"Inno Setup (\d+)", d.name, re.I)
                if m and int(m[1]) >= INNO_MIN[0] and d not in too_old:
                    loose.append((int(m[1]), d))
        except OSError:
            continue
    folders += [d for _, d in sorted(loose, key=lambda x: x[0], reverse=True)]
    for folder in folders + [local]:
        iscc = folder / "ISCC.exe"
        if iscc.is_file():
            return iscc
    return None


def find_iscc() -> Path | None:
    return pick_iscc(registry_installs(), usual_parents(), INNO_LOCAL)


def ensure_inno() -> Path:
    iscc = find_iscc()
    if iscc is None:
        say("Inno Setup 6.3 or later is not installed. Downloading a private copy (one time, about 14 MB) ...")
        with tempfile.TemporaryDirectory(prefix="tranpose-build-") as tmp:
            setup = Path(tmp) / "innosetup.exe"
            download(INNO_URL, INNO_SHA256, setup)
            # Portable mode only unpacks files: no admin rights, no Start menu or uninstall entries.
            rc = subprocess.run([str(setup), "/PORTABLE=1", "/CURRENTUSER", "/VERYSILENT", "/SUPPRESSMSGBOXES",
                                 "/NORESTART", f"/DIR={INNO_LOCAL}"]).returncode
        iscc = find_iscc()
        if iscc is None:
            raise DepError(f"Inno Setup could not be unpacked (exit code {rc}).\n"
                           "Install it from https://jrsoftware.org/isdl.php, then run this again.")
    say(f"Using Inno Setup at {iscc}")
    return iscc


def compile_installer(edition: str) -> None:
    rc = subprocess.run([str(ensure_inno()), f"/DEdition={edition}", str(ROOT / "installer.iss")]).returncode
    if rc != 0:
        raise DepError(f"Inno Setup could not make the {edition} installer (exit code {rc}). Its error is above.")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv not in (["ffmpeg"], ["inno"], ["installer", "Lite"], ["installer", "Pro"]):
        print(__doc__)
        return 2
    if sys.platform != "win32":
        say("This is for the Windows build. On a Mac, run BUILD_macos.sh.")
        return 1
    try:
        if argv == ["ffmpeg"]:
            ensure_ffmpeg()
        elif argv == ["inno"]:
            ensure_inno()
        else:
            compile_installer(argv[1])
    except (DepError, OSError) as e:
        say(f"\n{e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
