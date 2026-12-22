"""Audio tab (Live Looper Pro v2.0, Phase 9 + v073 6.1.2 Dome & Test Bar).

Wraps `AudioSettingsPanel` and adds the **6.1.2 USB Dongle & Individual Speaker Tests**
section so you can:
  * Auto-detect / attach the secondary 2-channel USB dongle (`AB17X USB Audio` -> Altec VS4121)
  * Keep continuous Lagrange-3 PI drift calibration active while mounted
  * Test each of the 6 ear-level speakers (`FL`, `FR`, `SL`, `SR`, `RL`, `RR`), the
    **1 subwoofer (`SUB 60 Hz` -> Altec USB only)**, and the **2 height speakers
    (`TL`, `TR` -> Altec USB only)** individually!
"""

import json
import math
import os
import threading
import tkinter as tk
from tkinter import ttk

import numpy as np

from scroll_frame import ScrollableFrame as ScrollFrame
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


FILE_612 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "usb612.json")

class AudioTab(ttk.Frame):
    """Audio devices, calibration, 6.1.2 USB dongle hookup, and individual speaker tests."""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._sf = ScrollFrame(self)
        self._sf.pack(fill="both", expand=True)
        body = self._sf.inner
        body.columnconfigure(0, weight=1)

        self.panel = app.create_audio_panel(body)
        self.panel.grid(row=0, column=0, sticky="nsew", padx=4, pady=(4, 2))
        self.stats_lbl = self.panel.stats_lbl

        # ---- 6.1.2 Dome USB Dongle & Individual Speaker Tests ---- #
        p = theme.PALETTE
        box = tk.LabelFrame(
            body,
            text=" 6.1.2 DOME (USB DONGLE + CONTINUOUS DRIFT CALIBRATION) & INDIVIDUAL TESTS ",
            bg=p["surface"],
            fg=p["accent"],
            font=theme.font("UI_BOLD"),
            padx=8,
            pady=6,
        )
        box.grid(row=1, column=0, sticky="ew", padx=6, pady=(4, 8))
        box.columnconfigure(1, weight=1)

        self._usb_ids = []
        self._usb_labels = ["None (6.0 only)"]
        self._usb_var = tk.StringVar(value=self._usb_labels[0])
        self._test_busy = False

        tk.Label(box, text="USB Dongle (2ch):", bg=p["surface"], fg=p["text"],
                 font=theme.font("UI")).grid(row=0, column=0, sticky="w", padx=(0, 6), pady=2)
        self._usb_combo = ttk.Combobox(box, textvariable=self._usb_var, values=self._usb_labels,
                                       state="readonly", width=48)
        self._usb_combo.grid(row=0, column=1, sticky="ew", padx=(0, 6), pady=2)

        btn_row = tk.Frame(box, bg=p["surface"])
        btn_row.grid(row=0, column=2, sticky="e", pady=2)
        tk.Button(btn_row, text="Scan USB", command=self.refresh_usb_devices,
                  bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"),
                  padx=6, pady=2).pack(side="left", padx=(0, 4))
        tk.Button(btn_row, text="Attach & 6.1.2", command=self.attach_usb_612,
                  bg="#00AA55", fg="white", relief="flat", font=theme.font("SMALL_BOLD"),
                  padx=8, pady=2).pack(side="left", padx=(0, 4))
        tk.Button(btn_row, text="Detach", command=self.detach_usb_612,
                  bg=p["surface2"], fg=p["text"], relief="flat", font=theme.font("SMALL"),
                  padx=6, pady=2).pack(side="left")

        self._drift_lbl = tk.Label(
            box,
            text="USB Drift Calibrator: idle | Sub tap -> Altec VS4121 USB only (6 Chandan speakers unfiltered)",
            bg=p["surface"],
            fg="#00E5FF",
            font=theme.font("MONO"),
            anchor="w",
        )
        self._drift_lbl.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(4, 4))

        # Individual 6 speakers + 1 subwoofer + 2 height speakers buttons
        test_frame = tk.Frame(box, bg=p["surface"])
        test_frame.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(2, 0))
        tk.Label(test_frame, text="Test 1-by-1:", bg=p["surface"], fg=p["muted"],
                 font=theme.font("SMALL_BOLD")).pack(side="left", padx=(0, 6))
        for idx, (label, code, kind, col, freq) in enumerate(INDIVIDUAL_TEST_BUTTONS):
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

        saved = self._load_612()
        self._align_var = tk.DoubleVar(value=saved.get("align_ms", 0.0))
        tk.Scale(box, from_=0, to=250, resolution=1, orient="horizontal", variable=self._align_var,
                 command=self._on_align, bg=p["surface"], fg=p["text"], highlightthickness=0,
                 label="Basic calibration: delay ear speakers (ms) until heights click together"
                 ).grid(row=3, column=0, columnspan=3, sticky="ew")

        self.refresh_usb_devices()
        for lbl in self._usb_labels:                   # match by name: IDs change on replug
            if saved.get("usb_name") and lbl.split(": ", 1)[-1] == saved["usb_name"]:
                self._usb_var.set(lbl)
        self.after(300, self._tick_drift)

    def _load_612(self):
        try:
            with open(FILE_612, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save_612(self):
        data = {"align_ms": float(self._align_var.get()),
                "usb_name": self._usb_var.get().split(": ", 1)[-1]}
        try:
            with open(FILE_612, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except OSError as exc:
            self.app.log(f"[6.1.2] Could not save settings: {exc}", "WARN")

    def _on_align(self, _value=None):
        eng = getattr(self.app, "engine", None)
        if eng is not None:
            eng.usb_align_ms = float(self._align_var.get())
        self._save_612()

    def refresh_usb_devices(self):
        labels = ["None (6.0 only)"]
        ids = [None]
        auto_label = None
        try:
            import sounddevice as sd
            devs = sd.query_devices()
            apis = sd.query_hostapis()
            for i, d in enumerate(devs):
                if int(d.get("max_output_channels", 0)) >= 2:
                    api_name = apis[d["hostapi"]]["name"] if d.get("hostapi", -1) < len(apis) else ""
                    if "WASAPI" in api_name.upper() or not any("WASAPI" in apis[x["hostapi"]]["name"].upper() for x in devs if int(x.get("max_output_channels", 0)) >= 2):
                        lbl = f"ID {i}: {d['name']} ({api_name})"
                        labels.append(lbl)
                        ids.append(i)
                        if auto_label is None and ("AB17X" in d["name"].upper() or "USB" in d["name"].upper()):
                            auto_label = lbl
        except Exception:
            pass
        self._usb_labels = labels
        self._usb_ids = ids
        self._usb_combo["values"] = labels
        if auto_label is not None and self._usb_var.get() == "None (6.0 only)":
            self._usb_var.set(auto_label)

    def _selected_usb_id(self):
        lbl = self._usb_var.get()
        if lbl in self._usb_labels:
            return self._usb_ids[self._usb_labels.index(lbl)]
        return None

    def attach_usb_612(self):
        eng = getattr(self.app, "engine", None)
        if eng is None or not getattr(eng, "is_active", False):
            self.app.log("[6.1.2] Mount the primary Realtek 6ch audio engine first.", "WARN")
            return
        usb_id = self._selected_usb_id()
        if usb_id is None:
            self.app.log("[6.1.2] Select the AB17X USB Audio dongle first.", "WARN")
            return
        try:
            sc = getattr(eng, "spatial_scene", None)
            if sc is not None:
                sc.params["output_mode"] = "multi_speakers"
                if str(sc.layout_preset) != "desk_hex_612":
                    import spatial_layout as sl
                    sc.layout_preset = "desk_hex_612"
                    sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params,
                                                        listener_pos=sc.listener.position)
            eng.set_secondary_output(usb_id)
            eng.usb_align_ms = float(self._align_var.get())
            self._save_612()
            if hasattr(eng, "quad_sync"):
                eng.quad_sync()
            self.app.log(f"[6.1.2] Attached USB ID {usb_id} + desk_hex_612 (your column map kept, sub tap -> USB only).", "SUCCESS")
        except Exception as exc:
            self.app.log(f"[6.1.2] Failed to attach USB dongle: {exc}", "ERROR")

    def detach_usb_612(self):
        eng = getattr(self.app, "engine", None)
        if eng is not None and hasattr(eng, "set_secondary_output"):
            eng.set_secondary_output(None)
            sc = getattr(eng, "spatial_scene", None)
            if sc is not None and str(sc.layout_preset) == "desk_hex_612":   # fall back to 6.0
                import spatial_layout as sl
                sc.layout_preset = "desk_hex"
                sc.speakers = sl.make_preset_layout("desk_hex", params=sc.params,
                                                    listener_pos=sc.listener.position)
            if hasattr(eng, "quad_sync"):
                eng.quad_sync()

    def run_single_speaker_test(self, code, kind, col, freq_hz):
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
                    cmap_str = "2,3,0,1,5,4"
                    sc = getattr(eng, "spatial_scene", None)
                    if sc is not None:
                        cmap_str = str(sc.params["dh_column_map"])
                    cmap = [int(x.strip()) for x in cmap_str.split(",") if x.strip()]
                    phys = cmap[col] if len(cmap) == 6 else col
                    if dev_id is None or not getattr(eng, "is_active", False):
                        self.app.log(f"[TEST] {code}: mount Realtek 6ch first.", "WARN")
                        return
                    self.app.log(f"[TEST] {code} -> Realtek col {phys} ({freq_hz:.0f} Hz)", "SYS")
                    blk = np.zeros((len(tone), 6), dtype=np.float32)
                    blk[:, phys] = tone
                    with sd.OutputStream(device=dev_id, samplerate=sr, channels=6, dtype="float32") as st:
                        st.write(blk)
                else:
                    usb_id = self._selected_usb_id()
                    if usb_id is None:
                        self.app.log(f"[TEST] {code}: select AB17X USB Audio dongle first.", "WARN")
                        return
                    blk = np.zeros((len(tone), 2), dtype=np.float32)
                    if kind == "usb_sub":
                        blk[:, 0] = tone
                        blk[:, 1] = tone
                        self.app.log(f"[TEST] {code} -> Altec VS4121 subwoofer ONLY via USB ID {usb_id} (60 Hz)", "SYS")
                    else:
                        blk[:, col] = tone
                        self.app.log(f"[TEST] {code} -> Altec height col {col} via USB ID {usb_id} ({freq_hz:.0f} Hz)", "SYS")
                    with sd.OutputStream(device=usb_id, samplerate=sr, channels=2, dtype="float32") as st:
                        st.write(blk)
            except Exception as exc:
                self.app.log(f"[TEST] {code} error: {exc}", "ERROR")
            finally:
                self._test_busy = False

        threading.Thread(target=worker, daemon=True).start()

    def _tick_drift(self):
        eng = getattr(self.app, "engine", None)
        ds = eng.dual_stats() if (eng is not None and hasattr(eng, "dual_stats")) else None
        if ds and ds.get("active"):
            self._drift_lbl.config(
                text=(
                    f"USB Drift Cal (ID {ds['device_id']}): {ds['ppm']:+7.1f} ppm "
                    f"({ds['ms_per_min']:+6.2f} ms/min) | ratio {ds['ratio']:.6f}x | "
                    f"fill {ds['fill_ms']:4.1f} ms | xruns {ds['underruns']}u/{ds['overruns']}o"
                )
            )
        else:
            self._drift_lbl.config(
                text="USB Drift Calibrator: idle | Sub tap -> Altec VS4121 USB only (6 Chandan speakers unfiltered)"
            )
        self.after(300, self._tick_drift)

    def on_select(self):
        self.refresh_usb_devices()
        self.panel.on_select()
        self._sf.reset_scroll()

    def set_mounted(self, mounted, output_only=False):
        self.panel.set_mounted(mounted, output_only=output_only)

    def set_stats_text(self, text, color=None):
        self.stats_lbl.config(text=text)
        if color:
            self.stats_lbl.config(fg=color)
