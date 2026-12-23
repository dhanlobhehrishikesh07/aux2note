"""Phase B2 & B3 verification tests:
  * Hardware profiler & model registry (`ai_model_registry.py`)
  * Isolated child-process SharedMemory SPSC AI worker (`ai_worker.py`)
  * 10 ms click-free deadline fallback & auto-recovery
  * 6.1.2 Per-Stem Dome Router (`ai_stem_router.py`) for 2-stem & 4-stem modes
  * Live AudioEngine integration + dynamic PDC + offline `render_hex612_bed` parity
"""
import math, time, types, unittest
from unittest import mock
import numpy as np

from tests import _stubs  # noqa: F401
import ai_model_registry as reg
import ai_stem_router as srouter
import ai_worker as aiw
import audio_engine
import spatial_export as sexp
import spatial_layout as sl
import spatial_params as sp_reg
import upmix_612 as u612
from audio_engine import AudioEngine
from stream_config import StreamConfig
from track import Track


def _fake_sd():
    class _St:
        def __init__(self, **kw): self.samplerate = 48000.0; self.latency = 0.012
        def start(self): pass
        def stop(self): pass
        def close(self): pass
    return types.SimpleNamespace(
        OutputStream=_St, InputStream=_St, Stream=_St,
        WasapiSettings=lambda exclusive=False: types.SimpleNamespace(exclusive=exclusive),
        query_devices=lambda: [
            {"name": "Speakers (Realtek(R) Audio)", "hostapi": 0, "max_output_channels": 6, "default_samplerate": 48000.0},
            {"name": "Headphones (AB17X USB Audio)", "hostapi": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
        ],
        query_hostapis=lambda: [{"name": "Windows WASAPI"}],
    )


class PhaseB2B3Tests(unittest.TestCase):
    def test_hardware_profile_and_model_registry(self):
        hw = reg.detect_hardware_profile()
        self.assertGreaterEqual(hw["cpu_count"], 1)
        self.assertIn(hw["profile"], ("eco_4core", "balanced_8core", "performance"))
        models = reg.discover_models()
        ids = {m["id"] for m in models}
        self.assertIn("builtin_causal_2stem", ids)
        self.assertIn("builtin_causal_4stem", ids)

    def test_isolated_worker_process_locks_and_separates_vocals_from_music(self):
        sr = 48000; blk = 256
        bridge = aiw.AIStemBridge(sample_rate=sr, max_block=1024)
        bridge.start(model_id="builtin_causal_2stem", stems_hint=2, worker_threads=1)
        try:
            self.assertTrue(bridge.wait_ready(timeout_s=5.0))
            t = np.arange(blk * 40, dtype=np.float64) / sr
            # Center 1000 Hz vocal + hard-left 550 Hz guitar
            voc = 0.35 * np.sin(2 * math.pi * 1000.0 * t)
            gtr = 0.35 * np.sin(2 * math.pi * 550.0 * t)
            st_in = np.column_stack((voc + gtr, voc)).astype(np.float32)

            out8 = np.zeros((blk, 8), dtype=np.float32)
            locked_blocks = 0
            voc_rms_list = []
            for k in range(40):
                ok = bridge.process_block(st_in[k * blk:(k + 1) * blk], out8, blk)
                if ok:
                    locked_blocks += 1
                    voc_rms_list.append(float(np.sqrt(np.mean(out8[:, 0] ** 2))))
                time.sleep(0.004)  # pace near real-time (5.33 ms/block)
            st = bridge.stats()
            self.assertTrue(st["running"])
            self.assertGreater(locked_blocks, 5)
            self.assertGreater(max(voc_rms_list), 0.08)
            self.assertEqual(st["state"], "LOCKED")
        finally:
            bridge.stop()
            self.assertFalse(bridge.is_running)

    def test_deadline_fallback_is_click_free_when_worker_not_ready(self):
        sr = 48000; blk = 256
        bridge = aiw.AIStemBridge(sample_rate=sr, max_block=1024)
        # Never started -> must stay in clean Layer 1 bypass (full stereo into music [2:4])
        t = np.arange(blk * 4, dtype=np.float64) / sr
        st_in = np.column_stack((0.3 * np.sin(2 * math.pi * 440 * t), 0.3 * np.sin(2 * math.pi * 660 * t))).astype(np.float32)
        out8 = np.zeros((blk, 8), dtype=np.float32)
        ok = bridge.process_block(st_in[:blk], out8, blk)
        self.assertFalse(ok)
        self.assertTrue(bridge.in_fallback)
        self.assertEqual(float(np.max(np.abs(out8[:, 0:2]))), 0.0)
        self.assertGreater(float(np.max(np.abs(out8[:, 2:4]))), 0.2)

    def test_stem_dome_router_vocal_elevation_and_4stem_routing(self):
        sr = 48000; n = 4096; t = np.arange(n, dtype=np.float64) / sr
        # Pure vocal in [0:2], pure music in [2:4], drums in [4:6], bass in [6:8]
        stems = np.zeros((n, 8), dtype=np.float32)
        stems[:, 0] = stems[:, 1] = (0.4 * np.sin(2 * math.pi * 1000 * t)).astype(np.float32)
        stems[:, 6] = stems[:, 7] = (0.3 * np.sin(2 * math.pi * 65 * t)).astype(np.float32)

        ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "music_dome")
        u = u612.Upmixer612(sr); router = srouter.StemDomeRouter(max_block=n)
        out_lo = np.zeros((n, 8), dtype=np.float32)
        ps.set("ai_vocal_elev_deg", 0.0, strict=False)
        router.route_into(stems, u, ps, out_lo, n, is_4stem=True)

        out_hi = np.zeros((n, 8), dtype=np.float32)
        ps.set("ai_vocal_elev_deg", 35.0, strict=False)
        router.route_into(stems, u, ps, out_hi, n, is_4stem=True)

        # Elevating vocal from 0 deg -> 35 deg must lift vocal energy into TL/TR (ch 6,7)!
        ht_lo = float(np.sqrt(np.mean(out_lo[:, 6:8] ** 2)))
        ht_hi = float(np.sqrt(np.mean(out_hi[:, 6:8] ** 2)))
        self.assertGreater(ht_hi, ht_lo + 0.10)

    def test_offline_render_hex612_bed_hybrid_2stem_and_4stem_parity(self):
        sr = 48000; n = 8192; t = np.arange(n, dtype=np.float64) / sr
        st = np.column_stack((
            0.3 * np.sin(2 * math.pi * 1000 * t) + 0.25 * np.sin(2 * math.pi * 550 * t) + 0.25 * np.sin(2 * math.pi * 65 * t),
            0.3 * np.sin(2 * math.pi * 1000 * t) + 0.25 * np.sin(2 * math.pi * 700 * t) + 0.25 * np.sin(2 * math.pi * 65 * t),
        )).astype(np.float32)
        tr = Track("HybridSong", sr); tr.load_from_array(st, 0); tr.spatial.enabled = False
        from spatial_scene import SpatialSceneV2
        sc = SpatialSceneV2(); sc.params["output_mode"] = "multi_speakers"
        sc.layout_preset = "desk_hex_612"; sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        u612.apply_upmix_preset(sc.params, "cinema")
        for mode in ("hybrid_2stem", "hybrid_4stem"):
            sc.params.set("ai_mode", mode, strict=False)
            bed = sexp.render_hex612_bed([tr], sr, scene=sc, extra_tail_sec=0.1, block_size=256)
            self.assertEqual(bed.shape[1], 8)
            self.assertGreater(float(np.sqrt(np.mean(bed[2048:7000, 0:2] ** 2))), 0.08)
            self.assertGreater(float(np.sqrt(np.mean(bed[2048:7000, 2:4] ** 2))), 0.04)
            self.assertGreater(float(np.sqrt(np.mean(bed[2048:7000, 6:8] ** 2))), 0.02)

    def test_live_audio_engine_hybrid_2stem_runs_with_zero_errors(self):
        sr = 48000; blk = 256
        t = np.arange(blk * 12, dtype=np.float64) / sr
        st = np.column_stack((0.3 * np.sin(2 * math.pi * 1000 * t), 0.3 * np.sin(2 * math.pi * 1000 * t))).astype(np.float32)
        tr = Track("LiveHybrid", sr); tr.load_from_array(st, 0); tr.spatial.enabled = False
        eng = AudioEngine(sample_rate=sr, block_size=blk); eng.lookahead_enabled = False
        sc = eng.spatial_scene; sc.params["output_mode"] = "multi_speakers"; sc.params["dh_column_map"] = "0,1,2,3,4,5"
        sc.params["dh612_latency_mode"] = "aligned"; sc.params["dh612_align_delay_ms"] = 0.0
        sc.layout_preset = "desk_hex_612"; sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        u612.apply_upmix_preset(sc.params, "music_dome")
        sc.params.set("ai_mode", "hybrid_2stem", strict=False)
        eng.add_track(tr)
        with mock.patch.object(audio_engine, "sd", _fake_sd()):
            eng.active_config = StreamConfig(sample_rate=sr, block_size=blk, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.is_active = True; eng.set_secondary_output(1, device_name="AB17X"); eng.quad_sync()
            eng.start_ai_worker("builtin_causal_2stem", stems_hint=2, worker_threads=1)
            eng._ai_bridge.wait_ready(timeout_s=5.0)
            eng.play(); eng._height_smooth.reset(1.0); eng._master_smooth.reset(1.0); eng._play_smooth.reset(1.0)
            ears = []
            for _ in range(12):
                out = np.zeros((blk, 6), dtype=np.float32)
                eng._callback(np.zeros((blk, 1), dtype=np.float32), out, blk, None, None)
                ears.append(out.copy())
                time.sleep(0.003)
            ws = eng.ai_worker_stats()
            self.assertTrue(ws["running"])
            eng.close_stream()
            self.assertFalse(eng._ai_bridge.is_running)
        self.assertGreater(float(np.max(np.abs(np.concatenate(ears, axis=0)))), 0.05)


if __name__ == "__main__":
    unittest.main()
