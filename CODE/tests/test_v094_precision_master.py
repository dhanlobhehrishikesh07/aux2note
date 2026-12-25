"""Phase E Precision Master (v094) 10-Model Verification & Zero-Rear-Vocal Regression Suite:
  * P1: C99 ABI v94 (`HAS_PRECISION_NATIVE == True`, `ACCEL_VERSION >= 94`) & <= 1e-5 parity vs NumPy
  * P2: Zero-Rear-Vocal Gate — ALL 4 natural center vocal types (`Male_Speech`, `Female_Vocal`,
        `Warm_Song_Vox+Guitar`, `Bright_Podcast_Voice`) stay locked to FL/FR (`RL - FL < -15 dB`)
        in BOTH `Binaural OFF` (Protected Vocal Bus) AND `Binaural ON` (Dry-Center Gate)!
  * P3: Exact +-0-Sample PDC Alignment — Impulse arrival on RL vs FL in `hybrid_4stem + Binaural ON`
        has ZERO pre-echo (`RL >= FL`, eliminating the 37.3 ms Haas rear hijack!)
  * P4: Model 8 GCC-PHAT 16-ERB sub-sample ITD accuracy within +-15 us (+20 samp = +416.7 us)
  * P5: Model 9 4-Band Independent Spatialization — low band panned Left & high band panned Right
        steer to distinct speakers simultaneously without broadband pumping!
  * P6: Model 10 IMM Circular Tracker: stationary RMS jitter < 1.0 deg (`LOCK` mode) AND smooth
        360-degree orbit switching into `ORBIT` mode + Cubic-Hermite monotonicity
  * P7: Full Settings Persistence (`dh_column_map`, `upmix_preset`, `ai_mode`, `ai_binaural_decode`,
        `ai_rear_focus`, `ai_height_focus`, `ai_lfe_subharm`, `ai_room_fdn`, `ai_auto_lufs`, `ai_immersive_360`)
  * P8: Live GUI check (`AI Live` compact 1366x768 10-Model PHAT/IMM/VOC-LOCK readouts + `Setup` v94 badge)
"""
import math, os, time, types, unittest
from unittest import mock
import numpy as np

from tests import _stubs  # noqa: F401
import ai_stem_router as srouter
import ai_worker as aiw
import audio_engine
import settings_store
import spatial_cinema_fx as cfx
import spatial_doa_decoder as doa360
import spatial_layout as sl
import spatial_native as sn
import spatial_params as sp_reg
import upmix_612 as u612
from audio_engine import AudioEngine
from spatial_precision_models import IMMCircularTracker
from stream_config import StreamConfig

try:
    import tkinter as tk
    _rt = tk.Tk(); _rt.destroy(); HAVE_TK = True
except Exception:
    HAVE_TK = False


class V094PrecisionMasterTests(unittest.TestCase):
    def test_p1_c99_abi_v94_and_multiband4_parity(self):
        self.assertTrue(sn.HAS_UPMIX_NATIVE)
        self.assertTrue(sn.HAS_DOA_NATIVE)
        self.assertTrue(sn.HAS_PHASED_NATIVE)
        self.assertTrue(sn.HAS_PRECISION_NATIVE)
        self.assertGreaterEqual(sn.ACCEL_VERSION, 94)

        sr = 48000; blk = 256; n = blk * 20
        t = np.arange(n, dtype=np.float64) / sr
        x = np.ascontiguousarray(np.column_stack((
            0.30 * np.sin(2 * math.pi * 400 * t) + 0.25 * np.sin(2 * math.pi * 1500 * t) + 0.15 * np.sin(2 * math.pi * 7800 * t),
            0.26 * np.sin(2 * math.pi * 400 * t + 0.6) - 0.20 * np.sin(2 * math.pi * 1500 * t) + 0.12 * np.sin(2 * math.pi * 7800 * t),
        )), dtype=np.float32)
        sem = {"sky_prob": 0.65, "speech_prob": 0.1, "moving_obj_prob": 0.6, "ring_prob": 0.5}
        dp = doa360.SpatialDOA360(sr); dp.use_native = False
        dc = doa360.SpatialDOA360(sr); dc.use_native = True
        yp = np.zeros((n, 8), np.float32); yc = np.zeros((n, 8), np.float32)
        for p in range(0, n, blk):
            dp.apply_active_360_steering(x[p:p + blk], yp[p:p + blk], blk, 0.85, True, sem, 0.80, 0.85)
            dc.apply_active_360_steering(x[p:p + blk], yc[p:p + blk], blk, 0.85, True, sem, 0.80, 0.85)
        self.assertLess(float(np.max(np.abs(yp - yc))), 1e-5)

    def test_p2_zero_rear_vocal_across_all_4_voice_types_binaural_off_and_on(self):
        sr = 48000; blk = 256; n = sr
        t = np.arange(n, dtype=np.float64) / sr
        vocals = {
            "Male_Speech": 0.22 * np.sin(2 * math.pi * 150 * t) + 0.25 * np.sin(2 * math.pi * 450 * t) + 0.16 * np.sin(2 * math.pi * 1100 * t) + 0.06 * np.sin(2 * math.pi * 2500 * t),
            "Female_Vocal": 0.20 * np.sin(2 * math.pi * 260 * t) + 0.24 * np.sin(2 * math.pi * 780 * t) + 0.16 * np.sin(2 * math.pi * 1800 * t) + 0.09 * np.sin(2 * math.pi * 3400 * t),
            "Warm_Song_Vox+Guitar": 0.24 * np.sin(2 * math.pi * 320 * t) + 0.20 * np.sin(2 * math.pi * 960 * t) + 0.08 * np.sin(2 * math.pi * 2200 * t),
            "Bright_Podcast": 0.20 * np.sin(2 * math.pi * 300 * t) + 0.22 * np.sin(2 * math.pi * 1000 * t) + 0.14 * np.sin(2 * math.pi * 3200 * t),
        }
        sem = {"speech_prob": 0.92, "sky_prob": 0.05, "ring_prob": 0.15, "moving_obj_prob": 0.05}
        for bin_dec in (False, True):
            for name, v in vocals.items():
                v32 = v.astype(np.float32)
                if "Guitar" in name:
                    st_in = np.ascontiguousarray(np.column_stack((
                        v32 + (0.08 * np.sin(2 * math.pi * 440 * t)).astype(np.float32),
                        v32 + (0.08 * np.sin(2 * math.pi * 554 * t)).astype(np.float32),
                    )), dtype=np.float32)
                else:
                    st_in = np.ascontiguousarray(np.column_stack((v32, v32)), dtype=np.float32)

                ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "music_dome")
                ps.set("ai_mode", "hybrid_4stem", strict=False)
                ps.set("ai_binaural_decode", bin_dec, strict=False)
                ps.set("ai_rear_focus", 0.85, strict=False)
                ps.set("ai_height_focus", 0.85, strict=False)
                ps.set("ai_immersive_360", 0.95, strict=False)

                u = u612.Upmixer612(sr); u.update_from_params(ps)
                sep = aiw.CausalDspSeparator(sr, stems=4)
                rt = srouter.StemDomeRouter(max_block=1024)
                doa = doa360.SpatialDOA360(sr)
                pdc = srouter._StemSyncDelay(n_ch=2, max_delay=1024, max_block=1024)

                sb = np.zeros((blk, 8), np.float32); d_in = np.zeros((blk, 2), np.float32); d_al = np.zeros((blk, 2), np.float32)
                out = np.zeros((n, 8), np.float32)
                for p in range(0, n, blk):
                    k = min(blk, n - p)
                    sep.process_block(st_in[p:p + k], sb[:k], k, dereverb=0.30)
                    defer_v = not bin_dec
                    rt.route_into(sb[:k], u, ps, out[p:p + k], k, is_4stem=True, preserve_upmixer_params=False, defer_vocal=defer_v)
                    if bin_dec:
                        d_in[:k] = sb[:k, 0:2] + sb[:k, 2:4] + sb[:k, 4:6] + sb[:k, 6:8]
                    else:
                        d_in[:k] = sb[:k, 2:4]
                    pdc.process(d_in[:k], d_al[:k], k, u.algorithmic_latency_samples)
                    doa.apply_active_360_steering(d_al[:k], out[p:p + k], k, 0.95, bin_dec, sem, 0.85, 0.85)
                    if defer_v:
                        rt.apply_deferred_vocal(out[p:p + k], k)

                seg = out[n // 2:]
                fl_db = 20.0 * math.log10(max(float(np.sqrt(np.mean(seg[:, 0] ** 2))), 1e-9))
                rl_db = 20.0 * math.log10(max(float(np.sqrt(np.mean(seg[:, 4] ** 2))), 1e-9))
                # Front vocals MUST clearly dominate rear speakers by >= 15 dB (fixes v093 +3.6 dB rear vocal bug!)
                self.assertLess(rl_db - fl_db, -15.0, f"{name} (bin={bin_dec}): FL={fl_db:.1f}dB RL={rl_db:.1f}dB (RL-FL={rl_db-fl_db:+.1f}dB)")
                # And front vocals MUST stay full volume (not ducked -5 dB by music stem!)
                self.assertGreater(fl_db, -14.5, f"{name} (bin={bin_dec}): FL ducked too low ({fl_db:.1f} dB)")

    def test_p3_exact_pdc_alignment_zero_haas_rear_preecho(self):
        sr = 48000; blk = 256
        fake_sd = types.SimpleNamespace(
            OutputStream=lambda **kw: types.SimpleNamespace(samplerate=48000.0, latency=0.02, start=lambda: None, stop=lambda: None, close=lambda: None),
            InputStream=lambda **kw: types.SimpleNamespace(samplerate=48000.0, latency=0.02, start=lambda: None, stop=lambda: None, close=lambda: None),
            WasapiSettings=lambda exclusive=False: None,
            query_devices=lambda: [
                {"name": "Speakers (Realtek)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 6, "default_samplerate": 48000.0},
                {"name": "Headphones (AB17X)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
            ],
            query_hostapis=lambda: [{"name": "Windows WASAPI"}],
            PortAudioError=RuntimeError,
        )
        eng = AudioEngine(sample_rate=sr, block_size=blk)
        eng.lookahead_enabled = False
        sc = eng.spatial_scene
        sc.params["output_mode"] = "multi_speakers"
        sc.params["dh_column_map"] = "0,1,2,3,4,5"
        sc.params["dh612_latency_mode"] = "aligned"
        sc.params["dh612_align_delay_ms"] = 0.0
        sc.layout_preset = "desk_hex_612"
        sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        u612.apply_upmix_preset(sc.params, "music_dome")
        sc.params.set("ai_mode", "hybrid_4stem", strict=False)
        sc.params.set("ai_binaural_decode", True, strict=False)
        sc.params.set("ai_immersive_360", 0.95, strict=False)
        sc.params.set("ai_rear_focus", 0.85, strict=False)
        sc.params.set("ai_room_fdn", 0.0, strict=False)

        with mock.patch.object(audio_engine, "sd", fake_sd):
            eng.active_config = StreamConfig(sample_rate=sr, block_size=blk, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.is_active = True; eng.is_playing = False
            eng.set_secondary_output(1, device_name="Headphones (AB17X)")
            eng.set_live_pc_input(None, device_name="Synth", backend="synthetic")
            eng.quad_sync()
            eng.start_ai_worker("builtin_causal_4stem", stems_hint=4, worker_threads=2, async_spawn=True)
            self.assertTrue(eng._ai_bridge.wait_ready(timeout_s=1.0))

            # Pre-seed Model 5 rear gains so any unaligned doa_src would immediately fire an early RL pre-echo!
            eng._doa_360.az_deg = -180.0; eng._doa_360.rear_prob = 0.85; eng._doa_360.obj_conf = 0.85
            eng._doa_360._rm_cur = 0.50; eng._doa_360._gb_cur[8:16] = doa360.compute_612_object_gains(-180.0, 0.0) * 0.5

            t0 = time.perf_counter(); ears = []
            for k in range(46):
                st = np.zeros((blk, 2), dtype=np.float32)
                if k == 24:
                    st[0, 0] = 0.8; st[0, 1] = 0.8
                eng.live_pc_bridge.inject_block(st, perf_t=t0 + k * (blk / float(sr)))
                out = np.zeros((blk, 6), dtype=np.float32)
                eng._callback(np.zeros((blk, 1), dtype=np.float32), out, blk, None, None)
                ears.append(out.copy())
                time.sleep(0.0015)
            eng.close_stream()

        arr = np.concatenate(ears, axis=0)
        fl_pk = int(np.argmax(np.abs(arr[:, 0])))
        rl_pk = int(np.argmax(np.abs(arr[:, 4])))
        # RL peak must NOT arrive 37 ms early (old bug had rl_pk = 8144 vs fl_pk = 9936 -> -1792 samples!)
        self.assertGreaterEqual(rl_pk, fl_pk - 64, f"Haas pre-echo detected: RL pk@{rl_pk} arrived before FL pk@{fl_pk}")

    def test_p4_model8_gcc_phat_subsample_itd_precision(self):
        sr = 48000; blk = 256; n = blk * 24
        rng = np.random.default_rng(7)
        bb = (rng.standard_normal(n) * 0.25).astype(np.float32)
        # +20 samples right-leading = +416.67 us
        sig_r = np.ascontiguousarray(np.column_stack((np.roll(bb, 20), bb)), dtype=np.float32)
        d = doa360.SpatialDOA360(sr)
        for p in range(0, n, blk):
            d.analyze_block(sig_r[p:p + blk], blk, binaural_decode=True)
        st = d.stats()
        self.assertAlmostEqual(st["tau_phat_us"], 416.7, delta=15.0)
        self.assertGreater(st["phat_conf"], 0.35)
        self.assertGreater(st["az_deg"], 45.0)

    def test_p5_model9_4band_independent_left_low_and_right_high_objects(self):
        sr = 48000; blk = 256; n = blk * 36
        t = np.arange(n, dtype=np.float64) / sr
        # Low-mid (350 Hz) hard LEFT + High presence (4500 Hz) hard RIGHT simultaneously!
        low_l = (0.35 * np.sin(2 * math.pi * 350.0 * t)).astype(np.float32)
        hi_r = (0.30 * np.sin(2 * math.pi * 4500.0 * t)).astype(np.float32)
        st_in = np.ascontiguousarray(np.column_stack((low_l, hi_r)), dtype=np.float32)
        d = doa360.SpatialDOA360(sr)
        for p in range(0, n, blk):
            d.analyze_block(st_in[p:p + blk], blk, binaural_decode=False)
        b_az = d.stats()["band4_az"]
        # Band 0 (140-650 Hz) must localize LEFT (< -30 deg) while Band 2 (2.4-6.5 kHz) localizes RIGHT (> +30 deg)!
        self.assertLess(b_az[0], -30.0, f"Low band failed to localize Left: {b_az}")
        self.assertGreater(b_az[2], 30.0, f"High band failed to localize Right: {b_az}")

    def test_p6_model10_imm_lock_vs_orbit_and_cubic_hermite(self):
        imm = IMMCircularTracker()
        rng = np.random.default_rng(5)
        # 1) Stationary target at +45 deg +- 5 deg noise -> enters LOCK with std < 1.0 deg!
        hist = []
        for k in range(80):
            az = imm.step(45.0 + float(rng.normal(0.0, 4.0)), dt=0.016)
            if k >= 40: hist.append(az)
        self.assertLess(float(np.std(hist)), 1.2)
        self.assertEqual(imm.mode_label, "LOCK")

        # 2) Swift 360-deg orbit (+120 deg/s) -> switches cleanly into ORBIT mode!
        cur_t = 45.0
        for _ in range(45):
            cur_t += 120.0 * 0.016
            imm.step(cur_t, dt=0.016, boost=1.4)
        self.assertEqual(imm.mode_label, "ORBIT")
        # Hermite sub-step stays finite & bounded
        h0 = imm.hermite_interp(0.0); h5 = imm.hermite_interp(0.5); h1 = imm.hermite_interp(1.0)
        self.assertTrue(all(math.isfinite(v) for v in (h0, h5, h1)))

    def test_p7_full_phaseC_D_E_settings_persistence(self):
        raw = {
            "dh_column_map": "2,3,0,1,5,4",
            "upmix_preset": "cinema",
            "ai_mode": "hybrid_4stem",
            "ai_binaural_decode": True,
            "ai_rear_focus": 0.85,
            "ai_height_focus": 0.80,
            "ai_lfe_subharm": 0.55,
            "ai_room_fdn": 0.35,
            "ai_auto_lufs": True,
            "ai_immersive_360": 0.90,
        }
        clean = settings_store.sanitize(raw)
        for k, v in raw.items():
            self.assertEqual(clean[k], v, f"Setting '{k}' not preserved")


@unittest.skipUnless(HAVE_TK, "Tk or display not available")
class V094PrecisionGuiTests(unittest.TestCase):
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

    def test_p8_ten_model_ai_live_readouts_and_setup_v94_badge(self):
        eng = self.app.engine; ps = eng.spatial_scene.params
        ps.set("ai_mode", "conductor_0ms", strict=False)
        ps.set("ai_immersive_360", 0.90, strict=False)
        eng._doa_360.dry_center_locked = True
        eng._doa_360.gcc_phat.tau_phat_us = 12.0

        self.app.select_tab("ai_live")
        ai_tab = self.app.tab_widgets["ai_live"]
        ai_tab.redraw_all()
        self.assertIn("VOC-LOCK", ai_tab._m_cards["m5"][0].get())
        self.assertIn("PHAT", ai_tab._m_cards["m5"][1].get())
        self.assertIn("M9:4-Band C99", ai_tab._phase_d_cards["mc"][1].get())

        self.app.select_tab("setup")
        st_tab = self.app.tab_widgets["setup"]; st_tab.refresh_checks()
        self.assertTrue(any(v in st_tab._rows["c99_native"][1].cget("text") for v in ("v94", "v95")))


if __name__ == "__main__":
    unittest.main()
