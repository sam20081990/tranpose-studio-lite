![TranPose Studio](docs/images/readme-header.png)

# TranPose Studio Lite

**Fix it. Convert it. Read it.** TranPose Studio Lite repairs recordings that other apps can't play or
seek, turns almost any video into a standard MP4, and writes an English transcript of what was said. It runs
fully offline on Windows: no account, no upload.

<p align="center">
  <img src="docs/images/frosted-dark.png" alt="TranPose Studio Lite in the dark theme with Frosted glass" width="48%">
  <img src="docs/images/frosted-light.png" alt="TranPose Studio Lite in the light theme with Frosted glass" width="48%">
</p>

## Download

Get **TranPoseStudio-Lite-Setup-1.1.0.exe** from the [Releases](../../releases) page, run it, and open
**TranPose Studio Lite** from the Start menu. The user manual is in the Start menu too.

The installer isn't code-signed, so Windows may show "Windows protected your PC". Choose **More info**, then **Run anyway**.

## What Lite does

- Opens almost any video or audio file: WebM, MP4, MKV, MOV, AVI, FLV, WMV, M4V, TS, MP3, WAV, M4A, AAC, FLAC, OGG, OPUS and WMA.
- Repairs broken browser and screen recordings, and turns video into MP4 that plays everywhere (H.264 video, AAC 320 kbps audio). Audio files become M4A.
- Writes an English transcript as subtitles (`.srt`) and plain text (`.txt`) with the Whisper **tiny** or **base** model on the CPU.
- Light and dark themes, and Frosted glass, Fade or Solid window looks (`Ctrl+Shift+0` returns to Solid).

## TranPose Studio Pro

**[Get TranPose Studio Pro on Gumroad](https://soumyadeep826.gumroad.com/l/tranpose-pro)**: US$19.99 once, or
[US$1.99 a month or US$9.99 a year](https://soumyadeep826.gumroad.com/l/tranpose-pro-sub). One licence works on one PC.
Launch code **LAUNCH25** takes 25% off (the first payment, on a subscription).

| | Lite (free) | Pro |
|---|---|---|
| Opens almost any video or audio file | Yes | Yes |
| Repairs broken recordings, saves MP4 | Yes | Yes |
| Transcripts | English | English, Bahasa Indonesia, Chinese, Russian, Spanish, Portuguese, and automatic detection |
| Whisper models | tiny, base | tiny up to large-v3 |
| Runs transcripts on | CPU | CPU, Intel NPU, NVIDIA or Intel graphics |
| Sound output | AAC | AAC, lossless FLAC, or the original audio |
| Audio-only and silent video | No | Yes |

## Build it yourself (Windows)

1. Install 64-bit [Python 3.13](https://www.python.org/downloads/windows/) and tick **Add python.exe to PATH**.
   Versions 3.11 to 3.14 work. Python 3.15 is too new: some of the packages don't support it yet.
2. Download this repository and double-click `BUILD.bat`.
3. The installer appears in `installer_output\`. The script downloads ffmpeg and the Whisper base model
   once. It uses your Inno Setup (6.3 or later) wherever it is installed, or downloads a private copy.

On a Mac, run `./BUILD_macos.sh` instead. Run the tests with `python -m pytest`.

## Licence

TranPose Studio Lite is open source under the [MIT licence](LICENSE). It bundles FFmpeg (GPL v3, run as a
separate program), faster-whisper, the Whisper models and other open-source parts; see
[docs/THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md). The FFmpeg source code for each release is
attached to that release.
