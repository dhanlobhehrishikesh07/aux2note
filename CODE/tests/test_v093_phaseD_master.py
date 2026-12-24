"""Phase D Master (v093) 7-Model Verification Suite."""
import math, os, time, types, unittest
import numpy as np

from tests import _stubs  # noqa: F401
import ai_worker as aiw
import live_pc_input as lpc
import spatial_cinema_fx as cfx
import spatial_doa_decoder as doa360
import spatial_native as sn

try:
    import tkinter as tk
    _rt = tk.Tk(); _rt.destroy(); HAVE_TK = True
except Exception:
    HAVE_TK = False


class V093PhaseDMasterTests(unittest.TestCase):
    def test_d1_c99_v93_abi_and_all_3_kernels_parity(self):
        self.assertTrue(sn.HAS_UPMIX_NATIVE)
        self.assertTrue(sn.HAS_DOA_NATIVE)
        self.assertTrue(sn.HAS_PHASED_NATIVE)
        self.assertGreaterEqual(sn.ACCEL_VERSION, 93)

        sr = 48000; blk = 256; n = blk * 20
        t = np.arange(n, dtype=np.float64) / sr
        x = np.ascontiguousarray(np.column_stack((
            0.35 * np.sin(2 * math.pi * 80 * t) + 0.25 * np.sin(2 * math.pi * 700 * t) + 0.16 * np.sin(2 * math.pi * 7800 * t),
            0.35 * np.sin(2 * math.pi * 80 * t) + 0.20 * np.sin(2 * math.pi * 700 * t + 0.6) - 0.16 * np.sin(2 * math.pi * 7800 * t),
        )), dtype=np.float32)
        sem = {"sky_prob": 0.72, "speech_prob": 0.10, "moving_obj_prob": 0.60, "ring_prob": 0.55}

        dp = doa360.SpatialDOA360(sr); dp.use_native = False
        dc = doa360.SpatialDOA360(sr); dc.use_native = True
        yp = np.zeros((n, 8), np.float32); yc = np.zeros((n, 8), np.float32)
        for p in range(0, n, blk):
            dp.apply_active_360_steering(x[p:p + blk], yp[p:p + blk], blk, 0.85, True, sem, 0.80, 0.85)
            dc.apply_active_360_steering(x[p:p + blk], yc[p:p + blk], blk, 0.85, True, sem, 0.80, 0.85)
        self.assertLess(float(np.max(np.abs(yp - yc))), 1e-5)

        lp = cfx.CinemaLFESubHarmonic(sr); lp.use_native = False
        lc = cfx.CinemaLFESubHarmonic(sr); lc.use_native = True
        sp_l = np.zeros(n, np.float32); sc_l = np.zeros(n, np.float32)
        for p in range(0, n, blk):
            lp.process_add_sub(yc[p:p + blk], sp_l[p:p + blk], blk, 0.70, 0.85, 0.0)
            lc.process_add_sub(yc[p:p + blk], sc_l[p:p + blk], blk, 0.70, 0.85, 0.0)
        self.assertLess(float(np.max(np.abs(sp_l - sc_l))), 1e-5)

        fp = cfx.AdaptiveRoomFDN612(sr); fp.use_native = False
        fc = cfx.AdaptiveRoomFDN612(sr); fc.use_native = True
        rp = yc.copy(); rc = yc.copy()
        for p in range(0, n, blk):
            fp.process_inplace(rp[p:p + blk], blk, 0.45, sem)
            fc.process_inplace(rc[p:p + blk], blk, 0.45, sem)
        self.assertLess(float(np.max(np.abs(rp - rc))), 1e-5)

    def test_d2_model6_lfe_synthesizes_40hz_suboctave_and_ducks_on_speech(self):
        sr = 48000; blk = 256; n = blk * 40
        t = np.arange(n, dtype=np.float64) / sr
        in8 = np.zeros((n, 8), np.float32)
        in8[:, 0] = (0.40 * np.sin(2 * math.pi * 80.0 * t)).astype(np.float32)
        in8[:, 1] = in8[:, 0]

        lfe_imp = cfx.CinemaLFESubHarmonic(sr); lfe_sp = cfx.CinemaLFESubHarmonic(sr)
        sub_imp = np.zeros(n, np.float32); sub_sp = np.zeros(n, np.float32)
        for p in range(0, n, blk):
            lfe_imp.process_add_sub(in8[p:p + blk], sub_imp[p:p + blk], blk, amount=0.80, sub_impact_prob=0.95, speech_prob=0.0)
            lfe_sp.process_add_sub(in8[p:p + blk], sub_sp[p:p + blk], blk, amount=0.80, sub_impact_prob=0.0, speech_prob=1.0)

        seg = sub_imp[4096:]
        X = np.abs(np.fft.rfft(seg)); fr = np.fft.rfftfreq(len(seg), 1.0 / sr)
        pk_hz = float(fr[int(np.argmax(X))])
        self.assertGreater(pk_hz, 25.0); self.assertLess(pk_hz, 55.0)
        rms_imp = float(np.sqrt(np.mean(seg ** 2)))
        rms_sp = float(np.sqrt(np.mean(sub_sp[4096:] ** 2)))
        self.assertGreater(rms_imp, 0.15)
        self.assertGreater(rms_imp, rms_sp * 2.5)

    def test_d3_model7_adaptive_fdn8_morphs_scenes_and_produces_8ch_diffuse_tail(self):
        sr = 48000; blk = 256
        fdn = cfx.AdaptiveRoomFDN612(sr)
        buf = np.zeros((blk, 8), np.float32)
        for _ in range(45):
            buf.fill(0.0); buf[0, 0] = 0.5
            fdn.process_inplace(buf, blk, amount=0.50, sem_priors={"speech_prob": 0.90, "sky_prob": 0.05, "ring_prob": 0.1})
        self.assertEqual(fdn.scene_name, "STUDIO")
        self.assertLess(fdn.rt60_s, 0.35)

        for _ in range(45):
            buf.fill(0.0); buf[0, 6] = 0.5; buf[0, 7] = 0.5
            fdn.process_inplace(buf, blk, amount=0.60, sem_priors={"speech_prob": 0.0, "sky_prob": 0.85, "ring_prob": 0.5})
        self.assertEqual(fdn.scene_name, "SKY DOME")
        self.assertGreater(fdn.rt60_s, 0.85)
        tail_accum = np.zeros(8, dtype=np.float64)
        for _ in range(24):
            buf.fill(0.0)
            fdn.process_inplace(buf, blk, amount=0.60, sem_priors={"speech_prob": 0.0, "sky_prob": 0.85, "ring_prob": 0.5})
            tail_accum += np.sum(buf * buf, axis=0)
        for ch in range(8):
            self.assertGreater(float(tail_accum[ch]), 1e-6, f"FDN8 ch {ch} missing diffuse tail")

    def test_d4_model5_v2_dirac_diffuseness_and_3_simultaneous_objects(self):
        sr = 48000; blk = 256; n = blk * 36
        t = np.arange(n, dtype=np.float64) / sr
        d = doa360.SpatialDOA360(sr)
        coh_s = (0.3 * np.sin(2 * math.pi * 800 * t)).astype(np.float32)
        for k in range(20):
            seg = np.column_stack((coh_s[k * blk:(k + 1) * blk], coh_s[k * blk:(k + 1) * blk]))
            d.analyze_block(seg, blk, binaural_decode=True, sem_priors={"sky_prob": 0.0, "speech_prob": 0.2})
        psi_coh = d.stats()["mean_diffuseness"]

        rng = np.random.default_rng(9)
        nz = (rng.standard_normal((n, 2)) * 0.25).astype(np.float32)
        for k in range(32):
            d.analyze_block(nz[k * blk:(k + 1) * blk], blk, binaural_decode=True, sem_priors={"sky_prob": 0.88, "speech_prob": 0.0, "ring_prob": 0.8, "moving_obj_prob": 0.7})
        st = d.stats()
        self.assertLess(psi_coh, 0.20)
        self.assertGreater(st["mean_diffuseness"], psi_coh + 0.25)
        self.assertGreater(st["obj3_conf"], 0.45)
        self.assertGreater(st["elev3_deg"], 30.0)
        self.assertGreater(len(st["trail3"]), 3)

    def test_d5_model3_multiscale_hpr_unity_reconstruction(self):
        sr = 48000; blk = 512; n = blk * 24
        t = np.arange(n, dtype=np.float64) / sr
        s = (0.25 * np.sin(2 * math.pi * 70 * t) + 0.25 * np.sin(2 * math.pi * 1000 * t) + 0.15 * np.sin(2 * math.pi * 4200 * t)).astype(np.float32)
        in_st = np.column_stack((s, 0.8 * s))
        sep = aiw.CausalDspSeparator(sr, stems=4)
        out = np.zeros((n, 8), np.float32)
        for p in range(0, n, blk):
            sep.process_block(in_st[p:p + blk], out[p:p + blk], blk, dereverb=0.0)
        sum_l = out[4096:, 0] + out[4096:, 2] + out[4096:, 4] + out[4096:, 6]
        rms_in = float(np.sqrt(np.mean(in_st[4096:, 0] ** 2)))
        rms_sum = float(np.sqrt(np.mean(sum_l ** 2)))
        self.assertAlmostEqual(rms_sum / rms_in, 1.0, delta=0.05)

    def test_d6_auto_lufs_boosts_quiet_signal_and_freezes_on_silence(self):
        sr = 48000; blk = 256
        bridge = lpc.LivePCInputBridge(sample_rate=sr, block_size=blk, device_name="Synth", backend="synthetic")
        bridge.start()
        bridge.set_auto_lufs(True, target_db=-16.0)
        t = np.arange(blk * 120, dtype=np.float64) / sr
        quiet = (0.04 * np.sin(2 * math.pi * 600 * t)).astype(np.float32)
        out = np.zeros((blk, 2), np.float32)
        t0 = time.perf_counter()
        for k in range(120):
            seg = np.column_stack((quiet[k * blk:(k + 1) * blk], quiet[k * blk:(k + 1) * blk]))
            bridge.inject_block(seg, perf_t=t0 + k * (blk / float(sr)))
            bridge.pull(out, blk, perf_t=t0 + k * (blk / float(sr)))
        st_active = bridge.stats()
        self.assertTrue(st_active["auto_lufs"])
        self.assertGreater(st_active["auto_gain_db"], 8.0)
        rms_after = float(np.sqrt(np.mean(out ** 2)))
        self.assertGreater(rms_after, 0.08)

        # Drain the 36 ms ring (~8 blocks) so pure silence reaches pull(), then confirm gain freezes!
        zero = np.zeros((blk, 2), np.float32)
        for k in range(120, 132):
            bridge.inject_block(zero, perf_t=t0 + k * (blk / float(sr)))
            bridge.pull(out, blk, perf_t=t0 + k * (blk / float(sr)))
        g_before_sil = bridge.auto_gain_db
        for k in range(132, 165):
            bridge.inject_block(zero, perf_t=t0 + k * (blk / float(sr)))
            bridge.pull(out, blk, perf_t=t0 + k * (blk / float(sr)))
        self.assertAlmostEqual(bridge.auto_gain_db, g_before_sil, places=3)
        bridge.stop()

    def test_d7_combined_core0_phaseD_c99_latency_budget(self):
        sr = 48000; blk = 256
        t = np.arange(blk, dtype=np.float64) / sr
        x = np.ascontiguousarray(np.column_stack((0.3 * np.sin(2 * math.pi * 650 * t), 0.25 * np.sin(2 * math.pi * 650 * t + 0.5))), dtype=np.float32)
        yb = np.zeros((blk, 8), np.float32); sb = np.zeros(blk, np.float32)
        sem = {"sky_prob": 0.65, "speech_prob": 0.1, "moving_obj_prob": 0.5, "ring_prob": 0.5}
        drt = doa360.SpatialDOA360(sr); drt.use_native = True; drt.start()
        lfe = cfx.CinemaLFESubHarmonic(sr); lfe.use_native = True
        fdn = cfx.AdaptiveRoomFDN612(sr); fdn.use_native = True
        try:
            for _ in range(20):
                drt.apply_active_360_steering(x, yb, blk, 0.85, True, sem, 0.80, 0.85)
                lfe.process_add_sub(yb, sb, blk, 0.50, 0.70, 0.1)
                fdn.process_inplace(yb, blk, 0.35, sem)
            t0 = time.perf_counter()
            N = 300
            for _ in range(N):
                drt.apply_active_360_steering(x, yb, blk, 0.85, True, sem, 0.80, 0.85)
                lfe.process_add_sub(yb, sb, blk, 0.50, 0.70, 0.1)
                fdn.process_inplace(yb, blk, 0.35, sem)
            avg_ms = (time.perf_counter() - t0) * 1000.0 / N
            self.assertLess(avg_ms, 1.20, f"Combined Phase D Core 0 too slow: {avg_ms:.3f} ms")
        finally:
            drt.stop()


@unittest.skipUnless(HAVE_TK, "Tk or display not available")
class V093PhaseDGuiTests(unittest.TestCase):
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

    def test_d8_seven_model_gui_phaseD_cards_controls_and_3obj_stage(self):
        eng = self.app.engine; ps = eng.spatial_scene.params
        ps.set("ai_mode", "conductor_0ms", strict=False)
        ps.set("ai_immersive_360", 0.90, strict=False)
        ps.set("ai_lfe_subharm", 0.65, strict=False)
        ps.set("ai_room_fdn", 0.40, strict=False)

        eng._doa_360.az_deg = -140.0; eng._doa_360.elev_deg = 10.0; eng._doa_360.obj_conf = 0.85
        eng._doa_360.az2_deg = 150.0; eng._doa_360.elev2_deg = 15.0; eng._doa_360.obj2_conf = 0.75
        eng._doa_360.az3_deg = 45.0; eng._doa_360.elev3_deg = 42.0; eng._doa_360.obj3_conf = 0.82
        eng._room_fdn.scene_name = "SKY DOME"; eng._room_fdn.rt60_s = 1.05; eng._room_fdn.wet_level = 0.14
        eng._cinema_lfe.active_drive = 0.72; eng._cinema_lfe.sub_harm_peak = 0.38

        self.app.select_tab("ai_live")
        ai_tab = self.app.tab_widgets["ai_live"]
        self.assertEqual(len(ai_tab._m_cards), 5)
        self.assertEqual(len(ai_tab._phase_d_cards), 3)
        self.assertIn("m6", ai_tab._phase_d_cards)
        self.assertIn("m7", ai_tab._phase_d_cards)
        self.assertIn("mc", ai_tab._phase_d_cards)

        ai_tab.phase_d_vars["ai_auto_lufs"].set(True); ai_tab._on_auto_lufs_toggle()
        self.assertTrue(bool(ps["ai_auto_lufs"]))
        atab = self.app.tab_widgets["audio"]
        self.assertTrue(bool(atab._lpc_lufs_var.get()))

        ai_tab.redraw_all()
        self.assertIn("Drive 0.72", ai_tab._phase_d_cards["m6"][0].get())
        self.assertIn("SKY DOME", ai_tab._phase_d_cards["m7"][0].get())
        self.assertIn("C0:", ai_tab._phase_d_cards["mc"][0].get())

        self.app.select_tab("spatial")
        sp_tab = self.app.tab_widgets["spatial"]; sp_tab.redraw_stage()
        sp_texts = [sp_tab.canvas.itemcget(i, "text") for i in sp_tab.canvas.find_all() if sp_tab.canvas.type(i) == "text"]
        self.assertTrue(any("360° OBJ" in t for t in sp_texts))
        self.assertTrue(any("OBJ2" in t for t in sp_texts))
        self.assertTrue(any("SKY FLYBY OBJ3" in t for t in sp_texts))


if __name__ == "__main__":
    unittest.main()
