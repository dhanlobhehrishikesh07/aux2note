"""Phase B Pro v089 Audit & Regression Verification Suite.

Verifies every critical/high/medium fix from the v088 -> v089 system audit:
  * F1: Zero-spawn BELOW_NORMAL worker thread for built-in Causal 2S/4S DSP (no spawn spike)
  * F2: Self-healing ClockDLL + DriftEstimator survives a 120 ms CPU stall without +89.5 ms phantom error
  * F3: Live PC + stopped transport + Hybrid 2S/4S locks cleanly without sticking in PRIMING
  * F4: Live PC source ranking puts direct 2ch 48 kHz CABLE Output #1 & flags 16 kHz rate mismatch
  * F5: AudioEngine housekeeping() watchdog reverts cleanly to AI Conductor (0 ms) on worker error
  * F6: main.py defers tkinter/app imports so Windows spawn workers never import GUI
  * F7: 64-sample click-free fade-in after DriftCompensatedRing xrun recovery
"""
import ast, math, os, time, types, unittest
from unittest import mock
import numpy as np

from tests import _stubs  # noqa: F401
import ai_worker as aiw
import audio_engine
import drift_sync as ds
import dual_output as do
import live_pc_input as lpc
import spatial_layout as sl
import upmix_612 as u612
from audio_engine import AudioEngine
from stream_config import StreamConfig


def _fake_sd_realistic():
    class _St:
        def __init__(self, **kw):
            self.kw = dict(kw)
            self.samplerate = float(kw.get("samplerate", 48000))
            self.latency = 0.012
        def start(self): pass
        def stop(self): pass
        def close(self): pass

    return types.SimpleNamespace(
        OutputStream=_St, InputStream=_St, Stream=_St,
        WasapiSettings=lambda exclusive=False: types.SimpleNamespace(exclusive=exclusive),
        query_devices=lambda: [
            {"name": "CABLE In 16ch (VB-Audio Virtual Cable)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
            {"name": "Speakers (Realtek(R) Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 6, "default_samplerate": 48000.0},
            {"name": "Headphones (AB17X USB Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
            {"name": "CABLE Input (VB-Audio Virtual Cable)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
            {"name": "Microphone (ZQ-1080RL HD Camera)", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0, "default_samplerate": 16000.0},
            {"name": "CABLE Output (VB-Audio Virtual Cable)", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0, "default_samplerate": 48000.0},
            {"name": "CABLE In 16ch (VB-Audio Virtual Cable) [Loopback]", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0, "default_samplerate": 48000.0},
            {"name": "Speakers (Realtek(R) Audio) [Loopback]", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0, "default_samplerate": 48000.0},
        ],
        query_hostapis=lambda: [{"name": "Windows WASAPI"}],
        PortAudioError=RuntimeError,
    )


class V089AuditFixTests(unittest.TestCase):
    def test_f1_builtin_causal_dsp_uses_zero_spawn_thread_and_locks_fast(self):
        sr = 48000; blk = 256
        for model_id, stems in (("builtin_causal_2stem", 2), ("builtin_causal_4stem", 4)):
            bridge = aiw.AIStemBridge(sample_rate=sr, max_block=1024)
            t_start = time.perf_counter()
            bridge.start(model_id=model_id, stems_hint=stems, worker_threads=2, async_spawn=True)
            try:
                self.assertEqual(bridge.backend_mode, "thread")
                self.assertTrue(bridge.wait_ready(timeout_s=1.0))
                self.assertLess(time.perf_counter() - t_start, 0.5)
                t = np.arange(blk * 36, dtype=np.float64) / sr
                st_in = np.column_stack((
                    0.35 * np.sin(2 * math.pi * 1000.0 * t) + 0.25 * np.sin(2 * math.pi * 65.0 * t),
                    0.35 * np.sin(2 * math.pi * 1000.0 * t) + 0.25 * np.sin(2 * math.pi * 550.0 * t),
                )).astype(np.float32)
                out8 = np.zeros((blk, 8), dtype=np.float32)
                locked = 0
                for k in range(36):
                    if bridge.process_block(st_in[k * blk:(k + 1) * blk], out8, blk, dereverb=0.35):
                        locked += 1
                    time.sleep(0.002)
                st = bridge.stats()
                self.assertEqual(st["state"], "LOCKED")
                self.assertEqual(st["stems"], stems)
                self.assertEqual(st["backend_mode"], "thread")
                self.assertGreater(locked, 5)
                self.assertEqual(st["fallbacks"], 0)
            finally:
                bridge.stop()

    def test_f1_force_process_mode_remains_supported(self):
        bridge = aiw.AIStemBridge(sample_rate=48000, max_block=1024)
        bridge.start(model_id="builtin_causal_2stem", stems_hint=2, worker_threads=1, force_process=True)
        try:
            self.assertEqual(bridge.backend_mode, "process")
            self.assertTrue(bridge.wait_ready(timeout_s=5.0))
        finally:
            bridge.stop()

    def test_f2_drift_sync_recovers_cleanly_from_120ms_cpu_stall(self):
        # Reproduce the exact 120 ms master stall that previously caused +89.5 ms phantom error
        res = ds.simulate_two_clocks(
            duration_s=30.0,
            usb_ppm=140.0,
            jitter_ms=0.5,
            target_ms=28.0,
            master_stall_at_s=8.0,
            master_stall_ms=120.0,
        )
        self.assertEqual(res["final_state"], ds.STATE_LOCKED)
        self.assertLess(abs(res["stats"]["align_err_ms"]), 0.5)
        self.assertLess(abs(res["stats"]["ppm"] - 140.0), 80.0)
        # Must NOT spiral into hundreds of underruns
        self.assertLess(res["underruns"], 30)

    def test_f2_xrun_fade_in_prevents_hard_click(self):
        ring = do.DriftCompensatedRing(sample_rate=48000.0, target_ms=28.0)
        # Fill ring with active DC=0.8 audio (simulating live stream)
        dc = np.full((2048, 2), 0.8, dtype=np.float32)
        ring.push(dc, perf_t=0.99)
        ring._primed = True
        # Force an underrun: read pointer catches up to write pointer
        ring._r = float(ring._w)
        out = np.zeros((256, 2), dtype=np.float32)
        ring.pull(out, 256, perf_t=1.0)
        self.assertEqual(ring.underruns, 1)
        self.assertEqual(ring._fade_in_rem, 64)
        # Next pull after recenter must ramp smoothly 0.0 -> 0.8 over 64 samples (no click)
        ring.push(dc[:256], perf_t=1.005)
        ring.pull(out, 256, perf_t=1.010)
        self.assertAlmostEqual(float(out[0, 0]), 0.0, places=4)
        self.assertGreater(float(out[32, 0]), 0.3)
        self.assertLess(float(out[32, 0]), 0.5)
        self.assertGreater(float(out[64, 0]), 0.75)

    def test_f4_live_pc_ranks_cable_output_first_and_flags_16khz_mismatch(self):
        fake_sd = _fake_sd_realistic()
        srcs = lpc.enumerate_live_pc_sources(
            sd_module=fake_sd,
            primary_out_name="Speakers (Realtek(R) Audio)",
            usb_out_name="Headphones (AB17X USB Audio)",
            target_sr=48000,
        )
        self.assertTrue(srcs[0]["safe"])
        self.assertTrue(srcs[0]["sr_match"])
        self.assertIn("CABLE Output", srcs[0]["name"])
        self.assertNotIn("16ch", srcs[0]["name"].lower())

        mic = [s for s in srcs if "ZQ-1080RL" in s["name"]][0]
        self.assertFalse(mic["sr_match"])
        self.assertFalse(mic["recommended"])

    def test_f3_f5_live_pc_hybrid_2stem_4stem_and_watchdog_revert(self):
        sr = 48000; blk = 256
        fake_sd = _fake_sd_realistic()
        eng = AudioEngine(sample_rate=sr, block_size=blk)
        eng.lookahead_enabled = False
        sc = eng.spatial_scene
        sc.params["output_mode"] = "multi_speakers"
        sc.params["dh_column_map"] = "0,1,2,3,4,5"
        sc.params["dh612_latency_mode"] = "aligned"
        sc.params["dh612_align_delay_ms"] = 0.0
        sc.layout_preset = "desk_hex_612"
        sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        u612.apply_upmix_preset(sc.params, "cinema")

        with mock.patch.object(audio_engine, "sd", fake_sd):
            eng.active_config = StreamConfig(sample_rate=sr, block_size=blk, in_device=None, out_device=1, channels_in=0, channels_out=6)
            eng.is_active = True
            eng.is_playing = False  # Stopped transport (exact Live PC YouTube scenario)
            eng.set_secondary_output(2, device_name="Headphones (AB17X USB Audio)")
            eng.set_live_pc_input(None, device_name="Synthetic", backend="synthetic")
            eng.quad_sync()

            sc.params.set("ai_mode", "hybrid_2stem", strict=False)
            eng.start_ai_worker("builtin_causal_2stem", stems_hint=2, worker_threads=2, async_spawn=True)
            self.assertTrue(eng._ai_bridge.wait_ready(timeout_s=1.0))

            t0 = time.perf_counter()
            out_buf = np.zeros((blk, 6), dtype=np.float32)
            for k in range(40):
                tt = (np.arange(blk) + k * blk) / float(sr)
                st = np.column_stack((
                    0.35 * np.sin(2 * math.pi * 1000.0 * tt),
                    0.35 * np.sin(2 * math.pi * 1000.0 * tt) + 0.25 * np.sin(2 * math.pi * 450.0 * tt),
                )).astype(np.float32)
                eng.live_pc_bridge.inject_block(st, perf_t=t0 + k * (blk / float(sr)))
                eng._callback(np.zeros((blk, 1), dtype=np.float32), out_buf, blk, None, None)
                time.sleep(0.002)

            ws = eng.ai_worker_stats()
            self.assertEqual(ws["state"], "LOCKED")
            self.assertGreater(ws["vocal_peak"], 0.05)

            # Simulate worker fatal error -> housekeeping watchdog must stop worker & revert to conductor_0ms
            eng._ai_bridge._hdr[14] = 1
            eng.housekeeping()
            self.assertFalse(eng._ai_bridge.is_running)
            self.assertEqual(str(sc.params["ai_mode"]), "conductor_0ms")
            eng.close_stream()

    def test_f6_main_py_defers_tkinter_and_app_imports(self):
        main_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
        with open(main_path, "r", encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        top_imports = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                top_imports.extend(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                top_imports.append(node.module)
        self.assertNotIn("tkinter", top_imports)
        self.assertNotIn("app", top_imports)




try:
    import tkinter as tk
    _rt = tk.Tk(); _rt.destroy(); HAVE_TK = True
except Exception:
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, "Tk or display not available")
class V089GuiRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import settings_store
        cls._orig_save = settings_store.save_settings
        settings_store.save_settings = lambda d, path=None: True

    @classmethod
    def tearDownClass(cls):
        import settings_store
        settings_store.save_settings = cls._orig_save

    def setUp(self):
        import ui_theme
        from app import LiveLooperApp
        ui_theme.set_scale(1.0)
        self.root = tk.Tk()
        self.root.geometry("1366x768")
        self.app = LiveLooperApp(self.root)
        self.app.cancel_timers()
        self._settle()

    def tearDown(self):
        try:
            self.app.cancel_timers()
            self.app.engine.close_stream()
            self.app.dlog.close()
        except Exception:
            pass
        self.root.destroy()

    def _settle(self, n=3):
        for _ in range(n):
            self.root.update_idletasks()
            self.root.update()

    def test_gui_usb_virtual_cable_exclusion_ai_mode_sync_and_m4_label(self):
        fake_sd = _fake_sd_realistic()
        with mock.patch.object(audio_engine, "sd", fake_sd), mock.patch.dict("sys.modules", {"sounddevice": fake_sd}):
            eng = self.app.engine
            eng.active_config = StreamConfig(sample_rate=48000, block_size=256, in_device=None, out_device=1, channels_in=0, channels_out=6)
            eng.is_active = True

            # 1. USB dropdown excludes virtual cables and stays locked to AB17X
            self.app.select_tab("audio"); self._settle()
            atab = self.app.tab_widgets["audio"]
            atab.refresh_usb_devices()
            self.assertFalse(any("CABLE" in lbl.upper() for lbl in atab._usb_labels))
            self.assertTrue(any("AB17X" in lbl for lbl in atab._usb_labels))
            atab.attach_usb_612()
            atab.refresh_usb_devices()
            self.assertIn("AB17X", atab._usb_var.get())

            # 2. Live PC dropdown ranks CABLE Output #1 and tags 16kHz webcam with RATE 16kHz
            atab.refresh_live_pc_sources()
            self.assertIn("CABLE Output", atab._lpc_var.get())
            self.assertTrue(any("RATE 16kHz" in lbl for lbl in atab._lpc_labels))

            # 3. Starting AI worker from AI Conductor (0 ms) switches ai_mode -> hybrid_4stem / hybrid_2stem
            eng.spatial_scene.params.set("ai_mode", "conductor_0ms", strict=False)
            atab.refresh_ai_models()
            # Pick 4-Stem model
            lbl_4s = [l for l in atab._ai_model_labels if "[4S]" in l][0]
            atab._ai_model_var.set(lbl_4s)
            atab.start_ai_worker_ui()
            self.assertEqual(str(eng.spatial_scene.params["ai_mode"]), "hybrid_4stem")
            self.assertTrue(eng._ai_bridge.is_running)
            self.assertEqual(eng._ai_bridge.backend_mode, "thread")

            # 4. Model 4 card shows ACTIVE when Hybrid running + Dereverb > 0, and STANDBY (Needs Hybrid) after stopping
            self.app.select_tab("ai_live"); self._settle()
            ai_tab = self.app.tab_widgets["ai_live"]
            eng.spatial_scene.params.set("ai_dialogue_dereverb", 0.35, strict=False)
            ai_tab.redraw_all()
            self.assertIn("ACTIVE", ai_tab._m_cards["m4"][0].get())

            # Stopping AI worker from Audio tab reverts to conductor_0ms & updates AI Live
            atab.stop_ai_worker_ui()
            self.assertFalse(eng._ai_bridge.is_running)
            self.assertEqual(str(eng.spatial_scene.params["ai_mode"]), "conductor_0ms")
            ai_tab.redraw_all()
            self.assertIn("Needs Hybrid", ai_tab._m_cards["m4"][0].get())

            # Switching AI Live -> Hybrid 2-Stem starts worker, then switching back to AI Conductor stops it
            ai_tab.mode_var.set("Hybrid 2-Stem (Voc/Mus)")
            ai_tab._on_mode_change()
            self.assertTrue(eng._ai_bridge.is_running)
            ai_tab.mode_var.set("AI Conductor (0 ms)")
            ai_tab._on_mode_change()
            self.assertFalse(eng._ai_bridge.is_running)

            eng.close_stream()


if __name__ == "__main__":
    unittest.main()
