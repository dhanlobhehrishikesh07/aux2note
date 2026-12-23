"""Phase B Pro (v088) Complete Verification Suite (B-F1..B-F16 + Setup & AI Live 9-Tab GUI)."""
import math, os, time, types, unittest
from unittest import mock
import numpy as np

from tests import _stubs  # noqa: F401
import ai_conductor as aic, ai_stem_router as srouter, ai_worker as aiw
import audio_engine, dual_output as do, live_pc_input as lpc
import spatial_layout as sl, spatial_params as sp_reg, upmix_612 as u612
from audio_engine import AudioEngine
from stream_config import StreamConfig
from track import Track

try:
    import tkinter as tk
    _r = tk.Tk(); _r.destroy(); HAVE_TK = True
except Exception:
    HAVE_TK = False


def _fake_sd():
    class _St:
        def __init__(self, **kw): self.kw = dict(kw); self.samplerate = 48000.0; self.latency = 0.012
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
        query_hostapis=lambda: [{"name": "Windows WASAPI"}], PortAudioError=RuntimeError,
    )


class PhaseBProCoreTests(unittest.TestCase):
    def test_bf4_zero_flam_512_sample_vocal_vs_music_alignment(self):
        sr = 48000; n = 4096; stems = np.zeros((n, 8), dtype=np.float32)
        stems[1000, 0] = stems[1000, 1] = 0.5; stems[1000, 2] = stems[1000, 3] = 0.5
        ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "music_dome")
        ps.set("upmix_haas_ms", 0.0, strict=False); ps.set("upmix_room_er", 0.0, strict=False)
        u = u612.Upmixer612(sr); router = srouter.StemDomeRouter(max_block=n); out = np.zeros((n, 8), dtype=np.float32)
        router.route_into(stems, u, ps, out, n, is_4stem=False)
        fl = np.abs(out[:, 0])
        self.assertLess(float(np.max(fl[900:1200])), 1e-4)
        self.assertLessEqual(abs(int(np.argmax(fl)) - 1512), 2)

    def test_bf6_conductor_deltas_preserved_in_hybrid_mode_and_bf8_true_blend(self):
        sr = 48000; n = 2048; t = np.arange(n, dtype=np.float64) / sr; stems = np.zeros((n, 8), dtype=np.float32)
        stems[:, 0] = stems[:, 1] = (0.3 * np.sin(2 * math.pi * 1000 * t)).astype(np.float32)
        stems[:, 2] = stems[:, 3] = (0.3 * np.sin(2 * math.pi * 400 * t)).astype(np.float32)
        ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "cinema")
        u = u612.Upmixer612(sr); u.update_from_params(ps); u.height_lift = 0.92
        router = srouter.StemDomeRouter(max_block=n); out = np.zeros((n, 8), dtype=np.float32)
        router.route_into(stems, u, ps, out, n, is_4stem=False, preserve_upmixer_params=True)
        self.assertGreaterEqual(u.height_lift, 0.92)
        ps.set("ai_blend", 0.0, strict=False); router.reset()
        router.route_into(stems, u, ps, out, n, is_4stem=False, preserve_upmixer_params=False)
        self.assertEqual(router.vocal_peak, 0.0); self.assertGreater(router.music_peak, 0.3)

    def test_bf5_bf7_bf14_ai_runs_when_upmix_off_and_semantic_sub_boosts_sub(self):
        sr = 48000; blk = 256; t = np.arange(blk * 16, dtype=np.float64) / sr
        st = np.column_stack((0.35 * np.sin(2 * math.pi * 60 * t) + 0.25 * np.sin(2 * math.pi * 900 * t),
                              0.35 * np.sin(2 * math.pi * 60 * t) + 0.25 * np.sin(2 * math.pi * 900 * t))).astype(np.float32)
        tr = Track("SubSong", sr); tr.load_from_array(st, 0); tr.spatial.enabled = False
        eng = AudioEngine(sample_rate=sr, block_size=blk); eng.lookahead_enabled = False
        sc = eng.spatial_scene; sc.params["output_mode"] = "multi_speakers"; sc.params["dh_column_map"] = "0,1,2,3,4,5"
        sc.params["dh612_latency_mode"] = "aligned"; sc.params["dh612_align_delay_ms"] = 0.0
        sc.params["dh_sub_tap_db"] = -6.0; sc.params["ai_semantic_sub"] = 1.0
        sc.layout_preset = "desk_hex_612"; sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        sc.params.set("upmix_preset", "off", strict=False); sc.params.set("ai_mode", "conductor_0ms", strict=False)
        eng.add_track(tr)
        with mock.patch.object(audio_engine, "sd", _fake_sd()):
            eng.active_config = StreamConfig(sample_rate=sr, block_size=blk, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.is_active = True; eng.set_secondary_output(1, device_name="AB17X"); eng.quad_sync(); eng.play()
            eng._height_smooth.reset(1.0); eng._master_smooth.reset(1.0); eng._play_smooth.reset(1.0)
            eng._ai_conductor.sub_boost_db = 0.0
            for _ in range(4): eng._callback(np.zeros((blk, 1), dtype=np.float32), np.zeros((blk, 6), dtype=np.float32), blk, None, None)
            pk_lo = eng.sub_peak
            eng._ai_conductor.sub_boost_db = 3.0
            for _ in range(4): eng._callback(np.zeros((blk, 1), dtype=np.float32), np.zeros((blk, 6), dtype=np.float32), blk, None, None)
            pk_hi = eng.sub_peak
            eng.close_stream()
        self.assertGreater(pk_hi, pk_lo * 1.25)

    def test_bf9_bf10_bf15_async_worker_2hop_cushion_and_soft_usb_underrun(self):
        ring = do.DriftCompensatedRing(48000.0, target_ms=28.0); ring.prime_silence(); ring._r = float(ring._w)
        ring.pull(np.zeros((256, 2), dtype=np.float32), 256, perf_t=1.0)
        self.assertEqual(ring.underruns, 1); self.assertTrue(ring._primed)

        sr = 48000; blk = 256; bridge = aiw.AIStemBridge(sample_rate=sr, max_block=1024)
        bridge.start(model_id="builtin_causal_2stem", stems_hint=2, worker_threads=1, async_spawn=True)
        try:
            self.assertTrue(bridge.wait_ready(timeout_s=5.0))
            self.assertEqual(bridge.stats()["state"], "PRIMING")
            t = np.arange(blk * 45, dtype=np.float64) / sr
            st_in = np.column_stack((0.3 * np.sin(2 * math.pi * 1000 * t), 0.3 * np.sin(2 * math.pi * 1000 * t))).astype(np.float32)
            out8 = np.zeros((blk, 8), dtype=np.float32); locked = 0
            for k in range(45):
                if bridge.process_block(st_in[k * blk:(k + 1) * blk], out8, blk, dereverb=0.4): locked += 1
                time.sleep(0.004)
            st1 = bridge.stats()
            self.assertGreater(locked, 5); self.assertEqual(st1["state"], "LOCKED"); self.assertEqual(st1["fallbacks"], 0)
        finally: bridge.stop()

    def test_bf11_feedback_blocked_on_stereo_mix_and_ab17x_loopback(self):
        self.assertFalse(lpc.validate_live_pc_source("Stereo Mix (Realtek HD Audio)", primary_out_name="Speakers (Realtek(R) Audio)")[0])
        self.assertFalse(lpc.validate_live_pc_source("Headphones (AB17X USB Audio) [Loopback]", primary_out_name="Speakers (Realtek(R) Audio)")[0])
        self.assertTrue(lpc.validate_live_pc_source("CABLE Output (VB-Audio Virtual Cable)", primary_out_name="Speakers (Realtek(R) Audio)", usb_out_name="Headphones (AB17X USB Audio)")[0])

    def test_bf16_optimized_numpy_vs_c99_parity_and_conductor_32band_viz(self):
        sr = 48000; n = 12288; rng = np.random.default_rng(11); x = (rng.standard_normal((n, 2)) * 0.25).astype(np.float32)
        ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "cinema")
        u_py = u612.Upmixer612(sr); u_py.use_native = False; u_py.update_from_params(ps)
        u_c = u612.Upmixer612(sr); u_c.use_native = True; u_c.update_from_params(ps)
        yp = np.zeros((n, 8), dtype=np.float32); yc = np.zeros((n, 8), dtype=np.float32)
        for p in range(0, n, 256):
            k = min(256, n - p); u_py.process_block(x[p:p + k], yp[p:p + k], k); u_c.process_block(x[p:p + k], yc[p:p + k], k)
        self.assertLess(float(np.max(np.abs(yp - yc))), 1e-5)

        cond = aic.AISceneConductor(sample_rate=48000); cond.viz_enabled = False
        f512 = (0.3 * np.sin(2 * math.pi * 800 * np.arange(512) / 16000.0)).astype(np.float32)
        cond.process_frame_16k(f512); self.assertEqual(len(cond.history), 0)
        cond.viz_enabled = True; cond.process_frame_16k(f512)
        self.assertEqual(len(cond.history), 1); self.assertEqual(len(cond.viz_snapshot()["band_levels"]), 32)


@unittest.skipUnless(HAVE_TK, "Tk or display not available")
class PhaseBProNineTabGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import settings_store; cls._orig_save = settings_store.save_settings
        settings_store.save_settings = lambda d, path=None: True

    @classmethod
    def tearDownClass(cls):
        import settings_store; settings_store.save_settings = cls._orig_save

    def setUp(self):
        import ui_theme; from app import LiveLooperApp
        ui_theme.set_scale(1.0); self.root = tk.Tk(); self.root.geometry("1366x768")
        self.app = LiveLooperApp(self.root); self.app.cancel_timers(); self._settle()

    def tearDown(self):
        try: self.app.cancel_timers(); self.app.engine.close_stream(); self.app.dlog.close()
        except Exception: pass
        self.root.destroy()

    def _settle(self, n=3):
        for _ in range(n): self.root.update_idletasks(); self.root.update()

    def test_nine_tabs_setup_ai_live_audio_priority_and_3d_vocal_sphere(self):
        import audio_engine, tabs, ui_theme
        from stream_config import StreamConfig
        self.assertEqual(len(tabs.TAB_NAMES), 9); self.assertIn("ai_live", self.app.tab_widgets); self.assertIn("setup", self.app.tab_widgets)
        fake_sd = _fake_sd()
        with mock.patch.object(audio_engine, "sd", fake_sd), mock.patch.dict("sys.modules", {"sounddevice": fake_sd}):
            eng = self.app.engine
            eng.active_config = StreamConfig(sample_rate=48000, block_size=256, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.is_active = True

            self.app.select_tab("audio"); self._settle(); atab = self.app.tab_widgets["audio"]; atab.refresh_usb_devices()
            self.assertFalse(any("ID 0:" in lbl for lbl in atab._usb_labels))
            self.assertTrue(any("AB17X" in lbl for lbl in atab._usb_labels))

            self.app.select_tab("setup"); self._settle(); stab_setup = self.app.tab_widgets["setup"]
            self.assertEqual(len(stab_setup._rows), 9); stab_setup.apply_i3_eco_preset(); self.assertEqual(self.app.settings["block_size"], 256)

            self.assertFalse(eng._ai_conductor.viz_enabled)
            self.app.select_tab("ai_live"); self._settle(); ai_tab = self.app.tab_widgets["ai_live"]
            self.assertTrue(eng._ai_conductor.viz_enabled)
            ai_tab.vars["ai_vocal_az_deg"].set(25.0); ai_tab._on_slider("ai_vocal_az_deg")
            self.assertAlmostEqual(float(eng.spatial_scene.params["ai_vocal_az_deg"]), 25.0, places=2)
            self.app.select_tab("tracks"); self._settle(); self.assertFalse(eng._ai_conductor.viz_enabled)

            eng.spatial_scene.params.set("ai_mode", "hybrid_2stem", strict=False)
            self.app.select_tab("spatial"); self._settle(); sp_tab = self.app.tab_widgets["spatial"]; sp_tab.redraw_stage()
            self.assertIsNotNone(getattr(sp_tab, "_ai_vocal_hit", None))

            self.app.select_tab("debug"); self._settle()
            self.assertIn("ai", self.app.debug_center.card_vars); self.app.debug_center.update_cards()
            csv_p = self.app.debug_center.export_ai_telemetry_csv(); self.assertTrue(os.path.isfile(csv_p))
            try: os.remove(csv_p)
            except Exception: pass

            for sc_v in (0.8, 1.5, 2.0, 1.0): ui_theme.set_scale(sc_v); self._settle(2)
            eng.close_stream()


if __name__ == "__main__":
    unittest.main()
