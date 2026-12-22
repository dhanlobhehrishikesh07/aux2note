"""Regression tests for all speed/drift fixes (v071)."""
import io
import json
import math
import os
import tempfile
import types
import unittest
from unittest import mock
import zipfile

import numpy as np

from tests import _stubs  # noqa: F401
import audio_engine
import debug_log
import track as track_mod
from audio_engine import AudioEngine
from stream_config import StreamConfig
from telemetry import Telemetry
from track import Track, _resample_linear, resample_buffer

try:
    import soundfile as _sf
    HAVE_SF = hasattr(_sf, "__version__")
except Exception:
    HAVE_SF = False


class ResamplingAccuracyTests(unittest.TestCase):
    def test_resample_buffer_preserves_exact_duration_and_frequency(self):
        sr_in, sr_out = 44100, 48000
        dur = 2.0
        freq = 440.0
        t = np.arange(int(sr_in * dur), dtype=np.float64) / sr_in
        sig = (0.5 * np.sin(2.0 * math.pi * freq * t)).astype(np.float32)

        y = resample_buffer(sig, sr_in, sr_out)
        self.assertEqual(len(y), int(round(len(sig) * sr_out / sr_in)))
        # Measure dominant frequency in output via FFT zero-crossing check (interior only)
        mid = y[4800:-4800].astype(np.float64)
        zc = np.where((mid[:-1] < 0) & (mid[1:] >= 0))[0]
        periods = np.diff(zc) / float(sr_out)
        est_freq = 1.0 / float(np.median(periods))
        self.assertAlmostEqual(est_freq, freq, delta=1.5)

    def test_resample_linear_fallback_exact_ratio_no_endpoint_skew(self):
        x = np.arange(100, dtype=np.float32)
        y = _resample_linear(x, 100, 200)
        self.assertEqual(len(y), 200)
        # Step should be 0.5 samples per output frame (not 99/199)
        self.assertAlmostEqual(float(y[10] - y[9]), 0.5, places=5)

    def test_track_resample_to_scales_buffer_offset_and_fx_rate(self):
        t = Track("Song", 44100)
        t.load_from_array(np.sin(np.linspace(0, 200, 44100, dtype=np.float32)), offset=4410)
        t.effects.reverb.enabled = True
        t.effects.reverb.mix = 0.42
        changed = t.resample_to(48000)
        self.assertTrue(changed)
        self.assertEqual(t.sample_rate, 48000)
        self.assertEqual(t.length, 48000)
        self.assertEqual(t.offset, 4800)
        self.assertEqual(t.effects.sample_rate, 48000)
        self.assertTrue(t.effects.reverb.enabled)
        self.assertAlmostEqual(t.effects.reverb.mix, 0.42, places=6)
        # Calling again with same rate is a no-op
        self.assertFalse(t.resample_to(48000))


class EngineSampleRateAndClockTests(unittest.TestCase):
    def test_apply_sample_rate_resamples_existing_tracks_and_scales_playhead(self):
        eng = AudioEngine(sample_rate=44100, block_size=256)
        logs = []
        eng._log = lambda msg, level="INFO": logs.append((level, msg))
        t = Track("ImportedBeforeMount", 44100)
        t.load_from_array(np.ones(44100, dtype=np.float32) * 0.25, offset=4410)
        eng.add_track(t)
        eng.playhead = 8820
        eng.loop_start = 4410
        eng.loop_end = 44100
        eng._apply_sample_rate(48000)
        self.assertEqual(eng.sample_rate, 48000)
        self.assertEqual(t.sample_rate, 48000)
        self.assertEqual(t.length, 48000)
        self.assertEqual(t.offset, 4800)
        self.assertEqual(eng.playhead, 9600)
        self.assertEqual(eng.loop_start, 4800)
        self.assertEqual(eng.loop_end, 48000)
        self.assertTrue(any("Resampled 1 track" in m for _, m in logs))

    def test_open_stream_detects_mismatched_actual_driver_samplerate(self):
        class FakeOutStream:
            def __init__(self, **kw):
                self.kw = kw
                self.samplerate = 44100.0  # Driver ignored 48000 and ran at 44100!
                self.latency = 0.01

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
            query_devices=lambda *a, **k: [{"hostapi": 0, "name": "Spk", "max_output_channels": 6}],
            query_hostapis=lambda *a, **k: [{"name": "Windows WASAPI"}],
        )
        eng = AudioEngine(sample_rate=48000, block_size=256)
        logs = []
        eng._log = lambda msg, level="INFO": logs.append((level, msg))
        t = Track("Song48k", 48000)
        t.load_from_array(np.ones(48000, dtype=np.float32) * 0.2, offset=0)
        eng.add_track(t)
        cfg = StreamConfig(api="Windows WASAPI", exclusive=False, sample_rate=48000,
                           block_size=256, in_device=None, out_device=0, channels_in=0, channels_out=6)
        with mock.patch.object(audio_engine, "sd", fake_sd):
            step = eng.open_stream(None, 0, cfg)
        self.assertEqual(step.sample_rate, 44100)
        self.assertEqual(eng.sample_rate, 44100)
        self.assertEqual(t.sample_rate, 44100)
        self.assertEqual(t.length, 44100)
        self.assertTrue(any("44100 Hz instead of requested 48000 Hz" in m for _, m in logs))

    def test_telemetry_measures_clock_drift_and_housekeeping_warns_once(self):
        tel = Telemetry()
        # Simulate 6 seconds of wall clock where driver delivers 48000*1.0884 samples/sec (fast clock)
        blk = 256
        sr_nom = 48000
        dt_fast = blk / (sr_nom * 1.0884)
        t_cur = 100.0
        for _ in range(1200):
            tel.record(t_cur, t_cur + 0.0001, blk, sr_nom)
            t_cur += dt_fast
        info = tel.clock_drift_info(sr_nom)
        self.assertIsNotNone(info["measured_sr"])
        self.assertAlmostEqual(info["clock_ratio"], 1.0884, delta=0.01)
        self.assertGreater(info["drift_pct"], 8.0)

        # Summary and debug_log snapshot expose measured clock
        eng = AudioEngine(sample_rate=48000, block_size=256)
        logs = []
        eng._log = lambda msg, level="INFO": logs.append((level, msg))
        eng.is_active = True
        eng.telemetry = tel
        eng.housekeeping()
        eng.housekeeping()  # must warn only ONCE
        warns = [m for lv, m in logs if "[CLOCK]" in m]
        self.assertEqual(len(warns), 1, warns)
        snap = dict(debug_log.engine_snapshot(eng))
        self.assertIn("measured clock", snap)
        self.assertIn("Hz", snap["measured clock"])

    def test_lookahead_read_block_invalidates_on_position_mismatch(self):
        eng = AudioEngine(sample_rate=48000, block_size=256)
        la = eng._lookahead
        la._seen_gen = la._gen
        la._ring_start_pos = 1000
        la._r = 0
        la._w = 1024
        dst_l = np.zeros(256, dtype=np.float32)
        dst_r = np.zeros(256, dtype=np.float32)
        # Matching position succeeds
        self.assertTrue(la.read_block(1000, 256, dst_l, dst_r))
        # Mismatched expected_pos fails & invalidates ring
        g_before = la._gen
        self.assertFalse(la.read_block(9999, 256, dst_l, dst_r))
        self.assertGreater(la._gen, g_before)


class DecodeAudioFallbackAndWarningTests(unittest.TestCase):
    def test_decode_warns_when_decoded_duration_differs_from_container(self):
        fake_sf = types.SimpleNamespace(
            read=lambda *a, **k: (np.zeros(48000 * 50, dtype=np.float32), 48000),
            info=lambda *a, **k: types.SimpleNamespace(duration=90.0),
        )
        with mock.patch.object(track_mod.shutil, "which", return_value=None):
            with mock.patch.dict("sys.modules", {"soundfile": fake_sf}):
                data, info = track_mod.decode_audio_file("fake_yt.mp3", 48000)
        self.assertEqual(len(data), 48000 * 50)
        self.assertEqual(info["decoder"], "soundfile")
        self.assertTrue(any("differs from container duration" in w for w in info["warnings"]), info["warnings"])

    def test_decode_uses_ffmpeg_when_available_for_mp3(self):
        pcm = (np.ones(48000, dtype="<f4") * 0.1).tobytes()
        fake_run = mock.Mock(return_value=types.SimpleNamespace(returncode=0, stdout=pcm, stderr=b""))
        with mock.patch.object(track_mod.shutil, "which", return_value="/usr/bin/ffmpeg"):
            with mock.patch.object(track_mod.subprocess, "run", fake_run):
                data, info = track_mod.decode_audio_file("song.mp3", 48000)
        self.assertEqual(info["decoder"], "ffmpeg")
        self.assertEqual(len(data), 48000)
        self.assertAlmostEqual(float(data[0]), 0.1, places=5)

    @unittest.skipUnless(HAVE_SF, "real soundfile not installed")
    def test_project_io_load_project_resamples_mismatched_wav(self):
        import project_io
        import soundfile as sf
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "sr44.llproj")
            buf = io.BytesIO()
            sf.write(buf, np.ones(44100, dtype=np.float32) * 0.2, 44100, format="WAV", subtype="FLOAT")
            meta = {
                "version": 1, "sample_rate": 44100,
                "loop_start": 4410, "loop_end": 44100,
                "tracks": [{"id": "t1", "name": "T", "audio_file": "t.wav", "offset": 4410}],
            }
            with zipfile.ZipFile(p, "w") as zf:
                zf.writestr("t.wav", buf.getvalue())
                zf.writestr("project.json", json.dumps(meta))
            tracks, tr = project_io.load_project(p, 48000, target_sample_rate=48000)
        self.assertEqual(tr["sample_rate"], 48000)
        self.assertEqual(tr["source_sample_rate"], 44100)
        self.assertEqual(tr["resampled_tracks"], 1)
        self.assertEqual(tracks[0].length, 48000)
        self.assertEqual(tracks[0].offset, 4800)
        self.assertEqual(tr["loop_start"], 4800)
        self.assertEqual(tr["loop_end"], 48000)


if __name__ == "__main__":
    unittest.main()
