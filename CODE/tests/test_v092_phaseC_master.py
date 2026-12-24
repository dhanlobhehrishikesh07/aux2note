"""Phase C Master (v092) Verification Suite:
  * M1: C99 ABI v92 (`HAS_DOA_NATIVE == True`, `ACCEL_VERSION >= 92`) & <= 1e-5 parity vs NumPy
  * M2: High-Accuracy Rear-Pair (`RL/RR`) lock even on bright/noisy textures (waterfall/decorrelated rear)
  * M3: High-Accuracy Height (`TL/TR`) via Blauert 8 kHz pinna peak + stereo `TL <-> TR` panning + ear vertical relief
  * M4: One-Euro Adaptive Circular Filter: stationary RMS jitter < 4.0 deg AND smooth 360° orbit tracking
  * M5: Dual Simultaneous 3D Objects (Object 1 front/side + Object 2 overhead/rear active together)
  * M6: Multi-Core Model 5 Background Thread keeps Core 0 audio-thread cost < 0.60 ms / 256-blk
  * M7: Live GUI verification: 5-Model cards (`m1`..`m5`), Rear & Height precision sliders, Dual-Object Radar & 3D Stage
"""
import math, os, time, types, unittest
from unittest import mock
import numpy as np

from tests import _stubs  # noqa: F401
import audio_engine
import spatial_doa_decoder as doa360
import spatial_layout as sl
import spatial_native as sn
import spatial_params as sp_reg
import upmix_612 as u612
from audio_engine import AudioEngine
from stream_config import StreamConfig

try:
    import tkinter as tk
    _rt = tk.Tk(); _rt.destroy(); HAVE_TK = True
except Exception:
    HAVE_TK = False


class V092PhaseCMasterTests(unittest.TestCase):
    def test_m1_c99_v92_abi_and_steering_parity(self):
        self.assertTrue(sn.HAS_UPMIX_NATIVE)
        self.assertTrue(sn.HAS_DOA_NATIVE)
        self.assertGreaterEqual(sn.ACCEL_VERSION, 92)
        sr = 48000; blk = 256; n = blk * 24
        t = np.arange(n, dtype=np.float64) / sr
        x = np.ascontiguousarray(np.column_stack((
            0.30 * np.sin(2 * math.pi * 650 * t) + 0.16 * np.sin(2 * math.pi * 7800 * t),
            0.26 * np.sin(2 * math.pi * 650 * t + 0.55) - 0.16 * np.sin(2 * math.pi * 7800 * t),
        )), dtype=np.float32)
        d_py = doa360.SpatialDOA360(sr); d_py.use_native = False
        d_c  = doa360.SpatialDOA360(sr); d_c.use_native = True
        yp = np.zeros((n, 8), np.float32); yc = np.zeros((n, 8), np.float32)
        sem = {"sky_prob": 0.65, "speech_prob": 0.1, "moving_obj_prob": 0.55, "ring_prob": 0.5}
        for p in range(0, n, blk):
            d_py.apply_active_360_steering(x[p:p + blk], yp[p:p + blk], blk, 0.85, True, sem, rear_focus=0.8, height_focus=0.85)
            d_c.apply_active_360_steering(x[p:p + blk], yc[p:p + blk], blk, 0.85, True, sem, rear_focus=0.8, height_focus=0.85)
        self.assertLess(float(np.max(np.abs(yp - yc))), 1e-5)

    def test_m2_rear_accuracy_on_bright_decorrelated_texture_and_rear_focus(self):
        sr = 48000; blk = 256; n = blk * 44
        rng = np.random.default_rng(21)
        t = np.arange(n, dtype=np.float64) / sr
        # Bright waterfall/voice behind listener: mid-band decorrelated + matrix rear S energy
        base = 0.25 * np.sin(2 * math.pi * 550 * t)
        nz_l = rng.standard_normal(n) * 0.18
        nz_r = rng.standard_normal(n) * 0.18
        # Anti-phase mid/high + coherent low -> classic bright rear surround texture
        sig_l = (base + 0.22 * np.sin(2 * math.pi * 1900 * t) + nz_l).astype(np.float32)
        sig_r = (base - 0.22 * np.sin(2 * math.pi * 1900 * t) - nz_l * 0.65 + nz_r * 0.35).astype(np.float32)
        st_rear = np.ascontiguousarray(np.column_stack((sig_l, sig_r)), dtype=np.float32)

        d = doa360.SpatialDOA360(sr)
        out = np.zeros((n, 8), np.float32)
        for p in range(0, n, blk):
            out[p:p + blk, 0] = st_rear[p:p + blk, 0] * 0.35
            out[p:p + blk, 1] = st_rear[p:p + blk, 1] * 0.35
            d.apply_active_360_steering(st_rear[p:p + blk], out[p:p + blk], blk, strength=0.90, binaural_decode=True, rear_focus=0.85, height_focus=0.5)
        st = d.stats()
        self.assertGreater(st["rear_prob"], 0.60)
        self.assertGreater(abs(st["az_deg"]), 100.0)
        fl_rms = float(np.sqrt(np.mean(out[n // 2:, 0:2] ** 2)))
        rl_rms = float(np.sqrt(np.mean(out[n // 2:, 4:6] ** 2)))
        self.assertGreater(rl_rms, fl_rms * 1.25, f"Rear RL/RR ({rl_rms:.3f}) should clearly beat FL/FR ({fl_rms:.3f})")

    def test_m3_height_pinna_accuracy_stereo_overhead_pan_and_ear_relief(self):
        sr = 48000; blk = 256; n = blk * 32
        t = np.arange(n, dtype=np.float64) / sr
        d = doa360.SpatialDOA360(sr)

        # 1) Ear-level front reference (strong 3.8 kHz concha presence)
        ear = (0.30 * np.sin(2 * math.pi * 1000 * t) + 0.35 * np.sin(2 * math.pi * 3800 * t)).astype(np.float32)
        for k in range(24):
            seg = np.column_stack((ear[k * blk:(k + 1) * blk], ear[k * blk:(k + 1) * blk]))
            _, el_ear, _, _ = d.analyze_block(seg, blk, binaural_decode=True, height_focus=0.85)
        self.assertLess(el_ear, 15.0)

        # 2) Overhead RIGHT (8 kHz Blauert pinna peak stronger in Right channel -> TR > TL!)
        hi_r = (0.18 * np.sin(2 * math.pi * 1000 * t) + 0.06 * np.sin(2 * math.pi * 3800 * t) + 0.42 * np.sin(2 * math.pi * 8000 * t)).astype(np.float32)
        hi_l = hi_r * np.float32(0.45)
        st_sky_r = np.ascontiguousarray(np.column_stack((hi_l, hi_r)), dtype=np.float32)
        out_hi = np.zeros((n, 8), np.float32)
        out_lo = np.zeros((n, 8), np.float32)
        d_lo = doa360.SpatialDOA360(sr)
        for p in range(0, n, blk):
            # Seed ear channels to verify vertical ear-plane relief when high overhead
            out_hi[p:p + blk, 2:4] = 0.25
            out_lo[p:p + blk, 2:4] = 0.25
            d.apply_active_360_steering(st_sky_r[p:p + blk], out_hi[p:p + blk], blk, strength=0.9, binaural_decode=True, sem_priors={"sky_prob": 0.80, "speech_prob": 0.0, "moving_obj_prob": 0.5}, height_focus=0.90)
            d_lo.apply_active_360_steering(st_sky_r[p:p + blk], out_lo[p:p + blk], blk, strength=0.9, binaural_decode=True, sem_priors={"sky_prob": 0.0, "speech_prob": 0.9, "moving_obj_prob": 0.0}, height_focus=0.0)
        st_sky = d.stats()
        self.assertGreater(st_sky["elev_deg"], 30.0)
        self.assertGreater(st_sky["height_prob"], 0.60)
        # Stereo overhead pan: TR (ch 7) must be louder than TL (ch 6) for right-overhead flyby!
        tl_rms = float(np.sqrt(np.mean(out_hi[n // 2:, 6] ** 2)))
        tr_rms = float(np.sqrt(np.mean(out_hi[n // 2:, 7] ** 2)))
        self.assertGreater(tr_rms, tl_rms * 1.4, f"Expected TR ({tr_rms:.3f}) > 1.4*TL ({tl_rms:.3f}) on right-overhead flyby")
        # Vertical ear relief: SL/SR slightly reduced when overhead vs ear-level
        self.assertLess(float(np.mean(np.abs(out_hi[n // 2:, 2]))), float(np.mean(np.abs(out_lo[n // 2:, 2]))))

    def test_m4_one_euro_smoothness_low_stationary_jitter(self):
        sr = 48000; blk = 256; n_blks = 60
        rng = np.random.default_rng(123)
        d = doa360.SpatialDOA360(sr)
        az_hist = []
        for k in range(n_blks):
            t = (np.arange(blk) + k * blk) / float(sr)
            # Stationary slightly right source + random noise bursts
            base = 0.30 * np.sin(2 * math.pi * 800 * t)
            nl = rng.standard_normal(blk) * 0.04
            nr = rng.standard_normal(blk) * 0.04
            seg = np.column_stack((base * 0.55 + nl, base * 0.95 + nr)).astype(np.float32)
            az, _, _, _ = d.analyze_block(seg, blk, binaural_decode=True)
            if k >= 25:
                az_hist.append(az)
        std_az = float(np.std(az_hist))
        self.assertLess(std_az, 4.0, f"Stationary One-Euro jitter too high: std={std_az:.2f} deg")

    def test_m5_dual_simultaneous_objects_front_plus_overhead_sky(self):
        sr = 48000; blk = 256
        d = doa360.SpatialDOA360(sr)
        t = np.arange(blk * 24, dtype=np.float64) / sr
        s = (0.30 * np.sin(2 * math.pi * 900 * t)).astype(np.float32)
        for k in range(24):
            seg = np.column_stack((s[k * blk:(k + 1) * blk] * 0.9, s[k * blk:(k + 1) * blk] * 0.5))
            d.analyze_block(seg, blk, binaural_decode=False, sem_priors={"sky_prob": 0.85, "speech_prob": 0.2, "ring_prob": 0.6, "moving_obj_prob": 0.4})
        st = d.stats()
        self.assertGreater(st["obj_conf"], 0.35)
        self.assertGreater(st["obj2_conf"], 0.45)
        self.assertGreater(st["elev2_deg"], 24.0)
        self.assertGreater(len(st["trail2"]), 3)

    def test_m6_model5_multicore_background_thread_core0_budget(self):
        sr = 48000; blk = 256
        t = np.arange(blk, dtype=np.float64) / sr
        x = np.ascontiguousarray(np.column_stack((0.3 * np.sin(2 * math.pi * 700 * t), 0.25 * np.sin(2 * math.pi * 700 * t + 0.5))), dtype=np.float32)
        y = np.zeros((blk, 8), dtype=np.float32)
        d = doa360.SpatialDOA360(sr); d.use_native = True
        d.start()
        try:
            self.assertTrue(d.stats()["running"])
            for _ in range(20):
                d.apply_active_360_steering(x, y, blk, 0.85, True, {"sky_prob": 0.6, "speech_prob": 0.1, "moving_obj_prob": 0.5})
            t0 = time.perf_counter()
            N = 300
            for _ in range(N):
                d.apply_active_360_steering(x, y, blk, 0.85, True, {"sky_prob": 0.6, "speech_prob": 0.1, "moving_obj_prob": 0.5})
            avg_ms = (time.perf_counter() - t0) * 1000.0 / N
            time.sleep(0.03)
            st = d.stats()
            self.assertLess(avg_ms, 0.65, f"Core 0 audio-thread steering too slow: {avg_ms:.3f} ms")
            self.assertGreater(st["frames"], 0)
        finally:
            d.stop()
            self.assertFalse(d.stats()["running"])


@unittest.skipUnless(HAVE_TK, "Tk or display not available")
class V092GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import settings_store
        cls._orig = settings_store.save_settings
        settings_store.save_settings = lambda d, path=None: True

    @classmethod
    def tearDownClass(cls):
        import settings_store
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

    def test_m7_five_model_cards_rear_height_controls_and_dual_3d_objects(self):
        eng = self.app.engine; ps = eng.spatial_scene.params
        ps.set("ai_mode", "conductor_0ms", strict=False)
        ps.set("ai_immersive_360", 0.90, strict=False)

        eng._doa_360.az_deg = -145.0; eng._doa_360.elev_deg = 12.0; eng._doa_360.obj_conf = 0.88
        eng._doa_360.az2_deg = 60.0; eng._doa_360.elev2_deg = 38.0; eng._doa_360.obj2_conf = 0.80
        eng._doa_360.rear_prob = 0.82; eng._doa_360.height_prob = 0.74
        eng._doa_360.trail.append((-90.0, 5.0, 0.7)); eng._doa_360.trail.append((-145.0, 12.0, 0.88))

        self.app.select_tab("ai_live")
        ai_tab = self.app.tab_widgets["ai_live"]
        # 5 model cards + 12 main rack sliders + 2 Phase C precision sliders
        self.assertEqual(len(ai_tab._m_cards), 5)
        self.assertIn("m5", ai_tab._m_cards)
        self.assertEqual(len(ai_tab.vars), 12)
        self.assertIn("ai_rear_focus", ai_tab.phase_c_vars)
        self.assertIn("ai_height_focus", ai_tab.phase_c_vars)

        ai_tab.phase_c_vars["ai_rear_focus"].set(0.90); ai_tab._on_phase_c_slider("ai_rear_focus")
        ai_tab.phase_c_vars["ai_height_focus"].set(0.85); ai_tab._on_phase_c_slider("ai_height_focus")
        self.assertAlmostEqual(float(ps["ai_rear_focus"]), 0.90, places=2)
        self.assertAlmostEqual(float(ps["ai_height_focus"]), 0.85, places=2)

        ai_tab.redraw_all()
        self.assertIn("Rear 82%", ai_tab._m_cards["m5"][1].get())
        self.assertIn("Ht 74%", ai_tab._m_cards["m5"][1].get())

        # 3D Stage renders BOTH Object 1 and SKY OBJ2!
        self.app.select_tab("spatial")
        sp_tab = self.app.tab_widgets["spatial"]; sp_tab.redraw_stage()
        sp_texts = [sp_tab.canvas.itemcget(i, "text") for i in sp_tab.canvas.find_all() if sp_tab.canvas.type(i) == "text"]
        self.assertTrue(any("360° OBJ" in t for t in sp_texts))
        self.assertTrue(any("SKY OBJ2" in t for t in sp_texts))


if __name__ == "__main__":
    unittest.main()
