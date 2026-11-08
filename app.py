"""
app.py
Live Looper Pro - main application window.

Layout:
  [0] Getting-started hint banner (first-run guidance, dismissible)
  [1] Hardware routing (input/output device + mount button)
  [2] Transport bar (Play/Stop, Rewind, New Project, Add Track, Import
      Audio, Save/Load Project, Export Mixdown, master volume, Master FX)
      with the global LOOP checkbox and loopback toggles at the bottom.
  [3] Scrollable multi-track timeline: a FROZEN header column (name / arm /
      mute / solo / loop / FX / vol / pan - always visible) next to a
      timeline area that scrolls both ways, topped by a ruler that stays in
      sync with it (click the ruler to seek).
  [4] Debug Center (log, engine, devices, tracks, report, F12 test signal).

Keyboard shortcuts (ignored while typing in a text field):
  Space  - Play / Stop
  R      - Record armed tracks / stop recording
  Home   - Rewind to start
"""

import os
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from audio_engine import AudioEngine
from audio_settings_panel import AudioSettingsPanel
import settings_store
from telemetry import format_status, rtt_text, short_mode, load_color, WARN_LOAD
import latency_core
from track import Track
from waveform_widget import TimelineView, TimelineRuler, TrackStrip, CONTROL_COL_WIDTH
from fx_dialog import FxDialog, MasterFxDialog
import debug_log
import power_plan
from debug_center import DebugCenter
import project_io
from version import APP_NAME, APP_VERSION

TIMELINE_WIDTH_PX = 3000


class LiveLooperApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"{APP_NAME} {APP_VERSION}")
        self.root.geometry("1180x900")
        self.root.configure(bg="#121212")

        self.dlog = debug_log.DebugLog()
        debug_log.install_exception_hooks(self.dlog, root, notify=self._notify_error)
        self._device_rows = []
        self._fx_cost = None
        self.settings = settings_store.load_settings()
        self._applied_settings = dict(self.settings)
        self.engine = AudioEngine(sample_rate=self.settings["sample_rate"],
                                  block_size=self.settings["block_size"], log=self.log)
        self.view = TimelineView(px_per_sec=80.0)
        self.track_strips = {}
        self.current_project_path = None
        self.export_in_progress = False
        self._last_xruns = 0
        self._last_overruns = 0

        self.engine.debug_rt = self.dlog

        self.setup_styles()
        self.build_ui()
        self._draw_load_graph(None)
        self.bind_shortcuts()

        self.root.after(30, self.process_logs)
        self.root.after(60, self.tick_playhead)
        self.root.after(150, self.update_telemetry)
        self.root.after(500, self._refresh_debug_tab)
        self.root.bind("<F12>", lambda e: self.debug_center.toggle_test_bar())

        self.refresh_devices()

    # ------------------------------------------------------------------ #
    def setup_styles(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(".", background="#121212", foreground="#E0E0E0")
        style.configure("TLabelframe", background="#1E1E1E", bordercolor="#333333", borderwidth=1)
        style.configure("TLabelframe.Label", background="#1E1E1E", foreground="#00FF66",
                         font=("Consolas", 10, "bold"))
        style.configure("Action.TButton", background="#00FF66", foreground="#121212",
                         font=("Segoe UI", 10, "bold"), borderwidth=0)
        style.map("Action.TButton", background=[("active", "#00CC52")])
        style.configure("Stop.TButton", background="#FF3333", foreground="#FFFFFF",
                         font=("Segoe UI", 10, "bold"), borderwidth=0)
        style.map("Stop.TButton", background=[("active", "#CC0000")])
        style.configure("Fx.TButton", background="#B266FF", foreground="#121212",
                         font=("Segoe UI", 10, "bold"), borderwidth=0)
        style.map("Fx.TButton", background=[("active", "#9A4DFF")])
        style.configure("Neutral.TButton", background="#333333", foreground="#E0E0E0",
                         font=("Segoe UI", 9), borderwidth=0)
        style.map("Neutral.TButton", background=[("active", "#444444")])
        style.configure("TCombobox", fieldbackground="#2D2D2D", background="#333333",
                         foreground="#E0E0E0", arrowcolor="#E0E0E0")

    # ------------------------------------------------------------------ #
    def build_ui(self):
        self.root.columnconfigure(0, weight=1)
        # Keep at least one full track row (96 px) + ruler + scrollbar visible
        # even on small screens (rc7 fix: the timeline used to shrink to the ruler only).
        self.root.rowconfigure(3, weight=1, minsize=190)

        self._build_hint_banner()
        self._build_hardware_panel()
        self._build_transport_bar()
        self._build_timeline_area()
        self._build_log_panel()

    # ------------------------------------------------------------------ #
    def _build_hint_banner(self):
        """First-run guidance: a single always-visible strip that spells out
        the exact click order a brand-new user needs, since nothing else in
        the UI states the required sequence up front. Dismissible so it
        doesn't get in the way once someone's used the app before."""
        self.hint_frame = tk.Frame(self.root, bg="#0D2B17")
        self.hint_frame.grid(row=0, column=0, sticky="ew")
        self.hint_frame.columnconfigure(0, weight=1)

        text = ("Quick start:  1) Pick an Input + Output device below  \u2192  "
                "2) MOUNT AUDIO ENGINE  \u2192  3) + ADD TRACK  \u2192  "
                "4) tick ARM on that track  \u2192  5) RECORD ARMED to capture audio.")
        lbl = tk.Label(self.hint_frame, text=text, bg="#0D2B17", fg="#8CFFB0",
                        font=("Segoe UI", 9), anchor="w", justify="left", wraplength=1080)
        lbl.grid(row=0, column=0, sticky="ew", padx=12, pady=6)

        def dismiss():
            self.hint_frame.grid_remove()

        ttk.Button(self.hint_frame, text="Got it", style="Neutral.TButton", command=dismiss).grid(
            row=0, column=1, padx=10, pady=6)

    # ------------------------------------------------------------------ #
    def _build_hardware_panel(self):
        self.audio_panel = AudioSettingsPanel(self.root, on_mount=self.toggle_engine,
                                              on_change=self._on_settings_changed, log=self.log,
                                              on_calibrate=self.calibrate_latency)
        self.audio_panel.grid(row=1, column=0, padx=16, pady=8, sticky="ew")
        self.mount_btn = self.audio_panel.mount_btn

    def _on_settings_changed(self):
        """Called when the user changes any audio setting."""
        new = self.audio_panel.get_settings()
        if self.engine.is_active:
            old = self._applied_settings
            keys = [k for k in new if k not in ("record_offset_ms", "calibration")]
            if any(new[k] != old.get(k) for k in keys):
                if messagebox.askyesno(
                        "Change audio settings",
                        "The audio engine is running. Unmount and mount again with the "
                        "new settings now?"):
                    self._unmount()
                    self._mount()
                else:
                    self.audio_panel.apply_settings(old)
                return
        self.settings = new
        settings_store.save_settings(new)

    # ------------------------------------------------------------------ #
    def _build_transport_bar(self):
        bar = ttk.LabelFrame(self.root, text=" [2] TRANSPORT & PROJECT ", padding=12)
        bar.grid(row=2, column=0, padx=16, pady=4, sticky="ew")
        for c in range(8):
            bar.columnconfigure(c, weight=1)

        self.play_btn = ttk.Button(bar, text="\u25B6 PLAY", style="Action.TButton",
                                    command=self.toggle_play, state="disabled")
        self.play_btn.grid(row=0, column=0, sticky="ew", padx=3, pady=3)

        self.rewind_btn = ttk.Button(bar, text="\u23EE REWIND", style="Neutral.TButton",
                                      command=self.rewind, state="disabled")
        self.rewind_btn.grid(row=0, column=1, sticky="ew", padx=3, pady=3)

        self.rec_btn = ttk.Button(bar, text="\u25CF RECORD ARMED", style="Stop.TButton",
                                   command=self.toggle_record, state="disabled")
        self.rec_btn.grid(row=0, column=2, sticky="ew", padx=3, pady=3)

        ttk.Button(bar, text="+ ADD TRACK", command=self.add_empty_track).grid(
            row=0, column=3, sticky="ew", padx=3, pady=3)
        ttk.Button(bar, text="IMPORT AUDIO", command=self.import_audio).grid(
            row=0, column=4, sticky="ew", padx=3, pady=3)
        self.export_btn = ttk.Button(bar, text="EXPORT MIX \u2193", style="Action.TButton",
                                      command=self.export_mix)
        self.export_btn.grid(row=0, column=5, sticky="ew", padx=3, pady=3)
        ttk.Button(bar, text="MASTER FX", style="Fx.TButton", command=self.open_master_fx).grid(
            row=0, column=6, sticky="ew", padx=3, pady=3)
        ttk.Button(bar, text="NEW PROJECT", style="Neutral.TButton", command=self.new_project).grid(
            row=0, column=7, sticky="ew", padx=3, pady=3)

        ttk.Button(bar, text="SAVE PROJECT", command=self.save_project).grid(
            row=1, column=4, sticky="ew", padx=3, pady=3)
        ttk.Button(bar, text="OPEN PROJECT", command=self.load_project).grid(
            row=1, column=5, sticky="ew", padx=3, pady=3)
        ttk.Button(bar, text="ZOOM -", command=lambda: self.view.zoom(0.8)).grid(
            row=1, column=6, sticky="ew", padx=3, pady=3)
        ttk.Button(bar, text="ZOOM +", command=lambda: self.view.zoom(1.25)).grid(
            row=1, column=7, sticky="ew", padx=3, pady=3)

        ttk.Label(bar, text="Master Volume:").grid(row=1, column=0, sticky="w", padx=3)
        self.master_vol = tk.Scale(bar, from_=0.0, to=2.0, resolution=0.01, orient="horizontal",
                                    bg="#1E1E1E", fg="#00FF66", troughcolor="#2A2A2A",
                                    highlightthickness=0, command=self._on_master_vol)
        self.master_vol.set(1.0)
        self.master_vol.grid(row=1, column=1, columnspan=2, sticky="ew", padx=3)

        self.status_lbl = tk.Label(bar, text="ENGINE IDLE", bg="#1E1E1E", fg="#888888",
                                    font=("Segoe UI", 10, "bold"))
        self.status_lbl.grid(row=1, column=3, sticky="ew", padx=3)

        # Bottom row: global loop + the two loopback checkboxes, plus a
        # simple input/output level meter.
        bottom_row = tk.Frame(bar, bg="#121212")
        bottom_row.grid(row=2, column=0, columnspan=8, sticky="ew", pady=(8, 0))

        self.loop_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            bottom_row, text="\u21BB  LOOP ARRANGEMENT (play the whole timeline on repeat)",
            variable=self.loop_var, command=self._on_loop_toggle, bg="#121212",
            activebackground="#121212", selectcolor="#2A2A2A", fg="#00FF66",
            font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 16))

        self.monitor_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            bottom_row, text="\u21AA  INPUT LOOPBACK (always hear live input in the output)",
            variable=self.monitor_var, command=self._on_monitor_toggle, bg="#121212",
            activebackground="#121212", selectcolor="#2A2A2A", fg="#00CFFF",
            font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 16))

        self.rec_output_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            bottom_row, text="\u21A9  OUTPUT LOOPBACK (fold current mix into new recordings)",
            variable=self.rec_output_var, command=self._on_rec_output_toggle, bg="#121212",
            activebackground="#121212", selectcolor="#2A2A2A", fg="#FF9900",
            font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 16))

        # rc10: DC blocker + gentle noise expander on the live input
        self.cleanup_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            bottom_row, text="\u2728 CLEAN INPUT",
            variable=self.cleanup_var, command=self._on_cleanup_toggle, bg="#121212",
            activebackground="#121212", selectcolor="#2A2A2A", fg="#66FF99",
            font=("Segoe UI", 9, "bold")).pack(side="left")

        meter_row = tk.Frame(bar, bg="#121212")
        meter_row.grid(row=3, column=0, columnspan=8, sticky="ew", pady=(6, 0))
        tk.Label(meter_row, text="IN", bg="#121212", fg="#888888", font=("Consolas", 8)).pack(side="left")
        self.in_meter = tk.Canvas(meter_row, width=160, height=10, bg="#0A0A0A", highlightthickness=0)
        self.in_meter.pack(side="left", padx=(4, 16))
        tk.Label(meter_row, text="OUT", bg="#121212", fg="#888888", font=("Consolas", 8)).pack(side="left")
        self.out_meter = tk.Canvas(meter_row, width=160, height=10, bg="#0A0A0A", highlightthickness=0)
        self.out_meter.pack(side="left", padx=4)
        tk.Label(meter_row, text="LOAD", bg="#121212", fg="#888888", font=("Consolas", 8)).pack(side="left", padx=(12, 0))
        self.load_graph = tk.Canvas(meter_row, width=200, height=24, bg="#0A0A0A", highlightthickness=0)
        self.load_graph.pack(side="left", padx=4)
        self.stats_lbl = tk.Label(meter_row, text="engine not mounted", bg="#121212", fg="#666666",
                                   font=("Consolas", 9))
        self.stats_lbl.pack(side="left", padx=10)
        self.rtt_lbl = tk.Label(meter_row, text="", bg="#121212", fg="#888888",
                                font=("Consolas", 10, "bold"))
        self.rtt_lbl.pack(side="left", padx=10)
        self.track_count_lbl = tk.Label(meter_row, text="0 tracks", bg="#121212", fg="#666666",
                                         font=("Consolas", 8))
        self.track_count_lbl.pack(side="right", padx=8)

    def _on_master_vol(self, val):
        self.engine.master_gain = float(val)

    def _on_loop_toggle(self):
        self.engine.set_loop_enabled(self.loop_var.get())

    def _on_cleanup_toggle(self):
        self.engine.input_cleanup_enabled = self.cleanup_var.get()
        self.log("Clean input (DC blocker + noise expander) "
                 + ("ON." if self.cleanup_var.get() else "OFF."), "SYS")

    def _on_monitor_toggle(self):
        self.engine.input_monitor_enabled = self.monitor_var.get()
        state = "ON" if self.monitor_var.get() else "OFF"
        self.log(f"Input loopback monitoring {state}.", "SYS")

    def _on_rec_output_toggle(self):
        self.engine.record_with_output_enabled = self.rec_output_var.get()
        state = "ON" if self.rec_output_var.get() else "OFF"
        self.log(f"Output loopback into recordings {state}.", "SYS")

    def open_master_fx(self):
        MasterFxDialog.open_for_master(self.root, self.engine)

    # ------------------------------------------------------------------ #
    # Keyboard shortcuts
    # ------------------------------------------------------------------ #
    def bind_shortcuts(self):
        self.root.bind_all("<space>", self._shortcut_play)
        self.root.bind_all("r", self._shortcut_record)
        self.root.bind_all("R", self._shortcut_record)
        self.root.bind_all("<Home>", self._shortcut_rewind)

    def _typing_in_entry(self, event):
        widget = event.widget
        return isinstance(widget, (tk.Entry, tk.Text))

    def _shortcut_play(self, event):
        if self._typing_in_entry(event):
            return
        if str(self.play_btn["state"]) != "disabled":
            self.toggle_play()
        return "break"

    def _shortcut_record(self, event):
        if self._typing_in_entry(event):
            return
        if str(self.rec_btn["state"]) != "disabled":
            self.toggle_record()

    def _shortcut_rewind(self, event):
        if self._typing_in_entry(event):
            return
        if str(self.rewind_btn["state"]) != "disabled":
            self.rewind()

    # ------------------------------------------------------------------ #
    # Timeline: frozen header column (never scrolls horizontally) + a
    # waveform area that scrolls both ways, topped by a ruler kept in sync.
    # ------------------------------------------------------------------ #
    def _build_timeline_area(self):
        outer = ttk.LabelFrame(
            self.root,
            text=" [3] TRACKS - TIMELINE (drag clips to line them up, click ruler to seek) ",
            padding=6)
        outer.grid(row=3, column=0, padx=16, pady=4, sticky="nsew")
        outer.rowconfigure(1, weight=1)
        outer.columnconfigure(1, weight=1)

        # Corner spacer above the frozen header column.
        tk.Frame(outer, width=CONTROL_COL_WIDTH, height=28, bg="#121212").grid(
            row=0, column=0, sticky="nsew")

        self.ruler = TimelineRuler(outer, self.view, self.engine.sample_rate, width_px=TIMELINE_WIDTH_PX)
        self.ruler.grid(row=0, column=1, sticky="ew")
        self.ruler.bind("<Button-1>", self._on_ruler_click)
        # rc8: the ruler must rescale when the zoom changes (it did not before).
        self.view.add_listener(self.ruler.redraw)

        # Frozen header column: vertical scroll only.
        self.header_canvas = tk.Canvas(outer, width=CONTROL_COL_WIDTH, bg="#121212", highlightthickness=0)
        self.header_canvas.grid(row=1, column=0, sticky="ns")
        self.header_frame = tk.Frame(self.header_canvas, bg="#121212")
        self.header_canvas.create_window((0, 0), window=self.header_frame, anchor="nw")
        self.header_frame.bind("<Configure>", lambda e: self.header_canvas.configure(
            scrollregion=self.header_canvas.bbox("all")))

        # Waveform area: scrolls both ways.
        self.tracks_canvas = tk.Canvas(outer, bg="#121212", highlightthickness=0)
        self.tracks_canvas.grid(row=1, column=1, sticky="nsew")
        self.tracks_frame = tk.Frame(self.tracks_canvas, bg="#121212")
        self.tracks_canvas.create_window((0, 0), window=self.tracks_frame, anchor="nw")
        self.tracks_frame.bind("<Configure>", lambda e: self.tracks_canvas.configure(
            scrollregion=self.tracks_canvas.bbox("all")))

        # Empty-state placeholder shown until the first track exists.
        self.empty_state_lbl = tk.Label(
            self.tracks_frame, bg="#121212", fg="#555555", font=("Segoe UI", 11),
            text="No tracks yet - click '+ ADD TRACK' or 'IMPORT AUDIO' above to get started.")
        self.empty_state_lbl.pack(pady=40)

        vscroll = ttk.Scrollbar(outer, orient="vertical", command=self._on_vscroll)
        vscroll.grid(row=1, column=2, sticky="ns")
        hscroll = ttk.Scrollbar(outer, orient="horizontal", command=self._on_hscroll)
        hscroll.grid(row=2, column=1, sticky="ew")

        self.tracks_canvas.configure(
            yscrollcommand=lambda a, b: vscroll.set(a, b),
            xscrollcommand=lambda a, b: hscroll.set(a, b))

        for widget in (self.header_canvas, self.tracks_canvas):
            widget.bind("<MouseWheel>", self._on_mousewheel)
            widget.bind("<Button-4>", self._on_mousewheel)
            widget.bind("<Button-5>", self._on_mousewheel)

    def _on_vscroll(self, *args):
        self.header_canvas.yview(*args)
        self.tracks_canvas.yview(*args)

    def _on_hscroll(self, *args):
        self.ruler.xview(*args)
        self.tracks_canvas.xview(*args)

    def _on_mousewheel(self, event):
        if getattr(event, "num", None) == 4:
            delta = -1
        elif getattr(event, "num", None) == 5:
            delta = 1
        else:
            delta = -1 if event.delta > 0 else 1
        self.header_canvas.yview_scroll(delta, "units")
        self.tracks_canvas.yview_scroll(delta, "units")
        return "break"

    def _on_ruler_click(self, event):
        sec = self.ruler.x_to_seconds(event.x)
        self.engine.set_playhead_seconds(sec)
        self.ruler.set_playhead_seconds(sec)

    # ------------------------------------------------------------------ #
    def _build_log_panel(self):
        self.debug_center = DebugCenter(
            self.root, self.dlog, self.engine,
            get_settings=lambda: self.audio_panel.get_settings(),
            get_device_rows=lambda: self._device_rows,
            on_rescan=self._rescan_devices, cost_provider=self._get_fx_cost)
        self.debug_center.grid(row=4, column=0, padx=16, pady=8, sticky="ew")
        self.console = self.debug_center.console

    # ------------------------------------------------------------------ #
    # Logging (every line goes to the ring buffer + logs/looper.log at once)
    # ------------------------------------------------------------------ #
    def log(self, text, prefix="INFO"):
        self.dlog.add(text, prefix)

    def process_logs(self):
        self.debug_center.pump()
        # rc9: ttk returns a Tcl object (not a str) for cget("state"), so the old
        # `== "disabled"` test never matched and the button stayed on RENDERING.
        if not self.export_in_progress and "RENDERING" in str(self.export_btn.cget("text")):
            self.export_btn.config(state="normal", text="EXPORT MIX \u2193")
        self.root.after(30, self.process_logs)

    def _refresh_debug_tab(self):
        try:
            self.debug_center.refresh()
        finally:
            self.root.after(500, self._refresh_debug_tab)

    def _notify_error(self, title, msg):
        try:
            self.root.after(0, lambda: messagebox.showwarning(title, msg))
        except Exception:
            pass

    def _get_fx_cost(self):
        """Per-effect cost in % of a block (quick benchmark, done once)."""
        if self._fx_cost is None:
            try:
                import effects
                c = effects.benchmark_costs(self.engine.sample_rate, self.engine.block_size, reps=60)
                names = {"EQ (5 band)": "eq", "Compressor": "compressor", "Distortion": "distortion",
                         "Delay": "delay", "Reverb": "reverb"}
                self._fx_cost = {names[k]: v for k, v in c.items() if k in names}
            except Exception as e:
                self.log(f"Cost benchmark failed: {e}", "WARN")
                self._fx_cost = {}
        return self._fx_cost

    def _rescan_devices(self):
        if self.engine.is_active:
            self.log("Unmount the audio engine before rescanning devices.", "WARN")
            return
        self.refresh_devices()

    # ------------------------------------------------------------------ #
    # Hardware
    # ------------------------------------------------------------------ #
    @staticmethod
    def _preferred_index(entries, rows, default_key):
        """Pick the dropdown entry to preselect: a WASAPI device (needed for
        exclusive mode), preferring the Windows default device. Falls back
        to the first entry."""
        default_ids = {r["id"] for r in rows if r.get(default_key)}
        wasapi = [i for i, (dev_id, label) in enumerate(entries) if "[Windows WASAPI]" in label]
        for i in wasapi:
            if entries[i][0] in default_ids:
                return i
        # the default device is often listed under MME/DirectSound: match by name
        names = {r["name"] for r in rows if r["id"] in default_ids}
        for i in wasapi:
            dev_id = entries[i][0]
            nm = next((r["name"] for r in rows if r["id"] == dev_id), None)
            if nm in names:
                return i
        return wasapi[0] if wasapi else 0

    def refresh_devices(self):
        """Startup diagnostic: log every audio driver/device the OS exposes,
        then populate the input/output dropdowns from that same scan."""
        self.log("=" * 78, "BOOT")
        self.log("           AUDIO DRIVER & DEVICE INVENTORY (FULL SYSTEM SCAN)", "BOOT")
        self.log("=" * 78, "BOOT")
        try:
            rows, err = self.engine.probe_all_devices()
            self._device_rows = rows or []
            if err:
                self.log(f"Device probe error: {err}", "CRIT")
            for r in rows:
                tags = []
                if r["is_default_in"]:
                    tags.append("DEFAULT-IN")
                if r["is_default_out"]:
                    tags.append("DEFAULT-OUT")
                tag_str = f" [{', '.join(tags)}]" if tags else ""
                self.log(
                    f"ID {r['id']:02d} | Driver: {r['driver']:<14} | "
                    f"In:{r['max_in']:>2} Out:{r['max_out']:>2} | "
                    f"{r['default_sr']:.0f} Hz | {r['name']}{tag_str}", "PROBE")
            self.log("=" * 78, "BOOT")

            inputs, outputs = self.engine.list_devices()
            self.audio_panel.set_devices(inputs, outputs, rows, saved=self.settings)
            if not inputs or not outputs:
                self.log("No usable input/output device(s) found - the engine cannot mount "
                          "until at least one of each is available on this system.", "WARN")
            self.log(f"{len(rows)} device(s) total | {len(inputs)} usable input(s), "
                      f"{len(outputs)} usable output(s). Select devices and MOUNT AUDIO ENGINE.", "SYS")
        except Exception as e:
            self.log(f"Device scan failed: {e}", "CRIT")

    def toggle_engine(self):
        if not self.engine.is_active:
            self._mount()
        else:
            self._unmount()

    def _mount(self):
        try:
            cfg = self.audio_panel.get_config()
            if cfg.in_device is None or cfg.out_device is None:
                self.log("Select both an input and output device first.", "ERROR")
                return
            self.engine.open_stream(cfg.in_device, cfg.out_device, cfg)
            self._last_xruns = self._last_overruns = 0
            self.audio_panel.set_mounted(True)
            self._restore_calibration()
            self._applied_settings = self.audio_panel.get_settings()
            self.settings = dict(self._applied_settings)
            settings_store.save_settings(self.settings)
            self.play_btn.config(state="normal", text="\u25B6 PLAY", style="Action.TButton")
            self.rewind_btn.config(state="normal")
            self.rec_btn.config(state="normal")
            self.status_lbl.config(text="ENGINE RUNNING", fg="#00FF66")
            self.log(f"Audio engine mounted ({self.engine.mode_name}). Press PLAY to start the transport.", "SUCCESS")
            if self.engine.active_config is not None and self.engine.active_config.exclusive:
                self.log("[AUDIO] Exclusive mode: other programs cannot use this sound card until you UNMOUNT.", "WARN")
            warn = power_plan.warning_for(power_plan.get_active_scheme())
            if warn:
                self.log(warn, "WARN")
        except Exception as e:
            self.log(f"Failed to mount audio engine: {e}", "CRIT")
            messagebox.showerror(
                "Could not mount audio engine",
                f"{e}\n\nCheck that the selected input/output devices support the "
                "engine's sample rate and aren't already in use by another app.")

    # ------------------------------------------------------------------ #
    # Phase 5: latency calibration
    # ------------------------------------------------------------------ #
    def _restore_calibration(self):
        """After MOUNT: reuse the saved calibration if it was made for the
        exact mode that is running now (e.g. 'WASAPI EXCL 48000/64')."""
        cal = self.audio_panel.calibration
        key = short_mode(self.engine)
        if cal and cal["key"] == key:
            self.engine.set_calibration(cal["rtt_ms"], key)
            self.log(f"[CALIB] Using saved calibration: RTT {cal['rtt_ms']:.1f} ms ({key}).", "SYS")
        elif cal:
            self.log(f"[CALIB] Saved calibration is for {cal['key']}, not {key}: press "
                     "CALIBRATE LATENCY again.", "WARN")

    def calibrate_latency(self):
        if not self.engine.is_active:
            self.log("Mount the audio engine before calibrating.", "WARN")
            return
        if any(t.recording for t in self.engine.tracks):
            self.log("Stop recording before calibrating.", "WARN")
            return
        if not messagebox.askokcancel(
                "Calibrate latency",
                "Connect a cable from Line Out (green) to Line In (blue).\n"
                "Turn off 'Listen to this device' for the input.\n"
                "Set the Windows playback volume to about 50%.\n\n"
                "Test sounds will play for about 6 seconds. Press OK to start."):
            return
        self.audio_panel.calib_btn.config(state="disabled", text="CALIBRATING ...")
        self.log("[CALIB] Started. Do not touch the audio settings for 6 seconds.", "SYS")

        def work():
            try:
                res, err = self.engine.run_calibration(), None
            except Exception as e:
                res, err = None, str(e)
            self.root.after(0, lambda: self._calibration_done(res, err))
        threading.Thread(target=work, daemon=True).start()

    def _calibration_done(self, res, err):
        self.audio_panel.calib_btn.config(
            state="normal" if self.engine.is_active else "disabled", text="CALIBRATE LATENCY")
        if err:
            self.log(f"[CALIB] Failed: {err}", "ERROR")
            messagebox.showerror("Calibration failed", err)
            return
        ok = res["status"] == latency_core.STATUS_OK
        if ok:
            cal = {"rtt_ms": res["rtt_ms"], "key": self.engine.calibration["key"]}
            self.audio_panel.set_calibration(cal)
            self.audio_panel.set_offset_ms(res["rtt_ms"])
            self._applied_settings = self.audio_panel.get_settings()
            self.settings = dict(self._applied_settings)
            settings_store.save_settings(self.settings)
            self.engine.record_latency_samples = settings_store.ms_to_samples(
                self.audio_panel.record_offset_ms(), self.engine.sample_rate)
        lines = [f"Status:  {res['status']}"]
        if res["rtt_ms"] is not None:
            lines += [f"Round trip (RTT):  {res['rtt_ms']:.2f} ms  ({res['rtt_samples']} samples)",
                      f"Jitter:  {res['jitter_ms']:.2f} ms"]
        lines += [f"Signal level:  {res['level_dbfs']:.1f} dBFS",
                  f"Bursts detected:  {res['bursts_ok']} of {res['bursts']}", "",
                  latency_core.ADVICE[res["status"]]]
        if ok:
            lines += ["Record offset set to the measured RTT."]
        (messagebox.showinfo if ok else messagebox.showwarning)(
            "Latency calibration", "\n".join(lines))

    def _unmount(self):
        self.engine.close_stream()
        self.audio_panel.set_mounted(False)
        self.play_btn.config(state="disabled", text="\u25B6 PLAY", style="Action.TButton")
        self.rewind_btn.config(state="disabled")
        self.rec_btn.config(state="disabled", text="\u25CF RECORD ARMED")
        self.status_lbl.config(text="ENGINE IDLE", fg="#888888")
        self.stats_lbl.config(text="engine not mounted", fg="#666666")
        self.rtt_lbl.config(text="")
        self._draw_load_graph(None)
        self.log("Audio engine unmounted.", "SYS")

    # ------------------------------------------------------------------ #
    # Transport
    # ------------------------------------------------------------------ #
    def toggle_play(self):
        if self.engine.is_playing:
            self.engine.stop()
            self.play_btn.config(text="\u25B6 PLAY", style="Action.TButton")
        else:
            self.engine.play()
            self.play_btn.config(text="\u23F8 STOP", style="Stop.TButton")

    def rewind(self):
        self.engine.rewind()
        sec = self.engine.playhead / float(self.engine.sample_rate)
        self.ruler.set_playhead_seconds(sec)

    def toggle_record(self):
        armed_tracks = [t for t in self.engine.tracks if t.armed]
        if not armed_tracks:
            self.log("Arm at least one track (checkbox 'ARM') before recording.", "WARN")
            return
        any_recording = any(t.recording for t in self.engine.tracks)
        if not any_recording:
            overwriting = [t for t in armed_tracks if t.length > 0]
            if overwriting:
                names = ", ".join(t.name for t in overwriting)
                ok = messagebox.askyesno(
                    "Overwrite existing take?",
                    f"'{names}' already has recorded audio. Recording now will replace "
                    "it entirely and cannot be undone. Continue?")
                if not ok:
                    return
            # start_recording_armed() also starts the transport (see
            # AudioEngine) so existing tracks play back while overdubbing;
            # reflect that in the PLAY button immediately.
            self.engine.record_latency_samples = settings_store.ms_to_samples(
                self.audio_panel.record_offset_ms(), self.engine.sample_rate)
            self.engine.start_recording_armed()
            self.play_btn.config(text="\u23F8 STOP", style="Stop.TButton")
            self.rec_btn.config(text="\u25A0 STOP RECORDING")
            self.refresh_track_ui_states()
            self.log(f"Recording started on {len(armed_tracks)} armed track(s).", "LOOPER")
        else:
            self.engine.stop_recording_armed()
            self.rec_btn.config(text="\u25CF RECORD ARMED")
            # Explicit refresh, not just a wait for the next tick_playhead()
            # pass: tick_playhead only redraws strips that are still
            # `recording`, and that flag is now False, so without this the
            # strip would freeze on its last "RECORDING..." frame forever -
            # no waveform, no drag handles, looking exactly like the app
            # never actually stopped. See refresh_track_ui_states().
            self.refresh_track_ui_states()
            self.log("Recording stopped and committed to track buffer.", "LOOPER")

    # ------------------------------------------------------------------ #
    # Track management
    # ------------------------------------------------------------------ #
    def add_empty_track(self):
        track = Track(f"Track {len(self.engine.tracks) + 1}", self.engine.sample_rate)
        self.engine.add_track(track)
        self._add_track_strip(track)
        self.log(f"Added empty track '{track.name}'. Arm it and hit Record to capture audio.", "SYS")

    def import_audio(self):
        path = filedialog.askopenfilename(
            title="Import Audio",
            filetypes=[("Audio files", "*.wav *.mp3 *.flac *.ogg *.aiff *.aif"), ("All files", "*.*")])
        if not path:
            return
        track = Track(os.path.splitext(os.path.basename(path))[0], self.engine.sample_rate)
        try:
            track.import_audio(path, at_sample=self.engine.playhead)
        except Exception as e:
            messagebox.showerror("Import failed", str(e))
            self.log(f"Import failed: {e}", "ERROR")
            return
        self.engine.add_track(track)
        self._add_track_strip(track)
        self.log(f"Imported '{os.path.basename(path)}' as new track ({track.duration_sec():.2f}s).", "SUCCESS")

    def remove_track(self, track):
        self.engine.remove_track(track)
        strip = self.track_strips.pop(track.id, None)
        if strip:
            strip.destroy()
        self._relayout_strips()
        self.log(f"Removed track '{track.name}'.", "SYS")

    def open_fx(self, track):
        FxDialog.open_for(self.root, track, key=track.id)

    def _add_track_strip(self, track):
        self.empty_state_lbl.pack_forget()
        strip = TrackStrip(self.header_frame, self.tracks_frame, track, self.engine, self.view,
                            on_change=self._on_track_changed, on_remove=self.remove_track,
                            on_open_fx=self.open_fx, width_px=TIMELINE_WIDTH_PX)
        strip.pack()
        self.track_strips[track.id] = strip
        self._update_track_count()

    def _relayout_strips(self):
        for strip in self.track_strips.values():
            strip.header.pack_forget()
            strip.waveform.pack_forget()
        for track in self.engine.tracks:
            self.track_strips[track.id].pack()
        if not self.engine.tracks:
            self.empty_state_lbl.pack(pady=40)
        self._update_track_count()

    def _update_track_count(self):
        n = len(self.engine.tracks)
        self.track_count_lbl.config(text=f"{n} track{'s' if n != 1 else ''}")
        self.audio_panel.set_rate_locked(n > 0)   # rate is fixed once tracks exist

    def _on_track_changed(self):
        self.engine._recompute_loop_end()
        self.refresh_track_ui_states()

    def refresh_track_ui_states(self):
        """Re-sync every visible strip's checkboxes/sliders with the model,
        AND redraw its waveform canvas.

        The waveform redraw matters just as much as the checkbox sync here:
        tick_playhead() only redraws a strip's canvas while its track is
        still `recording` (so the "RECORDING..." placeholder updates live
        without redrawing every idle track 16x/sec). The instant recording
        stops - whether via the RECORD button or because arming a different
        track auto-stopped this one - `track.recording` flips to False
        *before* this function runs, so tick_playhead's own `if
        strip.track.recording` check now excludes it and would never draw
        it again. Without the explicit redraw() here, the strip stays
        stuck on its last "RECORDING..." frame forever: no waveform, no
        drag handles, nothing - exactly as if the recording never stopped,
        even though the engine and button state are correct underneath."""
        for strip in self.track_strips.values():
            strip.sync_from_model()
            strip.redraw()

    def rebuild_all_strips(self):
        for strip in list(self.track_strips.values()):
            strip.destroy()
        self.track_strips = {}
        for track in self.engine.tracks:
            self._add_track_strip(track)
        if not self.engine.tracks:
            self.empty_state_lbl.pack(pady=40)
        self._update_track_count()

    def new_project(self):
        has_audio = any(t.length > 0 for t in self.engine.tracks)
        if self.engine.tracks:
            msg = ("Start a new, empty project? All current tracks will be removed."
                   + ("\n\nUnsaved recorded audio will be lost." if has_audio else ""))
            if not messagebox.askyesno("New project", msg):
                return
        self.engine.clear_all_tracks()
        self.rebuild_all_strips()
        self.current_project_path = None
        self.loop_var.set(False)
        self.play_btn.config(text="\u25B6 PLAY", style="Action.TButton")
        self.rec_btn.config(text="\u25CF RECORD ARMED")
        self.log("New project started.", "SYS")

    # ------------------------------------------------------------------ #
    # Periodic UI refresh
    # ------------------------------------------------------------------ #
    def tick_playhead(self):
        self.engine.housekeeping()
        sec = self.engine.playhead / float(self.engine.sample_rate)
        self.ruler.set_playhead_seconds(sec)
        for strip in self.track_strips.values():
            if strip.track.recording:
                strip.redraw()
        self.root.after(60, self.tick_playhead)

    def update_telemetry(self):
        if self.engine.is_active:
            tel = self.engine.telemetry
            peak = max(self.engine.peak_l, self.engine.peak_r)
            load = tel.cpu_load()
            color = load_color(load, peak)
            transport = "PLAYING" if self.engine.is_playing else "STOPPED"
            self.status_lbl.config(text=f"RUNNING [{transport}]", fg=color)
            self.stats_lbl.config(text=format_status(self.engine, with_rtt=False), fg=color)
            measured = self.engine.measured_rtt_ms() is not None
            self.rtt_lbl.config(text=rtt_text(self.engine),
                                fg="#00CCFF" if measured else "#888888")
            self._draw_load_graph(tel)
            self._log_new_dropouts(tel)
            self._draw_meter(self.in_meter, self.engine.input_peak)
            self._draw_meter(self.out_meter, peak)
            # Keep the PLAY button honest if the transport was started by
            # something other than the button itself (e.g. auto-play on
            # record), or stopped by unmounting.
            want_text = "\u23F8 STOP" if self.engine.is_playing else "\u25B6 PLAY"
            if self.play_btn["text"] != want_text:
                style = "Stop.TButton" if self.engine.is_playing else "Action.TButton"
                self.play_btn.config(text=want_text, style=style)
        else:
            self._draw_meter(self.in_meter, 0.0)
            self._draw_meter(self.out_meter, 0.0)
        self.root.after(150, self.update_telemetry)

    def _log_new_dropouts(self, tel):
        """One log line per tick at most (never from the audio thread)."""
        if tel.xruns > self._last_xruns:
            n = tel.xruns - self._last_xruns
            self._last_xruns = tel.xruns
            self.log(f"[AUDIO] {n} dropout(s) reported by the sound card "
                     f"(total {tel.xruns}). Try a larger block size or fewer effects.", "WARN")
        if tel.overruns > self._last_overruns:
            n = tel.overruns - self._last_overruns
            self._last_overruns = tel.overruns
            self.log(f"[AUDIO] {n} block(s) took longer than the block time "
                     f"(total {tel.overruns}, worst {tel.peak_load() * 100:.0f}%).", "WARN")

    def _draw_load_graph(self, tel):
        """Callback time per block as bars. Full height = 150 % of the block
        time; the red line marks 100 % (the block time). Bars above 70 % are red."""
        c = self.load_graph
        c.delete("all")
        w = int(c["width"])
        h = int(c["height"])
        c.create_rectangle(0, 0, w - 1, h - 1, outline="#333333")
        if tel is None:
            return
        loads = tel.history_loads()
        n = len(loads)
        bar_w = max(1.0, w / float(n))
        for i, v in enumerate(loads):
            if v <= 0:
                continue
            bh = min(h - 2, (v / 1.5) * (h - 2))
            col = "#FF3333" if v > WARN_LOAD else "#00AA55"
            x0 = i * bar_w
            c.create_rectangle(x0, h - 1 - bh, x0 + bar_w, h - 1, fill=col, outline="")
        y100 = (h - 1) - (1.0 / 1.5) * (h - 2)
        c.create_line(0, y100, w, y100, fill="#FF3333")

    def _draw_meter(self, canvas, level):
        canvas.delete("all")
        w = int(canvas["width"])
        h = int(canvas["height"])
        filled = max(0, min(w, int(level * w)))
        color = "#00FF66" if level < 0.7 else ("#FFCC00" if level < 0.9 else "#FF3333")
        if filled > 0:
            canvas.create_rectangle(0, 0, filled, h, fill=color, outline="")
        canvas.create_rectangle(0, 0, w, h, outline="#333333")

    # ------------------------------------------------------------------ #
    # Project save / load
    # ------------------------------------------------------------------ #
    def save_project(self):
        path = filedialog.asksaveasfilename(defaultextension=".llproj",
                                             filetypes=[("Live Looper Pro Project", "*.llproj")])
        if not path:
            return
        try:
            project_io.save_project(path, self.engine)
            self.current_project_path = path
            self.log(f"Project saved: {path}", "SUCCESS")
        except Exception as e:
            messagebox.showerror("Save failed", str(e))
            self.log(f"Project save failed: {e}", "ERROR")

    def load_project(self):
        path = filedialog.askopenfilename(filetypes=[("Live Looper Pro Project", "*.llproj")])
        if not path:
            return
        try:
            tracks, transport = project_io.load_project(path, self.engine.sample_rate)
        except Exception as e:
            messagebox.showerror("Load failed", str(e))
            self.log(f"Project load failed: {e}", "ERROR")
            return

        audio = transport.get("audio", {})
        if audio.get("sample_rate") and audio["sample_rate"] != self.engine.sample_rate:
            if self.engine.is_active:
                self.log(f"[AUDIO] Project is {audio['sample_rate']} Hz but the engine runs at "
                         f"{self.engine.sample_rate} Hz. UNMOUNT and load again to switch.", "WARN")
            else:
                self.engine._apply_sample_rate(audio["sample_rate"])
        if not self.engine.is_active:
            self.audio_panel.set_rate_block(audio.get("sample_rate"),
                                            audio.get("block_size") if audio.get("present") else None)
        with self.engine.lock:
            self.engine.tracks = tracks
            self.engine.loop_enabled = transport.get("loop_enabled", False)
            self.engine.loop_start = transport.get("loop_start", 0)
            self.engine.loop_end = transport.get("loop_end", 0)
            self.engine.master_gain = transport.get("master_gain", 1.0)
            if transport.get("master_fx"):
                self.engine.master_fx_l.from_dict(transport["master_fx"])
                self.engine.master_fx_r.from_dict(transport["master_fx"])
            self.engine.input_monitor_enabled = transport.get("input_monitor_enabled", False)
            self.engine.record_with_output_enabled = transport.get("record_with_output_enabled", False)
            self.engine.monitor_gain = transport.get("monitor_gain", 1.0)
            self.engine._recompute_loop_end()

        self.loop_var.set(self.engine.loop_enabled)
        self.monitor_var.set(self.engine.input_monitor_enabled)
        self.rec_output_var.set(self.engine.record_with_output_enabled)
        self.master_vol.set(self.engine.master_gain)
        self.rebuild_all_strips()
        self.current_project_path = path
        self.log(f"Project loaded: {path} ({len(tracks)} track(s)).", "SUCCESS")

    # ------------------------------------------------------------------ #
    # Export
    # ------------------------------------------------------------------ #
    def export_mix(self):
        if self.export_in_progress:
            return
        if not self.engine.tracks:
            messagebox.showinfo("Nothing to export", "Add or record at least one track first.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".mp3",
            filetypes=[("MP3 Audio", "*.mp3"), ("WAV Audio", "*.wav")])
        if not path:
            return
        self.export_in_progress = True
        self.export_btn.config(state="disabled", text="RENDERING\u2026")
        self.log("Rendering mixdown...", "SYS")
        # Snapshot everything the render needs under the engine lock before
        # handing off to the worker thread, so a track being added/removed
        # or a recording committing mid-export can't race the renderer.
        tracks_snapshot = self.engine.snapshot_tracks()
        with self.engine.lock:
            master_gain = self.engine.master_gain
            master_fx_snapshot = self.engine.master_fx_l.clone()
        threading.Thread(target=self._export_worker,
                          args=(path, tracks_snapshot, master_gain, master_fx_snapshot),
                          daemon=True).start()

    def _export_worker(self, path, tracks_snapshot, master_gain, master_fx_snapshot):
        try:
            stereo = project_io.render_mix(
                tracks_snapshot, self.engine.sample_rate,
                loop_count=1, master_gain=master_gain,
                master_fx=master_fx_snapshot)
            if path.lower().endswith(".mp3"):
                try:
                    project_io.export_mp3(path, stereo, self.engine.sample_rate)
                except ImportError:
                    wav_path = os.path.splitext(path)[0] + ".wav"
                    project_io.export_wav(wav_path, stereo, self.engine.sample_rate)
                    self.log("`lameenc` not installed - exported WAV instead: " + wav_path, "WARN")
                    self.log("Run: pip install lameenc  (then export again for MP3).", "WARN")
                    return
            else:
                project_io.export_wav(path, stereo, self.engine.sample_rate)
            self.log(f"Mixdown exported: {path}", "SUCCESS")
        except Exception as e:
            self.log(f"Export failed: {e}", "ERROR")
        finally:
            self.export_in_progress = False

    # ------------------------------------------------------------------ #
    def on_close(self):
        settings_store.save_settings(self.audio_panel.get_settings())
        self.engine.close_stream()
        self.dlog.close()
        self.root.destroy()
