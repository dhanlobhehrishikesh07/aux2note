"""
spatial_export_dialog.py
Multi-format 3D spatial, surround, and Dolby Atmos ADM BWF offline export dialog.

Launched from EXPORT MIX, File -> Export mixdown..., or the 3D Stage tab.
Renders in a background worker thread using locked engine snapshots so live
audio playback is never blocked or raced.
"""

import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import spatial_export as sexp
import ui_theme as theme


def _open_folder(path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: B606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


class SpatialExportDialog(tk.Toplevel):
    """Batch offline renderer for 3D Binaural MP3/WAV, Laptop 3D MP3/WAV,
    Dolby Atmos ADM BWF (.wav), 7.1.4 Bed, 5.1 Surround, and Ambisonics FOA."""

    _active_dialog = None

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.engine = app.engine
        self.title("Export 3D Spatial / Dolby Atmos Mixdown")
        self.configure(bg=theme.PALETTE["bg"])
        self.geometry(f"{theme.scaled(640)}x{theme.scaled(640)}")
        self.minsize(540, 520)
        self.transient(master)

        SpatialExportDialog._active_dialog = self
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._rendering = False
        self._last_out_dir = None

        proj_path = getattr(app, "current_project_path", None)
        if proj_path:
            default_dir = os.path.dirname(os.path.abspath(proj_path))
            default_base = os.path.splitext(os.path.basename(proj_path))[0]
        else:
            default_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exports")
            default_base = "mix_3d"

        self.out_dir_var = tk.StringVar(value=default_dir)
        self.base_name_var = tk.StringVar(value=default_base)
        self.loop_count_var = tk.IntVar(value=1)
        self.tail_sec_var = tk.DoubleVar(value=1.5)
        self.room_free_var = tk.BooleanVar(
            value=bool(self.engine.spatial_scene.params["export_room_free"])
            if hasattr(self.engine.spatial_scene, "params") else False
        )
        self.limiter_var = tk.BooleanVar(
            value=bool(self.engine.spatial_scene.params["limiter_enabled"])
            if hasattr(self.engine.spatial_scene, "params") else True
        )
        self.mp3_bitrate_var = tk.StringVar(value="320")
        self.adm_hz_var = tk.StringVar(value="15")
        self.status_var = tk.StringVar(value="Select one or more formats and click RENDER SELECTED.")

        default_checked = {"binaural_mp3", "binaural_wav", "laptop_mp3", "atmos_adm"}
        if str(getattr(self.engine.spatial_scene, "layout_preset", "")).strip().lower() == "desk_hex_612": default_checked.add("bed_612")
        self.fmt_vars = {
            key: tk.BooleanVar(value=(key in default_checked))
            for key, _label, _suf in sexp.EXPORT_FORMATS
        }

        self._build_ui()

    @classmethod
    def open_for(cls, master, app):
        existing = cls._active_dialog
        if existing is not None and existing.winfo_exists():
            existing.lift()
            existing.focus_force()
            return existing
        return cls(master, app)

    def _on_close(self):
        if self._rendering:
            if not messagebox.askyesno(
                "Render in progress",
                "Offline rendering is still running in the background. Close this window anyway?",
                parent=self,
            ):
                return
        SpatialExportDialog._active_dialog = None
        self.destroy()

    def _build_ui(self):
        p = theme.PALETTE
        outer = ttk.Frame(self, padding=10)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)

        tracks = self.engine.tracks
        n_3d = sum(1 for t in tracks if getattr(t, "spatial", None) and t.spatial.enabled)
        arr_sec = self.engine.arrangement_length() / float(self.engine.sample_rate)
        hdr = tk.Label(
            outer,
            text=f"Tracks: {len(tracks)} total ({n_3d} with 3D motion enabled)  |  "
                 f"Length: {arr_sec:.1f} s  |  {self.engine.sample_rate} Hz",
            bg=p["surface1"], fg=p["accent"], font=theme.font("MONO"),
            padx=10, pady=8, anchor="w",
        )
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        loc = ttk.LabelFrame(outer, text=" OUTPUT DESTINATION ", padding=8)
        loc.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        loc.columnconfigure(1, weight=1)

        tk.Label(loc, text="Folder:", bg=p["surface1"], fg=p["text"], font=theme.font("UI")).grid(
            row=0, column=0, sticky="w", padx=(0, 6), pady=3)
        tk.Entry(loc, textvariable=self.out_dir_var, bg=p["surface2"], fg=p["text"],
                 insertbackground="white", relief="flat", font=theme.font("MONO")).grid(
            row=0, column=1, sticky="ew", padx=(0, 6), pady=3)
        ttk.Button(loc, text="Browse...", style="Neutral.TButton",
                   command=self._browse_dir).grid(row=0, column=2, pady=3)

        tk.Label(loc, text="Base Name:", bg=p["surface1"], fg=p["text"], font=theme.font("UI")).grid(
            row=1, column=0, sticky="w", padx=(0, 6), pady=3)
        tk.Entry(loc, textvariable=self.base_name_var, bg=p["surface2"], fg=p["text"],
                 insertbackground="white", relief="flat", font=theme.font("MONO")).grid(
            row=1, column=1, sticky="ew", padx=(0, 6), pady=3)

        fbox = ttk.LabelFrame(outer, text=" 3D / SURROUND / DOLBY ATMOS FORMATS ", padding=8)
        fbox.grid(row=2, column=0, sticky="nsew", pady=(0, 8))
        fbox.columnconfigure(0, weight=1)

        for row_i, (key, label, suffix) in enumerate(sexp.EXPORT_FORMATS):
            fg = p["accent"] if key in ("atmos_adm", "bed_612", "binaural_mp3", "laptop_mp3") else p["text"]
            cb = tk.Checkbutton(
                fbox,
                text=f"{label}    [{suffix}]",
                variable=self.fmt_vars[key],
                bg=p["surface1"], activebackground=p["surface1"],
                selectcolor=p["surface2"], fg=fg, activeforeground=fg,
                font=theme.font("UI_BOLD") if key == "atmos_adm" else theme.font("UI"),
                anchor="w",
            )
            cb.grid(row=row_i, column=0, sticky="ew", pady=1)

        qrow = tk.Frame(fbox, bg=p["surface1"])
        qrow.grid(row=len(sexp.EXPORT_FORMATS), column=0, sticky="w", pady=(6, 0))
        v3opt = tk.Frame(fbox, bg=p["surface1"])
        v3opt.grid(row=len(sexp.EXPORT_FORMATS) + 1, column=0, sticky="w", pady=(6, 0))
        tk.Checkbutton(
            v3opt, text="Room-Free Dry Export (bypass Room B)",
            variable=self.room_free_var, bg=p["surface1"], fg=p["text"],
            selectcolor=p["surface2"], activebackground=p["surface1"],
            activeforeground=p["text"], font=theme.font("SMALL"),
        ).pack(side="left", padx=(0, 12))
        tk.Checkbutton(
            v3opt, text="Look-Ahead True-Peak Limiter (-1 dBTP)",
            variable=self.limiter_var, bg=p["surface1"], fg=p["text"],
            selectcolor=p["surface2"], activebackground=p["surface1"],
            activeforeground=p["text"], font=theme.font("SMALL"),
        ).pack(side="left")
        ttk.Button(qrow, text="Select All", style="Neutral.TButton",
                   command=lambda: [v.set(True) for v in self.fmt_vars.values()]).pack(side="left", padx=(0, 6))
        ttk.Button(qrow, text="MP3 + WAV + Atmos", style="Neutral.TButton",
                   command=lambda: [v.set(k in ("binaural_mp3", "binaural_wav", "laptop_mp3", "atmos_adm"))
                                    for k, v in self.fmt_vars.items()]).pack(side="left", padx=(0, 6))
        ttk.Button(qrow, text="Clear All", style="Neutral.TButton",
                   command=lambda: [v.set(False) for v in self.fmt_vars.values()]).pack(side="left")

        opts = ttk.LabelFrame(outer, text=" RENDER OPTIONS ", padding=8)
        opts.grid(row=3, column=0, sticky="ew", pady=(0, 8))

        def _lbl(parent, text, c):
            tk.Label(parent, text=text, bg=p["surface1"], fg=p["muted"], font=theme.font("SMALL")).grid(
                row=0, column=c, sticky="w", padx=(6 if c else 0, 4))

        _lbl(opts, "Loops:", 0)
        tk.Spinbox(opts, from_=1, to=10, width=4, textvariable=self.loop_count_var,
                   bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("MONO")).grid(row=0, column=1)

        _lbl(opts, "Tail (s):", 2)
        tk.Spinbox(opts, from_=0.0, to=10.0, increment=0.5, width=5, textvariable=self.tail_sec_var,
                   bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("MONO")).grid(row=0, column=3)

        _lbl(opts, "MP3 kbps:", 4)
        ttk.Combobox(opts, textvariable=self.mp3_bitrate_var, state="readonly", width=5,
                     values=("128", "192", "256", "320")).grid(row=0, column=5)

        _lbl(opts, "Atmos Hz:", 6)
        ttk.Combobox(opts, textvariable=self.adm_hz_var, state="readonly", width=4,
                     values=("5", "10", "15", "24", "30")).grid(row=0, column=7)

        self.progress = ttk.Progressbar(outer, orient="horizontal", mode="determinate", maximum=100)
        self.progress.grid(row=4, column=0, sticky="ew", pady=(2, 4))

        tk.Label(outer, textvariable=self.status_var, bg=p["bg"], fg=p["text"],
                 font=theme.font("SMALL"), anchor="w", wraplength=580, justify="left").grid(
            row=5, column=0, sticky="ew", pady=(0, 8))

        btns = ttk.Frame(outer)
        btns.grid(row=6, column=0, sticky="ew")
        self.render_btn = ttk.Button(btns, text="RENDER SELECTED", style="Action.TButton",
                                     command=self._start_render)
        self.render_btn.pack(side="left", padx=(0, 8))
        self.open_dir_btn = ttk.Button(btns, text="OPEN OUTPUT FOLDER", style="Neutral.TButton",
                                       command=self._open_out_dir, state="disabled")
        self.open_dir_btn.pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="CLOSE", style="Neutral.TButton",
                   command=self._on_close).pack(side="right")

    def _browse_dir(self):
        d = filedialog.askdirectory(initialdir=self.out_dir_var.get() or ".", parent=self)
        if d:
            self.out_dir_var.set(d)

    def _open_out_dir(self):
        target = self._last_out_dir or self.out_dir_var.get()
        if target and os.path.isdir(target):
            _open_folder(target)

    def _start_render(self):
        if self._rendering:
            return
        selected = [k for k, v in self.fmt_vars.items() if v.get()]
        if not selected:
            messagebox.showwarning("No format selected", "Tick at least one export format.", parent=self)
            return
        if not self.engine.tracks:
            messagebox.showinfo("Nothing to export", "Add or load at least one track first.", parent=self)
            return

        out_dir = self.out_dir_var.get().strip()
        base_name = self.base_name_var.get().strip() or "mix_3d"
        if not out_dir:
            messagebox.showwarning("No output folder", "Choose an output folder first.", parent=self)
            return

        try:
            loops = max(1, int(self.loop_count_var.get()))
            tail_s = max(0.0, float(self.tail_sec_var.get()))
            bitrate = int(self.mp3_bitrate_var.get())
            adm_hz = float(self.adm_hz_var.get())
        except (ValueError, tk.TclError):
            loops, tail_s, bitrate, adm_hz = 1, 1.5, 320, 15.0

        self._rendering = True
        self.app.export_in_progress = True
        self.render_btn.config(state="disabled", text="RENDERING...")
        self.progress["value"] = 0
        self.status_var.set("Preparing offline 3D render...")
        self.app.log(f"[3D EXPORT] Starting offline render ({len(selected)} format(s)) -> {out_dir}", "SYS")

        tracks_snap = self.engine.snapshot_tracks()
        with self.engine.lock:
            sr = self.engine.sample_rate
            master_gain = self.engine.master_gain
            master_fx_snap = self.engine.master_fx_l.clone()
            scene_snap = self.engine.spatial_scene.clone()

        threading.Thread(
            target=self._worker,
            args=(out_dir, base_name, selected, tracks_snap, sr, scene_snap,
                  loops, master_gain, master_fx_snap, tail_s, bitrate, adm_hz),
            daemon=True,
        ).start()

    def _worker(self, out_dir, base_name, selected, tracks_snap, sr, scene_snap,
                loops, master_gain, master_fx_snap, tail_s, bitrate, adm_hz):
        def on_prog(frac, msg):
            try:
                self.after(0, lambda f=frac, m=msg: self._update_progress(f, m))
            except tk.TclError:
                pass

        try:
            if hasattr(scene_snap, 'params'):
                scene_snap.params['limiter_enabled'] = bool(self.limiter_var.get())
                scene_snap.params['export_room_free'] = bool(self.room_free_var.get())
            results = sexp.export_batch(
                out_dir, base_name, selected, tracks_snap, sr,
                scene=scene_snap, loop_count=loops, master_gain=master_gain,
                master_fx=master_fx_snap, extra_tail_sec=tail_s,
                mp3_bitrate=bitrate, adm_keyframe_hz=adm_hz,
                progress_cb=on_prog,
                room_free=bool(self.room_free_var.get()),
            )
            self._last_out_dir = out_dir
            for key, path, warn in results:
                if warn:
                    self.app.log(f"[3D EXPORT] {key}: {warn} -> {path}", "WARN")
                else:
                    self.app.log(f"[3D EXPORT] Wrote {os.path.basename(path)}", "SUCCESS")
            self.after(0, lambda: self._on_done(results, None))
        except Exception as e:
            self.app.log(f"[3D EXPORT] Failed: {e}", "ERROR")
            self.after(0, lambda err=str(e): self._on_done(None, err))
        finally:
            self._rendering = False
            self.app.export_in_progress = False

    def _update_progress(self, frac, msg):
        if not self.winfo_exists():
            return
        self.progress["value"] = max(0.0, min(100.0, float(frac) * 100.0))
        self.status_var.set(msg)

    def _on_done(self, results, err):
        if not self.winfo_exists():
            return
        self.render_btn.config(state="normal", text="RENDER SELECTED")
        if err:
            self.status_var.set(f"Export failed: {err}")
            messagebox.showerror("Export failed", err, parent=self)
            return
        self.progress["value"] = 100.0
        self.open_dir_btn.config(state="normal")
        names = ", ".join(os.path.basename(p) for _, p, _ in results)
        self.status_var.set(f"Done! Exported {len(results)} file(s): {names}")
