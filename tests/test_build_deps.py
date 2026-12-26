"""tools/build_deps.py: the ffmpeg check and which Inno Setup gets used."""
from pathlib import Path

import pytest

import build_deps as bd

LISTING = """Encoders:
 V..... = Video
 ------
 V....D libx264              libx264 H.264 / AVC (codec h264)
 A....D aac                  AAC (Advanced Audio Coding)
 A....D flac                 FLAC (Free Lossless Audio Codec)
 A....D pcm_s16le            PCM signed 16-bit little-endian
"""


def test_missing_encoders():
    assert bd.missing_encoders(LISTING) == []
    assert bd.missing_encoders(LISTING.replace("libx264 ", "libx264rgb ", 1)) == ["libx264"]
    assert bd.missing_encoders("") == list(bd.REQUIRED_ENCODERS)


def test_required_encoders_cover_the_converter():
    code = (bd.ROOT / "app" / "converter.py").read_text(encoding="utf-8")
    import re
    used = set(re.findall(r'"-c:[av]", "(\w+)"', code)) - {"copy"}
    assert used and used <= set(bd.REQUIRED_ENCODERS)


def inno(folder: Path) -> Path:
    folder.mkdir(parents=True)
    (folder / "ISCC.exe").touch()
    return folder


def test_installed_copy_in_any_folder_newest_first(tmp_path):
    v6, v7 = inno(tmp_path / "D" / "tools" / "is6"), inno(tmp_path / "E" / "anything")
    found = bd.pick_iscc([((6, 4), v6), ((7, 1), v7)], [], tmp_path / "local")
    assert found == v7 / "ISCC.exe"


def test_uninstalled_leftover_and_too_old_are_skipped(tmp_path):
    old = inno(tmp_path / "Inno Setup 6")
    installs = [((7, 0), tmp_path / "gone"), ((6, 2), old)]
    assert bd.pick_iscc(installs, [tmp_path], tmp_path / "local") is None
    local = inno(tmp_path / "local")
    assert bd.pick_iscc(installs, [tmp_path], local) == local / "ISCC.exe"


def test_loose_folder_without_a_registry_entry(tmp_path):
    inno(tmp_path / "Inno Setup 5")
    six, seven = inno(tmp_path / "Inno Setup 6"), inno(tmp_path / "Inno Setup 7")
    assert bd.pick_iscc([], [tmp_path / "missing", tmp_path], tmp_path / "local") == seven / "ISCC.exe"
    (seven / "ISCC.exe").unlink()
    assert bd.pick_iscc([], [tmp_path], tmp_path / "local") == six / "ISCC.exe"


@pytest.mark.parametrize("text,want", [("6.7.1", (6, 7)), ("7.1", (7, 1)), ("", None), ("x", None)])
def test_parse_version(text, want):
    assert bd.parse_version(text) == want
