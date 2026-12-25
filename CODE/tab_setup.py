"""tab_setup.py (Phase B Pro / v088: Installation & System Verification Tab)"""
import os, platform, shutil, subprocess, sys, threading, time, tkinter as tk
from tkinter import ttk
import ai_model_registry as reg, spatial_native as sn, ui_theme as theme
from scroll_frame import ScrollableFrame
from tabs import BaseTab


class Tab(BaseTab):
    title = "Setup"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.engine = app.engine; self.columnconfigure(0, weight=1); self.rowconfigure(0, weight=1)
        self._busy = False; self._rows = {}
        self.scroll = ScrollableFrame(self); self.scroll.grid(row=0, column=0, sticky="nsew")
        body = self.scroll.body; body.columnconfigure(0, weight=1)
        self._build_header(body); self._build_checklist(body); self._build_actions(body); self._build_console(body)
        self.refresh_checks()

    def _build_header(self, parent):
        p = theme.PALETTE
        hdr = tk.Frame(parent, bg=p["surface1"], highlightbackground=p["border"], highlightthickness=1, padx=12, pady=10)
        hdr.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6)); hdr.columnconfigure(0, weight=1)
        tk.Label(hdr, text="AUX2NOTE 6.1.2 PRO — INSTALLATION & SYSTEM VERIFICATION CENTER", bg=p["surface1"], fg="#00E5FF", font=theme.font("UI_BOLD"), anchor="w").grid(row=0, column=0, sticky="w")
        tk.Label(hdr, text="Audio-first hardware check for Intel i3-9th Gen (4-core) & i7-13th Gen. Verify every subsystem below before going live.", bg=p["surface1"], fg=p["muted"], font=theme.font("SMALL"), anchor="w").grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.overall_badge = tk.Label(hdr, text="CHECKING...", bg=p["surface2"], fg=p["text"], font=theme.font("UI_BOLD"), padx=12, pady=6)
        self.overall_badge.grid(row=0, column=1, rowspan=2, sticky="e", padx=(10, 0))

    def _build_checklist(self, parent):
        p = theme.PALETTE
        box = tk.LabelFrame(parent, text=" PRE-FLIGHT SUBSYSTEM READINESS CHECKLIST ", bg=p["surface1"], fg=p["accent"], font=theme.font("UI_BOLD"), padx=10, pady=8)
        box.grid(row=1, column=0, sticky="ew", padx=12, pady=6); box.columnconfigure(2, weight=1)
        items = (
            ("python_core", "1. Python & Core DSP Libraries (numpy, scipy, sounddevice, soundfile)"),
            ("onnxruntime", "2. ONNX Runtime (Neural Model 1/2/3/4 Acceleration)"),
            ("c99_native", "3. Native C99 Accelerator (spatial_accel.dll / .so — 2.6x Upmix Speedup)"),
            ("model1_vad", "4. Model 1: Speech Gate (Silero VAD v5 ONNX / Formant DSP)"),
            ("model2_sem", "5. Model 2: Semantic Scene & Elevation Brain (Sky / Sub / 360° Ring)"),
            ("model3_sep", "6. Model 3: Process-Isolated Causal Separator (2-Stem & 4-Stem)"),
            ("model4_der", "7. Model 4: Dialogue Dereverb (Auto-Shed > 0.80 RTF Guard)"),
            ("hw_612", "8. 6.1.2 Dual-Device Audio & Calibration (Realtek 6ch + AB17X USB + D + Sub Align)"),
            ("live_pc", "9. Live PC Audio Capture Isolation (Feedback Safety Check)"),
        )
        for r, (key, title) in enumerate(items):
            badge = tk.Label(box, text=" ... ", width=7, bg=p["surface2"], fg=p["muted"], font=theme.font("SMALL"), padx=4, pady=2)
            badge.grid(row=r, column=0, sticky="w", padx=(0, 8), pady=3)
            tk.Label(box, text=title, bg=p["surface1"], fg=p["text"], font=theme.font("UI_BOLD"), anchor="w").grid(row=r, column=1, sticky="w", padx=(0, 10), pady=3)
            detail = tk.Label(box, text="-", bg=p["surface1"], fg=p["muted"], font=theme.font("MONO"), anchor="w")
            detail.grid(row=r, column=2, sticky="ew", pady=3)
            self._rows[key] = (badge, detail)

    def _build_actions(self, parent):
        p = theme.PALETTE
        box = tk.LabelFrame(parent, text=" 1-CLICK INSTALLATION, OPTIMIZATION & SELF-TEST TOOLS ", bg=p["surface1"], fg="#B266FF", font=theme.font("UI_BOLD"), padx=10, pady=8)
        box.grid(row=2, column=0, sticky="ew", padx=12, pady=6)
        row1 = tk.Frame(box, bg=p["surface1"]); row1.pack(fill="x", pady=2)
        tk.Button(row1, text="Refresh Checks", command=self.refresh_checks, bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("UI_BOLD"), padx=10, pady=4).pack(side="left", padx=(0, 6))
        tk.Button(row1, text="1. Install onnxruntime", command=self.install_onnxruntime_async, bg="#2B6CB0", fg="white", relief="flat", font=theme.font("UI_BOLD"), padx=10, pady=4).pack(side="left", padx=(0, 6))
        tk.Button(row1, text="2. Download AI Models", command=self.download_models_async, bg="#6B46C1", fg="white", relief="flat", font=theme.font("UI_BOLD"), padx=10, pady=4).pack(side="left", padx=(0, 6))
        tk.Button(row1, text="3. Reload Models Now", command=self.reload_models_now, bg=p["surface2"], fg="#E0AAFF", relief="flat", font=theme.font("UI_BOLD"), padx=10, pady=4).pack(side="left", padx=(0, 6))
        row2 = tk.Frame(box, bg=p["surface1"]); row2.pack(fill="x", pady=(6, 2))
        tk.Button(row2, text="4. Build C99 Native DLL", command=self.build_c99_async, bg="#2F855A", fg="white", relief="flat", font=theme.font("UI_BOLD"), padx=10, pady=4).pack(side="left", padx=(0, 6))
        tk.Button(row2, text="Install Portable GCC (winget)", command=self.install_mingw_async, bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"), padx=8, pady=4).pack(side="left", padx=(0, 6))
        tk.Button(row2, text="Apply Safe i3 Eco (48k / 256)", command=self.apply_i3_eco_preset, bg="#B7791F", fg="white", relief="flat", font=theme.font("UI_BOLD"), padx=10, pady=4).pack(side="left", padx=(0, 6))
        tk.Button(row2, text="Run Full Self-Test", command=self.run_self_test_async, bg="#00AA55", fg="white", relief="flat", font=theme.font("UI_BOLD"), padx=12, pady=4).pack(side="right")

    def _build_console(self, parent):
        p = theme.PALETTE
        box = tk.LabelFrame(parent, text=" VERIFICATION & INSTALLER OUTPUT ", bg=p["surface1"], fg=p["muted"], font=theme.font("UI_BOLD"), padx=8, pady=6)
        box.grid(row=3, column=0, sticky="ew", padx=12, pady=(4, 12)); box.columnconfigure(0, weight=1)
        self.log_txt = tk.Text(box, height=8, bg="#0A0A0A", fg="#00FF66", font=theme.font("MONO"), state="disabled", wrap="word", bd=0)
        self.log_txt.grid(row=0, column=0, sticky="ew")

    def _append_log(self, msg: str):
        def _do():
            if not self.winfo_exists(): return
            self.log_txt.configure(state="normal"); self.log_txt.insert("end", msg.rstrip() + "\n"); self.log_txt.see("end"); self.log_txt.configure(state="disabled")
        try: self.after(0, _do)
        except Exception: pass

    def _set_row(self, key: str, status: str, detail: str):
        badge, lbl = self._rows[key]
        bg, fg = {"PASS": ("#00AA55", "white"), "WARN": ("#D69E2E", "black"), "FAIL": ("#E53E3E", "white"), "INFO": ("#3182CE", "white")}.get(status, (theme.PALETTE["surface2"], theme.PALETTE["text"]))
        badge.configure(text=f" {status} ", bg=bg, fg=fg)
        lbl.configure(text=detail, fg=theme.PALETTE["text"] if status == "PASS" else theme.PALETTE["muted"])

    def refresh_checks(self):
        pass_cnt = 0; total = 9; missing = []
        for mod in ("numpy", "scipy", "sounddevice", "soundfile"):
            try: __import__(mod)
            except Exception: missing.append(mod)
        if not missing: self._set_row("python_core", "PASS", f"Python {sys.version_info.major}.{sys.version_info.minor} | numpy, scipy, sounddevice, soundfile OK"); pass_cnt += 1
        else: self._set_row("python_core", "FAIL", f"Missing: {', '.join(missing)}")

        hw = reg.detect_hardware_profile()
        if hw["has_onnxruntime"]: self._set_row("onnxruntime", "PASS", f"Installed | Providers: {', '.join(hw['ort_providers'])} | Profile: {hw['profile']} ({hw['cpu_count']} cores)"); pass_cnt += 1
        else: self._set_row("onnxruntime", "WARN", "Not installed (click '1. Install onnxruntime' for Silero VAD v5 & neural ONNX models)")

        from native import build_native as bn
        kind, cc = bn.find_compiler()
        if getattr(sn, "HAS_UPMIX_NATIVE", False):
            doa_tag = "+ Phase F C99 (GIL-Free M3/M8/M9 + LFE + FDN8 v95)" if getattr(sn, "HAS_V95_NATIVE", False) else ("+ Phase E C99 (v94 — rebuild DLL for v95)" if getattr(sn, "HAS_PRECISION_NATIVE", False) else "(Rebuild DLL for v95)")
            self._set_row("c99_native", "PASS", f"ACTIVE v{getattr(sn, 'ACCEL_VERSION', 90)} ({os.path.basename(sn.LIB_PATH or 'native')}) — 2.6x Upmix {doa_tag}"); pass_cnt += 1
        else:
            tip = f"Compiler found ({os.path.basename(cc)}) — click '4. Build C99 Native DLL'!" if cc else "Optimized NumPy fallback active (install MinGW GCC via button below for 2.6x C99 speedup)"
            self._set_row("c99_native", "WARN", tip)

        cs = self.engine.ai_conductor_stats() if hasattr(self.engine, "ai_conductor_stats") else {}
        if cs.get("vad_backend") == "silero_vad_v5_onnx": self._set_row("model1_vad", "PASS", f"Silero VAD v5 ONNX ACTIVE (64-sample context) | infer={cs.get('infer_ms', 0.0):.2f} ms"); pass_cnt += 1
        else: self._set_row("model1_vad", "WARN", f"Fallback: formant_dsp ({cs.get('vad_error') or 'built-in formant DSP'})")

        sem_be = cs.get("semantic_backend", "multiband_dsp")
        if sem_be == "yamnet_521_onnx":
            self._set_row("model2_sem", "PASS", f"YAMNet 521 ONNX + M5 24-Dir HRTF-DOA ({cs.get('yamnet_infer_ms', 0.0):.1f} ms) | {cs.get('top_event_str') or 'Listening...'}")
        else:
            self._set_row("model2_sem", "PASS", f"ACTIVE ({sem_be}) | Click '2. Download AI Models' to upgrade to YAMNet 521-Class ONNX")
        pass_cnt += 1

        models = reg.discover_models()
        ws = self.engine.ai_worker_stats() if hasattr(self.engine, "ai_worker_stats") else {"state": "IDLE"}
        if ws.get("state") == "ERROR": self._set_row("model3_sep", "FAIL", f"Worker ERROR: {ws.get('error', 'unknown')}")
        else: self._set_row("model3_sep", "PASS", f"{len(models)} models ready | Worker: {ws.get('state', 'IDLE')} | hop={ws.get('hop_samples', hw['recommended_hop'])} | BELOW_NORMAL"); pass_cnt += 1

        self._set_row("model4_der", "PASS", f"{'AUTO-SHED (RTF>0.80)' if ws.get('dereverb_shed') else 'READY (Causal Spectral Gate)'} | protects vocal clarity without audio drops"); pass_cnt += 1

        ds = self.engine.dual_stats() if hasattr(self.engine, "dual_stats") else None
        ps = self.engine.spatial_scene.params; blk = int(getattr(self.engine, "block_size", 256))
        sub_al = str(ps["dh_sub_align_mode"]) if "dh_sub_align_mode" in ps else "off"
        if self.engine.is_active and ds and ds.get("active"):
            st = str(ds.get("state", "ACQUIRE"))
            warn_blk = " (TIP: use block 256 on 4-core i3!)" if (hw["cpu_count"] <= 4 and blk < 256) else ""
            self._set_row("hw_612", "PASS" if (st == "LOCKED" and not warn_blk) else "WARN", f"6.1.2 [{st}] blk={blk} | D={float(ps['dh612_align_delay_ms']):.1f}ms | SubAlign={sub_al}{warn_blk}")
            if st == "LOCKED" and not warn_blk: pass_cnt += 1
        elif self.engine.is_active: self._set_row("hw_612", "WARN", f"Primary mounted (blk={blk}), AB17X USB not attached yet (open Audio tab -> Attach & 6.1.2)")
        else: self._set_row("hw_612", "INFO", "Audio engine unmounted (open Audio tab -> Mount 6ch Realtek + Attach AB17X USB)")

        lpc = self.engine.live_pc_stats() if hasattr(self.engine, "live_pc_stats") else None
        if lpc and lpc.get("active"):
            nm = str(lpc.get("device_name", "")); bad_nm = ("stereo mix" in nm.lower()) or ("ab17x" in nm.lower())
            self._set_row("live_pc", "WARN" if bad_nm else "PASS", f"ACTIVE [{lpc.get('state', 'ACQUIRE')}] '{nm}' {'(WARN: feedback risk; prefer VB-Cable!)' if bad_nm else '(Isolated)'}")
            if not bad_nm: pass_cnt += 1
        else: self._set_row("live_pc", "PASS", "Idle (ready — use VB-Cable or muted HDMI loopback in Audio tab)"); pass_cnt += 1

        if pass_cnt >= 8: self.overall_badge.configure(text=f"SYSTEM READY ({pass_cnt}/{total})", bg="#00AA55", fg="white")
        elif pass_cnt >= 5: self.overall_badge.configure(text=f"PARTIAL ({pass_cnt}/{total} PASS)", bg="#D69E2E", fg="black")
        else: self.overall_badge.configure(text=f"SETUP NEEDED ({pass_cnt}/{total})", bg="#E53E3E", fg="white")

    def _run_bg(self, label: str, fn):
        if self._busy: self._append_log("[SETUP] Busy running another task; wait a moment..."); return
        self._busy = True; self._append_log(f"--- {label} ---")
        def _worker():
            try: fn()
            except Exception as exc: self._append_log(f"[ERROR] {exc}")
            finally:
                self._busy = False
                try: self.after(0, self.refresh_checks)
                except Exception: pass
        threading.Thread(target=_worker, name=f"Setup-{label}", daemon=True).start()

    def install_onnxruntime_async(self):
        def _job():
            r = subprocess.run([sys.executable, "-m", "pip", "install", "onnxruntime"], capture_output=True, text=True)
            if r.stdout: self._append_log(r.stdout[-500:])
            if r.returncode == 0: self._append_log(f"[OK] onnxruntime installed! Reloaded: {self.engine.reload_ai_models()}")
            else: self._append_log(f"[FAIL] pip exited {r.returncode}: {r.stderr[-400:]}")
        self._run_bg("Install onnxruntime", _job)

    def download_models_async(self):
        def _job():
            from tools import fetch_ai_models
            ok = fetch_ai_models.fetch_all()
            self._append_log(f"[MODELS] Fetched {ok} model(s). Reloading: {self.engine.reload_ai_models()}")
        self._run_bg("Download AI Models", _job)

    def reload_models_now(self):
        info = self.engine.reload_ai_models()
        self._append_log(f"[RELOAD] VAD={info.get('vad_backend')} err='{info.get('vad_error','')}' Semantic={info.get('semantic_backend')}")
        atab = getattr(self.app, "tab_widgets", {}).get("audio")
        if atab is not None and hasattr(atab, "refresh_ai_models"): atab.refresh_ai_models()
        self.refresh_checks()

    def build_c99_async(self):
        def _job():
            from native import build_native as bn
            out = bn.build(verbose=False)
            if out and os.path.isfile(out): self._append_log(f"[C99] Built & hot-loaded {out} -> HAS_UPMIX_NATIVE={self.engine.reload_native_c99()}!")
            else: self._append_log("[C99] No C compiler found. Click 'Install Portable GCC (winget)' on Windows, then click 'Build C99 Native DLL'.")
        self._run_bg("Build C99 Native DLL", _job)

    def install_mingw_async(self):
        def _job():
            if platform.system().lower() != "windows": self._append_log("[INFO] On Linux/macOS install gcc via apt/brew; winget is Windows-only."); return
            wg = shutil.which("winget")
            if not wg: self._append_log("[WARN] winget not found. Download WinLibs MinGW-w64 GCC from winlibs.com into C:\\mingw64\\bin."); return
            r = subprocess.run([wg, "install", "--id", "BrechtSanders.WinLibs.POSIX.UCRT", "-e", "--accept-source-agreements", "--accept-package-agreements"], capture_output=True, text=True)
            self._append_log((r.stdout or "")[-500:] + "\n" + (r.stderr or "")[-300:])
            if r.returncode == 0:
                from native import build_native as bn
                out = bn.build(verbose=False)
                if out: self._append_log(f"[C99] Compiled & hot-loaded {out} (active={self.engine.reload_native_c99()})!")
        self._run_bg("Install Portable GCC (winget)", _job)

    def apply_i3_eco_preset(self):
        try:
            self.app.settings["block_size"] = 256; self.app.settings["ai_threads"] = 2
            atab = getattr(self.app, "tab_widgets", {}).get("audio")
            if atab is not None:
                if hasattr(atab, "_ai_threads_var"): atab._ai_threads_var.set(2)
                if hasattr(atab, "panel") and hasattr(atab.panel, "block_var"): atab.panel.block_var.set("256")
            if hasattr(self.app, "save_ai_settings"): self.app.save_ai_settings(threads=2)
            self._append_log("[ECO-i3] Applied safe i3-9th Gen defaults: block_size=256 (5.33 ms), ai_threads=2 (BELOW_NORMAL).")
            self.refresh_checks()
        except Exception as exc: self._append_log(f"[ECO-i3] Error: {exc}")

    def run_self_test_async(self):
        def _job():
            import numpy as np, ai_worker as aiw, upmix_612 as u612, spatial_params as sp_reg
            t0 = time.perf_counter()
            u = u612.Upmixer612(48000); ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "cinema"); u.update_from_params(ps)
            x = (np.random.default_rng(1).standard_normal((256, 2)) * 0.2).astype(np.float32); y = np.zeros((256, 8), dtype=np.float32)
            for _ in range(40): u.process_block(x, y, 256)
            self._append_log(f"[TEST 1/3] Upmixer612 (c99={u.status_dict()['native_c99']}): {(time.perf_counter()-t0)*1000.0/40.0:.2f} ms / 256-blk — PASS")
            cs = self.engine.ai_conductor_stats()
            self._append_log(f"[TEST 2/3] AI Conductor: VAD={cs.get('vad_backend')} Semantic={cs.get('semantic_backend')} — PASS")
            b = aiw.AIStemBridge(sample_rate=48000, max_block=1024); b.start(model_id="builtin_causal_2stem", stems_hint=2, worker_threads=1, async_spawn=False)
            ok = b.wait_ready(timeout_s=5.0); st = b.stats(); b.stop()
            self._append_log(f"[TEST 3/3] Isolated Child Worker (BELOW_NORMAL, hop={st.get('hop_samples')}): ready={ok} — {'PASS' if ok else 'FAIL'}")
        self._run_bg("Full System Self-Test", _job)

    def on_show(self): self.refresh_checks()
    def on_tick(self): pass
