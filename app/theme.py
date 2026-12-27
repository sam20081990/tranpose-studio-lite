"""
theme.py
--------
Visual system for the app: light & dark palettes, a ttk.Style setup,
and a few small custom widgets tkinter doesn't provide out of the box.

Why 'clam' instead of the native 'vista' theme
-----------------------------------------------
An earlier version of this app based its ttk styling on Windows' native
'vista' theme, on the theory that it would give free native-looking
chrome. In practice 'vista' is an OS-drawn theme that mostly *ignores*
ttk style overrides for background/foreground on Checkbutton and Button
widgets — it draws its own chrome regardless of what colors you
configure. That's what caused two real bugs: checklist item text
becoming unreadable in dark mode (the native checkbox chrome kept
rendering on a light background no matter what we told it), and the
buttons looking "off" (a mix of native flat chrome plus a padding
override that native rendering doesn't expect).

'clam' is a theme ttk fully renders itself in Python/Tcl, so every
color we set is actually honored — in both light and dark mode. To get
back some of the "real Windows control" feel we lost by leaving
'vista' (and to actually resemble the classic Aero look the user
asked for, which 'vista' on modern Windows doesn't produce either —
it renders flat Windows 11 style, not glossy Aero), the primary
buttons in this app are hand-drawn Canvas widgets (AeroButton, below)
with a genuine two-tone glass gradient, a bright top sheen, and
hover/pressed/disabled states — closer to Windows 7 Aero than any
stock ttk theme gets.

Widgets defined here:
  - AeroButton: a Canvas-based button with a glossy vertical gradient
    fill (Aero-style), used for every button in the app so visuals are
    fully self-drawn and never at the mercy of a native theme ignoring
    our colors.
  - RainbowProgressBar: a Canvas-based progress bar with a live,
    animated rainbow fill while work is in progress, plus a readable
    "NN%" label drawn directly on the bar.
  - StatusChip: a small rounded, colored label used to show each
    checklist item's state (Pending / Working / Done / Skipped / ...).
    Its "Working" state now blinks between two strongly-contrasting
    colors (accent vs. track) instead of two near-identical blues, so
    the flash actually reads as a flash in both light and dark mode.

Nothing here talks to ffmpeg/whisper; it's UI-only.
"""

from __future__ import annotations

import colorsys
import sys
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import Callable, Optional

# --------------------------------------------------------------------------
# Palettes
# --------------------------------------------------------------------------
# Modeled on Windows Fluent design tokens for the base surface colors
# (window/card/text), plus a dedicated set of "_grad_top" / "_grad_bottom"
# / "_border" tokens per button kind (accent / danger / secondary) used
# to paint the Aero-glass gradient buttons.

LIGHT = {
    "window_bg": "#f4f3fb",
    "card_bg": "#ffffff",
    "card_border": "#e3ddf5",
    "card_glow_border": "#c9b8f5",
    "fg": "#1a1625",
    "fg_muted": "#635f78",
    "fg_on_accent": "#ffffff",
    "accent": "#7c3aed",
    "accent_hover": "#6d28d9",
    "accent_pressed": "#5b21b6",
    "accent_disabled": "#c9b8f0",
    "danger": "#dc2626",
    "danger_hover": "#b91c1c",
    "danger_disabled": "#f0b4b4",
    "success": "#0f9d58",
    "warning": "#b45309",
    "track": "#e7e2f5",
    # Dedicated soft fill for chip "muted" states (Skipped/Stopped) —
    # deliberately NOT fg_muted or track: fg_muted is dark in light mode
    # (fine for text, too heavy as a chip fill) and track is nearly white
    # here (fine as a subtle background, but disappears as a chip fill
    # against the white card). This sits in between: clearly visible,
    # still reads as "soft/inactive".
    "chip_muted_bg": "#ded6f2",
    # The Working pulse's off-phase needs its own token rather than reusing
    # track: track (#e7e2f5) is nearly white here, so the chip appeared to
    # vanish on every other blink instead of visibly pulsing. Dimmer than
    # solid accent, but still clearly visible against the white card.
    "chip_pulse_off": "#c9b8f0",
    "input_bg": "#ffffff",
    "input_border": "#cfc6e8",
    "console_bg": "#0c0c14",
    "console_fg": "#39ff9c",
    "console_fg_muted": "#7a7a90",
    # --- neon accents used for decorative gradients (title text, splash) ---
    "neon_cyan": "#00d9ff",
    "neon_magenta": "#ff2ec4",
    "neon_violet": "#7c3aed",
    "splash_grad_top": "#eae5fb",
    "splash_grad_bottom": "#ffffff",
    # --- Aero-glass button gradients ---
    "accent_grad_top": "#c4b5fd",
    "accent_grad_bottom": "#7c3aed",
    "accent_border": "#5b21b6",
    "danger_grad_top": "#fca5a5",
    "danger_grad_bottom": "#dc2626",
    "danger_border": "#991b1b",
    "secondary_grad_top": "#ffffff",
    "secondary_grad_bottom": "#e9e4f7",
    "secondary_border": "#c9c0e3",
}

DARK = {
    "window_bg": "#09070f",
    "card_bg": "#13111d",
    "card_border": "#2a2740",
    "card_glow_border": "#4b2f78",
    "fg": "#f2f0fb",
    "fg_muted": "#b2adc9",
    "fg_on_accent": "#04121a",
    "accent": "#00e5ff",
    "accent_hover": "#4ceeff",
    "accent_pressed": "#00b8cc",
    "accent_disabled": "#1f5b66",
    "danger": "#ff3d77",
    "danger_hover": "#ff6d97",
    "danger_disabled": "#7a2d45",
    "success": "#39ff9c",
    "warning": "#ffcc33",
    "track": "#2a2740",
    # See the LIGHT palette's comment above — this equals DARK's existing
    # fg_muted value exactly, so the Skipped/Stopped chip look is unchanged.
    "chip_muted_bg": "#b2adc9",
    # Matches DARK's existing "track" value exactly, so the Working pulse's
    # off-phase (already fine in dark mode) is completely unchanged.
    "chip_pulse_off": "#2a2740",
    "input_bg": "#1b1830",
    "input_border": "#3d3860",
    "console_bg": "#07060d",
    "console_fg": "#39ff9c",
    "console_fg_muted": "#9490ac",
    # --- neon accents used for decorative gradients (title text, splash) ---
    "neon_cyan": "#00e5ff",
    "neon_magenta": "#ff2ec4",
    "neon_violet": "#a855f7",
    "splash_grad_top": "#0a0a16",
    "splash_grad_bottom": "#170a26",
    # --- Aero-glass button gradients ---
    "accent_grad_top": "#7cf6ff",
    "accent_grad_bottom": "#00a6c2",
    "accent_border": "#00707f",
    "danger_grad_top": "#ff9db8",
    "danger_grad_bottom": "#e0154f",
    "danger_border": "#8c0d34",
    "secondary_grad_top": "#4a4666",
    "secondary_grad_bottom": "#242138",
    "secondary_border": "#5a5480",
}

# On Windows' own frosted glass every colour is added to the glass behind it, so dark text
# can't be drawn and bright fills wash out. Buttons become a faint fill, a bright edge and
# white text, like the tiles.
ON_GLASS = {
    "on_glass": True,
    "accent_grad_top": "#003a45",
    "accent_grad_bottom": "#002630",
    "accent_border": "#00e5ff",
    "danger_grad_top": "#451020",
    "danger_grad_bottom": "#300a16",
    "danger_border": "#ff3d77",
    "secondary_grad_top": "#2a2740",
    "secondary_grad_bottom": "#13111d",
}

# Light Frosted cuts the cards out as well, so their text sits on light glass: it is darker
# than usual. Things to click keep a fill of their own. The cut-out places get their colour
# from set_window_bg_override().
CUT_CARDS = {
    "neon_cyan": "#003a5c",
    "neon_magenta": "#78004c",
    "fg": "#14101f",
    "fg_muted": "#353047",
    "card_border": "#c4b8ea",
    "tile_bg": "#f6f3fd",
    "input_bg": "#f6f4fc",
    "input_border": "#a79bcb",
    "track": "#d9d2ee",
    "console_fg": "#0c2417",
    "accent_grad_top": "#8a55f0",
    "accent_grad_bottom": "#7c3aed",
    "danger_grad_top": "#e23c3c",
    "danger_grad_bottom": "#d42222",
    "secondary_grad_top": "#fcfbff",
    "secondary_grad_bottom": "#f1eefb",
    "secondary_border": "#b9aede",
}

# With Frosted's cut-out background, the title and subtitle sit on tinted desktop. These
# stay readable whether that desktop is black or white.
TITLE_ON_TINT = {
    "light": {"neon_cyan": "#004a70", "neon_magenta": "#8a0058", "neon_violet": "#4c1d95"},
    "dark": {"neon_cyan": "#00e5ff", "neon_magenta": "#ffb3e8", "neon_violet": "#dcc2ff"},
}

# NOTE on dark-mode text contrast: DARK["fg_muted"] and DARK["input_border"]
# / DARK["track"] were brightened relative to the earlier version — those
# were the specific tokens driving "hard to read in dark mode" text
# (secondary labels/captions used fg_muted, disabled-looking comboboxes and
# borders used input_border/track), and low-contrast values there is what
# caused the readability complaint as much as the 'vista' issue above did.


# --------------------------------------------------------------------------
# Small color-math helpers, shared by every custom widget below.
# --------------------------------------------------------------------------

def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    hex_color = hex_color.lstrip("#")
    return int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    r = max(0, min(255, int(r)))
    g = max(0, min(255, int(g)))
    b = max(0, min(255, int(b)))
    return f"#{r:02x}{g:02x}{b:02x}"


def _lerp_color(c1_hex: str, c2_hex: str, t: float) -> str:
    r1, g1, b1 = _hex_to_rgb(c1_hex)
    r2, g2, b2 = _hex_to_rgb(c2_hex)
    return _rgb_to_hex(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


def _multi_lerp(stops: list[str], t: float) -> str:
    """Interpolate across N color stops (t in [0,1]) — used for the
    neon gradient title text and the splash-screen glow blobs."""
    if len(stops) == 1:
        return stops[0]
    t = max(0.0, min(1.0, t))
    seg = t * (len(stops) - 1)
    idx = min(int(seg), len(stops) - 2)
    frac = seg - idx
    return _lerp_color(stops[idx], stops[idx + 1], frac)


def _lighten(hex_color: str, amount: float) -> str:
    """amount in [0,1]: 0 = unchanged, 1 = white."""
    return _lerp_color(hex_color, "#ffffff", amount)


def _darken(hex_color: str, amount: float) -> str:
    return _lerp_color(hex_color, "#000000", amount)


def _desaturate(hex_color: str, amount: float = 0.6) -> str:
    """Blend toward mid-gray — used for the disabled state so it reads
    as 'inactive' regardless of the button's normal hue."""
    return _lerp_color(hex_color, "#8a8a8a", amount)


def _luminance(hex_color: str) -> float:
    r, g, b = _hex_to_rgb(hex_color)

    def lin(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast_ratio(l1: float, l2: float) -> float:
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def readable_text_color(bg_hex: str) -> str:
    """Picks whichever of near-black / near-white has higher WCAG
    contrast against bg_hex, instead of assuming white always reads —
    a mid-brightness fill can actually be more legible with dark text."""
    l = _luminance(bg_hex)
    white_ratio = _contrast_ratio(l, 1.0)
    black_ratio = _contrast_ratio(l, 0.0)
    return "#ffffff" if white_ratio >= black_ratio else "#1a1a1a"


def _round_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float,
                 r: float, **kwargs):
    """Shared rounded-rectangle drawer used by every custom widget below."""
    r = max(0.0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    if r <= 0:
        return canvas.create_rectangle(x1, y1, x2, y2, **kwargs)
    points = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
        x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


def _widget_bg(parent, colors: dict, fallback_key: str) -> str:
    """Best-effort match to the parent's visual background color, so a
    child Canvas's own `bg` blends in (it shows through in the small
    unpainted corner regions of any rounded shape drawn on it). ttk
    widgets (Frame, etc.) don't reliably expose a queryable 'bg' option,
    so this falls back to the given palette key in that case.

    Shared by every custom widget's __init__ AND set_colors below so the
    two can never drift apart — that exact drift (set_colors updating the
    drawn shapes' colors but not the canvas's own bg/highlight colors) is
    what caused stray dark edges/corners to survive a light<->dark theme
    switch: the canvas's actual background stayed stuck at whatever it
    was at construction time (often dark, from the app's initial theme)
    while only the polygons on top of it updated."""
    try:
        if "bg" in parent.keys():
            val = parent["bg"]
            if val:
                return val
    except tk.TclError:
        pass
    return colors.get(fallback_key, colors.get("window_bg", "#f0f0f0"))


def draw_glow_text(canvas: tk.Canvas, x: float, y: float, text: str, font: tuple,
                    fill: str, glow_color: str, glow_spread: int = 1, **kwargs) -> None:
    """Cheap neon 'glow' effect for canvas text: draws the text several
    times at small pixel offsets in a dim glow color, then the crisp
    text on top. There's no real blur available in pure Tkinter — this
    pixel-doubling trick reads as a soft halo at normal viewing size,
    the same spirit as the icon glow in draw_cyberpunk_background."""
    offsets = [(dx, dy) for dx in range(-glow_spread, glow_spread + 1)
               for dy in range(-glow_spread, glow_spread + 1) if dx or dy]
    for dx, dy in offsets:
        canvas.create_text(x + dx, y + dy, text=text, font=font, fill=glow_color, **kwargs)
    canvas.create_text(x, y, text=text, font=font, fill=fill, **kwargs)


def detect_windows_theme() -> str:
    """Best-effort read of the current OS light/dark app theme. Returns
    'light' or 'dark'. On any error (or an OS this doesn't know how to
    ask) this just defaults to 'light' — it's a nicety, not something
    the app depends on. Despite the name (kept for compatibility with
    existing callers), this now also handles macOS.
    """
    if sys.platform == "win32":
        try:
            import winreg  # type: ignore
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return "light" if value else "dark"
        except Exception:
            return "light"

    if sys.platform == "darwin":
        try:
            import subprocess
            # No public Python API for this — `defaults read` is Apple's
            # own documented way to query it. Exits non-zero with no
            # output when the user is in Light mode (there's no
            # "AppsUseLightTheme"-style boolean; Light mode is simply the
            # absence of the "Dark" key), which the try/except handles.
            out = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True, text=True, timeout=2,
            )
            return "dark" if out.returncode == 0 and "dark" in out.stdout.strip().lower() else "light"
        except Exception:
            return "light"

    return "light"


class ThemeManager:
    """Owns the current palette + ttk.Style and knows how to re-skin
    every ttk widget class the app uses when the mode is switched."""

    def __init__(self, root: tk.Tk, mode: Optional[str] = None):
        self.root = root
        self.style = ttk.Style(root)
        # 'clam' is the only stock ttk theme that fully honors color
        # overrides for every widget class we use (see module docstring
        # for why we deliberately don't use 'vista' here). Available
        # everywhere, not just Windows.
        self.style.theme_use("clam")
        self._on_change: list[Callable[[dict], None]] = []
        self._on_glass = False
        self._cut_cards = False
        self._window_bg_override: Optional[str] = None   # set by winglass for Frosted glass
        self.mode = mode or detect_windows_theme()
        self.colors = LIGHT if self.mode == "light" else DARK
        self.apply(self.mode)

    def subscribe(self, callback: Callable[[dict], None]) -> None:
        """Register a callback fired with the new color dict whenever
        the theme changes, so custom (non-ttk) widgets can restyle
        themselves too."""
        self._on_change.append(callback)

    def set_window_bg_override(self, colour: Optional[str], on_glass: bool = False,
                               cut_cards: bool = False) -> None:
        """Paint the window background with `colour` instead of the theme's
        (Frosted glass uses a colour of its own, which it cuts out).
        None restores the theme's own window background. on_glass: the whole
        window is on Windows' own glass, which needs the ON_GLASS colours.
        cut_cards: the cards and the log are cut out too."""
        if (colour, on_glass, cut_cards) == (self._window_bg_override, self._on_glass, self._cut_cards):
            return
        self._cut_cards = cut_cards
        self._on_glass = on_glass
        self._window_bg_override = colour
        self.apply(self.mode)

    def toggle(self) -> None:
        self.apply("dark" if self.mode == "light" else "light")

    def apply(self, mode: str) -> None:
        self.mode = mode
        c = dict(LIGHT if mode == "light" else DARK)
        if self._window_bg_override:
            c["window_bg"] = self._window_bg_override
            c.update(TITLE_ON_TINT["light" if mode == "light" else "dark"])
        if self._on_glass:
            c.update(ON_GLASS)
        if self._cut_cards:
            c.update(CUT_CARDS)
            for name in ("card_bg", "drop_bg", "console_bg"):
                c[name] = self._window_bg_override
        self.colors = c
        s = self.style
        root = self.root

        root.configure(bg=c["window_bg"])

        default_font = ("Segoe UI", 10)
        heading_font = ("Segoe UI Semibold", 11)
        title_font = ("Segoe UI Semibold", 15)

        s.configure(".", font=default_font, background=c["window_bg"], foreground=c["fg"])

        s.configure("Window.TFrame", background=c["window_bg"])
        s.configure("Card.TFrame", background=c["card_bg"])
        s.configure("Card.TLabel", background=c["card_bg"], foreground=c["fg"])
        s.configure("CardMuted.TLabel", background=c["card_bg"], foreground=c["fg_muted"])
        s.configure("CardHeading.TLabel", background=c["card_bg"], foreground=c["fg"], font=heading_font)
        s.configure("Title.TLabel", background=c["window_bg"], foreground=c["fg"], font=title_font)
        s.configure("Subtitle.TLabel", background=c["window_bg"],
                    foreground=c["fg"] if self._window_bg_override else c["fg_muted"])
        s.configure("Header.TFrame", background=c["window_bg"])

        # 'clam' honors these directly, unlike the native theme this app
        # used to use — this is the actual fix for unreadable checklist
        # text in dark mode.
        s.configure("TCheckbutton", background=c["card_bg"], foreground=c["fg"],
                     indicatorcolor=c["input_bg"], indicatormargin=4)
        s.map(
            "TCheckbutton",
            background=[("active", c["card_bg"])],
            foreground=[("disabled", c["fg_muted"])],
            indicatorcolor=[("selected", c["accent"]), ("disabled", c["track"])],
        )

        # Radio buttons and the slider in the "Window look" window.
        s.configure("TRadiobutton", background=c["card_bg"], foreground=c["fg"],
                     indicatorcolor=c["input_bg"], indicatormargin=4)
        s.map(
            "TRadiobutton",
            background=[("active", c["card_bg"])],
            foreground=[("disabled", c["fg_muted"])],
            indicatorcolor=[("selected", c["accent"]), ("disabled", c["track"])],
        )
        s.configure("Horizontal.TScale", background=c["accent"], troughcolor=c["track"],
                     bordercolor=c["input_border"], lightcolor=c["accent"], darkcolor=c["accent"])

        # Without these, 'clam' draws a white field, which hides the dark theme's light text.
        s.configure("TEntry", fieldbackground=c["input_bg"], foreground=c["fg"], insertcolor=c["fg"],
                     bordercolor=c["input_border"], lightcolor=c["input_bg"], darkcolor=c["input_bg"])
        s.configure("TCombobox", fieldbackground=c["input_bg"], background=c["input_bg"],
                     foreground=c["fg"], arrowcolor=c["fg_muted"], bordercolor=c["input_border"],
                     lightcolor=c["input_bg"], darkcolor=c["input_bg"])
        s.map(
            "TCombobox",
            fieldbackground=[("readonly", c["input_bg"]), ("disabled", c["card_bg"])],
            foreground=[("disabled", c["fg_muted"])],
            selectbackground=[("readonly", c["input_bg"])],
            selectforeground=[("readonly", c["fg"])],
        )
        # The dropdown listbox popup isn't a ttk widget — style it via
        # option database so its text is legible in dark mode too.
        root.option_add("*TCombobox*Listbox.background", c["input_bg"])
        root.option_add("*TCombobox*Listbox.foreground", c["fg"])
        root.option_add("*TCombobox*Listbox.selectBackground", c["accent"])
        root.option_add("*TCombobox*Listbox.selectForeground", c["fg_on_accent"])

        for cb in self._on_change:
            cb(c)


# --------------------------------------------------------------------------
# AeroButton — a hand-drawn, glossy two-tone gradient button (Aero-style),
# used for every button in the app instead of ttk.Button. Fully self-
# rendered, so its colors and contrast are never at the mercy of a native
# theme quietly ignoring style overrides.
# --------------------------------------------------------------------------

class AeroButton(tk.Canvas):
    KINDS = ("accent", "danger", "secondary")

    def __init__(self, parent, colors: dict, text: str = "", command: Optional[Callable[[], None]] = None,
                 kind: str = "secondary", width: int = 120, height: int = 34,
                 font: tuple = ("Segoe UI Semibold", 10), expand_text: bool = False, pill: bool = False,
                 bg_key: str = "window_bg", **kwargs):
        self._bg_key = bg_key
        bg = _widget_bg(parent, colors, bg_key)
        # Windows' Tk build can still render a thin default (often black)
        # edge on a Canvas even with highlightthickness=0, unless
        # highlightbackground/highlightcolor are also explicitly matched to
        # the widget's own background — otherwise that edge shows up as a
        # stray dark outline, most visible in light mode where it contrasts
        # against everything else (it's there in dark mode too, just
        # camouflaged since the default edge color is dark).
        super().__init__(parent, width=width, height=height, highlightthickness=0, bd=0, bg=bg,
                          highlightbackground=bg, highlightcolor=bg, **kwargs)
        self.colors = colors
        self._text = text
        self._command = command
        self._kind = kind if kind in self.KINDS else "secondary"
        self._font = font
        self._tk_state = "normal"  # 'normal' or 'disabled'
        self._hover = False
        self._pressed = False
        self._min_w = width
        self._min_h = height
        self._expand_text = expand_text
        self._pill = pill

        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._draw()

    # -- external API, mirrors the subset of ttk.Button.config() this app uses --
    def configure(self, **kwargs):
        redraw = False
        if "text" in kwargs:
            self._text = kwargs.pop("text")
            redraw = True
        if "state" in kwargs:
            self._tk_state = kwargs.pop("state")
            redraw = True
        if "command" in kwargs:
            self._command = kwargs.pop("command")
        if "kind" in kwargs:
            self._kind = kwargs.pop("kind")
            redraw = True
        if kwargs:
            super().configure(**kwargs)
        if redraw:
            self._draw()

    config = configure

    def cget_text(self) -> str:
        return self._text

    def set_colors(self, colors: dict):
        self.colors = colors
        bg = _widget_bg(self.master, colors, self._bg_key)
        self.configure(bg=bg, highlightbackground=bg, highlightcolor=bg)
        self._draw()

    # -- interaction --
    def _on_enter(self, _e):
        if self._tk_state != "disabled":
            self._hover = True
            self.configure(cursor="hand2")
            self._draw()

    def _on_leave(self, _e):
        self._hover = False
        self._pressed = False
        self.configure(cursor="")
        self._draw()

    def _on_press(self, _e):
        if self._tk_state != "disabled":
            self._pressed = True
            self._draw()

    def _on_release(self, e):
        was_pressed = self._pressed
        self._pressed = False
        self._draw()
        if was_pressed and self._tk_state != "disabled" and self._command is not None:
            w, h = self.winfo_width(), self.winfo_height()
            if 0 <= e.x <= w and 0 <= e.y <= h:
                self._command()

    # -- drawing --
    def _resolve_palette(self) -> tuple[str, str, str, str]:
        c = self.colors
        top = c.get(f"{self._kind}_grad_top", c["secondary_grad_top"])
        bottom = c.get(f"{self._kind}_grad_bottom", c["secondary_grad_bottom"])
        border = c.get(f"{self._kind}_border", c["secondary_border"])

        if self._tk_state == "disabled":
            top, bottom, border = _desaturate(top, 0.55), _desaturate(bottom, 0.55), _desaturate(border, 0.4)
        elif self._pressed:
            # Invert the gradient direction to read as "pushed in".
            top, bottom = _darken(bottom, 0.08), _darken(top, 0.08)
        elif self._hover:
            top, bottom = _lighten(top, 0.12), _lighten(bottom, 0.08)

        text_fg = "#ffffff" if c.get("on_glass") else readable_text_color(_lerp_color(top, bottom, 0.55))
        if self._tk_state == "disabled":
            text_fg = _lerp_color(text_fg, bottom, 0.35)
        return top, bottom, border, text_fg

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), self._min_w)
        h = max(self.winfo_height(), self._min_h)
        top, bottom, border, text_fg = self._resolve_palette()
        r = h / 2 if self._pill else min(7, h / 2, w / 2)

        # Base shape + outer border.
        _round_rect(self, 0, 0, w, h, r, fill=border, outline="")
        _round_rect(self, 1, 1, w - 1, h - 1, max(0, r - 1), fill=bottom, outline="")

        # Glossy highlight cap over the top ~50% — the classic Aero
        # two-tone glass look.
        cap_bottom = 1 + max(r, h * 0.5)
        _round_rect(self, 1, 1, w - 1, cap_bottom, max(0, r - 1), fill=top, outline="")

        # A thin bright sheen line near the very top for extra glassiness.
        if not self._pressed:
            sheen = _lighten(top, 0.4)
            self.create_line(1 + r, 3, w - 1 - r, 3, fill=sheen, width=1)

        self.create_text(w / 2, h / 2, text=self._text, fill=text_fg, font=self._font)


# --------------------------------------------------------------------------
# StatusChip — small colored pill used for per-checklist-item state and
# for the overall "Working" indicator. Always renders text at a
# deliberately high-contrast foreground/background pair for its state.
# The "working" pulse blinks between the accent color and the track
# color — two colors with strong contrast in *both* palettes — instead
# of two near-identical blues, which is what made the old pulse nearly
# invisible in dark mode.
# --------------------------------------------------------------------------

class StatusChip(tk.Canvas):
    STATES = {
        # state: (bg key or literal hex, fg literal hex, label)
        "pending": ("track", None, "Pending"),
        "working": ("accent", None, "Working"),
        "done": ("success", None, "Done"),
        "copied": ("warning", None, "Copied (not re-encoded)"),
        "skipped": ("muted", None, "Skipped"),
        "error": ("danger", None, "Error"),
        "stopped": ("muted", None, "Stopped"),
    }

    def __init__(self, parent, colors: dict, bg_key: str = "card_bg", **kwargs):
        self._bg_key = bg_key
        super().__init__(parent, height=22, highlightthickness=0, bd=0, **kwargs)
        self.colors = colors
        self._state = "pending"
        self._pulse_on = True
        self._pulse_job = None
        self.configure(bg=_widget_bg(parent, colors, bg_key))
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def set_colors(self, colors: dict):
        self.colors = colors
        self.configure(bg=_widget_bg(self.master, colors, self._bg_key))
        self._draw()

    def set_state(self, state: str):
        if state not in self.STATES:
            state = "pending"
        self._state = state
        if state == "working":
            self._start_pulse()
        else:
            self._stop_pulse()
        self._draw()

    def _start_pulse(self):
        if self._pulse_job is not None:
            return
        self._pulse_on = True
        self._tick()

    def _tick(self):
        self._pulse_on = not self._pulse_on
        self._draw()
        self._pulse_job = self.after(500, self._tick)

    def _stop_pulse(self):
        if self._pulse_job is not None:
            self.after_cancel(self._pulse_job)
            self._pulse_job = None
        self._pulse_on = True

    def _resolve_bg(self) -> Optional[str]:
        c = self.colors
        if self._state == "pending":
            return None
        if self._state == "working":
            # Big, unambiguous swing between accent and a dedicated pulse-
            # off color — visible as an actual blink in both light and dark
            # palettes. (Plain "track" used to fill this role too, but in
            # light mode track is nearly white — indistinguishable from the
            # card behind it — so the chip appeared to vanish on every
            # other blink instead of visibly pulsing.)
            return c["accent"] if self._pulse_on else c["chip_pulse_off"]
        key, _, _ = self.STATES[self._state]
        if key == "muted":
            return c["chip_muted_bg"]
        return c.get(key, c["chip_muted_bg"])

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 10)
        h = max(self.winfo_height(), 20)
        _, _, label = self.STATES[self._state]
        bg = self._resolve_bg()
        r = h / 2
        if bg and self.colors.get("on_glass"):
            _round_rect(self, 2, 1, w - 2, h - 1, r, fill=_darken(bg, 0.8), outline=bg)
            self.create_text(w / 2, h / 2, text=label, fill="#ffffff", font=("Segoe UI Semibold", 8))
        elif bg:
            _round_rect(self, 2, 1, w - 2, h - 1, r, fill=bg, outline="")
            self.create_text(w / 2, h / 2, text=label, fill=readable_text_color(bg),
                              font=("Segoe UI Semibold", 8))
        else:
            _round_rect(self, 2, 1, w - 2, h - 1, r, fill=self.colors["card_bg"],
                         outline=self.colors["fg_muted"])
            self.create_text(w / 2, h / 2, text=label, fill=self.colors["fg_muted"], font=("Segoe UI", 8))


# --------------------------------------------------------------------------
# RainbowProgressBar — animated, colorful determinate progress bar with a
# readable "NN%" label drawn directly on the bar.
# --------------------------------------------------------------------------

class RainbowProgressBar(tk.Canvas):
    """A rounded progress bar whose filled portion animates through a
    moving rainbow gradient while `active`, so "the app is working" is
    obvious at a glance — plus a percentage readout so progress has an
    actual number attached, not just a bar length to eyeball."""

    def __init__(self, parent, colors: dict, height: int = 22, bg_key: str = "window_bg", **kwargs):
        self._bg_key = bg_key
        super().__init__(parent, height=height, highlightthickness=0, bd=0, **kwargs)
        self.colors = colors
        self._pct = 0.0
        self._hue_offset = 0.0
        self._active = False
        self._anim_job = None
        self.configure(bg=_widget_bg(parent, colors, bg_key))
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def set_colors(self, colors: dict):
        self.colors = colors
        self.configure(bg=_widget_bg(self.master, colors, self._bg_key))
        self._draw()

    def set_progress(self, pct: float):
        self._pct = max(0.0, min(100.0, pct))
        self._draw()

    def start(self):
        if self._active:
            return
        self._active = True
        self._animate()

    def stop(self):
        self._active = False
        if self._anim_job is not None:
            self.after_cancel(self._anim_job)
            self._anim_job = None
        self._draw()

    def _animate(self):
        if not self._active:
            return
        self._hue_offset = (self._hue_offset + 0.012) % 1.0
        self._draw()
        self._anim_job = self.after(40, self._animate)

    def _hue_color(self, x: float, w: float) -> str:
        hue = ((x / max(w, 1)) * 0.85 + self._hue_offset) % 1.0
        rr, gg, bb = colorsys.hsv_to_rgb(hue, 0.75, 0.35 if self.colors.get("on_glass") else 1.0)
        return _rgb_to_hex(rr * 255, gg * 255, bb * 255)

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 10)
        h = max(self.winfo_height(), 10)
        r = h / 2
        c = self.colors

        # Track
        _round_rect(self, 0, 0, w, h, r, fill=c["track"], outline="")

        fill_w = w * (self._pct / 100.0)
        # Representative color at the horizontal midpoint, used to pick a
        # readable text color for the "NN%" label below.
        mid_x = w / 2
        mid_color = c["track"]

        if fill_w >= 1:
            if self._active:
                lead_hue = self._hue_offset % 1.0
                rr, gg, bb = colorsys.hsv_to_rgb(lead_hue, 0.75, 0.35 if self.colors.get("on_glass") else 1.0)
                lead_color = _rgb_to_hex(rr * 255, gg * 255, bb * 255)
                _round_rect(self, 0, 0, fill_w, h, r, fill=lead_color, outline="")

                step = 3
                x = 0.0
                while x < fill_w:
                    seg_w = min(step, fill_w - x)
                    color = self._hue_color(x, w)
                    self.create_rectangle(x, 0, x + seg_w + 0.5, h, fill=color, outline="")
                    x += step

                # Re-round the left edge (strips are drawn as square rectangles).
                bgcolor = self.colors["window_bg"]
                self.create_rectangle(0, 0, r, r, fill=bgcolor, outline="")
                self.create_rectangle(0, h - r, r, h, fill=bgcolor, outline="")
                self.create_arc(0, 0, 2 * r, h, start=90, extent=180, fill=lead_color, outline="")

                if fill_w >= mid_x:
                    mid_color = self._hue_color(mid_x, w)
            else:
                color = c["success"] if self._pct >= 100 else c["accent"]
                if c.get("on_glass"):
                    color = _darken(color, 0.75)
                _round_rect(self, 0, 0, fill_w, h, r, fill=color, outline="")
                if fill_w >= mid_x:
                    mid_color = color

        label = f"{int(round(self._pct))}%"
        font_size = max(8, int(h * 0.5))
        self.create_text(mid_x, h / 2, text=label,
                         fill="#ffffff" if self.colors.get("on_glass") else readable_text_color(mid_color),
                         font=("Segoe UI Semibold", font_size))

    def _round_rect(self, x1, y1, x2, y2, r, **kwargs):
        return _round_rect(self, x1, y1, x2, y2, r, **kwargs)


# --------------------------------------------------------------------------
# RoundedCard — a drop-in replacement for the old flat tk.Frame section
# containers. Draws a real rounded-rect background + border on an internal
# Canvas, with a normal ttk.Frame (`.inner`) packed on top for content —
# so every existing pack()-based layout inside a card keeps working
# unchanged, it just now sits on a rounded, cyberpunk-styled panel.
# --------------------------------------------------------------------------

class RoundedCard(tk.Frame):
    def __init__(self, parent, colors: dict, radius: int = 14, glow: bool = False, **kwargs):
        pbg = parent["bg"] if "bg" in parent.keys() else colors.get("window_bg", "#0a0a14")
        super().__init__(parent, bg=pbg, **kwargs)
        self.colors = colors
        self.radius = radius
        self.glow = glow

        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, bg=pbg)
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)

        self.inner = ttk.Frame(self, style="Card.TFrame", padding=(16, 12))
        self.inner.pack(fill="both", expand=True, padx=2, pady=2)

        # NOTE: self.canvas.lower() would look right here, but tk.Canvas
        # overrides .lower() for canvas-item stacking (Tcl signature
        # "canvas lower tagOrId ?belowThis?", which requires an item arg) —
        # it shadows the generic widget-stacking method from Misc, so
        # calling it with no arguments crashes with a TclError. Calling the
        # Tcl `lower` command directly on the widget path is what actually
        # lowers the *widget* below its sibling (self.inner) in the stack.
        self.canvas.tk.call("lower", self.canvas._w)
        self.bind("<Configure>", lambda e: self._draw())
        self.after(1, self._draw)

    def _draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        self.canvas.configure(width=w, height=h)
        self.canvas.delete("all")
        c = self.colors
        border = c["card_glow_border"] if self.glow else c["card_border"]
        _round_rect(self.canvas, 0, 0, w, h, self.radius, fill=border, outline="")
        _round_rect(self.canvas, 1.5, 1.5, w - 1.5, h - 1.5, max(0, self.radius - 1.5),
                    fill=c["card_bg"], outline="")

    def set_colors(self, colors: dict):
        self.colors = colors
        pbg = colors.get("window_bg", "#0a0a14")
        self.configure(bg=pbg)
        self.canvas.configure(bg=pbg)
        self._draw()


# --------------------------------------------------------------------------
# ToggleTile — an icon + label rounded tile that toggles a BooleanVar on
# click, used for the main "what to do" choices (Encode video / Encode
# audio / Generate transcript) instead of plain checkbutton rows. Selected
# state gets a glowing accent border + tinted fill; hover brightens;
# disabled dims — same interaction language as AeroButton.
# --------------------------------------------------------------------------

class ToggleTile(tk.Canvas):
    def __init__(self, parent, colors: dict, icon: str, label: str, variable: tk.BooleanVar,
                 command: Optional[Callable[[], None]] = None, width: int = 150, height: int = 64,
                 bg_key: str = "card_bg", **kwargs):
        self._bg_key = bg_key
        bg = _widget_bg(parent, colors, bg_key)
        super().__init__(parent, width=width, height=height, highlightthickness=0, bd=0, bg=bg, **kwargs)
        self.colors = colors
        self.icon = icon
        self.label = label
        self.variable = variable
        self.command = command
        self._hover = False
        self._tk_state = "normal"
        self._min_w = width
        self._min_h = height

        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self._draw()

    def configure(self, **kwargs):
        redraw = False
        if "state" in kwargs:
            self._tk_state = kwargs.pop("state")
            redraw = True
        if kwargs:
            super().configure(**kwargs)
        if redraw:
            self._draw()

    config = configure

    def set_colors(self, colors: dict):
        self.colors = colors
        self.configure(bg=_widget_bg(self.master, colors, self._bg_key))
        self._draw()

    def refresh(self):
        """Call after externally changing `variable` (e.g. via
        _set_capability) to repaint the selected/unselected look."""
        self._draw()

    def _on_enter(self, _e):
        if self._tk_state != "disabled":
            self._hover = True
            self.configure(cursor="hand2")
            self._draw()

    def _on_leave(self, _e):
        self._hover = False
        self.configure(cursor="")
        self._draw()

    def _on_click(self, _e):
        if self._tk_state == "disabled":
            return
        self.variable.set(not self.variable.get())
        self._draw()
        if self.command:
            self.command()

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), self._min_w)
        h = max(self.winfo_height(), self._min_h)
        c = self.colors
        tile_bg = c.get("tile_bg", c["card_bg"])
        selected = bool(self.variable.get())
        r = 12

        if self._tk_state == "disabled":
            border, fill, fg, icon_fg, bw = c["card_border"], tile_bg, c["fg_muted"], c["fg_muted"], 1
        elif selected:
            border = c["accent"]
            fill = _lerp_color(tile_bg, c["accent"], 0.24 if self._hover else 0.16)
            fg, icon_fg, bw = c["fg"], c["accent"], 2.5
        else:
            border = c["accent"] if self._hover else c["card_border"]
            fill = _lerp_color(tile_bg, c["fg_muted"], 0.10 if self._hover else 0.0)
            fg, icon_fg, bw = c["fg_muted"], c["fg_muted"], 1

        _round_rect(self, 0, 0, w, h, r, fill=border, outline="")
        _round_rect(self, bw, bw, w - bw, h - bw, max(0, r - bw), fill=fill, outline="")

        self.create_text(w / 2, h * 0.36, text=self.icon, font=("Segoe UI Emoji", 16), fill=icon_fg)
        self.create_text(w / 2, h * 0.74, text=self.label, font=("Segoe UI Semibold", 9), fill=fg)


# --------------------------------------------------------------------------
# GradientLabel — draws text with a neon multi-stop color gradient across
# its characters (cyan -> violet -> magenta by default). Used for the app
# title for a bit of cyberpunk flair; background-only re-themes with the
# palette, the gradient stops are brand colors and stay fixed.
# --------------------------------------------------------------------------

class GradientLabel(tk.Canvas):
    def __init__(self, parent, text: str, colors: dict, stops: Optional[list[str]] = None,
                 font: tuple = ("Segoe UI Semibold", 16), **kwargs):
        bg = parent["bg"] if "bg" in parent.keys() else colors.get("window_bg", "#0a0a14")
        super().__init__(parent, highlightthickness=0, bd=0, bg=bg, **kwargs)
        self.colors = colors
        self.text = text
        self.font = font
        self.stops = stops                    # None = the theme's neon colours
        self._tkfont = tkfont.Font(font=font)
        w = self._tkfont.measure(text) + 4
        h = self._tkfont.metrics("linespace") + 2
        self.configure(width=w, height=h)
        self._draw()

    def set_colors(self, colors: dict):
        self.colors = colors
        bg = colors.get("window_bg", "#0a0a14")
        self.configure(bg=bg)
        self._draw()

    def _draw(self):
        self.delete("all")
        x = 2
        y = self._tkfont.metrics("linespace") / 2 + 1
        n = max(1, len(self.text) - 1)
        c = self.colors
        stops = self.stops or [c.get("neon_cyan", "#00e5ff"), c.get("neon_violet", "#a855f7"),
                               c.get("neon_magenta", "#ff2ec4")]
        for i, ch in enumerate(self.text):
            t = i / n if n else 0.0
            color = _multi_lerp(stops, t)
            self.create_text(x, y, text=ch, font=self.font, fill=color, anchor="w")
            x += self._tkfont.measure(ch)


# --------------------------------------------------------------------------
# Splash-screen helpers — a soft cyberpunk gradient + glow backdrop, and a
# stdlib-only (no Pillow needed) way to scale a PhotoImage to roughly a
# target pixel size using zoom()/subsample(), for the centered app icon.
# --------------------------------------------------------------------------

def draw_cyberpunk_background(canvas: tk.Canvas, w: int, h: int, colors: dict):
    top = colors.get("splash_grad_top", colors["window_bg"])
    bottom = colors.get("splash_grad_bottom", colors["window_bg"])
    step = 2
    y = 0
    while y < h:
        t = y / max(1, h)
        color = _lerp_color(top, bottom, t)
        canvas.create_rectangle(0, y, w, y + step, fill=color, outline="")
        y += step

    glow_specs = [
        (0.24, 0.24, colors.get("neon_cyan", "#00e5ff"), 0.30),
        (0.80, 0.20, colors.get("neon_magenta", "#ff2ec4"), 0.26),
        (0.50, 0.55, colors.get("neon_violet", "#a855f7"), 0.34),
    ]
    base_r = int(min(w, h) * 0.34)
    for cx_frac, cy_frac, glow_color, strength in glow_specs:
        cx, cy = w * cx_frac, h * cy_frac
        rings = 14
        for k in range(rings, 0, -1):
            r = base_r * k / rings
            t = 1 - (k / rings)
            blended = _lerp_color(bottom, glow_color, strength * t)
            canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=blended, outline="")


def load_scaled_photoimage(path, target: int) -> Optional[tk.PhotoImage]:
    """Loads a PNG via plain Tk (no Pillow dependency) and scales it to
    approximately `target` pixels on its longest side using zoom()/
    subsample() — the only resize tools stock Tkinter's PhotoImage has."""
    try:
        img = tk.PhotoImage(file=str(path))
    except tk.TclError:
        return None
    src = max(img.width(), img.height())
    if src <= 0 or target <= 0:
        return img
    best_pair, best_diff = (1, 1), None
    for zoom in range(1, 7):
        for sub in range(1, 17):
            size = src * zoom / sub
            diff = abs(size - target)
            if best_diff is None or diff < best_diff:
                best_diff = diff
                best_pair = (zoom, sub)
    zoom, sub = best_pair
    result = img
    if zoom > 1:
        result = result.zoom(zoom, zoom)
    if sub > 1:
        result = result.subsample(sub, sub)
    return result
