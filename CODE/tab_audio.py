"""Audio tab (Live Looper Pro v2.0, Phase 9 + PLAN_612 Secondary USB Interface & Tests).

Loaded by `tabs.load_tab("audio", ...)` via `class Tab(BaseTab)`.

Layout (top to bottom inside a vertical `ScrollableFrame`):
  0. `AudioSettingsPanel` (Primary Realtek 6ch devices, sample rate, block size, mount, calibration)
  1. **6.1.2 SECONDARY USB INTERFACE & SPEAKER TESTS** (USB dongle 2ch dropdown, Scan/Attach/Detach/
     Reconnect, Aligned vs Live mode, Ear Delay D ms, SYNC light, live drift telemetry, 1-by-1 tests)
  2. `INPUT / OUTPUT OPTIONS` (Input loopback, Output loopback, Clean input)
  3. `STATUS & LOAD` (live telemetry readout, big input/output meters, callback load graph)
"""

import math
import threading
import tkinter as tk
from tkinter import ttk

import numpy as np

from scroll_frame import ScrollableFrame
from tabs import BaseTab
import ui_theme as theme


NOT_MOUNTED_TEXT = "not mounted"

INDIVIDUAL_TEST_BUTTONS = (
    ("FL (Pink L)", "FL", "realtek", 0, 440.0),
    ("FR (Pink R)", "FR", "realtek", 1, 505.0),
    ("SL (Green L)", "SL", "realtek", 2, 570.0),
    ("SR (Green R)", "SR", "realtek", 3, 635.0),
    ("RL (Blue L)", "RL", "realtek", 4, 700.0),
    ("RR (Blue R)", "RR", "realtek", 5, 765.0),
    ("SUB (Altec .1)", "SUB", "usb_sub", 0, 60.0),
    ("TL (Height L)", "TL", "usb_height", 0, 880.0),
    ("TR (Height R)", "TR", "usb_height", 1, 1060.0),
)


class Tab(BaseTab):
    """Audio devices, 6.1.2 secondary USB interface, monitoring options, and load/status."""

    title = "Audio"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        self.scroll = ScrollableFrame(self, vertical=True, horizontal=False)
        self.scroll.grid(row=0, column=0, sticky="nsew")
        body = self.scroll.body
        body.columnconfigure(0, weight=1)

        # Row 0: Primary Audio Devices & Calibration
        self.panel = app.create_audio_panel(body)
        self.panel.grid(row=0, column=0, padx=12, pady=(8, 4), sticky="ew")

        # Row 1: 6.1.2 Secondary USB Interface, Drift Sync & Individual Speaker Tests
        self.usb_box = self._build_usb_612_section(body)
        self.usb_box.grid(row=1, column=0, padx=12, pady=4, sticky="ew")

        # Row 2: Input / Output Options
        self.option_checks = {}
        self.options = self._build_options(body)
        self.options.grid(row=2, column=0, padx=12, pady=4, sticky="ew")

        # Row 3: Live Status & Callback Load Graph
        self.stat_vars = {}
        self.status_box = self._build_status_and_load(body)
        self.status_box.grid(row=3, column=0, padx=12, pady=(4, 12), sticky="ew")

        self.sections = {
            "devices": self.panel.devices_frame,
            "calibration": self.panel.calib_frame,
            "monitoring": self.options,
            "status": self.status_box,
        }

        self.refresh_usb_devices()
        self._sync_latency_controls_from_engine()
        self._update_drift_ui()

    # ------------------------------------------------------------------ #
    # Section 1: 6.1.2 Secondary USB Interface & Speaker Tests
    # ------------------------------------------------------------------ #
    def _build_usb_612_section(self, parent):
        p = theme.PALETTE
        box = tk.LabelFrame(
            parent,
            text=" 6.1.2 SECONDARY USB INTERFACE (TL/TR + SUB) & 1-BY-1 TESTS ",
            bg=p["surface1"],
            fg=p["accent"],
            font=theme.font("UI_BOLD"),
            padx=10,
            pady=8,
        )
        box.columnconfigure(1, weight=1)

        self._usb_ids = [None]
        self._usb_labels = ["None (6.0 only)"]
        self._usb_var = tk.StringVar(value=self._usb_labels[0])
        self._test_busy = False

        # Row 0: USB Dongle dropdown + action buttons
        tk.Label(
            box, text="2nd USB Interface (2ch):", bg=p["surface1"], fg=p["text"],
            font=theme.font("UI_BOLD"),
        ).grid(row=0, column=0, sticky="w", padx=(0, 8), pady=2)

        self._usb_combo = ttk.Combobox(
            box, textvariable=self._usb_var, values=self._usb_labels,
            state="readonly", width=46,
        )
        self._usb_combo.grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=2)

        btn_row = tk.Frame(box, bg=p["surface1"])
        btn_row.grid(row=0, column=2, sticky="e", pady=2)
        tk.Button(
            btn_row, text="Scan USB", command=self.refresh_usb_devices,
            bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"),
            padx=8, pady=3,
        ).pack(side="left", padx=(0, 4))
        tk.Button(
            btn_row, text="Attach & 6.1.2", command=self.attach_usb_612,
            bg="#00AA55", fg="white", relief="flat", font=theme.font("UI_BOLD"),
            padx=10, pady=2,
        ).pack(side="left", padx=(0, 4))
        tk.Button(
            btn_row, text="Detach", command=self.detach_usb_612,
            bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"),
            padx=8, pady=3,
        ).pack(side="left", padx=(0, 4))
        tk.Button(
            btn_row, text="Reconnect", command=self.reconnect_usb_612,
            bg=p["surface2"], fg=p["accent"], relief="flat", font=theme.font("SMALL"),
            padx=8, pady=3,
        ).pack(side="left")

        # Row 1: Latency mode, Ear Delay D (ms), and SYNC status light
        mode_row = tk.Frame(box, bg=p["surface1"])
        mode_row.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(6, 2))
        tk.Label(
            mode_row, text="6.1.2 Latency Mode:", bg=p["surface1"], fg=p["muted"],
            font=theme.font("SMALL"),
        ).pack(side="left", padx=(0, 6))
        self._lat_mode_var = tk.StringVar(value="aligned")
        for mv, ml in (("aligned", "Aligned (ears +D)"), ("live", "Live (D=0 low-lat)")):
            tk.Radiobutton(
                mode_row, text=ml, value=mv, variable=self._lat_mode_var,
                command=self._on_latency_mode_change,
                bg=p["surface1"], fg=p["text"], selectcolor=p["surface2"],
                activebackground=p["surface1"], activeforeground=p["text"],
                font=theme.font("SMALL"),
            ).pack(side="left", padx=(0, 8))

        tk.Label(
            mode_row, text="Ear Delay D (ms):", bg=p["surface1"], fg=p["muted"],
            font=theme.font("SMALL"),
        ).pack(side="left", padx=(8, 4))
        self._delay_d_var = tk.DoubleVar(value=0.0)
        d_spin = tk.Spinbox(
            mode_row, from_=0.0, to=150.0, increment=0.5, width=6,
            textvariable=self._delay_d_var, command=self._on_delay_d_change,
            bg=p["surface2"], fg=p["text"], insertbackground=p["text"],
            relief="flat", font=theme.font("MONO"),
        )
        d_spin.pack(side="left", padx=(0, 10))
        d_spin.bind("<Return>", lambda _e: self._on_delay_d_change())
        d_spin.bind("<FocusOut>", lambda _e: self._on_delay_d_change())

        self._calib_d_btn = tk.Button(
            mode_row, text="Calibrate D", command=self._open_calibrate_d_guide,
            bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"), padx=6, pady=1,
        )
        self._calib_d_btn.pack(side="left", padx=(0, 8))

        self._sync_light = tk.Label(
            mode_row, text="SYNC: IDLE", bg=p["surface2"], fg=p["muted"],
            font=theme.font("UI_BOLD"), padx=8, pady=1,
        )
        self._sync_light.pack(side="right")

        # Row 2: Live drift telemetry strip
        self._drift_lbl = tk.Label(
            box,
            text="USB Sync: idle | Sub tap -> Altec USB only (6 ear speakers unfiltered)",
            bg=p["surface1"],
            fg="#00E5FF",
            font=theme.font("MONO"),
            anchor="w",
        )
        self._drift_lbl.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(2, 4))

        # Row 3: Individual 6 ear speakers + 1 subwoofer + 2 height speaker test buttons
        test_frame = tk.Frame(box, bg=p["surface1"])
        test_frame.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(2, 0))
        tk.Label(
            test_frame, text="Test 1-by-1:", bg=p["surface1"], fg=p["muted"],
            font=theme.font("SMALL"),
        ).pack(side="left", padx=(0, 6))
        for label, code, kind, col, freq in INDIVIDUAL_TEST_BUTTONS:
            bg_col = "#2B6CB0" if kind == "realtek" else ("#9C4221" if kind == "usb_sub" else "#2F855A")
            tk.Button(
                test_frame,
                text=label,
                command=lambda c=code, k=kind, ch=col, f=freq: self.run_single_speaker_test(c, k, ch, f),
                bg=bg_col,
                fg="white",
                relief="flat",
                font=theme.font("SMALL"),
                padx=5,
                pady=2,
            ).pack(side="left", padx=(0, 3))

        return box

    # ------------------------------------------------------------------ #
    # Section 2: Input / Output Options
    # ------------------------------------------------------------------ #
    def _build_options(self, parent):
        p = theme.PALETTE
        box = ttk.LabelFrame(parent, text=" INPUT / OUTPUT OPTIONS ", padding=10)
        specs = (
            ("\u21AA  INPUT LOOPBACK (always hear live input in the output)",
             "monitor_var", self.app._on_monitor_toggle, "#00CFFF"),
            ("\u21A9  OUTPUT LOOPBACK (fold current mix into new recordings)",
             "rec_output_var", self.app._on_rec_output_toggle, "#FF9900"),
            ("\u2728 CLEAN INPUT (DC blocker + gentle noise expander)",
             "cleanup_var", self.app._on_cleanup_toggle, "#66FF99"),
        )
        for text, attr, cmd, color in specs:
            cb = tk.Checkbutton(
                box, text=text, variable=getattr(self.app, attr), command=cmd,
                bg=p["surface1"], activebackground=p["surface1"], selectcolor=p["surface2"],
                fg=color, activeforeground=color, font=theme.font("UI_BOLD"),
                anchor="w",
            )
            cb.pack(fill="x", pady=2)
            self.option_checks[attr] = cb
        return box

    # ------------------------------------------------------------------ #
    # Section 3: Status & Callback Load Graph
    # ------------------------------------------------------------------ #
    def _build_status_and_load(self, parent):
        p = theme.PALETTE
        box = ttk.LabelFrame(parent, text=" STATUS & LOAD (callback time per block) ", padding=10)
        box.columnconfigure(1, weight=1)

        info_row = tk.Frame(box, bg=p["surface1"])
        info_row.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        for key, title in (("mode", "Mode"), ("cpu", "CPU"), ("rtt", "RTT"), ("dropouts", "Dropouts")):
            var = tk.StringVar(value=NOT_MOUNTED_TEXT if key == "mode" else "-")
            self.stat_vars[key] = var
            tk.Label(info_row, text=f"{title}:", bg=p["surface1"], fg=p["muted"],
                     font=theme.font("SMALL")).pack(side="left", padx=(0, 3))
            tk.Label(info_row, textvariable=var, bg=p["surface1"], fg=p["text"],
                     font=theme.font("MONO")).pack(side="left", padx=(0, 14))

        self.load_graph = tk.Canvas(
            box, width=theme.scaled(360), height=theme.scaled(40),
            bg="#0A0A0A", highlightthickness=0,
        )
        self.load_graph.grid(row=1, column=0, sticky="w", padx=(0, 12))
        self.app.load_graph = self.load_graph

        meter_box = tk.Frame(box, bg=p["surface1"])
        meter_box.grid(row=1, column=1, sticky="ew")
        tk.Label(meter_box, text="IN", bg=p["surface1"], fg=p["muted"],
                 font=theme.font("SMALL")).grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.big_in_meter = tk.Canvas(meter_box, width=theme.scaled(160), height=theme.scaled(12),
                                      bg="#0A0A0A", highlightthickness=0)
        self.big_in_meter.grid(row=0, column=1, sticky="ew", pady=2)
        tk.Label(meter_box, text="OUT", bg=p["surface1"], fg=p["muted"],
                 font=theme.font("SMALL")).grid(row=1, column=0, sticky="w", padx=(0, 6))
        self.big_out_meter = tk.Canvas(meter_box, width=theme.scaled(160), height=theme.scaled(12),
                                       bg="#0A0A0A", highlightthickness=0)
        self.big_out_meter.grid(row=1, column=1, sticky="ew", pady=2)
        meter_box.columnconfigure(1, weight=1)
        return box

    # ------------------------------------------------------------------ #
    # USB Dongle Discovery & Lifecycle
    # ------------------------------------------------------------------ #
    def refresh_usb_devices(self):
        labels = ["None (6.0 only)"]
        ids = [None]
        auto_label = None
        saved_label = None
        settings = getattr(self.app, "settings", {}) or {}
        want_name = str(settings.get("usb_device", "")).strip().lower()
        want_api = str(settings.get("usb_hostapi", "")).strip().lower()

        try:
            import sounddevice as sd
            devs = sd.query_devices()
            apis = sd.query_hostapis()
            has_wasapi = any(
                "WASAPI" in apis[x["hostapi"]]["name"].upper()
                for x in devs
                if int(x.get("max_output_channels", 0)) >= 2 and 0 <= int(x.get("hostapi", -1)) < len(apis)
            )
            for i, d in enumerate(devs):
                if int(d.get("max_output_channels", 0)) >= 2:
                    ha_idx = int(d.get("hostapi", -1))
                    api_name = apis[ha_idx]["name"] if 0 <= ha_idx < len(apis) else ""
                    if (not has_wasapi) or ("WASAPI" in api_name.upper()):
                        lbl = f"ID {i}: {d['name']}  [{api_name}]"
                        labels.append(lbl)
                        ids.append(i)
                        dn = str(d.get("name", "")).strip().lower()
                        if want_name and dn == want_name and (not want_api or want_api in api_name.lower()):
                            saved_label = lbl
                        if auto_label is None and ("AB17X" in dn.upper() or "USB" in dn.upper()):
                            auto_label = lbl
        except Exception:
            pass

        self._usb_labels = labels
        self._usb_ids = ids
        self._usb_combo["values"] = labels
        cur = self._usb_var.get()
        if cur not in labels:
            self._usb_var.set(saved_label or auto_label or labels[0])
        elif cur == "None (6.0 only)" and (saved_label or auto_label):
            self._usb_var.set(saved_label or auto_label)

    def _selected_usb_id(self):
        lbl = self._usb_var.get()
        if lbl in self._usb_labels:
            return self._usb_ids[self._usb_labels.index(lbl)]
        return None

    def _selected_usb_meta(self):
        lbl = self._usb_var.get()
        if lbl not in self._usb_labels:
            return None, "", ""
        did = self._usb_ids[self._usb_labels.index(lbl)]
        if did is None:
            return None, "", ""
        body = lbl.split(": ", 1)[1] if ": " in lbl else lbl
        if "[" in body:
            return did, body.rsplit("[", 1)[0].strip(), body.rsplit("[", 1)[1].rstrip("] ").strip()
        if "(" in body and body.endswith(")"):
            return did, body.rsplit("(", 1)[0].strip(), body.rsplit("(", 1)[1].rstrip(") ").strip()
        return did, body.strip(), ""

    def attach_usb_612(self):
        eng = getattr(self.app, "engine", None)
        if eng is None or not getattr(eng, "is_active", False):
            self.app.log("[6.1.2] Mount the primary Realtek 6ch audio engine first.", "WARN")
            return
        usb_id, usb_name, usb_api = self._selected_usb_meta()
        if usb_id is None:
            self.app.log("[6.1.2] Select the 2nd USB Audio interface first.", "WARN")
            return
        try:
            sc = getattr(eng, "spatial_scene", None)
            if sc is not None:
                sc.params["output_mode"] = "multi_speakers"
                if str(sc.layout_preset) != "desk_hex_612":
                    import spatial_layout as sl
                    sc.layout_preset = "desk_hex_612"
                    sc.speakers = sl.make_preset_layout(
                        "desk_hex_612", params=sc.params, listener_pos=sc.listener.position
                    )
            if hasattr(eng, "configure_secondary_output"):
                eng.configure_secondary_output(enabled=True, device_name=usb_name, hostapi=usb_api)
            eng.set_secondary_output(usb_id, device_name=usb_name, hostapi_name=usb_api)
            if hasattr(eng, "quad_sync"):
                eng.quad_sync()
            if hasattr(self.app, "save_usb_612_settings"):
                self.app.save_usb_612_settings(enabled=True, device_name=usb_name, hostapi=usb_api)
            cur_map = str(sc.params["dh_column_map"]) if sc is not None else "2,3,0,1,5,4"
            self.app.log(
                f"[6.1.2] Attached '{usb_name}' [{usb_api}] + desk_hex_612 (kept map {cur_map}).",
                "SUCCESS",
            )
            self._update_drift_ui()
        except Exception as exc:
            self.app.log(f"[6.1.2] Failed to attach USB dongle: {exc}", "ERROR")

    def detach_usb_612(self):
        eng = getattr(self.app, "engine", None)
        if eng is not None and hasattr(eng, "set_secondary_output"):
            if hasattr(eng, "configure_secondary_output"):
                eng.configure_secondary_output(enabled=False, device_name="", hostapi="")
            eng.set_secondary_output(None)
            if hasattr(eng, "quad_sync"):
                eng.quad_sync()
            if hasattr(self.app, "save_usb_612_settings"):
                self.app.save_usb_612_settings(enabled=False, device_name="", hostapi="")
            self._update_drift_ui()

    def reconnect_usb_612(self):
        eng = getattr(self.app, "engine", None)
        if eng is not None and hasattr(eng, "reconnect_secondary_output"):
            self.refresh_usb_devices()
            if not eng.reconnect_secondary_output():
                self.attach_usb_612()
            else:
                self._update_drift_ui()

    def run_single_speaker_test(self, code, kind, col, freq_hz):
        eng = getattr(self.app, "engine", None)
        if eng is not None and getattr(eng, "is_active", False) and hasattr(eng, "start_single_speaker_test"):
            if kind in ("usb_sub", "usb_height") and getattr(eng, "dual_bridge", None) is None:
                self.app.log(f"[TEST] {code}: attach 2nd USB interface first.", "WARN")
                return
            try:
                eng.start_single_speaker_test(code, freq_hz=freq_hz)
                return
            except Exception as exc:
                self.app.log(f"[TEST] {code} engine test error: {exc}", "ERROR")
                return
        if self._test_busy:
            return
        self._test_busy = True

        def worker():
            try:
                import sounddevice as sd
                eng = getattr(self.app, "engine", None)
                sr = int(getattr(eng, "sample_rate", 48000) or 48000)
                dur = 1.0 if kind == "usb_sub" else 0.65
                amp = 0.35 if kind == "usb_sub" else 0.22
                t = np.arange(int(sr * dur), dtype=np.float32) / float(sr)
                env = np.minimum(1.0, np.minimum(t / 0.015, (dur - t) / 0.015))
                tone = (amp * np.sin(2.0 * math.pi * freq_hz * t) * env).astype(np.float32)
                if kind == "realtek":
                    cfg = getattr(eng, "active_config", None)
                    dev_id = getattr(cfg, "out_device", None) if cfg is not None else None
                    if dev_id is None:
                        self.app.log(f"[TEST] {code}: mount Realtek 6ch first.", "WARN")
                        return
                    sc = getattr(eng, "spatial_scene", None)
                    cmap_str = str(sc.params["dh_column_map"]) if sc is not None else "2,3,0,1,5,4"
                    cmap = [int(x.strip()) for x in cmap_str.split(",") if x.strip()]
                    phys = cmap[col] if len(cmap) == 6 else col
                    blk = np.zeros((len(tone), 6), dtype=np.float32)
                    blk[:, phys] = tone
                    with sd.OutputStream(device=dev_id, samplerate=sr, channels=6, dtype="float32") as st:
                        st.write(blk)
                else:
                    usb_id = self._selected_usb_id()
                    if usb_id is None:
                        self.app.log(f"[TEST] {code}: select 2nd USB interface first.", "WARN")
                        return
                    blk = np.zeros((len(tone), 2), dtype=np.float32)
                    if kind == "usb_sub":
                        blk[:, 0] = tone
                        blk[:, 1] = tone
                    else:
                        blk[:, col] = tone
                    with sd.OutputStream(device=usb_id, samplerate=sr, channels=2, dtype="float32") as st:
                        st.write(blk)
            except Exception as exc:
                self.app.log(f"[TEST] {code} error: {exc}", "ERROR")
            finally:
                self._test_busy = False

        threading.Thread(target=worker, daemon=True).start()

    # ------------------------------------------------------------------ #
    # Latency mode / D sync & periodic UI refresh
    # ------------------------------------------------------------------ #
    def _sync_latency_controls_from_engine(self):
        eng = getattr(self.app, "engine", None)
        sc = getattr(eng, "spatial_scene", None) if eng is not None else None
        if sc is not None and hasattr(sc, "params"):
            try:
                self._lat_mode_var.set(str(sc.params["dh612_latency_mode"]))
                self._delay_d_var.set(float(sc.params["dh612_align_delay_ms"]))
            except Exception:
                pass

    def _on_latency_mode_change(self):
        eng = getattr(self.app, "engine", None)
        if eng is not None and hasattr(eng, "spatial_scene"):
            mode = self._lat_mode_var.get()
            eng.spatial_scene.params.set("dh612_latency_mode", mode, strict=False)
            if hasattr(self.app, "save_usb_612_settings"):
                self.app.save_usb_612_settings(latency_mode=mode)

    def _on_delay_d_change(self):
        eng = getattr(self.app, "engine", None)
        if eng is not None and hasattr(eng, "spatial_scene"):
            try:
                d_ms = float(self._delay_d_var.get())
            except Exception:
                return
            eng.spatial_scene.params.set("dh612_align_delay_ms", d_ms, strict=False)
            if hasattr(self.app, "save_usb_612_settings"):
                self.app.save_usb_612_settings(align_delay_ms=d_ms)

    def _update_drift_ui(self):
        eng = getattr(self.app, "engine", None)
        ds = eng.dual_stats() if (eng is not None and hasattr(eng, "dual_stats")) else None
        if ds and ds.get("active"):
            st = str(ds.get("state", "ACQUIRE"))
            err = float(ds.get("align_err_ms", 0.0))
            self._drift_lbl.config(
                text=(
                    f"USB Sync [{st}] (ID {ds['device_id']}): {ds['ppm']:+7.1f} ppm "
                    f"({ds['ms_per_min']:+6.2f} ms/min) | err {err:+.2f} ms | "
                    f"fill {ds['fill_ms']:4.1f} ms | xruns {ds['underruns']}u/{ds['overruns']}o"
                )
            )
            col = {"LOCKED": "#00AA55", "ACQUIRE": "#D69E2E", "HOLD": "#DD6B20", "LOST": "#E53E3E"}.get(st, "#718096")
            self._sync_light.config(text=f"SYNC: {st}", bg=col, fg="white")
        else:
            lost = bool(getattr(eng, "usb_reconnect_needed", False))
            self._drift_lbl.config(
                text=(
                    "USB Sync: LOST (6.0 hex active — click Reconnect)"
                    if lost
                    else "USB Sync: idle | Sub tap -> Altec USB only (6 ear speakers unfiltered)"
                )
            )
            self._sync_light.config(
                text="SYNC: LOST" if lost else "SYNC: IDLE",
                bg="#E53E3E" if lost else theme.PALETTE["surface2"],
                fg="white" if lost else theme.PALETTE["muted"],
            )

    def _open_calibrate_d_guide(self):
        eng = getattr(self.app, "engine", None)
        ds = eng.dual_stats() if (eng is not None and hasattr(eng, "dual_stats")) else None
        if ds and ds.get("active"):
            usb_lat = float(ds.get("actual_latency_ms", 0.0))
            ring_ms = float(ds.get("target_ms", 20.0))
            pri_lat = float(eng.latency_ms()) if hasattr(eng, "latency_ms") else 0.0
            est_d = round(max(0.0, usb_lat + ring_ms - pri_lat), 1)
            self._delay_d_var.set(est_d)
            self._on_delay_d_change()
            self.app.log(f"[6.1.2] Estimated Ear Delay D = {est_d:.1f} ms (USB {usb_lat:.1f} + ring {ring_ms:.1f} - Realtek {pri_lat:.1f}). For acoustic calibration, run run_probe_612.bat.", "SYS")
        else:
            self.app.log("[6.1.2] Attach the 2nd USB interface first to estimate D, or run run_probe_612.bat.", "WARN")

    def _draw_meter(self, canvas, level, color):
        try:
            w = max(1, int(canvas.winfo_width() or 160))
            h = max(1, int(canvas.winfo_height() or 12))
            canvas.delete("all")
            fill_w = int(min(1.0, max(0.0, float(level))) * w)
            if fill_w > 0:
                canvas.create_rectangle(0, 0, fill_w, h, fill=color, outline="")
        except Exception:
            pass

    def refresh_status(self):
        eng = getattr(self.app, "engine", None)
        if eng is None or not getattr(eng, "is_active", False):
            self.stat_vars["mode"].set(NOT_MOUNTED_TEXT)
            self.stat_vars["cpu"].set("-")
            self.stat_vars["rtt"].set("-")
            self.stat_vars["dropouts"].set("-")
            self._draw_meter(self.big_in_meter, 0.0, "#00CFFF")
            self._draw_meter(self.big_out_meter, 0.0, "#00FF66")
            return
        tel = eng.telemetry
        ch = eng._stream_channels_out() if hasattr(eng, "_stream_channels_out") else 2
        mode_txt = f"{getattr(eng, 'mode_name', 'ACTIVE')} ({ch}ch)"
        self.stat_vars["mode"].set(mode_txt)
        cpu = float(tel.cpu_load()) * 100.0 if hasattr(tel, "cpu_load") else 0.0
        self.stat_vars["cpu"].set(f"{cpu:.0f}%")
        rtt = eng.latency_ms() if hasattr(eng, "latency_ms") else 0.0
        self.stat_vars["rtt"].set(f"{rtt:.1f} ms")
        self.stat_vars["dropouts"].set(f"{int(getattr(tel, 'xruns', 0))} card / {int(getattr(tel, 'overruns', 0))} late")
        self._draw_meter(self.big_in_meter, getattr(eng, "input_peak", 0.0), "#00CFFF")
        out_pk = max(float(getattr(eng, "peak_l", 0.0)), float(getattr(eng, "peak_r", 0.0)))
        self._draw_meter(self.big_out_meter, out_pk, "#00FF66")

    def on_show(self):
        self.refresh_usb_devices()
        self._sync_latency_controls_from_engine()
        self.refresh_status()
        self._update_drift_ui()

    def on_tick(self):
        self.refresh_status()
        self._update_drift_ui()


# Backwards-compatible alias
AudioTab = Tab
