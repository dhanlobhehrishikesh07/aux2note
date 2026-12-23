"""Phase A1/A3 verification tests for Live PC Audio Capture & 3-Clock Drift Sync."""
import math, os, tempfile, types, unittest
from unittest import mock
import numpy as np
from tests import _stubs  # noqa: F401
import audio_engine, live_pc_input as lpc, settings_store as ss, spatial_layout as sl, upmix_612 as u612
from audio_engine import AudioEngine
from stream_config import StreamConfig
from track import Track


def _make_fake_sd():
    created = []
    class _Stream:
        def __init__(self, **kw):
            self.kw = dict(kw); self.samplerate = float(kw.get("samplerate", 48000)); self.latency = 0.012
            self.started = self.stopped = self.closed = False; created.append(self)
        def start(self): self.started = True
        def stop(self): self.stopped = True
        def close(self): self.closed = True
    fake = types.SimpleNamespace(
        OutputStream=_Stream, InputStream=_Stream, Stream=_Stream,
        WasapiSettings=lambda exclusive=False: types.SimpleNamespace(exclusive=exclusive),
        query_devices=lambda: [
            {"name": "Speakers (Realtek(R) Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 6, "default_samplerate": 48000.0},
            {"name": "Headphones (AB17X USB Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
            {"name": "CABLE Output (VB-Audio Virtual Cable)", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0, "default_samplerate": 48000.0},
            {"name": "Speakers (Realtek(R) Audio) [Loopback]", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0, "default_samplerate": 48000.0},
        ],
        query_hostapis=lambda: [{"name": "Windows WASAPI"}], PortAudioError=RuntimeError,
    )
    return fake, created


class LivePCInputTests(unittest.TestCase):
    def test_feedback_guard_blocks_active_outputs_and_allows_isolated_sources(self):
        self.assertTrue(lpc.validate_live_pc_source("CABLE Output (VB-Audio Virtual Cable)", "Speakers (Realtek(R) Audio)", "Headphones (AB17X USB Audio)")[0])
        self.assertTrue(lpc.validate_live_pc_source("HDMI Monitor (NVIDIA High Definition Audio) [Loopback]", "Speakers (Realtek(R) Audio)", "Headphones (AB17X USB Audio)")[0])
        ok1, r1 = lpc.validate_live_pc_source("Speakers (Realtek(R) Audio) [Loopback]", "Speakers (Realtek(R) Audio)", "Headphones (AB17X USB Audio)")
        self.assertFalse(ok1); self.assertIn("Feedback blocked", r1)
        ok2, r2 = lpc.validate_live_pc_source("Headphones (AB17X USB Audio) [Loopback]", "Speakers (Realtek(R) Audio)", "Headphones (AB17X USB Audio)")
        self.assertFalse(ok2); self.assertIn("Feedback blocked", r2)

    def test_enumeration_ranks_safe_virtual_cable_first(self):
        fake_sd, _ = _make_fake_sd()
        srcs = lpc.enumerate_live_pc_sources(sd_module=fake_sd, primary_out_name="Speakers (Realtek(R) Audio)", usb_out_name="Headphones (AB17X USB Audio)")
        self.assertTrue(srcs[0]["safe"]); self.assertIn("CABLE Output", srcs[0]["name"])
        self.assertEqual(len([s for s in srcs if not s["safe"]]), 1)

    def test_live_pc_monitors_through_612_upmixer_even_while_stopped_and_records(self):
        fake_sd, _ = _make_fake_sd(); eng = AudioEngine(sample_rate=48000, block_size=256); eng.input_cleanup_enabled = False
        sc = eng.spatial_scene; sc.params["output_mode"] = "multi_speakers"; sc.params["dh_column_map"] = "0,1,2,3,4,5"
        sc.params["dh612_latency_mode"] = "aligned"; sc.params["dh612_align_delay_ms"] = 0.0
        sc.layout_preset = "desk_hex_612"; sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        u612.apply_upmix_preset(sc.params, "music_dome")

        with mock.patch.object(audio_engine, "sd", fake_sd):
            eng.active_config = StreamConfig(sample_rate=48000, block_size=256, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.is_active = True; eng.is_playing = False
            eng.set_secondary_output(1, device_name="Headphones (AB17X USB Audio)"); eng.quad_sync()
            eng.set_live_pc_input(None, device_name="CABLE Output (VB-Audio Virtual Cable)", backend="synthetic")
            eng._height_smooth.reset(1.0); eng._master_smooth.reset(1.0)
            rng = np.random.default_rng(42); t0 = 100.0; ear_b, usb_b = [], []
            for k in range(30):
                tt = (np.arange(256) + k * 256) / 48000.0
                st = np.column_stack((0.4 * np.sin(2 * math.pi * 600 * tt) + 0.1 * rng.standard_normal(256),
                                      0.15 * np.sin(2 * math.pi * 1200 * tt) + 0.1 * rng.standard_normal(256))).astype(np.float32)
                eng.live_pc_bridge.inject_block(st, perf_t=t0 + k * (256 / 48000.0))
                out = np.zeros((256, 6), dtype=np.float32)
                eng._callback(np.zeros((256, 1), dtype=np.float32), out, 256, None, None)
                ear_b.append(out.copy()); usb_b.append(eng._usb_buf[:256].copy())
            ears = np.concatenate(ear_b, axis=0)[4096:]; usbs = np.concatenate(usb_b, axis=0)[4096:]
            self.assertGreater(float(np.sqrt(np.mean(ears[:, 0:2] ** 2))), 0.08)
            self.assertGreater(float(np.sqrt(np.mean(ears[:, 2:4] ** 2))), 0.04)
            self.assertGreater(float(np.sqrt(np.mean(ears[:, 4:6] ** 2))), 0.02)
            self.assertGreater(float(np.sqrt(np.mean(usbs[:, 0:2] ** 2))), 0.02)

            rec_tr = Track("LiveCap", 48000); rec_tr.armed = True; eng.add_track(rec_tr); eng.start_recording_armed()
            for k in range(30, 38):
                tt = (np.arange(256) + k * 256) / 48000.0
                st = np.column_stack((0.4 * np.sin(2 * math.pi * 440 * tt), 0.4 * np.sin(2 * math.pi * 440 * tt))).astype(np.float32)
                eng.live_pc_bridge.inject_block(st, perf_t=t0 + k * (256 / 48000.0))
                eng._callback(np.zeros((256, 1), dtype=np.float32), np.zeros((256, 6), dtype=np.float32), 256, None, None)
            eng.stop_recording_armed()
            self.assertGreater(float(np.max(np.abs(rec_tr.buffer))), 0.15)
            eng.close_stream(); self.assertIsNone(eng.live_pc_bridge)

    def test_feedback_source_rejected_by_engine(self):
        fake_sd, _ = _make_fake_sd(); eng = AudioEngine(sample_rate=48000, block_size=256)
        with mock.patch.object(audio_engine, "sd", fake_sd):
            eng.active_config = StreamConfig(sample_rate=48000, block_size=256, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.is_active = True
            with self.assertRaises(RuntimeError):
                eng.set_live_pc_input(3, device_name="Speakers (Realtek(R) Audio) [Loopback]", backend="sounddevice")

    def test_settings_store_persists_live_pc_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "settings.json")
            s = dict(ss.DEFAULT_SETTINGS, live_pc_enabled=True, live_pc_device="CABLE Output (VB-Audio Virtual Cable)",
                     live_pc_backend="sounddevice", live_pc_gain_db=-3.5, live_pc_ratio_cache={"Realtek||CABLE Output": 1.00012})
            self.assertTrue(ss.save_settings(s, p)); got = ss.load_settings(p)
            self.assertTrue(got["live_pc_enabled"]); self.assertEqual(got["live_pc_device"], "CABLE Output (VB-Audio Virtual Cable)")
            self.assertAlmostEqual(got["live_pc_gain_db"], -3.5)
            self.assertAlmostEqual(got["live_pc_ratio_cache"]["Realtek||CABLE Output"], 1.00012)
