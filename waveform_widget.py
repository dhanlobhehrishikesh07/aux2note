"""
waveform_widget.py
The visual, audio-editor-style timeline: a ruler on top and one draggable
waveform "strip" per track underneath, all sharing the same pixels-per-second
scale so you can slide any track left/right with the mouse to line it up
against any other track.

Layout notes (production-UX fix):
  The per-track controls (name/arm/mute/solo/loop/FX/volume/pan) live in a
  FROZEN header column that only scrolls vertically. The waveform area
  scrolls both ways. Previously the controls were baked into the same
  horizontally-scrolling strip as the waveform, so scrolling right on a long
  arrangement scrolled the controls out of view along with it - you lost
  access to mute/solo/arm/FX for every track the moment you scrolled to see
  later material. TrackHeader (controls) and WaveformCanvas (draggable clip)
  are now two independent widgets kept in sync by the small TrackStrip
  manager below and by app.py, which places one in the frozen header panel
  and the other in the scrolling timeline panel.
"""

import tkinter as tk
from tkinter import ttk


TRACK_ROW_HEIGHT = 96
CONTROL_COL_WIDTH = 230
ROW_PAD_Y = 2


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
    """The time ruler above the waveform area. It is itself a scrollable
    canvas (scrollregion == full arrangement width) so it can be kept in
    horizontal lock-step with the waveform timeline via xview - without a
    configured scrollregion, calling xview() on it is a silent no-op and the
    ruler stops tracking the visible window the moment you scroll right,
    showing the wrong time markers."""

    def __init__(self, master, view: TimelineView, sample_rate, width_px=2400, **kw):
        super().__init__(master, height=28, bg="#0A0A0A", highlightthickness=0, **kw)
        self.view = view
        self.sample_rate = sample_rate
        self.width_px = width_px
        self.playhead_line = None
        self.configure(scrollregion=(0, 0, self.width_px, 28))
        self.redraw()

    def set_width_px(self, width_px):
        self.width_px = width_px
        self.configure(scrollregion=(0, 0, self.width_px, 28))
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
        self.configure(scrollregion=(0, 0, self.width_px, 28))
        self.playhead_line = self.create_line(0, 0, 0, 28, fill="#FF3333", width=2)

    def set_playhead_seconds(self, sec):
        x = self.view.sec_to_px(sec)
        self.coords(self.playhead_line, x, 0, x, 28)

    def x_to_seconds(self, event_x):
        """Convert a click's widget-local x to an absolute timeline second,
        accounting for however far the ruler is currently scrolled."""
        frac = self.xview()[0]
        abs_x = frac * self.width_px + event_x
        return max(0.0, self.view.px_to_sec(abs_x))


class TrackHeader(ttk.Frame):
    """The frozen left-hand control column for one track: name, arm/mute/
    solo/loop, FX/remove buttons, volume + pan (with live numeric readouts).
    Lives in a non-horizontally-scrolling panel so it always stays visible."""

    def __init__(self, master, track, engine, on_change, on_remove, on_open_fx, **kw):
        super().__init__(master, **kw)
        self.track = track
        self.engine = engine
        self.on_change = on_change
        self.on_remove = on_remove
        self.on_open_fx = on_open_fx

        col = tk.Frame(self, bg="#1A1A1A", width=CONTROL_COL_WIDTH, height=TRACK_ROW_HEIGHT)
        col.pack(fill="both", expand=True)
        col.pack_propagate(False)
        self._col = col

        name_var = tk.StringVar(value=self.track.name)
        self._name_var = name_var

        def commit_name(*_):
            self.track.name = name_var.get()

        name_entry = tk.Entry(col, textvariable=name_var, bg="#2A2A2A", fg=self.track.color,
                               insertbackground="white", font=("Segoe UI", 9, "bold"), relief="flat")
        name_entry.place(x=6, y=4, width=CONTROL_COL_WIDTH - 12, height=20)
        name_entry.bind("<FocusOut>", commit_name)
        name_entry.bind("<Return>", commit_name)

        self.arm_var = tk.BooleanVar(value=self.track.armed)
        self.mute_var = tk.BooleanVar(value=self.track.mute)
        self.solo_var = tk.BooleanVar(value=self.track.solo)
        self.loop_var = tk.BooleanVar(value=self.track.loop_enabled)

        def toggle_arm():
            self.engine.arm_track(self.track, self.arm_var.get())
            self.on_change()

        def toggle_mute():
            self.track.mute = self.mute_var.get()
            self.on_change()

        def toggle_solo():
            self.track.solo = self.solo_var.get()
            self.on_change()

        def toggle_loop():
            if self.track.recording:
                # Recording + "loop this clip" are mutually exclusive by
                # design (see README) - revert the checkbox instead of
                # silently accepting a state the engine will ignore.
                self.loop_var.set(False)
                return
            self.track.loop_enabled = self.loop_var.get()
            self.on_change()

        chk_style = dict(bg="#1A1A1A", activebackground="#1A1A1A", selectcolor="#2A2A2A",
                          font=("Segoe UI", 8), anchor="w")
        self.arm_chk = tk.Checkbutton(col, text="ARM", variable=self.arm_var, command=toggle_arm,
                                       fg="#FF5555", **chk_style)
        self.arm_chk.place(x=4, y=26, width=56)
        tk.Checkbutton(col, text="MUTE", variable=self.mute_var, command=toggle_mute,
                        fg="#FFCC00", **chk_style).place(x=60, y=26, width=56)
        tk.Checkbutton(col, text="SOLO", variable=self.solo_var, command=toggle_solo,
                        fg="#00CFFF", **chk_style).place(x=116, y=26, width=56)
        tk.Checkbutton(col, text="LOOP CLIP", variable=self.loop_var, command=toggle_loop,
                        fg="#00FF66", **chk_style).place(x=4, y=48, width=90)

        ttk.Button(col, text="FX", width=4, command=lambda: self.on_open_fx(self.track)).place(x=100, y=47, width=40)
        ttk.Button(col, text="X", width=3, command=self._confirm_remove).place(x=146, y=47, width=30)

        tk.Label(col, text="VOL", bg="#1A1A1A", fg="#888888", font=("Segoe UI", 7)).place(x=4, y=68)
        self.vol_scale = tk.Scale(col, from_=0.0, to=2.0, resolution=0.01, orient="horizontal",
                                   showvalue=False, length=94, bg="#1A1A1A", fg="#00FF66",
                                   troughcolor="#2A2A2A", highlightthickness=0,
                                   command=self._on_vol_change)
        self.vol_scale.set(self.track.gain)
        self.vol_scale.place(x=34, y=64)
        self.vol_readout = tk.Label(col, text=self._fmt_vol(self.track.gain), bg="#1A1A1A",
                                     fg="#00FF66", font=("Consolas", 7), width=4, anchor="w")
        self.vol_readout.place(x=130, y=68)

        tk.Label(col, text="PAN", bg="#1A1A1A", fg="#888888", font=("Segoe UI", 7)).place(x=4, y=82)
        self.pan_scale = tk.Scale(col, from_=-1.0, to=1.0, resolution=0.05, orient="horizontal",
                                   showvalue=False, length=94, bg="#1A1A1A", fg="#00CFFF",
                                   troughcolor="#2A2A2A", highlightthickness=0,
                                   command=self._on_pan_change)
        self.pan_scale.set(self.track.pan)
        self.pan_scale.place(x=34, y=78)
        self.pan_readout = tk.Label(col, text=self._fmt_pan(self.track.pan), bg="#1A1A1A",
                                     fg="#00CFFF", font=("Consolas", 7), width=4, anchor="w")
        self.pan_readout.place(x=130, y=82)

    @staticmethod
    def _fmt_vol(v):
        return f"{v:.2f}x"

    @staticmethod
    def _fmt_pan(v):
        if abs(v) < 0.02:
            return "C"
        side = "L" if v < 0 else "R"
        return f"{abs(v):.2f}{side}"

    def _confirm_remove(self):
        from tkinter import messagebox
        if self.track.length > 0 or self.track.recording:
            ok = messagebox.askyesno(
                "Remove track",
                f"'{self.track.name}' has recorded audio on it. Remove this track anyway?\n"
                "This cannot be undone unless the project was already saved.")
            if not ok:
                return
        self.on_remove(self.track)

    def _on_vol_change(self, val):
        self.track.gain = float(val)
        self.vol_readout.config(text=self._fmt_vol(self.track.gain))

    def _on_pan_change(self, val):
        self.track.pan = float(val)
        self.pan_readout.config(text=self._fmt_pan(self.track.pan))

    def sync_from_model(self):
        """Refresh every checkbox/slider from the underlying Track without
        re-triggering their commands (Tk only fires a Checkbutton/Scale's
        `command` on direct user interaction, not on var.set()/set()). Used
        after any action that can change another track's state out from
        under it - e.g. arming one track auto-unarms the others, which
        previously left their ARM checkboxes visually still checked."""
        self.arm_var.set(self.track.armed)
        self.mute_var.set(self.track.mute)
        self.solo_var.set(self.track.solo)
        self.loop_var.set(self.track.loop_enabled)
        self.vol_scale.set(self.track.gain)
        self.pan_scale.set(self.track.pan)
        self.vol_readout.config(text=self._fmt_vol(self.track.gain))
        self.pan_readout.config(text=self._fmt_pan(self.track.pan))
        if self._name_var.get() != self.track.name:
            self._name_var.set(self.track.name)

    def set_recording_visual(self, is_recording):
        self._col.configure(bg="#241414" if is_recording else "#1A1A1A")


class WaveformCanvas(tk.Canvas):
    """The draggable waveform strip for one track (timeline area only, no
    controls)."""

    def __init__(self, master, track, view: TimelineView, on_change, width_px=2400, **kw):
        super().__init__(master, height=TRACK_ROW_HEIGHT, width=width_px,
                          bg="#0F0F0F", highlightthickness=0, **kw)
        self.track = track
        self.view = view
        self.on_change = on_change
        self.width_px = width_px

        self._drag_start_x = None
        self._drag_start_offset = None
        self._dragged = False

        self.bind("<ButtonPress-1>", self._drag_press)
        self.bind("<B1-Motion>", self._drag_motion)
        self.bind("<ButtonRelease-1>", self._drag_release)
        self.redraw()

    def redraw(self):
        c = self
        c.delete("all")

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
            else:
                c.create_text(10, TRACK_ROW_HEIGHT / 2, anchor="w", fill="#555555",
                               font=("Segoe UI", 9), text="Empty - ARM this track, then hit RECORD ARMED")
            return

        dur = self.track.duration_sec()
        x0 = self.view.sec_to_px(self.track.offset / self.track.sample_rate)
        w = max(2, int(self.view.sec_to_px(dur)))

        mid = TRACK_ROW_HEIGHT / 2
        mins, maxs = self.track.compute_peaks(w)
        if len(mins) == 0:
            return

        border = "#FF5555" if self.track.armed else self.track.color
        c.create_rectangle(x0, 6, x0 + w, TRACK_ROW_HEIGHT - 6, fill="#161616",
                            outline=border, width=2 if self.track.armed else 1, tags="clip")

        scale = (TRACK_ROW_HEIGHT / 2 - 8)
        n_cols = len(mins)
        if n_cols < w:
            # Stretch a short waveform (fewer computed columns than pixels
            # of screen width) across the full clip width instead of
            # bunching it into the first few pixels on the left.
            idx_map = [int(i * n_cols / w) for i in range(w)]
            mins = mins[idx_map]
            maxs = maxs[idx_map]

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
        self._dragged = False

    def _drag_motion(self, event):
        if self._drag_start_x is None or self.track.recording:
            return
        dx_px = event.x - self._drag_start_x
        if abs(dx_px) > 1:
            self._dragged = True
        dx_sec = self.view.px_to_sec(dx_px)
        new_offset = int(self._drag_start_offset + dx_sec * self.track.sample_rate)
        self.track.offset = max(0, new_offset)
        self.redraw()

    def _drag_release(self, event):
        self._drag_start_x = None
        self._drag_start_offset = None
        if self._dragged:
            self.on_change()
        self._dragged = False


class TrackStrip:
    """Manages the paired (frozen) TrackHeader + (scrolling) WaveformCanvas
    for one track and keeps them packed into their respective parent
    containers. Not a widget itself."""

    def __init__(self, header_parent, waveform_parent, track, engine, view: TimelineView,
                 on_change, on_remove, on_open_fx, width_px=2400):
        self.track = track
        self.header = TrackHeader(header_parent, track, engine, on_change, on_remove, on_open_fx)
        self.waveform = WaveformCanvas(waveform_parent, track, view, on_change, width_px=width_px)
        view.add_listener(self.redraw)

    def pack(self):
        self.header.pack(fill="x", pady=ROW_PAD_Y)
        self.waveform.pack(fill="x", pady=ROW_PAD_Y)

    def destroy(self):
        self.header.destroy()
        self.waveform.destroy()

    def redraw(self):
        self.waveform.redraw()
        self.header.set_recording_visual(self.track.recording)

    def sync_from_model(self):
        self.header.sync_from_model()
