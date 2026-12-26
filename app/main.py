"""
TranPose Studio
================
A local Windows desktop app that:
  1. Repairs non-seekable / index-broken .webm recordings and
     converts them into a clean, fully-seekable .mp4 with no audio
     distortion.
  2. Optionally generates a local transcript (.srt + .txt) using
     Whisper, accelerated on your NPU/GPU when available.

Video encoding, audio encoding, and transcript generation are three
independent checklist items — each can be turned on or off on its
own, and each shows its own live status.

Nothing is uploaded anywhere — everything runs on this machine via
ffmpeg + (optionally) faster-whisper / OpenVINO.

Editions: Lite (free) and Pro (paid) are built from this one file; see
edition.py for what each can do. Lite shows Pro's options too, locked.

Run with:  python app/main.py   (set TRANPOSE_EDITION=pro to try Pro from source)
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, str(Path(__file__).resolve().parent))
import converter  # noqa: E402
import edition  # noqa: E402
import paths  # noqa: E402
import selftest  # noqa: E402
import settings as app_settings  # noqa: E402
import transcriber  # noqa: E402
import winglass  # noqa: E402
from theme import AeroButton, GradientLabel, RainbowProgressBar, RoundedCard, StatusChip, ThemeManager, ToggleTile  # noqa: E402
from splash import SplashScreen  # noqa: E402

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD  # type: ignore
    _HAS_DND = True
except ImportError:
    _HAS_DND = False


APP_TITLE = edition.app_name()
MODEL_SIZES = list(edition.ALL_MODEL_SIZES)
DEVICE_CHOICES = list(edition.ALL_DEVICES)
LICENCE_RECHECK_MS = 6 * 60 * 60 * 1000     # quiet licence re-check while the app stays open


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_TITLE)
        # Made first, because the licence and the window look may log while starting.
        self.msg_queue: "queue.Queue[tuple[str, object]]" = queue.Queue()

        self.settings = app_settings.Settings(paths.user_data_dir())
        saved_theme = self.settings.get("theme")
        self.theme = ThemeManager(root, mode=saved_theme if saved_theme in ("light", "dark") else None)
        self.theme.subscribe(self._on_theme_changed)
        self.glass = winglass.TkGlass(root, self.theme, log=lambda t: self.msg_queue.put(("log", t)),
                                      on_force_solid=self._force_solid)
        self.license = None
        self._has_video = True
        self._has_audio = True
        self._last_ok: dict = {}
        self._raw_widgets: list[tuple[tk.Widget, str]] = []  # (widget, kind) needing manual re-theming

        self.input_path: str | None = None
        self.output_dir: str | None = None
        self.worker: threading.Thread | None = None
        self.cancel_event: threading.Event | None = None
        self.proc_handle: converter.ProcHandle | None = None

        self._set_window_icon()
        self._build_ui()
        self._size_window_to_content()
        self.root.after(100, self._poll_queue)
        self.root.bind_all("<Control-KeyPress>", self._on_ctrl_key, add="+")
        self.root.after(50, lambda: self.glass.apply(self.settings.get("glass_mode"),
                                                     self.settings.get("glass_opacity")))

        if not converter.check_ffmpeg_available():
            messagebox.showwarning(
                "ffmpeg not found",
                "ffmpeg / ffprobe were not found on your PATH.\n\n"
                "Install it (e.g. `winget install ffmpeg`) and restart this app.",
            )

    def _size_window_to_content(self):
        """Sizes the window to fit everything the UI actually needs —
        computed from the built widgets rather than a guessed constant —
        and sets that as the minimum size too. This is what guarantees
        the log console (the last, expanding section) can never be
        resized away: the window simply can't get small enough to hide
        it. Clamped to the screen size so the app doesn't open larger
        than the display, with a graceful floor on very small screens."""
        self.root.update_idletasks()
        req_w = max(680, self.root.winfo_reqwidth())
        req_h = self.root.winfo_reqheight()
        screen_h = self.root.winfo_screenheight()
        min_h = min(req_h, max(600, screen_h - 80))
        self.root.minsize(req_w, min_h)
        start_h = min(req_h, screen_h - 80)
        self.root.geometry(f"{req_w}x{start_h}")

    # ------------------------------------------------------ icon/theme ----
    def _set_window_icon(self):
        icon_path = paths.find_icon_png_for(edition.EDITION)
        if not icon_path:
            return
        try:
            self._icon_full = tk.PhotoImage(file=str(icon_path))
            self.root.iconphoto(True, self._icon_full)
        except tk.TclError:
            self._icon_full = None

    def _header_logo_image(self) -> tk.PhotoImage | None:
        icon_path = paths.find_icon_png_for(edition.EDITION)
        if not icon_path:
            return None
        try:
            img = tk.PhotoImage(file=str(icon_path))
            factor = max(1, img.width() // 36)
            return img.subsample(factor, factor)
        except tk.TclError:
            return None

    def _on_theme_changed(self, colors: dict):
        self.root.configure(bg=colors["window_bg"])
        for widget, kind in self._raw_widgets:
            try:
                if kind == "card":
                    widget.configure(bg=colors["card_bg"], highlightbackground=colors["card_border"],
                                      highlightcolor=colors["card_border"])
                elif kind == "muted_label":
                    widget.configure(bg=colors["card_bg"], fg=colors["fg_muted"])
                elif kind == "drop":
                    widget.configure(bg=colors["input_bg"], fg=colors["fg_muted"],
                                      highlightbackground=colors["input_border"])
                elif kind == "console":
                    widget.configure(bg=colors["console_bg"], fg=colors["console_fg"],
                                      insertbackground=colors["console_fg"])
                elif kind == "chip":
                    widget.set_colors(colors)
                elif kind == "progress":
                    widget.set_colors(colors)
                elif kind == "aero":
                    widget.set_colors(colors)
                elif kind == "header":
                    widget.configure(bg=colors["window_bg"])
            except tk.TclError:
                pass
        self._update_toggle_buttons()
        if hasattr(self, "glass"):
            self.glass.on_theme_changed()

    # ---------------------------------------------------------- UI ----
    def _build_ui(self):
        c = self.theme.colors

        # ---- header: logo, title, theme toggle -------------------------
        header = ttk.Frame(self.root, style="Header.TFrame", padding=(16, 16, 16, 4))
        header.pack(fill="x")

        logo_img = self._header_logo_image()
        if logo_img is not None:
            self._logo_img_ref = logo_img  # keep alive
            logo_lbl = tk.Label(header, image=logo_img, bg=c["window_bg"], bd=0)
            logo_lbl.grid(row=0, column=0, rowspan=2, padx=(0, 10), sticky="n")
            self._raw_widgets.append((logo_lbl, "header"))

        self.title_lbl = GradientLabel(header, APP_TITLE, self.theme.colors, font=("Segoe UI Semibold", 17))
        self.title_lbl.grid(row=0, column=1, sticky="w")
        self._raw_widgets.append((self.title_lbl, "aero"))
        ttk.Label(header, text="Repair broken recordings, transcode, and transcribe — fully offline.",
                  style="Subtitle.TLabel").grid(row=1, column=1, sticky="w")

        toggle_frame = ttk.Frame(header, style="Header.TFrame")
        toggle_frame.grid(row=0, column=2, rowspan=2, sticky="e", padx=(10, 0))
        header.columnconfigure(1, weight=1)
        self.light_btn = AeroButton(toggle_frame, self.theme.colors, text="☀ Light", kind="secondary",
                                     width=76, height=28, font=("Segoe UI", 9), pill=True,
                                     command=lambda: self._set_theme("light"))
        self.dark_btn = AeroButton(toggle_frame, self.theme.colors, text="🌙 Dark", kind="secondary",
                                    width=76, height=28, font=("Segoe UI", 9), pill=True,
                                    command=lambda: self._set_theme("dark"))
        self.light_btn.grid(row=0, column=0)
        self.dark_btn.grid(row=0, column=1, padx=(6, 0))
        self.look_btn = AeroButton(toggle_frame, self.theme.colors, text="✨ Look", kind="secondary",
                                   width=76, height=28, font=("Segoe UI", 9), pill=True,
                                   command=self._open_look_window)
        self.look_btn.grid(row=0, column=2, padx=(6, 0))
        self.manual_btn = AeroButton(toggle_frame, self.theme.colors, text="📖 Manual", kind="secondary",
                                     width=76, height=28, font=("Segoe UI", 9), pill=True,
                                     command=self._open_manual)
        self.manual_btn.grid(row=1, column=0, pady=(6, 0))
        self.pro_btn = AeroButton(toggle_frame, self.theme.colors, text="⭐ Get Pro", kind="accent",
                                  width=158, height=28, font=("Segoe UI Semibold", 9), pill=True,
                                  command=self._on_pro_button)
        self.pro_btn.grid(row=1, column=1, columnspan=2, sticky="e", padx=(6, 0), pady=(6, 0))
        for b in (self.light_btn, self.dark_btn, self.look_btn, self.manual_btn, self.pro_btn):
            self._raw_widgets.append((b, "aero"))
        self._update_toggle_buttons()

        # ---- card 1: input file -----------------------------------------
        what = "a video or audio file" if edition.is_pro() else "a WebM recording"
        outer, inner = self._make_card("1. Choose your video or audio file" if edition.is_pro()
                                       else "1. Choose your WebM recording")
        drop_text = f"Drag & drop {what} here\n(or click Browse)" if _HAS_DND \
            else f"Click Browse to choose {what}\n(install tkinterdnd2 for drag & drop)"
        self.drop_label = tk.Label(inner, text=drop_text, height=4, bd=0,
                                    highlightthickness=1, font=("Segoe UI", 9))
        self.drop_label.pack(fill="x", pady=(0, 10))
        self._raw_widgets.append((self.drop_label, "drop"))

        if _HAS_DND:
            self.drop_label.drop_target_register(DND_FILES)
            self.drop_label.dnd_bind("<<Drop>>", self._on_drop)

        btn_row = ttk.Frame(inner, style="Card.TFrame")
        btn_row.pack(fill="x")
        self.browse_btn = AeroButton(btn_row, self.theme.colors, text="Browse...", kind="secondary",
                                      width=90, height=30, bg_key="card_bg", command=self._browse_file)
        self.browse_btn.pack(side="left")
        self._raw_widgets.append((self.browse_btn, "aero"))
        self.file_label = tk.Label(btn_row, text="No file selected", bd=0, font=("Segoe UI", 9))
        self.file_label.pack(side="left", padx=10)
        self._raw_widgets.append((self.file_label, "muted_label"))

        # ---- card 2: checklist -------------------------------------------
        outer2, inner2 = self._make_card("2. Choose what to do — each tile runs fully independently"
                                         if edition.is_pro() else "2. Choose what to do")

        self.do_video = tk.BooleanVar(value=True)
        self.do_audio = tk.BooleanVar(value=True)
        self.make_transcript = tk.BooleanVar(value=True)

        tiles_row = ttk.Frame(inner2, style="Card.TFrame")
        tiles_row.pack(fill="x", pady=(0, 4))
        for col in range(3):
            tiles_row.columnconfigure(col, weight=1, uniform="tiles")

        col_video = ttk.Frame(tiles_row, style="Card.TFrame")
        col_video.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.tile_video = ToggleTile(col_video, self.theme.colors, icon="🎬", label="Encode video",
                                      variable=self.do_video, command=self._on_video_toggle, height=58)
        self.tile_video.pack(fill="x")
        self.chip_video = StatusChip(col_video, self.theme.colors, width=1)
        self.chip_video.pack(fill="x", pady=(4, 0))

        col_audio = ttk.Frame(tiles_row, style="Card.TFrame")
        col_audio.grid(row=0, column=1, sticky="nsew", padx=6)
        self.tile_audio = ToggleTile(col_audio, self.theme.colors, icon="🎧", label="Encode audio",
                                      variable=self.do_audio, command=self._on_audio_toggle, height=58)
        self.tile_audio.pack(fill="x")
        self.chip_audio = StatusChip(col_audio, self.theme.colors, width=1)
        self.chip_audio.pack(fill="x", pady=(4, 0))

        col_trans = ttk.Frame(tiles_row, style="Card.TFrame")
        col_trans.grid(row=0, column=2, sticky="nsew", padx=(6, 0))
        self.tile_transcript = ToggleTile(col_trans, self.theme.colors, icon="📝", label="Transcript",
                                           variable=self.make_transcript, command=self._on_transcript_toggle,
                                           height=58)
        self.tile_transcript.pack(fill="x")
        self.chip_transcript = StatusChip(col_trans, self.theme.colors, width=1)
        self.chip_transcript.pack(fill="x", pady=(4, 0))

        for chip in (self.chip_video, self.chip_audio, self.chip_transcript):
            chip.set_state("pending")
            self._raw_widgets.append((chip, "chip"))
        for tile in (self.tile_video, self.tile_audio, self.tile_transcript):
            self._raw_widgets.append((tile, "aero"))

        self.caption_video = self._caption(inner2, self._gate_texts()["video"])
        video_sub = ttk.Frame(inner2, style="Card.TFrame", padding=(4, 0, 0, 8))
        video_sub.pack(fill="x")
        self.reencode_video = tk.BooleanVar(value=True)
        self.reencode_cb = ttk.Checkbutton(video_sub, text="Re-encode to H.264 (recommended for compatibility)",
                                            variable=self.reencode_video)
        self.reencode_cb.pack(anchor="w")

        self.caption_audio = self._caption(inner2, self._gate_texts()["audio"])
        audio_sub = ttk.Frame(inner2, style="Card.TFrame", padding=(4, 0, 0, 8))
        audio_sub.pack(fill="x")
        ttk.Label(audio_sub, text="Quality:", style="CardMuted.TLabel").grid(row=0, column=0, sticky="w")
        self.audio_mode = tk.StringVar(value="aac_hq")
        self.audio_combo = ttk.Combobox(audio_sub, textvariable=self.audio_mode, state="readonly",
                                         values=list(converter.AUDIO_MODES.keys()), width=16)
        self.audio_combo.grid(row=0, column=1, sticky="w", padx=(8, 8))
        self.audio_desc = ttk.Label(audio_sub, text=converter.AUDIO_MODES["aac_hq"], style="CardMuted.TLabel")
        self.audio_desc.grid(row=0, column=2, sticky="w")
        self.audio_combo.bind("<<ComboboxSelected>>", lambda e: self._on_locked_pick(
            self.audio_mode, "audio_mode", after=lambda: self.audio_desc.config(
                text=converter.AUDIO_MODES[edition.value_from_label(self.audio_mode.get())])))

        self.caption_transcript = self._caption(
            inner2, "Local Whisper transcript from the audio — works even with both tiles above off.")
        trans_sub = ttk.Frame(inner2, style="Card.TFrame", padding=(4, 0, 0, 4))
        trans_sub.pack(fill="x")
        ttk.Label(trans_sub, text="Model:", style="CardMuted.TLabel").grid(row=0, column=0, sticky="w")
        self.model_size = tk.StringVar(value="base")
        self.model_combo = ttk.Combobox(trans_sub, textvariable=self.model_size, state="readonly",
                                         values=MODEL_SIZES, width=16)
        self.model_combo.grid(row=0, column=1, sticky="w", padx=(8, 16))
        ttk.Label(trans_sub, text="Device:", style="CardMuted.TLabel").grid(row=0, column=2, sticky="w")
        self.device = tk.StringVar(value=edition.default_device(self._gate()))
        self.device_combo = ttk.Combobox(trans_sub, textvariable=self.device, state="readonly",
                                          values=DEVICE_CHOICES, width=18)
        self.device_combo.grid(row=0, column=3, sticky="w", padx=(8, 0))
        ttk.Label(trans_sub, text="Language:", style="CardMuted.TLabel").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.language = tk.StringVar(
            value="English" if edition.can_choose_language(self._gate()) else edition.AUTO_DETECT_LANGUAGE)
        self.language_combo = ttk.Combobox(trans_sub, textvariable=self.language, state="readonly",
                                            values=list(transcriber.LANGUAGES.keys()), width=22)
        self.language_combo.grid(row=1, column=1, columnspan=3, sticky="w", padx=(8, 0), pady=(6, 0))
        self.model_combo.bind("<<ComboboxSelected>>", lambda e: self._on_locked_pick(self.model_size, "model"))
        self.device_combo.bind("<<ComboboxSelected>>", lambda e: self._on_locked_pick(self.device, "device"))
        self.language_combo.bind("<<ComboboxSelected>>",
                                 lambda e: self._on_locked_pick(self.language, "language"))
        for var in (self.audio_mode, self.model_size, self.device, self.language):
            self._last_ok[str(var)] = var.get()
        self.help_label = ttk.Label(inner2, text=self._gate_texts()["help"],
                                    style="CardMuted.TLabel", font=("Segoe UI", 8), wraplength=520)
        self.help_label.pack(anchor="w", padx=(4, 0), pady=(0, 2))

        # Remembers each tile's default (capable-file) caption so it can be
        # restored after _set_capability() temporarily swaps it out for a
        # "no video/audio track" notice.
        self._default_captions = {
            "video": self.caption_video["text"] if self.caption_video else "",
            "audio": self.caption_audio["text"] if self.caption_audio else "",
            "transcript": self.caption_transcript["text"] if self.caption_transcript else "",
        }
        self._refresh_gating()

        # ---- card 3: output folder ---------------------------------------
        outer3, inner3 = self._make_card("3. Output folder")
        out_row = ttk.Frame(inner3, style="Card.TFrame")
        out_row.pack(fill="x")
        self.out_label = tk.Label(out_row, text="(same folder as input, by default)", bd=0, font=("Segoe UI", 9))
        self.out_label.pack(side="left")
        self._raw_widgets.append((self.out_label, "muted_label"))
        self.choose_out_btn = AeroButton(out_row, self.theme.colors, text="Choose...", kind="secondary",
                                          width=90, height=30, bg_key="card_bg", command=self._browse_out_dir)
        self.choose_out_btn.pack(side="right")
        self._raw_widgets.append((self.choose_out_btn, "aero"))

        # ---- run / stop / status -----------------------------------------
        action_frame = ttk.Frame(self.root, style="Window.TFrame", padding=(16, 4, 16, 4))
        action_frame.pack(fill="x")

        btn_row2 = ttk.Frame(action_frame, style="Window.TFrame")
        btn_row2.pack(fill="x")
        self.run_btn = AeroButton(btn_row2, self.theme.colors, text="Convert", kind="accent",
                                   width=160, height=42, font=("Segoe UI Semibold", 11),
                                   pill=True, command=self._start)
        self.run_btn.pack(side="left", fill="x", expand=True)
        self.stop_btn = AeroButton(btn_row2, self.theme.colors, text="Stop", kind="danger",
                                    width=100, height=42, font=("Segoe UI Semibold", 10),
                                    pill=True, command=self._stop)
        self.stop_btn.configure(state="disabled")
        self.stop_btn.pack(side="left", padx=(8, 0))
        self._raw_widgets.append((self.run_btn, "aero"))
        self._raw_widgets.append((self.stop_btn, "aero"))

        status_row = ttk.Frame(action_frame, style="Window.TFrame")
        status_row.pack(fill="x", pady=(8, 4))
        ttk.Label(status_row, text="Status:", style="Subtitle.TLabel").pack(side="left")
        self.overall_chip = StatusChip(status_row, self.theme.colors, width=140, bg_key="window_bg")
        self.overall_chip.pack(side="left", padx=(8, 0))
        self._raw_widgets.append((self.overall_chip, "chip"))
        self.overall_chip.set_state("pending")

        self.progress = RainbowProgressBar(action_frame, self.theme.colors, height=22)
        self.progress.pack(fill="x", pady=(4, 10))
        self._raw_widgets.append((self.progress, "progress"))

        # ---- log console ----------------------------------------------------
        log_outer, log_inner = self._make_card("Log", pady_bottom=16)
        self.log = tk.Text(log_inner, height=9, bd=0, font=("Consolas", 9), wrap="word",
                            highlightthickness=0, state="disabled")
        self.log.pack(fill="both", expand=True)
        self._raw_widgets.append((self.log, "console"))

        # Apply initial colors to everything just built.
        self._on_theme_changed(self.theme.colors)

    def _caption(self, parent, text: str) -> ttk.Label:
        lbl = ttk.Label(parent, text=text, style="CardMuted.TLabel", font=("Segoe UI", 8), wraplength=560)
        lbl.pack(anchor="w", padx=(4, 0), pady=(0, 6))
        return lbl

    def _make_card(self, title_text: str | None, pady_bottom: int = 0):
        card = RoundedCard(self.root, self.theme.colors)
        card.pack(fill="both" if pady_bottom else "x", expand=bool(pady_bottom),
                   padx=16, pady=(0, 12 + pady_bottom))
        self._raw_widgets.append((card, "aero"))
        inner = card.inner
        if title_text:
            ttk.Label(inner, text=title_text, style="CardHeading.TLabel").pack(anchor="w", pady=(0, 8))
        return card, inner

    def _set_theme(self, mode: str):
        self.theme.apply(mode)
        self.settings.set("theme", mode)

    def _update_toggle_buttons(self):
        if not hasattr(self, "light_btn"):
            return
        light_active = self.theme.mode == "light"
        self.light_btn.configure(kind="accent" if light_active else "secondary")
        self.dark_btn.configure(kind="accent" if not light_active else "secondary")

    # ------------------------------------------------------- toggles ----
    def _on_video_toggle(self):
        self._link_tracks(self.do_video, self.do_audio, self.tile_audio)
        state = "normal" if self.do_video.get() else "disabled"
        self.reencode_cb.configure(state=state)
        self._sync_audio_combo_state()

    def _on_audio_toggle(self):
        self._link_tracks(self.do_audio, self.do_video, self.tile_video)
        self._sync_audio_combo_state()
        state = "normal" if self.do_video.get() else "disabled"
        self.reencode_cb.configure(state=state)

    def _sync_audio_combo_state(self):
        state = "readonly" if self.do_audio.get() else "disabled"
        self.audio_combo.configure(state=state)

    def _link_tracks(self, changed: tk.BooleanVar, other: tk.BooleanVar, other_tile) -> None:
        """Lite keeps video and audio together when the file has both
        (audio-only and silent output are Pro), so the two tiles move as one."""
        if edition.can_split_video_and_audio(self._gate()):
            return
        if self._has_video and self._has_audio and other.get() != changed.get():
            other.set(changed.get())
            try:
                other_tile.refresh()
            except Exception:  # noqa: BLE001
                pass

    def _on_transcript_toggle(self):
        state = "readonly" if self.make_transcript.get() else "disabled"
        self.model_combo.configure(state=state)
        self.device_combo.configure(state=state)
        self.language_combo.configure(state=state)

    # ------------------------------------------------------- actions ----
    def _on_drop(self, event):
        path = event.data.strip("{}")
        self._set_input(path)

    def _browse_file(self):
        if not edition.is_pro(self._gate()):
            path = filedialog.askopenfilename(filetypes=[
                ("WebM recordings", "*.webm"),
                ("Other video and audio files (Pro)", "*.mp4 *.mkv *.mov *.avi *.flv *.wmv *.m4v *.ts "
                                                      "*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.wma"),
                ("All files", "*.*"),
            ])
            if path:
                self._set_input(path)
            return
        path = filedialog.askopenfilename(filetypes=[
            ("Media files", "*.webm *.mp4 *.mkv *.mov *.avi *.flv *.wmv *.m4v *.ts "
                             "*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.wma"),
            ("Video files", "*.webm *.mp4 *.mkv *.mov *.avi *.flv *.wmv *.m4v *.ts"),
            ("Audio files", "*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.wma"),
            ("All files", "*.*"),
        ])
        if path:
            self._set_input(path)

    def _set_input(self, path: str):
        if Path(path).suffix.lower() not in edition.input_extensions(self._gate()):
            self._offer_pro("input")
            return
        self.input_path = path
        self.file_label.config(text=Path(path).name)
        self.drop_label.config(text=f"Selected:\n{Path(path).name}")

        # Best-effort: detect whether this file actually has a video
        # and/or audio track, and disable checklist items that don't
        # apply (e.g. "Encode video" for a plain .mp3) rather than let
        # the user pick something that will just fail at conversion time.
        video_present, audio_present = True, True
        if converter.check_ffmpeg_available():
            try:
                info = converter.probe(path)
                video_present = info.video_codec is not None
                audio_present = info.audio_codec is not None
            except Exception:
                pass  # leave both enabled — worst case ffmpeg reports the real error later
        self._set_capability(video_present, audio_present)

    def _set_capability(self, video_present: bool, audio_present: bool):
        """Enables/disables checklist items based on what streams the
        selected file actually has, restoring the normal state when a
        capable file is picked again."""
        self._has_video, self._has_audio = video_present, audio_present
        if video_present:
            self.tile_video.configure(state="normal")
            if self.caption_video:
                self.caption_video.configure(text=self._default_captions["video"])
            self._on_video_toggle()
        else:
            self.do_video.set(False)
            self.tile_video.configure(state="disabled")
            self.tile_video.refresh()
            self.reencode_cb.configure(state="disabled")
            if self.caption_video:
                self.caption_video.configure(text="No video track detected in this file — nothing to encode.")

        if audio_present:
            self.tile_audio.configure(state="normal")
            self.tile_transcript.configure(state="normal")
            if self.caption_audio:
                self.caption_audio.configure(text=self._default_captions["audio"])
            if self.caption_transcript:
                self.caption_transcript.configure(text=self._default_captions["transcript"])
            self._sync_audio_combo_state()
            self._on_transcript_toggle()
            if video_present and self.do_video.get() != self.do_audio.get():
                self._link_tracks(self.do_video, self.do_audio, self.tile_audio)
                self._sync_audio_combo_state()
        else:
            self.do_audio.set(False)
            self.make_transcript.set(False)
            self.tile_audio.configure(state="disabled")
            self.tile_audio.refresh()
            self.tile_transcript.configure(state="disabled")
            self.tile_transcript.refresh()
            self.audio_combo.configure(state="disabled")
            self.model_combo.configure(state="disabled")
            self.device_combo.configure(state="disabled")
            self.language_combo.configure(state="disabled")
            if self.caption_audio:
                self.caption_audio.configure(text="No audio track detected in this file — nothing to encode.")
            if self.caption_transcript:
                self.caption_transcript.configure(text="No audio track detected — transcription isn't possible.")

    def _browse_out_dir(self):
        d = filedialog.askdirectory()
        if d:
            self.output_dir = d
            self.out_label.config(text=d)

    def _log(self, text: str):
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _start(self):
        if not self.input_path:
            messagebox.showerror(APP_TITLE, "Please choose a video or audio file first.")
            return
        if not (self.do_video.get() or self.do_audio.get() or self.make_transcript.get()):
            messagebox.showerror(APP_TITLE, "Select at least one task: encode video, encode audio, "
                                             "or generate a transcript.")
            return
        if not converter.check_ffmpeg_available():
            messagebox.showerror(APP_TITLE, "ffmpeg was not found on PATH. Install it and restart.")
            return
        if self.worker and self.worker.is_alive():
            return
        job = edition.Job(
            input_path=self.input_path, do_video=self.do_video.get(), do_audio=self.do_audio.get(),
            do_transcript=self.make_transcript.get(), audio_mode=self._val(self.audio_mode),
            model_size=self._val(self.model_size), device=self._val(self.device),
            language=self._val(self.language), has_video=self._has_video, has_audio=self._has_audio)
        check = edition.check_job(job, self._gate())
        if not check.ok:
            self._offer_pro(check.locked[0], message=check.message(self._gate()))
            return

        self.cancel_event = threading.Event()
        self.proc_handle = converter.ProcHandle()

        self.run_btn.config(state="disabled", text="Working...")
        self.stop_btn.config(state="normal", text="Stop")
        self.overall_chip.set_state("working")
        self.progress.set_progress(0)
        self.progress.start()
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")

        for chip, enabled in ((self.chip_video, self.do_video.get()),
                               (self.chip_audio, self.do_audio.get()),
                               (self.chip_transcript, self.make_transcript.get())):
            chip.set_state("pending" if enabled else "skipped")

        self.worker = threading.Thread(target=self._work, daemon=True)
        self.worker.start()

    def _stop(self):
        if not self.worker or not self.worker.is_alive() or not self.cancel_event:
            return
        self.msg_queue.put(("log", "Stop requested — cancelling..."))
        self.cancel_event.set()
        # Kills the ffmpeg subprocess immediately, if one is currently
        # running, regardless of what the worker thread is doing.
        # Transcription (no subprocess) stops cooperatively at the next
        # checkpoint instead — see transcriber.py.
        if self.proc_handle:
            self.proc_handle.kill()
        self.stop_btn.config(state="disabled", text="Stopping...")

    def _work(self):
        wav_path: Path | None = None
        do_video = self.do_video.get()
        do_audio = self.do_audio.get()
        do_transcript = self.make_transcript.get()
        try:
            in_path = Path(self.input_path)
            out_dir = Path(self.output_dir) if self.output_dir else in_path.parent

            def on_progress(pct, line):
                self.msg_queue.put(("progress", (pct, line)))

            produced_media = None
            if do_video or do_audio:
                # Independent inclusion: whichever of video/audio isn't
                # selected is genuinely dropped from the output (-vn/-an
                # in converter.py), not merely left un-re-encoded. That
                # also decides the output container: video-only or
                # video+audio both stay .mp4; audio-only picks a
                # matching audio container for the chosen quality mode.
                if do_video:
                    ext = ".mp4"
                else:
                    ext = converter.AUDIO_ONLY_EXTENSION[self._val(self.audio_mode)]
                out_media = out_dir / f"{in_path.stem}_fixed{ext}"

                self.msg_queue.put(("item", ("video", "working" if do_video else "skipped")))
                self.msg_queue.put(("item", ("audio", "working" if do_audio else "skipped")))
                self.msg_queue.put(("log", f"Converting {in_path.name} -> {out_media.name} ..."))
                converter.repair_and_convert(
                    str(in_path), str(out_media),
                    audio_mode=self._val(self.audio_mode),
                    force_video_reencode=self.reencode_video.get(),
                    include_video=do_video,
                    include_audio=do_audio,
                    on_progress=on_progress,
                    cancel_event=self.cancel_event,
                    proc_handle=self.proc_handle,
                )
                self.msg_queue.put(("item", ("video", "done" if do_video else "skipped")))
                self.msg_queue.put(("item", ("audio", "done" if do_audio else "skipped")))
                self.msg_queue.put(("log", f"✅ Ready: {out_media}"))
                self.msg_queue.put(("progress", (100, "conversion complete")))
                produced_media = out_media
            else:
                self.msg_queue.put(("log", "Skipping video/audio encoding (not selected)."))
                self.msg_queue.put(("item", ("video", "skipped")))
                self.msg_queue.put(("item", ("audio", "skipped")))

            produced_srt = produced_txt = None
            if do_transcript:
                self.msg_queue.put(("item", ("transcript", "working")))
                self.msg_queue.put(("progress", (0, "starting transcription")))
                wav_path = out_dir / f"{in_path.stem}__temp_audio.wav"
                self.msg_queue.put(("log", "Extracting audio for transcription..."))
                converter.extract_audio_for_transcription(
                    str(in_path), str(wav_path),
                    cancel_event=self.cancel_event,
                    proc_handle=self.proc_handle,
                )

                base = str(out_dir / in_path.stem)
                srt_path, txt_path, used_device = transcriber.transcribe(
                    str(wav_path), base,
                    model_size=self._val(self.model_size),
                    device=self._val(self.device),
                    on_progress=on_progress,
                    cancel_event=self.cancel_event,
                    language=transcriber.LANGUAGES.get(self._val(self.language)),
                )
                try:
                    wav_path.unlink()
                except OSError:
                    pass

                self.msg_queue.put(("item", ("transcript", "done")))
                self.msg_queue.put(("log", f"✅ Transcript ready ({used_device}): {srt_path}, {txt_path}"))
                self.msg_queue.put(("progress", (100, "transcript complete")))
                produced_srt, produced_txt = srt_path, txt_path
            else:
                self.msg_queue.put(("item", ("transcript", "skipped")))

            summary_lines = []
            if produced_media:
                summary_lines.append(str(produced_media))
            if produced_srt:
                summary_lines.append(f"{produced_srt}\n{produced_txt}")
            self.msg_queue.put(("done", "\n".join(summary_lines) or "Nothing was selected to run."))
        except (converter.ConversionCancelled, transcriber.TranscriptionCancelled):
            if wav_path is not None:
                try:
                    wav_path.unlink(missing_ok=True)
                except OSError:
                    pass
            self.msg_queue.put(("cancelled", None))
        except Exception as e:  # noqa: BLE001
            self.msg_queue.put(("error", str(e)))

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.msg_queue.get_nowait()
                if kind == "log":
                    self._log(str(payload))
                elif kind == "item":
                    name, state = payload
                    {"video": self.chip_video, "audio": self.chip_audio,
                     "transcript": self.chip_transcript}[name].set_state(state)
                elif kind == "progress":
                    pct, line = payload
                    if pct >= 0:
                        self.progress.set_progress(pct)
                    if line:
                        self._log(line)
                elif kind == "done":
                    self._finish(success=True)
                    messagebox.showinfo(APP_TITLE, f"Done!\nSaved:\n{payload}")
                elif kind == "cancelled":
                    self._finish(success=False)
                    self.overall_chip.set_state("stopped")
                    for chip in (self.chip_video, self.chip_audio, self.chip_transcript):
                        if chip._state == "working":
                            chip.set_state("stopped")
                    self._log("⏹ Cancelled by user.")
                elif kind == "error":
                    self._finish(success=False)
                    self.overall_chip.set_state("error")
                    for chip in (self.chip_video, self.chip_audio, self.chip_transcript):
                        if chip._state == "working":
                            chip.set_state("error")
                    self._log(f"❌ ERROR: {payload}")
                    messagebox.showerror(APP_TITLE, str(payload))
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _finish(self, success: bool):
        self.run_btn.config(state="normal", text="Convert")
        self.stop_btn.config(state="disabled", text="Stop")
        self.progress.stop()
        self.progress.set_progress(100 if success else self.progress._pct)
        if success:
            self.overall_chip.set_state("done")


    # ------------------------------------------------- editions & Pro ----
    def _licensed(self) -> bool:
        lic = getattr(self, "license", None)
        if lic is None:
            return False
        return False

    def _gate(self) -> str:
        """The edition whose rules apply right now: Pro needs an active licence,
        and until then it works exactly like Lite."""
        if edition.is_pro() and self._licensed():
            return edition.PRO
        return edition.LITE

    @staticmethod
    def _val(var: tk.StringVar) -> str:
        return edition.value_from_label(var.get())

    def _gate_texts(self) -> dict:
        """Help texts that follow the rules in force: the original wording when
        Pro is active, Lite's wording otherwise (also in an unlicensed Pro)."""
        if self._gate() == edition.PRO:
            return {
                "video": "Video track in the output. Off = audio-only output.",
                "audio": "Audio track in the output at the quality below. Off = silent output.",
                "help": ("'auto' picks NPU > NVIDIA GPU > Intel GPU > CPU, whichever this PC "
                         "actually supports. More languages will be added over time — \"Auto-detect\" "
                         "works today for any of them."),
            }
        return {
            "video": "Video track in the output. Lite keeps video and sound together (audio-only output is in Pro).",
            "audio": "Audio track in the output as AAC. Turn both tiles off to make only a transcript.",
            "help": ("Lite transcribes on the CPU with the tiny and base models and detects the language "
                     "by itself. Larger models, NPU/GPU speed and choosing the language are in Pro."),
        }

    def _refresh_gating(self):
        g = self._gate()
        texts = self._gate_texts()
        if getattr(self, "help_label", None) is not None:
            self.help_label.configure(text=texts["help"])
        if getattr(self, "_default_captions", None) is not None:
            self._default_captions["video"] = texts["video"]
            self._default_captions["audio"] = texts["audio"]
            if self.caption_video and self._has_video:
                self.caption_video.configure(text=texts["video"])
            if self.caption_audio and self._has_audio:
                self.caption_audio.configure(text=texts["audio"])
        self.audio_combo.configure(values=[edition.label_for(v, edition.audio_modes(g))
                                           for v in edition.ALL_AUDIO_MODES])
        self.model_combo.configure(values=[edition.label_for(v, edition.model_sizes(g)) for v in MODEL_SIZES])
        self.device_combo.configure(values=[edition.label_for(v, edition.devices(g)) for v in DEVICE_CHOICES])
        langs = list(transcriber.LANGUAGES.keys())
        if edition.can_choose_language(g):
            self.language_combo.configure(values=langs)
        else:
            self.language_combo.configure(values=[l if l == edition.AUTO_DETECT_LANGUAGE else l + edition.LOCK_SUFFIX
                                                  for l in langs])
            self.language.set(edition.AUTO_DETECT_LANGUAGE)
        # Anything now out of reach goes back to what this edition allows.
        if self._val(self.audio_mode) not in edition.audio_modes(g):
            self.audio_mode.set("aac_hq")
        if self._val(self.model_size) not in edition.model_sizes(g):
            self.model_size.set("base")
        if self._val(self.device) not in edition.devices(g):
            self.device.set(edition.default_device(g))
        self.audio_desc.config(text=converter.AUDIO_MODES[self._val(self.audio_mode)])
        for var in (self.audio_mode, self.model_size, self.device, self.language):
            self._last_ok[str(var)] = var.get()
        if edition.is_pro() and g == edition.PRO:
            self.pro_btn.configure(text="⭐ Pro licence")
        elif edition.is_pro():
            self.pro_btn.configure(text="🔑 Activate Pro")
        else:
            self.pro_btn.configure(text="⭐ Get Pro")

    def _on_locked_pick(self, var: tk.StringVar, feature: str, after=None):
        if edition.is_locked_label(var.get()):
            var.set(self._last_ok.get(str(var), ""))
            self._offer_pro(feature)
        else:
            self._last_ok[str(var)] = var.get()
        if after:
            after()

    def _offer_pro(self, feature: str, message: str | None = None):
        what = edition.FEATURE_TEXT.get(feature, "this")
        text = message or f"TranPose Studio Pro adds {what}."
        if edition.is_pro():
            if messagebox.askyesno(APP_TITLE, text + "\n\nEnter your licence key now?"):
                self._open_licence_window()
        elif messagebox.askyesno(APP_TITLE, text + "\n\nOpen the TranPose Studio Pro page?"):
            webbrowser.open(edition.PRO_URL)

    def _on_pro_button(self):
        if edition.is_pro():
            self._open_licence_window()
        else:
            webbrowser.open(edition.PRO_URL)

    def _open_licence_window(self):
        return


    # ------------------------------------------------------- help ----
    def _open_manual(self):
        pdf = paths.find_manual_pdf(edition.EDITION)
        if not pdf:
            messagebox.showinfo(APP_TITLE, "The user manual isn't in this copy. You can get it from the "
                                           "TranPose Studio page.")
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(pdf))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(pdf)])
            else:
                webbrowser.open(pdf.as_uri())
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP_TITLE, f"Couldn't open the manual: {e}")

    # ------------------------------------------------- window look ----
    def _on_ctrl_key(self, event):
        if winglass.is_force_solid_key(event.keysym, event.keycode, event.state):
            self._force_solid()
            return "break"
        return None

    def _force_solid(self):
        self._set_look("solid")
        self._log("Window look set to Solid (Ctrl+Shift+0).")

    def _set_look(self, mode: str | None = None, opacity: int | None = None):
        if mode is not None:
            self.settings.set("glass_mode", winglass.normalise_mode(mode))
        if opacity is not None:
            self.settings.set("glass_opacity", int(opacity))
        shown = self.glass.apply(self.settings.get("glass_mode"), self.settings.get("glass_opacity"))
        if getattr(self, "_look_var", None) is not None:
            try:
                self._look_var.set(self.settings.get("glass_mode"))
                self._look_note.configure(text=self.glass.notice or self._look_hint(shown))
            except tk.TclError:
                pass
        return shown

    @staticmethod
    def _look_hint(shown: str) -> str:
        return {"frosted": "The window background is frosted glass. Cards and text stay solid.",
                "fade": "The whole window fades. The slider stops where text is still readable.",
                "solid": "A normal window."}.get(shown, "")

    def _open_look_window(self):
        if getattr(self, "_look_win", None) is not None and self._look_win.winfo_exists():
            self._look_win.lift()
            return
        c = self.theme.colors
        win = tk.Toplevel(self.root)
        self._look_win = win
        win.title("Window look")
        win.configure(bg=c["card_bg"])
        win.resizable(False, False)
        win.transient(self.root)
        body = ttk.Frame(win, style="Card.TFrame", padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Window look", style="CardHeading.TLabel").pack(anchor="w", pady=(0, 8))
        self._look_var = tk.StringVar(value=self.settings.get("glass_mode"))
        for mode in winglass.MODES:
            label = winglass.MODE_LABELS[mode]
            if mode == "frosted" and not winglass.frosted_supported():
                label += " (Windows 10 or 11 only)"
            rb = ttk.Radiobutton(body, text=label, value=mode, variable=self._look_var,
                                 command=lambda: self._set_look(self._look_var.get()))
            rb.pack(anchor="w", pady=1)
        ttk.Label(body, text="See-through amount (left = more see-through):",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(10, 2))
        scale = ttk.Scale(body, from_=0, to=100, orient="horizontal", length=280,
                          value=self.settings.get("glass_opacity"),
                          command=lambda v: self._set_look(opacity=int(float(v))))
        scale.pack(anchor="w")
        self._look_note = ttk.Label(body, text="", style="CardMuted.TLabel", wraplength=300, justify="left")
        self._look_note.pack(anchor="w", pady=(10, 0))
        ttk.Label(body, text="Ctrl+Shift+0 switches back to Solid at any time.",
                  style="CardMuted.TLabel", wraplength=300, justify="left").pack(anchor="w", pady=(6, 0))
        self._look_note.configure(text=self.glass.notice or self._look_hint(self.glass.mode))

        def closed():
            self._look_var = None
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", closed)


def main():
    root = TkinterDnD.Tk() if _HAS_DND else tk.Tk()
    root.withdraw()  # build fully hidden, then reveal once the splash finishes

    app = App(root)

    if len(sys.argv) == 4 and sys.argv[1] == selftest.FLAG:
        sys.exit(selftest.run(root, app, sys.argv[2], sys.argv[3]))

    icon_path = paths.find_icon_png_for(edition.EDITION)

    def reveal():
        root.deiconify()
        root.update_idletasks()
        root.lift()
        root.focus_force()

    SplashScreen(
        root, app.theme.colors, icon_path, APP_TITLE,
        subtitle="Initializing...", duration_ms=2600, on_done=reveal,
    )
    root.mainloop()


if __name__ == "__main__":
    main()
