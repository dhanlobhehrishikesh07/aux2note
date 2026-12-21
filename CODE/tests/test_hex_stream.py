"""Desk Hex Phase H2: 6-channel stream ladder (6 -> 2), settings, N-column router."""
import json
import os
import tempfile
import unittest
from unittest import mock

import numpy as np

from tests import _stubs  # noqa: F401
import audio_engine
import settings_store as ss
from audio_engine import AudioEngine
from output_router import OutputRouter
from stream_config import StreamConfig, SUPPORTED_OUT_CHANNELS, build_ladder, check_out_channels
from tests.test_quad_stream import make_fake_sd, labelled, nonzero_columns
from tests.fake_stream import make_engine

SR = 48000
BLK = 128


class HexLadderAndSettingsTests(unittest.TestCase):
    def test_hex_ladder_goes_six_to_two_never_four(self):
        steps = build_ladder(StreamConfig(channels_out=6), False, 48000)
        self.assertEqual(
            [(s.exclusive, s.sample_rate, s.channels_out) for s in steps],
            [
                (True, 48000, 6), (True, 44100, 6), (False, 48000, 6),
                (True, 48000, 2), (True, 44100, 2), (False, 48000, 2),
            ],
        )
        self.assertNotIn(4, [s.channels_out for s in steps])

    def test_hex_shared_ladder_is_six_then_two(self):
        steps = build_ladder(StreamConfig(exclusive=False, channels_out=6), False, 48000)
        self.assertEqual([s.channels_out for s in steps], [6, 2])

    def test_supported_out_channels_and_settings_round_trip(self):
        self.assertEqual(SUPPORTED_OUT_CHANNELS, (2, 4, 6))
        self.assertEqual(ss.sanitize({"out_channels": 6})["out_channels"], 6)
        self.assertEqual(ss.sanitize({"out_channels": 5})["out_channels"], 2)
        self.assertEqual(ss.sanitize({})["out_channels"], 2)
        cfg = ss.build_config("Windows WASAPI", True, 48000, 160, 1, 5, split=True, out_channels=6)
        self.assertEqual(cfg.channels_out, 6)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "settings.json")
            self.assertTrue(ss.save_settings(dict(ss.DEFAULT_SETTINGS, out_channels=6), path))
            self.assertEqual(ss.load_settings(path)["out_channels"], 6)
            # Old settings file without out_channels stays stereo
            old_path = os.path.join(d, "old.json")
            with open(old_path, "w", encoding="utf-8") as fh:
                json.dump({"driver": "Windows WASAPI", "sample_rate": 48000}, fh)
            self.assertEqual(ss.load_settings(old_path)["out_channels"], 2)

    def test_check_out_channels_six(self):
        devs = [{"max_output_channels": 2}, {"max_output_channels": 4}, {"max_output_channels": 6}]
        self.assertIn("5.1", check_out_channels(StreamConfig(out_device=0, channels_out=6), devs))
        self.assertIn("4 channel", check_out_channels(StreamConfig(out_device=1, channels_out=6), devs))
        self.assertIsNone(check_out_channels(StreamConfig(out_device=2, channels_out=6), devs))


class HexRouterTests(unittest.TestCase):
    def test_identity_map_leaves_six_columns_unchanged(self):
        r = OutputRouter()
        a = labelled(BLK, 6)
        self.assertFalse(r.route(a, BLK, "0,1,2,3,4,5", n_channels=6))
        np.testing.assert_array_equal(a, labelled(BLK, 6))

    def test_swapped_six_channel_map_permutes_exact_columns(self):
        r = OutputRouter()
        a = labelled(BLK, 6)
        cmap = "0,1,3,2,5,4"
        self.assertTrue(r.route(a, BLK, cmap, n_channels=6))
        expected = [1, 2, 4, 3, 6, 5]
        for col, val in enumerate(expected):
            self.assertTrue(np.all(a[:, col] == val), col)

    def test_clear_unused_zeroes_columns_beyond_six(self):
        r = OutputRouter()
        a = labelled(BLK, 8)
        r.route(a, BLK, "0,1,2,3,4,5", n_channels=6, clear_unused=True)
        self.assertTrue(np.all(a[:, 6:] == 0.0))
        self.assertTrue(np.all(a[:, 5] == 6))

    def test_invalid_six_map_falls_back_to_identity_no_raise(self):
        r = OutputRouter()
        a = labelled(BLK, 6)
        self.assertFalse(r.route(a, BLK, "bad_map", n_channels=6))
        np.testing.assert_array_equal(a, labelled(BLK, 6))

    def test_no_allocation_in_steady_state(self):
        r = OutputRouter(max_frames=256, max_channels=8)
        scratch = r._scratch
        for _ in range(10):
            r.route(labelled(256, 6), 256, "0,1,3,2,4,5", n_channels=6)
        self.assertIs(r._scratch, scratch)


class HexOpenStreamTests(unittest.TestCase):
    def _open(self, fake, channels=6, **cfg):
        e = AudioEngine(sample_rate=48000, block_size=64)
        logs = []
        e._log = lambda msg, level="INFO": logs.append((level, msg))
        with mock.patch.object(audio_engine, "sd", fake):
            step = e.open_stream(1, 0, StreamConfig(channels_out=channels, **cfg))
        return e, logs, step

    def test_six_channel_opens_cleanly(self):
        fake, st = make_fake_sd(max_out=6)
        e, logs, _ = self._open(fake, channels=6)
        self.assertEqual(e.active_config.channels_out, 6)
        self.assertEqual(st["attempts"][0]["channels"], (1, 6))
        self.assertTrue(any("6-channel output: FL FR SL SR RL RR" in m and lv == "SUCCESS" for lv, m in logs), logs)

    def test_six_channel_fallback_logs_once_and_skips_four(self):
        fake, st = make_fake_sd(max_out=6, fail_channels_above=4)
        e, logs, _ = self._open(fake, channels=6)
        self.assertEqual(e.active_config.channels_out, 2)
        self.assertEqual([kw["channels"][1] for kw in st["attempts"]], [6, 6, 6, 2])
        warns = [m for lv, m in logs if lv == "WARN" and "6-channel output was not possible" in m]
        self.assertEqual(len(warns), 1, logs)

    def test_callback_routes_six_channels_with_dh_column_map(self):
        e = make_engine(SR, BLK)
        e.active_config = StreamConfig(sample_rate=SR, block_size=BLK, channels_out=6)
        e.is_active = True
        e.set_hex_column_map("0,1,3,2,4,5")
        e.set_speaker_test("T2", targets=("SL",), level_dbfs=-20.0)
        out = np.zeros((BLK * 30, 6), dtype=np.float32)
        for b in range(30):
            e._callback(np.zeros((BLK, 1), dtype=np.float32), out[b * BLK:(b + 1) * BLK], BLK, None, None)
        # Logical SL is col 2, mapped to physical col 3
        self.assertEqual(nonzero_columns(out), (3,))


if __name__ == "__main__":
    unittest.main()
