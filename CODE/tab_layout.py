"""
tab_layout.py  (Aux2Note Spatial Audio v3 — Phase 1)

Interactive 3D Speaker & Listener Layout Editor tab (seventh tab, Ctrl+7).

Features (Guide Phase 1):
  * Presets: stereo (30° span from registry), 5.1, 7.1.4, quad, cube, custom.
  * Drag speakers and listener directly in 3D (left-drag = X/Y, Shift+drag or
    right-drag = height Z, background drag = orbit camera, scroll = zoom).
  * Type exact numeric coordinates in metres, aim vectors, delay (ms), gain (dB),
    polarity (+1/-1), enabled state, and listener orientation (yaw/pitch/roll -> quaternion).
  * Snap options (Off, 0.10 m, 0.25 m, 0.50 m, 15°/0.25 m ring) and L<->R mirror-symmetry toggle.
  * Live derived readouts: distance, azimuth, elevation, auto time-alignment delay
    (r_max - r_i)/c, and 1/r gain compensation (r_i / r_ref)^exp.
  * Live layout validity checks: coincident (<0.05 m), too close (<0.30 m),
    sphere hole > 90 deg, listener outside speaker hull.
  * Standalone JSON layout Save / Load + automatic persistence in .llproj.
  * Registry-driven parameter controls read directly from spatial_params.PARAM_BY_KEY.
"""

import math
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np

import desk_quad as dq
import quad_mixer
import speaker_sets as ssets
import spatial_layout as sl
import spatial_math as sm
import spatial_params as sp_reg
import spatial_panner as sp_pan
import spatial_binaural as sp_bin
import spatial_room as sp_rm
import spatial_calibration as sp_cal
import spatial_head_tracking as sp_ht
import spatial_pipeline as sp_pipe
from spatial_scene import SpeakerSpec, SpatialSceneV2
from scroll_frame import ScrollableFrame, bind_wheel
from tabs import BaseTab
import ui_theme as theme

_SHIFT_BIT = 0x1
STAGE_EXTENT = 4.0  # metres half-size of editor floor grid


class _LayoutCamera3D:
    """Perspective orbit camera for the 3D Layout Editor (World frame: +X right, +Y front, +Z up)."""

    def __init__(self):
        self.yaw_deg = 26.0
        self.pitch_deg = 34.0
        self.distance = 10.5
        self.fov_scale = 1.25
        self.target_z = 0.2

    def set_preset(self, name):
        if name == "top":
            self.yaw_deg, self.pitch_deg, self.distance = 0.0, 88.5, 10.0
        elif name == "front":
            self.yaw_deg, self.pitch_deg, self.distance = 0.0, 6.0, 10.0
        elif name == "side":
            self.yaw_deg, self.pitch_deg, self.distance = 90.0, 10.0, 10.0
        else:
            self.yaw_deg, self.pitch_deg, self.distance = 26.0, 34.0, 10.5

    def _basis(self):
        yaw = math.radians(self.yaw_deg)
        pitch = math.radians(sm.clamp(self.pitch_deg, -20.0, 89.0))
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
        if depth <= 0.25:
            return None
        px = dx * rx + dy * ry + dz * rz
        py = dx * ux + dy * uy + dz * uz
        focal = min(w, h) * self.fov_scale
        scale = focal / depth
        return w * 0.5 + px * scale, h * 0.52 - py * scale, depth, scale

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
        return sm.clamp(cx + t * dx, -10.0, 10.0), sm.clamp(cy + t * dy, -10.0, 10.0)


def _quat_to_approx_ypr(q):
    """Recover approximate (yaw_deg, pitch_deg, roll_deg) matching spatial_math.quat_from_ypr."""
    R = sm.quat_to_matrix3(q)
    # Forward local +Y maps to column 1 of R; local +X maps to col 0; local +Z to col 2
    fwd = R[:, 1]
    yaw = math.degrees(math.atan2(fwd[0], fwd[1]))
    pitch = math.degrees(math.asin(sm.clamp(fwd[2], -1.0, 1.0)))
    # Un-rotate yaw and pitch to read roll around +Y
    q_yp = sm.quat_from_ypr(yaw, pitch, 0.0)
    q_rem = sm.quat_multiply(sm.quat_inverse(q_yp), sm.quat_normalize(q))
    Rr = sm.quat_to_matrix3(q_rem)
    roll = math.degrees(math.atan2(-Rr[2, 0], Rr[0, 0]))
    return (round(sm.wrap_deg(yaw), 1), round(pitch, 1), round(sm.wrap_deg(roll), 1))


class Tab(BaseTab):
    title = "Layout"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.engine = app.engine
        self.cam = _LayoutCamera3D()
        self.selected_speaker_idx = 0
        self._selected_is_listener = False
        self._syncing_ui = False
        self._hits = []          # [(kind, idx, sx, sy, r_px, x, y, z)]
        self._drag_mode = None   # None | "orbit" | "move_xy" | "move_z"
        self._drag_target = None # ("listener", None) | ("speaker", idx)
        self._drag_last = (0, 0)
        self._drag_z0 = 0.0

        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        self._diag_pipeline = sp_pipe.DiagnosticsPipeline(cache=sp_pipe.GLOBAL_DP_CACHE)
        self._diag_shown = False
        self._diag_gen = 0
        self._probe_after_id = None
        self._last_tree_sig = None
        self._suppress_tree_select = False

        self._ensure_scene_v2()
        self._build_top_bar()
        self._build_main_area()
        # Fast lightweight UI populate ONLY (no heavy coverage/sweet-spot/XTC on startup!)
        self.refresh_all(run_diagnostics=False)

        theme.add_scale_listener(self._on_scale)
        self.bind("<Destroy>", self._on_destroy_event, add="+")

    def _ensure_scene_v2(self):
        sc = getattr(self.engine, "spatial_scene", None)
        if not isinstance(sc, SpatialSceneV2):
            v2 = SpatialSceneV2()
            if sc is not None and hasattr(sc, "to_dict"):
                v2.from_dict(sc.to_dict())
            self.engine.spatial_scene = v2
        return self.engine.spatial_scene

    @property
    def scene(self):
        return self._ensure_scene_v2()

    # ------------------------------------------------------------------ #
    # Build UI
    # ------------------------------------------------------------------ #
    def _build_top_bar(self):
        p = theme.PALETTE
        bar = tk.Frame(self, bg=p["surface1"], padx=8, pady=6)
        bar.grid(row=0, column=0, sticky="ew")

        tk.Label(bar, text="Preset:", bg=p["surface1"], fg=p["muted"],
                 font=theme.font("SMALL")).pack(side="left")
        self.preset_var = tk.StringVar(value=sl.PRESET_LABEL_MAP.get(self.scene.layout_preset, sl.LAYOUT_PRESETS[0][1]))
        self.preset_combo = ttk.Combobox(
            bar, textvariable=self.preset_var, state="readonly", width=20,
            values=[lbl for _, lbl in sl.LAYOUT_PRESETS],
        )
        self.preset_combo.pack(side="left", padx=(4, 4))
        ttk.Button(bar, text="APPLY PRESET", style="Neutral.TButton",
                   command=self._apply_preset).pack(side="left", padx=(0, 10))

        self.snap_var = tk.StringVar(value=sl.SNAP_MODES[0][1])
        self.snap_combo = ttk.Combobox(
            bar, textvariable=self.snap_var, state="readonly", width=20,
            values=[lbl for _, lbl in sl.SNAP_MODES],
        )
        self.snap_combo.pack(side="left", padx=(0, 8))

        self.mirror_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            bar, text="Mirror Symmetry (L\u2194R)", variable=self.mirror_var,
            bg=p["surface1"], activebackground=p["surface1"], selectcolor=p["surface2"],
            fg=p["accent"], activeforeground=p["accent"], font=theme.font("SMALL"),
        ).pack(side="left", padx=(0, 10))

        ttk.Button(bar, text="AUTO-ALIGN DELAYS & GAINS", style="Action.TButton",
                   command=self._auto_align).pack(side="left", padx=(0, 8))

        ttk.Button(bar, text="LOAD LAYOUT...", style="Neutral.TButton",
                   command=self._load_layout_file).pack(side="right", padx=(4, 0))
        ttk.Button(bar, text="LOAD SOFA HRTF...", style="Neutral.TButton",
                   command=self._load_sofa_file).pack(side="right", padx=(4, 0))
        ttk.Button(bar, text="ALL PARAMS & MATH...", style="Neutral.TButton",
                   command=self._open_params_dialog).pack(side="right", padx=(4, 0))
        ttk.Button(bar, text="BLIND A/B...", style="Neutral.TButton",
                   command=self._open_blind_ab).pack(side="right", padx=(4, 0))
        ttk.Button(bar, text="SAVE LAYOUT...", style="Neutral.TButton",
                   command=self._save_layout_file).pack(side="right", padx=(4, 0))

    def _build_main_area(self):
        p = theme.PALETTE
        body = ttk.Frame(self, padding=6)
        body.grid(row=1, column=0, sticky="nsew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)

        # ---- Left: Speakers table + Validity Warnings ---- #
        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 6))
        left.rowconfigure(0, weight=3)
        left.rowconfigure(1, weight=1)

        spk_box = ttk.LabelFrame(left, text=" SPEAKERS & LIVE ALIGNMENT ", padding=6)
        spk_box.grid(row=0, column=0, sticky="nsew", pady=(0, 6))
        spk_box.rowconfigure(0, weight=1)

        cols = ("id", "on", "dist", "az", "el", "dly", "gain")
        self.spk_tree = ttk.Treeview(spk_box, columns=cols, show="headings", height=13, selectmode="browse")
        for col, text, w in (
            ("id", "ID", 44),
            ("on", "On", 26),
            ("dist", "r (m)", 46),
            ("az", "Az°", 42),
            ("el", "El°", 38),
            ("dly", "Dly ms", 50),
            ("gain", "Gain dB", 52),
        ):
            self.spk_tree.heading(col, text=text)
            self.spk_tree.column(col, width=theme.scaled(w), anchor="e" if col not in ("id", "on") else "w")
        self.spk_tree.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(spk_box, orient="vertical", command=self.spk_tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.spk_tree.configure(yscrollcommand=sb.set)
        self.spk_tree.bind("<<TreeviewSelect>>", self._on_tree_select)

        sbtns = tk.Frame(spk_box, bg=p["surface1"])
        sbtns.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(sbtns, text="+ Speaker", style="Neutral.TButton",
                   command=self._add_speaker).pack(side="left", padx=(0, 4))
        ttk.Button(sbtns, text="Remove", style="Neutral.TButton",
                   command=self._remove_speaker).pack(side="left", padx=(0, 4))
        ttk.Button(sbtns, text="Aim All \u2192 Listener", style="Neutral.TButton",
                   command=self._aim_all_to_listener).pack(side="left")

        # Warnings box
        warn_box = ttk.LabelFrame(left, text=" LAYOUT CHECKS & WARNINGS ", padding=6)
        warn_box.grid(row=1, column=0, sticky="nsew")
        warn_box.rowconfigure(0, weight=1)
        warn_box.columnconfigure(0, weight=1)
        self.warn_text = tk.Text(
            warn_box, width=36, height=6, wrap="word",
            bg="#101318", fg=p["text"], relief="flat", font=theme.font("SMALL"),
            state="disabled",
        )
        self.warn_text.grid(row=0, column=0, sticky="nsew")
        self.warn_text.tag_configure("ok", foreground="#00FF66")
        self.warn_text.tag_configure("info", foreground="#55CFFF")
        self.warn_text.tag_configure("warning", foreground="#FFCC33")
        self.warn_text.tag_configure("error", foreground="#FF5555")

        # ---- Center: Interactive 3D Layout Viewport ---- #
        center = ttk.Frame(body)
        center.grid(row=0, column=1, sticky="nsew")
        center.rowconfigure(1, weight=1)
        center.columnconfigure(0, weight=1)

        cbar = tk.Frame(center, bg=p["surface1"], padx=6, pady=4)
        cbar.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        for key, lbl in (("persp", "3D"), ("top", "Top"), ("front", "Front"), ("side", "Side")):
            ttk.Button(cbar, text=lbl, style="Neutral.TButton",
                       command=lambda k=key: (self.cam.set_preset(k), self.redraw_viewport())).pack(
                side="left", padx=2)
        ttk.Button(cbar, text="-", style="Neutral.TButton", width=2,
                   command=lambda: self._zoom_cam(1.18)).pack(side="left", padx=(6, 1))
        ttk.Button(cbar, text="+", style="Neutral.TButton", width=2,
                   command=lambda: self._zoom_cam(1.0 / 1.18)).pack(side="left", padx=1)

        tk.Label(
            cbar,
            text="Drag speaker/listener: X/Y (m)  |  Shift/Right-drag: Height Z  |  Drag bg: Orbit",
            bg=p["surface1"], fg=p["muted"], font=theme.font("SMALL"),
        ).pack(side="right", padx=4)

        self.canvas = tk.Canvas(center, bg="#080B11", highlightthickness=1,
                                highlightbackground=p["border"])
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", lambda e: self.redraw_viewport())
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<ButtonPress-3>", self._on_rpress)
        self.canvas.bind("<B3-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-3>", self._on_release)
        bind_wheel(self.canvas, self._on_wheel)

        # ---- Right: Exact Numeric Inspector + Registry Parameters ---- #
        right_outer = ttk.LabelFrame(body, text=" EXACT GEOMETRY (METRES) & SETTINGS ", padding=4)
        right_outer.grid(row=0, column=2, sticky="ns", padx=(6, 0))
        right_outer.rowconfigure(0, weight=1)
        right_outer.columnconfigure(0, weight=1)

        self.insp_scroll = ScrollableFrame(right_outer, vertical=True, horizontal=False)
        self.insp_scroll.grid(row=0, column=0, sticky="nsew")
        self.insp_scroll.canvas.configure(width=theme.scaled(276))
        insp = self.insp_scroll.body
        insp.columnconfigure(1, weight=1)

        # Speaker exact editor
        tk.Label(insp, text="SELECTED SPEAKER", bg=p["bg"], fg=p["accent"],
                 font=theme.font("UI_BOLD")).grid(row=0, column=0, columnspan=2, sticky="w", padx=6, pady=(4, 2))

        self.spk_vars = {
            "id": tk.StringVar(),
            "x": tk.StringVar(),
            "y": tk.StringVar(),
            "z": tk.StringVar(),
            "delay_ms": tk.StringVar(),
            "gain_db": tk.StringVar(),
        }
        self.spk_en_var = tk.BooleanVar(value=True)
        self.spk_small_var = tk.BooleanVar(value=False)
        self.spk_pol_var = tk.StringVar(value="+1")

        r = 1
        for key, label in (
            ("id", "Speaker ID"),
            ("x", "X Right (m)"),
            ("y", "Y Front (m)"),
            ("z", "Z Up (m)"),
            ("delay_ms", "Delay (ms)"),
            ("gain_db", "Gain (dB)"),
        ):
            tk.Label(insp, text=label, bg=p["bg"], fg=p["muted"], font=theme.font("SMALL")).grid(
                row=r, column=0, sticky="w", padx=6, pady=2)
            ent = tk.Entry(insp, textvariable=self.spk_vars[key], width=14,
                           bg=p["surface2"], fg=p["text"], insertbackground="white",
                           relief="flat", font=theme.font("MONO"))
            ent.grid(row=r, column=1, sticky="ew", padx=6, pady=2)
            ent.bind("<Return>", lambda e: self._apply_speaker_entries())
            ent.bind("<FocusOut>", lambda e: self._apply_speaker_entries())
            r += 1

        prow = tk.Frame(insp, bg=p["bg"])
        prow.grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=3)
        tk.Checkbutton(
            prow, text="Enabled", variable=self.spk_en_var,
            command=self._apply_speaker_entries, bg=p["bg"], activebackground=p["bg"],
            selectcolor=p["surface2"], fg=p["text"], font=theme.font("SMALL"),
        ).pack(side="left")
        tk.Checkbutton(
            prow, text="Small (LR4)", variable=self.spk_small_var,
            command=self._apply_speaker_entries, bg=p["bg"], activebackground=p["bg"],
            selectcolor=p["surface2"], fg=p["text"], font=theme.font("SMALL"),
        ).pack(side="left", padx=(6, 0))
        tk.Label(prow, text="Polarity:", bg=p["bg"], fg=p["muted"], font=theme.font("SMALL")).pack(side="left", padx=(10, 4))
        pol_cb = ttk.Combobox(prow, textvariable=self.spk_pol_var, state="readonly", width=5, values=("+1", "-1"))
        pol_cb.pack(side="left")
        pol_cb.bind("<<ComboboxSelected>>", lambda e: self._apply_speaker_entries())
        r += 1

        self.derived_lbl = tk.Label(
            insp, text="", bg=p["surface1"], fg="#9EE6FF", font=theme.font("MONO"),
            justify="left", anchor="w", padx=6, pady=5,
        )
        self.derived_lbl.grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=4)
        r += 1

        # Listener exact editor
        ttk.Separator(insp, orient="horizontal").grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=6)
        r += 1
        tk.Label(insp, text="LISTENER (METRES & ORIENTATION)", bg=p["bg"], fg="#00FF66",
                 font=theme.font("UI_BOLD")).grid(row=r, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 2))
        r += 1

        self.lis_vars = {k: tk.StringVar() for k in ("x", "y", "z", "yaw", "pitch", "roll")}
        for key, label in (
            ("x", "Listener X (m)"),
            ("y", "Listener Y (m)"),
            ("z", "Listener Z (m)"),
            ("yaw", "Yaw Right (°)"),
            ("pitch", "Pitch Up (°)"),
            ("roll", "Roll (°)"),
        ):
            tk.Label(insp, text=label, bg=p["bg"], fg=p["muted"], font=theme.font("SMALL")).grid(
                row=r, column=0, sticky="w", padx=6, pady=2)
            ent = tk.Entry(insp, textvariable=self.lis_vars[key], width=14,
                           bg=p["surface2"], fg=p["text"], insertbackground="white",
                           relief="flat", font=theme.font("MONO"))
            ent.grid(row=r, column=1, sticky="ew", padx=6, pady=2)
            ent.bind("<Return>", lambda e: self._apply_listener_entries())
            ent.bind("<FocusOut>", lambda e: self._apply_listener_entries())
            r += 1

        ttk.Button(insp, text="Reset Listener to Origin", style="Neutral.TButton",
                   command=self._reset_listener).grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=4)
        r += 1

        # Parameter Registry settings relevant to Layout & Alignment
        ttk.Separator(insp, orient="horizontal").grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=6)
        r += 1
        tk.Label(insp, text="PARAMETER REGISTRY (ACOUSTICS)", bg=p["bg"], fg=p["accent"],
                 font=theme.font("UI_BOLD")).grid(row=r, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 2))
        r += 1

        self.reg_vars = {}
        reg_keys = (
            "output_mode",
            "panner",
            "vbap_norm",
            "vbap_spread_deg",
            "ambisonic_order",
            "ambisonic_max_re",
            "temperature_c",
            "humidity_pct",
            "air_absorption_mode",
            "ref_distance_m",
            "min_distance_m",
            "distance_law_exp",
            "doppler_enabled",
            "doppler_strength",
            "max_delay_ms",
            "frac_delay_order",
            "retarded_time_enabled",
            "hrtf_source",
            "itd_scale",
            "xtc_enabled",
            "xtc_mode",
            "xtc_speaker_spacing_cm",
            "xtc_listen_distance_cm",
            "xtc_beta",
            "xtc_head_shadow",
            "xtc_fir_taps",
            "speaker_span_deg",
            "directivity_a",
            "directivity_hf_rolloff_hz",
            "width_deg",
            "width_copies",
            "near_field_enabled",
            "near_field_radius_m",
            "near_field_shelf_db",
            "occlusion_enabled",
            "occlusion_lpf_hz",
            "occlusion_atten_db",
            "diffraction_enabled",
            "velocity_mod_enabled",
            "room_b_enabled",
            "er_order",
            "er_auto_lod",
            "late_enabled",
            "er_late_crossfade_ms",
            "rt60_formula",
            "wet",
            "roomA_comp_enabled",
            "comp_max_cut_db",
            "comp_max_boost_db",
            "bass_mgmt_enabled",
            "xover_hz",
            "lfe_gain_db",
            "head_tracking",
            "head_smooth_hz",
            "head_smooth_mode",
            "head_osc_port",
            "listener_control_hz",
            "hoa_internal_enabled",
            "wfs_enabled",
            # Desk Quad (Altec front + Casio rear); the three level keys have sliders below
            "dq_front_spacing_cm",
            "dq_front_distance_cm",
            "dq_front_height_cm",
            "dq_rear_spacing_cm",
            "dq_rear_distance_cm",
            "dq_rear_height_cm",
            "dq_ear_height_cm",
            "dq_altec_cable_cm",
            "casio_orientation",
            "casio_spacing_measured",
            # Desk Hex (6 full-range speakers on 5.1 jacks); the four level keys have sliders below
            "dh_radius_m",
            "dh_column_map",
            "dh_rear_ambience_db",
            # Desk Hex 6.1.2 (Altec VS4121 heights + floor sub via USB dongle)
            "dh_height_az_deg", "dh_height_elev_deg", "dh612_latency_mode", "dh612_live_heights",
            "dh612_align_delay_ms", "dh_sub_tap_db", "dh_sub_xover_hz", "dh_sub_sum_mode", "dh_sub_polarity", "dh_usb_trim_db", "dh_sub_align_mode",
            # Phase A2: 6.1.2 Pure-Math Real-Time STFT Dome Upmixer
            "upmix_preset", "upmix_apply_to_tracks", "upmix_vocal_lock", "upmix_surround_wrap",
            "upmix_height_lift", "upmix_ambience", "upmix_mono_width", "upmix_haas_ms", "upmix_room_er",
            # Phase B: 6.1.2 Multi-Model Hybrid AI
            "ai_mode", "ai_conductor_strength", "ai_semantic_height", "ai_semantic_sub",
            "ai_blend", "ai_vocal_gain_db", "ai_vocal_elev_deg", "ai_vocal_az_deg",
            "ai_dialogue_dereverb", "ai_music_wrap_boost", "ai_bass_sub_boost_db", "ai_drum_punch",
            "ai_immersive_360", "ai_binaural_decode", "ai_rear_focus", "ai_height_focus", "ai_lfe_subharm", "ai_room_fdn", "ai_auto_lufs",
        )
        for key in reg_keys:
            spec = sp_reg.PARAM_BY_KEY[key]
            unit_s = f" ({spec.unit})" if spec.unit else ""
            tk.Label(insp, text=f"{spec.label}{unit_s}", bg=p["bg"], fg=p["muted"],
                     font=theme.font("SMALL")).grid(row=r, column=0, sticky="w", padx=6, pady=2)
            var = tk.StringVar(value=str(self.scene.params[key]))
            self.reg_vars[key] = var
            if spec.kind == "bool":
                bvar = tk.BooleanVar(value=bool(self.scene.params[key]))
                self.reg_vars[key] = bvar
                w = tk.Checkbutton(
                    insp, text="", variable=bvar,
                    command=lambda k=key: self._apply_registry_param(k),
                    bg=p["bg"], activebackground=p["bg"], selectcolor=p["surface2"],
                    fg=p["accent"],
                )
            elif spec.kind == "enum":
                w = ttk.Combobox(insp, textvariable=var, state="readonly", width=15,
                                 values=[str(c) for c in spec.choices])
                w.bind("<<ComboboxSelected>>", lambda e, k=key: self._apply_registry_param(k))
            else:
                w = tk.Entry(insp, textvariable=var, width=14, bg=p["surface2"], fg=p["text"],
                             insertbackground="white", relief="flat", font=theme.font("MONO"))
                w.bind("<Return>", lambda e, k=key: self._apply_registry_param(k))
                w.bind("<FocusOut>", lambda e, k=key: self._apply_registry_param(k))
            w.grid(row=r, column=1, sticky="ew", padx=6, pady=2)
            r += 1

        # ---- Quad levels: CTK only, Altec only, Common (plan section 13) ---- #
        ttk.Separator(insp, orient="horizontal").grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=6)
        r += 1
        tk.Label(insp, text="QUAD LEVELS (DESK QUAD)", bg=p["bg"], fg=p["accent"],
                 font=theme.font("UI_BOLD")).grid(row=r, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 2))
        r += 1
        self.level_vars = {}
        for key, name in dq.LEVEL_SLIDERS:
            spec = sp_reg.PARAM_BY_KEY[key]
            name_cell = tk.Frame(insp, bg=p["bg"])
            name_cell.grid(row=r, column=0, sticky="w", padx=6, pady=2)
            tk.Label(name_cell, text=f"{name} (dB)", bg=p["bg"], fg=p["muted"],
                     font=theme.font("SMALL")).pack(side="left")
            tk.Button(name_cell, text="Reset", command=lambda k=key: self._reset_level(k),
                      bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"),
                      padx=4, pady=0).pack(side="left", padx=(6, 0))
            var = tk.DoubleVar(value=float(self.scene.params[key]))
            self.level_vars[key] = var
            tk.Scale(insp, from_=spec.min, to=spec.max, resolution=0.1, orient="horizontal",
                     variable=var, showvalue=True, length=theme.scaled(140),
                     bg=p["bg"], fg=p["accent"], troughcolor=p["surface2"], highlightthickness=0, bd=0,
                     command=lambda _v, k=key: self._on_level_slider(k)).grid(row=r, column=1, sticky="ew", padx=6)
            r += 1
        lv_row = tk.Frame(insp, bg=p["bg"])
        lv_row.grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=(2, 2))
        tk.Button(lv_row, text="Reset levels", command=self._reset_levels, bg=p["surface2"], fg=p["text"],
                  relief="flat", font=theme.font("SMALL")).pack(side="left", padx=(0, 6))
        tk.Button(lv_row, text="Swap Casio L/R", command=self._swap_casio, bg=p["surface2"], fg=p["text"],
                  relief="flat", font=theme.font("SMALL")).pack(side="left", padx=(0, 6))
        tk.Button(lv_row, text="Load measurements...", command=self._load_measurements, bg=p["surface2"],
                  fg=p["text"], relief="flat", font=theme.font("SMALL")).pack(side="left")
        r += 1
        self.level_lbl = tk.Label(insp, text="", bg=p["bg"], fg=p["muted"], font=theme.font("MONO"),
                                  justify="left", anchor="w")
        self.level_lbl.grid(row=r, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 4))
        r += 1
        self._update_level_label()

        # ---- Hex levels: Front, Side, Rear, Common (Desk Hex Phase H8) ---- #
        ttk.Separator(insp, orient="horizontal").grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=6)
        r += 1
        tk.Label(insp, text="HEX / 6.1.2 LEVELS", bg=p["bg"], fg=p["accent"],
                 font=theme.font("UI_BOLD")).grid(row=r, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 2))
        r += 1
        self.hex_level_vars = {}
        for key, name in ssets.HEX_LEVEL_SLIDERS:
            spec = sp_reg.PARAM_BY_KEY[key]
            name_cell = tk.Frame(insp, bg=p["bg"]); name_cell.grid(row=r, column=0, sticky="w", padx=6, pady=2)
            tk.Label(name_cell, text=f"{name} (dB)", bg=p["bg"], fg=p["muted"], font=theme.font("SMALL")).pack(side="left")
            tk.Button(name_cell, text="Reset", command=lambda k=key: self._reset_hex_level(k), bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"), padx=4, pady=0).pack(side="left", padx=(6, 0))
            var = tk.DoubleVar(value=float(self.scene.params[key])); self.hex_level_vars[key] = var
            tk.Scale(insp, from_=spec.min, to=spec.max, resolution=0.1, orient="horizontal", variable=var, showvalue=True, length=theme.scaled(140), bg=p["bg"], fg=p["accent"], troughcolor=p["surface2"], highlightthickness=0, bd=0, command=lambda _v, k=key: self._on_hex_level_slider(k)).grid(row=r, column=1, sticky="ew", padx=6)
            r += 1
        self.hex612_extra_vars = {}
        for key, name in (("dh_level_height_db", "Heights TL/TR"), ("dh_sub_tap_db", "Sub Tap USB")):
            spec = sp_reg.PARAM_BY_KEY[key]
            name_cell = tk.Frame(insp, bg=p["bg"]); name_cell.grid(row=r, column=0, sticky="w", padx=6, pady=2)
            tk.Label(name_cell, text=f"{name} (dB)", bg=p["bg"], fg="#00CFFF", font=theme.font("SMALL")).pack(side="left")
            tk.Button(name_cell, text="Reset", command=lambda k=key: self._reset_hex_level(k), bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"), padx=4, pady=0).pack(side="left", padx=(6, 0))
            var = tk.DoubleVar(value=float(self.scene.params[key])); self.hex612_extra_vars[key] = var
            tk.Scale(insp, from_=spec.min, to=spec.max, resolution=0.1, orient="horizontal", variable=var, showvalue=True, length=theme.scaled(140), bg=p["bg"], fg="#00CFFF", troughcolor=p["surface2"], highlightthickness=0, bd=0, command=lambda _v, k=key: self._on_hex_level_slider(k)).grid(row=r, column=1, sticky="ew", padx=6)
            r += 1
        hlv_row = tk.Frame(insp, bg=p["bg"])
        hlv_row.grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=(2, 2))
        tk.Button(hlv_row, text="Reset hex levels", command=self._reset_hex_levels, bg=p["surface2"], fg=p["text"],
                  relief="flat", font=theme.font("SMALL")).pack(side="left", padx=(0, 6))
        r += 1
        self.hex_level_lbl = tk.Label(insp, text="", bg=p["bg"], fg=p["muted"], font=theme.font("MONO"),
                                      justify="left", anchor="w")
        self.hex_level_lbl.grid(row=r, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 1))
        r += 1
        self.hex_level_status_lbl = tk.Label(insp, text="", bg=p["bg"], fg=p["muted"], font=theme.font("SMALL"),
                                             justify="left", anchor="w")
        self.hex_level_status_lbl.grid(row=r, column=0, columnspan=2, sticky="w", padx=6, pady=(0, 4))
        r += 1
        self._update_hex_level_label()

        self.sound_speed_lbl = tk.Label(insp, text="", bg=p["bg"], fg=p["muted"], font=theme.font("MONO"))
        self.sound_speed_lbl.grid(row=r, column=0, columnspan=2, sticky="w", padx=6, pady=(4, 6))
        r += 1
        ttk.Separator(insp, orient="horizontal").grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=6)
        r += 1
        tk.Label(insp, text="DIAGNOSTICS: r_V / r_E & SPHERE MAP", bg=p["bg"], fg="#00FF66",
                 font=theme.font("UI_BOLD")).grid(row=r, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 2))
        r += 1
        self.probe_az_var = tk.DoubleVar(value=0.0)
        self.probe_el_var = tk.DoubleVar(value=0.0)
        tk.Label(insp, text="Probe Az (°):", bg=p["bg"], fg=p["muted"], font=theme.font("SMALL")).grid(
            row=r, column=0, sticky="w", padx=6)
        tk.Scale(insp, from_=-180.0, to=180.0, resolution=1.0, orient="horizontal",
                 variable=self.probe_az_var, showvalue=True, length=theme.scaled(140),
                 bg=p["bg"], fg=p["accent"], troughcolor=p["surface2"], highlightthickness=0, bd=0,
                 command=lambda _v: self._on_probe_slider()).grid(row=r, column=1, sticky="ew", padx=6)
        r += 1
        tk.Label(insp, text="Probe El (°):", bg=p["bg"], fg=p["muted"], font=theme.font("SMALL")).grid(
            row=r, column=0, sticky="w", padx=6)
        tk.Scale(insp, from_=-90.0, to=90.0, resolution=1.0, orient="horizontal",
                 variable=self.probe_el_var, showvalue=True, length=theme.scaled(140),
                 bg=p["bg"], fg=p["accent"], troughcolor=p["surface2"], highlightthickness=0, bd=0,
                 command=lambda _v: self._on_probe_slider()).grid(row=r, column=1, sticky="ew", padx=6)
        r += 1
        self.diag_lbl = tk.Label(insp, text="", bg=p["surface1"], fg="#C9F7D6", font=theme.font("MONO"),
                                 justify="left", anchor="w", padx=6, pady=5)
        self.diag_lbl.grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=4)
        r += 1
        self.diag_map_mode_var = tk.StringVar(value="sphere")
        m_row = tk.Frame(insp, bg=p["bg"])
        m_row.grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=(2, 2))
        for m_lbl, m_val in (("Sphere r_E Map", "sphere"), ("Sweet-Spot XY Map", "sweet_spot")):
            tk.Radiobutton(
                m_row, text=m_lbl, variable=self.diag_map_mode_var, value=m_val,
                command=self._update_diagnostics, bg=p["bg"], activebackground=p["bg"],
                selectcolor=p["surface2"], fg=p["accent"], font=theme.font("SMALL"),
            ).pack(side="left", padx=(0, 8))
        r += 1
        self.cov_canvas = tk.Canvas(insp, width=theme.scaled(248), height=theme.scaled(118),
                                    bg="#090D14", highlightthickness=1, highlightbackground=p["border"])
        self.cov_canvas.grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=(2, 4))
        r += 1
        self.cov_stats_lbl = tk.Label(insp, text="", bg=p["bg"], fg=p["muted"], font=theme.font("SMALL"),
                                      justify="left", anchor="w")
        self.cov_stats_lbl.grid(row=r, column=0, columnspan=2, sticky="w", padx=6, pady=(0, 4))
        r += 1
        self.xtc_diag_lbl = tk.Label(insp, text="", bg=p["surface1"], fg="#A5F3FC", font=theme.font("MONO"),
                                     justify="left", anchor="w", padx=6, pady=5)
        self.xtc_diag_lbl.grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=(2, 6))
        r += 1
        # ---- Phase 6: Room A (Real) vs Room B (Virtual) & Mode Chart ---- #
        ttk.Separator(insp, orient="horizontal").grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=6)
        r += 1
        tk.Label(insp, text="ROOM A (REAL) vs ROOM B (VIRTUAL)", bg=p["bg"], fg="#FFD166",
                 font=theme.font("UI_BOLD")).grid(row=r, column=0, columnspan=2, sticky="w", padx=6, pady=(2, 2))
        r += 1
        self.room_b_shape_var = tk.StringVar(value=self.scene.room_b.shape)
        self.room_b_mat_var = tk.StringVar(value="plaster")
        self.room_a_dims_var = tk.StringVar(value=f"{self.scene.room_a.L:.1f},{self.scene.room_a.W:.1f},{self.scene.room_a.H:.1f}")
        self.room_b_dims_var = tk.StringVar(value=f"{self.scene.room_b.L:.1f},{self.scene.room_b.W:.1f},{self.scene.room_b.H:.1f}")
        for lbl, var, kind, vals in (
            ("Room B Shape", self.room_b_shape_var, "combo", ("cuboid", "sphere")),
            ("Room B Material", self.room_b_mat_var, "combo", sp_rm.MATERIAL_NAMES),
            ("Room A L,W,H (m)", self.room_a_dims_var, "entry", None),
            ("Room B L,W,H/R (m)", self.room_b_dims_var, "entry", None),
        ):
            tk.Label(insp, text=lbl, bg=p["bg"], fg=p["muted"], font=theme.font("SMALL")).grid(
                row=r, column=0, sticky="w", padx=6, pady=2)
            if kind == "combo":
                cb = ttk.Combobox(insp, textvariable=var, state="readonly", width=14, values=vals)
                cb.bind("<<ComboboxSelected>>", lambda e: self._apply_room_entries())
                cb.grid(row=r, column=1, sticky="ew", padx=6, pady=2)
            else:
                ent = tk.Entry(insp, textvariable=var, width=14, bg=p["surface2"], fg=p["text"],
                               insertbackground="white", relief="flat", font=theme.font("MONO"))
                ent.bind("<Return>", lambda e: self._apply_room_entries())
                ent.bind("<FocusOut>", lambda e: self._apply_room_entries())
                ent.grid(row=r, column=1, sticky="ew", padx=6, pady=2)
            r += 1
        self.room_diag_lbl = tk.Label(insp, text="", bg=p["surface1"], fg="#FDE68A", font=theme.font("MONO"),
                                      justify="left", anchor="w", padx=6, pady=5)
        self.room_diag_lbl.grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=4)
        r += 1
        self.mode_canvas = tk.Canvas(insp, width=theme.scaled(248), height=theme.scaled(86),
                                     bg="#090D14", highlightthickness=1, highlightbackground=p["border"])
        self.mode_canvas.grid(row=r, column=0, columnspan=2, sticky="ew", padx=6, pady=(2, 8))

    # ------------------------------------------------------------------ #
    # Data Sync & Actions
    # ------------------------------------------------------------------ #
    def _current_snap_key(self):
        lbl = self.snap_var.get()
        for k, v in sl.SNAP_MODES:
            if v == lbl:
                return k
        return "off"

    def _selected_speaker(self):
        spks = self.scene.speakers
        if not spks:
            self.selected_speaker_idx = -1
            return None
        self.selected_speaker_idx = max(0, min(self.selected_speaker_idx, len(spks) - 1))
        return spks[self.selected_speaker_idx]

    def refresh_all(self, run_diagnostics=True):
        self._syncing_ui = True
        self._suppress_tree_select = True
        try:
            sc = self.scene
            metrics = sl.compute_speaker_metrics(sc.speakers, sc.listener, sc.params)
            self.preset_var.set(sl.PRESET_LABEL_MAP.get(sc.layout_preset, sl.LAYOUT_PRESETS[-1][1]))

            # Populate table ONLY when rows changed (prevents <<TreeviewSelect>> re-entry loop!)
            rows = tuple(
                (
                    str(idx),
                    (
                        sp.id,
                        "ON" if sp.enabled else "-",
                        f"{m.distance_m:.2f}",
                        f"{m.azimuth_deg:+.0f}",
                        f"{m.elevation_deg:+.0f}",
                        f"{sp.delay_ms:.2f}",
                        f"{sp.gain_db:+.1f}",
                    ),
                )
                for idx, (sp, m) in enumerate(zip(sc.speakers, metrics))
            )
            if rows != self._last_tree_sig:
                self._last_tree_sig = rows
                self.spk_tree.delete(*self.spk_tree.get_children())
                for iid, vals in rows:
                    self.spk_tree.insert("", "end", iid=iid, values=vals)
            sel_sp = self._selected_speaker()
            if sel_sp is not None and self.spk_tree.exists(str(self.selected_speaker_idx)):
                cur_sel = self.spk_tree.selection()
                want_iid = str(self.selected_speaker_idx)
                if cur_sel != (want_iid,):
                    self.spk_tree.selection_set(want_iid)
                m = metrics[self.selected_speaker_idx]
                self.spk_vars["id"].set(sel_sp.id)
                self.spk_vars["x"].set(f"{sel_sp.x:.3f}")
                self.spk_vars["y"].set(f"{sel_sp.y:.3f}")
                self.spk_vars["z"].set(f"{sel_sp.z:.3f}")
                self.spk_vars["delay_ms"].set(f"{sel_sp.delay_ms:.3f}")
                self.spk_vars["gain_db"].set(f"{sel_sp.gain_db:.2f}")
                self.spk_en_var.set(bool(sel_sp.enabled))
                self.spk_small_var.set(bool(getattr(sel_sp, 'small', False)))
                self.spk_pol_var.set("+1" if sel_sp.polarity >= 0 else "-1")
                self.derived_lbl.config(
                    text=(
                        f"Derived ({sel_sp.id}): r = {m.distance_m:.3f} m  "
                        f"Az {m.azimuth_deg:+.1f}°  El {m.elevation_deg:+.1f}°\n"
                        f"Auto Delay: {m.auto_delay_ms:.3f} ms  |  "
                        f"Auto Gain: {m.auto_gain_lin:.3f} ({m.auto_gain_db:+.2f} dB)"
                    )
                )
            else:
                self.derived_lbl.config(text="No speaker selected.")

            # Listener fields
            lis = sc.listener
            yaw, pitch, roll = _quat_to_approx_ypr(lis.orientation)
            self.lis_vars["x"].set(f"{lis.x:.3f}")
            self.lis_vars["y"].set(f"{lis.y:.3f}")
            self.lis_vars["z"].set(f"{lis.z:.3f}")
            self.lis_vars["yaw"].set(f"{yaw:.1f}")
            self.lis_vars["pitch"].set(f"{pitch:.1f}")
            self.lis_vars["roll"].set(f"{roll:.1f}")

            # Registry params
            for k, var in self.reg_vars.items():
                if isinstance(var, tk.BooleanVar):
                    var.set(bool(sc.params[k]))
                else:
                    var.set(str(sc.params[k]))
            for k, var in self.level_vars.items():
                var.set(float(sc.params[k]))
            self._update_level_label()
            for k, var in self.hex_level_vars.items():
                var.set(float(sc.params[k]))
            self._update_hex_level_label()
            c = sm.speed_of_sound(sc.params["temperature_c"])
            self.sound_speed_lbl.config(
                text=f"c = {c:.2f} m/s  |  r_ref = {sc.params['ref_distance_m']:.2f} m"
            )

            # Warnings (fast) & Async Multi-Threaded Diagnostics (never blocks Tk!)
            self._update_warnings()
            if run_diagnostics and self._diag_shown:
                self._update_diagnostics()
        finally:
            self._syncing_ui = False
            # Release tree-select suppression AFTER Tk flushes any queued selection_set event!
            try:
                self.after_idle(self._clear_tree_suppress)
            except tk.TclError:
                self._suppress_tree_select = False

        self.redraw_viewport()

    def _clear_tree_suppress(self):
        self._suppress_tree_select = False

    def _on_probe_slider(self):
        if self._syncing_ui or not self._diag_shown:
            return
        if self._probe_after_id is not None:
            try:
                self.after_cancel(self._probe_after_id)
            except tk.TclError:
                pass
        try:
            self._probe_after_id = self.after(40, self._fire_probe_update)
        except tk.TclError:
            pass

    def _fire_probe_update(self):
        self._probe_after_id = None
        if self._diag_shown:
            self._update_diagnostics()

    def _update_warnings(self):
        warns = list(sl.check_layout_warnings(self.scene.speakers, self.scene.listener))
        if str(self.scene.layout_preset).startswith("desk_quad_"):
            geo = dq.DeskQuadGeometry.from_params(self.scene.params).for_preset(self.scene.layout_preset)
            warns += dq.desk_quad_warnings(geo)
        self.warn_text.config(state="normal")
        self.warn_text.delete("1.0", "end")
        if not warns:
            self.warn_text.insert("end", "\u2713 Layout geometry OK — no warnings.\n", "ok")
        else:
            for w in warns:
                prefix = "ERROR: " if w.severity == "error" else ("WARN: " if w.severity == "warning" else "INFO: ")
                self.warn_text.insert("end", f"{prefix}{w.message}\n", w.severity)
        self.warn_text.config(state="disabled")

    def _err_to_hex(self, err_deg):
        if err_deg <= 5.0:
            t = sm.clamp(err_deg / 5.0, 0.0, 1.0)
            r = int(20 + 70 * t)
            g = int(175 + 45 * (1.0 - t))
            b = int(75 - 35 * t)
        elif err_deg <= 15.0:
            t = sm.clamp((err_deg - 5.0) / 10.0, 0.0, 1.0)
            r = int(90 + 150 * t)
            g = int(185 - 50 * t)
            b = int(40 - 20 * t)
        else:
            t = sm.clamp((err_deg - 15.0) / 25.0, 0.0, 1.0)
            r = int(235 - 35 * t)
            g = int(130 - 105 * t)
            b = int(25)
        return f"#{r:02x}{g:02x}{b:02x}"

    def _update_diagnostics(self):
        """Schedule asynchronous multi-threaded diagnostics (DP-cached + C99 accelerated).
        Never blocks the Tk main thread!"""
        sc = self.scene
        map_mode = self.diag_map_mode_var.get() if hasattr(self, "diag_map_mode_var") else "sphere"

        def _deliver(snap):
            try:
                self.after(0, lambda s=snap: self._apply_diagnostics_snapshot(s))
            except tk.TclError:
                pass

        self._diag_gen = self._diag_pipeline.submit(
            speakers=sc.speakers,
            listener=sc.listener,
            params=sc.params,
            room_a=getattr(sc, "room_a", None),
            room_b=getattr(sc, "room_b", None),
            sample_rate=self.engine.sample_rate,
            probe_az_deg=float(self.probe_az_var.get()),
            probe_el_deg=float(self.probe_el_var.get()),
            map_mode=map_mode,
            on_result=_deliver,
            progressive=True,
        )

    def _apply_diagnostics_snapshot(self, snap):
        """Paint completed background diagnostics onto Tk widgets (main thread only)."""
        if snap.generation != self._diag_gen:
            return
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return

        sc = self.scene
        gm = snap.probe_gm
        g = snap.probe_gains
        active_g = ", ".join(
            f"{sp.id}:{g[i]:.2f}"
            for i, sp in enumerate(sc.speakers)
            if i < len(g) and abs(g[i]) > 0.01
        ) or "none"

        self.diag_lbl.config(
            text=(
                f"r_V: len={gm.r_v_len:.3f}  err={gm.r_v_err_deg:5.2f}°\n"
                f"r_E: len={gm.r_e_len:.3f}  err={gm.r_e_err_deg:5.2f}°\n"
                f"||g||_2={gm.norm_l2:.4f}  ||g||_1={gm.norm_l1:.3f}\n"
                f"Gains: {active_g[:34]}"
            )
        )
        self._paint_map_from_snapshot(snap)

        if snap.xtc_bank is not None and snap.xtc_sep is not None:
            xtc_b = snap.xtc_bank
            sep = snap.xtc_sep
            sofa_ds = getattr(sc, "_hrtf_dataset", None)
            sofa_txt = (
                f"SOFA: {sofa_ds.n_dirs} dirs ({sofa_ds.metadata.get('title', 'loaded')[:18]})"
                if sofa_ds is not None else "HRTF: Built-in Model (Woodworth + Shadow)"
            )
            self.xtc_diag_lbl.config(
                text=(
                    f"XTC 300-6kHz ({xtc_b.speaker_span_deg:.1f}° span, {xtc_b.n_taps}t):\n"
                    f"  min={sep['min_db']:.1f} dB  med={sep['median_db']:.1f} dB  bb={sep['broadband_db']:.1f} dB\n"
                    f"{sofa_txt}"
                )
            )
        if snap.room_cmp is not None:
            self._paint_room_comparison(snap.room_cmp)

    def _paint_map_from_snapshot(self, snap):
        c = self.cov_canvas
        c.delete("all")
        w = max(int(c.winfo_width()), theme.scaled(248))
        h = max(int(c.winfo_height()), theme.scaled(118))
        sc = self.scene

        if snap.map_mode == "sweet_spot" and snap.sweet_spot_map is not None:
            smap = snap.sweet_spot_map
            ny, nx = smap.r_e_err_deg.shape
            cw, ch = w / float(nx), h / float(ny)
            for iy in range(ny):
                y0 = (ny - 1 - iy) * ch
                for ix in range(nx):
                    x0 = ix * cw
                    c.create_rectangle(x0, y0, x0 + cw + 0.5, y0 + ch + 0.5,
                                       fill=self._err_to_hex(float(smap.r_e_err_deg[iy, ix])), outline="")
            c.create_line(0, h * 0.5, w, h * 0.5, fill="#1E293B", dash=(2, 3))
            c.create_line(w * 0.5, 0, w * 0.5, h, fill="#1E293B", dash=(2, 3))
            lx = sm.clamp((sc.listener.x + 1.5) / 3.0, 0.0, 1.0) * w
            ly = sm.clamp((1.5 - sc.listener.y) / 3.0, 0.0, 1.0) * h
            c.create_oval(lx - 4, ly - 4, lx + 4, ly + 4, outline="#00FFFF", width=2)
            self.cov_stats_lbl.config(
                text=(
                    f"Sweet-spot XY (±1.5m): center {smap.center_err_deg:.1f}° | "
                    f"min {smap.min_err_deg:.1f}° | <10°: {smap.pct_under_10_deg:.0f}% ({snap.compute_ms:.1f}ms)"
                )
            )
            return

        if snap.coverage_map is not None:
            cmap = snap.coverage_map
            n_el, n_az = cmap.r_e_err_deg.shape
            cw, ch = w / float(n_az), h / float(n_el)
            for ie in range(n_el):
                y0 = (n_el - 1 - ie) * ch
                for ia in range(n_az):
                    x0 = ia * cw
                    c.create_rectangle(x0, y0, x0 + cw + 0.5, y0 + ch + 0.5,
                                       fill=self._err_to_hex(float(cmap.r_e_err_deg[ie, ia])), outline="")
            c.create_line(0, h * 0.5, w, h * 0.5, fill="#1E293B", dash=(2, 3))
            c.create_line(w * 0.5, 0, w * 0.5, h, fill="#1E293B", dash=(2, 3))
            for sp in sc.speakers:
                if not sp.enabled or sp.id.upper() == "LFE":
                    continue
                p_loc = sc.listener.world_to_listener(sp.position)
                s_az, s_el, _ = sm.cartesian_to_spherical(*p_loc)
                sx = ((s_az + 180.0) / 360.0) * w
                sy = ((90.0 - s_el) / 180.0) * h
                c.create_oval(sx - 3, sy - 3, sx + 3, sy + 3, fill="#FFFFFF", outline="#000000", width=1)
            paz, pel = float(self.probe_az_var.get()), float(self.probe_el_var.get())
            px, py = ((paz + 180.0) / 360.0) * w, ((90.0 - pel) / 180.0) * h
            c.create_oval(px - 4, py - 4, px + 4, py + 4, outline="#00FFFF", width=2)
            self.cov_stats_lbl.config(
                text=(
                    f"Sphere r_E ({sc.params['panner']}/{sc.params['vbap_norm']}): "
                    f"mean {cmap.mean_r_e_err_deg:.1f}° | <5°: {cmap.pct_under_5_deg:.0f}% ({snap.compute_ms:.1f}ms)"
                )
            )

    def _paint_room_comparison(self, cmp):
        sc = self.scene
        if not hasattr(self, "room_diag_lbl"):
            return
        ra, rb = cmp.room_a, cmp.room_b
        a_note = " (ignored on headphones)" if cmp.ignored_room_a else ""
        cal_mode_warns = []
        if str(sc.params["output_mode"]) != "headphones" and not getattr(sc.room_a, "measured", False):
            cal_mode_warns.append("MODE: Approximate Room A (alignment only, no EQ)")
        elif str(sc.params["output_mode"]) != "headphones" and sc.params["roomA_comp_enabled"]:
            cal_mode_warns.append(f"MODE: Measured Room A EQ (-{sc.params['comp_max_cut_db']:.0f}/+{sc.params['comp_max_boost_db']:.0f} dB)")
        w_lines = cal_mode_warns + [f"WARN: {w.message}" for w in cmp.warnings[:2]]
        txt = (
            f"Room A{a_note}: RT60={ra.rt60_mid_sec:.2f}s  d_c={ra.critical_distance_m:.2f}m  f_S={ra.schroeder_freq_hz:.0f}Hz\n"
            f"Room B ({rb.shape}): RT60={rb.rt60_mid_sec:.2f}s ({rb.formula_used})  f_S={rb.schroeder_freq_hz:.0f}Hz\n"
            f"Spk dist={cmp.nearest_speaker_dist_m:.2f}m"
            + (f"  |  ER_A={cmp.first_er_a_ms:.1f}ms  ER_B={cmp.first_er_b_ms:.1f}ms"
               if cmp.first_er_a_ms is not None and cmp.first_er_b_ms is not None else "")
        )
        if w_lines:
            txt += "\n" + "\n".join(w_lines)
        self.room_diag_lbl.config(text=txt)

        c = self.mode_canvas
        c.delete("all")
        w = max(int(c.winfo_width()), theme.scaled(248))
        h = max(int(c.winfo_height()), theme.scaled(86))
        if rb.shape == "sphere":
            c.create_text(w * 0.5, h * 0.5,
                          text=f"Sphere Special-Effect Room\nFocus echo at 2R/c = {rb.focus_echo_ms:.1f} ms",
                          fill="#FFCC33", font=theme.font("SMALL"), justify="center")
            return
        f_max = max(300.0, rb.schroeder_freq_hz * 1.2)
        col_map = {"axial": "#FF5555", "tangential": "#FFCC33", "oblique": "#55CFFF"}
        h_map = {"axial": 0.80, "tangential": 0.52, "oblique": 0.30}
        for m in rb.modes:
            x = (m.freq_hz / f_max) * (w - 16) + 8
            top = h - 14 - (h - 24) * h_map.get(m.kind, 0.3)
            c.create_line(x, h - 14, x, top, fill=col_map.get(m.kind, "#888888"), width=2 if m.kind == "axial" else 1)
        xs = sm.clamp((rb.schroeder_freq_hz / f_max) * (w - 16) + 8, 8, w - 8)
        c.create_line(xs, 8, xs, h - 14, fill="#00FF66", dash=(3, 2))
        c.create_text(8, h - 6, anchor="w", text="0 Hz", fill="#8899AA", font=theme.font("SMALL"))
        c.create_text(w - 8, h - 6, anchor="e", text=f"{f_max:.0f} Hz (f_S={rb.schroeder_freq_hz:.0f})",
                      fill="#00FF66", font=theme.font("SMALL"))


    def _apply_room_entries(self):
        if self._syncing_ui:
            return
        sc = self.scene
        sc.room_b.shape = self.room_b_shape_var.get()
        mat = self.room_b_mat_var.get()
        if mat in sp_rm.MATERIALS_TABLE:
            if sc.room_b.shape == "sphere":
                sc.room_b.surfaces = [sp_rm.SurfaceSpec("shell", mat, alpha=sp_rm.material_absorption(mat))]
            else:
                for s in sc.room_b.surfaces:
                    sp_rm.apply_material_to_surface(s, mat)
        try:
            pa = [float(v.strip()) for v in self.room_a_dims_var.get().split(",") if v.strip()]
            if len(pa) >= 3:
                sc.room_a.L, sc.room_a.W, sc.room_a.H = max(0.5, pa[0]), max(0.5, pa[1]), max(0.5, pa[2])
        except ValueError:
            pass
        try:
            pb = [float(v.strip()) for v in self.room_b_dims_var.get().split(",") if v.strip()]
            if sc.room_b.shape == "sphere" and len(pb) >= 1:
                sc.room_b.R = max(0.5, pb[0])
            elif len(pb) >= 3:
                sc.room_b.L, sc.room_b.W, sc.room_b.H = max(0.5, pb[0]), max(0.5, pb[1]), max(0.5, pb[2])
        except ValueError:
            pass
        self.engine.invalidate_lookahead()
        self.refresh_all()

    def _update_room_diagnostics(self):
        sc = self.scene
        if not hasattr(self, "room_diag_lbl"):
            return
        cmp = sp_rm.compare_room_a_vs_room_b(
            sc.room_a, sc.room_b, speakers=sc.speakers, listener=sc.listener, params=sc.params
        )
        ra, rb = cmp.room_a, cmp.room_b
        a_note = " (ignored on headphones)" if cmp.ignored_room_a else ""
        cal_st = sp_cal.recompute_live_alignment(
            sc.speakers, sc.listener, sc.room_a, sc.params
        ) if False else None
        # Compute status non-destructively (read-only mode inspection)
        cal_mode_warns = []
        if str(sc.params["output_mode"]) != "headphones" and not getattr(sc.room_a, "measured", False):
            cal_mode_warns.append("MODE: Approximate Room A (alignment only, no EQ)")
        elif str(sc.params["output_mode"]) != "headphones" and sc.params["roomA_comp_enabled"]:
            cal_mode_warns.append(f"MODE: Measured Room A EQ (-{sc.params['comp_max_cut_db']:.0f}/+{sc.params['comp_max_boost_db']:.0f} dB)")
        w_lines = cal_mode_warns + [f"WARN: {w.message}" for w in cmp.warnings[:2]]
        txt = (
            f"Room A{a_note}: RT60={ra.rt60_mid_sec:.2f}s  d_c={ra.critical_distance_m:.2f}m  f_S={ra.schroeder_freq_hz:.0f}Hz\n"
            f"Room B ({rb.shape}): RT60={rb.rt60_mid_sec:.2f}s ({rb.formula_used})  f_S={rb.schroeder_freq_hz:.0f}Hz\n"
            f"Spk dist={cmp.nearest_speaker_dist_m:.2f}m"
            + (f"  |  ER_A={cmp.first_er_a_ms:.1f}ms  ER_B={cmp.first_er_b_ms:.1f}ms"
               if cmp.first_er_a_ms is not None and cmp.first_er_b_ms is not None else "")
        )
        if w_lines:
            txt += "\n" + "\n".join(w_lines)
        self.room_diag_lbl.config(text=txt)

        # Draw Room B cuboid eigenmodes chart (or sphere focus-echo indicator)
        c = self.mode_canvas
        c.delete("all")
        w = max(int(c.winfo_width()), theme.scaled(248))
        h = max(int(c.winfo_height()), theme.scaled(86))
        if rb.shape == "sphere":
            c.create_text(w * 0.5, h * 0.5,
                          text=f"Sphere Special-Effect Room\nFocus echo at 2R/c = {rb.focus_echo_ms:.1f} ms",
                          fill="#FFCC33", font=theme.font("SMALL"), justify="center")
            return
        f_max = max(300.0, rb.schroeder_freq_hz * 1.2)
        col_map = {"axial": "#FF5555", "tangential": "#FFCC33", "oblique": "#55CFFF"}
        h_map = {"axial": 0.80, "tangential": 0.52, "oblique": 0.30}
        for m in rb.modes:
            x = (m.freq_hz / f_max) * (w - 16) + 8
            top = h - 14 - (h - 24) * h_map.get(m.kind, 0.3)
            c.create_line(x, h - 14, x, top, fill=col_map.get(m.kind, "#888888"), width=2 if m.kind == "axial" else 1)
        # Mark Schroeder frequency f_S
        xs = sm.clamp((rb.schroeder_freq_hz / f_max) * (w - 16) + 8, 8, w - 8)
        c.create_line(xs, 8, xs, h - 14, fill="#00FF66", dash=(3, 2))
        c.create_text(8, h - 6, anchor="w", text="0 Hz", fill="#8899AA", font=theme.font("SMALL"))
        c.create_text(w - 8, h - 6, anchor="e", text=f"{f_max:.0f} Hz (f_S={rb.schroeder_freq_hz:.0f})",
                      fill="#00FF66", font=theme.font("SMALL"))

    def _draw_coverage_map(self, eng):
        c = self.cov_canvas
        c.delete("all")
        w = max(int(c.winfo_width()), theme.scaled(248))
        h = max(int(c.winfo_height()), theme.scaled(118))
        if getattr(self, "diag_map_mode_var", None) is not None and self.diag_map_mode_var.get() == "sweet_spot":
            smap = sp_ht.compute_sweet_spot_map(eng.speakers, params=eng.params, extent_m=1.5, n_grid=13, n_test_sources=8)
            ny, nx = smap.r_e_err_deg.shape
            cw = w / float(nx)
            ch = h / float(ny)
            for iy in range(ny):
                y0 = (ny - 1 - iy) * ch
                for ix in range(nx):
                    x0 = ix * cw
                    col = self._err_to_hex(float(smap.r_e_err_deg[iy, ix]))
                    c.create_rectangle(x0, y0, x0 + cw + 0.5, y0 + ch + 0.5, fill=col, outline="")
            c.create_line(0, h * 0.5, w, h * 0.5, fill="#1E293B", dash=(2, 3))
            c.create_line(w * 0.5, 0, w * 0.5, h, fill="#1E293B", dash=(2, 3))
            lx = sm.clamp((eng.listener.x + 1.5) / 3.0, 0.0, 1.0) * w
            ly = sm.clamp((1.5 - eng.listener.y) / 3.0, 0.0, 1.0) * h
            c.create_oval(lx - 4, ly - 4, lx + 4, ly + 4, outline="#00FFFF", width=2)
            self.cov_stats_lbl.config(
                text=(
                    f"Sweet-spot XY (±1.5m): center {smap.center_err_deg:.1f}° | "
                    f"min {smap.min_err_deg:.1f}° | <10°: {smap.pct_under_10_deg:.0f}%"
                )
            )
            return
        n_az, n_el = 24, 13
        cmap = sp_pan.compute_layout_coverage_map(eng, n_az=n_az, n_el=n_el)
        cw = w / float(n_az)
        ch = h / float(n_el)
        for ie in range(n_el):
            y0 = (n_el - 1 - ie) * ch
            y1 = y0 + ch + 0.5
            for ia in range(n_az):
                x0 = ia * cw
                x1 = x0 + cw + 0.5
                col = self._err_to_hex(float(cmap.r_e_err_deg[ie, ia]))
                c.create_rectangle(x0, y0, x1, y1, fill=col, outline="")

        c.create_line(0, h * 0.5, w, h * 0.5, fill="#1E293B", dash=(2, 3))
        c.create_line(w * 0.5, 0, w * 0.5, h, fill="#1E293B", dash=(2, 3))

        for sp in eng.speakers:
            if not sp.enabled or sp.id.upper() == "LFE":
                continue
            p_loc = eng.listener.world_to_listener(sp.position)
            s_az, s_el, _ = sm.cartesian_to_spherical(*p_loc)
            sx = ((s_az + 180.0) / 360.0) * w
            sy = ((90.0 - s_el) / 180.0) * h
            c.create_oval(sx - 3, sy - 3, sx + 3, sy + 3, fill="#FFFFFF", outline="#000000", width=1)

        paz = float(self.probe_az_var.get())
        pel = float(self.probe_el_var.get())
        px = ((paz + 180.0) / 360.0) * w
        py = ((90.0 - pel) / 180.0) * h
        c.create_oval(px - 4, py - 4, px + 4, py + 4, outline="#00FFFF", width=2)

        self.cov_stats_lbl.config(
            text=(
                f"Sphere r_E map ({eng.params['panner']}/{eng.params['vbap_norm']}): "
                f"mean {cmap.mean_r_e_err_deg:.1f}° | <5°: {cmap.pct_under_5_deg:.0f}%"
            )
        )

    def _on_tree_select(self, _event=None):
        if self._syncing_ui or self._suppress_tree_select:
            return
        sel = self.spk_tree.selection()
        if not sel:
            return
        new_idx = int(sel[0])
        if new_idx == self.selected_speaker_idx and not self._selected_is_listener:
            return
        self.selected_speaker_idx = new_idx
        self._selected_is_listener = False
        # Only update selected-speaker inspector + viewport (no heavy diagnostics recompute!)
        self.refresh_all(run_diagnostics=False)

    def _apply_preset(self):
        lbl = self.preset_var.get()
        key = next((k for k, v in sl.LAYOUT_PRESETS if v == lbl), "stereo")
        sc = self.scene
        sc.layout_preset = key
        if key != "custom":
            sc.speakers = sl.make_preset_layout(key, params=sc.params, listener_pos=sc.listener.position)
            sl.apply_auto_alignment(sc.speakers, sc.listener, sc.params, aim_to_listener=True)
            self.selected_speaker_idx = 0
        self.engine.invalidate_lookahead()
        self.refresh_all()
        self._mirror_levels_to_mixer()
        self.app.log(f"[LAYOUT] Applied '{key}' preset ({len(sc.speakers)} speakers).", "SUCCESS")

    def _auto_align(self):
        sc = self.scene
        sl.apply_auto_alignment(sc.speakers, sc.listener, sc.params, aim_to_listener=False)
        self.engine.invalidate_lookahead()
        self.refresh_all()
        self.app.log("[LAYOUT] Applied auto time/level alignment to all enabled speakers.", "SUCCESS")

    def _aim_all_to_listener(self):
        sc = self.scene
        for sp in sc.speakers:
            sp.aim_at(sc.listener.position)
        self.refresh_all()

    def _add_speaker(self):
        sc = self.scene
        idx = len(sc.speakers) + 1
        sp = SpeakerSpec(f"S{idx}", 0.0, 2.0, 0.5)
        sp.aim_at(sc.listener.position)
        sc.speakers.append(sp)
        sc.layout_preset = "custom"
        self.selected_speaker_idx = len(sc.speakers) - 1
        self.refresh_all()

    def _remove_speaker(self):
        sc = self.scene
        if len(sc.speakers) <= 2:
            messagebox.showinfo("Minimum speakers", "Keep at least 2 speakers in the layout.")
            return
        sp = self._selected_speaker()
        if sp is None:
            return
        sc.speakers.pop(self.selected_speaker_idx)
        sc.layout_preset = "custom"
        self.selected_speaker_idx = max(0, self.selected_speaker_idx - 1)
        self.refresh_all()

    def _apply_speaker_entries(self):
        if self._syncing_ui:
            return
        sp = self._selected_speaker()
        if sp is None:
            return
        try:
            new_id = self.spk_vars["id"].get().strip() or sp.id
            nx = float(self.spk_vars["x"].get())
            ny = float(self.spk_vars["y"].get())
            nz = float(self.spk_vars["z"].get())
            ndly = max(0.0, float(self.spk_vars["delay_ms"].get()))
            ngain = float(self.spk_vars["gain_db"].get())
        except ValueError:
            self.refresh_all()
            return
        sp.id = new_id
        sp.delay_ms = ndly
        sp.gain_db = ngain
        sp.enabled = bool(self.spk_en_var.get())
        sp.small = bool(self.spk_small_var.get())
        sp.polarity = -1 if self.spk_pol_var.get().strip().startswith("-") else 1
        if self.mirror_var.get():
            sl.apply_mirror_edit(self.scene.speakers, sp, (nx, ny, nz), self.scene.listener)
        else:
            sp.position = (nx, ny, nz)
            sp.aim_at(self.scene.listener.position)
        self.scene.layout_preset = "custom"
        self.engine.invalidate_lookahead()
        self.refresh_all()

    def _apply_listener_entries(self):
        if self._syncing_ui:
            return
        try:
            lx = float(self.lis_vars["x"].get())
            ly = float(self.lis_vars["y"].get())
            lz = float(self.lis_vars["z"].get())
            yaw = float(self.lis_vars["yaw"].get())
            pitch = float(self.lis_vars["pitch"].get())
            roll = float(self.lis_vars["roll"].get())
        except ValueError:
            self.refresh_all()
            return
        self.scene.listener.position = (lx, ly, lz)
        self.scene.listener.set_ypr(yaw, pitch, roll)
        sp_cal.recompute_live_alignment(self.scene.speakers, self.scene.listener, self.scene.room_a, self.scene.params)
        self.engine.invalidate_lookahead()
        self.refresh_all()

    def _reset_listener(self):
        self.scene.listener.position = (0.0, 0.0, 0.0)
        self.scene.listener.set_orientation(sm.quat_identity())
        self.engine.invalidate_lookahead()
        self.refresh_all()

    def _apply_registry_param(self, key):
        if self._syncing_ui:
            return
        raw = self.reg_vars[key].get()
        if key == "upmix_preset":
            import upmix_612 as u612
            u612.apply_upmix_preset(self.scene.params, str(raw))
            self.sync_upmix()
        else:
            self.scene.params.set(key, raw, strict=False)
        if key.startswith("upmix_"):
            mixer = getattr(self.app, "tab_widgets", {}).get("mixer")
            if mixer is not None and hasattr(mixer, "sync_upmix"):
                mixer.sync_upmix()
        if key.startswith("ai_"):
            if key == "ai_mode":
                eng = getattr(self.app, "engine", None)
                mk = str(self.scene.params["ai_mode"])
                if eng is not None and mk in ("hybrid_2stem", "hybrid_4stem") and hasattr(eng, "start_ai_worker"):
                    ws = eng.ai_worker_stats() if hasattr(eng, "ai_worker_stats") else {}
                    want_s = 4 if mk == "hybrid_4stem" else 2
                    if not ws.get("running") or ws.get("stems") != want_s:
                        eng.start_ai_worker(model_id="builtin_causal_4stem" if want_s == 4 else "builtin_causal_2stem", stems_hint=want_s, async_spawn=True)
                elif eng is not None and mk in ("off", "conductor_0ms") and hasattr(eng, "stop_ai_worker"):
                    ws = eng.ai_worker_stats() if hasattr(eng, "ai_worker_stats") else {}
                    if ws.get("running"):
                        eng.stop_ai_worker()
            for tname in ("audio", "mixer", "ai_live"):
                tb = getattr(self.app, "tab_widgets", {}).get(tname)
                if tb is not None and hasattr(tb, "sync_ai"): tb.sync_ai()
        if key == "speaker_span_deg" and self.scene.layout_preset == "stereo":
            self.scene.speakers = sl.make_preset_layout(
                "stereo", params=self.scene.params, listener_pos=self.scene.listener.position
            )
            sl.apply_auto_alignment(self.scene.speakers, self.scene.listener, self.scene.params, aim_to_listener=True)
        if key in dq.GEOMETRY_KEYS and str(self.scene.layout_preset).startswith("desk_quad_"):
            self.scene.speakers = sl.make_preset_layout(
                self.scene.layout_preset, params=self.scene.params, listener_pos=self.scene.listener.position
            )
            sl.apply_auto_alignment(self.scene.speakers, self.scene.listener, self.scene.params, aim_to_listener=True)
        if key in ("dh_radius_m", "dh_height_elev_deg", "dh_height_az_deg") and str(self.scene.layout_preset) in ("desk_hex", "desk_hex_612"):
            self.scene.speakers = sl.make_preset_layout(
                self.scene.layout_preset, params=self.scene.params, listener_pos=self.scene.listener.position
            )
            sl.apply_auto_alignment(self.scene.speakers, self.scene.listener, self.scene.params, aim_to_listener=True)
        self.engine.invalidate_lookahead()
        self.refresh_all()

    # ---- Quad levels (store only in Phase A; the live renderer applies them in Phase D) ---- #
    def _on_level_slider(self, key):
        if self._syncing_ui:
            return
        self.scene.params.set(key, self.level_vars[key].get(), strict=False)
        self._update_level_label()
        self._mirror_levels_to_mixer()

    def _mirror_levels_to_mixer(self):
        """Keep the Mixer tab's Quad levels strip in step (same three settings)."""
        mixer = getattr(self.app, "tab_widgets", {}).get("mixer")
        sync = getattr(mixer, "sync_levels", None)
        if sync is not None:
            sync()

    def sync_upmix(self):
        self._syncing_ui = True
        try:
            for k in ("upmix_preset", "upmix_apply_to_tracks", "upmix_vocal_lock", "upmix_surround_wrap",
                      "upmix_height_lift", "upmix_ambience", "upmix_mono_width", "upmix_haas_ms", "upmix_room_er"):
                var = self.reg_vars.get(k)
                if var is not None:
                    val = self.scene.params[k]
                    var.set(bool(val) if isinstance(var, tk.BooleanVar) else str(val))
        finally:
            self._syncing_ui = False

    def sync_ai(self):
        self._syncing_ui = True
        try:
            for k in ("ai_mode", "ai_conductor_strength", "ai_semantic_height", "ai_semantic_sub",
                      "ai_blend", "ai_vocal_gain_db", "ai_vocal_elev_deg", "ai_vocal_az_deg",
                      "ai_dialogue_dereverb", "ai_music_wrap_boost", "ai_bass_sub_boost_db", "ai_drum_punch",
                      "ai_immersive_360", "ai_binaural_decode", "ai_rear_focus", "ai_height_focus", "ai_lfe_subharm", "ai_room_fdn", "ai_auto_lufs"):
                var = self.reg_vars.get(k)
                if var is not None and k in self.scene.params:
                    val = self.scene.params[k]
                    var.set(bool(val) if isinstance(var, tk.BooleanVar) else str(val))
        finally:
            self._syncing_ui = False

    def sync_levels(self):
        """Mixer tab -> Layout tab: re-read Quad and Hex sliders from the settings."""
        self._syncing_ui = True
        try:
            for k, var in self.level_vars.items():
                var.set(float(self.scene.params[k]))
            self._update_level_label()
            for k, var in self.hex_level_vars.items():
                var.set(float(self.scene.params[k]))
            for k, var in getattr(self, "hex612_extra_vars", {}).items():
                var.set(float(self.scene.params[k]))
            self._update_hex_level_label()
        finally:
            self._syncing_ui = False

    def _update_level_label(self):
        self.level_lbl.config(text=dq.levels_readout(self.scene.params))

    def _on_hex_level_slider(self, key):
        if self._syncing_ui: return
        var = self.hex_level_vars.get(key) or getattr(self, "hex612_extra_vars", {}).get(key)
        if var is not None: self.scene.params.set(key, var.get(), strict=False)
        self._update_hex_level_label(); self._mirror_levels_to_mixer()

    def _update_hex_level_label(self):
        e = self.engine; ch = e._stream_channels_out() if hasattr(e, "_stream_channels_out") else 2; act = bool(getattr(e, "is_active", False))
        on612 = quad_mixer.hex612_levels_active(self.scene, ch, act); on6 = quad_mixer.hex_levels_active(self.scene, ch, act)
        if ch >= 8 or str(getattr(self.scene, "layout_preset", "")) == "desk_hex_612":
            self.hex_level_lbl.config(text=ssets.hex612_levels_readout(self.scene.params))
        else:
            self.hex_level_lbl.config(text=ssets.hex_levels_readout(self.scene.params))
        p = theme.PALETTE
        self.hex_level_status_lbl.config(
            text=("active: 6.1.2 (all 8 speakers + sub)" if on612 else ("active: all six speakers" if on6 else "stored only (needs Desk Hex / 6.1.2 on a running 6/8-channel stream)")),
            fg=p["accent"] if (on612 or on6) else p["muted"],
        )

    def _reset_hex_level(self, key):
        self.scene.params.set(key, sp_reg.PARAM_BY_KEY[key].default, strict=False)
        self.sync_levels()
        self._mirror_levels_to_mixer()

    def _reset_hex_levels(self):
        for key in ssets.HEX612_LEVEL_KEYS + ("dh_sub_tap_db",):
            self.scene.params.set(key, sp_reg.PARAM_BY_KEY[key].default, strict=False)
        self.refresh_all(run_diagnostics=False)
        self._mirror_levels_to_mixer()

    def _reset_level(self, key):
        """Reset one slider to its default (Reset per slider, as in the Mixer tab strip)."""
        self.scene.params.set(key, sp_reg.PARAM_BY_KEY[key].default, strict=False)
        self.sync_levels()
        self._mirror_levels_to_mixer()

    def _reset_levels(self):
        for key in dq.LEVEL_KEYS:
            self.scene.params.set(key, sp_reg.PARAM_BY_KEY[key].default, strict=False)
        self.refresh_all(run_diagnostics=False)
        self._mirror_levels_to_mixer()

    def _swap_casio(self):
        cur = self.scene.params["casio_orientation"]
        new = dq.ORIENT_KEYS if cur == dq.ORIENT_BACK else dq.ORIENT_BACK
        self.scene.params.set("casio_orientation", new, strict=False)
        self.refresh_all(run_diagnostics=False)
        self.app.log(f"[LAYOUT] Casio orientation: {new}.", "SUCCESS")

    def _load_measurements(self):
        path = filedialog.askopenfilename(
            title="Load desk quad measurements", filetypes=[("JSON", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            updates = dq.load_measurements_file(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Desk Quad measurements", str(exc))
            return
        self.scene.params.update(updates)
        if str(self.scene.layout_preset).startswith("desk_quad_"):
            self.scene.speakers = sl.make_preset_layout(
                self.scene.layout_preset, params=self.scene.params, listener_pos=self.scene.listener.position
            )
            sl.apply_auto_alignment(self.scene.speakers, self.scene.listener, self.scene.params, aim_to_listener=True)
        self.engine.invalidate_lookahead()
        self.refresh_all()
        self.app.log(f"[LAYOUT] Loaded {len(updates)} desk quad values from {path}.", "SUCCESS")

    def _save_layout_file(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("Aux2Note Layout JSON", "*.json")],
            initialfile=f"layout_{self.scene.layout_preset}.json",
        )
        if not path:
            return
        try:
            sl.save_layout_json(path, self.scene)
            self.app.log(f"[LAYOUT] Saved layout to {path}", "SUCCESS")
        except Exception as e:
            messagebox.showerror("Save Layout failed", str(e))

    def _load_layout_file(self):
        path = filedialog.askopenfilename(
            filetypes=[("Aux2Note Layout JSON", "*.json"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            sl.load_layout_json(path, self.scene)
            self.selected_speaker_idx = 0
            self.engine.invalidate_lookahead()
            self.refresh_all()
            self.app.log(f"[LAYOUT] Loaded layout from {path}", "SUCCESS")
        except Exception as e:
            messagebox.showerror("Load Layout failed", str(e))

    def _load_sofa_file(self):
        path = filedialog.askopenfilename(
            filetypes=[("SOFA HRTF / NPZ", "*.sofa *.npz"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            ds = sp_bin.load_sofa(path, target_sample_rate=self.engine.sample_rate)
            self.scene._hrtf_dataset = ds
            self.scene.sofa_path = path
            self.scene.params["hrtf_source"] = "sofa"
            self.engine.invalidate_lookahead()
            self.refresh_all()
            lic = ds.metadata.get("license", "")
            self.app.log(
                f"[HRTF] Loaded {ds.n_dirs} directions ({ds.n_taps} taps @ {ds.sample_rate} Hz) "
                f"from {path}. License: {lic}",
                "SUCCESS",
            )
        except Exception as e:
            messagebox.showerror("Load SOFA HRTF failed", str(e))

    # ------------------------------------------------------------------ #
    # 3D Viewport Mouse Interaction
    # ------------------------------------------------------------------ #
    def _hit_test(self, x, y):
        for item in reversed(self._hits):
            kind, idx, sx, sy, rad, wx, wy, wz = item
            if math.hypot(x - sx, y - sy) <= max(rad + 6.0, 14.0):
                return item
        return None

    def _on_press(self, event):
        hit = self._hit_test(event.x, event.y)
        self._drag_last = (event.x, event.y)
        state = event.state if isinstance(event.state, int) else 0
        if hit is not None:
            kind, idx, _sx, _sy, _rad, _wx, _wy, wz = hit
            self._drag_target = (kind, idx)
            self._drag_z0 = wz
            self._drag_mode = "move_z" if (state & _SHIFT_BIT) else "move_xy"
            if kind == "speaker":
                self._selected_is_listener = False
                self.selected_speaker_idx = idx
            else:
                self._selected_is_listener = True
            self.refresh_all()
        else:
            self._drag_mode = "orbit"
            self._drag_target = None

    def _on_rpress(self, event):
        hit = self._hit_test(event.x, event.y)
        self._drag_last = (event.x, event.y)
        if hit is not None:
            kind, idx, _sx, _sy, _rad, _wx, _wy, wz = hit
            self._drag_target = (kind, idx)
            self._drag_z0 = wz
            self._drag_mode = "move_z"
            if kind == "speaker":
                self.selected_speaker_idx = idx
        else:
            self._drag_mode = "orbit"
            self._drag_target = None

    def _on_drag(self, event):
        dx = event.x - self._drag_last[0]
        dy = event.y - self._drag_last[1]
        self._drag_last = (event.x, event.y)

        if self._drag_mode == "orbit":
            self.cam.yaw_deg = sm.wrap_deg(self.cam.yaw_deg + dx * 0.45)
            self.cam.pitch_deg = sm.clamp(self.cam.pitch_deg + dy * 0.45, -15.0, 88.5)
            self.redraw_viewport()
            return

        if not self._drag_target:
            return
        kind, idx = self._drag_target
        w = max(self.canvas.winfo_width(), 200)
        h = max(self.canvas.winfo_height(), 200)
        snap = self._current_snap_key()
        sc = self.scene

        if self._drag_mode == "move_xy":
            pt = self.cam.unproject_to_z_plane(event.x, event.y, w, h, self._drag_z0)
            if pt is None:
                return
            wx, wy, wz = sl.snap_position(pt[0], pt[1], self._drag_z0, snap, sc.listener.position)
        else:
            self._drag_z0 = sm.clamp(self._drag_z0 - dy * 0.03, -3.0, 4.5)
            if kind == "listener":
                cur = sc.listener.position
            else:
                cur = sc.speakers[idx].position
            wx, wy, wz = sl.snap_position(cur[0], cur[1], self._drag_z0, snap, sc.listener.position)

        if kind == "listener":
            sc.listener.position = (wx, wy, wz)
            sp_cal.recompute_live_alignment(sc.speakers, sc.listener, sc.room_a, sc.params)
        elif 0 <= idx < len(sc.speakers):
            sp = sc.speakers[idx]
            if self.mirror_var.get():
                sl.apply_mirror_edit(sc.speakers, sp, (wx, wy, wz), sc.listener)
            else:
                sp.position = (wx, wy, wz)
                sp.aim_at(sc.listener.position)
            sc.layout_preset = "custom"

        self.engine.invalidate_lookahead()
        self.refresh_all()

    def _on_release(self, _event):
        self._drag_mode = None
        self._drag_target = None

    def _on_wheel(self, direction, _event):
        self._zoom_cam(0.88 if direction > 0 else 1.14)
        return "break"

    def _zoom_cam(self, factor):
        self.cam.distance = sm.clamp(self.cam.distance * factor, 3.5, 24.0)
        self.redraw_viewport()

    # ------------------------------------------------------------------ #
    # 3D Viewport Rendering
    # ------------------------------------------------------------------ #
    def redraw_viewport(self):
        c = self.canvas
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 20 or h < 20:
            w, h = 640, 480
        c.delete("all")
        self._hits = []

        proj = lambda x, y, z: self.cam.project(x, y, z, w, h)
        sc = self.scene
        lis = sc.listener

        # Floor grid (1 m intervals)
        ext = int(STAGE_EXTENT)
        for g in range(-ext, ext + 1):
            col = "#1D2430" if g != 0 else "#2E3B52"
            p0, p1 = proj(g, -ext, 0.0), proj(g, ext, 0.0)
            if p0 and p1:
                c.create_line(p0[0], p0[1], p1[0], p1[1], fill=col, width=1)
            q0, q1 = proj(-ext, g, 0.0), proj(ext, g, 0.0)
            if q0 and q1:
                c.create_line(q0[0], q0[1], q1[0], q1[1], fill=col, width=1)

        # Reference distance rings around listener
        for rad in (1.0, 2.0, 3.0):
            pts = []
            for k in range(49):
                ang = 2.0 * math.pi * k / 48.0
                pr = proj(lis.x + rad * math.sin(ang), lis.y + rad * math.cos(ang), lis.z)
                if pr:
                    pts.extend((pr[0], pr[1]))
            if len(pts) >= 6:
                c.create_line(*pts, fill="#223044", width=1)

        # Compass labels
        for text, cx, cy, col in (
            ("FRONT (+Y)", 0.0, ext + 0.45, "#00FF66"),
            ("BACK (-Y)", 0.0, -(ext + 0.45), "#667788"),
            ("LEFT (-X)", -(ext + 0.55), 0.0, "#6688AA"),
            ("RIGHT (+X)", ext + 0.55, 0.0, "#6688AA"),
        ):
            pr = proj(cx, cy, 0.0)
            if pr:
                c.create_text(pr[0], pr[1], text=text, fill=col, font=theme.font("SMALL"))

        # Collect listener + speakers for painter's depth sorting
        items = []
        pr_lis = proj(lis.x, lis.y, lis.z)
        if pr_lis is not None:
            items.append((pr_lis[2], "listener", -1, lis.x, lis.y, lis.z, pr_lis))

        for idx, sp in enumerate(sc.speakers):
            pr = proj(sp.x, sp.y, sp.z)
            if pr is not None:
                items.append((pr[2], "speaker", idx, sp.x, sp.y, sp.z, pr))

        items.sort(key=lambda it: it[0], reverse=True)

        for _depth, kind, idx, wx, wy, wz, (sx, sy, _d, scale) in items:
            # Drop line to z=0 floor
            fl = proj(wx, wy, 0.0)
            if fl:
                c.create_line(fl[0], fl[1], sx, sy, fill="#2D3748", width=1, dash=(2, 3))
                c.create_oval(fl[0] - 2.5, fl[1] - 2.5, fl[0] + 2.5, fl[1] + 2.5,
                              fill="#334155", outline="")

            if kind == "listener":
                # Facing arrow rotated by listener quaternion
                fwd = sm.quat_rotate_vec(lis.orientation, (0.0, 0.75, 0.0))
                pr_nose = proj(lis.x + fwd[0], lis.y + fwd[1], lis.z + fwd[2])
                if pr_nose:
                    c.create_line(sx, sy, pr_nose[0], pr_nose[1],
                                  fill="#00FF66", width=2, arrow=tk.LAST)
                hr = max(9.0, min(18.0, 0.28 * scale))
                c.create_oval(sx - hr, sy - hr, sx + hr, sy + hr,
                              fill="#163022", outline="#FFFFFF" if self._selected_is_listener else "#00FF66",
                              width=2)
                c.create_text(sx, sy + hr + 10, text="LISTENER", fill="#00FF66", font=theme.font("SMALL"))
                self._hits.append(("listener", -1, sx, sy, hr, wx, wy, wz))
            else:
                sp = sc.speakers[idx]
                is_sel = (not self._selected_is_listener) and (idx == self.selected_speaker_idx)
                # Aim arrow
                ax, ay, az = sp.aim_vector
                pr_aim = proj(wx + ax * 0.45, wy + ay * 0.45, wz + az * 0.45)
                if pr_aim and sp.enabled:
                    c.create_line(sx, sy, pr_aim[0], pr_aim[1],
                                  fill="#00CFFF" if is_sel else "#4A7A99", width=2 if is_sel else 1, arrow=tk.LAST)

                sz = max(6.0, min(13.0, 0.19 * scale))
                if is_sel:
                    sz += 2.0
                fill = "#444444" if not sp.enabled else ("#8B5CF6" if wz > 0.3 else "#00B4D8")
                outline = "#FFFFFF" if is_sel else "#0D1117"
                c.create_rectangle(sx - sz, sy - sz, sx + sz, sy + sz,
                                   fill=fill, outline=outline, width=2 if is_sel else 1)
                c.create_text(sx, sy - sz - 9, text=sp.id,
                              fill="#FFFFFF" if is_sel else "#C8D6E5",
                              font=theme.font("UI_BOLD") if is_sel else theme.font("SMALL"))
                self._hits.append(("speaker", idx, sx, sy, sz, wx, wy, wz))

        if str(getattr(sc, "layout_preset", "")).strip().lower() == "desk_hex_612":
            pr_sub = proj(lis.x, lis.y + 0.65, -0.55)
            if pr_sub is not None:
                sx, sy = pr_sub[0], pr_sub[1]
                c.create_rectangle(sx - 9, sy - 9, sx + 9, sy + 9, fill="#9C4221", outline="#FFCC00", width=2)
                c.create_text(sx, sy + 16, text="SUB (.1 USB)", fill="#FFCC00", font=theme.font("SMALL"))
        # Top-left HUD
        n_en = sum(1 for sp in sc.speakers if sp.enabled)
        hole = sl.max_sphere_hole_deg(sc.speakers, lis)
        c.create_text(
            10, 10, anchor="nw",
            text=(
                f"Layout: {sc.layout_preset.upper()}  |  Speakers: {n_en}/{len(sc.speakers)} enabled  |  "
                f"Max sphere hole: {hole:.1f}°  |  Output: {sc.params['output_mode']}"
                + (f"  |  Upmix: {str(sc.params['upmix_preset']).upper()}" if ("upmix_preset" in sc.params and str(sc.params["upmix_preset"]) != "off") else "")
            ),
            fill="#9FB3C8", font=theme.font("MONO"),
        )

    # ------------------------------------------------------------------ #
    # Tab Contract
    # ------------------------------------------------------------------ #
    def on_show(self):
        self._diag_shown = True
        self.refresh_all(run_diagnostics=True)

    def on_tick(self):
        pass

    def _on_scale(self, _scale):
        try:
            self.insp_scroll.canvas.configure(width=theme.scaled(276))
            self.redraw_viewport()
        except tk.TclError:
            pass

    def _on_destroy_event(self, event):
        if str(event.widget) == str(self):
            theme.remove_scale_listener(self._on_scale)
            if hasattr(self, "_diag_pipeline") and self._diag_pipeline is not None:
                self._diag_pipeline.shutdown()

    def destroy(self):
        theme.remove_scale_listener(self._on_scale)
        if hasattr(self, "_diag_pipeline") and self._diag_pipeline is not None:
            self._diag_pipeline.shutdown()
        super().destroy()

    def _open_params_dialog(self):
        from spatial_params_dialog import SpatialParamsDialog
        def _on_chg():
            self.engine.invalidate_lookahead()
            self.refresh_all()
        SpatialParamsDialog(self.winfo_toplevel(), self.scene, on_change=_on_chg)

    def _open_blind_ab(self):
        from spatial_params_dialog import BlindABDialog
        def _on_chg():
            self.engine.invalidate_lookahead()
            self.refresh_all()
        BlindABDialog(self.winfo_toplevel(), self.scene, on_apply_params=_on_chg)
