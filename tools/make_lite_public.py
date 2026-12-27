"""Make the free, public TranPose Studio Lite source from the Pro source.

    python tools/make_lite_public.py [--out ../lite-public]

What it does:
  * copies only the files Lite needs (Pro-only files such as the licence code,
    the activation window and store.json are left out);
  * deletes every block between ">>> PRO-ONLY" and "<<< PRO-ONLY" marker lines;
  * turns "LITE-ONLY: <code>" comment lines into real code (same indentation);
  * checks that no Pro-only word survived and that every .py file compiles.

The Lite installer is built from this stripped copy (tools/build.py does it),
so the Lite app people download never contains the Pro code at all.
"""
from __future__ import annotations

import argparse
import py_compile
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Files and folders that go into Lite (relative to ROOT).
INCLUDE = [
    "app/converter.py", "app/edition.py", "app/main.py", "app/paths.py", "app/selftest.py", "app/settings.py",
    "app/splash.py", "app/theme.py", "app/transcriber.py", "app/winglass.py",
    "app/assets",
    "tools/build.py", "tools/build_deps.py", "tools/make_lite_public.py",
    "tests/test_edition.py", "tests/test_converter.py", "tests/test_winglass.py", "tests/test_strip.py",
    "tests/test_build_deps.py",
    "tests/conftest.py",
    "BUILD.bat", "BUILD_macos.sh", "installer.iss", "requirements.txt",
    "bin/PUT_FFMPEG_HERE.txt",
    "docs/THIRD_PARTY_NOTICES.md", "docs/LICENSES", "docs/TranPose_Studio_Lite_Manual.pdf", "docs/images",
]
# Pro-only files that must never be in Lite.
NEVER = ["app/licensing.py", "app/activation_dialog.py", "app/store.json", "app/_build_edition.py",
         "tests/test_licensing.py"]
# Words that mean Pro code leaked through.
FORBIDDEN = ["PRO-ONLY", "licensing", "ActivationDialog", "TRANPOSE_DEV_UNLOCK", "api.gumroad.com",
             "openvino_genai", "WhisperPipeline", "_build_edition"]
# Words allowed in one file on purpose (the Lite build leaves these modules out by name).
EXEMPT = {"tools/build.py": {"openvino_genai"}}
TEXT_SUFFIXES = {".py", ".bat", ".sh", ".iss", ".txt", ".md", ".cfg", ".toml", ".json"}

_START = re.compile(r">>>\s*PRO-ONLY")
_END = re.compile(r"<<<\s*PRO-ONLY")
_LITE = re.compile(r"^(\s*)(?:#|REM|rem|;|::)\s*LITE-ONLY:\s?(.*)$")


class StripError(Exception):
    pass


def strip_text(text: str, name: str = "<text>") -> str:
    out, depth = [], 0
    for n, line in enumerate(text.splitlines(keepends=True), 1):
        if _START.search(line):
            if depth:
                raise StripError(f"{name}:{n}: PRO-ONLY blocks can't be nested")
            depth = 1
            continue
        if _END.search(line):
            if not depth:
                raise StripError(f"{name}:{n}: '<<< PRO-ONLY' without a start marker")
            depth = 0
            continue
        if depth:
            continue
        m = _LITE.match(line.rstrip("\r\n"))
        if m:
            eol = line[len(line.rstrip("\r\n")):]
            line = m.group(1) + m.group(2) + eol
        out.append(line)
    if depth:
        raise StripError(f"{name}: a PRO-ONLY block is never closed")
    return "".join(out)


def _iter_files(root: Path):
    for rel in INCLUDE:
        src = root / rel
        if src.is_dir():
            for f in sorted(src.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    yield f.relative_to(root)
        elif src.is_file():
            yield Path(rel)


def generate(out: Path, root: Path = ROOT, extra: dict | None = None) -> list[Path]:
    """Writes the Lite source into `out` (emptied first). Returns the files written."""
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    written = []
    for rel in _iter_files(root):
        if rel.as_posix() in NEVER:
            continue
        src, dst = root / rel, out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix.lower() in TEXT_SUFFIXES:
            text = src.read_bytes().decode("utf-8")      # keeps CRLF line ends (BUILD.bat needs them)
            if rel.as_posix() != "tools/make_lite_public.py":   # the tool itself keeps its marker regexes
                text = strip_text(text, rel.as_posix())
            dst.write_text(text, encoding="utf-8", newline="")
        else:
            shutil.copy2(src, dst)
        written.append(rel)
    for rel, text in (extra or {}).items():
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8")
        written.append(Path(rel))
    verify(out)
    return written


def verify(out: Path) -> None:
    problems = []
    for rel in NEVER:
        if (out / rel).exists():
            problems.append(f"Pro-only file present: {rel}")
    for f in out.rglob("*"):
        if not f.is_file() or f.suffix.lower() not in TEXT_SUFFIXES:
            continue
        rel = f.relative_to(out).as_posix()
        text = f.read_text(encoding="utf-8", errors="replace")
        if rel not in ("tools/make_lite_public.py", "tests/test_strip.py") and not rel.startswith("docs/LICENSES/"):
            # the tool and its test name the markers on purpose; licence texts use everyday words
            for word in FORBIDDEN:
                if word in text and word not in EXEMPT.get(rel, ()):
                    problems.append(f"{rel}: contains '{word}'")
        if f.suffix == ".py":
            try:
                py_compile.compile(str(f), doraise=True, cfile=str(Path("/tmp") / "litecheck.pyc")
                                   if sys.platform != "win32" else None)
            except py_compile.PyCompileError as e:
                problems.append(f"{rel}: does not compile: {e.msg}")
    edition_py = out / "app" / "edition.py"
    if edition_py.exists() and "EDITION = LITE" not in edition_py.read_text(encoding="utf-8"):
        problems.append("app/edition.py: Lite edition is not fixed")
    if problems:
        raise StripError("Lite source check failed:\n  " + "\n  ".join(problems))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT.parent / "lite-public" ))
    args = ap.parse_args(argv)
    public = ROOT / "public"            # README, LICENSE and .gitignore for the public repository
    extra = {f.name: f.read_text(encoding="utf-8") for f in sorted(public.iterdir()) if f.is_file()} \
        if public.is_dir() else {}
    files = generate(Path(args.out), extra=extra)
    print(f"Wrote {len(files)} files to {args.out} and checked them: no Pro code, everything compiles.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
