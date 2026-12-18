"""Desk Quad Phase C: 4-channel stream.

Covers out_channels in stream_config / settings_store, the 4 -> 2 fallback ladder, the output
router (the single place that applies casio_orientation), and the engine callback on a fake
4-column output. No sound card, no Tk.
"""
import json
import os
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

from tests import _stubs  # noqa: F401
import audio_engine
import desk_quad as dq
import latency_core
import settings_store as ss
from audio_engine import AudioEngine
from output_router import OutputRouter
from stream_config import (StreamConfig, build_ladder, check_out_channels,
                           SUPPORTED_OUT_CHANNELS)
from tests.fake_stream import make_engine

SR = 48000
BLK = 128
FL, FR, RL, RR = range(4)


def nonzero_columns(a):
    return tuple(i for i in range(a.shape[1]) if np.any(a[:, i] != 0.0))


# --------------------------------------------------------------------------- #
# stream_config
# --------------------------------------------------------------------------- #
class LadderTests(unittest.TestCase):
    def test_stereo_ladder_is_exactly_the_old_one(self):
        steps = build_ladder(StreamConfig(), False, 48000)
        self.assertEqual([(s.exclusive, s.sample_rate, s.channels_out) for s in steps],
                         [(True, 48000, 2), (True, 44100, 2), (False, 48000, 2)])

    def test_quad_ladder_tries_all_four_channel_steps_then_stereo(self):
        steps = build_ladder(StreamConfig(channels_out=4), False, 48000)
        self.assertEqual([(s.exclusive, s.sample_rate, s.channels_out) for s in steps],
                         [(True, 48000, 4), (True, 44100, 4), (False, 48000, 4),
                          (True, 48000, 2), (True, 44100, 2), (False, 48000, 2)])

    def test_quad_ladder_with_tracks_keeps_the_rate(self):
        steps = build_ladder(StreamConfig(sample_rate=44100, channels_out=4), True, 44100)
        self.assertEqual([(s.exclusive, s.sample_rate, s.channels_out) for s in steps],
                         [(True, 44100, 4), (False, 44100, 4), (True, 44100, 2), (False, 44100, 2)])

    def test_quad_shared_only(self):
        steps = build_ladder(StreamConfig(exclusive=False, channels_out=4), False, 48000)
        self.assertEqual([s.channels_out for s in steps], [4, 2])

    def test_labels_mention_channels_only_when_not_stereo(self):
        self.assertEqual(StreamConfig().short_label(), "exclusive 48000/64")
        self.assertEqual(StreamConfig().mode_label(), "WASAPI EXCLUSIVE 48000 Hz / 64")
        self.assertEqual(StreamConfig(channels_out=4).short_label(), "exclusive 48000/64 4ch")
        self.assertEqual(StreamConfig(channels_out=4, exclusive=False).mode_label(),
                         "SHARED 48000 Hz / 64 4ch")

    def test_check_out_channels(self):
        devs = [{"max_output_channels": 2}, {"max_output_channels": 8}]
        self.assertIn("2 channel", check_out_channels(StreamConfig(out_device=0, channels_out=4), devs))
        self.assertIsNone(check_out_channels(StreamConfig(out_device=1, channels_out=4), devs))
        self.assertIsNone(check_out_channels(StreamConfig(out_device=0, channels_out=2), devs))

    def test_check_out_channels_unknown_device_lets_portaudio_decide(self):
        self.assertIsNone(check_out_channels(StreamConfig(out_device=9, channels_out=4), []))
        self.assertIsNone(check_out_channels(StreamConfig(out_device=0, channels_out=4), [{"name": "x"}]))


# --------------------------------------------------------------------------- #
# settings_store
# --------------------------------------------------------------------------- #
class SettingsTests(unittest.TestCase):
    def test_default_is_stereo(self):
        self.assertEqual(ss.DEFAULT_SETTINGS["out_channels"], 2)
        self.assertEqual(ss.sanitize({})["out_channels"], 2)

    def test_old_settings_file_without_the_key_stays_stereo(self):
        old = {"driver": "Windows WASAPI", "exclusive": True, "sample_rate": 44100}
        self.assertEqual(ss.sanitize(old)["out_channels"], 2)

    def test_valid_values_kept_bad_values_become_stereo(self):
        for v in SUPPORTED_OUT_CHANNELS:
            self.assertEqual(ss.sanitize({"out_channels": v})["out_channels"], v)
        for bad in (3, 0, 8, -4, "4", 4.0, True, None, [4]):
            self.assertEqual(ss.sanitize({"out_channels": bad})["out_channels"], 2, bad)

    def test_build_config(self):
        cfg = ss.build_config("Windows WASAPI", True, 48000, 160, 1, 5, split=True, out_channels=4)
        self.assertEqual(cfg.channels_out, 4)
        self.assertEqual(ss.build_config("Windows WASAPI", True, 48000, 160, 1, 5).channels_out, 2)
        self.assertEqual(ss.build_config("MME", False, 48000, 160, 1, 5, out_channels=3).channels_out, 2)
        self.assertEqual(ss.build_config("MME", False, 48000, 160, 1, 5, out_channels="x").channels_out, 2)

    def test_save_and_load_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "settings.json")
            s = dict(ss.DEFAULT_SETTINGS, out_channels=4)
            self.assertTrue(ss.save_settings(s, path))
            self.assertEqual(ss.load_settings(path)["out_channels"], 4)
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["out_channels"], 4)

    def test_auto_choice_does_not_touch_the_channel_count(self):
        self.assertNotIn("out_channels", ss.auto_choice())


# --------------------------------------------------------------------------- #
# output router
# --------------------------------------------------------------------------- #
def labelled(frames=BLK, channels=4):
    """Column c is filled with the constant c + 1, so a move is easy to see."""
    return np.tile(np.arange(1, channels + 1, dtype=np.float32), (frames, 1))


class RouterTests(unittest.TestCase):
    def test_back_panel_leaves_everything(self):
        r = OutputRouter()
        a = labelled()
        self.assertFalse(r.route(a, BLK, dq.ORIENT_BACK))
        np.testing.assert_array_equal(a, labelled())

    def test_keys_swaps_columns_two_and_three_only(self):
        r = OutputRouter()
        a = labelled()
        self.assertTrue(r.route(a, BLK, dq.ORIENT_KEYS))
        self.assertTrue(np.all(a[:, FL] == 1) and np.all(a[:, FR] == 2))
        self.assertTrue(np.all(a[:, RL] == 4) and np.all(a[:, RR] == 3))

    def test_matches_casio_column_map_for_every_orientation(self):
        r = OutputRouter()
        for orient in dq.CASIO_ORIENTATIONS:
            a = labelled()
            r.route(a, BLK, orient)
            cmap = dq.casio_column_map(orient)
            for logical in range(4):             # logical speaker i lands on column cmap[i]
                self.assertTrue(np.all(a[:, cmap[logical]] == logical + 1), (orient, logical))

    def test_routing_twice_is_the_identity(self):
        r = OutputRouter()
        a = labelled()
        r.route(a, BLK, dq.ORIENT_KEYS)
        r.route(a, BLK, dq.ORIENT_KEYS)
        np.testing.assert_array_equal(a, labelled())

    def test_streams_with_fewer_than_four_columns_are_untouched(self):
        r = OutputRouter()
        for ch in (1, 2, 3):
            a = labelled(channels=ch)
            self.assertFalse(r.route(a, BLK, dq.ORIENT_KEYS))
            np.testing.assert_array_equal(a, labelled(channels=ch))

    def test_extra_columns_beyond_four_are_untouched(self):
        r = OutputRouter()
        a = labelled(channels=6)
        r.route(a, BLK, dq.ORIENT_KEYS)
        self.assertTrue(np.all(a[:, 4] == 5) and np.all(a[:, 5] == 6))

    def test_unknown_orientation_never_raises_and_does_nothing(self):
        r = OutputRouter()
        a = labelled()
        self.assertFalse(r.route(a, BLK, "sideways"))
        self.assertFalse(r.route(a, BLK, None))
        np.testing.assert_array_equal(a, labelled())

    def test_only_the_first_frames_rows_are_routed(self):
        r = OutputRouter()
        a = labelled(frames=BLK)
        r.route(a, 10, dq.ORIENT_KEYS)
        self.assertTrue(np.all(a[:10, RL] == 4))
        self.assertTrue(np.all(a[10:, RL] == 3))

    def test_no_allocation_in_normal_use_and_it_grows_for_a_bigger_block(self):
        r = OutputRouter(max_frames=256)
        scratch = r._scratch
        for _ in range(5):
            r.route(labelled(256), 256, dq.ORIENT_KEYS)
        self.assertIs(r._scratch, scratch)
        a = labelled(1024)
        r.route(a, 1024, dq.ORIENT_KEYS)
        self.assertEqual(r._scratch.shape[0], 1024)
        self.assertTrue(np.all(a[:, RL] == 4))

    def test_column_map_helper(self):
        self.assertEqual(OutputRouter.column_map(dq.ORIENT_KEYS), (0, 1, 3, 2))
        self.assertEqual(OutputRouter.column_map("bogus"), (0, 1, 2, 3))


# --------------------------------------------------------------------------- #
# engine callback on a 4-column buffer
# --------------------------------------------------------------------------- #
class CallbackTests(unittest.TestCase):
    def block(self, e, indata=None, channels=4, dirty=True):
        ind = np.zeros((BLK, 1), dtype=np.float32) if indata is None else indata
        out = (np.ones if dirty else np.zeros)((BLK, channels), dtype=np.float32)
        e._callback(ind, out, BLK, None, None)
        return out

    def test_normal_mix_writes_the_front_pair_and_clears_the_rest(self):
        e = make_engine(SR, BLK)
        e.input_monitor_enabled = True
        t = np.arange(BLK) / SR
        ind = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32).reshape(-1, 1)
        out = self.block(e, ind)                       # buffer starts dirty (all ones)
        self.assertEqual(nonzero_columns(out), (FL, FR))
        self.assertTrue(np.all(out[:, RL] == 0.0) and np.all(out[:, RR] == 0.0))

    def test_silence_clears_a_dirty_four_column_buffer(self):
        e = make_engine(SR, BLK)
        out = self.block(e)
        self.assertEqual(nonzero_columns(out), ())

    def test_stereo_buffer_still_works(self):
        e = make_engine(SR, BLK)
        e.input_monitor_enabled = True
        ind = np.full((BLK, 1), 0.2, dtype=np.float32)
        out = np.zeros((BLK, 2), dtype=np.float32)
        e._callback(ind, out, BLK, None, None)
        self.assertEqual(nonzero_columns(out), (FL, FR))

    def test_f12_test_signal_plays_on_the_front_pair_only(self):
        e = make_engine(SR, BLK)
        e.set_test_signal("sine", 0.1)
        out = self.block(e)
        self.assertEqual(nonzero_columns(out), (FL, FR))

    def test_calibration_chirp_plays_on_the_front_pair_only(self):
        e = make_engine(SR, BLK)
        e._calib = latency_core.Calibrator(SR, bursts=2)
        out = np.ones((BLK, 4), dtype=np.float32)
        found = ()
        for _ in range(400):
            e._callback(np.zeros((BLK, 1), dtype=np.float32), out, BLK, None, None)
            found = tuple(sorted(set(found) | set(nonzero_columns(out))))
            if e._calib.done:
                break
        self.assertEqual(found, (FL, FR))

    def test_speaker_test_goes_through_the_router(self):
        e = make_engine(SR, BLK)
        e.set_speaker_test("T8", level_dbfs=-20.0)            # 60 Hz tone to logical RL
        self.assertEqual(nonzero_columns(self.run_blocks(e, 40)), (RL,))
        e.set_casio_orientation(dq.ORIENT_KEYS)               # the project setting
        self.assertEqual(nonzero_columns(self.run_blocks(e, 40)), (RR,))

    def test_orientation_change_applies_on_the_next_block(self):
        e = make_engine(SR, BLK)
        e.set_speaker_test("T8", level_dbfs=-20.0)
        self.run_blocks(e, 40)                                # past the 20 ms fade-in
        before = self.block(e)
        e.spatial_scene.params.set("casio_orientation", dq.ORIENT_KEYS, strict=False)
        after = self.block(e)
        self.assertEqual(nonzero_columns(before), (RL,))
        self.assertEqual(nonzero_columns(after), (RR,))

    def test_front_speakers_are_not_swapped(self):
        e = make_engine(SR, BLK)
        for orient in dq.CASIO_ORIENTATIONS:
            e.set_casio_orientation(orient)
            e.set_speaker_test("T2", targets=("FL",), hold_s=60.0)
            self.assertEqual(nonzero_columns(self.run_blocks(e, 40)), (FL,), orient)
            e.set_speaker_test("T2", targets=("FR",), hold_s=60.0)
            self.assertEqual(nonzero_columns(self.run_blocks(e, 40)), (FR,), orient)

    def test_swap_happens_exactly_once(self):
        """The signal itself writes logical columns; only the router swaps (no double swap)."""
        e = make_engine(SR, BLK)
        sig = e.set_speaker_test("T8", casio_orientation=dq.ORIENT_KEYS)
        self.assertEqual(sig.column_map, (0, 1, 2, 3))
        self.assertEqual(nonzero_columns(self.run_blocks(e, 40)), (RR,))

    def test_orientation_argument_sets_the_setting_and_none_leaves_it(self):
        e = make_engine(SR, BLK)
        e.set_speaker_test("T8", casio_orientation=dq.ORIENT_KEYS)
        self.assertEqual(e.spatial_scene.params["casio_orientation"], dq.ORIENT_KEYS)
        e.set_speaker_test("T8")                              # no argument: setting unchanged
        self.assertEqual(e.spatial_scene.params["casio_orientation"], dq.ORIENT_KEYS)
        with self.assertRaises(ValueError):
            e.set_speaker_test("T8", casio_orientation="sideways")

    def test_capture_sees_the_routed_output(self):
        e = make_engine(SR, BLK)
        e.set_casio_orientation(dq.ORIENT_KEYS)
        e.set_speaker_test("T8", level_dbfs=-20.0)
        self.run_blocks(e, 40)
        seen = {}
        e.capture = types.SimpleNamespace(
            feed=lambda indata, outdata, *a: seen.setdefault("cols", nonzero_columns(outdata.copy())))
        self.block(e)
        self.assertEqual(seen["cols"], (RR,))

    def run_blocks(self, e, n):
        out = np.zeros((n * BLK, 4), dtype=np.float32)
        for b in range(n):
            out[b * BLK:(b + 1) * BLK] = self.block(e)
        return out


# --------------------------------------------------------------------------- #
# open_stream with a fake sounddevice
# --------------------------------------------------------------------------- #
class FakePortAudioError(Exception):
    pass


def make_fake_sd(max_out=8, fail_channels_above=None, fail_always=False):
    """fail_channels_above: Stream() raises when channels_out is larger than this."""
    state = {"attempts": [], "streams": []}

    class WasapiSettings:
        def __init__(self, exclusive=False):
            self.exclusive = exclusive

    class Stream:
        def __init__(self, **kw):
            state["attempts"].append(kw)
            n_out = kw["channels"][1]
            if fail_always:
                raise FakePortAudioError("Device unavailable [PaErrorCode -9985]")
            if fail_channels_above is not None and n_out > fail_channels_above:
                raise FakePortAudioError("Invalid number of channels [PaErrorCode -9998]")
            self.started = False
            state["streams"].append(self)

        def start(self):
            self.started = True

        def stop(self):
            self.started = False

        def close(self):
            pass

    devices = [{"hostapi": 0, "name": "Speakers", "max_output_channels": max_out},
               {"hostapi": 0, "name": "Line In", "max_output_channels": 0}]
    fake = types.SimpleNamespace(
        Stream=Stream, WasapiSettings=WasapiSettings, PortAudioError=FakePortAudioError,
        query_devices=lambda *a, **k: devices,
        query_hostapis=lambda *a, **k: [{"name": "Windows WASAPI"}])
    return fake, state


def open_quad(fake, channels=4, **cfg):
    e = AudioEngine(sample_rate=48000, block_size=64)
    logs = []
    e._log = lambda msg, level="INFO": logs.append((level, msg))
    with mock.patch.object(audio_engine, "sd", fake):
        step = e.open_stream(1, 0, StreamConfig(channels_out=channels, **cfg))
    return e, logs, step


class OpenStreamTests(unittest.TestCase):
    def test_quad_opens_with_four_output_channels(self):
        fake, st = make_fake_sd()
        e, logs, step = open_quad(fake)
        self.assertEqual(len(st["attempts"]), 1)
        self.assertEqual(st["attempts"][0]["channels"], (1, 4))
        self.assertEqual(e.active_config.channels_out, 4)
        self.assertTrue(any("4-channel output" in m and lv == "SUCCESS" for lv, m in logs), logs)
        self.assertFalse(any("rear speakers stay silent" in m for _, m in logs))

    def test_stereo_request_is_unchanged(self):
        fake, st = make_fake_sd()
        e, logs, _ = open_quad(fake, channels=2)
        self.assertEqual(st["attempts"][0]["channels"], (1, 2))
        self.assertEqual(e.mode_name, "WASAPI EXCLUSIVE 48000 Hz / 64")
        self.assertFalse(any("channel output" in m for _, m in logs))

    def test_driver_refuses_four_channels_falls_back_to_two_and_says_why(self):
        fake, st = make_fake_sd(fail_channels_above=2)
        e, logs, _ = open_quad(fake)
        self.assertEqual(e.active_config.channels_out, 2)
        self.assertTrue(e.is_active)
        warn = [m for lv, m in logs if lv == "WARN" and "4-channel output was not possible" in m]
        self.assertEqual(len(warn), 1, logs)
        self.assertIn("Invalid number of channels", warn[0])
        self.assertIn("rear speakers stay silent", warn[0])
        # all three four-channel steps were tried before the first stereo one
        counts = [kw["channels"][1] for kw in st["attempts"]]
        self.assertEqual(counts, [4, 4, 4, 2])

    def test_four_channel_shared_beats_two_channel_exclusive(self):
        """Exclusive refuses 4 channels, shared accepts them: the rear pair is kept."""
        fake, st = make_fake_sd()
        orig = fake.Stream

        def picky(**kw):
            if "extra_settings" in kw and kw["channels"][1] > 2:
                st["attempts"].append(kw)
                raise FakePortAudioError("Unsupported format [PaErrorCode -9997]")
            return orig(**kw)
        fake.Stream = picky
        e, logs, _ = open_quad(fake)
        self.assertEqual(e.active_config.channels_out, 4)
        self.assertFalse(e.active_config.exclusive)

    def test_device_with_two_channels_skips_the_four_channel_steps(self):
        fake, st = make_fake_sd(max_out=2)
        e, logs, _ = open_quad(fake)
        self.assertEqual(e.active_config.channels_out, 2)
        self.assertEqual([kw["channels"][1] for kw in st["attempts"]], [2])      # never tried 4
        self.assertTrue(any("offers 2 channel" in m for _, m in logs))
        self.assertTrue(any("rear speakers stay silent" in m for _, m in logs))

    def test_everything_fails_still_raises_a_clear_error(self):
        fake, _ = make_fake_sd(fail_always=True)
        e = AudioEngine(sample_rate=48000, block_size=64)
        e._log = lambda *a, **k: None
        with mock.patch.object(audio_engine, "sd", fake):
            with self.assertRaises(RuntimeError) as cm:
                e.open_stream(1, 0, StreamConfig(channels_out=4))
        self.assertIn("No audio mode could be opened", str(cm.exception))
        self.assertFalse(e.is_active)

    def test_speaker_test_warning_depends_on_the_real_stream(self):
        fake, _ = make_fake_sd()
        e, logs, _ = open_quad(fake)                       # 4 channels: no warning
        e.set_speaker_test("T8")
        self.assertFalse(any(lv == "WARN" and "cannot be heard" in m for lv, m in logs))
        fake2, _ = make_fake_sd(fail_channels_above=2)
        e2, logs2, _ = open_quad(fake2)
        e2.set_speaker_test("T8")
        self.assertTrue(any(lv == "WARN" and "RL cannot be heard" in m for lv, m in logs2))

    def test_split_stream_gets_the_channel_count(self):
        fake, st = make_fake_sd()
        made = {}

        class FakeSplit:
            def __init__(self, in_dev, out_dev, rate, block, channels_out, cb, **kw):
                made["channels_out"] = channels_out

            def start(self):
                pass

            def stop(self):
                pass

            def close(self):
                pass
        with mock.patch.object(audio_engine, "SplitStream", FakeSplit):
            open_quad(fake, split=True)
        self.assertEqual(made["channels_out"], 4)


if __name__ == "__main__":
    unittest.main()
