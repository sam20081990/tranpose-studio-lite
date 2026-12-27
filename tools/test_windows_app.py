"""Tries the real app on Windows, the way a person would. Used by .github/workflows/windows.yml.

    python tools/test_windows_app.py samples FFMPEG SPEECH.flac OUT_DIR
    python tools/test_windows_app.py convert OUT_DIR FFPROBE SAMPLES_DIR -- APP...
    python tools/test_windows_app.py looks   OUT_DIR -- APP...

samples  makes recordings of the speech: a WebM cut off mid-file, an MP4 and an MP3.
convert  has the app convert and transcribe each, and checks every result.
looks    opens the app in every window look over a white and then a black screen. What
         changes between the two pictures is what shows the desktop through it.
APP is the installed exe, or: python app/main.py. Needs Pillow for looks.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

TITLE = "TranPose Studio Lite"
SPOKEN = ("and so my fellow americans ask not what your country can do for you "
          "ask what you can do for your country")


def samples(ffmpeg: str, speech: str, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)

    def run(*args):
        return subprocess.run([ffmpeg, "-y", "-v", "error", *args], capture_output=True, check=True).stdout

    picture = ("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25")
    # Written to a pipe, like a browser does, so the file never gets a length or an index.
    # The speech is followed by silence, and the cut lands in the silence.
    data = run(*picture, "-i", speech, "-af", "apad", "-t", "20", "-c:v", "libvpx", "-b:v", "600k",
               "-deadline", "realtime", "-c:a", "libopus", "-b:a", "96k", "-f", "webm", "pipe:1")
    (out / "cut-off.webm").write_bytes(data[:int(len(data) * 0.8)])
    run(*picture, "-i", speech, "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
        str(out / "video.mp4"))
    run("-i", speech, "-c:a", "libmp3lame", str(out / "sound.mp3"))
    return 0


def convert(out_dir: Path, ffprobe: str, samples_dir: Path, app: list[str]) -> int:
    failed = [f.name for f in sorted(samples_dir.iterdir())
              if not convert_one(out_dir / f.suffix[1:], ffprobe, f, app)]
    print("\nConvert:", f"FAILED for {', '.join(failed)}" if failed else "PASSED")
    return 1 if failed else 0


def convert_one(out_dir: Path, ffprobe: str, recording: Path, app: list[str]) -> bool:
    print(f"\n==== {recording.name}")
    out_dir.mkdir(parents=True, exist_ok=True)
    rc = subprocess.run([*app, "--self-test", str(recording), str(out_dir)], timeout=600).returncode
    log = out_dir / "self-test.log"
    print(log.read_text(encoding="utf-8") if log.exists() else "The app wrote no self-test.log")
    print("exit code", rc)
    ok = rc == 0
    is_sound = recording.suffix == ".mp3"
    media = list(out_dir.glob("*.m4a" if is_sound else "*.mp4"))
    texts = list(out_dir.glob("*.txt"))
    if not media or not texts or not list(out_dir.glob("*.srt")):
        print("FAILED: a result is missing. There is only:", [f.name for f in out_dir.iterdir()])
        return False
    info = json.loads(subprocess.run([ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json",
                                      str(media[0])], capture_output=True, text=True, check=True).stdout)
    codecs = sorted(s["codec_name"] for s in info["streams"])
    length = float(info["format"]["duration"])
    print(f"{media[0].name}: {codecs} {length:.1f} s")
    if codecs != (["aac"] if is_sound else ["aac", "h264"]) or not 10.5 < length < 20:
        print("FAILED: the converted file is not as expected")
        ok = False
    heard = " ".join(re.sub(r"[^a-z ]", " ", texts[0].read_text(encoding="utf-8").lower()).split())
    print("Transcript:", heard)
    if heard != SPOKEN:
        print("FAILED: the transcript differs from:", SPOKEN)
        ok = False
    return ok


# ---------------------------------------------------------------- window looks

def looks(out_dir: Path, app: list[str]) -> int:
    import ctypes
    import tkinter as tk
    from ctypes import wintypes

    from PIL import Image, ImageChops, ImageGrab

    out_dir.mkdir(parents=True, exist_ok=True)
    user32 = ctypes.windll.user32
    user32.SetProcessDPIAware()
    print("Windows build", sys.getwindowsversion().build,
          "| screen", user32.GetSystemMetrics(0), "x", user32.GetSystemMetrics(1))
    settings = Path(os.environ["APPDATA"]) / "TranPose Studio" / "settings.json"

    desk = tk.Tk()                       # stands in for the desktop behind the app
    desk.overrideredirect(True)
    desk.geometry(f"{desk.winfo_screenwidth()}x{desk.winfo_screenheight()}+0+0")

    def wait(seconds):
        end = time.time() + seconds
        while time.time() < end:
            desk.update()
            time.sleep(0.02)

    def find_window():
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(h, _):
            text = ctypes.create_unicode_buffer(200)
            user32.GetWindowTextW(h, text, 200)
            has_title_bar = user32.GetWindowLongW(h, -16) & 0x00C00000 == 0x00C00000
            if text.value == TITLE and user32.IsWindowVisible(h) and has_title_bar:
                found.append(h)
            return True
        user32.EnumWindows(each, 0)
        return found[0] if found else None

    def client_box(h):
        r, p = wintypes.RECT(), wintypes.POINT(0, 0)
        user32.GetClientRect(h, ctypes.byref(r))
        user32.ClientToScreen(h, ctypes.byref(p))
        return p.x, p.y, p.x + r.right, p.y + r.bottom

    def click(x, y):
        user32.SetCursorPos(x, y)
        user32.mouse_event(2, 0, 0, 0, 0)
        user32.mouse_event(4, 0, 0, 0, 0)

    def grab(h, name):
        box = client_box(h)
        shots = []
        for colour in ("#ffffff", "#000000"):
            desk.configure(bg=colour)
            wait(1.5)
            shots.append(ImageGrab.grab(include_layered_windows=True).convert("RGB"))
        shots[0].save(out_dir / f"{name}-over-white.png")
        shots[1].save(out_dir / f"{name}-over-black.png")
        a, b = (s.crop(box) for s in shots)
        diff = ImageChops.difference(a, b)
        r, g, bl = diff.split()
        most = ImageChops.lighter(ImageChops.lighter(r, g), bl)
        mask = most.point(lambda v: 255 if v > 12 else 0)
        share = mask.histogram()[255] / (mask.width * mask.height)
        # The strip left of the cards is always plain window background.
        strip = most.crop((3, mask.height // 3, 9, mask.height * 2 // 3))
        edge = sum(strip.getdata()) / (strip.width * strip.height)
        active = user32.GetForegroundWindow() == h
        print(f"{name:22} see-through area {share:6.1%}  background change {edge:5.1f}/255  active {active}")
        mask.save(out_dir / f"{name}-see-through.png")
        return share, edge

    # The blur needs a graphics card, but whether a pane lets anything through doesn't:
    # the same pane with a plain tint (accent 2) in place of blur (accent 4), over white.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
    import winglass

    def pane_pixel():
        desk.configure(bg="#ffffff")
        pane = winglass._bare_window(desk, "#000000", 1.0, 300, 300, 200, 200)
        hwnd = winglass._top_hwnd(pane)
        winglass._accent(hwnd, 2, winglass._abgr("#000000", 0.3))
        winglass._place(pane, 0, 300, 300, 200, 200)
        wait(2)
        pixel = ImageGrab.grab(include_layered_windows=True).convert("RGB").getpixel((400, 400))
        pane.destroy()
        return pixel

    failures = []

    def check(ok, text):
        if not ok:
            failures.append(text)
            print("   FAILED:", text)

    print("Display adapters:", winglass._adapters(), "| can blur:", winglass.can_blur())

    for theme in ("dark", "light"):
        for mode in ("solid", "fade", "frosted"):
            settings.parent.mkdir(parents=True, exist_ok=True)
            settings.write_text(json.dumps({"theme": theme, "glass_mode": mode, "glass_opacity": 30}))
            proc = subprocess.Popen(app)
            try:
                h, end = None, time.time() + 90
                while h is None and time.time() < end:
                    wait(0.5)
                    h = find_window()
                if h is None:
                    check(False, f"{theme} {mode}: the window did not open")
                    continue
                user32.SetWindowPos(h, 0, 40, 10, 0, 0, 0x0001 | 0x0004)
                wait(1)
                box = client_box(h)
                click(box[0] + 150, box[1] - 12)            # its title bar, to make it active
                wait(1 if mode != "frosted" else 5)         # so a look that changes late is caught
                name = f"{theme}-{mode}"
                share, edge = grab(h, name)
                if mode == "solid":
                    check(share < 0.01, f"{name}: something shows through")
                elif mode == "fade":
                    check(share > 0.9, f"{name}: the desktop does not show through")
                else:
                    check(edge > 12, f"{name}: the desktop does not show through the background")
                    if theme == "dark":
                        check(share < 0.6, f"{name}: the desktop shows through the cards too")
                    else:                               # the cards are glass as well
                        check(share > 0.4, f"{name}: the desktop does not show through the cards")
                if mode != "solid":
                    for vk in (0x11, 0x10, 0x30):
                        user32.keybd_event(vk, 0, 0, 0)
                    wait(0.15)
                    for vk in (0x30, 0x10, 0x11):
                        user32.keybd_event(vk, 0, 2, 0)
                    share, _ = grab(h, f"{name}-then-ctrl-shift-0")
                    check(share < 0.01, f"{name}: Ctrl+Shift+0 did not make it solid")
            finally:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
                wait(1)
    pixel = pane_pixel()                 # last, because it can bring other windows in front of desk
    print("Pane over white:", pixel)
    check(min(pixel) > 90, "the pane lets nothing through")
    print("\nLooks:", "PASSED" if not failures else f"{len(failures)} FAILED")
    return 1 if failures else 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    args, app = sys.argv[1:], []
    if "--" in args:
        i = args.index("--")
        args, app = args[:i], args[i + 1:]
    if len(args) == 4 and args[0] == "samples":
        return samples(args[1], args[2], Path(args[3]))
    if len(args) == 4 and args[0] == "convert" and app:
        return convert(Path(args[1]).resolve(), args[2], Path(args[3]).resolve(), app)
    if len(args) == 2 and args[0] == "looks" and app:
        return looks(Path(args[1]), app)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
