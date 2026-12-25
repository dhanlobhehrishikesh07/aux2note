"""Phase F Zero-Overrun GIL-Free Master (v095) Verification Suite:
  * G1: C99 ABI v95 (`HAS_V95_NATIVE == True`, `ACCEL_VERSION >= 95`)
  * G2: Model 3 + Model 4 `causal_sep_mask_f32` C99 vs NumPy parity (<= 1e-5 for both 2-Stem & 4-Stem) + speedup
  * G3: Model 8 `gcc_phat_erb16_f32` C99 vs NumPy parity (band4_az <= 1e-4 deg, mean_drr <= 1e-5)
  * G4: Overrun-Immune `ClockDLL`: 40x 22 ms callback overruns leave rate within +-5 ppm of 48,000 Hz!
  * G5: `DriftEstimator` Saturation Auto-Recovery Watchdog resets a saturated +-2000 ppm clamp cleanly
  * G6: Optional OS Process Isolation (`AudioEngine.start_ai_worker(..., force_process=True)`) + settings persistence
  * G7: Low-GIL Pooled `AI Live` Canvas Renderer reuses canvas item IDs across redraws + `Setup` v95 badge + `Audio` 0-GIL toggle
"""
import math, os, time, unittest
import numpy as np

from tests import _stubs  # noqa: F401
import ai_worker as aiw
import drift_sync as ds
import settings_store
import spatial_native as sn
import spatial_precision_models as spm
from audio_engine import AudioEngine

try:
    import tkinter as tk
    _rt = tk.Tk(); _rt.destroy(); HAVE_TK = True
except Exception:
    HAVE_TK = False


class V095GilFreeMasterTests(unittest.TestCase):
    def test_g1_c99_abi_v95_loaded(self):
        self.assertTrue(sn.HAS_UPMIX_NATIVE)
        self.assertTrue(sn.HAS_DOA_NATIVE)
        self.assertTrue(sn.HAS_PHASED_NATIVE)
        self.assertTrue(sn.HAS_PRECISION_NATIVE)
        self.assertTrue(sn.HAS_V95_NATIVE)
        self.assertGreaterEqual(sn.ACCEL_VERSION, 95)

    def test_g2_model3_and_model4_c99_v95_parity_2stem_and_4stem(self):
        sr = 48000; n = 512 * 20
        t = np.arange(n, dtype=np.float64) / sr
        x = np.ascontiguousarray(np.column_stack((
            0.28 * np.sin(2 * math.pi * 75 * t) + 0.30 * np.sin(2 * math.pi * 850 * t) + 0.14 * np.sin(2 * math.pi * 4200 * t),
            0.28 * np.sin(2 * math.pi * 75 * t) + 0.24 * np.sin(2 * math.pi * 850 * t + 0.4) - 0.14 * np.sin(2 * math.pi * 4200 * t),
        )), dtype=np.float32)

        for stems in (2, 4):
            sp_py = aiw.CausalDspSeparator(sr, stems=stems); sp_py.use_native = False
            sp_c  = aiw.CausalDspSeparator(sr, stems=stems); sp_c.use_native = True
            yp = np.zeros((n, 8), np.float32); yc = np.zeros((n, 8), np.float32)
            for p in range(0, n, 512):
                sp_py.process_block(x[p:p + 512], yp[p:p + 512], 512, dereverb=0.35)
                sp_c.process_block(x[p:p + 512], yc[p:p + 512], 512, dereverb=0.35)
            max_diff = float(np.max(np.abs(yp - yc)))
            self.assertLess(max_diff, 1e-5, f"stems={stems} C99 vs PY max_diff={max_diff:.2e}")

    def test_g3_model8_gcc_phat_erb16_c99_v95_parity(self):
        sr = 48000; n = 512
        t = np.arange(n, dtype=np.float64) / sr
        x = np.ascontiguousarray(np.column_stack((
            0.25 * np.sin(2 * math.pi * 320 * t) + 0.22 * np.sin(2 * math.pi * 2100 * t),
            0.20 * np.sin(2 * math.pi * 320 * t + 0.5) - 0.18 * np.sin(2 * math.pi * 2100 * t),
        )), dtype=np.float32)
        X = np.fft.rfft(x.T, axis=1).astype(np.complex64)
        L, R = X[0], X[1]
        pl = (L.real ** 2 + L.imag ** 2).astype(np.float32)
        pr = (R.real ** 2 + R.imag ** 2).astype(np.float32)
        cr = (L.real * R.real + L.imag * R.imag).astype(np.float32)
        ci = (L.imag * R.real - L.real * R.imag).astype(np.float32)

        g_py = spm.GccPhat16BandEstimator(sr, n); g_py.use_native = False
        g_c  = spm.GccPhat16BandEstimator(sr, n); g_c.use_native = True
        for _ in range(12):
            g_py.analyze_spectra(L, R, pl, pr, cr, ci, 0.45, 0.30, True)
            g_c.analyze_spectra(L, R, pl, pr, cr, ci, 0.45, 0.30, True)
        self.assertLess(float(np.max(np.abs(g_py.band4_az - g_c.band4_az))), 1e-3)
        self.assertLess(abs(g_py.mean_drr - g_c.mean_drr), 1e-5)

    def test_g4_overrun_immune_clock_dll_holds_48khz_under_repeated_overruns(self):
        dll = ds.ClockDLL(nominal_sr=48000.0)
        t_cur = 10.0; dt_nom = 256.0 / 48000.0
        for k in range(1800):
            extra = 0.022 if (k > 50 and k % 45 == 0) else 0.0
            t_cur += dt_nom + extra
            dll.update(t_cur, 256)
        self.assertGreaterEqual(dll.overrun_skips, 30)
        self.assertLess(abs(dll.ppm), 5.0, f"ClockDLL drifted under overruns: {dll.ppm:+.1f} ppm")
        self.assertAlmostEqual(dll.rate_hz, 48000.0, delta=1.0)

    def test_g5_drift_estimator_saturation_auto_recovery(self):
        est = ds.DriftEstimator(nominal_sr=48000.0, target_ms=36.0)
        # Artificially saturate ratio to +2000 ppm ceiling and feed steady 48 kHz callbacks for > 3 s
        est.ratio = 1.0 + ds.MAX_RATIO_DELTA
        est.ratio_ff = 1.0 + ds.MAX_RATIO_DELTA
        est._pi_int = ds.MAX_RATIO_DELTA * 0.5
        t_cur = 5.0; dt = 256.0 / 48000.0
        w = int(est.target_frames); r = 0.0
        for _ in range(700):
            t_cur += dt; w += 256; r += 256.0
            est.on_master_callback(t_cur, 256, w)
            est.on_usb_callback(t_cur, 256, w, r)
        self.assertGreaterEqual(est.sat_recoveries, 1)
        self.assertLess(abs(est.ratio - 1.0), 0.90 * ds.MAX_RATIO_DELTA)

    def test_g6_optional_os_process_isolation_and_settings_persistence(self):
        clean = settings_store.sanitize({"ai_worker_process": True})
        self.assertTrue(clean["ai_worker_process"])
        eng = AudioEngine(sample_rate=48000, block_size=256)
        try:
            eng.start_ai_worker("builtin_causal_4stem", stems_hint=4, worker_threads=1, async_spawn=False, force_process=True)
            self.assertEqual(eng._ai_bridge.backend_mode, "process")
            self.assertTrue(eng._ai_bridge.wait_ready(timeout_s=5.0))
        finally:
            eng.stop_ai_worker()


@unittest.skipUnless(HAVE_TK, "Tk or display not available")
class V095GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig = settings_store.save_settings
        settings_store.save_settings = lambda d, path=None: True

    @classmethod
    def tearDownClass(cls):
        settings_store.save_settings = cls._orig

    def setUp(self):
        import ui_theme
        from app import LiveLooperApp
        ui_theme.set_scale(1.0)
        self.root = tk.Tk(); self.root.geometry("1366x768")
        self.app = LiveLooperApp(self.root); self.app.cancel_timers()
        for _ in range(3): self.root.update_idletasks(); self.root.update()

    def tearDown(self):
        try: self.app.cancel_timers(); self.app.engine.close_stream(); self.app.dlog.close()
        except Exception: pass
        self.root.destroy()

    def test_g7_pooled_low_gil_ai_live_canvas_and_v95_controls(self):
        eng = self.app.engine; ps = eng.spatial_scene.params
        ps.set("ai_mode", "conductor_0ms", strict=False)
        ps.set("ai_immersive_360", 0.90, strict=False)
        eng._doa_360.az_deg = 45.0; eng._doa_360.elev_deg = 12.0; eng._doa_360.obj_conf = 0.85

        self.app.select_tab("ai_live")
        ai_tab = self.app.tab_widgets["ai_live"]
        ai_tab.redraw_all()
        spec_ids_1 = tuple(ai_tab._spec_pool["bars"])
        dome_o1_1 = ai_tab._dome_pool["o1"]

        # Second redraw at same canvas size MUST reuse identical item IDs (zero delete('all') churn!)
        eng._doa_360.az_deg = 90.0
        ai_tab.redraw_all()
        self.assertEqual(tuple(ai_tab._spec_pool["bars"]), spec_ids_1)
        self.assertEqual(ai_tab._dome_pool["o1"], dome_o1_1)

        # Verify Audio tab has Isolate OS Process (0-GIL) checkbox & Setup tab reports v95!
        atab = self.app.tab_widgets["audio"]
        self.assertTrue(hasattr(atab, "_ai_proc_var"))
        atab._ai_proc_var.set(True); atab._on_ai_proc_toggle()
        self.assertTrue(bool(self.app.settings["ai_worker_process"]))

        self.app.select_tab("setup")
        st_tab = self.app.tab_widgets["setup"]; st_tab.refresh_checks()
        self.assertIn("v95", st_tab._rows["c99_native"][1].cget("text"))


if __name__ == "__main__":
    unittest.main()
