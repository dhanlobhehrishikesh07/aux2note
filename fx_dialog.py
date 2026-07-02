"""
fx_dialog.py
A per-track "effects rack" window: full equalizer, compressor, distortion,
delay/echo and reverb, all editable live while the engine keeps running.
"""

import tkinter as tk
from tkinter import ttk


class FxDialog(tk.Toplevel):
    def __init__(self, master, track):
        super().__init__(master)
        self.track = track
        self.title(f"FX Rack - {track.name}")
        self.configure(bg="#121212")
        self.geometry("480x620")
        self.resizable(False, False)

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=8)

        self._build_eq_tab(nb)
        self._build_comp_tab(nb)
        self._build_dist_tab(nb)
        self._build_delay_tab(nb)
        self._build_reverb_tab(nb)

    # ------------------------------------------------------------------ #
    def _slider(self, parent, label, frm, to, get, set_, resolution=0.01, row=0):
        tk.Label(parent, text=label, bg="#1E1E1E", fg="#CCCCCC", font=("Segoe UI", 9)
                 ).grid(row=row, column=0, sticky="w", padx=6, pady=4)
        s = tk.Scale(parent, from_=frm, to=to, resolution=resolution, orient="horizontal",
                     bg="#1E1E1E", fg="#00FF66", troughcolor="#2A2A2A", highlightthickness=0,
                     length=260, command=lambda v: set_(float(v)))
        s.set(get())
        s.grid(row=row, column=1, sticky="ew", padx=6, pady=4)
        return s

    def _check(self, parent, label, get, set_, row=0, col=0):
        var = tk.BooleanVar(value=get())

        def cb():
            set_(var.get())

        tk.Checkbutton(parent, text=label, variable=var, command=cb, bg="#121212",
                        activebackground="#121212", selectcolor="#2A2A2A", fg="#00FF66",
                        font=("Segoe UI", 9, "bold")).grid(row=row, column=col, sticky="w", padx=6, pady=6)
        return var

    # ------------------------------------------------------------------ #
    def _build_eq_tab(self, nb):
        frame = tk.Frame(nb, bg="#121212")
        nb.add(frame, text="Equalizer")

        eq = self.track.effects.eq
        self._check(frame, "EQ Enabled", lambda: eq.enabled, lambda v: setattr(eq, "enabled", v), row=0)

        for i, band in enumerate(eq.bands):
            row_frame = tk.Frame(frame, bg="#1E1E1E")
            row_frame.grid(row=i + 1, column=0, columnspan=2, sticky="ew", padx=6, pady=3)
            self._slider(row_frame, f"{band.freq:>5.0f} Hz gain (dB)", -12.0, 12.0,
                         lambda b=band: b.gain_db, lambda v, b=band: b.set_gain(v), row=0)

    def _build_comp_tab(self, nb):
        frame = tk.Frame(nb, bg="#121212")
        nb.add(frame, text="Compressor")
        c = self.track.effects.compressor
        self._check(frame, "Compressor Enabled", lambda: c.enabled, lambda v: setattr(c, "enabled", v), row=0)
        self._slider(frame, "Threshold (dB)", -60.0, 0.0, lambda: c.threshold_db,
                     lambda v: setattr(c, "threshold_db", v), row=1)
        self._slider(frame, "Ratio", 1.0, 20.0, lambda: c.ratio, lambda v: setattr(c, "ratio", v), row=2)
        self._slider(frame, "Attack (ms)", 0.5, 100.0, lambda: c.attack_ms,
                     lambda v: setattr(c, "attack_ms", v), row=3)
        self._slider(frame, "Release (ms)", 20.0, 1000.0, lambda: c.release_ms,
                     lambda v: setattr(c, "release_ms", v), row=4)
        self._slider(frame, "Makeup Gain (dB)", 0.0, 24.0, lambda: c.makeup_db,
                     lambda v: setattr(c, "makeup_db", v), row=5)

    def _build_dist_tab(self, nb):
        frame = tk.Frame(nb, bg="#121212")
        nb.add(frame, text="Distortion")
        d = self.track.effects.distortion
        self._check(frame, "Distortion Enabled", lambda: d.enabled, lambda v: setattr(d, "enabled", v), row=0)
        self._slider(frame, "Drive", 0.0, 1.0, lambda: d.drive, lambda v: setattr(d, "drive", v), row=1)
        self._slider(frame, "Mix", 0.0, 1.0, lambda: d.mix, lambda v: setattr(d, "mix", v), row=2)

    def _build_delay_tab(self, nb):
        frame = tk.Frame(nb, bg="#121212")
        nb.add(frame, text="Delay / Echo")
        dl = self.track.effects.delay
        self._check(frame, "Delay Enabled", lambda: dl.enabled, lambda v: setattr(dl, "enabled", v), row=0)
        self._slider(frame, "Time (sec)", 0.02, 2.0, lambda: dl.time_sec,
                     lambda v: setattr(dl, "time_sec", v), row=1)
        self._slider(frame, "Feedback", 0.0, 0.95, lambda: dl.feedback,
                     lambda v: setattr(dl, "feedback", v), row=2)
        self._slider(frame, "Mix", 0.0, 1.0, lambda: dl.mix, lambda v: setattr(dl, "mix", v), row=3)

    def _build_reverb_tab(self, nb):
        frame = tk.Frame(nb, bg="#121212")
        nb.add(frame, text="Reverb")
        rv = self.track.effects.reverb
        self._check(frame, "Reverb Enabled", lambda: rv.enabled, lambda v: setattr(rv, "enabled", v), row=0)
        self._slider(frame, "Room Size", 0.0, 1.0, lambda: rv.room_size, rv.set_room_size, row=1)
        self._slider(frame, "Damping", 0.0, 1.0, lambda: rv.damping,
                     lambda v: setattr(rv, "damping", v), row=2)
        self._slider(frame, "Mix", 0.0, 1.0, lambda: rv.mix, lambda v: setattr(rv, "mix", v), row=3)
