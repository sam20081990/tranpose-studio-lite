import winglass as wg


def test_alpha_capped_for_readability():
    assert wg.alpha_for(0) == wg.MIN_ALPHA
    assert wg.alpha_for(100) == 1.0
    assert wg.MIN_ALPHA < wg.alpha_for(50) < 1.0
    assert wg.alpha_for(-20) == wg.MIN_ALPHA and wg.alpha_for(500) == 1.0
    assert wg.alpha_for("junk") == wg.alpha_for(wg.DEFAULT_OPACITY)


def test_modes():
    assert wg.normalise_mode("FROSTED") == "frosted"
    assert wg.normalise_mode("off") == "solid"
    assert wg.normalise_mode(None) == "solid"
    assert wg.effective_mode("frosted", False) == "fade"
    assert wg.effective_mode("frosted", True) == "frosted"


def test_force_solid_key():
    ctrl_shift = 0x0004 | 0x0001
    assert wg.is_force_solid_key("parenright", 48, ctrl_shift)     # Windows, US layout
    assert wg.is_force_solid_key("0", 19, ctrl_shift)
    assert not wg.is_force_solid_key("0", 48, 0x0004)              # Ctrl+0 only
    assert not wg.is_force_solid_key("a", 38, ctrl_shift)


class FakeRoot:
    def __init__(self):
        self.attrs = {}

    def attributes(self, name, value):
        self.attrs[name] = value

    def update_idletasks(self):
        pass

    def winfo_id(self):
        return 1


class FakeTheme:
    mode = "dark"

    def __init__(self):
        self.override = None

    def set_window_bg_override(self, c, on_glass=False):
        self.override = c


def test_tk_glass_without_windows_apis():
    root, theme, notes = FakeRoot(), FakeTheme(), []
    g = wg.TkGlass(root, theme, log=notes.append)
    assert g.apply("solid", 60) == "solid" and root.attrs["-alpha"] == 1.0
    assert g.apply("fade", 0) == "fade" and root.attrs["-alpha"] == wg.MIN_ALPHA
    shown = g.apply("frosted", 60)
    if not wg.IS_WIN:
        assert shown == "fade" and theme.override is None and notes   # falls back and says why
    assert g.force_solid() == "solid" and root.attrs["-alpha"] == 1.0 and theme.override is None
    g.on_theme_changed()


def test_tk_glass_survives_a_broken_root():
    class Broken:
        def attributes(self, *a):
            raise RuntimeError("no display")
    g = wg.TkGlass(Broken(), FakeTheme(), log=lambda t: None)
    assert g.apply("fade", 30) == "fade"


def test_glass_colours_are_used_by_nothing_else():
    import theme
    for name, palette in (("dark", theme.DARK), ("light", theme.LIGHT)):
        assert wg.GLASS_KEYS[name] not in [str(v).lower() for v in palette.values()]


def test_text_on_the_glass_is_readable_over_any_desktop():
    import theme

    def rgb(colour):
        return [int(colour[i:i + 2], 16) for i in (1, 3, 5)]

    def luminance(colour):
        parts = [v / 255 for v in colour]
        parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    tint = wg.tint_alpha_for(0)                 # the most see-through setting
    for name, palette in (("dark", theme.DARK), ("light", theme.LIGHT)):
        for desktop in (0, 255):
            glass = [tint * t + (1 - tint) * desktop for t in rgb(wg.GLASS_TINTS[name])]
            for colour, least in [(palette["fg"], 4.5)] + [(v, 3) for v in theme.TITLE_ON_TINT[name].values()]:
                a, b = sorted((luminance(glass), luminance(rgb(colour))), reverse=True)
                assert (a + 0.05) / (b + 0.05) >= least, (name, desktop, colour)


def test_real_graphics():
    assert wg.real_graphics(["NVIDIA GeForce RTX 4070 Laptop GPU"])
    assert wg.real_graphics(["Microsoft Basic Display Adapter", "Intel(R) Arc(TM) Graphics"])
    assert not wg.real_graphics(["Microsoft Hyper-V Video"])
    assert not wg.real_graphics(["Microsoft Basic Display Adapter", ""])
    assert not wg.real_graphics([])
