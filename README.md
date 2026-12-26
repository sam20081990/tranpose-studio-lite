![TranPose Studio](docs/images/readme-header.png)

# TranPose Studio Lite

**Fix it. Convert it. Read it.** TranPose Studio Lite repairs WebM recordings that other apps can't play or
seek, turns them into standard MP4 files, and writes a transcript of what was said. It runs fully offline
on Windows: no account, no upload.

## Download

Get **TranPoseStudio-Lite-Setup-1.1.0.exe** from the [Releases](../../releases) page, run it, and open
**TranPose Studio Lite** from the Start menu. The user manual is in the Start menu too.

## What Lite does

- Repairs browser and screen recordings (`.webm`) into MP4 that plays everywhere (H.264 video, AAC 320 kbps audio).
- Writes a transcript as subtitles (`.srt`) and plain text (`.txt`) with the Whisper **tiny** or **base** model on the CPU, detecting the language by itself.
- Light and dark themes, and Frosted glass, Fade or Solid window looks (`Ctrl+Shift+0` returns to Solid).

## Coming soon: TranPose Studio Pro

TranPose Studio Pro is in alpha and beta testing now and will be out soon. It opens almost any video or
audio file (MP4, MKV, MOV, AVI, MP3, WAV and more), adds FLAC and original-audio output, audio-only and
silent video, the larger Whisper models up to large-v3, NPU and GPU speed, and choosing the transcript
language. It will be on [Gumroad](https://soumyadeep826.gumroad.com/l/tranpose-pro) as a one-time licence
or a subscription.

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
