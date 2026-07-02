"""
waveform_widget.py
The visual, audio-editor-style timeline: a ruler on top and one draggable
waveform "strip" per track underneath, all sharing the same pixels-per-second
scale so you can slide any track left/right with the mouse to line it up
against any other track.
"""

import tkinter as tk
from tkinter import ttk


TRACK_ROW_HEIGHT = 96
CONTROL_COL_WIDTH = 230


class TimelineView:
    """Shared horizontal scale (pixels-per-second) + scroll offset used by the
    ruler and every track strip so they all stay in sync."""

    def __init__(self, px_per_sec=80.0):
        self.px_per_sec = px_per_sec
        self.listeners = []

    def sec_to_px(self, sec):
        return sec * self.px_per_sec

    def px_to_sec(self, px):
        return px / self.px_per_sec

    def zoom(self, factor):
        self.px_per_sec = max(10.0, min(2000.0, self.px_per_sec * factor))
        self._notify()

    def add_listener(self, fn):
        self.listeners.append(fn)

    def _notify(self):
        for fn in self.listeners:
            fn()


class TimelineRuler(tk.Canvas):
    def __init__(self, master, view: TimelineView, sample_rate, width_px=2400, **kw):
        super().__init__(master, height=28, bg="#0A0A0A", highlightthickness=0, width=width_px, **kw)
        self.view = view
        self.sample_rate = sample_rate
        self.width_px = width_px
        self.playhead_line = None
        self.redraw()

    def redraw(self):
        self.delete("all")
        px_per_sec = self.view.px_per_sec
        total_sec = self.width_px / px_per_sec
        step = 1
        if px_per_sec < 40:
            step = 5
        if px_per_sec < 15:
            step = 15
        t = 0
        while t <= total_sec:
            x = self.view.sec_to_px(t)
            self.create_line(x, 0, x, 28, fill="#333333")
            self.create_text(x + 3, 4, anchor="nw", fill="#888888", font=("Consolas", 8),
                              text=f"{int(t // 60):02d}:{int(t % 60):02d}")
            t += step
        self.playhead_line = self.create_line(0, 0, 0, 28, fill="#FF3333", width=2)

    def set_playhead_seconds(self, sec):
        x = self.view.sec_to_px(sec)
        self.coords(self.playhead_line, x, 0, x, 28)


class TrackStrip(ttk.Frame):
    """One horizontal row: left-hand control column + right-hand draggable
    waveform canvas for a single Track."""

    def __init__(self, master, track, engine, view: TimelineView, on_change, on_remove,
                 on_open_fx, width_px=2400, **kw):
        super().__init__(master, **kw)
        self.track = track
        self.engine = engine
        self.view = view
        self.on_change = on_change
        self.on_remove = on_remove
        self.on_open_fx = on_open_fx
        self.width_px = width_px

        self._drag_start_x = None
        self._drag_start_offset = None

        self.columnconfigure(1, weight=1)
        self._build_controls()
        self._build_canvas()
        self.view.add_listener(self.redraw)

    # ------------------------------------------------------------------ #
    def _build_controls(self):
        col = tk.Frame(self, bg="#1A1A1A", width=CONTROL_COL_WIDTH, height=TRACK_ROW_HEIGHT)
        col.grid(row=0, column=0, sticky="ns")
        col.grid_propagate(False)

        name_var = tk.StringVar(value=self.track.name)

        def commit_name(*_):
            self.track.name = name_var.get()

        name_entry = tk.Entry(col, textvariable=name_var, bg="#2A2A2A", fg=self.track.color,
                               insertbackground="white", font=("Segoe UI", 9, "bold"), relief="flat")
        name_entry.place(x=6, y=4, width=CONTROL_COL_WIDTH - 12, height=20)
        name_entry.bind("<FocusOut>", commit_name)
        name_entry.bind("<Return>", commit_name)

        # Arm / Mute / Solo / Loop checkboxes
        self.arm_var = tk.BooleanVar(value=self.track.armed)
        self.mute_var = tk.BooleanVar(value=self.track.mute)
        self.solo_var = tk.BooleanVar(value=self.track.solo)
        self.loop_var = tk.BooleanVar(value=self.track.loop_enabled)

        def toggle_arm():
            self.engine.arm_track(self.track, self.arm_var.get())
            self.on_change()

        def toggle_mute():
            self.track.mute = self.mute_var.get()

        def toggle_solo():
            self.track.solo = self.solo_var.get()

        def toggle_loop():
            self.track.loop_enabled = self.loop_var.get()

        chk_style = dict(bg="#1A1A1A", activebackground="#1A1A1A", selectcolor="#2A2A2A",
                          font=("Segoe UI", 8), anchor="w")
        tk.Checkbutton(col, text="ARM", variable=self.arm_var, command=toggle_arm,
                        fg="#FF5555", **chk_style).place(x=4, y=26, width=56)
        tk.Checkbutton(col, text="MUTE", variable=self.mute_var, command=toggle_mute,
                        fg="#FFCC00", **chk_style).place(x=60, y=26, width=56)
        tk.Checkbutton(col, text="SOLO", variable=self.solo_var, command=toggle_solo,
                        fg="#00CFFF", **chk_style).place(x=116, y=26, width=56)
        tk.Checkbutton(col, text="LOOP CLIP", variable=self.loop_var, command=toggle_loop,
                        fg="#00FF66", **chk_style).place(x=4, y=48, width=90)

        ttk.Button(col, text="FX", width=4, command=lambda: self.on_open_fx(self.track)).place(x=100, y=47, width=40)
        ttk.Button(col, text="X", width=3, command=lambda: self.on_remove(self.track)).place(x=146, y=47, width=30)

        # Volume ("intensity") slider
        tk.Label(col, text="VOL", bg="#1A1A1A", fg="#888888", font=("Segoe UI", 7)).place(x=4, y=68)
        self.vol_scale = tk.Scale(col, from_=0.0, to=2.0, resolution=0.01, orient="horizontal",
                                   showvalue=False, length=110, bg="#1A1A1A", fg="#00FF66",
                                   troughcolor="#2A2A2A", highlightthickness=0,
                                   command=self._on_vol_change)
        self.vol_scale.set(self.track.gain)
        self.vol_scale.place(x=34, y=64)

        tk.Label(col, text="PAN", bg="#1A1A1A", fg="#888888", font=("Segoe UI", 7)).place(x=150, y=68)
        self.pan_scale = tk.Scale(col, from_=-1.0, to=1.0, resolution=0.05, orient="horizontal",
                                   showvalue=False, length=60, bg="#1A1A1A", fg="#00CFFF",
                                   troughcolor="#2A2A2A", highlightthickness=0,
                                   command=self._on_pan_change)
        self.pan_scale.set(self.track.pan)
        self.pan_scale.place(x=150, y=80, width=70)

    def _on_vol_change(self, val):
        self.track.gain = float(val)

    def _on_pan_change(self, val):
        self.track.pan = float(val)

    # ------------------------------------------------------------------ #
    def _build_canvas(self):
        self.canvas = tk.Canvas(self, height=TRACK_ROW_HEIGHT, width=self.width_px,
                                 bg="#0F0F0F", highlightthickness=0)
        self.canvas.grid(row=0, column=1, sticky="nsew")
        self.canvas.bind("<ButtonPress-1>", self._drag_press)
        self.canvas.bind("<B1-Motion>", self._drag_motion)
        self.canvas.bind("<ButtonRelease-1>", self._drag_release)
        self.redraw()

    def redraw(self):
        c = self.canvas
        c.delete("all")
        c.configure(bg="#0F0F0F")

        # subtle grid
        px_per_sec = self.view.px_per_sec
        total_sec = self.width_px / px_per_sec
        t = 0
        while t <= total_sec:
            x = self.view.sec_to_px(t)
            c.create_line(x, 0, x, TRACK_ROW_HEIGHT, fill="#1C1C1C")
            t += 1

        if self.track.length == 0:
            if self.track.recording:
                c.create_text(10, TRACK_ROW_HEIGHT / 2, anchor="w", fill="#FF3333",
                               font=("Segoe UI", 9, "bold"), text="\u25CF RECORDING...")
            return

        dur = self.track.duration_sec()
        x0 = self.view.sec_to_px(self.track.offset / self.track.sample_rate)
        w = max(2, int(self.view.sec_to_px(dur)))

        mid = TRACK_ROW_HEIGHT / 2
        mins, maxs = self.track.compute_peaks(w)
        if len(mins) == 0:
            return

        # clip background
        c.create_rectangle(x0, 6, x0 + w, TRACK_ROW_HEIGHT - 6, fill="#161616",
                            outline=self.track.color, width=1, tags="clip")

        scale = (TRACK_ROW_HEIGHT / 2 - 8)
        points_top = []
        points_bot = []
        for i, (mn, mx) in enumerate(zip(mins, maxs)):
            x = x0 + i
            points_top.append((x, mid - mx * scale))
            points_bot.append((x, mid - mn * scale))
        poly = []
        poly.extend(points_top)
        poly.extend(reversed(points_bot))
        if len(poly) >= 4:
            c.create_polygon(poly, fill=self.track.color, outline="", stipple="", tags="clip")

        c.create_text(x0 + 6, 10, anchor="nw", fill="#DDDDDD", font=("Consolas", 8),
                       text=f"{self.track.name}  ({dur:.2f}s)"
                            + ("  \u21BB loop" if self.track.loop_enabled else ""))

    # ------------------------------------------------------------------ #
    # Drag to reposition the clip along the timeline
    # ------------------------------------------------------------------ #
    def _drag_press(self, event):
        self._drag_start_x = event.x
        self._drag_start_offset = self.track.offset

    def _drag_motion(self, event):
        if self._drag_start_x is None or self.track.recording:
            return
        dx_px = event.x - self._drag_start_x
        dx_sec = self.view.px_to_sec(dx_px)
        new_offset = int(self._drag_start_offset + dx_sec * self.track.sample_rate)
        self.track.offset = max(0, new_offset)
        self.redraw()

    def _drag_release(self, event):
        self._drag_start_x = None
        self._drag_start_offset = None
        self.on_change()
