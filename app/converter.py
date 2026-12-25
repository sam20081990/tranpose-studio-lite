"""
converter.py
------------
Repairs non-seekable / index-broken WebM files (the kind produced by
MediaRecorder streaming, OBS crashes, interrupted recordings, etc.) and
re-muxes them into a fully seekable MP4 with a proper moov atom.

Key ideas:
- Broken WebM usually has no/garbled Cues (the WebM seek index) and
  sometimes no Duration in the Segment Info. ffmpeg's demuxer can
  usually still read the frames linearly if we force it to fully
  scan the file instead of trusting the (missing) index.
- We rebuild timestamps from scratch (genpts) so seeking in the new
  MP4 works correctly even if the source had irregular/garbled PTS.
- We always end with `-movflags +faststart` so the MP4 moov atom is
  written at the front of the file -> instantly seekable, streamable.
- Audio: to avoid distortion we NEVER resample or change channel
  layout unless required for compatibility. We offer three modes:
    * "copy"      - remux the original audio codec as-is (only works
                    if the codec is legal inside MP4, e.g. AAC; most
                    WebM audio is Opus/Vorbis which many Windows
                    players can't decode from an MP4 container, but
                    ffmpeg-based players like VLC/mpv can).
    * "aac_hq"    - transcode to AAC at a high bitrate (default
                    320k, same sample rate/channels as source) using
                    ffmpeg's native AAC encoder. This is the safest
                    default for maximum player compatibility on
                    Windows (Media Player, Movies & TV, etc).
    * "flac"      - transcode to lossless FLAC-in-MP4. Zero quality
                    loss, larger file, slightly less universal
                    playback support than AAC but perfect fidelity.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import edition
import paths

FFMPEG = paths.find_ffmpeg()
FFPROBE = paths.find_ffprobe()

AUDIO_MODES = {
    "aac_hq": "AAC 320kbps (recommended - best compatibility)",
    "flac": "FLAC (lossless, larger file)",
    "copy": "Copy original codec (smallest/fastest, may not play on all apps)",
}

# Container extension to use when audio is the only thing being kept
# (no video track, or the source file has no video track at all — e.g.
# transcribing/encoding a standalone .mp3). aac_hq/flac get well-
# supported native containers; "copy" (raw source codec, whatever it
# was) goes in Matroska audio (.mka), the container that most reliably
# holds arbitrary audio codecs as-is without ffmpeg needing to
# transcode anything.
AUDIO_ONLY_EXTENSION = {
    "aac_hq": ".m4a",
    "flac": ".flac",
    "copy": ".mka",
}

# movflags +faststart only applies to the MOV/MP4 family of muxers.
_FASTSTART_EXTENSIONS = {".mp4", ".m4a", ".mov", ".m4v"}

# Extended beyond WebM: source files can now be any common video or
# audio container — the repair/re-scan logic below (force a full linear
# scan instead of trusting a possibly-missing index) is harmless and
# still helpful for well-formed files, and audio-only sources let
# through the "generate transcript only" / "encode audio only" workflows.
INPUT_VIDEO_EXTENSIONS = [".webm", ".mp4", ".mkv", ".mov", ".avi", ".flv", ".wmv", ".m4v", ".ts"]
INPUT_AUDIO_EXTENSIONS = [".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma"]


class ConversionError(RuntimeError):
    pass


class ConversionCancelled(ConversionError):
    """Raised when the user hits Stop mid-conversion."""


class ProcHandle:
    """A small mutable box holding the currently-running ffmpeg
    subprocess, so the GUI thread can terminate it immediately when
    the user clicks Stop — independent of whatever the worker thread
    happens to be doing at that moment (e.g. blocked on a readline)."""

    def __init__(self):
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()

    def set(self, proc: Optional[subprocess.Popen]):
        with self._lock:
            self._proc = proc

    def kill(self):
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass


def check_ffmpeg_available() -> bool:
    return shutil.which(FFMPEG) is not None and shutil.which(FFPROBE) is not None


@dataclass
class ProbeInfo:
    duration: Optional[float]
    video_codec: Optional[str]
    audio_codec: Optional[str]
    sample_rate: Optional[int]
    channels: Optional[int]
    width: Optional[int]
    height: Optional[int]
    fps: Optional[float]


def probe(input_path: str) -> ProbeInfo:
    """Best-effort probe. Broken files may report duration=None; that's fine,
    the converter doesn't depend on it."""
    cmd = [
        FFPROBE, "-v", "error",
        "-analyzeduration", "100M", "-probesize", "100M",
        "-show_entries", "format=duration",
        "-show_entries", "stream=codec_type,codec_name,sample_rate,channels,width,height,r_frame_rate",
        "-of", "json",
        input_path,
    ]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        data = json.loads(out.stdout or "{}")
    except Exception:
        data = {}

    duration = None
    try:
        duration = float(data.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        duration = None

    v_codec = a_codec = None
    sr = ch = w = h = None
    fps = None
    for s in data.get("streams", []):
        if s.get("codec_type") == "video" and v_codec is None:
            v_codec = s.get("codec_name")
            w = s.get("width")
            h = s.get("height")
            rate = s.get("r_frame_rate")
            if rate and "/" in rate:
                num, den = rate.split("/")
                try:
                    fps = float(num) / float(den) if float(den) else None
                except ZeroDivisionError:
                    fps = None
        elif s.get("codec_type") == "audio" and a_codec is None:
            a_codec = s.get("codec_name")
            sr = s.get("sample_rate")
            ch = s.get("channels")

    return ProbeInfo(duration, v_codec, a_codec, sr, ch, w, h, fps)


_TIME_RE = re.compile(r"time=(\d+):(\d+):(\d+\.\d+)")


def _run_with_progress(cmd: list[str], total_duration: Optional[float],
                        on_progress: Optional[Callable[[float, str], None]],
                        cancel_event: Optional[threading.Event] = None,
                        proc_handle: Optional[ProcHandle] = None):
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1, universal_newlines=True,
    )
    if proc_handle is not None:
        proc_handle.set(proc)

    log_lines = []
    assert proc.stdout is not None
    try:
        for line in proc.stdout:
            log_lines.append(line)
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                break
            if on_progress:
                m = _TIME_RE.search(line)
                if m:
                    h, mnt, sec = m.groups()
                    cur = int(h) * 3600 + int(mnt) * 60 + float(sec)
                    pct = min(99.0, (cur / total_duration) * 100) if total_duration else 0.0
                    on_progress(pct, line.strip())
                else:
                    on_progress(-1, line.strip())
    finally:
        if proc_handle is not None:
            proc_handle.set(None)

    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()

    if cancel_event is not None and cancel_event.is_set():
        raise ConversionCancelled("Cancelled by user.")
    if proc.returncode != 0:
        tail = "".join(log_lines[-40:])
        raise ConversionError(f"ffmpeg exited with code {proc.returncode}:\n{tail}")


def build_convert_command(
    input_path: str,
    output_path: str,
    info: ProbeInfo,
    audio_mode: str = "aac_hq",
    video_quality_crf: int = 18,
    audio_bitrate: str = "320k",
    force_video_reencode: bool = True,
    include_video: bool = True,
    include_audio: bool = True,
) -> list[str]:
    """Builds the ffmpeg command for repair_and_convert(). Pure function
    (no subprocess), so it can be unit-tested: tests/test_converter.py."""
    cmd = [
        FFMPEG, "-y",
        # Force a full linear scan instead of trusting the (possibly
        # broken) index, and regenerate presentation timestamps from
        # scratch.
        "-fflags", "+genpts+igndts",
        "-analyzeduration", "200M",
        "-probesize", "200M",
        "-i", input_path,
    ]

    # ---- video ----
    if include_video:
        if not info.video_codec:
            raise ConversionError("This file has no video track to encode.")
        if force_video_reencode:
            cmd += ["-c:v", "libx264", "-preset", "slow", "-crf", str(video_quality_crf),
                    "-pix_fmt", "yuv420p"]
        else:
            cmd += ["-c:v", "copy"]
    else:
        cmd += ["-vn"]

    # ---- audio (chosen to avoid distortion) ----
    if include_audio:
        if not info.audio_codec:
            raise ConversionError("This file has no audio track to encode.")
        if True:  # aac_hq is the only audio mode in Lite
            # keep native sample rate & channel count, just raise bitrate
            cmd += ["-c:a", "aac", "-b:a", audio_bitrate]
            if info.sample_rate:
                cmd += ["-ar", str(info.sample_rate)]
            if info.channels:
                cmd += ["-ac", str(info.channels)]
    else:
        cmd += ["-an"]

    # Rebuild a clean, front-loaded index -> instantly seekable output,
    # for container formats that support it (mp4/m4a/mov). Formats like
    # .flac or .mka don't use moov atoms, so movflags is skipped there.
    if Path(output_path).suffix.lower() in _FASTSTART_EXTENSIONS:
        cmd += ["-movflags", "+faststart"]
    cmd += [output_path]
    return cmd


def repair_and_convert(
    input_path: str,
    output_path: str,
    audio_mode: str = "aac_hq",
    video_quality_crf: int = 18,
    audio_bitrate: str = "320k",
    force_video_reencode: bool = True,
    include_video: bool = True,
    include_audio: bool = True,
    on_progress: Optional[Callable[[float, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    proc_handle: Optional[ProcHandle] = None,
) -> ProbeInfo:
    """
    Repair a broken/non-seekable source file and write a seekable output.

    include_video / include_audio: fully independent toggles — this is
        what makes "encode video only" / "encode audio only" genuinely
        drop the other stream rather than just skipping re-encoding it:
        - both True  -> normal seekable .mp4 with video + audio.
        - video only -> seekable, silent .mp4 (audio dropped via -an).
        - audio only -> an audio-only file, no video track (-vn); the
          caller should give output_path the extension from
          AUDIO_ONLY_EXTENSION[audio_mode] (see main.py).
        At least one of the two must be True — that's for the caller
        to validate before calling this at all (e.g. "nothing selected").
    video_quality_crf: lower = higher quality (18 is visually
        lossless for H.264; range 0-51).
    force_video_reencode: source video may not be reliably playable
        inside an .mp4 wrapper on Windows (e.g. VP8/VP9 from WebM), so
        by default we re-encode to H.264 for compatibility. Set False
        to attempt a stream copy (fast, but resulting file may not
        play in Media Player / Movies & TV, only VLC/mpv/ffplay).
    """
    if not include_video and not include_audio:
        raise ValueError("At least one of include_video/include_audio must be True.")
    if audio_mode not in AUDIO_MODES:
        raise ValueError(f"Unknown audio_mode {audio_mode!r}")
    if include_audio and audio_mode not in edition.audio_modes():
        raise ConversionError(f"{edition.app_name()} can't use '{audio_mode}' audio. "
                              "FLAC and copy-original audio are in TranPose Studio Pro.")

    info = probe(input_path)
    cmd = build_convert_command(input_path, output_path, info, audio_mode=audio_mode,
                                video_quality_crf=video_quality_crf, audio_bitrate=audio_bitrate,
                                force_video_reencode=force_video_reencode,
                                include_video=include_video, include_audio=include_audio)

    try:
        _run_with_progress(cmd, info.duration, on_progress, cancel_event, proc_handle)
    except ConversionCancelled:
        # Remove the partial/incomplete output rather than leaving a
        # broken half-written file behind.
        try:
            Path(output_path).unlink(missing_ok=True)
        except OSError:
            pass
        raise

    if not Path(output_path).exists() or Path(output_path).stat().st_size == 0:
        raise ConversionError("ffmpeg reported success but no output file was produced.")

    return info


def extract_audio_for_transcription(
    input_path: str,
    output_wav_path: str,
    cancel_event: Optional[threading.Event] = None,
    proc_handle: Optional[ProcHandle] = None,
) -> None:
    """Extracts a 16kHz mono WAV copy of the audio track — the format
    Whisper models expect — from the (possibly still-broken) source
    file. This is a separate, disposable file; it never touches the
    audio actually muxed into the final MP4, so it has no effect on
    the "no distortion" output."""
    cmd = [
        FFMPEG, "-y",
        "-fflags", "+genpts+igndts",
        "-analyzeduration", "200M",
        "-probesize", "200M",
        "-i", input_path,
        "-vn", "-ac", "1", "-ar", "16000",
        output_wav_path,
    ]
    try:
        _run_with_progress(cmd, None, None, cancel_event, proc_handle)
    except ConversionCancelled:
        try:
            Path(output_wav_path).unlink(missing_ok=True)
        except OSError:
            pass
        raise
