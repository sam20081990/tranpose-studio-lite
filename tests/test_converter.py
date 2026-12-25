"""The converter must build exactly the ffmpeg commands TranPose Studio 1.0 built,
and still produce working files. The 1.0 source is in ../../source (kept untouched)."""
import importlib.util
import itertools
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import converter
import edition

ORIGINAL = Path(__file__).resolve().parents[2] / "source" / "app" / "converter.py"
HAVE_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def load_original():
    import sys
    name = "tranpose_original_converter"
    spec = importlib.util.spec_from_file_location(name, ORIGINAL)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


INFOS = [
    converter.ProbeInfo(3.0, "vp8", "opus", 48000, 2, 320, 240, 25.0),
    converter.ProbeInfo(None, "vp9", "vorbis", None, None, None, None, None),   # broken file: no duration
    converter.ProbeInfo(2.0, "h264", "aac", 44100, 1, 640, 360, 30.0),
]
OUTPUTS = ["out.mp4", "out.m4a", "out.flac", "out.mka"]


@pytest.mark.skipif(not ORIGINAL.exists(), reason="original 1.0 source not present")
@pytest.mark.parametrize("info,out,mode,video,audio,reencode", [
    c for c in itertools.product(INFOS, OUTPUTS, ["aac_hq", "flac", "copy"],
                                 [True, False], [True, False], [True, False])
    if c[3] or c[4]
])
def test_same_command_as_original(monkeypatch, info, out, mode, video, audio, reencode):
    pro_source = (Path(converter.__file__).parent / "activation_dialog.py").exists()
    if not pro_source and (mode not in edition.audio_modes(edition.LITE) or not (video and audio)):
        pytest.skip("Pro-only output: its code isn't in the Lite source")
    orig = load_original()
    captured = {}

    def fake_run(cmd, duration, on_progress, cancel_event, proc_handle):
        captured["cmd"], captured["duration"] = cmd, duration
        Path(cmd[-1]).write_bytes(b"x")

    monkeypatch.setattr(orig, "probe", lambda p: info)
    monkeypatch.setattr(orig, "_run_with_progress", fake_run)
    monkeypatch.setattr(converter, "probe", lambda p: info)
    monkeypatch.setattr(converter, "_run_with_progress", fake_run)
    monkeypatch.setattr(edition, "EDITION", edition.PRO)
    monkeypatch.setattr(orig, "FFMPEG", converter.FFMPEG)

    def run(mod, tmp):
        captured.clear()
        mod.repair_and_convert("in.webm", str(tmp), audio_mode=mode, force_video_reencode=reencode,
                               include_video=video, include_audio=audio)
        return dict(captured)

    tmp = Path(pytest.importorskip("tempfile").mkdtemp()) / out
    a = run(orig, tmp)
    b = run(converter, tmp)
    assert a == b
    assert converter.build_convert_command("in.webm", str(tmp), info, audio_mode=mode,
                                           force_video_reencode=reencode, include_video=video,
                                           include_audio=audio) == a["cmd"]


def test_missing_tracks_still_raise(monkeypatch):
    no_audio = converter.ProbeInfo(1.0, "vp8", None, None, None, 1, 1, 1.0)
    with pytest.raises(converter.ConversionError):
        converter.build_convert_command("a.webm", "b.mp4", no_audio, include_audio=True)
    no_video = converter.ProbeInfo(1.0, None, "opus", 48000, 2, None, None, None)
    with pytest.raises(converter.ConversionError):
        converter.build_convert_command("a.webm", "b.mp4", no_video, include_video=True)


def test_lite_refuses_flac_and_copy(monkeypatch, tmp_path):
    monkeypatch.setattr(edition, "EDITION", edition.LITE)
    for mode in ("flac", "copy"):
        with pytest.raises(converter.ConversionError):
            converter.repair_and_convert("a.webm", str(tmp_path / "b.mp4"), audio_mode=mode)


def test_nothing_selected_still_rejected():
    with pytest.raises(ValueError):
        converter.repair_and_convert("a.webm", "b.mp4", include_video=False, include_audio=False)


# ------------------------------------------------------------------ real ffmpeg

def make_media(tmp: Path) -> dict:
    files = {}
    run = lambda *a: subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *a], check=True)
    files["av"] = tmp / "av.webm"
    run("-f", "lavfi", "-i", "testsrc=size=320x240:rate=25", "-f", "lavfi", "-i",
        "sine=frequency=440:sample_rate=48000", "-t", "3", "-c:v", "libvpx", "-b:v", "300k",
        "-c:a", "libopus", str(files["av"]))
    files["silent"] = tmp / "silent.webm"
    run("-f", "lavfi", "-i", "testsrc=size=320x240:rate=25", "-t", "2", "-c:v", "libvpx", str(files["silent"]))
    files["voice"] = tmp / "voice.webm"
    run("-f", "lavfi", "-i", "sine=frequency=300:sample_rate=48000", "-t", "2", "-c:a", "libopus",
        str(files["voice"]))
    # A "broken" recording: streamed WebM with no cues/duration, like MediaRecorder writes.
    files["broken"] = tmp / "broken.webm"
    run("-f", "lavfi", "-i", "testsrc=size=320x240:rate=25", "-f", "lavfi", "-i", "sine=sample_rate=48000",
        "-t", "3", "-c:v", "libvpx", "-c:a", "libopus", "-f", "webm", "-live", "1", "-cluster_time_limit", "500",
        str(files["broken"]))
    return files


def streams(path: Path) -> list[str]:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return sorted(f"{s['codec_type']}:{s['codec_name']}" for s in json.loads(out)["streams"])


@pytest.mark.skipif(not HAVE_FFMPEG, reason="ffmpeg not installed")
@pytest.mark.parametrize("src,mode,video,audio,ext,expect", [
    ("av", "aac_hq", True, True, ".mp4", ["audio:aac", "video:h264"]),
    ("broken", "aac_hq", True, True, ".mp4", ["audio:aac", "video:h264"]),
    ("silent", "aac_hq", True, False, ".mp4", ["video:h264"]),
    ("av", "aac_hq", True, False, ".mp4", ["video:h264"]),
    ("av", "aac_hq", False, True, ".m4a", ["audio:aac"]),
    ("av", "flac", True, True, ".mp4", ["audio:flac", "video:h264"]),
    ("av", "flac", False, True, ".flac", ["audio:flac"]),
    ("av", "copy", False, True, None, ["audio:opus"]),
    ("voice", "aac_hq", False, True, ".m4a", ["audio:aac"]),
])
def test_real_conversions_match_original(monkeypatch, tmp_path, src, mode, video, audio, ext, expect):
    pro_source = (Path(converter.__file__).parent / "activation_dialog.py").exists()
    if mode not in edition.audio_modes(edition.LITE) and not pro_source:
        pytest.skip("Pro audio mode: its code isn't in the Lite source")
    monkeypatch.setattr(edition, "EDITION", edition.PRO)
    files = make_media(tmp_path)
    if ext is None:
        ext = converter.AUDIO_ONLY_EXTENSION[mode]
    new_out = tmp_path / f"new{ext}"
    converter.repair_and_convert(str(files[src]), str(new_out), audio_mode=mode, include_video=video,
                                 include_audio=audio)
    assert streams(new_out) == expect
    if ORIGINAL.exists():
        orig = load_original()
        orig.FFMPEG, orig.FFPROBE = converter.FFMPEG, converter.FFPROBE
        old_out = tmp_path / f"old{ext}"
        orig.repair_and_convert(str(files[src]), str(old_out), audio_mode=mode, include_video=video,
                                include_audio=audio)
        assert streams(old_out) == streams(new_out)
    if ext in (".mp4", ".m4a"):     # seekable: index (moov) at the front
        head = new_out.read_bytes()[:4096]
        assert head.find(b"moov") != -1 and (head.find(b"mdat") == -1 or head.find(b"moov") < head.find(b"mdat"))


@pytest.mark.skipif(not HAVE_FFMPEG, reason="ffmpeg not installed")
def test_lite_real_webm_repair(monkeypatch, tmp_path):
    monkeypatch.setattr(edition, "EDITION", edition.LITE)
    files = make_media(tmp_path)
    out = tmp_path / "rec_fixed.mp4"
    info = converter.repair_and_convert(str(files["broken"]), str(out))
    assert streams(out) == ["audio:aac", "video:h264"] and info.video_codec


@pytest.mark.skipif(not HAVE_FFMPEG, reason="ffmpeg not installed")
def test_probe_and_transcription_audio(tmp_path):
    files = make_media(tmp_path)
    info = converter.probe(str(files["av"]))
    assert info.video_codec and info.audio_codec
    assert converter.probe(str(files["silent"])).audio_codec is None
    wav = tmp_path / "t.wav"
    converter.extract_audio_for_transcription(str(files["av"]), str(wav))
    import wave
    with wave.open(str(wav)) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1


@pytest.mark.skipif(not HAVE_FFMPEG, reason="ffmpeg not installed")
def test_cancel_removes_partial_output(monkeypatch, tmp_path):
    import threading
    monkeypatch.setattr(edition, "EDITION", edition.PRO)
    files = make_media(tmp_path)
    ev = threading.Event()
    ev.set()
    out = tmp_path / "x.mp4"
    with pytest.raises(converter.ConversionCancelled):
        converter.repair_and_convert(str(files["av"]), str(out), cancel_event=ev)
    assert not out.exists()
