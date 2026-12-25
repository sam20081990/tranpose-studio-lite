"""
splash.py
---------
A brief (2-3 second) branded intro screen shown when the app starts:
a centered version of the app icon over a generated cyberpunk gradient
+ glow backdrop, sized to roughly a third of the screen.

This is purely cosmetic — it doesn't wait on any real loading (the app
has nothing slow to load at startup), it's just a deliberate branding
beat before the main window appears. Built entirely from stdlib Tkinter
drawing (see theme.draw_cyberpunk_background / load_scaled_photoimage)
so it needs no extra image-processing dependency.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from typing import Callable, Optional

from theme import _lerp_color, draw_cyberpunk_background, draw_glow_text, load_scaled_photoimage


class SplashScreen(tk.Toplevel):
    def __init__(self, parent: tk.Tk, colors: dict, icon_path: Optional[Path], app_title: str,
                 slogan: str = "Your Recordings, Refined.",
                 subtitle: str = "Initializing...", duration_ms: int = 2600,
                 on_done: Optional[Callable[[], None]] = None):
        super().__init__(parent)
        self.overrideredirect(True)
        try:
            self.attributes("-topmost", True)
        except tk.TclError:
            pass

        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        # "30-40% of screen real estate": ~36% of width, ~34% of height,
        # clamped so it stays sane on very small or very large displays.
        w = max(420, min(int(sw * 0.36), 760))
        h = max(300, min(int(sh * 0.34), 560))
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.configure(bg=colors["window_bg"])

        canvas = tk.Canvas(self, width=w, height=h, highlightthickness=0, bd=0, bg=colors["window_bg"])
        canvas.pack(fill="both", expand=True)
        draw_cyberpunk_background(canvas, w, h, colors)

        icon_target = int(min(w, h) * 0.40)
        self._icon_ref = load_scaled_photoimage(icon_path, icon_target) if icon_path else None
        icon_cy = h * 0.40
        if self._icon_ref is not None:
            canvas.create_image(w / 2, icon_cy, image=self._icon_ref)

        canvas.create_text(w / 2, h * 0.70, text=app_title,
                            font=("Segoe UI Semibold", 15), fill=colors["fg"])

        # The slogan is the one deliberately "eye-catchy" element here —
        # neon glow text, italicized, right under the title — everything
        # else on this screen stays understated by comparison so the
        # slogan actually pops instead of competing. Uses the theme's own
        # accent color rather than a fixed neon hue specifically because
        # it already adapts per theme (vivid violet on the light splash's
        # near-white background, bright cyan on the dark splash's near-
        # black one) — a fixed color would read fine in one theme and
        # wash out in the other.
        slogan_color = colors["accent"]
        slogan_glow = _lerp_color(slogan_color, colors["splash_grad_bottom"], 0.55)
        draw_glow_text(canvas, w / 2, h * 0.755, slogan,
                        font=("Segoe UI Semibold", 11, "italic"),
                        fill=slogan_color, glow_color=slogan_glow)

        # Small status text tucked in the bottom-left corner rather than
        # centered under the title — a quiet detail, not a headline.
        canvas.create_text(12, h - 10, text=subtitle, anchor="sw",
                            font=("Segoe UI", 8), fill=colors["fg_muted"])

        if on_done is not None:
            self.after(duration_ms, lambda: self._finish(on_done))

    def _finish(self, on_done: Callable[[], None]):
        try:
            self.destroy()
        finally:
            on_done()
