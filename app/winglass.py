"""See-through window looks for TranPose Studio (both editions).

Same three choices as JobHunter 1.9 and CaptureX 1.2:

  frosted  Dark theme on Windows 11 22H2 and later: Windows' own acrylic backdrop behind
           the whole window. Tk's pixels carry no opacity, so Windows adds them to the
           glass: black becomes pure glass, light text stays readable, and dark text
           would vanish. The theme therefore uses light text on glass everywhere.
           Light theme, and older Windows: two windows. The app's background colour is
           cut out of the main window (-transparentcolor), and a second window, the
           pane, sits right behind it and shows through the holes. The cards stay solid.
           Without a graphics card, in battery saver, or with transparency effects off,
           Windows draws a solid block instead of blur while still reporting success.
           So a small test looks at the screen, and without blur the pane is a plain
           see-through tint. The slider sets the pane's tint; Windows 11's own backdrop
           has a fixed one.
  fade     The whole window, text included, turns see-through (Tk's -alpha, which is
           Windows' layered-window opacity, and also works on macOS). The slider stops
           at MIN_ALPHA so text stays readable.
  solid    A normal window.

Ctrl+Shift+0 forces Solid at any time (in case a look ever makes the window hard to
read), and the choice is saved like any other. Windows can keep that key press for
itself (it is an input-language shortcut), so TkGlass also watches the keys directly.

Every Windows call is best-effort and wrapped, so nothing here can stop the app from
starting. On macOS and Linux, frosted is not offered and falls back to fade.
"""
from __future__ import annotations

import ctypes
import sys
import tkinter as tk

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

MODES = ("frosted", "fade", "solid")
MODE_LABELS = {"frosted": "Frosted glass", "fade": "Fade", "solid": "Solid"}
DEFAULT_MODE = "solid"
DEFAULT_OPACITY = 60          # slider 0..100 (0 = most see-through, 100 = solid)
MIN_ALPHA = 0.45              # the most see-through "fade" goes, so text stays readable
# Cut out of the window for Frosted. Next to the theme's own background colours, so the
# soft edges of text blend in, but used by nothing else in the app.
GLASS_KEYS = {"dark": "#0a0710", "light": "#f4f3fa"}
GLASS_TINTS = {"dark": "#0A0C14", "light": "#F2F0F8"}
WATCH_MS = 40                 # how often the pane's place and Ctrl+Shift+0 are checked
BLUR_TEST_MS = 3500           # Windows can take seconds to fall back from blur to a block


# ------------------------------------------------------------------ pure helpers

def alpha_for(opacity_0_100) -> float:
    """Slider value to window opacity for Fade, capped at MIN_ALPHA for readability."""
    try:
        o = max(0, min(100, int(opacity_0_100))) / 100
    except (TypeError, ValueError):
        o = DEFAULT_OPACITY / 100
    return round(MIN_ALPHA + (1 - MIN_ALPHA) * o, 3)


def tint_alpha_for(opacity_0_100, dark: bool) -> float:
    """Slider value to tint strength for Frosted with blur.
    Higher slider = denser tint = less desktop showing through."""
    try:
        o = max(0, min(100, int(opacity_0_100))) / 100
    except (TypeError, ValueError):
        o = DEFAULT_OPACITY / 100
    base = 0.35 if dark else 0.45
    return round(base + (0.92 - base) * o, 3)


def clear_tint_alpha_for(opacity_0_100) -> float:
    """The same for glass without blur, which needs more tint to keep text readable."""
    return round(0.55 + (0.92 - 0.55) * (alpha_for(opacity_0_100) - MIN_ALPHA) / (1 - MIN_ALPHA), 3)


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

    _user32.GetAncestor.restype = wintypes.HWND
    _user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    _user32.GetWindow.restype = wintypes.HWND
    _user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    _user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
    _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    _user32.GetAsyncKeyState.restype = ctypes.c_short
    _user32.GetDC.restype = wintypes.HDC
    _user32.GetDC.argtypes = [wintypes.HWND]
    _user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    ctypes.windll.gdi32.GetPixel.restype = wintypes.COLORREF
    ctypes.windll.gdi32.GetPixel.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]

    def _dwm_int(hwnd, attr, value) -> int:
        v = ctypes.c_int(value)
        return _dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(v), ctypes.sizeof(v))

    def _system_backdrop(hwnd, on: bool) -> bool:
        """Windows 11's acrylic behind the whole window, title bar included."""
        m = _MARGINS(-1, -1, -1, -1) if on else _MARGINS(0, 0, 0, 0)
        _dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(m))
        return _dwm_int(hwnd, 38, 3 if on else 1) == 0           # DWMSBT_TRANSIENTWINDOW or DWMSBT_NONE

    def _accent(hwnd, state, color_abgr=0) -> bool:
        pol = _ACCENTPOLICY(state, 2, color_abgr, 0)
        data = _WINCOMPATTRDATA(19, ctypes.cast(ctypes.pointer(pol), ctypes.c_void_p), ctypes.sizeof(pol))
        return bool(_user32.SetWindowCompositionAttribute(wintypes.HWND(hwnd), ctypes.byref(data)))

    def _top_hwnd(widget) -> int:
        return int(_user32.GetAncestor(widget.winfo_id(), 2) or 0)        # GA_ROOT

    def _screen_pixel(x, y) -> tuple[int, int, int]:
        dc = _user32.GetDC(None)
        try:
            c = ctypes.windll.gdi32.GetPixel(dc, x, y)
        finally:
            _user32.ReleaseDC(None, dc)
        return c & 255, (c >> 8) & 255, (c >> 16) & 255

    def _bare_window(root, bg: str, alpha: float, x: int, y: int, w: int, h: int) -> tk.Toplevel:
        """A window without frame or taskbar button that never takes the focus."""
        win = tk.Toplevel(root, bg=bg)
        win.withdraw()
        win.overrideredirect(True)
        win.geometry(f"{max(1, w)}x{max(1, h)}+{x}+{y}")
        if alpha < 1:
            win.attributes("-alpha", alpha)
        win.update_idletasks()
        hwnd = _top_hwnd(win)
        _user32.SetWindowLongW(hwnd, -20, _user32.GetWindowLongW(hwnd, -20) | 0x08000000 | 0x80)
        return win

    def _place(win, after: int, x: int, y: int, w: int, h: int) -> None:
        _user32.SetWindowPos(_top_hwnd(win), after, x, y, w, h, 0x0010 | 0x0040)   # NOACTIVATE, SHOWWINDOW


def _abgr(hex_color: str, alpha: float) -> int:
    col = hex_color.lstrip("#")
    r, g, b = int(col[0:2], 16), int(col[2:4], 16), int(col[4:6], 16)
    a = int(max(0.0, min(1.0, alpha)) * 255)
    return (a << 24) | (b << 16) | (g << 8) | r


# ------------------------------------------------------------------ Tk adapter

class TkGlass:
    """Applies a look to one Tk root window.

    theme           the app's ThemeManager; frosted asks it to paint the window background
                    in the glass colour via theme.set_window_bg_override().
    log             callable for plain-language notes.
    on_force_solid  called when Ctrl+Shift+0 is held while the window is see-through.
    """

    def __init__(self, root, theme, log=print, on_force_solid=None):
        self.root = root
        self.theme = theme
        self.log = log
        self.on_force_solid = on_force_solid or self.force_solid
        self.requested = DEFAULT_MODE
        self.mode = DEFAULT_MODE              # what is showing now
        self.opacity = DEFAULT_OPACITY
        self.backdrop = ""                    # "system", "clear", "acrylic" or ""
        self.notice = ""
        self._pane = None                     # the window behind the main one
        self._blur_test = ()                  # windows of a running blur test
        self._blur_job = None
        self._bound = False
        self._watching = False
        self._busy = False                    # guards against re-entry through theme callbacks

    # -- helpers
    def _theme_key(self) -> str:
        return "light" if getattr(self.theme, "mode", "dark") == "light" else "dark"

    def _set_alpha(self, alpha: float) -> None:
        try:
            self.root.attributes("-alpha", max(MIN_ALPHA, min(1.0, float(alpha))))
        except Exception:
            pass

    def _client_box(self) -> tuple[int, int, int, int] | None:
        """Where the inside of the main window is, or None while it is hidden or minimised."""
        h = _top_hwnd(self.root)
        if not _user32.IsWindowVisible(h) or _user32.IsIconic(h):
            return None
        r, p = wintypes.RECT(), wintypes.POINT(0, 0)
        _user32.GetClientRect(h, ctypes.byref(r))
        _user32.ClientToScreen(h, ctypes.byref(p))
        return p.x, p.y, r.right, r.bottom

    def _sync_pane(self, event=None) -> None:
        """Keeps the pane exactly behind the main window."""
        if self._pane is None or (event is not None and event.widget is not self.root):
            return
        try:
            box = self._client_box()
            if box is None:
                _user32.ShowWindow(_top_hwnd(self._pane), 0)
            else:
                _place(self._pane, _top_hwnd(self.root), *box)
        except Exception:
            pass

    def _new_pane(self, blur: bool) -> None:
        old, x, y, w, h = self._pane, *(self._client_box() or (0, 0, 1, 1))
        tint = GLASS_TINTS[self._theme_key()]
        if blur:                               # black is what acrylic shows through
            pane = _bare_window(self.root, "#000000", 1.0, x, y, w, h)
        else:
            pane = _bare_window(self.root, tint, clear_tint_alpha_for(self.opacity), x, y, w, h)
        pane.bind("<Button-1>", lambda _e: self.root.focus_force())     # a click on the glass
        self._pane, self.backdrop = pane, "acrylic" if blur else "clear"
        self._tint_pane()
        self._sync_pane()
        if old is not None:
            old.destroy()

    def _tint_pane(self) -> None:
        if self.backdrop == "acrylic":
            key = self._theme_key()
            _accent(_top_hwnd(self._pane), 4,
                    _abgr(GLASS_TINTS[key], tint_alpha_for(self.opacity, key == "dark")))
        elif self.backdrop == "clear":
            self._pane.attributes("-alpha", clear_tint_alpha_for(self.opacity))

    def _frosted_on(self) -> bool:
        key = self._theme_key()
        try:
            _dwm_int(_top_hwnd(self.root), 20, 1 if key == "dark" else 0)     # title bar matches the theme
        except Exception:
            pass
        try:
            if key == "dark" and windows_build() >= 22621 and transparency_effects_on() \
                    and _system_backdrop(_top_hwnd(self.root), True):
                self.backdrop = "system"
                self._set_bg_override("#000000", on_glass=True)
            else:
                self._use_pane()
            self._start_blur_test()
            return True
        except Exception as e:
            self._frosted_off()
            self.notice = "Windows refused frosted glass (" + str(e) + "), so the window fades instead."
            return False

    def _use_pane(self) -> None:
        key = GLASS_KEYS[self._theme_key()]
        self._set_bg_override(key)
        self._new_pane(blur=False)
        self.root.attributes("-transparentcolor", key)
        if not self._bound:
            self._bound = True
            for event in ("<Configure>", "<Map>", "<Unmap>", "<FocusIn>"):
                self.root.bind(event, self._sync_pane, add="+")

    def _frosted_off(self) -> None:
        self._end_blur_test()
        if self.backdrop:
            try:
                if self.backdrop == "system":
                    _system_backdrop(_top_hwnd(self.root), False)
                else:
                    self.root.attributes("-transparentcolor", "")
            except Exception:
                pass
        if self._pane is not None:
            self._pane.destroy()
            self._pane = None
        self.backdrop = ""

    # Two tiny windows: acrylic over white. If white comes through, Windows is blurring.
    def _start_blur_test(self) -> None:
        self._end_blur_test()
        if not transparency_effects_on():
            return
        box = self._client_box()
        if box is None:                        # not open yet
            self._blur_job = self.root.after(500, self._start_blur_test)
            return
        x, y = box[0] + 1, box[1] + 1
        try:
            white = _bare_window(self.root, "#ffffff", 1.0, x, y, 6, 6)
            glass = _bare_window(self.root, "#000000", 1.0, x, y, 6, 6)
            self._blur_test = (white, glass)
            _accent(_top_hwnd(glass), 4, _abgr("#000000", 0.3))
            _place(white, 0, x, y, 6, 6)
            _place(glass, 0, x, y, 6, 6)
            self._blur_job = self.root.after(BLUR_TEST_MS, self._finish_blur_test)
        except Exception:
            self._end_blur_test()

    def _finish_blur_test(self) -> None:
        try:
            box = self._client_box()
            white, glass = self._blur_test
            if box is None:
                self._start_blur_test()
                return
            x, y = box[0] + 1, box[1] + 1      # the window may have moved meanwhile
            _place(white, 0, x, y, 6, 6)
            _place(glass, 0, x, y, 6, 6)
            self._blur_job = self.root.after(150, self._read_blur_test, x + 3, y + 3)
        except Exception:
            self._end_blur_test()

    def _read_blur_test(self, x: int, y: int) -> None:
        if not self._blur_test:
            return
        try:
            blurs = min(_screen_pixel(x, y)) > 90
            self._end_blur_test()
            if blurs and self.backdrop == "clear":
                self._new_pane(blur=True)
            elif not blurs and self.backdrop == "system":
                self._busy = True              # the theme change below calls back into here
                try:
                    self._frosted_off()
                    self._use_pane()
                finally:
                    self._busy = False
        except Exception:
            self._end_blur_test()

    def _end_blur_test(self) -> None:
        if self._blur_job is not None:
            self.root.after_cancel(self._blur_job)
            self._blur_job = None
        for win in self._blur_test:
            win.destroy()
        self._blur_test = ()

    def _watch(self) -> None:
        """Runs while the window is see-through."""
        if self.mode == "solid":
            self._watching = False
            return
        try:
            h = _top_hwnd(self.root)
            if self._pane is not None and _user32.GetWindow(h, 2) != _top_hwnd(self._pane):
                self._sync_pane()              # another window got in between
            if _user32.GetForegroundWindow() == h and all(
                    _user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x11, 0x10, 0x30)):
                self.on_force_solid()
        except Exception:
            pass
        self.root.after(WATCH_MS, self._watch)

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
            if self.backdrop:
                try:
                    self._tint_pane()          # the slider moved
                except Exception:
                    pass
            elif not self._frosted_on():
                want = "fade"
            if want == "frosted" and not transparency_effects_on():
                self.notice = ("Windows' Transparency effects switch is off (Settings > Personalisation > "
                               "Colours), so the glass is clear instead of blurred.")
        if want != "frosted":
            self._frosted_off()
            self._set_bg_override(None)

        if want == "fade":
            self._set_alpha(alpha_for(self.opacity))
        elif want == "solid":
            self._set_alpha(1.0)

        self.mode = want
        if IS_WIN and want != "solid" and not self._watching:
            self._watching = True
            try:
                self._watch()
            except Exception:
                self._watching = False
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

    def _set_bg_override(self, colour, **kwargs) -> None:
        setter = getattr(self.theme, "set_window_bg_override", None)
        if setter:
            setter(colour, **kwargs)
