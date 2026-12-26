"""
selftest.py
-----------
"TranPose Studio Lite.exe" --self-test recording.webm output-folder

Runs one real job in the finished app without anyone clicking: it picks the file,
presses Convert, waits, and closes. The log goes to output-folder/self-test.log and
the exit code is 0 only if the job finished. Used to check an installed app before
a release. It goes through the same edition and licence rules as a click does.
"""

from __future__ import annotations

import sys
from pathlib import Path

FLAG = "--self-test"


def run(root, app, input_path: str, out_dir: str) -> int:
    """`app` is main.App. Returns the exit code."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    result = {"code": 1, "text": "The window closed before the job finished."}

    def finish(code: int, text: str):
        result.update(code=code, text=text)
        root.after(0, root.quit)

    # Nobody is there to close a message window, so its text becomes the result.
    box = sys.modules[type(app).__module__].messagebox
    box.showinfo = lambda _title, text: finish(0, text)
    box.showerror = box.showwarning = lambda _title, text: finish(1, text)
    box.askyesno = lambda _title, text: finish(1, text) or False

    def start():
        app._set_input(str(Path(input_path).resolve()))
        if app.input_path:
            app.output_dir = str(out.resolve())
            app._start()

    root.after(500, start)
    root.mainloop()
    log = app.log.get("1.0", "end").strip()
    verdict = "PASSED" if result["code"] == 0 else "FAILED"
    (out / "self-test.log").write_text(f"{log}\n\n{verdict}: {result['text']}\n", encoding="utf-8")
    return result["code"]
