# TranPose Studio: third-party software

TranPose Studio (Lite and Pro) is made by Soumyadip Mitra. It includes the
open-source software below. Each part keeps its own licence. The full licence
texts are in the `LICENSES` folder next to this file; the licences of every
bundled Python package are in `LICENSES/python-packages`.

| Component | What it does in TranPose | Licence |
|---|---|---|
| FFmpeg (ffmpeg.exe, ffprobe.exe; Windows build by gyan.dev) | Repairs and converts video and audio | GPL v3 (this build). See below. |
| faster-whisper | Transcription on the CPU and NVIDIA GPUs | MIT |
| CTranslate2 | Runs the Whisper models for faster-whisper | MIT |
| OpenAI Whisper model weights (base, bundled; others downloaded on request) | The speech-to-text models | MIT |
| Hugging Face tokenizers, huggingface_hub | Tokeniser; downloads extra models once | Apache 2.0 |
| PyAV (with its own FFmpeg libraries) | Audio decoding inside faster-whisper | BSD 3-Clause; its FFmpeg libraries are LGPL 2.1+ |
| ONNX Runtime | Voice activity detection inside faster-whisper | MIT |
| NumPy | Number crunching for audio | BSD 3-Clause |
| tkinterdnd2 | Drag and drop | MIT |
| Python | Runs the app | PSF License |
| Tcl/Tk | The app's window toolkit | Tcl/Tk (BSD-style) |
| PyInstaller bootloader | Starts the packaged app | GPL v2 with the bootloader exception (allows use in any app) |
| OpenVINO, OpenVINO GenAI, OpenVINO Tokenizers (Pro only) | Transcription on Intel NPUs and GPUs | Apache 2.0 |
| OpenVINO Whisper models (Pro only, `OpenVINO/whisper-*-fp16-ov`) | The same Whisper models, converted for OpenVINO | Apache 2.0 (conversions); MIT (original weights) |

## FFmpeg

TranPose Studio runs FFmpeg as a separate program (`bin\ffmpeg.exe`,
`bin\ffprobe.exe`). It does not link to it, and it doesn't change it. The
bundled Windows build comes from https://www.gyan.dev/ffmpeg/builds/
("release essentials") and is licensed under the GNU General Public
License version 3 (`LICENSES/GPL-3.0.txt`, and FFmpeg's own
`LICENSES/FFmpeg-LICENSE.txt` where the build supplied one).

**FFmpeg source code.** The complete source code of the FFmpeg version
bundled with each TranPose Studio release is published with that release
on the TranPose Studio GitHub releases page, as a separate download. It is
also available from https://ffmpeg.org/download.html and from the
gyan.dev page above. If you can't get it from either, write to the
address on the TranPose Studio Gumroad page and you'll be sent a copy at
no more than the cost of sending it, for at least three years after the
release you have.

## TranPose Studio's own licence

- **TranPose Studio Lite**: MIT licence (see `LICENSE` in the Lite source).
- **TranPose Studio Pro**: sold under the licence terms on its Gumroad page.
  The open-source parts above stay under their own licences in Pro too.
