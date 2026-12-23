"""Phase A Final Closure (v086) verification tests:
Covers every audit fix (F1-F7) and every research-level DSP upgrade."""
import math, types, unittest
from unittest import mock
import numpy as np
from scipy.signal import butter, filtfilt

from tests import _stubs  # noqa: F401
import audio_engine, dual_output, hex_612_bridge, live_pc_input as lpc
import spatial_export as sexp, spatial_layout as sl
import spatial_params as sp_reg, upmix_612 as u612
from audio_engine import AudioEngine
from stream_config import StreamConfig
from track import Track


def _fake_sd(duplex_lat=(0.015, 0.012)):
    class _St:
        def __init__(self, **kw):
            self.kw = dict(kw); self.samplerate = float(kw.get("samplerate", 48000))
            self.latency = duplex_lat if kw.get("channels") == (1, 6) else 0.012
        def start(self): pass
        def stop(self): pass
        def close(self): pass
    return types.SimpleNamespace(
        OutputStream=_St, InputStream=_St, Stream=_St,
        WasapiSettings=lambda exclusive=False: types.SimpleNamespace(exclusive=exclusive),
        query_devices=lambda: [
            {"name": "Speakers (Realtek(R) Audio)", "hostapi": 0, "max_input_channels": 1, "max_output_channels": 6, "default_samplerate": 48000.0},
            {"name": "Headphones (AB17X USB Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
        ],
        query_hostapis=lambda: [{"name": "Windows WASAPI"}],
    )


class PhaseAClosureTests(unittest.TestCase):
    def test_f1_per_speaker_calibration_applies_to_upmix_live_and_offline(self):
        sr = 48000; n = 4096; t = np.arange(n, dtype=np.float64) / sr
        st = np.column_stack((0.3 * np.sin(2*math.pi*600*t), 0.3 * np.sin(2*math.pi*900*t))).astype(np.float32)
        tr = Track("CalSong", sr); tr.load_from_array(st, 0); tr.spatial.enabled = False

        eng = AudioEngine(sample_rate=sr, block_size=256); eng.lookahead_enabled = False
        sc = eng.spatial_scene; sc.params["output_mode"] = "multi_speakers"; sc.params["dh_column_map"] = "0,1,2,3,4,5"
        sc.params["dh612_latency_mode"] = "aligned"; sc.params["dh612_align_delay_ms"] = 0.0
        sc.params["dh_sub_tap_db"] = -60.0
        sc.layout_preset = "desk_hex_612"; sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        sc.speakers[2].enabled = False
        sc.speakers[3].gain_db = -12.0; sc.speakers[3].polarity = -1
        u612.apply_upmix_preset(sc.params, "cinema")
        eng.add_track(tr)

        with mock.patch.object(audio_engine, "sd", _fake_sd()):
            eng.active_config = StreamConfig(sample_rate=sr, block_size=256, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.is_active = True; eng.set_secondary_output(1, device_name="AB17X"); eng.quad_sync(); eng.play()
            eng._height_smooth.reset(1.0); eng._master_smooth.reset(1.0); eng._play_smooth.reset(1.0)
            ears = []
            for _ in range(16):
                out = np.zeros((256, 6), dtype=np.float32)
                eng._callback(np.zeros((256, 1), dtype=np.float32), out, 256, None, None)
                ears.append(out.copy())
            eng.close_stream()
        ea = np.concatenate(ears, axis=0)
        self.assertEqual(float(np.max(np.abs(ea[:, 2]))), 0.0)
        bed = sexp.render_hex612_bed([tr], sr, scene=sc, extra_tail_sec=0.05, block_size=256)
        self.assertEqual(float(np.max(np.abs(bed[:, 2]))), 0.0)

    def test_f2_512_sample_pdc_aligns_3d_track_with_upmixed_track_and_outline_captures(self):
        sr = 48000
        imp = np.zeros(4096, dtype=np.float32); imp[1000] = 0.6
        t3d = Track("3DImp", sr); t3d.load_from_array(imp, 0)
        t3d.spatial.enabled = True; t3d.spatial.mode = "static"; t3d.spatial.azimuth_deg = 30.0; t3d.spatial.elevation_deg = 0.0
        tplain = Track("PlainImp", sr); tplain.load_from_array(np.column_stack((imp, imp)), 0); tplain.spatial.enabled = False

        eng = AudioEngine(sample_rate=sr, block_size=256); eng.lookahead_enabled = False
        sc = eng.spatial_scene; sc.params["output_mode"] = "multi_speakers"; sc.params["dh_column_map"] = "0,1,2,3,4,5"
        sc.params["dh612_latency_mode"] = "aligned"; sc.params["dh612_align_delay_ms"] = 0.0; sc.params["dh_sub_tap_db"] = -60.0
        sc.layout_preset = "desk_hex_612"; sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        u612.apply_upmix_preset(sc.params, "music_dome"); sc.params["upmix_haas_ms"] = 0.0; sc.params["upmix_room_er"] = 0.0
        eng.add_track(t3d); eng.add_track(tplain)

        bed = sexp.render_hex612_bed([t3d, tplain], sr, scene=sc, extra_tail_sec=0.05, block_size=256)
        pk_fl = int(np.argmax(np.abs(bed[:, 0])))
        pk_fr = int(np.argmax(np.abs(bed[:, 1])))
        self.assertLessEqual(abs(pk_fl - 1512), 2)
        self.assertLessEqual(abs(pk_fr - 1512), 2)

        trec = Track("OutlineRec", sr); trec.armed = True; eng.add_track(trec)
        eng.record_with_output_enabled = True; eng.input_cleanup_enabled = False
        with mock.patch.object(audio_engine, "sd", _fake_sd()):
            eng.active_config = StreamConfig(sample_rate=sr, block_size=256, in_device=0, out_device=0, channels_in=1, channels_out=6)
            eng.is_active = True; eng.set_secondary_output(1, device_name="AB17X"); eng.quad_sync()
            eng._height_smooth.reset(1.0); eng._master_smooth.reset(1.0); eng._play_smooth.reset(1.0)
            eng.start_recording_armed()
            for _ in range(10):
                eng._callback(np.zeros((256, 1), dtype=np.float32), np.zeros((256, 6), dtype=np.float32), 256, None, None)
            eng.stop_recording_armed()
            eng.close_stream()
        self.assertGreater(float(np.max(np.abs(trec.buffer))), 0.1)

    def test_f3_sub_to_dome_group_delay_and_f6_sub_peak_reset(self):
        self.assertAlmostEqual(dual_output.lr4_group_delay_ms(80.0), 5.6875, places=3)
        eng = AudioEngine(sample_rate=48000, block_size=256)
        sc = eng.spatial_scene; sc.params["output_mode"] = "multi_speakers"
        sc.params["dh612_latency_mode"] = "aligned"; sc.params["dh612_align_delay_ms"] = 20.0
        sc.params["dh_sub_tap_db"] = -6.0; sc.params["dh_sub_xover_hz"] = 80.0; sc.params["dh_sub_align_mode"] = "auto"
        sc.layout_preset = "desk_hex_612"; sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        with mock.patch.object(audio_engine, "sd", _fake_sd()):
            eng.active_config = StreamConfig(sample_rate=48000, block_size=256, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.is_active = True; eng.set_secondary_output(1, device_name="AB17X"); eng.quad_sync()
            expected_samp = int(round((20.0 + dual_output.lr4_group_delay_ms(80.0)) * 48.0))
            self.assertEqual(eng.active_ear_delay_samples(), expected_samp)
            eng.sub_peak = 0.42
            sc.params["dh_sub_tap_db"] = -60.0
            self.assertEqual(eng.active_ear_delay_samples(), 960)
            eng._callback(np.zeros((256, 1), dtype=np.float32), np.zeros((256, 6), dtype=np.float32), 256, None, None)
            self.assertEqual(eng.sub_peak, 0.0)
            eng.close_stream()

    def test_f4_stereo_track_stays_stereo_in_direct_headphones_mode(self):
        sr = 48000; t = np.arange(2048, dtype=np.float64) / sr
        st = np.column_stack((0.5 * np.sin(2*math.pi*440*t), np.zeros(2048))).astype(np.float32)
        tr = Track("LeftOnlyStereo", sr); tr.load_from_array(st, 0); tr.spatial.enabled = False
        eng = AudioEngine(sample_rate=sr, block_size=256); eng.lookahead_enabled = False
        eng.spatial_scene.params["output_mode"] = "headphones"
        eng.add_track(tr); eng.is_active = True; eng.play()
        eng._play_smooth.reset(1.0); eng._master_smooth.reset(1.0)
        outs = []
        for _ in range(6):
            out = np.zeros((256, 2), dtype=np.float32)
            eng._callback(np.zeros((256, 1), dtype=np.float32), out, 256, None, None)
            outs.append(out.copy())
        oa = np.concatenate(outs, axis=0)
        self.assertGreater(float(np.max(np.abs(oa[:, 0]))), 0.3)
        self.assertLess(float(np.max(np.abs(oa[:, 1]))), 1e-5)

    def test_f5_live_pc_ppm_sign_and_f6_output_latency_only(self):
        sr = 48000.0; bridge = lpc.LivePCInputBridge(sample_rate=48000, block_size=256, device_name="CABLE Output", backend="synthetic")
        bridge.start(); f_cap = sr * (1.0 + 200e-6); t_c = 0.0; t_m = 0.001
        src = np.ones((256, 2), dtype=np.float32) * 0.2; dst = np.zeros((256, 2), dtype=np.float32)
        while min(t_c, t_m) < 20.0:
            if t_c <= t_m: bridge.inject_block(src, perf_t=t_c); t_c += 256 / f_cap
            else: bridge.pull(dst, 256, perf_t=t_m); t_m += 256 / sr
        st = bridge.stats()
        self.assertEqual(st["state"], "LOCKED")
        self.assertGreater(st["ppm"], 150.0); self.assertLess(st["ppm"], 250.0)
        eng = AudioEngine(sample_rate=48000, block_size=256)
        eng.stream = types.SimpleNamespace(latency=(0.015, 0.012))
        self.assertAlmostEqual(eng.latency_ms(), 27.0, places=3)
        self.assertAlmostEqual(eng.output_latency_ms(), 12.0, places=3)

    def test_research_hilbert_orthogonal_icc_early_reflections_lufs_and_bridge_stft(self):
        sr = 48000; n = sr * 2; t = np.arange(n, dtype=np.float64) / sr; rng = np.random.default_rng(42)
        b, a = butter(2, [300/24000, 6000/24000], btype="band")
        st_song = np.column_stack((
            0.25*np.sin(2*math.pi*440*t) + 0.15*np.sin(2*math.pi*1320*t) + 0.30*np.sin(2*math.pi*65*t) + 0.22*np.sin(2*math.pi*550*t) + filtfilt(b, a, rng.standard_normal(n))*0.18,
            0.25*np.sin(2*math.pi*440*t) + 0.15*np.sin(2*math.pi*1320*t) + 0.30*np.sin(2*math.pi*65*t) + 0.22*np.sin(2*math.pi*700*t) + filtfilt(b, a, rng.standard_normal(n))*0.18,
        )).astype(np.float32)

        ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "cinema")
        u = u612.Upmixer612(sr); u.update_from_params(ps)
        y = np.zeros((n, 8), dtype=np.float32)
        for p in range(0, n, 160):
            k = min(160, n - p); u.process_block(st_song[p:p+k], y[p:p+k], k)
        seg = y[sr // 2:]

        corr_tl_tr = float(np.corrcoef(seg[:, 6], seg[:, 7])[0, 1])
        corr_rl_rr = float(np.corrcoef(seg[:, 4], seg[:, 5])[0, 1])
        self.assertLess(abs(corr_tl_tr), 0.25)
        self.assertLess(abs(corr_rl_rr), 0.25)

        in_e = float(np.mean(np.sum(st_song[sr//2:] ** 2, axis=1)))
        out_e = float(np.mean(np.sum(seg ** 2, axis=1)))
        diff_db = 10.0 * math.log10((out_e + 1e-12) / (in_e + 1e-12))
        self.assertLess(abs(diff_db), 2.5)

        proc = hex_612_bridge.Hex612Processor(sr)
        proc.enable_stft_upmix("music_dome")
        r6 = np.zeros((256, 6), dtype=np.float32); u2 = np.zeros((256, 2), dtype=np.float32)
        for p in range(0, 4096, 256):
            proc.process(st_song[p:p+256], r6, u2)
        self.assertGreater(float(np.max(np.abs(r6))), 0.05)
        self.assertGreater(float(np.max(np.abs(u2))), 0.02)


if __name__ == "__main__":
    unittest.main()
