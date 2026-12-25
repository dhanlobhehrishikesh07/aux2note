"""tab_ai_live.py (Phase B Pro / v088: Audio-First Real-Time 4-Model & Frequency Visualizer)"""
import math, time, tkinter as tk
from tkinter import ttk
import spatial_params as sp_reg, ui_theme as theme
from scroll_frame import ScrollableFrame
from tabs import BaseTab

ZONE_COLORS = {"sub": "#FF7B00", "vocal": "#00E5FF", "drum": "#FFD60A", "ring": "#00E676", "sky": "#C77DFF"}
ALL_AI_SLIDERS = (
    ("ai_conductor_strength", "Conductor"), ("ai_semantic_height", "Sky Lift"), ("ai_semantic_sub", "Sub Impact"),
    ("ai_blend", "AI Blend"), ("ai_vocal_gain_db", "Vocal dB"), ("ai_vocal_elev_deg", "Vocal Elev°"),
    ("ai_vocal_az_deg", "Vocal Az°"), ("ai_dialogue_dereverb", "Dereverb M4"), ("ai_music_wrap_boost", "Music Boost"),
    ("ai_bass_sub_boost_db", "Bass Sub dB"), ("ai_drum_punch", "Drum Punch"), ("ai_immersive_360", "360° Object"),
)
AI_MODES = (
    ("off", "Off (Layer 1 Math)"), ("conductor_0ms", "AI Conductor (0 ms)"),
    ("hybrid_2stem", "Hybrid 2-Stem (Voc/Mus)"), ("hybrid_4stem", "Hybrid 4-Stem (V/D/B/O)"),
)


class Tab(BaseTab):
    title = "AI Live"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.engine = app.engine; self.columnconfigure(0, weight=1); self.rowconfigure(0, weight=1)
        self._syncing = False; self._manual_pause = False; self._auto_paused = False; self.vars = {}; self.phase_c_vars = {}; self.phase_d_vars = {}
        self._last_tick_perf = 0.0; self._tick_min_dt = 0.080  # v095: 12.5 Hz low-GIL UI cadence
        self._spec_pool = None; self._stem_pool = None; self._brain_pool = None; self._dome_pool = None
        self.scroll = ScrollableFrame(self); self.scroll.grid(row=0, column=0, sticky="nsew")
        body = self.scroll.body; body.columnconfigure(0, weight=1); body.columnconfigure(1, weight=1)
        self._build_topbar(body); self._build_model_cards(body); self._build_phase_d_strip(body); self._build_visuals(body); self._build_controls(body)
        self.sync_ai()

    def _build_topbar(self, parent):
        p = theme.PALETTE
        bar = tk.Frame(parent, bg=p["surface1"], highlightbackground=p["border"], highlightthickness=1, padx=10, pady=4)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(8, 4))
        tk.Label(bar, text="AI LIVE STUDIO — 10-MODEL PRECISION ENGINE", bg=p["surface1"], fg="#C77DFF", font=theme.font("UI_BOLD")).pack(side="left")
        self.mode_var = tk.StringVar(value=AI_MODES[0][1])
        self.mode_combo = ttk.Combobox(bar, textvariable=self.mode_var, state="readonly", width=23, values=[v for _, v in AI_MODES])
        self.mode_combo.pack(side="left", padx=(12, 8)); self.mode_combo.bind("<<ComboboxSelected>>", self._on_mode_change)
        self.binaural_var = tk.BooleanVar(value=False)
        self.binaural_chk = tk.Checkbutton(
            bar, text="Binaural 3D Decode", variable=self.binaural_var, command=self._on_binaural_toggle,
            bg=p["surface1"], fg="#00E5FF", selectcolor=p["surface2"], activebackground=p["surface1"],
            activeforeground="#00E5FF", font=theme.font("SMALL"),
        )
        self.binaural_chk.pack(side="left", padx=(4, 8))
        for pkey, plbl, pcol in (("ai_rear_focus", "Rear", "#38B2AC"), ("ai_height_focus", "Height", "#C77DFF")):
            sp_c = sp_reg.PARAM_BY_KEY[pkey]
            tk.Label(bar, text=f"{plbl}:", bg=p["surface1"], fg=pcol, font=theme.font("SMALL")).pack(side="left", padx=(4, 2))
            pv = tk.DoubleVar(value=float(sp_c.default)); self.phase_c_vars[pkey] = pv
            tk.Scale(
                bar, from_=sp_c.min, to=sp_c.max, resolution=0.05, orient="horizontal", variable=pv,
                showvalue=True, length=theme.scaled(68), bg=p["surface1"], troughcolor=p["surface2"],
                fg=pcol, highlightthickness=0, bd=0, sliderlength=theme.scaled(10),
                command=lambda _v, k=pkey: self._on_phase_c_slider(k),
            ).pack(side="left", padx=(0, 6))
        self.guard_badge = tk.Label(bar, text="AUDIO PRIORITY: ACTIVE", bg="#00AA55", fg="white", font=theme.font("SMALL"), padx=8, pady=2)
        self.guard_badge.pack(side="right", padx=(6, 0))
        self.pause_btn = tk.Button(bar, text="Pause Visuals", command=self._toggle_pause, bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"), padx=8, pady=2)
        self.pause_btn.pack(side="right", padx=(6, 0))
        tk.Button(bar, text="Open Setup Checks ->", command=lambda: self.app.select_tab("setup"), bg=p["surface2"], fg="#00E5FF", relief="flat", font=theme.font("SMALL"), padx=8, pady=2).pack(side="right")

    def _build_model_cards(self, parent):
        p = theme.PALETTE
        strip = tk.Frame(parent, bg=p["bg"]); strip.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=4)
        self._m_cards = {}
        for i, (k, cap, col) in enumerate((("m1", "M1: SPEECH GATE", "#00E5FF"), ("m2", "M2: YAMNET 521 BRAIN", "#C77DFF"), ("m3", "M3: CAUSAL 4-STEM", "#00E676"), ("m4", "M4: PER-BIN DEREVERB", "#FFD60A"), ("m5", "M5/8/10: HRTF + GCC-PHAT + IMM", "#FF7B00"))):
            strip.columnconfigure(i, weight=1, uniform="mcards")
            box = tk.Frame(strip, bg=p["surface1"], highlightbackground=p["border"], highlightthickness=1, padx=8, pady=4)
            box.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 4, 0))
            tk.Label(box, text=cap, bg=p["surface1"], fg=col, font=theme.font("SMALL"), anchor="w").pack(fill="x")
            v1 = tk.StringVar(value="-"); v2 = tk.StringVar(value="-")
            tk.Label(box, textvariable=v1, bg=p["surface1"], fg=p["text"], font=theme.font("UI_BOLD"), anchor="w").pack(fill="x", pady=(2, 0))
            tk.Label(box, textvariable=v2, bg=p["surface1"], fg=p["muted"], font=theme.font("MONO"), anchor="w").pack(fill="x")
            self._m_cards[k] = (v1, v2)

    def _build_phase_d_strip(self, parent):
        p = theme.PALETTE
        strip = tk.Frame(parent, bg=p["bg"]); strip.grid(row=2, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 4))
        self._phase_d_cards = {}
        for i, (k, cap, col) in enumerate((
            ("m6", "M6: CINEMA .1 LFE SUB-HARM", "#FF5722"),
            ("m7", "M7: ADAPTIVE 8CH FDN ROOM", "#38BDF8"),
            ("mc", "MULTI-CORE LOAD (C0 RT / C1 STEM / C2 AI)", "#A3E635"),
        )):
            strip.columnconfigure(i, weight=1, uniform="pdcards")
            box = tk.Frame(strip, bg=p["surface1"], highlightbackground=p["border"], highlightthickness=1, padx=8, pady=4)
            box.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 4, 0))
            hdr_r = tk.Frame(box, bg=p["surface1"]); hdr_r.pack(fill="x")
            tk.Label(hdr_r, text=cap, bg=p["surface1"], fg=col, font=theme.font("SMALL"), anchor="w").pack(side="left")
            if k == "m6":
                sp_l = sp_reg.PARAM_BY_KEY["ai_lfe_subharm"]
                vl = tk.DoubleVar(value=float(sp_l.default)); self.phase_d_vars["ai_lfe_subharm"] = vl
                tk.Scale(hdr_r, from_=sp_l.min, to=sp_l.max, resolution=0.05, orient="horizontal", variable=vl, showvalue=True, length=theme.scaled(74),
                         bg=p["surface1"], troughcolor=p["surface2"], fg=col, highlightthickness=0, bd=0, sliderlength=theme.scaled(10),
                         command=lambda _v: self._on_phase_d_slider("ai_lfe_subharm")).pack(side="right")
            elif k == "m7":
                sp_r = sp_reg.PARAM_BY_KEY["ai_room_fdn"]
                vr = tk.DoubleVar(value=float(sp_r.default)); self.phase_d_vars["ai_room_fdn"] = vr
                tk.Scale(hdr_r, from_=sp_r.min, to=sp_r.max, resolution=0.05, orient="horizontal", variable=vr, showvalue=True, length=theme.scaled(74),
                         bg=p["surface1"], troughcolor=p["surface2"], fg=col, highlightthickness=0, bd=0, sliderlength=theme.scaled(10),
                         command=lambda _v: self._on_phase_d_slider("ai_room_fdn")).pack(side="right")
            elif k == "mc":
                va = tk.BooleanVar(value=False); self.phase_d_vars["ai_auto_lufs"] = va
                tk.Checkbutton(hdr_r, text="Auto-LUFS", variable=va, command=self._on_auto_lufs_toggle,
                               bg=p["surface1"], fg="#00E5FF", selectcolor=p["surface2"], activebackground=p["surface1"],
                               activeforeground="#00E5FF", font=theme.font("SMALL")).pack(side="right")
            v1 = tk.StringVar(value="-"); v2 = tk.StringVar(value="-")
            tk.Label(box, textvariable=v1, bg=p["surface1"], fg=p["text"], font=theme.font("UI_BOLD"), anchor="w").pack(fill="x")
            tk.Label(box, textvariable=v2, bg=p["surface1"], fg=p["muted"], font=theme.font("MONO"), anchor="w").pack(fill="x")
            self._phase_d_cards[k] = (v1, v2)

    def _build_visuals(self, parent):
        p = theme.PALETTE
        left = tk.LabelFrame(parent, text=" LIVE 32-BAND FREQUENCY ROUTING (30 Hz -> 8 kHz) & 4-STEM METERS ", bg=p["surface1"], fg="#00E5FF", font=theme.font("UI_BOLD"), padx=8, pady=4)
        left.grid(row=3, column=0, sticky="nsew", padx=(10, 5), pady=4); left.columnconfigure(0, weight=1)
        self.spec_canvas = tk.Canvas(left, bg="#080B10", highlightthickness=0, height=theme.scaled(136)); self.spec_canvas.grid(row=0, column=0, sticky="ew")
        leg = tk.Frame(left, bg=p["surface1"]); leg.grid(row=1, column=0, sticky="ew", pady=(4, 2))
        for nm, col in (("SUB .1", ZONE_COLORS["sub"]), ("VOCAL/SCREEN", ZONE_COLORS["vocal"]), ("DRUMS", ZONE_COLORS["drum"]), ("360° RING", ZONE_COLORS["ring"]), ("SKY HEIGHTS", ZONE_COLORS["sky"])):
            tk.Label(leg, text=f"■ {nm}", bg=p["surface1"], fg=col, font=theme.font("SMALL")).pack(side="left", padx=(0, 8))
        self.stems_canvas = tk.Canvas(left, bg="#080B10", highlightthickness=0, height=theme.scaled(58)); self.stems_canvas.grid(row=2, column=0, sticky="ew", pady=(2, 0))

        right = tk.LabelFrame(parent, text=" AI CONDUCTOR BRAIN CURVES, LIVE MODULATION & 6.1.2 DOME ENERGY ", bg=p["surface1"], fg="#C77DFF", font=theme.font("UI_BOLD"), padx=8, pady=4)
        right.grid(row=3, column=1, sticky="nsew", padx=(5, 10), pady=4); right.columnconfigure(0, weight=3); right.columnconfigure(1, weight=2)
        self.brain_canvas = tk.Canvas(right, bg="#080B10", highlightthickness=0, height=theme.scaled(136)); self.brain_canvas.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.dome_canvas = tk.Canvas(right, bg="#080B10", highlightthickness=0, height=theme.scaled(136), width=theme.scaled(180)); self.dome_canvas.grid(row=0, column=1, sticky="nsew")
        self.mod_lbl = tk.Label(right, text="Live Deltas: VocalLock +0.00 | Wrap +0.00 | Height +0.00 | Hall ER +0.00 | Sub +0.0 dB", bg=p["surface1"], fg="#E0AAFF", font=theme.font("MONO"), anchor="w")
        self.mod_lbl.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))

    def _build_controls(self, parent):
        p = theme.PALETTE
        box = tk.LabelFrame(parent, text=" FULL 12-PARAMETER PHASE B LIVE CONTROL RACK (MIRRORED WITH MIXER & LAYOUT) ", bg=p["surface1"], fg="#00E676", font=theme.font("UI_BOLD"), padx=8, pady=4)
        box.grid(row=4, column=0, columnspan=2, sticky="ew", padx=10, pady=(4, 12))
        for c in range(4): box.columnconfigure(c, weight=1, uniform="aictl")
        for idx, (key, label) in enumerate(ALL_AI_SLIDERS):
            r, c = divmod(idx, 4); spec = sp_reg.PARAM_BY_KEY[key]
            cell = tk.Frame(box, bg=p["surface1"]); cell.grid(row=r, column=c, sticky="ew", padx=6, pady=2)
            tk.Label(cell, text=label, bg=p["surface1"], fg=p["muted"], font=theme.font("SMALL"), width=12, anchor="w").pack(side="left")
            var = tk.DoubleVar(value=float(spec.default)); self.vars[key] = var
            res = 1.0 if "deg" in key else (0.5 if "db" in key else 0.05)
            tk.Scale(cell, from_=spec.min, to=spec.max, resolution=res, orient="horizontal", variable=var, showvalue=True, length=theme.scaled(110),
                     bg=p["surface1"], troughcolor=p["surface2"], fg="#C77DFF", highlightthickness=0, bd=0, sliderlength=theme.scaled(12),
                     command=lambda _v, k=key: self._on_slider(k)).pack(side="left", fill="x", expand=True)

    def _params(self): return self.engine.spatial_scene.params

    def _toggle_pause(self):
        self._manual_pause = not self._manual_pause
        self.pause_btn.configure(text="Resume Visuals" if self._manual_pause else "Pause Visuals")
        self._sync_viz_flag()

    def _sync_viz_flag(self):
        c = getattr(self.engine, "_ai_conductor", None)
        if c is not None: c.viz_enabled = bool((self.app.current_tab_name() == "ai_live") and not self._manual_pause and not self._auto_paused)

    def _on_mode_change(self, _e=None):
        if self._syncing: return
        key = next((k for k, v in AI_MODES if v == self.mode_var.get()), "off")
        self._params().set("ai_mode", key, strict=False)
        if key in ("hybrid_2stem", "hybrid_4stem") and hasattr(self.engine, "start_ai_worker"):
            ws = self.engine.ai_worker_stats(); want_s = 4 if key == "hybrid_4stem" else 2
            if not ws.get("running") or ws.get("stems") != want_s:
                self.engine.start_ai_worker(model_id="builtin_causal_4stem" if want_s == 4 else "builtin_causal_2stem", stems_hint=want_s, async_spawn=True)
        elif key in ("off", "conductor_0ms") and hasattr(self.engine, "stop_ai_worker"):
            ws = self.engine.ai_worker_stats() if hasattr(self.engine, "ai_worker_stats") else {}
            if ws.get("running"):
                self.engine.stop_ai_worker()
        self._mirror_other_tabs()

    def _on_binaural_toggle(self):
        if self._syncing: return
        self._params().set("ai_binaural_decode", bool(self.binaural_var.get()), strict=False)
        self._mirror_other_tabs()

    def _on_phase_c_slider(self, key):
        if self._syncing: return
        self._params().set(key, float(self.phase_c_vars[key].get()), strict=False); self._mirror_other_tabs()

    def _on_phase_d_slider(self, key):
        if self._syncing: return
        self._params().set(key, float(self.phase_d_vars[key].get()), strict=False); self._mirror_other_tabs()

    def _on_auto_lufs_toggle(self):
        if self._syncing: return
        val = bool(self.phase_d_vars["ai_auto_lufs"].get())
        self._params().set("ai_auto_lufs", val, strict=False)
        lpc_b = getattr(self.engine, "live_pc_bridge", None)
        if lpc_b is not None and hasattr(lpc_b, "set_auto_lufs"):
            lpc_b.set_auto_lufs(val)
        self._mirror_other_tabs()

    def _on_slider(self, key):
        if self._syncing: return
        self._params().set(key, float(self.vars[key].get()), strict=False); self._mirror_other_tabs()

    def _mirror_other_tabs(self):
        for tname in ("audio", "mixer", "layout"):
            tb = getattr(self.app, "tab_widgets", {}).get(tname)
            if tb is not None and hasattr(tb, "sync_ai"): tb.sync_ai()

    def sync_ai(self):
        self._syncing = True
        try:
            ps = self._params(); mk = str(ps["ai_mode"]) if "ai_mode" in ps else "off"
            self.mode_var.set(dict(AI_MODES).get(mk, AI_MODES[0][1]))
            if "ai_binaural_decode" in ps:
                self.binaural_var.set(bool(ps["ai_binaural_decode"]))
            for k, v in self.vars.items():
                if k in ps: v.set(float(ps[k]))
            for k, v in self.phase_c_vars.items():
                if k in ps: v.set(float(ps[k]))
            for k, v in self.phase_d_vars.items():
                if k in ps:
                    v.set(bool(ps[k]) if k == "ai_auto_lufs" else float(ps[k]))
        finally: self._syncing = False

    def redraw_all(self):
        cpu_pct = float(self.engine.telemetry.summary().get("cpu_avg_pct", 0.0))
        self._auto_paused = (cpu_pct > 65.0); self._sync_viz_flag()
        if self._manual_pause: self.guard_badge.configure(text="VISUALS PAUSED (MANUAL)", bg="#718096", fg="white"); return
        if self._auto_paused: self.guard_badge.configure(text=f"VISUAL PAUSED — AUDIO PRIORITY (CPU {cpu_pct:.0f}%)", bg="#DD6B20", fg="white"); return
        self.guard_badge.configure(text=f"AUDIO PRIORITY: OK (CPU {cpu_pct:.0f}%)", bg="#00AA55", fg="white")

        cs = self.engine.ai_conductor_stats(); ws = self.engine.ai_worker_stats(); ps = self._params()
        self._m_cards["m1"][0].set(f"{cs.get('vad_backend', 'formant_dsp')} | Speech {cs.get('speech_prob',0)*100:.0f}%")
        self._m_cards["m1"][1].set(f"0 ms lag | {cs.get('infer_ms',0):.2f} ms/frame")
        ev_s = cs.get("top_event_str", "")
        sem_be = cs.get("semantic_backend", "multiband_dsp")
        self._m_cards["m2"][0].set(f"{sem_be} | {ev_s}" if ev_s else str(sem_be))
        doa = self.engine.spatial_doa_stats() if hasattr(self.engine, "spatial_doa_stats") else {}
        self._m_cards["m2"][1].set(f"Sky {cs.get('sky_prob',0)*100:.0f}% | Sub {cs.get('sub_impact_prob',0)*100:.0f}% | 360° Az {doa.get('az_deg',0):+.0f}° El {doa.get('elev_deg',0):+.0f}°")
        self._m_cards["m3"][0].set(f"[{ws.get('state', 'IDLE')}] {ws.get('stems', 2)}-Stem (hop {ws.get('hop_samples', 512)})")
        self._m_cards["m3"][1].set(f"{ws.get('infer_ms',0):.2f}ms | RTF={ws.get('rtf',0):.2f} | PDC={ws.get('latency_ms',0):.0f}ms | fb={ws.get('fallbacks',0)}")
        dv = float(ps["ai_dialogue_dereverb"]) if "ai_dialogue_dereverb" in ps else 0.0
        m3_active = bool(ws.get("running")) and str(ps["ai_mode"]) in ("hybrid_2stem", "hybrid_4stem")
        if ws.get("dereverb_shed") and m3_active:
            m4_txt = "AUTO-SHED (CPU)"
        elif dv > 0.01 and m3_active:
            m4_txt = f"ACTIVE ({dv*100:.0f}%)"
        elif dv > 0.01 and not m3_active:
            m4_txt = f"STANDBY (Needs Hybrid)"
        else:
            m4_txt = "STANDBY (0%)"
        self._m_cards["m4"][0].set(m4_txt)
        self._m_cards["m4"][1].set("Per-bin late-reverb gate")
        m5_on = str(ps["ai_mode"]) != "off" and float(ps["ai_immersive_360"]) > 0.02
        m5_be = ("C99" if doa.get("native_c99") else "PY") + ("/BG" if doa.get("running") else "")
        imm_m = doa.get("imm_mode", "LOCK")
        dc_tag = " · VOC-LOCK" if doa.get("dry_center_locked") else ""
        self._m_cards["m5"][0].set(f"[{m5_be}/{imm_m}] Az {doa.get('az_deg',0):+.0f}° El {doa.get('elev_deg',0):+.0f}°{dc_tag}" if m5_on else "STANDBY (Off)")
        self._m_cards["m5"][1].set(f"Rear {doa.get('rear_prob',0)*100:.0f}% | Ht {doa.get('height_prob',0)*100:.0f}% | PHAT {doa.get('tau_phat_us',0):+.0f}us")
        cfx = self.engine.cinema_fx_stats() if hasattr(self.engine, "cinema_fx_stats") else {"lfe": {}, "fdn": {}}
        mc = self.engine.multicore_telemetry() if hasattr(self.engine, "multicore_telemetry") else {"c0_rt_pct": cpu_pct, "c1_stems_pct": 0.0, "c2_ai_pct": 0.0, "total_4core_pct": cpu_pct * 0.25}
        ai_on_d = (str(ps["ai_mode"]) != "off")
        lfe_a = float(ps["ai_lfe_subharm"]) if "ai_lfe_subharm" in ps else 0.0
        fdn_a = float(ps["ai_room_fdn"]) if "ai_room_fdn" in ps else 0.0
        lfe_s = cfx.get("lfe", {}); fdn_s = cfx.get("fdn", {})
        c99_d = "C99" if lfe_s.get("native_c99") else "PY"
        self._phase_d_cards["m6"][0].set(f"[{c99_d}] Drive {lfe_s.get('active_drive',0):.2f} | SubHarm {lfe_s.get('sub_harm_peak',0):.2f}" if (ai_on_d and lfe_a > 0.01) else "STANDBY (0%)")
        self._phase_d_cards["m6"][1].set("Phase-locked 28-65 Hz .1 octave (speech-safe)")
        self._phase_d_cards["m7"][0].set(f"[{fdn_s.get('scene','CINEMA')}] RT60 {fdn_s.get('rt60_s',0.55):.2f}s | Wet {fdn_s.get('wet_level',0)*100:.0f}%" if (ai_on_d and fdn_a > 0.01) else "STANDBY (0%)")
        self._phase_d_cards["m7"][1].set("8-ch Householder FDN (FL..TR YAMNet morph)")
        lpc_s = self.engine.live_pc_stats() if hasattr(self.engine, "live_pc_stats") else None
        lufs_s = f" | LUFS {lpc_s.get('auto_gain_db',0):+.1f}dB" if (lpc_s and lpc_s.get("auto_lufs")) else ""
        self._phase_d_cards["mc"][0].set(f"C0:{mc['c0_rt_pct']:.0f}% | C1:{mc['c1_stems_pct']:.0f}% | C2:{mc['c2_ai_pct']:.0f}%{lufs_s}")
        self._phase_d_cards["mc"][1].set(f"Est 4-Core: {mc['total_4core_pct']:.0f}% | M9:4-Band C99 + M10:{doa.get('imm_mode','LOCK')}")

        str_k = float(ps["ai_conductor_strength"]) if "ai_conductor_strength" in ps else 0.7
        sky_k = float(ps["ai_semantic_height"]) if "ai_semantic_height" in ps else 0.65
        sub_k = float(ps["ai_semantic_sub"]) if "ai_semantic_sub" in ps else 0.5
        self.mod_lbl.configure(text=f"Live Deltas: VocalLock {str_k*cs.get('vocal_lock_delta',0):+.2f} | Wrap {str_k*cs.get('wrap_delta',0):+.2f} | Height {str_k*sky_k*cs.get('height_delta',0):+.2f} | Hall ER {str_k*cs.get('room_er_delta',0):+.2f} | Sub Impact +{sub_k*cs.get('sub_boost_db',0):.2f} dB")
        viz = self.engine._ai_conductor.viz_snapshot()
        self._draw_spectrum(viz); self._draw_stem_meters(ws); self._draw_brain_curves(viz); self._draw_dome_map()

    def _draw_spectrum(self, viz):
        """v095 Low-GIL in-place canvas item pool (updates coords/fill instead of delete('all'))."""
        c = self.spec_canvas; w = max(c.winfo_width(), 240); h = max(c.winfo_height(), 120)
        lvls = viz["band_levels"]; zones = viz["band_zones"]; freqs = viz["band_centers_hz"]
        n = len(lvls); pad_b = 18; gh = h - pad_b - 6; bw = (w - 16) / float(max(1, n))
        pool = self._spec_pool
        if pool is None or pool["size"] != (w, h, n):
            c.delete("all")
            bars = []; last_cols = [""] * n; xs = []
            for i in range(n):
                x0 = 8 + i * bw + 1; x1 = 8 + (i + 1) * bw - 1
                xs.append((x0, x1))
                bars.append(c.create_rectangle(x0, h - pad_b - 2, x1, h - pad_b, fill="#00E676", outline=""))
                if i in (0, 6, 13, 21, 31):
                    fhz = float(freqs[i]); c.create_text((x0 + x1) * 0.5, h - 8, text=f"{fhz/1000:.1f}k" if fhz >= 1000 else f"{int(fhz)}", fill="#8A94A6", font=theme.font("SMALL"))
            pool = self._spec_pool = {"size": (w, h, n), "bars": bars, "cols": last_cols, "xs": xs}
        bars = pool["bars"]; cols = pool["cols"]; xs = pool["xs"]
        y_bot = h - pad_b
        for i in range(n):
            bh = max(2, int(float(lvls[i]) * gh))
            x0, x1 = xs[i]
            c.coords(bars[i], x0, y_bot - bh, x1, y_bot)
            col = ZONE_COLORS.get(zones[i], "#00E676")
            if cols[i] != col:
                cols[i] = col; c.itemconfigure(bars[i], fill=col)

    def _draw_stem_meters(self, ws):
        """v095 Low-GIL in-place 4-stem bar pool (zero object churn)."""
        c = self.stems_canvas; w = max(c.winfo_width(), 240); h = max(c.winfo_height(), 56); rh = (h - 8) / 4.0
        bx0 = 66; bx1 = w - 48; bw_max = max(1, bx1 - bx0)
        meta = (("VOCALS", ZONE_COLORS["vocal"]), ("MUSIC", ZONE_COLORS["ring"]), ("DRUMS", ZONE_COLORS["drum"]), ("BASS", ZONE_COLORS["sub"]))
        pool = self._stem_pool
        if pool is None or pool["size"] != (w, h):
            c.delete("all")
            bars = []; lbls = []; ys = []
            for i, (nm, col) in enumerate(meta):
                y0 = 4 + i * rh + 2; y1 = 4 + (i + 1) * rh - 2
                ys.append((y0, y1))
                c.create_text(8, (y0 + y1) * 0.5, text=nm, fill="#CBD5E0", anchor="w", font=theme.font("SMALL"))
                c.create_rectangle(bx0, y0, bx1, y1, fill="#1A202C", outline="#2D3748")
                bars.append(c.create_rectangle(bx0, y0, bx0, y1, fill=col, outline=""))
                lbls.append(c.create_text(w - 6, (y0 + y1) * 0.5, text="0.00", fill="#A0AEC0", anchor="e", font=theme.font("SMALL")))
            pool = self._stem_pool = {"size": (w, h), "bars": bars, "lbls": lbls, "ys": ys, "txts": ["0.00"] * 4}
        pks = (float(ws.get("vocal_peak", 0.0)), float(ws.get("music_peak", 0.0)), float(ws.get("drum_peak", 0.0)), float(ws.get("bass_peak", 0.0)))
        for i, pk in enumerate(pks):
            y0, y1 = pool["ys"][i]
            fw = int(max(0.0, min(1.0, pk)) * bw_max)
            c.coords(pool["bars"][i], bx0, y0, bx0 + fw, y1)
            txt = f"{pk:.2f}"
            if pool["txts"][i] != txt:
                pool["txts"][i] = txt; c.itemconfigure(pool["lbls"][i], text=txt)

    def _draw_brain_curves(self, viz):
        """v095 Low-GIL in-place curve pool (updates 4 polylines via coords())."""
        c = self.brain_canvas; w = max(c.winfo_width(), 180); h = max(c.winfo_height(), 120); hist = viz["history"]
        pool = self._brain_pool
        if pool is None or pool["size"] != (w, h):
            c.delete("all")
            for frac in (0.25, 0.5, 0.75):
                yy = int(h - 14 - frac * (h - 24)); c.create_line(6, yy, w - 6, yy, fill="#1E2633", dash=(2, 4))
            c.create_text(8, 10, text="Speech(C) Sky(P) Sub(O) Ring(G)", fill="#8A94A6", anchor="w", font=theme.font("SMALL"))
            wait_id = c.create_text(w * 0.5, h * 0.5, text="Waiting for live audio...", fill="#4A5568", font=theme.font("SMALL"))
            lines = [c.create_line(0, 0, 0, 0, fill=col, width=2, state="hidden") for col in (ZONE_COLORS["vocal"], ZONE_COLORS["sky"], ZONE_COLORS["sub"], ZONE_COLORS["ring"])]
            pool = self._brain_pool = {"size": (w, h), "wait": wait_id, "lines": lines}
        if len(hist) < 2:
            c.itemconfigure(pool["wait"], state="normal")
            for lid in pool["lines"]: c.itemconfigure(lid, state="hidden")
            return
        c.itemconfigure(pool["wait"], state="hidden")
        dx = (w - 14) / float(max(1, len(hist) - 1))
        span_h = h - 30; base_y = h - 12
        for idx, lid in enumerate(pool["lines"]):
            pts = []
            for k, row in enumerate(hist):
                pts.extend((7 + k * dx, base_y - max(0.0, min(1.0, float(row[idx]))) * span_h))
            if len(pts) >= 4:
                c.coords(lid, *pts); c.itemconfigure(lid, state="normal")

    def _draw_dome_map(self):
        """v095 Low-GIL pooled 6.1.2 Dome Radar (reuses speaker nodes, updates moving objects in-place)."""
        c = self.dome_canvas; w = max(c.winfo_width(), 140); h = max(c.winfo_height(), 136)
        cx, cy = w * 0.5, h * 0.52; rad = min(w, h) * 0.36
        spks = (("FL",-30,1.0,"#00E5FF"),("FR",30,1.0,"#00E5FF"),("SL",-90,1.0,"#00E676"),("SR",90,1.0,"#00E676"),("RL",-150,1.0,"#38B2AC"),("RR",150,1.0,"#38B2AC"),("TL",-90,0.52,"#C77DFF"),("TR",90,0.52,"#C77DFF"),("SUB",0,0.85,"#FF7B00"))
        pool = self._dome_pool
        if pool is None or pool["size"] != (w, h):
            c.delete("all")
            c.create_oval(cx - rad, cy - rad, cx + rad, cy + rad, outline="#2D3748", width=1)
            c.create_text(cx, 10, text="6.1.2 DOME ENERGY", fill="#8A94A6", font=theme.font("SMALL"))
            ovals = []; txts = []; coords = []
            for nm, az, rf, col in spks:
                ar = math.radians(az); x = cx + rad * rf * math.sin(ar); y = cy - rad * rf * math.cos(ar)
                coords.append((x, y, col))
                ovals.append(c.create_oval(x - 7, y - 7, x + 7, y + 7, fill="#1A202C", outline=col, width=2))
                txts.append(c.create_text(x, y, text=nm, fill="#E2E8F0", font=theme.font("SMALL")))
            trail_id = c.create_line(0, 0, 0, 0, fill="#FFD60A", width=1, dash=(2, 2), state="hidden")
            o2_id = c.create_oval(0, 0, 0, 0, fill="#38B2AC", outline="#FFFFFF", width=1, state="hidden")
            o3_id = c.create_oval(0, 0, 0, 0, fill="#FF66CC", outline="#FFFFFF", width=1, state="hidden")
            o1_id = c.create_oval(0, 0, 0, 0, fill="#FFD60A", outline="#FFFFFF", width=2, state="hidden")
            lbl_id = c.create_text(cx, h - 9, text="", fill="#FFD60A", font=theme.font("SMALL"), state="hidden")
            pool = self._dome_pool = {
                "size": (w, h), "ovals": ovals, "txts": txts, "coords": coords,
                "trail": trail_id, "o1": o1_id, "o2": o2_id, "o3": o3_id, "lbl": lbl_id,
            }
        pks = self.engine.dome_peaks_8ch() if hasattr(self.engine, "dome_peaks_8ch") else [0.0] * 8
        sub_pk = float(getattr(self.engine, "sub_peak", 0.0))
        pk_all = (float(pks[0]), float(pks[1]), float(pks[2]), float(pks[3]), float(pks[4]), float(pks[5]), float(pks[6]), float(pks[7]), sub_pk)
        for i, pk in enumerate(pk_all):
            x, y, col = pool["coords"][i]
            r_dot = 7 + int(min(1.0, pk) * 9)
            c.coords(pool["ovals"][i], x - r_dot, y - r_dot, x + r_dot, y + r_dot)
            c.itemconfigure(pool["ovals"][i], fill=col if pk > 0.02 else "#1A202C")
            c.itemconfigure(pool["txts"][i], fill="#000000" if pk > 0.15 else "#E2E8F0")

        doa = self.engine.spatial_doa_stats() if hasattr(self.engine, "spatial_doa_stats") else None
        ps = self._params()
        if doa and str(ps["ai_mode"]) != "off" and float(ps["ai_immersive_360"]) > 0.02 and float(doa.get("obj_conf", 0.0)) > 0.08:
            trail = doa.get("trail") or []
            if len(trail) >= 2:
                pts = []
                for t_az, t_el, _tc in trail[-12:]:
                    trf = max(0.30, 0.92 - 0.50 * (max(0.0, float(t_el)) / 45.0))
                    tar = math.radians(float(t_az))
                    pts.extend((cx + rad * trf * math.sin(tar), cy - rad * trf * math.cos(tar)))
                if len(pts) >= 4:
                    c.coords(pool["trail"], *pts); c.itemconfigure(pool["trail"], state="normal")
                else:
                    c.itemconfigure(pool["trail"], state="hidden")
            else:
                c.itemconfigure(pool["trail"], state="hidden")
            o_az = float(doa.get("az_deg", 0.0)); o_el = float(doa.get("elev_deg", 0.0))
            orf = max(0.28, 0.92 - 0.50 * (max(0.0, o_el) / 45.0))
            oar = math.radians(o_az)
            ox = cx + rad * orf * math.sin(oar); oy = cy - rad * orf * math.cos(oar)
            if float(doa.get("obj2_conf", 0.0)) > 0.14:
                o2_az = float(doa.get("az2_deg", 180.0)); o2_el = float(doa.get("elev2_deg", 20.0))
                o2rf = max(0.26, 0.90 - 0.50 * (max(0.0, o2_el) / 45.0))
                o2ar = math.radians(o2_az)
                o2x = cx + rad * o2rf * math.sin(o2ar); o2y = cy - rad * o2rf * math.cos(o2ar)
                c.coords(pool["o2"], o2x - 5, o2y - 5, o2x + 5, o2y + 5)
                c.itemconfigure(pool["o2"], fill="#E0AAFF" if o2_el >= 22.0 else "#38B2AC", state="normal")
            else:
                c.itemconfigure(pool["o2"], state="hidden")
            if float(doa.get("obj3_conf", 0.0)) > 0.14:
                o3_az = float(doa.get("az3_deg", 0.0)); o3_el = float(doa.get("elev3_deg", 40.0))
                o3rf = max(0.20, 0.72 - 0.45 * (max(0.0, o3_el) / 45.0))
                o3ar = math.radians(o3_az)
                o3x = cx + rad * o3rf * math.sin(o3ar); o3y = cy - rad * o3rf * math.cos(o3ar)
                c.coords(pool["o3"], o3x - 5, o3y - 5, o3x + 5, o3y + 5)
                c.itemconfigure(pool["o3"], state="normal")
            else:
                c.itemconfigure(pool["o3"], state="hidden")
            c.coords(pool["o1"], ox - 6, oy - 6, ox + 6, oy + 6); c.itemconfigure(pool["o1"], state="normal")
            c.itemconfigure(pool["lbl"], text=f"360° OBJ: {o_az:+.0f}°/El{o_el:+.0f}° R{doa.get('rear_prob',0)*100:.0f}% H{doa.get('height_prob',0)*100:.0f}%", state="normal")
        else:
            for k in ("trail", "o1", "o2", "o3", "lbl"):
                c.itemconfigure(pool[k], state="hidden")

    def on_show(self): self.sync_ai(); self._sync_viz_flag(); self._last_tick_perf = 0.0; self.redraw_all()
    def on_hide(self):
        c = getattr(self.engine, "_ai_conductor", None)
        if c is not None: c.viz_enabled = False
    def on_tick(self):
        now = time.perf_counter()
        if (now - self._last_tick_perf) < self._tick_min_dt:
            return
        self._last_tick_perf = now
        self.redraw_all()
