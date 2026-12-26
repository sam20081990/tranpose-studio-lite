"""
edition.py
----------
TranPose Studio comes in two editions built from this one codebase:

  * Lite (free)  - open every video and audio format, repair or convert it
                   into a seekable .mp4 (or .m4a for audio files) with AAC
                   audio, and make English transcripts with the tiny and
                   base Whisper models on the CPU.
  * Pro  (paid)  - everything in Lite, plus: FLAC and copy-original audio,
                   audio-only and silent output, the small / medium / large-v2 /
                   large-v3 models, NPU / NVIDIA GPU / Intel GPU
                   acceleration, and transcripts in other languages, with
                   auto-detection.

The edition is fixed when the app is built (tools/build.py writes a
small flag file next to this one). Lite shows the Pro options too, but locked, with a
"Get Pro" link, so people can see what Pro adds.

This module has no Tkinter imports, so the gating rules can be tested on
any machine (see tests/test_edition.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

LITE = "lite"
PRO = "pro"

EDITION = LITE

VERSION = "1.1.0"
BASE_NAME = "TranPose Studio"
PRO_URL = "https://soumyadeep826.gumroad.com/l/tranpose-pro"


def is_pro(edition: Optional[str] = None) -> bool:
    return (edition or EDITION) == PRO


def app_name(edition: Optional[str] = None) -> str:
    return f"{BASE_NAME} {'Pro' if is_pro(edition) else 'Lite'}"


def badge(edition: Optional[str] = None) -> str:
    return "PRO" if is_pro(edition) else "LITE"


# ---------------------------------------------------------------- features
# Every choice the app offers, and which ones Lite may use.

INPUT_VIDEO_EXTENSIONS = [".webm", ".mp4", ".mkv", ".mov", ".avi", ".flv", ".wmv", ".m4v", ".ts"]
INPUT_AUDIO_EXTENSIONS = [".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma"]

ALL_AUDIO_MODES = ["aac_hq", "flac", "copy"]
LITE_AUDIO_MODES = ["aac_hq"]

ALL_MODEL_SIZES = ["tiny", "base", "small", "medium", "large-v2", "large-v3"]
LITE_MODEL_SIZES = ["tiny", "base"]

ALL_DEVICES = ["auto", "npu", "intel-gpu", "nvidia-gpu", "cpu"]
LITE_DEVICES = ["cpu"]

AUTO_DETECT_LANGUAGE = "Auto-detect"
LITE_LANGUAGE = "English"          # the only transcript language in Lite


def input_extensions() -> list[str]:
    """What the app opens: the same in both editions."""
    return INPUT_VIDEO_EXTENSIONS + INPUT_AUDIO_EXTENSIONS


def audio_modes(edition: Optional[str] = None) -> list[str]:
    return list(ALL_AUDIO_MODES if is_pro(edition) else LITE_AUDIO_MODES)


def model_sizes(edition: Optional[str] = None) -> list[str]:
    return list(ALL_MODEL_SIZES if is_pro(edition) else LITE_MODEL_SIZES)


def devices(edition: Optional[str] = None) -> list[str]:
    return list(ALL_DEVICES if is_pro(edition) else LITE_DEVICES)


def default_device(edition: Optional[str] = None) -> str:
    return "auto" if is_pro(edition) else "cpu"


def can_choose_language(edition: Optional[str] = None) -> bool:
    return is_pro(edition)


def can_split_video_and_audio(edition: Optional[str] = None) -> bool:
    """Pro may turn video or audio off on its own (audio-only or silent
    output). Lite keeps them together: repair to MP4, or don't."""
    return is_pro(edition)


# What a locked choice is called in the "Get Pro" message.
FEATURE_TEXT = {
    "audio_mode": "FLAC (lossless) and copy-original audio",
    "split": "audio-only and silent output",
    "model": "the small, medium, large-v2 and large-v3 transcript models",
    "device": "NPU, NVIDIA GPU and Intel GPU acceleration",
    "language": "transcripts in other languages, and detecting the language by itself",
}

LOCK_SUFFIX = "  \U0001F512 Pro"   # shown after a locked choice in Lite's dropdowns


def label_for(value: str, allowed: list[str]) -> str:
    return value if value in allowed else value + LOCK_SUFFIX


def value_from_label(label: str) -> str:
    return label[: -len(LOCK_SUFFIX)] if label.endswith(LOCK_SUFFIX) else label


def is_locked_label(label: str) -> bool:
    return label.endswith(LOCK_SUFFIX)


@dataclass
class Job:
    input_path: str
    do_video: bool
    do_audio: bool
    do_transcript: bool
    audio_mode: str = "aac_hq"
    model_size: str = "base"
    device: str = "cpu"
    language: str = LITE_LANGUAGE
    has_video: bool = True
    has_audio: bool = True


@dataclass
class Check:
    locked: list[str] = field(default_factory=list)   # FEATURE_TEXT keys

    @property
    def ok(self) -> bool:
        return not self.locked

    def message(self, edition: Optional[str] = None) -> str:
        if self.ok:
            return ""
        parts = [FEATURE_TEXT[k] for k in self.locked]
        return (f"{app_name(edition)} can't do this. " +
                ("It needs TranPose Studio Pro for " + "; ".join(parts) + "."))


def check_job(job: Job, edition: Optional[str] = None) -> Check:
    """Returns which Pro features a job would use. An empty list means
    this edition can run it. Missing tracks in the source (a .webm with
    no sound, say) are never a Pro feature: the output just leaves out
    what isn't there."""
    c = Check()
    if is_pro(edition):
        return c
    doing_media = job.do_video or job.do_audio
    if doing_media:
        wants_video = job.do_video and job.has_video
        wants_audio = job.do_audio and job.has_audio
        # Dropping a track the source has, while keeping the other, is Pro.
        if (job.has_video and job.has_audio) and (wants_video != wants_audio):
            c.locked.append("split")
        if wants_audio and job.audio_mode not in audio_modes(edition):
            c.locked.append("audio_mode")
    if job.do_transcript:
        if job.model_size not in model_sizes(edition):
            c.locked.append("model")
        if job.device not in devices(edition):
            c.locked.append("device")
        if job.language != LITE_LANGUAGE:
            c.locked.append("language")
    return c
