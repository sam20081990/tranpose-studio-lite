"""See-through window looks for TranPose Studio (both editions).

Same three choices as JobHunter 1.9 and CaptureX 1.2:

  frosted  Windows draws its own frosted glass behind the window: the acrylic
           system backdrop on Windows 11 22H2 and later, the acrylic blur accent on
           Windows 10 1803+ and early Windows 11. The window background turns into
           the glass while the cards, text and buttons stay solid and readable.
           Tk paints every pixel itself, so the glass shows wherever the window
           background is painted pure black (the colour Windows treats as "glass" once
           the frame is extended into the client area). TranPose therefore swaps the
           theme's window background for black while frosted is on. The slider sets
           how strongly the glass is tinted on Windows 10; Windows 11's backdrop has
           a fixed tint. If Windows refuses, the window fades instead.
  fade     The whole window, text included, turns see-through (Tk's -alpha, which is
           Windows' layered-window opacity, and also works on macOS). The slider stops
           at MIN_ALPHA so text stays readable.
  solid    A normal window.

Ctrl+Shift+0 forces Solid at any time (in case a look ever makes the window hard to
read), and the choice is saved like any other.

Every Windows call is best-effort and wrapped, so nothing here can stop the app from
starting. On macOS and Linux, frosted is not offered and falls back to fade.
"""
from __future__ import annotations

import ctypes
import sys

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

MODES = ("frosted", "fade", "solid")
MODE_LABELS = {"frosted": "Frosted glass", "fade": "Fade", "solid": "Solid"}
DEFAULT_MODE = "solid"
DEFAULT_OPACITY = 60          # slider 0..100 (0 = most see-through, 100 = solid)
MIN_ALPHA = 0.45              # the most see-through "fade" goes, so text stays readable
GLASS_KEY = "#000000"         # window background colour Windows turns into glass


# ------------------------------------------------------------------ pure helpers

def alpha_for(opacity_0_100) -> float:
    """Slider value to window opacity for Fade, capped at MIN_ALPHA for readability."""
    try:
        o = max(0, min(100, int(opacity_0_100))) / 100
    except (TypeError, ValueError):
        o = DEFAULT_OPACITY / 100
    return round(MIN_ALPHA + (1 - MIN_ALPHA) * o, 3)


def tint_alpha_for(opacity_0_100, dark: bool) -> float:
    """Slider value to acrylic tint strength for Frosted (Windows 10 accent path).
    Higher slider = denser tint = less desktop showing through."""
    try:
        o = max(0, min(100, int(opacity_0_100))) / 100
    except (TypeError, ValueError):
        o = DEFAULT_OPACITY / 100
    base = 0.35 if dark else 0.45
    return round(base + (0.92 - base) * o, 3)


def normalise_mode(mode) -> str:
    mode = str(mode or "").strip().lower()
    if mode in ("off", "none", "normal"):
        return "solid"
    return mode if mode in MODES else DEFAULT_MODE


def frosted_supported(build: int | None = None) -> bool:
    if not IS_WIN:
        return False
    b = windows_build() if build is None else build
    return b >= 17134            # Windows 10 1803: first build with the acrylic accent


def effective_mode(requested: str, frosted_ok: bool) -> str:
    """What the window can actually show for the requested look."""
    m = normalise_mode(requested)
    if m == "frosted" and not frosted_ok:
        return "fade"
    return m


def windows_build() -> int:
    if not IS_WIN:
        return 0
    try:
        return sys.getwindowsversion().build
    except Exception:
        return 0


def transparency_effects_on() -> bool:
    """Windows' own switch: Settings > Personalisation > Colours > Transparency effects."""
    if not IS_WIN:
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return bool(winreg.QueryValueEx(k, "EnableTransparency")[0])
    except Exception:
        return True


def is_force_solid_key(keysym: str, keycode: int, state: int) -> bool:
    """Ctrl+Shift+0, whatever the keyboard layout reports for Shift+0."""
    ctrl = bool(state & 0x0004)
    shift = bool(state & 0x0001)
    if not (ctrl and shift):
        return False
    return keysym in ("0", "parenright", "equal") or keycode == 48


# ------------------------------------------------------------------ Windows plumbing

if IS_WIN:  # pragma: no cover - exercised on Windows only
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _dwmapi = ctypes.windll.dwmapi

    class _MARGINS(ctypes.Structure):
        _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]

    class _ACCENTPOLICY(ctypes.Structure):
        _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                    ("GradientColor", ctypes.c_uint), ("AnimationId", ctypes.c_int)]

    class _WINCOMPATTRDATA(ctypes.Structure):
        _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.c_void_p), ("SizeOfData", ctypes.c_size_t)]

    _user32.GetParent.restype = wintypes.HWND
    _user32.GetParent.argtypes = [wintypes.HWND]

    def _dwm_int(hwnd, attr, value) -> int:
        v = ctypes.c_int(value)
        return _dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(v), ctypes.sizeof(v))

    def _extend_frame(hwnd, on: bool) -> None:
        m = _MARGINS(-1, -1, -1, -1) if on else _MARGINS(0, 0, 0, 0)
        _dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(m))

    def _accent(hwnd, state, color_abgr=0) -> bool:
        pol = _ACCENTPOLICY(state, 2, color_abgr, 0)
        data = _WINCOMPATTRDATA(19, ctypes.cast(ctypes.pointer(pol), ctypes.c_void_p), ctypes.sizeof(pol))
        return bool(_user32.SetWindowCompositionAttribute(wintypes.HWND(hwnd), ctypes.byref(data)))


def _abgr(hex_color: str, alpha: float) -> int:
    col = hex_color.lstrip("#")
    r, g, b = int(col[0:2], 16), int(col[2:4], 16), int(col[4:6], 16)
    a = int(max(0.0, min(1.0, alpha)) * 255)
    return (a << 24) | (b << 16) | (g << 8) | r


# ------------------------------------------------------------------ Tk adapter

class TkGlass:
    """Applies a look to one Tk root window.

    theme   the app's ThemeManager; frosted asks it to paint the window background
            with GLASS_KEY via theme.set_window_bg_override().
    log     callable for plain-language notes.
    """

    def __init__(self, root, theme, log=print):
        self.root = root
        self.theme = theme
        self.log = log
        self.requested = DEFAULT_MODE
        self.mode = DEFAULT_MODE              # what is showing now
        self.opacity = DEFAULT_OPACITY
        self.backdrop = ""                    # "system-acrylic", "acrylic", "blur" or ""
        self.notice = ""
        self._busy = False                    # guards against re-entry through theme callbacks

    # -- helpers
    def _hwnd(self) -> int:
        if not IS_WIN:
            return 0
        try:
            self.root.update_idletasks()
            return int(_user32.GetParent(self.root.winfo_id()) or 0)
        except Exception:
            return 0

    def _dark(self) -> bool:
        return getattr(self.theme, "mode", "dark") != "light"

    def _set_alpha(self, alpha: float) -> None:
        try:
            self.root.attributes("-alpha", max(MIN_ALPHA, min(1.0, float(alpha))))
        except Exception:
            pass

    def _frosted_on(self) -> bool:
        h = self._hwnd()
        if not h:
            return False
        dark = self._dark()
        try:
            _dwm_int(h, 20, 1 if dark else 0)            # title bar matches the theme
        except Exception:
            pass
        tint = "#0A0C14" if dark else "#F2F0F8"
        try:
            if windows_build() >= 22621:
                _extend_frame(h, True)
                if _dwm_int(h, 38, 3) == 0:              # DWMSBT_TRANSIENTWINDOW = acrylic
                    self.backdrop = "system-acrylic"
                    return True
            for state, kind in ((4, "acrylic"), (3, "blur")):
                if state == 4 and windows_build() < 17134:
                    continue
                if _accent(h, state, _abgr(tint, tint_alpha_for(self.opacity, dark))):
                    _extend_frame(h, True)
                    self.backdrop = kind
                    return True
        except Exception as e:
            self.notice = "Windows refused frosted glass (" + str(e) + ")."
        return False

    def _frosted_off(self) -> None:
        if not self.backdrop:
            return
        h = self._hwnd()
        if h:
            try:
                if self.backdrop == "system-acrylic":
                    _dwm_int(h, 38, 1)                   # DWMSBT_NONE
                else:
                    _accent(h, 0)
                _extend_frame(h, False)
            except Exception:
                pass
        self.backdrop = ""

    # -- public
    def apply(self, mode=None, opacity=None) -> str:
        """Show a look. Returns the look actually showing."""
        if self._busy:
            return self.mode
        self._busy = True
        try:
            return self._apply(mode, opacity)
        finally:
            self._busy = False

    def _apply(self, mode, opacity) -> str:
        if mode is not None:
            self.requested = normalise_mode(mode)
        if opacity is not None:
            try:
                self.opacity = max(0, min(100, int(opacity)))
            except (TypeError, ValueError):
                pass
        self.notice = ""
        want = effective_mode(self.requested, frosted_supported())
        if self.requested == "frosted" and want != "frosted":
            self.notice = "Frosted glass needs Windows 10 (April 2018 update) or later, so the window fades instead."

        if want == "frosted":
            self._set_alpha(1.0)
            self._set_bg_override(GLASS_KEY)
            if self.backdrop and self.backdrop != "system-acrylic":
                h = self._hwnd()           # refresh the tint for the new slider value
                if h:
                    try:
                        tint = "#0A0C14" if self._dark() else "#F2F0F8"
                        _accent(h, 4 if self.backdrop == "acrylic" else 3,
                                _abgr(tint, tint_alpha_for(self.opacity, self._dark())))
                    except Exception:
                        pass
            elif not self.backdrop and not self._frosted_on():
                self._set_bg_override(None)
                want = "fade"
                self.notice = self.notice or "Windows didn't accept frosted glass, so the window fades instead."
            if want == "frosted" and not transparency_effects_on():
                self.notice = ("Windows' Transparency effects switch is off (Settings > Personalisation > "
                               "Colours), so the glass may look solid.")
        else:
            self._frosted_off()
            self._set_bg_override(None)

        if want == "fade":
            self._set_alpha(alpha_for(self.opacity))
        elif want == "solid":
            self._set_alpha(1.0)

        self.mode = want
        if self.notice:
            try:
                self.log(self.notice)
            except Exception:
                pass
        return want

    def force_solid(self) -> str:
        return self.apply("solid")

    def on_theme_changed(self) -> None:
        """Re-apply after light/dark changes, so the glass tint and title bar follow."""
        if self._busy:
            return
        if self.mode == "frosted":
            self._frosted_off()
            self.apply()

    def _set_bg_override(self, colour) -> None:
        setter = getattr(self.theme, "set_window_bg_override", None)
        if setter:
            setter(colour)
