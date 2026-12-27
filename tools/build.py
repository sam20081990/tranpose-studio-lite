"""Builds TranPose Studio with PyInstaller, one edition at a time.

    python tools/build.py --edition lite            # free Lite app
    python tools/build.py --edition pro             # paid Pro app (Pro source only)
    python tools/build.py --edition lite --dry-run  # print what would run

Called by BUILD.bat (Windows) and BUILD_macos.sh (macOS); you rarely need to run
it by hand. Output: dist/<Edition>/TranPose Studio <Edition>/ (Windows) or
dist/<Edition>/TranPose Studio <Edition>.app (macOS).

Lite is always built from a stripped copy of the source (tools/make_lite_public.py),
so the Lite app never contains Pro code.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

IS_WIN = sys.platform == "win32"
SEP = ";" if IS_WIN else ":"
EXE = ".exe" if IS_WIN else ""

CT2_REPO = "Systran/faster-whisper-base"        # default transcript model, both editions


def edition_title(edition: str) -> str:
    return "Pro" if edition == "pro" else "Lite"


def app_name(edition: str) -> str:
    return f"TranPose Studio {edition_title(edition)}"


def ensure_models(root: Path, edition: str, dry_run: bool) -> list[tuple[Path, str]]:
    """Downloads the default model(s) once into models/. Returns (folder, bundle path) pairs."""
    wanted = [(root / "models" / "whisper-base-ct2", CT2_REPO)]
    out = []
    for folder, repo in wanted:
        if not folder.exists() and not dry_run:
            print(f"Downloading {repo} (one time) ...")
            from huggingface_hub import snapshot_download  # build machine only
            part = folder.with_name(folder.name + ".part")     # a stopped download is never mistaken for a full one
            snapshot_download(repo, local_dir=str(part))
            part.rename(folder)
        out.append((folder, f"models/{folder.name}"))
    return out


def stage_source(edition: str, build_dir: Path, dry_run: bool) -> Path:
    """Returns the source folder to build from."""
    if edition == "lite":
        import make_lite_public
        stage = build_dir / "stage-lite"
        if not dry_run:
            make_lite_public.generate(stage, root=ROOT)
            assets_src = ROOT / "app" / "assets"
            shutil.copytree(assets_src, stage / "app" / "assets", dirs_exist_ok=True)
        return stage
    raise SystemExit("This is the Lite source: it can only build the Lite edition.")




# Build tools that don't end up inside the app.
_BUILD_ONLY = {"pip", "setuptools", "wheel", "pyinstaller-hooks-contrib", "altgraph", "pefile",
               "pywin32-ctypes", "macholib", "packaging-build", "huggingface-hub-cli"}
_LICENCE_NAMES = ("LICENSE", "LICENCE", "COPYING", "NOTICE", "AUTHORS")


def collect_licences(dest: Path) -> list[str]:
    """Copies the licence files of every Python package in this build environment
    (and Python's and Tcl/Tk's own) into dest/<package>/. Returns the package names.
    The app ships them in docs/LICENSES so every third-party licence travels with it."""
    from importlib import metadata
    dest.mkdir(parents=True, exist_ok=True)
    done = []
    for dist in metadata.distributions():
        name = (dist.metadata["Name"] or "").strip()
        if not name or name.lower() in _BUILD_ONLY:
            continue
        if name in done:
            continue
        files = []
        for f in dist.files or []:
            path = str(f).replace("\\", "/")
            named = any(Path(path).name.upper().startswith(n) for n in _LICENCE_NAMES)
            if (named and ".dist-info/" in path) or "/licenses/" in path:
                files.append(f)
        copied = False
        for f in files:
            src = Path(dist.locate_file(f))
            if src.is_file():
                out = dest / name / Path(str(f)).name
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, out)
                copied = True
        if not copied and dist.metadata.get("License"):
            out = dest / name / "LICENSE-from-metadata.txt"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(dist.metadata["License"], encoding="utf-8")
            copied = True
        if copied:
            done.append(name)
    base = Path(sys.base_prefix)
    for src, out in ((base / "LICENSE.txt", "Python/LICENSE.txt"), (base / "LICENSE", "Python/LICENSE.txt"),
                     (base / "tcl" / "tcl8.6" / "license.terms", "Tcl-Tk/license.terms")):
        if src.is_file():
            (dest / out).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest / out)
    return sorted(done, key=str.lower)


def pyinstaller_args(edition: str, src: Path, models: list[tuple[Path, str]], icon: Path,
                     dist: Path, work: Path, extra_data: list[tuple[Path, str]]) -> list[str]:
    name = app_name(edition)
    a = [sys.executable, "-m", "PyInstaller", "--windowed", "--noconfirm", "--clean",
         "--name", name, "--icon", str(icon),
         "--distpath", str(dist), "--workpath", str(work), "--specpath", str(work),
         "--paths", str(src / "app")]
    for tool in ("ffmpeg", "ffprobe"):
        a += ["--add-binary", f"{ROOT / 'bin' / (tool + EXE)}{SEP}bin"]
    for folder, dest in models:
        a += ["--add-data", f"{folder}{SEP}{dest}"]
    a += ["--add-data", f"{src / 'app' / 'assets'}{SEP}app/assets"]
    for path, dest in extra_data:
        a += ["--add-data", f"{path}{SEP}{dest}"]
    a += ["--collect-all", "faster_whisper", "--collect-all", "ctranslate2", "--collect-all", "tokenizers",
          "--collect-data", "tkinterdnd2", "--hidden-import", "tkinterdnd2"]
    if edition == "lite":
        for mod in ("openvino", "openvino_genai", "openvino_tokenizers", "torch"):
            a += ["--exclude-module", mod]
    a += [str(src / "app" / "main.py")]
    return a


def build(edition: str, dry_run: bool = False, lifetime_id: str = "", subscription_id: str = "") -> int:
    build_dir = ROOT / "build"
    dist = ROOT / "dist" / edition_title(edition)
    work = build_dir / f"work-{edition}"
    for tool in ("ffmpeg", "ffprobe"):
        if not (ROOT / "bin" / (tool + EXE)).exists() and not dry_run:
            print(f"bin/{tool}{EXE} is missing. BUILD.bat / BUILD_macos.sh put it there first.")
            return 1
    src = stage_source(edition, build_dir, dry_run)
    models = ensure_models(ROOT, edition, dry_run)
    icon_ext = ".ico" if IS_WIN else ".icns"
    icon = src / "app" / "assets" / f"icon_{edition}{icon_ext}"
    if not icon.exists() and not dry_run:
        icon = src / "app" / "assets" / f"icon{icon_ext}"
    extra = []
    docs = ROOT / "docs"
    manual = docs / f"TranPose_Studio_{edition_title(edition)}_Manual.pdf"
    for f in (manual, docs / "THIRD_PARTY_NOTICES.md", docs / "LICENSES"):
        if f.exists():
            extra.append((f, "docs" if f.is_file() else "docs/LICENSES"))
    if not dry_run:
        lic_dir = build_dir / f"licenses-{edition}"
        shutil.rmtree(lic_dir, ignore_errors=True)
        names = collect_licences(lic_dir)
        print(f"Bundling the licences of {len(names)} Python packages.")
        extra.append((lic_dir, "docs/LICENSES/python-packages"))
    cleanup: list[Path] = []
    args = pyinstaller_args(edition, src, models, icon, dist, work, extra)
    print("Running:", " ".join(f'"{x}"' if " " in x else x for x in args))
    if dry_run:
        return 0
    try:
        work.mkdir(parents=True, exist_ok=True)
        rc = subprocess.call(args, cwd=str(src))
    finally:
        for f in cleanup:
            try:
                f.unlink()
            except OSError:
                pass
    if rc == 0:
        print(f"Built {app_name(edition)} into {dist}")
    return rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build TranPose Studio Lite or Pro.")
    ap.add_argument("--edition", choices=["lite", "pro"], required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--lifetime-id", default=os.environ.get("TRANPOSE_LIFETIME_ID", ""))
    ap.add_argument("--subscription-id", default=os.environ.get("TRANPOSE_SUBSCRIPTION_ID", ""))
    a = ap.parse_args(argv)
    return build(a.edition, a.dry_run, a.lifetime_id.strip(), a.subscription_id.strip())


if __name__ == "__main__":
    sys.exit(main())
