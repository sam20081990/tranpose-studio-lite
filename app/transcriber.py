"""
transcriber.py
--------------
Local, offline speech-to-text using Whisper models. No audio ever
leaves the machine.

Backend priority (chosen automatically in "auto" mode, or forced by
the user in the GUI):

  1. "npu"        - Intel NPU via OpenVINO (Core Ultra / Copilot+ PCs).
  2. "nvidia-gpu" - NVIDIA CUDA GPU via faster-whisper (CTranslate2).
  3. "intel-gpu"  - Intel integrated/Arc GPU via OpenVINO. This is a
                    genuinely separate backend from "nvidia-gpu" above —
                    faster-whisper/CTranslate2 only ever speaks CUDA, so
                    an Intel GPU can NEVER be reached through it no
                    matter what device string you pass it. OpenVINO is
                    the only one of the two libraries this app uses that
                    actually has an Intel GPU backend.
  4. "cpu"        - faster-whisper on CPU with int8 quantization. Works
                    everywhere, just slower.

Editions: Lite runs the tiny and base models on the CPU with the
language set to English. Pro adds the larger models, the NPU / NVIDIA GPU /
Intel GPU backends, language auto-detection and the other languages (see
edition.py).


AMD's Ryzen AI NPU does not yet have a mainstream pip-installable
Whisper path (Vitis AI ONNX EP support for Whisper is limited), so on
AMD NPU machines this app falls back past "npu" and says so in the log.

All backends produce the same output: a list of segments with
(start, end, text), which we then write as .srt and .txt.
"""

from __future__ import annotations

import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

import edition
import paths


@dataclass
class Segment:
    start: float
    end: float
    text: str


class TranscriptionError(RuntimeError):
    pass


class TranscriptionCancelled(TranscriptionError):
    """Raised when the user hits Stop mid-transcription."""


# Display name (shown in the GUI dropdown) -> Whisper language code
# (ISO 639-1). "Auto-detect" (None) lets Whisper identify the spoken
# language itself from the first ~30 seconds of audio, same as leaving
# language unset entirely.
#
# To add another language later: add one line here. Whisper itself is
# trained on ~99 languages, so most additions just work — the six below
# were picked deliberately (they're all comfortably well-supported in
# Whisper's training data), but the mechanism generalizes to any Whisper
# language code, not just these.
LANGUAGES: dict[str, Optional[str]] = {
    "Auto-detect": None,
    "English": "en",
    "Bahasa Indonesia": "id",
    "Chinese": "zh",
    "Russian": "ru",
    "Spanish": "es",
    "Portuguese": "pt",
}


def _fmt_srt_time(t: float) -> str:
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    ms = int(round((t - int(t)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_outputs(segments: List[Segment], base_path: str) -> tuple[str, str]:
    """Writes base_path.srt and base_path.txt, returns their paths."""
    srt_path = f"{base_path}.srt"
    txt_path = f"{base_path}.txt"

    with open(srt_path, "w", encoding="utf-8") as f:
        for i, seg in enumerate(segments, start=1):
            f.write(f"{i}\n{_fmt_srt_time(seg.start)} --> {_fmt_srt_time(seg.end)}\n{seg.text.strip()}\n\n")

    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(" ".join(seg.text.strip() for seg in segments))

    return srt_path, txt_path




# Approximate download sizes for faster-whisper's CTranslate2-converted
# Hugging Face repos, in bytes. These are estimates for the pre-flight
# disk space check below, not committed-to-the-byte figures — actual
# sizes can shift slightly between repo revisions.
_APPROX_MODEL_BYTES = {
    "tiny": 80 * 1024 * 1024,
    "base": 150 * 1024 * 1024,
    "small": 500 * 1024 * 1024,
    "medium": 1_600 * 1024 * 1024,
    "large-v2": 3_200 * 1024 * 1024,
    "large-v3": 3_200 * 1024 * 1024,
}


def _hf_cache_dir() -> Path:
    """Best-effort location of the Hugging Face download cache, so the
    disk-space check below looks at the drive that will actually receive
    the download rather than assuming it's wherever the app happens to
    be installed."""
    try:
        from huggingface_hub.constants import HF_HUB_CACHE  # type: ignore
        return Path(HF_HUB_CACHE)
    except Exception:
        return Path.home() / ".cache" / "huggingface"


def _check_disk_space_for_download(model_size: str, on_progress: Optional[Callable[[float, str], None]]):
    """Raises a clear TranscriptionError *before* attempting a multi-
    gigabyte download if there's obviously not enough free disk space,
    rather than letting the download fail partway through — which is
    exactly the kind of failure a person might reasonably describe as a
    "storage constraint" error, except previously with no pre-check and
    no clear message explaining what happened."""
    needed = _APPROX_MODEL_BYTES.get(model_size)
    if needed is None:
        return  # unknown size (future model name) — nothing to check against
    cache_dir = _hf_cache_dir()
    # Walk up to the nearest existing parent — the cache subfolder itself
    # may not exist yet on a first-ever download.
    probe = cache_dir
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        free = shutil.disk_usage(probe).free
    except OSError:
        return  # can't determine free space (unusual) — don't block on it
    # Require some headroom beyond the raw download size, not just
    # exactly enough — leaves room for the rest of the OS/app to keep
    # working, not just for this one download to technically fit.
    required = int(needed * 1.3)
    if free < required:
        def gb(n):
            return f"{n / (1024**3):.1f} GB"
        raise TranscriptionError(
            f"Not enough free disk space to download the '{model_size}' model: "
            f"needs about {gb(required)} free (model is roughly {gb(needed)}), "
            f"but only {gb(free)} is free at {cache_dir}. Free up space, or pick "
            f"a smaller model size — 'base' is bundled with the app already and "
            f"needs no download at all."
        )
    if on_progress and needed > 1024 * 1024 * 1024:
        on_progress(-1, f"'{model_size}' isn't bundled — downloading ~{needed / (1024**3):.1f} GB "
                        f"from Hugging Face once, then it's cached for next time...")


def _explain_model_load_failure(e: Exception, model_size: str, device: str) -> str:
    """Turns a raw, often cryptic library exception from model loading
    into something a person can actually act on. Covers the failure
    modes that used to reach the person as a bare exception string:
    disk space running out mid-download, and (for the record here, even
    though this function is only used by the CPU/GPU path) the general
    shape of "ran out of room somewhere" errors that read a lot like
    generic runtime failures unless you already know what they mean."""
    text = str(e)
    lower = text.lower()
    if isinstance(e, OSError) and getattr(e, "errno", None) in (28, 39, 112) or \
       "no space left" in lower or "not enough space" in lower or "disk quota" in lower:
        return (f"Ran out of disk space while loading the '{model_size}' model. "
                f"Free up space (large models need several GB) and try again, or "
                f"pick a smaller model size. Original error: {text}")
    if "memory" in lower or isinstance(e, MemoryError):
        return (f"Ran out of memory loading the '{model_size}' model on {device}. "
                f"Larger models (medium, large-v2, large-v3) need significantly more "
                f"RAM — try a smaller model size, or free up memory by closing other "
                f"applications. Original error: {text}")
    return f"Failed to load the '{model_size}' model on {device}: {text}"


def _transcribe_faster_whisper(
    audio_path: str, model_size: str, device: str,
    on_progress: Optional[Callable[[float, str], None]],
    cancel_event: Optional[threading.Event] = None,
    language: Optional[str] = None,
) -> List[Segment]:
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError as e:
        raise TranscriptionError(
            "faster-whisper is not installed. Run: pip install faster-whisper"
        ) from e

    compute_type = "float16" if device == "cuda" else "int8"

    # Prefer a model baked into the .exe at build time (fully offline,
    # zero-install). Falls back to faster-whisper's normal behavior
    # (download from Hugging Face once, cache locally) if this specific
    # size wasn't bundled.
    bundled = paths.bundled_model_dir(model_size)
    model_ref = str(bundled) if bundled else model_size

    if not bundled:
        _check_disk_space_for_download(model_size, on_progress)

    if on_progress:
        source = "bundled copy" if bundled else "Hugging Face (will cache locally)"
        lang_note = f", language={language}" if language else ", language=auto-detect"
        on_progress(-1, f"Loading Whisper '{model_size}' model on {device} ({compute_type}{lang_note}) from {source}...")

    try:
        model = WhisperModel(model_ref, device=device, compute_type=compute_type)
    except Exception as e:
        raise TranscriptionError(_explain_model_load_failure(e, model_size, device)) from e
    # language=None (the faster-whisper default) means "auto-detect" —
    # passing it straight through either way keeps this a thin wrapper
    # rather than reimplementing that fallback ourselves.
    segments_iter, info = model.transcribe(audio_path, language=language, vad_filter=True)

    segments: List[Segment] = []
    duration = info.duration or 0
    # Note: cancellation here is checked between segments (each segment
    # is one spoken utterance, usually a few seconds), not mid-inference
    # — there's no subprocess to kill for the in-process CPU/GPU backend,
    # so Stop takes effect as soon as the segment currently being
    # transcribed finishes rather than instantly.
    for seg in segments_iter:
        if cancel_event is not None and cancel_event.is_set():
            raise TranscriptionCancelled("Cancelled by user.")
        segments.append(Segment(seg.start, seg.end, seg.text))
        if on_progress and duration:
            on_progress(min(99.0, (seg.end / duration) * 100), seg.text.strip())
    return segments




def transcribe(
    audio_path: str,
    output_base_path: str,
    model_size: str = "base",
    device: str = "auto",
    on_progress: Optional[Callable[[float, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    language: Optional[str] = None,
) -> tuple[str, str, str]:
    """
    Runs transcription and writes .srt/.txt next to output_base_path.
    device: "auto", "npu", "nvidia-gpu", "intel-gpu", or "cpu".
    language: a Whisper language code (e.g. "en", "es") from LANGUAGES,
        or None to auto-detect.
    Returns (srt_path, txt_path, device_actually_used).
    """
    allowed_models = edition.model_sizes()
    if model_size not in allowed_models:
        raise TranscriptionError(f"{edition.app_name()} can use the {' and '.join(allowed_models)} models. "
                                 f"The '{model_size}' model is in TranPose Studio Pro.")
    chosen, language = "cpu", LANGUAGES[edition.LITE_LANGUAGE]   # Lite: CPU, English

    def fall_back_to_cpu(reason: str):
        if on_progress:
            on_progress(-1, f"{reason} falling back to CPU.")
        return _transcribe_faster_whisper(audio_path, model_size, "cpu", on_progress, cancel_event, language)

    if True:
        chosen = "cpu"
        segments = _transcribe_faster_whisper(audio_path, model_size, "cpu", on_progress, cancel_event, language)

    if not segments:
        raise TranscriptionError("No speech detected / transcription produced no segments.")

    srt_path, txt_path = write_outputs(segments, output_base_path)
    return srt_path, txt_path, chosen
