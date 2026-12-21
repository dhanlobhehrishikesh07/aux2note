"""Desk Hex H2: 6-channel ladder, saved setting, column routing. No sound card."""
import json
import os
import tempfile
import unittest
from unittest import mock

import numpy as np

from tests import _stubs  # noqa: F401
from tests.test_quad_stream import BLK as RBLK, make_fake_sd, open_quad, labelled
import desk_quad as dq
import settings_store as ss
from audio_engine import AudioEngine
from output_router import OutputRouter, HEX_MAPS
from spatial_params import PARAM_BY_KEY
from stream_config import StreamConfig, build_ladder

BLK = 64


def moved(cmap):
    """Expected result of routing `labelled` (column k holds k + 1): logical i lands on cmap[i]."""
    want = labelled(channels=6)
    for logical, col in enumerate(cmap):
        want[:, int(col)] = logical + 1
    return want


class LadderTests(unittest.TestCase):
    def test_six_tries_all_six_channel_steps_then_stereo_never_four(self):
        steps = build_ladder(StreamConfig(channels_out=6), False, 48000)
        self.assertEqual([s.channels_out for s in steps], [6, 6, 6, 2, 2, 2])
        self.assertEqual(steps[0].short_label(), "exclusive 48000/64 6ch")


class OpenTests(unittest.TestCase):
    def test_six_opens(self):
        fake, st = make_fake_sd()
        e, logs, step = open_quad(fake, channels=6)
        self.assertEqual(step.channels_out, 6)
        self.assertEqual(st["attempts"][-1]["channels"], (1, 6))
        self.assertFalse([m for lvl, m in logs if lvl == "WARN" and "[QUAD]" in m])

    def test_fallback_goes_to_two_with_one_log_line(self):
        for fake, st in (make_fake_sd(fail_channels_above=4), make_fake_sd(max_out=4)):
            e, logs, step = open_quad(fake, channels=6)
            self.assertEqual(step.channels_out, 2)
            self.assertNotIn(4, [a["channels"][1] for a in st["attempts"]])
            e.quad_sync()                                   # what housekeeping does next
            lines = [m for _, m in logs if "was not possible" in m]
            self.assertEqual(len(lines), 1)
            self.assertIn("6-channel", lines[0])
            self.assertIn("side and rear", lines[0])
            self.assertFalse([m for _, m in logs if "[QUAD]" in m])

    def test_quad_mode_does_not_run_on_a_six_channel_stream(self):
        fake, _ = make_fake_sd()
        e = AudioEngine(sample_rate=48000, block_size=64)
        e.spatial_scene.params.set("output_mode", "multi_speakers")
        e.spatial_scene.layout_preset = "custom"
        from quad_mixer import quad_reason
        self.assertIn("6 output channels", quad_reason(e.spatial_scene, 6))


class SettingsTests(unittest.TestCase):
    def load(self, data):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "settings.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f)
            return ss.load_settings(path)

    def test_old_files_load_and_six_round_trips(self):
        self.assertEqual(self.load({"block_size": 64})["out_channels"], 2)
        self.assertEqual(self.load({"out_channels": 4})["out_channels"], 4)
        self.assertEqual(self.load({"out_channels": 6})["out_channels"], 6)
        self.assertEqual(self.load({"out_channels": 8})["out_channels"], 2)
        self.assertEqual(ss.build_config("MME", False, 48000, 160, 1, 5, out_channels=6).channels_out, 6)


class RouterTests(unittest.TestCase):
    def test_identity(self):
        a = labelled(channels=6)
        self.assertFalse(OutputRouter().route_hex(a, RBLK, "012345"))
        np.testing.assert_array_equal(a, labelled(channels=6))

    def test_swapped_and_cyclic_maps(self):
        for text in ("013245", "230145", "123450", "543210"):
            a = labelled(channels=6)
            self.assertTrue(OutputRouter().route_hex(a, RBLK, text))
            np.testing.assert_array_equal(a, moved(text), err_msg=text)

    def test_every_registry_choice_is_known(self):
        spec = PARAM_BY_KEY["dh_column_map"]
        self.assertEqual(set(spec.choices), set(HEX_MAPS))

    def test_bad_map_narrow_stream_and_extra_columns(self):
        r = OutputRouter()
        for bad in (None, "", "000000", "01234"):
            a = labelled(channels=6)
            self.assertFalse(r.route_hex(a, RBLK, bad))
            np.testing.assert_array_equal(a, labelled(channels=6))
        a = labelled(channels=4)
        self.assertFalse(r.route_hex(a, RBLK, "543210"))
        np.testing.assert_array_equal(a, labelled(channels=4))
        a = labelled(channels=8)
        r.route_hex(a, RBLK, "012345")
        self.assertTrue(np.all(a[:, 6:] == 0))

    def test_scratch_is_reused_and_grows(self):
        r = OutputRouter(max_frames=256)
        scratch = r._scratch
        r.route_hex(labelled(256, 6), 256, "543210")
        self.assertIs(r._scratch, scratch)
        r.route_hex(labelled(1024, 6), 1024, "543210")
        r.route(labelled(2048), 2048, dq.ORIENT_KEYS)       # quad still works after hex
        self.assertEqual(r._scratch.shape, (2048, 6))


class CallbackTests(unittest.TestCase):
    def run_block(self, e):
        out = np.full((BLK, 6), 9.0, dtype=np.float32)      # dirty PortAudio buffer
        e._callback(np.zeros((BLK, 1), dtype=np.float32), out, BLK, None, None)
        return out

    def engine(self, cmap):
        e = AudioEngine(sample_rate=48000, block_size=BLK)
        e.spatial_scene.params.set("dh_column_map", cmap)
        e.set_casio_orientation(dq.ORIENT_KEYS)             # must not touch a hex stream
        return e

    def test_silence_clears_all_six(self):
        self.assertTrue(np.all(self.run_block(self.engine("543210")) == 0))

    def test_front_pair_follows_the_map_and_casio_is_ignored(self):
        for cmap in ("012345", "234501"):
            e = self.engine(cmap)
            e.set_speaker_test("T10")                       # logical columns 0..3
            out = self.run_block(e)
            lit = {c for c in range(6) if np.any(out[:, c])}
            self.assertEqual(lit, {int(cmap[i]) for i in range(4)}, cmap)
            ref = self.engine("012345")
            ref.set_speaker_test("T10")
            base = self.run_block(ref)
            for i in range(4):
                np.testing.assert_array_equal(out[:, int(cmap[i])], base[:, i])


if __name__ == "__main__":
    unittest.main()
