"""End-to-end verification tests for PLAN_612 Full Integration (P01..P14)."""
import math, os, tempfile, types, unittest
from unittest import mock
import numpy as np

from tests import _stubs  # noqa: F401
import audio_engine, dual_output, hex_612_bridge
try:
    import project_io
except Exception:
    project_io = None
import settings_store as ss, spatial_export as sexp, spatial_layout as sl
import spatial_math as sm, spatial_panner as span, speaker_sets as ssets
from audio_engine import AudioEngine
from stream_config import StreamConfig
from tools import speaker_probe as spb
from track import Track


def _make_fake_sd(usb_sr=48000):
    created = []
    class _Out:
        def __init__(self, **kw):
            self.kw = dict(kw)
            self.samplerate = float(usb_sr if kw.get("channels") == 2 else kw.get("samplerate", 48000))
            self.latency = 0.012; self.started = self.stopped = self.closed = False; created.append(self)
        def start(self): self.started = True
        def stop(self): self.stopped = True
        def close(self): self.closed = True
    fake_sd = types.SimpleNamespace(
        OutputStream=_Out, Stream=_Out,
        WasapiSettings=lambda exclusive=False: types.SimpleNamespace(exclusive=exclusive),
        query_devices=lambda: [
            {"name": "Speakers (Realtek(R) Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 6, "default_samplerate": 48000.0},
            {"name": "Headphones (AB17X USB Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
        ],
        query_hostapis=lambda: [{"name": "Windows WASAPI"}], PortAudioError=RuntimeError,
    )
    return fake_sd, created


class P01SafetyAndP02LifecycleTests(unittest.TestCase):
    def test_c3_mount_attach_unmount_leaves_no_open_stream(self):
        fake_sd, created = _make_fake_sd(); eng = AudioEngine(sample_rate=48000, block_size=256)
        with mock.patch.object(audio_engine, "sd", fake_sd):
            eng.configure_secondary_output(True, "Headphones (AB17X USB Audio)", "Windows WASAPI")
            cfg = StreamConfig(api="Windows WASAPI", exclusive=False, sample_rate=48000, block_size=256, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.open_stream(None, 0, cfg=cfg)
            self.assertIsNotNone(eng.dual_bridge)
            eng.close_stream()
            self.assertIsNone(eng.dual_bridge)
            self.assertTrue(all(s.stopped and s.closed for s in created))

    def test_c17_usb_rate_mismatch_rejected(self):
        fake_sd, _ = _make_fake_sd(usb_sr=44100); eng = AudioEngine(sample_rate=48000, block_size=256)
        with mock.patch.object(audio_engine, "sd", fake_sd):
            with self.assertRaises(RuntimeError):
                eng.set_secondary_output(1, device_name="Headphones (AB17X USB Audio)")

    def test_p02b_unplug_falls_back_to_6ch_hex_without_stopping_ears(self):
        fake_sd, _ = _make_fake_sd(); eng = AudioEngine(sample_rate=48000, block_size=256)
        sc = eng.spatial_scene; sc.params["output_mode"] = "multi_speakers"; sc.layout_preset = "desk_hex_612"
        sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        with mock.patch.object(audio_engine, "sd", fake_sd):
            eng.active_config = StreamConfig(sample_rate=48000, block_size=256, channels_in=0, channels_out=6); eng.is_active = True
            eng.set_secondary_output(1, device_name="Headphones (AB17X USB Audio)"); eng.quad_sync()
            self.assertEqual(eng._quad.n_channels, 8)
            eng.dual_bridge._on_stream_finished(); eng.housekeeping()
            self.assertIsNone(eng.dual_bridge); self.assertTrue(eng.usb_reconnect_needed); self.assertEqual(eng._quad.n_channels, 6)

    def test_c16_outline_recording_captures_rr_speaker(self):
        eng = AudioEngine(sample_rate=48000, block_size=256); eng.input_cleanup_enabled = False
        sc = eng.spatial_scene; sc.params["output_mode"] = "multi_speakers"; sc.layout_preset = "desk_hex"
        sc.speakers = sl.make_preset_layout("desk_hex", params=sc.params)
        eng.active_config = StreamConfig(sample_rate=48000, block_size=256, channels_in=1, channels_out=6)
        eng.is_active = True; eng.lookahead_enabled = False; eng.record_with_output_enabled = True
        t1 = Track("RR Src", 48000); t1.load_from_array((0.5 * np.sin(2 * np.pi * 440 * np.arange(4096) / 48000.0)).astype(np.float32), 0)
        t1.spatial.enabled = True; t1.spatial.mode = "static"; t1.spatial.azimuth_deg = 150.0; t1.spatial.elevation_deg = 0.0
        eng.add_track(t1)
        t_rec = Track("Rec", 48000); t_rec.armed = True; eng.add_track(t_rec)
        eng.quad_sync(); eng.start_recording_armed()
        for _ in range(6): eng._callback(np.zeros((256, 1), dtype=np.float32), np.zeros((256, 6), dtype=np.float32), 256, None, None)
        eng.stop_recording_armed()
        self.assertGreater(float(np.max(np.abs(t_rec.buffer))), 0.05)


class P04bP05aP05bP08aEnginePathTests(unittest.TestCase):
    def test_c5_usb_fed_on_every_engine_path(self):
        fake_sd, _ = _make_fake_sd(); eng = AudioEngine(sample_rate=48000, block_size=256)
        with mock.patch.object(audio_engine, "sd", fake_sd):
            eng.active_config = StreamConfig(sample_rate=48000, block_size=256, channels_in=1, channels_out=6)
            eng.is_active = True; eng.set_secondary_output(1); eng.quad_sync()
            ind = np.zeros((256, 1), dtype=np.float32); out = np.zeros((256, 6), dtype=np.float32)
            for fn in (lambda: None, lambda: eng.set_test_signal("sine"), lambda: eng.start_single_speaker_test("SUB")):
                fn(); before = eng.dual_bridge.ring.pushed_frames
                eng._callback(ind, out, 256, None, None)
                self.assertEqual(eng.dual_bridge.ring.pushed_frames - before, 256)
            self.assertEqual(float(np.max(np.abs(out))), 0.0)
            self.assertGreater(float(np.max(np.abs(eng._usb_buf[:256]))), 0.1)

    def test_p05a_ear_alignment_delay_and_p05b_record_offset(self):
        fake_sd, _ = _make_fake_sd(); eng = AudioEngine(sample_rate=48000, block_size=256); eng.input_cleanup_enabled = False
        sc = eng.spatial_scene; sc.params["output_mode"] = "multi_speakers"; sc.params["dh_column_map"] = "0,1,2,3,4,5"
        sc.params["dh612_latency_mode"] = "aligned"; sc.params["dh612_align_delay_ms"] = 10.0; sc.params["dh_sub_tap_db"] = -60.0
        sc.layout_preset = "desk_hex_612"; sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        with mock.patch.object(audio_engine, "sd", fake_sd):
            eng.active_config = StreamConfig(sample_rate=48000, block_size=256, channels_in=1, channels_out=6)
            eng.is_active = True; eng.lookahead_enabled = False; eng.set_secondary_output(1); eng._height_smooth.reset(1.0); eng.quad_sync()
            self.assertEqual(eng.active_ear_delay_samples(), 480)
            t1 = Track("Imp", 48000); imp = np.zeros(2048, dtype=np.float32); imp[0] = 0.8; t1.load_from_array(imp, 0)
            t1.spatial.enabled = True; t1.spatial.mode = "static"; t1.spatial.azimuth_deg = 0.0; t1.spatial.elevation_deg = 30.0
            eng.add_track(t1); eng.is_playing = True; eng._play_smooth.reset(1.0); eng._master_smooth.reset(1.0)
            ears, usbs = [], []
            for _ in range(5):
                out = np.zeros((256, 6), dtype=np.float32)
                eng._callback(np.zeros((256, 1), dtype=np.float32), out, 256, None, None)
                ears.append(out[:, 0].copy()); usbs.append(eng._usb_buf[:256, 0].copy())
            self.assertEqual(int(np.argmax(np.abs(np.concatenate(ears)))) - int(np.argmax(np.abs(np.concatenate(usbs)))), 480)
            eng.record_latency_samples = 100; t2 = Track("Overdub", 48000); t2.armed = True; eng.add_track(t2)
            eng.playhead = 1000; eng.start_recording_armed()
            t2.feed_recording(np.zeros(256, dtype=np.float32)); eng.stop_recording_armed(); self.assertEqual(t2.offset, 1000 - 580)


class P06P07P08bP13P14Tests(unittest.TestCase):
    def test_p06_symmetric_height_panning_and_constant_power(self):
        for haz in (90.0, 45.0, 30.0):
            spks = ssets.build_desk_hex_612_layout(radius_m=1.0, height_elev_deg=45.0, height_az_deg=haz)
            panner = span.VBAPPanner(spks); mirror = [1, 0, 3, 2, 5, 4, 7, 6]
            for el in (-30, 0, 20, 30, 60, 90):
                for az in (-150, -90, -45, -15, 0, 15, 45, 90, 150):
                    g1 = panner.pan(sm.spherical_to_cartesian(az, el, 1.0))
                    g2 = panner.pan(sm.spherical_to_cartesian(-az, el, 1.0))[mirror]
                    self.assertLess(float(np.max(np.abs(g1 - g2))), 1e-5)
                    self.assertLess(abs(10.0 * math.log10(max(1e-12, float(np.sum(g1 ** 2))))), 0.5)

    def test_p07_sub_tap_power_sum_and_polarity(self):
        sr = 48000; tap = dual_output.LR4SubTap(fc_hz=80.0, sample_rate=sr, max_block=sr, sum_mode="power", polarity=1)
        t = np.arange(sr, dtype=np.float64) / sr; ear = np.zeros((sr, 6), dtype=np.float32)
        ear[:, 0] = (0.5 * np.sin(2.0 * math.pi * 50.0 * t)).astype(np.float32)
        sub_pos = tap.process_ear_level(ear, sr).copy(); tap.reset(); tap.set_polarity("invert")
        sub_neg = tap.process_ear_level(ear, sr).copy()
        np.testing.assert_allclose(sub_pos, -sub_neg, atol=1e-6)
        self.assertGreater(float(np.sqrt(np.mean(sub_pos[sr // 2:] ** 2))), 0.11)

    def test_p08b_8speaker_phone_delay_calibration_within_0p15ms(self):
        sr = 48000; s = spb.ProbeSettings(rounds=3); train, _ = spb.build_delay_train_612(sr, s)
        inj_ms = {"FL": 0.0, "FR": 0.4, "SL": 1.0, "SR": 1.2, "RL": 2.0, "RR": 2.3, "TL": 25.0, "TR": 25.5}
        mono = np.zeros(len(train) + int(math.ceil((max(inj_ms.values()) * 1e-3) * sr)) + 2048, dtype=np.float64)
        for k, sid in enumerate(spb.SPEAKERS_612):
            d_s = int(round(inj_ms[sid] * 1e-3 * sr)); mono[d_s:d_s + len(train)] += train[:, k]
        eps = 120e-6; idx = np.arange(int(len(mono) * (1.0 - eps)), dtype=np.float64) / (1.0 + eps)
        rec = np.interp(idx, np.arange(len(mono), dtype=np.float64), mono)
        res = spb.analyze_hex612_delays(rec, sr, s)
        self.assertAlmostEqual(res["clock_ppm"], 120.0, delta=5.0)
        self.assertAlmostEqual(res["D_ms"], 24.15, delta=0.5)
        top = max(inj_ms.values())
        for sid in spb.SPEAKERS_612:
            self.assertLess(abs(res["delay_ms"][sid] - (top - inj_ms[sid])), 0.15)

    def test_p13a_render_hex612_bed_and_p13b_project_roundtrip(self):
        sr = 48000; eng = AudioEngine(sample_rate=sr, block_size=256)
        eng.spatial_scene.params["output_mode"] = "multi_speakers"; eng.spatial_scene.params["dh612_align_delay_ms"] = 22.5
        eng.spatial_scene.layout_preset = "desk_hex_612"; eng.spatial_scene.speakers = sl.make_preset_layout("desk_hex_612", params=eng.spatial_scene.params)
        t = Track("Overhead", sr); t.load_from_array((0.4 * np.sin(2 * np.pi * 440 * np.arange(2048) / sr)).astype(np.float32), 0)
        t.spatial.enabled = True; t.spatial.mode = "static"; t.spatial.azimuth_deg = 0.0; t.spatial.elevation_deg = 90.0; t.send_to_heights = True
        eng.add_track(t)
        bed = sexp.render_hex612_bed(eng.tracks, sr, scene=eng.spatial_scene, extra_tail_sec=0.1)
        self.assertEqual(bed.shape[1], 8); self.assertGreater(float(np.max(np.abs(bed[:, 6]))), 0.08)
        np.testing.assert_allclose(bed[:, 6], bed[:, 7], atol=1e-5); self.assertLess(float(np.max(np.abs(bed[:, :6]))), 0.005)
        # Verify Track.send_to_heights round-trip regardless of soundfile availability
        meta = t.to_meta_dict(); t_copy = Track("Copy", sr); t_copy.load_meta_dict(meta)
        self.assertTrue(t_copy.send_to_heights)
        if project_io is not None:
            with tempfile.TemporaryDirectory() as tmp:
                p = os.path.join(tmp, "test612.llproj"); project_io.save_project(p, eng)
                import json as _j, zipfile as _z
                with _z.ZipFile(p, "r") as zf:
                    raw_proj = _j.loads(zf.read("project.json").decode("utf-8"))
                self.assertNotIn("dh612_align_delay_ms", raw_proj["spatial_scene"].get("params", {}))
                tracks2, tr2 = project_io.load_project(p, sr)
                self.assertTrue(tracks2[0].send_to_heights)
                self.assertEqual(float(tr2["spatial_scene"]["params"]["dh612_align_delay_ms"]), 0.0)

    def test_p14_bridge_dedup_ears_only_and_feedback_guard(self):
        self.assertIs(hex_612_bridge.DriftCompensatedStereoRing, dual_output.DriftCompensatedRing)
        self.assertIsNotNone(hex_612_bridge.validate_loopback_source("Speakers (Realtek)", "Speakers (Realtek)", "USB", False))
        self.assertIsNone(hex_612_bridge.validate_loopback_source("Speakers (Realtek) [Loopback]", "Speakers (Realtek)", "USB", True))
        proc = hex_612_bridge.Hex612Processor(sample_rate=48000); proc.ears_only = True
        r6 = np.zeros((256, 6), dtype=np.float32); u2 = np.ones((256, 2), dtype=np.float32)
        proc.process(np.ones((256, 2), dtype=np.float32) * 0.2, r6, u2)
        self.assertEqual(float(np.max(np.abs(u2))), 0.0); self.assertGreater(float(np.max(np.abs(r6))), 0.05)

    def test_settings_usb_persisted_by_name_not_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "settings.json")
            s = dict(ss.DEFAULT_SETTINGS, usb_enabled=True, usb_device="Headphones (AB17X USB Audio)",
                     usb_hostapi="Windows WASAPI", dh612_latency_mode="live", dh612_align_delay_ms=18.5,
                     usb_ratio_cache={"Realtek||AB17X": 1.00015})
            self.assertTrue(ss.save_settings(s, p)); got = ss.load_settings(p)
            self.assertEqual(got["usb_device"], "Headphones (AB17X USB Audio)")
            self.assertEqual(got["dh612_latency_mode"], "live")
            self.assertAlmostEqual(got["dh612_align_delay_ms"], 18.5)
            self.assertAlmostEqual(got["usb_ratio_cache"]["Realtek||AB17X"], 1.00015)


if __name__ == "__main__":
    unittest.main()
