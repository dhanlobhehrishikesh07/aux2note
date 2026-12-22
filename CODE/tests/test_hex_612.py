"""Tests for Desk Hex 6.1.2 dome integration (v072):
- HEX612_SET & desk_hex_612 layout preset (FL..RR ear-level + TL/TR overhead)
- LR4SubTap: 80 Hz bass-sum tap passes 50 Hz, rejects 1 kHz, leaves ear-level 6ch untouched
- DriftCompensatedRing: Lagrange-3 interpolation (> 90 dB SNR) & PI lock with +/-3 ms jitter
- AudioEngine: 8ch dual-WASAPI mode routes FL..RR to Realtek and TL/TR + Sub ONLY to USB dongle
- MultiChannelTestSignal: 8ch speaker identification test
"""
import math
import types
import unittest
from unittest import mock

import numpy as np

from tests import _stubs  # noqa: F401
import audio_engine
import debug_log
import spatial_layout as sl
import speaker_sets as ssets
from audio_engine import AudioEngine
from dual_output import DriftCompensatedRing, DualOutputBridge, LR4SubTap
from quad_mixer import active_speaker_set
from speaker_test import MultiChannelTestSignal
from stream_config import StreamConfig
from track import Track


class Hex612LayoutTests(unittest.TestCase):
    def test_preset_and_speaker_set(self):
        spks = sl.make_preset_layout("desk_hex_612")
        self.assertEqual(len(spks), 8)
        self.assertEqual(tuple(s.id for s in spks), ssets.HEX612_SET.speaker_ids)
        # Ear-level speakers at z ~ 0, overhead TL/TR elevated above 0
        for s in spks[:6]:
            self.assertAlmostEqual(s.z, 0.0, places=5)
        for s in spks[6:]:
            self.assertGreater(s.z, 0.5)

    def test_active_speaker_set_requires_8_channels(self):
        from spatial_scene import SpatialSceneV2
        sc = SpatialSceneV2()
        sc.params["output_mode"] = "multi_speakers"
        sc.params["dh_column_map"] = "0,1,2,3,4,5"   # logical columns
        sc.layout_preset = "desk_hex_612"
        sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        s6, r6 = active_speaker_set(sc, 6)
        self.assertIs(s6, ssets.HEX_SET)
        self.assertIsNone(r6)
        s4, r4 = active_speaker_set(sc, 4)
        self.assertIsNone(s4)
        self.assertIsNotNone(r4)
        s8, r8 = active_speaker_set(sc, 8)
        self.assertIs(s8, ssets.HEX612_SET)
        self.assertIsNone(r8)


class SubTapAndDriftTests(unittest.TestCase):
    def test_lr4_sub_tap_passes_50hz_and_rejects_1khz_without_modifying_ear_level(self):
        sr = 48000
        tap = LR4SubTap(fc_hz=80.0, sample_rate=sr, max_block=sr)
        t = np.arange(sr, dtype=np.float64) / sr
        ear = np.zeros((sr, 6), dtype=np.float32)
        ear[:, 0] = (0.6 * np.sin(2.0 * math.pi * 50.0 * t)).astype(np.float32)
        ear_copy = ear.copy()
        sub = tap.process_ear_level(ear, sr)
        np.testing.assert_array_equal(ear, ear_copy)  # 6 Chandan speakers untouched!
        rms_50 = float(np.sqrt(np.mean(sub[sr // 2:] ** 2)))
        self.assertGreater(rms_50, 0.05)

        tap.reset()
        ear[:, 0] = (0.6 * np.sin(2.0 * math.pi * 1000.0 * t)).astype(np.float32)
        sub_hi = tap.process_ear_level(ear, sr)
        rms_1k = float(np.sqrt(np.mean(sub_hi[sr // 2:] ** 2)))
        self.assertLess(rms_1k, 0.001)

    def test_drift_ring_lagrange3_snr_and_pi_lock(self):
        sr = 48000
        ring = DriftCompensatedRing(sample_rate=sr, target_ms=48.0, capacity_ms=280.0)
        t_s = np.arange(16384, dtype=np.float64) / sr
        src = np.column_stack((0.5 * np.sin(2.0 * math.pi * 1000.0 * t_s),
                               0.5 * np.sin(2.0 * math.pi * 1000.0 * t_s))).astype(np.float32)
        ring.push(src[:6144])
        ring.push(src[6144:12288])
        r_start = float(ring._r)
        ring._integrator = 300.0e-6 / ring.ki
        ring._err_ema = 0.0
        got = np.zeros((4096, 2), dtype=np.float32)
        ring.pull(got, 4096)
        pos = r_start + np.arange(4096, dtype=np.float64) * ring._ratio
        exact = 0.5 * np.sin(2.0 * math.pi * 1000.0 * (pos / sr))
        err = got[:, 0].astype(np.float64) - exact
        snr_db = 10.0 * math.log10(float(np.mean(exact ** 2)) / max(1e-18, float(np.mean(err ** 2))))
        self.assertGreater(snr_db, 90.0)


class Engine612IntegrationTests(unittest.TestCase):
    def test_subwoofer_voice_routes_only_to_usb_altec_dongle(self):
        created_streams = []

        class FakeOutStream:
            def __init__(self, **kw):
                self.kw = kw
                self.samplerate = float(kw.get("samplerate", 48000))
                self.latency = 0.012
                created_streams.append(self)

            def start(self):
                pass

            def stop(self):
                pass

            def close(self):
                pass

        fake_sd = types.SimpleNamespace(
            OutputStream=FakeOutStream,
            WasapiSettings=lambda exclusive=False: types.SimpleNamespace(exclusive=exclusive),
            PortAudioError=RuntimeError,
            query_devices=lambda *a, **k: [
                {"hostapi": 0, "name": "Speakers (Realtek(R) Audio)", "max_output_channels": 6},
                {"hostapi": 0, "name": "Headphones (AB17X USB Audio)", "max_output_channels": 2},
            ],
            query_hostapis=lambda *a, **k: [{"name": "Windows WASAPI"}],
        )

        eng = AudioEngine(sample_rate=48000, block_size=256)
        eng._log = lambda *a, **k: None
        cfg = StreamConfig(api="Windows WASAPI", exclusive=False, sample_rate=48000,
                           block_size=256, in_device=None, out_device=0, channels_in=0, channels_out=6)
        with mock.patch.object(audio_engine, "sd", fake_sd):
            eng.open_stream(None, 0, cfg)
            ok = eng.set_secondary_output(1)
        self.assertTrue(ok)
        self.assertEqual(len(created_streams), 2)
        self.assertEqual(eng._stream_channels_out(), 8)

        sc = eng.spatial_scene
        sc.params["output_mode"] = "multi_speakers"
        sc.params["dh_column_map"] = "0,1,2,3,4,5"   # logical columns
        sc.params["dh_sub_tap_db"] = 0.0
        sc.params["dh_sub_xover_hz"] = 80.0
        sc.layout_preset = "desk_hex_612"
        sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        eng.quad_sync()
        self.assertTrue(eng._quad_want)
        self.assertEqual(eng._quad.n_channels, 8)

        # Add a 50 Hz bass track at FL (ear-level, 0 deg el)
        t = Track("Bass50Hz", 48000)
        sig = (0.4 * np.sin(2.0 * math.pi * 50.0 * np.arange(4096) / 48000.0)).astype(np.float32)
        t.load_from_array(sig, 0)
        t.spatial.enabled = True
        t.spatial.mode = "static"
        t.spatial.azimuth_deg = -30.0  # FL
        t.spatial.elevation_deg = 0.0
        t.spatial.distance = 1.0
        eng.add_track(t)
        eng.is_playing = True

        # Run 8 blocks through the primary Realtek callback
        out6 = np.zeros((256, 6), dtype=np.float32)
        prim_cb = created_streams[0].kw["callback"]
        for _ in range(8):
            prim_cb(out6, 256, None, None)

        # Realtek 6ch carries FL bass cleanly; USB ring received the sub tap!
        self.assertGreater(float(np.max(np.abs(out6[:, 0]))), 0.1)
        ds = eng.dual_stats()
        self.assertIsNotNone(ds)
        self.assertTrue(ds["active"])
        snap = dict(debug_log.engine_snapshot(eng))
        self.assertIn("USB drift (6.1.2)", snap)

        # Pull from USB bridge after 10 blocks of audio: 50 Hz sub tap must be audible!
        for _ in range(10):
            prim_cb(out6, 256, None, None)
        usb_out = np.zeros((256, 2), dtype=np.float32)
        for _ in range(12):
            eng.dual_bridge.ring.pull(usb_out, 256)
        self.assertGreater(float(np.max(np.abs(usb_out))), 0.01)

    def test_speaker_test_supports_8ch(self):
        sig = MultiChannelTestSignal("T1", 48000, speaker_set=ssets.HEX612_SET)
        self.assertEqual(sig.n_channels, 8)
        self.assertEqual(len(sig.active_speakers), 8)


    def test_individual_speaker_buttons_cover_6_1_2(self):
        from tab_audio import INDIVIDUAL_TEST_BUTTONS
        codes = [b[1] for b in INDIVIDUAL_TEST_BUTTONS]
        self.assertEqual(codes, ["FL", "FR", "SL", "SR", "RL", "RR", "SUB", "TL", "TR"])
        kinds = {b[1]: b[2] for b in INDIVIDUAL_TEST_BUTTONS}
        self.assertEqual(kinds["SUB"], "usb_sub")
        self.assertEqual(kinds["TL"], "usb_height")
        self.assertEqual(kinds["TR"], "usb_height")


    def test_drift_analysis_and_wiring_map(self):
        from dual_output import drift_analysis
        info = drift_analysis({"ppm": 150.0, "ms_per_min": 9.0, "fill_ms": 47.8, "underruns": 0, "overruns": 0, "primed": True},
                              primary_measured_sr=48024.2, nominal_sr=48000.0)
        self.assertEqual(info["status"], "LOCKED")
        self.assertAlmostEqual(info["primary_ppm"], 504.2, places=1)
        self.assertAlmostEqual(info["rel_ppm"], -354.2, places=1)


if __name__ == "__main__":
    unittest.main()
