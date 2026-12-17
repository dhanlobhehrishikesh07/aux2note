"""Quad 4.0 tab: presets, placement guide, speaker test and 4-speaker file playback."""
import tkinter as tk
from tkinter import filedialog, ttk

import numpy as np

import quad_core as qc
from tabs import BaseTab


class Tab(BaseTab):
    title = "Quad 4.0"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.preset = tk.StringVar(value=next(iter(qc.PRESETS)))
        self.device = tk.StringVar()
        self.front = tk.StringVar(value="1.2")
        self.spacing = tk.StringVar(value="0.75")
        self.behind = tk.StringVar(value="0.75")
        self.trim = tk.DoubleVar(value=0.0)
        self.swap = tk.BooleanVar(value=True)
        self._devices = {}

        box = ttk.Frame(self, padding=12)
        box.pack(fill="both", expand=True)

        def row(label, widget_maker):
            f = ttk.Frame(box)
            f.pack(fill="x", pady=3)
            ttk.Label(f, text=label, width=34).pack(side="left")
            w = widget_maker(f)
            w.pack(side="left")
            return w

        self.dev_box = row("4-channel output device",
                           lambda f: ttk.Combobox(f, textvariable=self.device, state="readonly", width=60))
        cb = row("Preset", lambda f: ttk.Combobox(f, textvariable=self.preset, state="readonly",
                                                  values=list(qc.PRESETS), width=34))
        cb.bind("<<ComboboxSelected>>", lambda e: self.show_guide())
        for label, var in (("Altec: head to each satellite (m)", self.front),
                           ("CTK speaker centre spacing (m)", self.spacing),
                           ("CTK distance behind head (m)", self.behind)):
            e = row(label, lambda f, v=var: ttk.Entry(f, textvariable=v, width=8))
            e.bind("<KeyRelease>", lambda ev: self.show_guide())
        row("Rear level trim (dB)", lambda f: tk.Scale(f, variable=self.trim, from_=-12, to=12,
                                                       orient="horizontal", resolution=0.5, length=240))
        row("CTK keys face the listener", lambda f: ttk.Checkbutton(f, text="swap rear L/R", variable=self.swap))

        btns = ttk.Frame(box)
        btns.pack(fill="x", pady=8)
        for text, order in (("Front L", ["FL"]), ("Front R", ["FR"]), ("Rear L", ["RL"]),
                            ("Rear R", ["RR"]), ("Circle test", ["FL", "FR", "RR", "RL"])):
            ttk.Button(btns, text=text, command=lambda o=order: self.test(o)).pack(side="left", padx=3)
        ttk.Button(btns, text="Play file (4 speakers)...", command=self.play_file).pack(side="left", padx=12)
        ttk.Button(btns, text="Stop", command=self.stop).pack(side="left")

        self.status = ttk.Label(box, text="", wraplength=800, justify="left")
        self.status.pack(fill="x", pady=4)
        self.guide = ttk.Label(box, text="", justify="left")
        self.guide.pack(fill="x")
        self.show_guide()

    def on_show(self):
        self.scan()

    def scan(self):
        try:
            import sounddevice as sd
            apis = sd.query_hostapis()
            self._devices = {"%d: %s [%s] %d ch" % (i, d["name"], apis[d["hostapi"]]["name"],
                             d["max_output_channels"]): (i, d)
                             for i, d in enumerate(sd.query_devices()) if d["max_output_channels"] >= 4}
        except Exception as e:
            self.status.configure(text="Device scan failed: %s" % e)
            return
        names = sorted(self._devices, key=lambda n: "WASAPI" not in n)
        self.dev_box["values"] = names
        if self.device.get() not in names:
            self.device.set(names[0] if names else "")
        if not names:
            self.status.configure(text="No 4-channel device found. Set Windows speakers to Quadraphonic, "
                                       "then restart the app.")

    def _geo(self):
        p = qc.PRESETS[self.preset.get()]
        vals = [float(v.get()) for v in (self.front, self.spacing, self.behind)]
        if min(vals) <= 0 or max(vals) > 10:
            raise ValueError("distances must be between 0 and 10 m")
        return p, qc.geometry(p["angle"], *vals)

    def show_guide(self):
        try:
            p, g = self._geo()
        except ValueError:
            self.guide.configure(text="Enter distances in metres, for example 1.2")
            return
        self.guide.configure(text=(
            "PLACEMENT (all speakers near ear height, pointing at your head)\n"
            "Front (Altec): %d deg left and right. Put satellites %.2f m apart, %.2f m ahead of you.\n"
            "Subwoofer: on the floor in front.\n"
            "Rear (CTK): centred %s m behind your head = %.0f deg left and right, %.2f m away.\n"
            "Delay added by the app: front %.2f ms, rear %.2f ms (+%.0f ms preset)."
            % (p["angle"], g["front_width_m"], g["front_ahead_m"], self.behind.get(), g["rear_az"],
               g["rear_m"], g["front_delay_ms"], g["rear_delay_ms"], p["extra_ms"])))

    def _play(self, quad, sr):
        import sounddevice as sd
        idx, d = self._devices[self.device.get()]
        sd.play(qc.to_device(quad, d["max_output_channels"]), sr, device=idx)

    def _ready(self):
        if not self._devices:
            self.scan()
        if self.device.get() not in self._devices:
            raise RuntimeError("no 4-channel output device selected")
        return int(self._devices[self.device.get()][1]["default_samplerate"])

    def test(self, order):
        try:
            sr = self._ready()
            self._play(qc.test_signal(sr, order, self.swap.get()), sr)
            self.status.configure(text="You should hear, in this order: " + " > ".join(order))
        except Exception as e:
            self.status.configure(text="Cannot play: %s (unmount the looper first)" % e)

    def play_file(self):
        path = filedialog.askopenfilename(filetypes=[("Audio", "*.wav *.mp3 *.flac *.ogg"), ("All", "*.*")])
        if not path:
            return
        try:
            import soundfile as sf
            from scipy.signal import resample_poly
            sr = self._ready()
            data, fsr = sf.read(path, dtype="float64", always_2d=True)
            data = data[:, :2] if data.shape[1] >= 2 else np.repeat(data, 2, axis=1)
            if fsr != sr:
                data = resample_poly(data, sr, fsr, axis=0)
            p, g = self._geo()
            self._play(qc.upmix(data, sr, p, g, self.trim.get(), self.swap.get()), sr)
            self.status.configure(text="Playing with preset: " + self.preset.get())
        except Exception as e:
            self.status.configure(text="Cannot play: %s (unmount the looper first)" % e)

    def stop(self):
        try:
            import sounddevice as sd
            sd.stop()
        except Exception as e:
            self.status.configure(text=str(e))
