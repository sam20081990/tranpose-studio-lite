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

    def set_window_bg_override(self, c, on_glass=False, cut_cards=False):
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


def test_text_on_light_blurred_glass_is_readable_over_any_desktop():
    import theme

    def luminance(colour):
        parts = [min(v, 255) / 255 for v in colour]
        parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    def rgb(colour):
        return [int(colour[i:i + 2], 16) for i in (1, 3, 5)]

    c = theme.CUT_CARDS
    title = [{**theme.TITLE_ON_TINT["light"], **c}[n] for n in theme.TITLE_ON_TINT["light"]]
    for slider in (0, 60, 100):
        tint = wg.light_tint_for(slider)
        for part, texts in (("window", [(c["fg"], 4.5)] + [(v, 3) for v in title]),
                            ("card", [(c["fg"], 4.5), (c["fg_muted"], 4.5), (c["console_fg"], 4.5)])):
            lift = rgb(wg.light_lift_for(slider, part))[0]
            for desktop in (0, 128, 255):
                glass = [tint * t + (1 - tint) * desktop + lift for t in rgb(wg.GLASS_TINTS["light"])]
                for colour, least in texts:
                    assert (luminance(glass) + 0.05) / (luminance(rgb(colour)) + 0.05) >= least, \
                        (slider, part, desktop, colour)
    assert wg.GLASS_KEYS["light"] not in c.values()


def test_clicks_on_the_glass_reach_the_widget_there():
    class W:
        def __init__(self, box, *children, top=None):
            self.box, self.children, self.events, self.top = box, children, [], top
            for child in children:
                child.top = child.top or self

        def winfo_children(self): return self.children
        def winfo_ismapped(self): return True
        def winfo_rootx(self): return self.box[0]
        def winfo_rooty(self): return self.box[1]
        def winfo_width(self): return self.box[2]
        def winfo_height(self): return self.box[3]
        def winfo_toplevel(self): return self.top
        def focus_force(self): pass
        def event_generate(self, name, **more): self.events.append((name, more.get("x"), more.get("y")))

    class E:
        x_root, y_root = 60, 45

    box = W((50, 40, 100, 20))
    pane = W((0, 0, 500, 500))
    pane.top = pane
    root = W((0, 0, 500, 500), box, pane)
    g = wg.TkGlass(root, FakeTheme(), log=lambda t: None)
    g._hand_back(E, "<ButtonPress-1>")
    E.x_root = 300                              # released outside: still the pressed widget's event
    g._hand_back(E, "<ButtonRelease-1>")
    assert box.events == [("<Enter>", None, None), ("<ButtonPress-1>", 10, 5),
                          ("<ButtonRelease-1>", 250, 5), ("<Leave>", None, None)]
    assert not pane.events


def test_real_graphics():
    assert wg.real_graphics(["NVIDIA GeForce RTX 4070 Laptop GPU"])
    assert wg.real_graphics(["Microsoft Basic Display Adapter", "Intel(R) Arc(TM) Graphics"])
    assert not wg.real_graphics(["Microsoft Hyper-V Video"])
    assert not wg.real_graphics(["Microsoft Basic Display Adapter", ""])
    assert not wg.real_graphics([])
