"""
tab_spatial.py
The 3D Stage tab (sixth tab, Ctrl+6): live interactive 3D spatial sound stage,
manual revolution/rotation wheel, recorded motion paths, 100-instrument bulk
choreography presets, and direct 3D / Dolby Atmos export.

Pure Tkinter 3D perspective renderer (zero OpenGL / external GUI dependencies).
Animates smoothly at ~30 FPS while visible so every instrument visibly revolves
in 3D space in real time during playback.
"""

import math
import tkinter as tk
from tkinter import ttk

import spatial_audio as sa
from scroll_frame import ScrollableFrame, bind_wheel
from tabs import BaseTab
import ui_theme as theme

ANIM_MS = 33
STAGE_EXTENT = 5.0
_SHIFT_BIT = 0x1

ATMOS_SPEAKER_MARKERS = (
    ("L", -30, 0, 4.8),
    ("R", 30, 0, 4.8),
    ("C", 0, 0, 4.8),
    ("Ls", -90, 0, 4.8),
    ("Rs", 90, 0, 4.8),
    ("Lrs", -135, 0, 4.8),
    ("Rrs", 135, 0, 4.8),
    ("Ltf", -45, 45, 4.8),
    ("Rtf", 45, 45, 4.8),
    ("Ltr", -135, 45, 4.8),
    ("Rtr", 135, 45, 4.8),
)


class _Camera3D:
    """Perspective orbit camera looking at (0, 0, 0.25)."""

    def __init__(self):
        self.yaw_deg = 28.0
        self.pitch_deg = 32.0
        self.distance = 13.5
        self.fov_scale = 1.25
        self.target_z = 0.25

    def set_preset(self, name):
        if name == "top":
            self.yaw_deg, self.pitch_deg, self.distance = 0.0, 88.0, 13.0
        elif name == "front":
            self.yaw_deg, self.pitch_deg, self.distance = 0.0, 8.0, 13.0
        elif name == "side":
            self.yaw_deg, self.pitch_deg, self.distance = 90.0, 12.0, 13.0
        else:
            self.yaw_deg, self.pitch_deg, self.distance = 28.0, 32.0, 13.5

    def _basis(self):
        yaw = math.radians(self.yaw_deg)
        pitch = math.radians(sa.clamp(self.pitch_deg, -20.0, 89.0))
        cp, sp = math.cos(pitch), math.sin(pitch)
        sy, cy = math.sin(yaw), math.cos(yaw)
        cx = -self.distance * cp * sy
        cy_pos = -self.distance * cp * cy
        cz = self.target_z + self.distance * sp

        fx, fy, fz = -cx, -cy_pos, self.target_z - cz
        flen = math.sqrt(fx * fx + fy * fy + fz * fz) or 1.0
        fx, fy, fz = fx / flen, fy / flen, fz / flen

        rx, ry, rz = fy, -fx, 0.0
        rlen = math.hypot(rx, ry)
        if rlen < 1e-6:
            rx, ry = 1.0, 0.0
        else:
            rx, ry = rx / rlen, ry / rlen

        ux = ry * fz - rz * fy
        uy = rz * fx - rx * fz
        uz = rx * fy - ry * fx
        return (cx, cy_pos, cz), (rx, ry, rz), (ux, uy, uz), (fx, fy, fz)

    def project(self, x, y, z, w, h):
        (cx, cy, cz), (rx, ry, rz), (ux, uy, uz), (fx, fy, fz) = self._basis()
        dx, dy, dz = x - cx, y - cy, z - cz
        depth = dx * fx + dy * fy + dz * fz
        if depth <= 0.3:
            return None
        px = dx * rx + dy * ry + dz * rz
        py = dx * ux + dy * uy + dz * uz
        focal = min(w, h) * self.fov_scale
        scale = focal / depth
        sx = w * 0.5 + px * scale
        sy = h * 0.52 - py * scale
        return sx, sy, depth, scale

    def unproject_to_z_plane(self, sx, sy, w, h, z_plane):
        (cx, cy, cz), (rx, ry, rz), (ux, uy, uz), (fx, fy, fz) = self._basis()
        focal = max(1.0, min(w, h) * self.fov_scale)
        nx = (sx - w * 0.5) / focal
        ny = (h * 0.52 - sy) / focal
        dx = fx + nx * rx + ny * ux
        dy = fy + nx * ry + ny * uy
        dz = fz + nx * rz + ny * uz
        if abs(dz) < 1e-5:
            return None
        t = (z_plane - cz) / dz
        if t <= 0.1:
            return None
        wx = sa.clamp(cx + t * dx, -8.5, 8.5)
        wy = sa.clamp(cy + t * dy, -8.5, 8.5)
        return wx, wy


class _RotationWheel(tk.Canvas):
    """Interactive 360-degree manual revolution/rotation dial widget."""

    def __init__(self, parent, on_angle, size=92):
        p = theme.PALETTE
        super().__init__(parent, width=size, height=size, bg=p["surface1"],
                         highlightthickness=0, bd=0, cursor="hand2")
        self._on_angle = on_angle
        self._size = size
        self._angle = 0.0
        self.bind("<ButtonPress-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<Double-Button-1>", self._reset)
        self.redraw()

    def set_angle(self, deg):
        self._angle = sa.wrap_deg(deg)
        self.redraw()

    def _reset(self, _event=None):
        self._angle = 0.0
        self.redraw()
        self._on_angle(0.0)

    def _drag(self, event):
        cx = self._size * 0.5
        cy = self._size * 0.5
        dx = event.x - cx
        dy = cy - event.y
        if dx * dx + dy * dy < 9:
            return
        deg = sa.wrap_deg(math.degrees(math.atan2(dx, dy)))
        self._angle = deg
        self.redraw()
        self._on_angle(deg)

    def redraw(self):
        self.delete("all")
        p = theme.PALETTE
        s = self._size
        cx, cy = s * 0.5, s * 0.5
        r = s * 0.42
        self.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#111111", outline="#444444", width=2)
        for deg in (0, 90, 180, -90):
            rad = math.radians(deg)
            x0, y0 = cx + (r - 6) * math.sin(rad), cy - (r - 6) * math.cos(rad)
            x1, y1 = cx + r * math.sin(rad), cy - r * math.cos(rad)
            self.create_line(x0, y0, x1, y1, fill="#555555", width=1)
        rad = math.radians(self._angle)
        hx = cx + (r - 8) * math.sin(rad)
        hy = cy - (r - 8) * math.cos(rad)
        self.create_line(cx, cy, hx, hy, fill=p["accent"], width=2)
        self.create_oval(hx - 5, hy - 5, hx + 5, hy + 5, fill=p["accent"], outline="#FFFFFF", width=1)
        self.create_text(cx, cy, text=f"{self._angle:+.0f}°", fill=p["text"],
                         font=theme.font("SMALL"))


class Tab(BaseTab):
    title = "3D Stage"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.engine = app.engine
        self.cam = _Camera3D()
        self.selected_track_id = None
        self._recording_motion = False
        self._syncing_ui = False
        self._anim_id = None
        self._screen_hits = []
        self._drag_mode = None
        self._drag_track = None
        self._drag_last = (0, 0)
        self._drag_z0 = 0.0
        self._hover_track_id = None
        self._last_track_sig = None

        self.show_trails_var = tk.BooleanVar(value=False)
        self.show_speakers_var = tk.BooleanVar(value=True)
        self.show_all_labels_var = tk.BooleanVar(value=False)

        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        self._build_top_bar()
        self._build_main_area()
        self._sync_scene_controls()
        self._refresh_track_list()

        self.bind("<Destroy>", self._on_destroy_event, add="+")
        theme.add_scale_listener(self._on_scale)

    def _build_top_bar(self):
        p = theme.PALETTE
        bar = tk.Frame(self, bg=p["surface1"], padx=8, pady=6)
        bar.grid(row=0, column=0, sticky="ew")
        self.top_controls = bar

        self.scene_en_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            bar, text="3D ENGINE", variable=self.scene_en_var,
            command=self._on_scene_change, bg=p["surface1"], activebackground=p["surface1"],
            selectcolor=p["surface2"], fg=p["accent"], activeforeground=p["accent"],
            font=theme.font("UI_BOLD"),
        ).pack(side="left", padx=(0, 8))

        self.mt_lookahead_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            bar, text="MT LOOKAHEAD", variable=self.mt_lookahead_var,
            command=self._on_scene_change, bg=p["surface1"], activebackground=p["surface1"],
            selectcolor=p["surface2"], fg="#00CFFF", activeforeground="#00CFFF",
            font=theme.font("SMALL"),
        ).pack(side="left", padx=(0, 8))

        tk.Label(bar, text="Output:", bg=p["surface1"], fg=p["muted"],
                 font=theme.font("SMALL")).pack(side="left")
        self.listen_var = tk.StringVar(value=sa.LISTENING_LABELS["headphones"])
        self.listen_combo = ttk.Combobox(
            bar, textvariable=self.listen_var, state="readonly", width=26,
            values=[sa.LISTENING_LABELS[k] for k in sa.LISTENING_MODES],
        )
        self.listen_combo.pack(side="left", padx=(4, 10))
        self.listen_combo.bind("<<ComboboxSelected>>", lambda e: self._on_scene_change())

        tk.Label(bar, text="Stage Rot:", bg=p["surface1"], fg=p["muted"],
                 font=theme.font("SMALL")).pack(side="left")
        self.master_rot_var = tk.DoubleVar(value=0.0)
        self.master_rot_scale = tk.Scale(
            bar, from_=-180.0, to=180.0, resolution=1.0, orient="horizontal",
            variable=self.master_rot_var, showvalue=False, length=88,
            bg=p["surface1"], fg=p["accent"], troughcolor=p["surface2"],
            highlightthickness=0, bd=0, command=lambda v: self._on_scene_change(),
        )
        self.master_rot_scale.pack(side="left", padx=2)
        self.master_rot_scale.bind("<Double-Button-1>", lambda e: (self.master_rot_var.set(0.0), self._on_scene_change(), "break")[2])

        tk.Label(bar, text="Spin RPM:", bg=p["surface1"], fg=p["muted"],
                 font=theme.font("SMALL")).pack(side="left", padx=(6, 2))
        self.master_spin_var = tk.DoubleVar(value=0.0)
        self.master_spin_spin = tk.Spinbox(
            bar, from_=-20.0, to=20.0, increment=0.5, width=5,
            textvariable=self.master_spin_var, bg=p["surface2"], fg=p["text"],
            relief="flat", font=theme.font("MONO"), command=self._on_scene_change,
        )
        self.master_spin_spin.pack(side="left", padx=(0, 8))
        self.master_spin_spin.bind("<Return>", lambda e: self._on_scene_change())
        self.master_spin_spin.bind("<FocusOut>", lambda e: self._on_scene_change())

        tk.Label(bar, text="Room:", bg=p["surface1"], fg=p["muted"],
                 font=theme.font("SMALL")).pack(side="left")
        self.room_wet_var = tk.DoubleVar(value=0.24)
        self.room_scale = tk.Scale(
            bar, from_=0.0, to=1.0, resolution=0.02, orient="horizontal",
            variable=self.room_wet_var, showvalue=False, length=68,
            bg=p["surface1"], fg="#00CFFF", troughcolor=p["surface2"],
            highlightthickness=0, bd=0, command=lambda v: self._on_scene_change(),
        )
        self.room_scale.pack(side="left", padx=(2, 10))

        self.preset_var = tk.StringVar(value=sa.BULK_PRESETS[0][1])
        self.preset_combo = ttk.Combobox(
            bar, textvariable=self.preset_var, state="readonly", width=21,
            values=[lbl for _, lbl in sa.BULK_PRESETS],
        )
        self.preset_combo.pack(side="left", padx=(0, 4))
        ttk.Button(bar, text="APPLY ALL", style="Neutral.TButton",
                   command=self._apply_selected_preset).pack(side="left", padx=(0, 8))

        ttk.Button(bar, text="EXPORT 3D / ATMOS...", style="Action.TButton",
                   command=self._open_export_dialog).pack(side="right")

    def _build_main_area(self):
        p = theme.PALETTE
        body = ttk.Frame(self, padding=6)
        body.grid(row=1, column=0, sticky="nsew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)

        left = ttk.LabelFrame(body, text=" TRACKS (100+ READY) ", padding=6)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 6))
        left.rowconfigure(1, weight=1)

        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *a: self._refresh_track_list(force=True))
        f_ent = tk.Entry(left, textvariable=self.filter_var, width=22,
                         bg=p["surface2"], fg=p["text"], insertbackground="white",
                         relief="flat", font=theme.font("SMALL"))
        f_ent.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))

        cols = ("idx", "name", "on", "mode")
        self.track_tree = ttk.Treeview(left, columns=cols, show="headings", height=16, selectmode="browse")
        for col, text, w in (("idx", "#", 30), ("name", "Track", 104), ("on", "3D", 28), ("mode", "Motion", 62)):
            self.track_tree.heading(col, text=text)
            self.track_tree.column(col, width=theme.scaled(w), anchor="w", stretch=(col == "name"))
        self.track_tree.grid(row=1, column=0, sticky="nsew")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.track_tree.yview)
        sb.grid(row=1, column=1, sticky="ns")
        self.track_tree.configure(yscrollcommand=sb.set)
        self.track_tree.bind("<<TreeviewSelect>>", self._on_tree_select)

        lbtns = tk.Frame(left, bg=p["surface1"])
        lbtns.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(lbtns, text="All 3D On", style="Neutral.TButton",
                   command=lambda: self._quick_preset("enable_all")).pack(side="left", padx=(0, 4))
        ttk.Button(lbtns, text="All Off", style="Neutral.TButton",
                   command=lambda: self._quick_preset("disable_all")).pack(side="left")

        center = ttk.Frame(body)
        center.grid(row=0, column=1, sticky="nsew")
        center.rowconfigure(1, weight=1)
        center.columnconfigure(0, weight=1)

        cam_bar = tk.Frame(center, bg=p["surface1"], padx=6, pady=4)
        cam_bar.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        for key, lbl in (("persp", "3D"), ("top", "Top"), ("front", "Front"), ("side", "Side")):
            ttk.Button(cam_bar, text=lbl, style="Neutral.TButton",
                       command=lambda k=key: (self.cam.set_preset(k), self.redraw_stage())).pack(
                side="left", padx=2)
        ttk.Button(cam_bar, text="-", style="Neutral.TButton", width=2,
                   command=lambda: self._zoom_cam(1.18)).pack(side="left", padx=(6, 1))
        ttk.Button(cam_bar, text="+", style="Neutral.TButton", width=2,
                   command=lambda: self._zoom_cam(1.0 / 1.18)).pack(side="left", padx=1)

        for text, var in (("All Trails", self.show_trails_var),
                          ("Speaker Cage", self.show_speakers_var),
                          ("All Labels", self.show_all_labels_var)):
            tk.Checkbutton(
                cam_bar, text=text, variable=var, command=self.redraw_stage,
                bg=p["surface1"], activebackground=p["surface1"], selectcolor=p["surface2"],
                fg=p["muted"], activeforeground=p["text"], font=theme.font("SMALL"),
            ).pack(side="left", padx=5)

        tk.Label(
            cam_bar,
            text="Drag sphere: X/Y  |  Shift+Drag: Height Z  |  Drag bg: Orbit Camera",
            bg=p["surface1"], fg=p["muted"], font=theme.font("SMALL"),
        ).pack(side="right", padx=4)

        self.canvas = tk.Canvas(center, bg="#080A0F", highlightthickness=1,
                                highlightbackground=p["border"])
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", lambda e: self.redraw_stage())
        self.canvas.bind("<ButtonPress-1>", self._on_canvas_press)
        self.canvas.bind("<B1-Motion>", self._on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_canvas_release)
        self.canvas.bind("<ButtonPress-3>", self._on_canvas_rpress)
        self.canvas.bind("<B3-Motion>", self._on_canvas_drag)
        self.canvas.bind("<ButtonRelease-3>", self._on_canvas_release)
        self.canvas.bind("<Motion>", self._on_canvas_hover)
        bind_wheel(self.canvas, self._on_canvas_wheel)

        right_outer = ttk.LabelFrame(body, text=" TRACK 3D MOTION & MANUAL ROTATION ", padding=4)
        right_outer.grid(row=0, column=2, sticky="ns", padx=(6, 0))
        right_outer.rowconfigure(0, weight=1)
        right_outer.columnconfigure(0, weight=1)

        self.inspector_scroll = ScrollableFrame(right_outer, vertical=True, horizontal=False)
        self.inspector_scroll.grid(row=0, column=0, sticky="nsew")
        self.inspector_scroll.canvas.configure(width=theme.scaled(276))
        insp = self.inspector_scroll.body
        insp.columnconfigure(0, weight=1)

        self.sel_title_lbl = tk.Label(insp, text="No track selected", bg=p["bg"],
                                      fg=p["accent"], font=theme.font("UI_BOLD"), anchor="w")
        self.sel_title_lbl.grid(row=0, column=0, sticky="ew", padx=6, pady=(4, 4))

        self.tr_en_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            insp, text="Enable 3D Movement on Track", variable=self.tr_en_var,
            command=self._on_track_param_change, bg=p["bg"], activebackground=p["bg"],
            selectcolor=p["surface2"], fg=p["accent"], activeforeground=p["accent"],
            font=theme.font("UI_BOLD"), anchor="w",
        ).grid(row=1, column=0, sticky="ew", padx=6, pady=2)

        mrow = tk.Frame(insp, bg=p["bg"])
        mrow.grid(row=2, column=0, sticky="ew", padx=6, pady=4)
        tk.Label(mrow, text="Motion:", bg=p["bg"], fg=p["muted"], font=theme.font("SMALL")).pack(side="left")
        self.mode_var = tk.StringVar(value=sa.MOTION_LABELS["orbit_cw"])
        self.mode_combo = ttk.Combobox(
            mrow, textvariable=self.mode_var, state="readonly", width=21,
            values=[sa.MOTION_LABELS[m] for m in sa.MOTION_MODES],
        )
        self.mode_combo.pack(side="right", fill="x", expand=True, padx=(6, 0))
        self.mode_combo.bind("<<ComboboxSelected>>", lambda e: self._on_track_param_change())

        wheel_box = tk.Frame(insp, bg=p["surface1"], padx=8, pady=6)
        wheel_box.grid(row=3, column=0, sticky="ew", padx=6, pady=4)
        tk.Label(wheel_box, text="MANUAL REVOLUTION / ROTATION", bg=p["surface1"],
                 fg=p["accent"], font=theme.font("SMALL")).pack(anchor="w")

        w_mid = tk.Frame(wheel_box, bg=p["surface1"])
        w_mid.pack(fill="x", pady=4)
        self.rot_wheel = _RotationWheel(w_mid, self._on_wheel_rotate, size=theme.scaled(90))
        self.rot_wheel.pack(side="left", padx=(0, 8))

        rec_col = tk.Frame(w_mid, bg=p["surface1"])
        rec_col.pack(side="left", fill="both", expand=True)
        self.rec_motion_btn = ttk.Button(
            rec_col, text="\u25CF REC MOTION", style="Stop.TButton",
            command=self._toggle_record_motion,
        )
        self.rec_motion_btn.pack(fill="x", pady=(0, 3))
        ttk.Button(rec_col, text="USE RECORDED", style="Neutral.TButton",
                   command=self._use_recorded_path).pack(fill="x", pady=2)
        ttk.Button(rec_col, text="CLEAR PATH", style="Neutral.TButton",
                   command=self._clear_recorded_path).pack(fill="x", pady=2)

        p_foot = tk.Frame(wheel_box, bg=p["surface1"])
        p_foot.pack(fill="x")
        self.path_loop_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            p_foot, text="Loop path", variable=self.path_loop_var,
            command=self._on_track_param_change, bg=p["surface1"], activebackground=p["surface1"],
            selectcolor=p["surface2"], fg=p["text"], font=theme.font("SMALL"),
        ).pack(side="left")
        self.kf_lbl = tk.Label(p_foot, text="0 keyframes", bg=p["surface1"], fg=p["muted"],
                               font=theme.font("SMALL"))
        self.kf_lbl.pack(side="right")

        self._param_vars = {}
        self._param_lbls = {}
        specs = (
            ("manual_angle_deg", "Manual Rot (°)", -180.0, 180.0, 1.0),
            ("speed_rpm", "Orbit Speed (RPM)", -25.0, 25.0, 0.2),
            ("orbit_radius", "Orbit Radius (m)", 0.3, 8.0, 0.1),
            ("azimuth_deg", "Base Azimuth (°)", -180.0, 180.0, 1.0),
            ("elevation_deg", "Base Elevation (°)", -80.0, 80.0, 1.0),
            ("distance", "Static Dist (m)", 0.3, 10.0, 0.1),
            ("orbit_tilt_deg", "Orbit Tilt (°)", -75.0, 75.0, 1.0),
            ("height_amp", "Height Wave (m)", 0.0, 3.5, 0.05),
            ("height_freq_hz", "Height Freq (Hz)", 0.0, 1.5, 0.02),
            ("phase_deg", "Phase Offset (°)", -180.0, 180.0, 1.0),
            ("room_send", "3D Room Send", 0.0, 1.0, 0.02),
            ("spread", "Object Spread", 0.0, 1.0, 0.02),
        )
        sframe = tk.Frame(insp, bg=p["bg"])
        sframe.grid(row=4, column=0, sticky="ew", padx=6, pady=2)
        sframe.columnconfigure(1, weight=1)
        for row_i, (key, caption, lo, hi, res) in enumerate(specs):
            tk.Label(sframe, text=caption, bg=p["bg"], fg=p["muted"],
                     font=theme.font("SMALL"), anchor="w").grid(row=row_i * 2, column=0, sticky="w", pady=(3, 0))
            val_lbl = tk.Label(sframe, text="0.0", bg=p["bg"], fg=p["text"],
                               font=theme.font("MONO"), anchor="e")
            val_lbl.grid(row=row_i * 2, column=1, sticky="e", pady=(3, 0))
            var = tk.DoubleVar(value=0.0)
            sc = tk.Scale(
                sframe, from_=lo, to=hi, resolution=res, orient="horizontal",
                variable=var, showvalue=False, length=theme.scaled(240),
                bg=p["bg"], fg=p["accent"], troughcolor=p["surface2"],
                highlightthickness=0, bd=0,
                command=lambda _v, k=key: self._on_slider_move(k),
            )
            sc.grid(row=row_i * 2 + 1, column=0, columnspan=2, sticky="ew")
            self._param_vars[key] = var
            self._param_lbls[key] = val_lbl

    def selected_track(self):
        tracks = self.engine.tracks
        if not tracks:
            self.selected_track_id = None
            return None
        for t in tracks:
            if t.id == self.selected_track_id:
                return t
        self.selected_track_id = tracks[0].id
        return tracks[0]

    def _select_track(self, track):
        self.selected_track_id = track.id if track is not None else None
        self._sync_inspector()
        if track is not None and self.track_tree.exists(track.id):
            self.track_tree.selection_set(track.id)
            self.track_tree.see(track.id)
        self.redraw_stage()

    def _on_tree_select(self, _event=None):
        sel = self.track_tree.selection()
        if not sel:
            return
        tid = sel[0]
        if tid != self.selected_track_id:
            self.selected_track_id = tid
            self._sync_inspector()
            self.redraw_stage()

    def _refresh_track_list(self, force=False):
        tracks = self.engine.tracks
        filt = self.filter_var.get().strip().lower()
        sig = (
            filt,
            tuple((t.id, t.name, t.spatial.enabled, t.spatial.mode) for t in tracks),
        )
        if not force and sig == self._last_track_sig:
            return
        self._last_track_sig = sig

        self.track_tree.delete(*self.track_tree.get_children())
        for idx, t in enumerate(tracks, 1):
            if filt and filt not in t.name.lower() and filt not in str(idx):
                continue
            sp = t.spatial
            short_mode = sp.mode.replace("orbit_", "orb-").replace("recorded", "rec")
            self.track_tree.insert(
                "", "end", iid=t.id,
                values=(idx, t.name, "ON" if sp.enabled else "-", short_mode if sp.enabled else "-"),
            )
        t_sel = self.selected_track()
        if t_sel is not None and self.track_tree.exists(t_sel.id):
            self.track_tree.selection_set(t_sel.id)
        self._sync_inspector()

    def _sync_scene_controls(self):
        self._syncing_ui = True
        try:
            sc = self.engine.spatial_scene
            self.scene_en_var.set(bool(sc.enabled))
            self.mt_lookahead_var.set(bool(getattr(self.engine, 'lookahead_enabled', True)))
            self.listen_var.set(sa.LISTENING_LABELS.get(sc.listening_mode, sa.LISTENING_LABELS["headphones"]))
            self.master_rot_var.set(round(sc.master_rotation_deg, 1))
            self.master_spin_var.set(round(sc.master_spin_rpm, 2))
            self.room_wet_var.set(round(sc.room_wet, 2))
        finally:
            self._syncing_ui = False

    def _sync_inspector(self):
        self._syncing_ui = True
        try:
            t = self.selected_track()
            if t is None:
                self.sel_title_lbl.config(text="No tracks yet (add or import audio)", fg=theme.PALETTE["muted"])
                self.kf_lbl.config(text="0 keyframes")
                return
            sp = t.spatial
            self.sel_title_lbl.config(text=f"{t.name}", fg=t.color)
            self.tr_en_var.set(bool(sp.enabled))
            self.mode_var.set(sa.MOTION_LABELS.get(sp.mode, sa.MOTION_LABELS["static"]))
            self.path_loop_var.set(bool(sp.path_loop))
            self.rot_wheel.set_angle(sp.manual_angle_deg)
            self.kf_lbl.config(text=f"{len(sp.recorded_path)} keyframes")
            for k, var in self._param_vars.items():
                val = float(getattr(sp, k, 0.0))
                var.set(val)
                self._param_lbls[k].config(text=f"{val:.2f}")
        finally:
            self._syncing_ui = False

    def _on_scene_change(self):
        if self._syncing_ui:
            return
        sc = self.engine.spatial_scene
        sc.enabled = bool(self.scene_en_var.get())
        self.engine.lookahead_enabled = bool(self.mt_lookahead_var.get())
        self.engine.invalidate_lookahead()
        label = self.listen_var.get()
        for k, v in sa.LISTENING_LABELS.items():
            if v == label:
                sc.listening_mode = k
                break
        try:
            sc.master_rotation_deg = float(self.master_rot_var.get())
            sc.master_spin_rpm = sa.clamp(float(self.master_spin_var.get()), -30.0, 30.0)
            sc.room_wet = sa.clamp(float(self.room_wet_var.get()), 0.0, 1.0)
        except (ValueError, tk.TclError):
            pass
        self.redraw_stage()

    def _on_track_param_change(self):
        if self._syncing_ui:
            return
        t = self.selected_track()
        if t is None:
            return
        sp = t.spatial
        sp.enabled = bool(self.tr_en_var.get())
        mlabel = self.mode_var.get()
        for k, v in sa.MOTION_LABELS.items():
            if v == mlabel:
                sp.mode = k
                break
        sp.path_loop = bool(self.path_loop_var.get())
        self.engine.invalidate_lookahead()
        self._refresh_track_list(force=True)
        self.redraw_stage()

    def _on_slider_move(self, key):
        if self._syncing_ui:
            return
        t = self.selected_track()
        if t is None:
            return
        val = float(self._param_vars[key].get())
        self._param_lbls[key].config(text=f"{val:.2f}")
        sp = t.spatial
        setattr(sp, key, val)
        if not sp.enabled:
            sp.enabled = True
            self.tr_en_var.set(True)
        if key == "manual_angle_deg":
            self.rot_wheel.set_angle(val)
            self.engine.invalidate_lookahead()
        self._maybe_record_current_point(t)
        self.redraw_stage()

    def _on_wheel_rotate(self, deg):
        t = self.selected_track()
        if t is None:
            return
        sp = t.spatial
        sp.enabled = True
        sp.manual_angle_deg = float(deg)
        self._syncing_ui = True
        try:
            self.tr_en_var.set(True)
            self._param_vars["manual_angle_deg"].set(deg)
            self._param_lbls["manual_angle_deg"].config(text=f"{deg:.2f}")
        finally:
            self._syncing_ui = False
        self.engine.invalidate_lookahead()
        self._maybe_record_current_point(t)
        self.redraw_stage()

    def _toggle_record_motion(self):
        t = self.selected_track()
        if t is None:
            return
        self._recording_motion = not self._recording_motion
        if self._recording_motion:
            t.spatial.enabled = True
            self.tr_en_var.set(True)
            self.rec_motion_btn.config(text="\u25A0 STOP REC MOTION", style="Action.TButton")
            if self.engine.is_active and not self.engine.is_playing:
                self.app.toggle_play()
            self.app.log(f"[3D] Recording motion path for '{t.name}' — drag in 3D view or spin the manual wheel.", "SYS")
        else:
            self.rec_motion_btn.config(text="\u25CF REC MOTION", style="Stop.TButton")
            if len(t.spatial.recorded_path) >= 2:
                t.spatial.mode = "recorded"
                t.spatial.manual_angle_deg = 0.0
                self._sync_inspector()
                self._refresh_track_list(force=True)
                self.app.log(
                    f"[3D] Recorded {len(t.spatial.recorded_path)} motion keyframes for '{t.name}' (switched to Recorded Path).",
                    "SUCCESS",
                )
        self.redraw_stage()

    def _maybe_record_current_point(self, track):
        if not self._recording_motion or track is None:
            return
        t_sec = self.engine.playhead / float(self.engine.sample_rate)
        x, y, z, _, _, _ = track.spatial.evaluate(t_sec, master_rot_deg=0.0)
        track.spatial.record_point(t_sec, x, y, z)
        self.kf_lbl.config(text=f"{len(track.spatial.recorded_path)} keyframes")

    def _use_recorded_path(self):
        t = self.selected_track()
        if t is None:
            return
        if not t.spatial.recorded_path:
            self.app.log(f"[3D] '{t.name}' has no recorded motion path yet. Click REC MOTION and drag it.", "WARN")
            return
        t.spatial.enabled = True
        t.spatial.mode = "recorded"
        t.spatial.manual_angle_deg = 0.0
        self._sync_inspector()
        self.engine.invalidate_lookahead()
        self._refresh_track_list(force=True)
        self.redraw_stage()

    def _clear_recorded_path(self):
        t = self.selected_track()
        if t is None:
            return
        t.spatial.clear_recorded_path()
        if t.spatial.mode == "recorded":
            t.spatial.mode = "static"
        self._sync_inspector()
        self.engine.invalidate_lookahead()
        self._refresh_track_list(force=True)
        self.redraw_stage()

    def _apply_selected_preset(self):
        label = self.preset_var.get()
        key = next((k for k, lbl in sa.BULK_PRESETS if lbl == label), "carousel")
        self._quick_preset(key)

    def _quick_preset(self, key):
        tracks = self.engine.tracks
        if not tracks:
            return
        sa.apply_bulk_preset(tracks, key)
        self._refresh_track_list(force=True)
        self._sync_inspector()
        self.redraw_stage()
        self.app.log(f"[3D] Applied '{key}' preset to {len(tracks)} track(s).", "SUCCESS")

    def _open_export_dialog(self):
        self.app.export_mix()

    def _hit_test(self, x, y):
        for item in reversed(self._screen_hits):
            t, sx, sy, rad, wx, wy, wz = item
            if math.hypot(x - sx, y - sy) <= max(rad + 5.0, 12.0):
                return item
        return None

    def _on_canvas_hover(self, event):
        hit = self._hit_test(event.x, event.y)
        new_id = hit[0].id if hit is not None else None
        if new_id != self._hover_track_id:
            self._hover_track_id = new_id
            self.canvas.config(cursor="hand2" if hit else "fleur")
            if not self.engine.is_playing:
                self.redraw_stage()

    def _on_canvas_press(self, event):
        hit = self._hit_test(event.x, event.y)
        self._drag_last = (event.x, event.y)
        if hit is not None:
            t, _sx, _sy, _rad, wx, wy, wz = hit
            self._select_track(t)
            self._drag_track = t
            self._drag_z0 = wz
            state = event.state if isinstance(event.state, int) else 0
            self._drag_mode = "move_z" if (state & _SHIFT_BIT) else "move_xy"
            if not t.spatial.enabled:
                t.spatial.enabled = True
                self.tr_en_var.set(True)
            if not self._recording_motion and t.spatial.mode == "recorded":
                t.spatial.mode = "static"
        else:
            self._drag_mode = "orbit"
            self._drag_track = None

    def _on_canvas_rpress(self, event):
        self._drag_last = (event.x, event.y)
        ai_hit = getattr(self, "_ai_vocal_hit", None)
        if ai_hit is not None:
            ax, ay, ar = ai_hit
            if (event.x - ax) ** 2 + (event.y - ay) ** 2 <= (ar + 8) ** 2:
                self._drag_mode = "ai_vocal_el"; self._drag_track = None; return
        hit = self._hit_test(event.x, event.y)
        ai_hit = getattr(self, "_ai_vocal_hit", None)
        if ai_hit is not None:
            ax, ay, ar = ai_hit
            if (event.x - ax) ** 2 + (event.y - ay) ** 2 <= (ar + 8) ** 2:
                self._drag_mode = "ai_vocal_az"; self._drag_track = None; return
        if hit is not None:
            t, _sx, _sy, _rad, _wx, _wy, wz = hit
            self._select_track(t)
            self._drag_track = t
            self._drag_z0 = wz
            self._drag_mode = "move_z"
        else:
            self._drag_mode = "orbit"
            self._drag_track = None

    def _on_canvas_drag(self, event):
        dx = event.x - self._drag_last[0]
        dy = event.y - self._drag_last[1]
        self._drag_last = (event.x, event.y)

        if self._drag_mode == "ai_vocal_az":
            ps = self.engine.spatial_scene.params
            if "ai_vocal_az_deg" in ps:
                ps.set("ai_vocal_az_deg", round(sa.wrap_deg(float(ps["ai_vocal_az_deg"]) + dx * 0.8), 1), strict=False)
                for tn in ("mixer", "layout", "ai_live"):
                    tb = getattr(self.app, "tab_widgets", {}).get(tn)
                    if tb is not None and hasattr(tb, "sync_ai"): tb.sync_ai()
                self.redraw_stage()
            return
        if self._drag_mode == "ai_vocal_el":
            ps = self.engine.spatial_scene.params
            if "ai_vocal_elev_deg" in ps:
                ps.set("ai_vocal_elev_deg", round(sa.clamp(float(ps["ai_vocal_elev_deg"]) - dy * 0.4, -10.0, 45.0), 1), strict=False)
                for tn in ("mixer", "layout", "ai_live"):
                    tb = getattr(self.app, "tab_widgets", {}).get(tn)
                    if tb is not None and hasattr(tb, "sync_ai"): tb.sync_ai()
                self.redraw_stage()
            return
        if self._drag_mode == "orbit":
            self.cam.yaw_deg = sa.wrap_deg(self.cam.yaw_deg + dx * 0.45)
            self.cam.pitch_deg = sa.clamp(self.cam.pitch_deg + dy * 0.45, -15.0, 88.5)
            self.redraw_stage()
            return

        t = self._drag_track
        if t is None:
            return
        w = max(self.canvas.winfo_width(), 200)
        h = max(self.canvas.winfo_height(), 200)
        t_sec = self.engine.playhead / float(self.engine.sample_rate)
        mrot = self.engine.spatial_scene.effective_rotation_deg(t_sec)
        x, y, z, _, _, _ = t.spatial.evaluate(t_sec, master_rot_deg=mrot)

        if self._drag_mode == "move_xy":
            pt = self.cam.unproject_to_z_plane(event.x, event.y, w, h, self._drag_z0)
            if pt is None:
                return
            wx, wy = pt
            if abs(mrot) > 1e-9:
                wx, wy = sa.rotate_xy(wx, wy, -mrot)
            t.spatial.manual_angle_deg = 0.0
            if self._recording_motion:
                t.spatial.record_point(t_sec, wx, wy, self._drag_z0)
                t.spatial.set_position_cartesian(wx, wy, self._drag_z0)
            else:
                t.spatial.mode = "static"
                t.spatial.set_position_cartesian(wx, wy, self._drag_z0)
            self._sync_inspector()
            self.redraw_stage()

        elif self._drag_mode == "move_z":
            self._drag_z0 = sa.clamp(self._drag_z0 - dy * 0.035, -4.5, 4.5)
            wx, wy = x, y
            if abs(mrot) > 1e-9:
                wx, wy = sa.rotate_xy(wx, wy, -mrot)
            t.spatial.manual_angle_deg = 0.0
            if self._recording_motion:
                t.spatial.record_point(t_sec, wx, wy, self._drag_z0)
                t.spatial.set_position_cartesian(wx, wy, self._drag_z0)
            else:
                t.spatial.mode = "static"
                t.spatial.set_position_cartesian(wx, wy, self._drag_z0)
            self._sync_inspector()
            self.redraw_stage()

    def _on_canvas_release(self, _event):
        self._drag_mode = None
        self._drag_track = None
        self._refresh_track_list(force=True)

    def _on_canvas_wheel(self, direction, _event):
        self._zoom_cam(0.88 if direction > 0 else 1.14)
        return "break"

    def _zoom_cam(self, factor):
        self.cam.distance = sa.clamp(self.cam.distance * factor, 4.5, 28.0)
        self.redraw_stage()

    def redraw_stage(self):
        c = self.canvas
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 20 or h < 20:
            w, h = 640, 480
        c.delete("all")
        self._screen_hits = []
        self._ai_vocal_hit = None

        proj = lambda x, y, z: self.cam.project(x, y, z, w, h)
        t_sec = self.engine.playhead / float(self.engine.sample_rate)
        scene = self.engine.spatial_scene
        mrot = scene.effective_rotation_deg(t_sec) if scene.enabled else 0.0

        ext = int(STAGE_EXTENT)
        for g in range(-ext, ext + 1):
            col = "#1D2430" if g != 0 else "#2C384C"
            p0, p1 = proj(g, -ext, 0.0), proj(g, ext, 0.0)
            if p0 and p1:
                c.create_line(p0[0], p0[1], p1[0], p1[1], fill=col, width=1)
            q0, q1 = proj(-ext, g, 0.0), proj(ext, g, 0.0)
            if q0 and q1:
                c.create_line(q0[0], q0[1], q1[0], q1[1], fill=col, width=1)

        for rad, rcol in ((1.5, "#243040"), (3.0, "#2A384D"), (4.5, "#233042")):
            pts = []
            for k in range(49):
                ang = 2.0 * math.pi * k / 48.0
                pr = proj(rad * math.sin(ang), rad * math.cos(ang), 0.0)
                if pr:
                    pts.extend((pr[0], pr[1]))
            if len(pts) >= 6:
                c.create_line(*pts, fill=rcol, width=1)

        for text, cx, cy, col in (
            ("FRONT (+Y)", 0.0, 5.4, "#00FF66"),
            ("BACK (-Y)", 0.0, -5.4, "#667788"),
            ("LEFT (-X)", -5.5, 0.0, "#6688AA"),
            ("RIGHT (+X)", 5.5, 0.0, "#6688AA"),
        ):
            pr = proj(cx, cy, 0.0)
            if pr:
                c.create_text(pr[0], pr[1], text=text, fill=col, font=theme.font("SMALL"))

        if self.show_speakers_var.get():
            scene_spks = getattr(scene, "speakers", None)
            if scene_spks:
                markers = [(sp.id, sp.x, sp.y, sp.z, sp.enabled) for sp in scene_spks]
            else:
                markers = [
                    (lbl, *sa.spherical_to_cartesian(az, el, dist), True)
                    for lbl, az, el, dist in ATMOS_SPEAKER_MARKERS
                ]
            for lbl, sx3, sy3, sz3, en in markers:
                pr = proj(sx3, sy3, sz3)
                if not pr:
                    continue
                if abs(sz3) > 0.2:
                    fl = proj(sx3, sy3, 0.0)
                    if fl:
                        c.create_line(fl[0], fl[1], pr[0], pr[1], fill="#1C2634", dash=(2, 4))
                col = "#333333" if not en else ("#5B4B8A" if sz3 > 0.2 else "#3B4A5E")
                c.create_rectangle(pr[0] - 4, pr[1] - 4, pr[0] + 4, pr[1] + 4,
                                   fill=col, outline="#7A8EA8", width=1)
                c.create_text(pr[0], pr[1] - 9, text=lbl, fill="#6A7C93", font=theme.font("SMALL"))

        p_head = proj(0.0, 0.0, 0.0)
        p_nose = proj(0.0, 0.85, 0.0)
        if p_head and p_nose:
            c.create_line(p_head[0], p_head[1], p_nose[0], p_nose[1],
                          fill="#00FF66", width=2, arrow=tk.LAST)
            hr = max(8.0, min(18.0, 0.28 * p_head[3]))
            c.create_oval(p_head[0] - hr, p_head[1] - hr, p_head[0] + hr, p_head[1] + hr,
                          fill="#1B2A22", outline="#00FF66", width=2)
            c.create_text(p_head[0], p_head[1] + hr + 9, text="LISTENER",
                          fill="#00FF66", font=theme.font("SMALL"))

        tracks = self.engine.tracks
        sel_id = self.selected_track_id
        draw_items = []
        n_3d_active = 0

        for t in tracks:
            sp = t.spatial
            if sp.enabled and scene.enabled:
                x, y, z, az, el, dist = sp.evaluate(t_sec, master_rot_deg=mrot)
                n_3d_active += 1
            else:
                az = sa.clamp(t.pan, -1.0, 1.0) * 60.0
                x, y, z = sa.spherical_to_cartesian(az, 0.0, 1.5)
                el, dist = 0.0, 1.5

            pr = proj(x, y, z)
            if pr is None:
                continue
            sx, sy, depth, scale = pr
            draw_items.append((depth, t, x, y, z, az, el, dist, sx, sy, scale))

        show_all_trails = self.show_trails_var.get()
        for _depth, t, _x, _y, _z, _az, _el, _dist, _sx, _sy, _sc in draw_items:
            if not (t.spatial.enabled and scene.enabled):
                continue
            is_sel = (t.id == sel_id)
            if not is_sel and not show_all_trails:
                continue
            steps = 56 if is_sel else 28
            trail = t.spatial.sample_trail(t_sec, steps=steps, master_rot_deg=mrot)
            pts = []
            for tx, ty, tz in trail:
                pr = proj(tx, ty, tz)
                if pr:
                    pts.extend((pr[0], pr[1]))
            if len(pts) >= 4:
                c.create_line(
                    *pts,
                    fill=t.color if is_sel else "#2A3646",
                    width=2 if is_sel else 1,
                    dash=(5, 4) if is_sel else (2, 4),
                )

        draw_items.sort(key=lambda item: item[0], reverse=True)
        n_tracks = len(draw_items)
        show_all_labels = self.show_all_labels_var.get() or n_tracks <= 24

        sel_info = None
        for depth, t, x, y, z, az, el, dist, sx, sy, scale in draw_items:
            is_sel = (t.id == sel_id)
            is_hov = (t.id == self._hover_track_id)
            if is_sel:
                sel_info = (t, x, y, z, az, el, dist)

            if n_tracks <= 48 or is_sel or is_hov:
                fl = proj(x, y, 0.0)
                if fl:
                    c.create_line(fl[0], fl[1], sx, sy,
                                  fill=t.color if is_sel else "#2D3748",
                                  width=1, dash=(2, 3))
                    c.create_oval(fl[0] - 2.5, fl[1] - 2.5, fl[0] + 2.5, fl[1] + 2.5,
                                  fill="#334155", outline="")

            peak = float(getattr(t, "peak", 0.0)) if self.engine.is_active else 0.0
            base_r = max(4.5, min(14.0, (0.22 if n_tracks <= 32 else 0.15) * scale))
            if is_sel:
                base_r = max(base_r + 2.5, 9.0)

            if peak > 0.02 and not t.mute:
                prad = base_r + min(22.0, peak * 24.0)
                c.create_oval(sx - prad, sy - prad, sx + prad, sy + prad,
                              outline=t.color, width=2 if is_sel else 1)

            fill_col = "#444444" if t.mute else t.color
            outline_col = "#FFFFFF" if (is_sel or is_hov) else "#0A0A0A"
            outline_w = 2 if (is_sel or is_hov) else 1
            c.create_oval(sx - base_r, sy - base_r, sx + base_r, sy + base_r,
                          fill=fill_col, outline=outline_col, width=outline_w)

            self._screen_hits.append((t, sx, sy, base_r, x, y, z))

            if show_all_labels or is_sel or is_hov or peak > 0.35:
                c.create_text(
                    sx, sy - base_r - 8,
                    text=t.name[:18],
                    fill="#FFFFFF" if is_sel else "#C8D2E0",
                    font=theme.font("UI_BOLD") if is_sel else theme.font("SMALL"),
                )

        omode = str(scene.params["output_mode"]) if hasattr(scene, "params") else "headphones"
        bed_note = f"  |  BED {scene.layout_preset.upper()} (Head Tracking & XTC bypassed)" if omode == "multi_speakers" else ""
        up_p = str(scene.params["upmix_preset"]) if (hasattr(scene, "params") and "upmix_preset" in scene.params) else "off"
        if up_p != "off":
            us = self.engine.upmix_stats() if hasattr(self.engine, "upmix_stats") else {}
            bed_note += f"  |  UPMIX:{up_p.upper()} ({'MONO' if us.get('is_mono') else 'PAE'} coh={us.get('coherence', 1.0):.2f})"
        lpc = self.engine.live_pc_stats() if hasattr(self.engine, "live_pc_stats") else None
        if lpc and lpc.get("active"):
            bed_note += f"  |  LIVE-PC [{lpc.get('state', 'ACQUIRE')}]"
        ai_m = str(scene.params["ai_mode"]) if (hasattr(scene, "params") and "ai_mode" in scene.params) else "off"
        if ai_m != "off":
            cs = self.engine.ai_conductor_stats() if hasattr(self.engine, "ai_conductor_stats") else {}
            bed_note += f"  |  AI:{ai_m.upper()} (Sp={cs.get('speech_prob',0)*100:.0f}% Sky={cs.get('sky_prob',0)*100:.0f}%)"
            if ai_m in ("hybrid_2stem", "hybrid_4stem"):
                az_rad = math.radians(float(scene.params["ai_vocal_az_deg"])); el_rad = math.radians(float(scene.params["ai_vocal_elev_deg"]))
                vr = 2.6; vx = vr * math.cos(el_rad) * math.sin(az_rad); vy = vr * math.cos(el_rad) * math.cos(az_rad); vz = vr * math.sin(el_rad)
                vp = proj(vx, vy, vz); vbase = proj(vx, vy, 0.0)
                if vp is not None:
                    if vbase is not None: c.create_line(vbase[0], vbase[1], vp[0], vp[1], fill="#B266FF", dash=(2, 2), width=1)
                    rad_v = 11
                    c.create_oval(vp[0] - rad_v - 4, vp[1] - rad_v - 4, vp[0] + rad_v + 4, vp[1] + rad_v + 4, outline="#D896FF", width=2)
                    c.create_oval(vp[0] - rad_v, vp[1] - rad_v, vp[0] + rad_v, vp[1] + rad_v, fill="#7B2CBF", outline="#FFFFFF", width=2)
                    c.create_text(vp[0], vp[1] - rad_v - 10, text=f"AI VOCAL ({float(scene.params['ai_vocal_az_deg']):+.0f}°/{float(scene.params['ai_vocal_elev_deg']):+.0f}°)", fill="#E0AAFF", font=theme.font("SMALL"))
                    self._ai_vocal_hit = (vp[0], vp[1], rad_v)
            # v091 Phase C1: Render live moving 360° AI Object orb & motion trail
            if hasattr(self.engine, "spatial_doa_stats") and "ai_immersive_360" in scene.params and float(scene.params["ai_immersive_360"]) > 0.02:
                doa = self.engine.spatial_doa_stats()
                if float(doa.get("obj_conf", 0.0)) > 0.08:
                    o_az = float(doa.get("az_deg", 0.0)); o_el = float(doa.get("elev_deg", 0.0))
                    o_az_r = math.radians(o_az); o_el_r = math.radians(o_el)
                    orr = 2.8
                    ox3 = orr * math.cos(o_el_r) * math.sin(o_az_r)
                    oy3 = orr * math.cos(o_el_r) * math.cos(o_az_r)
                    oz3 = orr * math.sin(o_el_r)
                    op = proj(ox3, oy3, oz3); obase = proj(ox3, oy3, 0.0)
                    if op is not None:
                        if obase is not None: c.create_line(obase[0], obase[1], op[0], op[1], fill="#FFD60A", dash=(2, 2), width=1)
                        ro = 9
                        c.create_oval(op[0] - ro - 3, op[1] - ro - 3, op[0] + ro + 3, op[1] + ro + 3, outline="#FFD60A", width=2)
                        c.create_oval(op[0] - ro, op[1] - ro, op[0] + ro, op[1] + ro, fill="#DD6B20", outline="#FFFFFF", width=2)
                        ev_t = cs.get("top_event_str", "")
                        o_lbl = f"360° OBJ ({o_az:+.0f}°/{o_el:+.0f}°)" + (f" · {ev_t}" if ev_t else "")
                        c.create_text(op[0], op[1] - ro - 10, text=o_lbl, fill="#FFD60A", font=theme.font("SMALL"))
                if float(doa.get("obj2_conf", 0.0)) > 0.14:
                    o2_az = float(doa.get("az2_deg", 180.0)); o2_el = float(doa.get("elev2_deg", 20.0))
                    o2_az_r = math.radians(o2_az); o2_el_r = math.radians(o2_el)
                    or2 = 2.7
                    x2 = or2 * math.cos(o2_el_r) * math.sin(o2_az_r)
                    y2 = or2 * math.cos(o2_el_r) * math.cos(o2_az_r)
                    z2 = or2 * math.sin(o2_el_r)
                    p2 = proj(x2, y2, z2); b2 = proj(x2, y2, 0.0)
                    if p2 is not None:
                        col2 = "#C77DFF" if o2_el >= 22.0 else "#38B2AC"
                        if b2 is not None: c.create_line(b2[0], b2[1], p2[0], p2[1], fill=col2, dash=(2, 2), width=1)
                        c.create_oval(p2[0] - 7, p2[1] - 7, p2[0] + 7, p2[1] + 7, fill=col2, outline="#FFFFFF", width=2)
                        c.create_text(p2[0], p2[1] - 15, text=f"{'SKY' if o2_el >= 22.0 else 'REAR'} OBJ2 ({o2_az:+.0f}°/{o2_el:+.0f}°)", fill=col2, font=theme.font("SMALL"))
                if float(doa.get("obj3_conf", 0.0)) > 0.14:
                    o3_az = float(doa.get("az3_deg", 0.0)); o3_el = float(doa.get("elev3_deg", 40.0))
                    o3_az_r = math.radians(o3_az); o3_el_r = math.radians(o3_el)
                    or3 = 2.6
                    x3 = or3 * math.cos(o3_el_r) * math.sin(o3_az_r)
                    y3 = or3 * math.cos(o3_el_r) * math.cos(o3_az_r)
                    z3 = or3 * math.sin(o3_el_r)
                    p3 = proj(x3, y3, z3); b3 = proj(x3, y3, 0.0)
                    if p3 is not None:
                        if b3 is not None: c.create_line(b3[0], b3[1], p3[0], p3[1], fill="#FF66CC", dash=(2, 2), width=1)
                        c.create_oval(p3[0] - 6, p3[1] - 6, p3[0] + 6, p3[1] + 6, fill="#FF66CC", outline="#FFFFFF", width=2)
                        c.create_text(p3[0], p3[1] - 14, text=f"SKY FLYBY OBJ3 ({o3_az:+.0f}°/{o3_el:+.0f}°)", fill="#FF66CC", font=theme.font("SMALL"))
        hud_lines = [
            f"3D Stage: {n_3d_active}/{n_tracks} active 3D  |  Mode: {scene.listening_mode.upper()}{bed_note}  |  t = {t_sec:.2f} s" + (f"  |  CB {self.engine.cpu_load() * 100:.0f}% / MT {self.engine.lookahead_cpu_load() * 100:.0f}%" if self.engine.lookahead_active else f"  |  CPU {self.engine.cpu_load() * 100:.0f}%")
        ]
        if sel_info is not None:
            t, x, y, z, az, el, dist = sel_info
            ax, ay, az_adm = sa.cartesian_to_adm(x, y, z, scene.stage_radius)
            gerzon_txt = ""
            if hasattr(scene, "speakers") and hasattr(scene, "params"):
                try:
                    import spatial_panner as _sp_pan
                    import spatial_pipeline as _sp_pipe
                    _peng = _sp_pipe.GLOBAL_DP_CACHE.get_panner_engine(scene.speakers, scene.listener, scene.params)
                    _ploc = scene.listener.world_to_listener((x, y, z))
                    _g = _peng.pan_direction(_ploc)
                    _gm = _sp_pan.compute_gerzon_vectors(_g, scene.speakers, scene.listener, _ploc)
                    gerzon_txt = (
                        f"  |  {scene.params['panner'].upper()}: "
                        f"|r_V|={_gm.r_v_len:.2f} ({_gm.r_v_err_deg:.1f}°) "
                        f"|r_E|={_gm.r_e_len:.2f} ({_gm.r_e_err_deg:.1f}°)"
                    )
                except Exception:
                    pass
            hud_lines.append(
                f"Selected: {t.name}  |  Az {az:+.0f}°  El {el:+.0f}°  Dist {dist:.2f} m  |  "
                f"Atmos ADM ({ax:+.2f}, {ay:+.2f}, {az_adm:+.2f}){gerzon_txt}"
            )
        c.create_text(10, 10, anchor="nw", text="\n".join(hud_lines),
                      fill="#9FB3C8", font=theme.font("MONO"))

        if self._recording_motion:
            c.create_text(w - 12, 12, anchor="ne",
                          text="\u25CF RECORDING 3D MOTION PATH",
                          fill="#FF4444", font=theme.font("UI_BOLD"))

    def _start_anim(self):
        if self._anim_id is None:
            try:
                ms = 50 if len(self.engine._tracks_view) > 60 else ANIM_MS
                self._anim_id = self.after(ms, self._anim_tick)
            except tk.TclError:
                self._anim_id = None

    def _stop_anim(self):
        if self._anim_id is not None:
            try:
                self.after_cancel(self._anim_id)
            except tk.TclError:
                pass
            self._anim_id = None

    def _anim_tick(self):
        self._anim_id = None
        if not self.winfo_exists():
            return
        if self.app.current_tab_name() == "spatial":
            if self.engine.is_playing or self._recording_motion or abs(self.engine.spatial_scene.master_spin_rpm) > 1e-4:
                self.redraw_stage()
            self._start_anim()

    def on_show(self):
        self._sync_scene_controls()
        self.engine.invalidate_lookahead()
        self._refresh_track_list(force=True)
        self.redraw_stage()
        self._start_anim()

    def on_tick(self):
        self._refresh_track_list(force=False)
        if self.engine.is_playing:
            self.redraw_stage()

    def _on_scale(self, _scale):
        try:
            self.inspector_scroll.canvas.configure(width=theme.scaled(276))
            self.redraw_stage()
        except tk.TclError:
            pass

    def _on_destroy_event(self, event):
        if str(event.widget) == str(self):
            self._stop_anim()
            theme.remove_scale_listener(self._on_scale)

    def destroy(self):
        self._stop_anim()
        theme.remove_scale_listener(self._on_scale)
        super().destroy()
