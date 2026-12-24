"""Phase C1 + C2 (v091) True 360° Immersive Object & YAMNet 521-Class ONNX Verification Suite."""
import math, os, tempfile, time, types, unittest
from unittest import mock
import numpy as np

from tests import _stubs  # noqa: F401
import ai_conductor as aic
import ai_model_registry as reg
import ai_worker as aiw
import audio_engine
import spatial_doa_decoder as doa360
import spatial_layout as sl
import spatial_params as sp_reg
import upmix_612 as u612
from audio_engine import AudioEngine
from stream_config import StreamConfig
from tools import fetch_ai_models

try:
    import tkinter as tk
    _rt = tk.Tk(); _rt.destroy(); HAVE_TK = True
except Exception:
    HAVE_TK = False


def _fake_sd_v91():
    class _St:
        def __init__(self, **kw):
            self.kw = dict(kw)
            self.samplerate = float(kw.get("samplerate", 48000))
            self.latency = 0.022
        def start(self): pass
        def stop(self): pass
        def close(self): pass
    return types.SimpleNamespace(
        OutputStream=_St, InputStream=_St, Stream=_St,
        WasapiSettings=lambda exclusive=False: types.SimpleNamespace(exclusive=exclusive),
        query_devices=lambda: [
            {"name": "Speakers (Realtek(R) Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 6, "default_samplerate": 48000.0},
            {"name": "Headphones (AB17X USB Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
        ],
        query_hostapis=lambda: [{"name": "Windows WASAPI"}],
        PortAudioError=RuntimeError,
    )


class PhaseCImmersiveCoreTests(unittest.TestCase):
    def test_c1_vbap_612_object_gains_cover_all_8_speakers_equal_power(self):
        # Front center -> FL/FR dominant, equal
        g_fc = doa360.compute_612_object_gains(0.0, 0.0)
        self.assertAlmostEqual(float(np.sum(g_fc ** 2)), 1.0, places=3)
        self.assertGreater(g_fc[0], 0.65); self.assertAlmostEqual(float(g_fc[0]), float(g_fc[1]), places=4)
        self.assertEqual(float(g_fc[4]), 0.0)

        # Direct Right (+90 deg) -> SR dominant
        g_sr = doa360.compute_612_object_gains(90.0, 0.0)
        self.assertEqual(int(np.argmax(g_sr)), 3)

        # Direct Left (-90 deg) -> SL dominant
        g_sl = doa360.compute_612_object_gains(-90.0, 0.0)
        self.assertEqual(int(np.argmax(g_sl)), 2)

        # Direct Back (180 deg) -> RL & RR dominant, FL/FR zero
        g_bk = doa360.compute_612_object_gains(180.0, 0.0)
        self.assertGreater(g_bk[4], 0.65); self.assertAlmostEqual(float(g_bk[4]), float(g_bk[5]), places=4)
        self.assertEqual(float(g_bk[0]), 0.0)

        # Overhead Sky (+45 deg) -> TL/TR carry > 75% power
        g_sky = doa360.compute_612_object_gains(0.0, 45.0)
        self.assertGreater(float(g_sky[6] ** 2 + g_sky[7] ** 2), 0.70)

    def test_c2_itd_and_ild_localize_left_vs_right(self):
        sr = 48000; blk = 256; n = blk * 30
        t = np.arange(n, dtype=np.float64) / sr
        tone = (0.35 * np.sin(2 * math.pi * 600.0 * t) + 0.20 * np.sin(2 * math.pi * 1100.0 * t)).astype(np.float32)

        # Right-leading ITD (20 samples ~ 0.42 ms) + slight R ILD -> positive az_deg (Right)
        d_r = doa360.SpatialDOA360(sr)
        sig_r = np.column_stack((np.roll(tone, 20) * 0.75, tone)).astype(np.float32)
        for p in range(0, n, blk):
            az_r, _, _, conf_r = d_r.analyze_block(sig_r[p:p + blk], blk, binaural_decode=True)
        self.assertGreater(az_r, 30.0)
        self.assertGreater(conf_r, 0.35)

        # Left-leading ITD + L ILD -> negative az_deg (Left)
        d_l = doa360.SpatialDOA360(sr)
        sig_l = np.column_stack((tone, np.roll(tone, 20) * 0.75)).astype(np.float32)
        for p in range(0, n, blk):
            az_l, _, _, conf_l = d_l.analyze_block(sig_l[p:p + blk], blk, binaural_decode=True)
        self.assertLess(az_l, -30.0)

    def test_c3_active_matrix_antiphase_steers_rear_and_ducks_front(self):
        sr = 48000; blk = 256; n = blk * 36
        t = np.arange(n, dtype=np.float64) / sr
        s = (0.35 * np.sin(2 * math.pi * 800.0 * t)).astype(np.float32)
        # Pure matrix rear (L = +s, R = -s)
        in_rear = np.column_stack((s, -s))
        d = doa360.SpatialDOA360(sr)
        out = np.zeros((n, 8), dtype=np.float32)
        for p in range(0, n, blk):
            # Seed out with front-heavy audio to prove front ducking + rear routing
            out[p:p + blk, 0] = in_rear[p:p + blk, 0] * 0.4
            out[p:p + blk, 1] = in_rear[p:p + blk, 1] * 0.4
            d.apply_active_360_steering(in_rear[p:p + blk], out[p:p + blk], blk, strength=0.9, binaural_decode=False)
        st = d.stats()
        self.assertGreater(st["rear_prob"], 0.75)
        self.assertGreater(abs(st["az_deg"]), 110.0)
        fl_rms = float(np.sqrt(np.mean(out[n // 2:, 0] ** 2)))
        rl_rms = float(np.sqrt(np.mean(out[n // 2:, 4] ** 2)))
        self.assertGreater(rl_rms, fl_rms * 1.5, f"Expected RL ({rl_rms:.3f}) > 1.5*FL ({fl_rms:.3f})")

    def test_c4_binaural_pinna_front_vs_back_and_semantic_sky_elevation(self):
        sr = 48000; blk = 256; n = blk * 40
        t = np.arange(n, dtype=np.float64) / sr
        d = doa360.SpatialDOA360(sr)

        # First 20 blocks: bright front binaural voice (strong 3 kHz presence)
        front_v = (0.25 * np.sin(2 * math.pi * 900 * t) + 0.35 * np.sin(2 * math.pi * 3200 * t)).astype(np.float32)
        for k in range(20):
            seg = np.column_stack((front_v[k * blk:(k + 1) * blk], front_v[k * blk:(k + 1) * blk]))
            az_f, _, rp_f, _ = d.analyze_block(seg, blk, binaural_decode=True)

        # Next 20 blocks: pinna-darkened rear binaural voice (2-5 kHz scooped, warm 800 Hz + mild decorrelation)
        back_l = (0.35 * np.sin(2 * math.pi * 800 * t) + 0.05 * np.sin(2 * math.pi * 3200 * t)).astype(np.float32)
        back_r = (0.35 * np.sin(2 * math.pi * 800 * t + 0.45) + 0.05 * np.sin(2 * math.pi * 3200 * t)).astype(np.float32)
        for k in range(20, 40):
            seg = np.column_stack((back_l[k * blk:(k + 1) * blk], back_r[k * blk:(k + 1) * blk]))
            az_b, _, rp_b, _ = d.analyze_block(seg, blk, binaural_decode=True)

        self.assertGreater(rp_b, rp_f + 0.25)
        self.assertGreater(abs(az_b), 75.0)

        # Semantic Sky prior (Rain/Aircraft detected by YAMNet) lifts elevation into overhead canopy!
        for k in range(25):
            seg = np.column_stack((front_v[k * blk:(k + 1) * blk], front_v[k * blk:(k + 1) * blk]))
            _, el_sky, _, _ = d.analyze_block(seg, blk, binaural_decode=True, sem_priors={"sky_prob": 0.92, "speech_prob": 0.0, "moving_obj_prob": 0.8})
        self.assertGreater(el_sky, 25.0)

    def test_c6_yamnet_521_ontology_and_conductor_integration(self):
        names = aic.load_yamnet_class_map("")
        self.assertEqual(len(names), 521)
        masks = aic.build_yamnet_zone_masks(names)
        for k in ("sky", "sub", "ring", "moving", "speech"):
            self.assertGreater(len(masks[k]), 0, f"Empty zone mask for {k}")

        # Rain + Propeller aircraft -> strong sky + moving
        sc_sky = np.zeros(521, dtype=np.float32)
        sc_sky[282] = 0.85  # Rain
        sc_sky[331] = 0.72  # Propeller
        res_sky = aic.classify_yamnet_scores_612(sc_sky, names, masks)
        self.assertGreater(res_sky["sky"], 0.80)
        self.assertGreater(res_sky["moving"], 0.70)
        self.assertEqual(res_sky["top_events"][0][0], "Rain")

        # Explosion + Thunder -> strong sub + sky
        sc_exp = np.zeros(521, dtype=np.float32)
        sc_exp[420] = 0.90  # Explosion
        sc_exp[280] = 0.65  # Thunder
        res_exp = aic.classify_yamnet_scores_612(sc_exp, names, masks)
        self.assertGreater(res_exp["sub"], 0.85)
        self.assertGreater(res_exp["sky"], 0.60)

        # Verify AISceneConductor fuses a mock YAMNet wrapper cleanly
        cond = aic.AISceneConductor(sample_rate=48000)
        fake_yam = types.SimpleNamespace(infer=lambda buf: res_sky)
        cond._yamnet_onnx = fake_yam
        cond.semantic_backend = "yamnet_521_onnx"
        f512 = (0.25 * np.sin(2 * math.pi * 1000 * np.arange(512) / 16000.0)).astype(np.float32)
        for _ in range(18):
            cond.process_frame_16k(f512)
        st = cond.status_dict()
        self.assertEqual(st["semantic_backend"], "yamnet_521_onnx")
        self.assertGreater(st["sky_prob"], 0.50)
        self.assertGreater(st["moving_obj_prob"], 0.45)
        self.assertIn("Rain", st["top_event_str"])

    def test_c7_model_fetcher_catalog_and_registry_exclusions(self):
        fns = [c["filename"] for c in fetch_ai_models.CATALOG]
        self.assertIn("silero_vad_v5.onnx", fns)
        self.assertIn("yamnet.onnx", fns)
        self.assertIn("yamnet_class_map.csv", fns)

        with tempfile.TemporaryDirectory() as td:
            for fn in ("silero_vad_v5.onnx", "yamnet.onnx", "custom_sep.onnx"):
                with open(os.path.join(td, fn), "wb") as fh:
                    fh.write(b"0" * 16)
            models = reg.discover_models(models_dir=td)
            ids = {m["id"] for m in models}
            self.assertIn("onnx:custom_sep", ids)
            self.assertNotIn("onnx:yamnet", ids)
            self.assertNotIn("onnx:silero_vad_v5", ids)

    def test_c8_engine_live_612_phaseC_hybrid_4stem_and_binaural_360(self):
        sr = 48000; blk = 256
        fake_sd = _fake_sd_v91()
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
        sc.params.set("ai_mode", "hybrid_4stem", strict=False)
        sc.params.set("ai_immersive_360", 0.85, strict=False)
        sc.params.set("ai_binaural_decode", True, strict=False)

        with mock.patch.object(audio_engine, "sd", fake_sd):
            eng.active_config = StreamConfig(sample_rate=sr, block_size=blk, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.is_active = True; eng.is_playing = False
            eng.set_secondary_output(1, device_name="Headphones (AB17X USB Audio)")
            eng.set_live_pc_input(None, device_name="Synthetic", backend="synthetic")
            eng.quad_sync()
            eng.start_ai_worker("builtin_causal_4stem", stems_hint=4, worker_threads=2, async_spawn=True)
            self.assertTrue(eng._ai_bridge.wait_ready(timeout_s=1.0))

            t0 = time.perf_counter()
            ears = []
            for k in range(44):
                tt = (np.arange(blk) + k * blk) / float(sr)
                # Circling matrix/panned tone
                pan = math.sin(2.0 * math.pi * (k / 44.0))
                s_base = 0.35 * np.sin(2 * math.pi * 750.0 * tt)
                st = np.column_stack((s_base * (0.6 - 0.4 * pan), s_base * (0.6 + 0.4 * pan))).astype(np.float32)
                eng.live_pc_bridge.inject_block(st, perf_t=t0 + k * (blk / float(sr)))
                out = np.zeros((blk, 6), dtype=np.float32)
                eng._callback(np.zeros((blk, 1), dtype=np.float32), out, blk, None, None)
                ears.append(out.copy())
                time.sleep(0.0015)

            doa = eng.spatial_doa_stats()
            ws = eng.ai_worker_stats()
            eng.close_stream()

        arr = np.concatenate(ears, axis=0)
        self.assertTrue(np.all(np.isfinite(arr)))
        self.assertEqual(ws["state"], "LOCKED")
        self.assertEqual(doa["mode"], "binaural_360")
        self.assertGreater(len(doa["trail"]), 3)


@unittest.skipUnless(HAVE_TK, "Tk or display not available")
class PhaseCGuiTests(unittest.TestCase):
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

    def test_c9_ai_live_and_3d_stage_phaseC_controls_and_moving_object(self):
        eng = self.app.engine
        ps = eng.spatial_scene.params
        ps.set("ai_mode", "conductor_0ms", strict=False)
        ps.set("ai_immersive_360", 0.80, strict=False)

        # Feed moving object state into DOA tracker
        eng._doa_360.az_deg = 135.0; eng._doa_360.elev_deg = 25.0; eng._doa_360.obj_conf = 0.85
        eng._doa_360.trail.append((90.0, 10.0, 0.7)); eng._doa_360.trail.append((135.0, 25.0, 0.85))
        eng._ai_conductor.top_events = [("Rain", 0.82), ("Thunder", 0.51)]

        # AI Live tab: 12 sliders + Binaural toggle + YAMNet top event + 360 OBJ radar
        self.app.select_tab("ai_live")
        ai_tab = self.app.tab_widgets["ai_live"]
        self.assertIn("ai_immersive_360", ai_tab.vars)
        self.assertEqual(len(ai_tab.vars), 12)
        ai_tab.binaural_var.set(True); ai_tab._on_binaural_toggle()
        self.assertTrue(bool(ps["ai_binaural_decode"]))
        ai_tab.redraw_all()
        self.assertIn("Rain 82%", ai_tab._m_cards["m2"][0].get())
        dome_texts = [ai_tab.dome_canvas.itemcget(i, "text") for i in ai_tab.dome_canvas.find_all() if ai_tab.dome_canvas.type(i) == "text"]
        self.assertTrue(any("360° OBJ" in t for t in dome_texts))

        # 3D Stage tab: renders live moving 360° OBJ orb
        self.app.select_tab("spatial")
        sp_tab = self.app.tab_widgets["spatial"]; sp_tab.redraw_stage()
        sp_texts = [sp_tab.canvas.itemcget(i, "text") for i in sp_tab.canvas.find_all() if sp_tab.canvas.type(i) == "text"]
        self.assertTrue(any("360° OBJ" in t for t in sp_texts))


if __name__ == "__main__":
    unittest.main()
