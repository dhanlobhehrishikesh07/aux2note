"""
app.py
Live Looper Pro - main application window.

Layout:
  [1] Hardware routing (input/output device + mount button)
  [2] Transport bar (Play/Stop, Add Track, Import Audio, Save/Load Project,
      Export Mixdown, master volume) with the global LOOP checkbox at the
      bottom of that bar.
  [3] Scrollable multi-track timeline: a ruler plus one draggable waveform
      strip per track, each with its own Arm/Mute/Solo/Loop-clip controls,
      volume/pan, and an FX button opening the full effects rack.
  [4] Diagnostic log console.
"""

import os
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from audio_engine import AudioEngine
from track import Track
from waveform_widget import TimelineView, TimelineRuler, TrackStrip, TRACK_ROW_HEIGHT
from fx_dialog import FxDialog
import project_io

TIMELINE_WIDTH_PX = 3000


class LiveLooperApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Live Looper Pro")
        self.root.geometry("1180x860")
        self.root.configure(bg="#121212")

        self.engine = AudioEngine(sample_rate=48000, block_size=256, log=self.log)
        self.view = TimelineView(px_per_sec=80.0)
        self.track_strips = {}
        self.current_project_path = None

        self.log_queue = queue.Queue()

        self.setup_styles()
        self.build_ui()

        self.root.after(30, self.process_logs)
        self.root.after(100, self.tick_playhead)
        self.root.after(300, self.update_telemetry)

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
        style.configure("TCombobox", fieldbackground="#2D2D2D", background="#333333",
                         foreground="#E0E0E0", arrowcolor="#E0E0E0")

    # ------------------------------------------------------------------ #
    def build_ui(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)

        self._build_hardware_panel()
        self._build_transport_bar()
        self._build_timeline_area()
        self._build_log_panel()

    # ------------------------------------------------------------------ #
    def _build_hardware_panel(self):
        hw = ttk.LabelFrame(self.root, text=" [1] HARDWARE ROUTING (INPUT / OUTPUT) ", padding=12)
        hw.grid(row=0, column=0, padx=16, pady=8, sticky="ew")
        hw.columnconfigure((0, 1), weight=1)

        ttk.Label(hw, text="Input Device:").grid(row=0, column=0, sticky="w")
        self.in_var = tk.StringVar()
        self.in_combo = ttk.Combobox(hw, textvariable=self.in_var, state="readonly")
        self.in_combo.grid(row=1, column=0, sticky="ew", padx=(0, 6))

        ttk.Label(hw, text="Output Device:").grid(row=0, column=1, sticky="w")
        self.out_var = tk.StringVar()
        self.out_combo = ttk.Combobox(hw, textvariable=self.out_var, state="readonly")
        self.out_combo.grid(row=1, column=1, sticky="ew", padx=(6, 0))

        self.mount_btn = ttk.Button(hw, text="MOUNT AUDIO ENGINE", style="Action.TButton",
                                     command=self.toggle_engine)
        self.mount_btn.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))

    # ------------------------------------------------------------------ #
    def _build_transport_bar(self):
        bar = ttk.LabelFrame(self.root, text=" [2] TRANSPORT & PROJECT ", padding=12)
        bar.grid(row=1, column=0, padx=16, pady=4, sticky="ew")
        for c in range(8):
            bar.columnconfigure(c, weight=1)

        self.play_btn = ttk.Button(bar, text="\u25B6 PLAY", style="Action.TButton",
                                    command=self.toggle_play, state="disabled")
        self.play_btn.grid(row=0, column=0, sticky="ew", padx=3, pady=3)

        self.rec_btn = ttk.Button(bar, text="\u25CF RECORD ARMED", style="Stop.TButton",
                                   command=self.toggle_record, state="disabled")
        self.rec_btn.grid(row=0, column=1, sticky="ew", padx=3, pady=3)

        ttk.Button(bar, text="+ ADD TRACK", command=self.add_empty_track).grid(
            row=0, column=2, sticky="ew", padx=3, pady=3)
        ttk.Button(bar, text="IMPORT AUDIO", command=self.import_audio).grid(
            row=0, column=3, sticky="ew", padx=3, pady=3)
        ttk.Button(bar, text="SAVE PROJECT", command=self.save_project).grid(
            row=0, column=4, sticky="ew", padx=3, pady=3)
        ttk.Button(bar, text="OPEN PROJECT", command=self.load_project).grid(
            row=0, column=5, sticky="ew", padx=3, pady=3)
        ttk.Button(bar, text="EXPORT MIX \u2193", style="Action.TButton", command=self.export_mix).grid(
            row=0, column=6, sticky="ew", padx=3, pady=3)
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
        self.status_lbl.grid(row=1, column=3, columnspan=2, sticky="ew", padx=3)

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
            font=("Segoe UI", 9, "bold")).pack(side="left")

        meter_row = tk.Frame(bar, bg="#121212")
        meter_row.grid(row=3, column=0, columnspan=8, sticky="ew", pady=(6, 0))
        tk.Label(meter_row, text="IN", bg="#121212", fg="#888888", font=("Consolas", 8)).pack(side="left")
        self.in_meter = tk.Canvas(meter_row, width=160, height=10, bg="#0A0A0A", highlightthickness=0)
        self.in_meter.pack(side="left", padx=(4, 16))
        tk.Label(meter_row, text="OUT", bg="#121212", fg="#888888", font=("Consolas", 8)).pack(side="left")
        self.out_meter = tk.Canvas(meter_row, width=160, height=10, bg="#0A0A0A", highlightthickness=0)
        self.out_meter.pack(side="left", padx=4)

    def _on_master_vol(self, val):
        self.engine.master_gain = float(val)

    def _on_loop_toggle(self):
        self.engine.set_loop_enabled(self.loop_var.get())

    def _on_monitor_toggle(self):
        self.engine.input_monitor_enabled = self.monitor_var.get()
        state = "ON" if self.monitor_var.get() else "OFF"
        self.log(f"Input loopback monitoring {state}.", "SYS")

    def _on_rec_output_toggle(self):
        self.engine.record_with_output_enabled = self.rec_output_var.get()
        state = "ON" if self.rec_output_var.get() else "OFF"
        self.log(f"Output loopback into recordings {state}.", "SYS")

    # ------------------------------------------------------------------ #
    def _build_timeline_area(self):
        outer = ttk.LabelFrame(self.root, text=" [3] TRACKS - TIMELINE (drag clips to line them up) ", padding=6)
        outer.grid(row=2, column=0, padx=16, pady=4, sticky="nsew")
        outer.rowconfigure(1, weight=1)
        outer.columnconfigure(0, weight=1)

        # Ruler row (offset by control column width, handled inside canvas via left padding trick)
        ruler_holder = tk.Frame(outer, bg="#121212")
        ruler_holder.grid(row=0, column=0, sticky="ew")
        tk.Frame(ruler_holder, width=230, bg="#121212").pack(side="left")
        self.ruler = TimelineRuler(ruler_holder, self.view, self.engine.sample_rate, width_px=TIMELINE_WIDTH_PX)
        self.ruler.pack(side="left")

        canvas_holder = tk.Frame(outer, bg="#121212")
        canvas_holder.grid(row=1, column=0, sticky="nsew")
        canvas_holder.rowconfigure(0, weight=1)
        canvas_holder.columnconfigure(0, weight=1)

        self.tracks_canvas = tk.Canvas(canvas_holder, bg="#121212", highlightthickness=0)
        vscroll = ttk.Scrollbar(canvas_holder, orient="vertical", command=self.tracks_canvas.yview)
        hscroll = ttk.Scrollbar(outer, orient="horizontal", command=self._sync_hscroll)
        hscroll.grid(row=2, column=0, sticky="ew")
        self.tracks_canvas.configure(yscrollcommand=vscroll.set, xscrollcommand=self._sync_hscroll_from_canvas)
        self.tracks_canvas.grid(row=0, column=0, sticky="nsew")
        vscroll.grid(row=0, column=1, sticky="ns")

        self.tracks_frame = tk.Frame(self.tracks_canvas, bg="#121212")
        self.tracks_window = self.tracks_canvas.create_window((0, 0), window=self.tracks_frame, anchor="nw")
        self.tracks_frame.bind("<Configure>", lambda e: self.tracks_canvas.configure(
            scrollregion=self.tracks_canvas.bbox("all")))

        self._hscroll_widget = hscroll

    def _sync_hscroll(self, *args):
        self.tracks_canvas.xview(*args)
        self.ruler.xview(*args) if hasattr(self.ruler, "xview") else None

    def _sync_hscroll_from_canvas(self, *args):
        self._hscroll_widget.set(*args)

    # ------------------------------------------------------------------ #
    def _build_log_panel(self):
        diag = ttk.LabelFrame(self.root, text=" [4] DIAGNOSTIC LOG ", padding=8)
        diag.grid(row=3, column=0, padx=16, pady=8, sticky="ew")
        diag.columnconfigure(0, weight=1)
        self.console = tk.Text(diag, height=7, bg="#0A0A0A", fg="#00FF66",
                                insertbackground="white", font=("Consolas", 9))
        self.console.grid(row=0, column=0, sticky="ew")
        self.console.configure(state="disabled")

    # ------------------------------------------------------------------ #
    # Logging
    # ------------------------------------------------------------------ #
    def log(self, text, prefix="INFO"):
        self.log_queue.put(f"[{prefix}] {text}")

    def process_logs(self):
        while not self.log_queue.empty():
            msg = self.log_queue.get()
            self.console.configure(state="normal")
            self.console.insert(tk.END, msg + "\n")
            self.console.see(tk.END)
            self.console.configure(state="disabled")
        self.root.after(30, self.process_logs)

    # ------------------------------------------------------------------ #
    # Hardware
    # ------------------------------------------------------------------ #
    def refresh_devices(self):
        """Startup diagnostic: log every audio driver/device the OS exposes,
        then populate the input/output dropdowns from that same scan."""
        self.log("=" * 78, "BOOT")
        self.log("           AUDIO DRIVER & DEVICE INVENTORY (FULL SYSTEM SCAN)", "BOOT")
        self.log("=" * 78, "BOOT")
        try:
            rows, err = self.engine.probe_all_devices()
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
            self.in_combo["values"] = [label for _, label in inputs]
            self.out_combo["values"] = [label for _, label in outputs]
            if inputs:
                self.in_combo.current(0)
            if outputs:
                self.out_combo.current(0)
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
            in_sel = self.in_var.get()
            out_sel = self.out_var.get()
            if not in_sel or not out_sel:
                self.log("Select both an input and output device first.", "ERROR")
                return
            in_id = int(in_sel.split(":")[0].split(" ")[1])
            out_id = int(out_sel.split(":")[0].split(" ")[1])
            self.engine.open_stream(in_id, out_id)
            self.mount_btn.config(text="UNMOUNT AUDIO ENGINE", style="Stop.TButton")
            self.play_btn.config(state="normal")
            self.rec_btn.config(state="normal")
            self.status_lbl.config(text="ENGINE RUNNING", fg="#00FF66")
            self.log("Audio engine mounted and streaming.", "SUCCESS")
        except Exception as e:
            self.log(f"Failed to mount audio engine: {e}", "CRIT")

    def _unmount(self):
        self.engine.close_stream()
        self.mount_btn.config(text="MOUNT AUDIO ENGINE", style="Action.TButton")
        self.play_btn.config(state="disabled")
        self.rec_btn.config(state="disabled")
        self.status_lbl.config(text="ENGINE IDLE", fg="#888888")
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

    def toggle_record(self):
        armed_tracks = [t for t in self.engine.tracks if t.armed]
        if not armed_tracks:
            self.log("Arm at least one track (checkbox 'ARM') before recording.", "WARN")
            return
        any_recording = any(t.recording for t in self.engine.tracks)
        if not any_recording:
            self.engine.start_recording_armed()
            self.rec_btn.config(text="\u25A0 STOP RECORDING")
            self.log(f"Recording started on {len(armed_tracks)} armed track(s).", "LOOPER")
        else:
            self.engine.stop_recording_armed()
            self.rec_btn.config(text="\u25CF RECORD ARMED")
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
        FxDialog(self.root, track)

    def _add_track_strip(self, track):
        strip = TrackStrip(self.tracks_frame, track, self.engine, self.view,
                            on_change=self._on_track_changed, on_remove=self.remove_track,
                            on_open_fx=self.open_fx, width_px=TIMELINE_WIDTH_PX)
        strip.pack(fill="x", pady=2)
        self.track_strips[track.id] = strip

    def _relayout_strips(self):
        for strip in self.track_strips.values():
            strip.pack_forget()
        for track in self.engine.tracks:
            self.track_strips[track.id].pack(fill="x", pady=2)

    def _on_track_changed(self):
        self.engine._recompute_loop_end()

    def rebuild_all_strips(self):
        for strip in list(self.track_strips.values()):
            strip.destroy()
        self.track_strips = {}
        for track in self.engine.tracks:
            self._add_track_strip(track)

    # ------------------------------------------------------------------ #
    # Periodic UI refresh
    # ------------------------------------------------------------------ #
    def tick_playhead(self):
        sec = self.engine.playhead / float(self.engine.sample_rate)
        self.ruler.set_playhead_seconds(sec)
        for strip in self.track_strips.values():
            if strip.track.recording:
                strip.redraw()
        self.root.after(60, self.tick_playhead)

    def update_telemetry(self):
        if self.engine.is_active:
            lat = self.engine.latency_ms()
            peak = max(self.engine.peak_l, self.engine.peak_r)
            color = "#00FF66" if peak < 0.85 else "#FF3333"
            self.status_lbl.config(text=f"RUNNING | {lat:.1f} ms | peak {peak:.2f}", fg=color)
            self._draw_meter(self.in_meter, self.engine.input_peak)
            self._draw_meter(self.out_meter, peak)
        else:
            self._draw_meter(self.in_meter, 0.0)
            self._draw_meter(self.out_meter, 0.0)
        self.root.after(150, self.update_telemetry)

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
        if not self.engine.tracks:
            messagebox.showinfo("Nothing to export", "Add or record at least one track first.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".mp3",
            filetypes=[("MP3 Audio", "*.mp3"), ("WAV Audio", "*.wav")])
        if not path:
            return
        self.log("Rendering mixdown...", "SYS")
        threading.Thread(target=self._export_worker, args=(path,), daemon=True).start()

    def _export_worker(self, path):
        try:
            stereo = project_io.render_mix(
                self.engine.tracks, self.engine.sample_rate,
                loop_count=1, master_gain=self.engine.master_gain,
                master_fx=self.engine.master_fx_l)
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

    # ------------------------------------------------------------------ #
    def on_close(self):
        self.engine.close_stream()
        self.root.destroy()
