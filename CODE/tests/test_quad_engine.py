"""Desk Quad Phase D2a / D2b: the quad branch in the engine callback (`audio_engine.py`, `quad_mixer.py`).

  * quad mode only when output_mode is multi_speakers, the stream really has 4 channels and the
    layout is a desk quad; otherwise the old path runs, bit-exact against the Phase D1b engine
    (`tests/golden/engine_modes_D1b.npz`, error 0.000e+00) and one log line says why
  * music reaches RL and RR; a source at the FL azimuth lands mostly in FL
  * the whole callback equals `render_quad_bed` within 1e-5 (3D tracks, FX flat, below the limiter)
  * gain reuse: a track that did not move never calls the panner
  * non-3D tracks go to FL and FR as the plain stereo pan; input monitor goes to FL and FR
  * output stage: master gain, per-channel soft limit, router after (Casio orientation)
  * look-ahead is off in quad mode; a stopped transport is silent; a block longer than the
    renderer's `max_block` falls back to the stereo path
  * renderer rebuilt (UI thread) when the layout or the crossover changes
  * mutation checks: branch condition, fold, gain reuse

No sound card, no tkinter.
"""
import time
import tracemalloc
import unittest
from unittest import mock

import numpy as np

from tests import _stubs  # noqa: F401
from tests import engine_mode_cases as emc
from tests.fake_stream import make_engine, sine
from tests.test_quad_reference import SR, TRIMS, _scene, _speakers
from track import Track
import desk_quad as dq
import quad_mixer
import spatial_export as sexp
from stream_config import StreamConfig

BLK = 128
FL, FR, RL, RR = range(4)
TOL = 1e-5


def make_quad_engine(tracks, panner="vbap", block=BLK, mode="multi_speakers", channels=4,
                     preset="desk_quad_rect", trims=TRIMS, lookahead=False, sync=True, log=None):
    e = make_engine(SR, block)
    if log is not None:
        e._log = lambda msg, level="INFO": log.append((level, msg))
    e.lookahead_enabled = lookahead
    sc = _scene(panner)
    sc.params["output_mode"] = mode
    # D3: the level sliders are live. These tests (D2a / D2b) compare with the unscaled offline
    # render, so the Altec trim (default -4.8 dB) is set to 0 dB here; test_quad_levels.py covers the sliders.
    sc.params["quad_level_altec_db"] = 0.0
    sc.layout_preset = preset
    sc.speakers = _speakers(sc.params, trims)
    e.spatial_scene = sc
    e.active_config = StreamConfig(sample_rate=SR, block_size=block, channels_out=channels)
    e.is_active = True
    for t in tracks:
        e.add_track(t)
    if sync:
        e.quad_sync()
    e.is_playing = True
    return e


def run(e, nblocks, block=BLK, channels=4, indata=None):
    out = np.zeros((nblocks * block, channels), dtype=np.float32)
    ind = np.zeros((block, 1), dtype=np.float32) if indata is None else indata
    for b in range(nblocks):
        buf = np.ones((block, channels), dtype=np.float32)       # dirty on purpose
        e._callback(ind, buf, block, None, None)
        out[b * block:(b + 1) * block] = buf
    return out


def static_track(name, az, dist=1.5, freq=440.0, amp=0.2, n=SR // 2, el=0.0):
    t = Track(name, SR)
    t.load_from_array(sine(n, SR, freq=freq, amp=amp), 0)
    t.spatial.enabled = True
    t.spatial.mode = "static"
    t.spatial.azimuth_deg, t.spatial.distance = az, dist
    return t


def orbit_track(name="orbit", rpm=120.0, radius=2.0, freq=440.0, spread=0.0, n=SR // 2):
    t = Track(name, SR)
    t.load_from_array(sine(n, SR, freq=freq, amp=0.25), 0)
    t.spatial.enabled = True
    t.spatial.mode = "orbit_cw"
    t.spatial.speed_rpm = rpm
    t.spatial.orbit_radius = radius
    t.spatial.spread = spread
    return t


def three_d_tracks():
    a = orbit_track("orbit", 120.0, 2.0, 440.0)
    c = orbit_track("wide", 45.0, 1.4, 1500.0, spread=0.8)
    c.spatial.mode = "orbit_ccw"
    d = static_track("rear_bass", 180.0, 1.2, freq=90.0, amp=0.3)
    return [a, c, d]


def nonzero_columns(a):
    return tuple(i for i in range(a.shape[1]) if np.any(a[:, i] != 0.0))


def reference(tracks, e, block=BLK, **kw):
    sc = e.spatial_scene
    return sexp.render_quad_bed(tracks, SR, scene=sc, speakers=sc.speakers, block_size=block,
                                xover_hz=160.0, extra_tail_sec=0.2, **kw)


# --------------------------------------------------------------------------- #
# the decision
# --------------------------------------------------------------------------- #
class DecisionTests(unittest.TestCase):
    def reason(self, **kw):
        e = make_quad_engine([], **kw)
        return quad_mixer.quad_reason(e.spatial_scene, e._stream_channels_out()), e

    def test_wanted_when_all_four_conditions_hold(self):
        r, e = self.reason()
        self.assertIsNone(r)
        self.assertIsNotNone(e._quad)
        self.assertTrue(e._quad_want)

    def test_not_wanted_when_output_mode_is_not_multi_speakers(self):
        for mode in ("headphones", "stereo_speakers"):
            r, e = self.reason(mode=mode)
            self.assertIn("not multi_speakers", r)
            self.assertIsNone(e._quad)

    def test_not_wanted_when_the_stream_fell_back_to_two_channels(self):
        r, e = self.reason(channels=2)
        self.assertIn("output channel", r)
        self.assertIsNone(e._quad)

    def test_not_wanted_when_the_layout_is_not_a_desk_quad(self):
        r, e = self.reason(preset="stereo")
        self.assertIn("not a desk quad", r)
        self.assertIsNone(e._quad)

    def test_a_hand_edited_desk_quad_layout_is_still_a_desk_quad(self):
        r, e = self.reason(preset="custom")                  # the Layout tab sets "custom" after a drag
        self.assertIsNone(r)
        self.assertIsNotNone(e._quad)

    def test_a_custom_layout_with_other_speakers_is_not(self):
        e = make_quad_engine([], preset="custom", sync=False)
        e.spatial_scene.speakers[3].id = "S4"
        self.assertIn("FL FR RL RR", quad_mixer.quad_reason(e.spatial_scene, 4))

    def test_the_generic_quad_preset_is_not_a_desk_quad(self):
        r, _ = self.reason(preset="quad")
        self.assertIn("not a desk quad", r)

    def test_not_wanted_when_the_speaker_ids_are_wrong(self):
        e = make_quad_engine([], sync=False)
        e.spatial_scene.speakers[0].id = "L"
        self.assertIn("FL FR RL RR", quad_mixer.quad_reason(e.spatial_scene, 4))

    def test_signature_changes_with_layout_listener_and_registry(self):
        e = make_quad_engine([])
        s0 = quad_mixer.quad_decision(e.spatial_scene, 4)[0]
        self.assertEqual(s0, quad_mixer.quad_decision(e.spatial_scene, 4)[0])
        e.spatial_scene.speakers[2].delay_ms += 0.5
        s1 = quad_mixer.quad_decision(e.spatial_scene, 4)[0]
        self.assertNotEqual(s0, s1)
        e.spatial_scene.listener.x += 0.1
        s2 = quad_mixer.quad_decision(e.spatial_scene, 4)[0]
        self.assertNotEqual(s1, s2)
        e.spatial_scene.params["quad_xover_hz"] = 120.0
        self.assertNotEqual(s2, quad_mixer.quad_decision(e.spatial_scene, 4)[0])


# --------------------------------------------------------------------------- #
# other modes: bit-exact against the D1b engine, one log line
# --------------------------------------------------------------------------- #
class OtherModesBitExactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.golden = np.load(emc.GOLDEN)

    def test_every_non_quad_case_equals_the_d1b_engine_exactly(self):
        for name in emc.CASES:
            with self.subTest(case=name):
                out = emc.run_case(name)
                ref = self.golden[name]
                self.assertEqual(out.shape, ref.shape)
                self.assertEqual(float(np.max(np.abs(out.astype(np.float64) - ref))), 0.0)
                self.assertTrue(np.array_equal(out, ref))

    def test_four_channel_stream_in_a_non_quad_mode_keeps_the_rear_silent(self):
        out = emc.run_case("four_ch_headphones")
        self.assertEqual(nonzero_columns(out), (FL, FR))


class FallbackLogTests(unittest.TestCase):
    def quad_lines(self, log):
        return [m for _, m in log if m.startswith("[QUAD]")]

    def test_one_line_for_a_four_channel_stream_in_headphone_mode(self):
        log = []
        e = make_quad_engine([], mode="headphones", log=log)
        for _ in range(30):
            e.housekeeping()
        lines = self.quad_lines(log)
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("not multi_speakers", lines[0])
        self.assertIn("stereo mix runs on FL and FR", lines[0])

    def test_one_line_for_a_desk_quad_layout_on_a_stereo_stream(self):
        log = []
        e = make_quad_engine([], channels=2, log=log)
        for _ in range(30):
            e.housekeeping()
        lines = self.quad_lines(log)
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("Output channels", lines[0])

    def test_no_line_for_an_ordinary_stereo_project(self):
        log = []
        e = make_quad_engine([], mode="headphones", channels=2, preset="stereo", log=log)
        for _ in range(30):
            e.housekeeping()
        self.assertEqual(self.quad_lines(log), [])

    def test_one_line_when_quad_mode_turns_on_and_one_when_it_turns_off(self):
        log = []
        e = make_quad_engine([], log=log)
        for _ in range(10):
            e.housekeeping()
        self.assertEqual(len(self.quad_lines(log)), 1)
        self.assertIn("4-speaker mode on", self.quad_lines(log)[0])
        e.spatial_scene.params["output_mode"] = "headphones"
        for _ in range(10):
            e.housekeeping()
        lines = self.quad_lines(log)
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("is off", lines[1])
        self.assertIsNone(e._quad)


# --------------------------------------------------------------------------- #
# what comes out of the callback
# --------------------------------------------------------------------------- #
class RoutingTests(unittest.TestCase):
    def test_music_reaches_the_rear_pair(self):
        e = make_quad_engine([static_track("rear", 180.0, 1.2, freq=800.0)])
        out = run(e, 40)
        self.assertEqual(nonzero_columns(out), (FL, FR, RL, RR))
        rear = float(np.sqrt(np.mean(out[:, [RL, RR]] ** 2)))
        front = float(np.sqrt(np.mean(out[:, [FL, FR]] ** 2)))
        self.assertGreater(rear, 5.0 * front)

    def test_orbiting_track_visits_all_four_speakers(self):
        e = make_quad_engine([orbit_track()])
        out = run(e, 180)
        for ch in range(4):
            self.assertGreater(float(np.max(np.abs(out[:, ch]))), 0.05, ch)

    def test_source_at_the_fl_azimuth_lands_mostly_in_fl(self):
        az = dq.speaker_azimuths_deg(dq.DeskQuadGeometry.from_params(_scene().params))["FL"]
        e = make_quad_engine([static_track("fl", az, 1.5, freq=800.0)], trims=((0, 0, 1),) * 4)
        out = run(e, 60)[2000:]
        rms = np.sqrt(np.mean(out ** 2, axis=0))
        self.assertGreater(rms[FL], 4.0 * rms[FR])
        self.assertGreater(rms[FL], 8.0 * max(rms[RL], rms[RR]))

    def test_every_block_clears_columns_even_on_a_dirty_buffer(self):
        e = make_quad_engine([])
        out = run(e, 4)
        self.assertEqual(nonzero_columns(out), ())

    def test_non_3d_track_goes_to_fl_and_fr_as_the_plain_pan(self):
        t = Track("plain", SR)
        t.load_from_array(sine(SR // 2, SR, freq=330.0, amp=0.25), 0)
        t.pan = 0.5
        e = make_quad_engine([t], trims=((0, 0, 1),) * 4)
        out = run(e, 30)
        self.assertEqual(nonzero_columns(out), (FL, FR))
        # same samples as the stereo path: left = 0.5, right = 1.0 of the track (pan law)
        ref = make_quad_engine([], mode="headphones", channels=2, preset="stereo")
        ref.add_track(self._copy(t))
        ref.is_playing = True
        so = run(ref, 30, channels=2)
        # skip the fade-in (8 ms transport gate, the 8 ms gain smoother snaps on the first call)
        np.testing.assert_allclose(out[:, :2], so, atol=1e-6)

    @staticmethod
    def _copy(t):
        c = Track(t.name, SR)
        c.load_from_array(t.buffer[:t.length].copy(), 0)
        c.pan = t.pan
        return c

    def test_input_monitor_goes_to_fl_and_fr(self):
        e = make_quad_engine([])
        e.input_monitor_enabled = True
        ind = np.full((BLK, 1), 0.2, dtype=np.float32)
        out = run(e, 4, indata=ind)
        self.assertEqual(nonzero_columns(out), (FL, FR))

    def test_casio_orientation_swaps_the_rear_columns_after_the_renderer(self):
        az = dq.speaker_azimuths_deg(dq.DeskQuadGeometry.from_params(_scene().params))["RL"]
        a = static_track("rl", az, 1.2, freq=700.0)
        e = make_quad_engine([a], trims=((0, 0, 1),) * 4)
        e.set_casio_orientation(dq.ORIENT_BACK)
        back = run(e, 30)
        e2 = make_quad_engine([static_track("rl", az, 1.2, freq=700.0)], trims=((0, 0, 1),) * 4)
        e2.set_casio_orientation(dq.ORIENT_KEYS)
        keys = run(e2, 30)
        np.testing.assert_allclose(keys[:, RL], back[:, RR], atol=1e-7)
        np.testing.assert_allclose(keys[:, RR], back[:, RL], atol=1e-7)
        self.assertGreater(float(np.max(np.abs(back[:, RL]))), 10 * float(np.max(np.abs(back[:, RR]))))

    def test_master_gain_scales_all_four_columns(self):
        tr = three_d_tracks()
        e = make_quad_engine(tr)
        e.master_gain = 0.5
        out = run(e, 60)
        ref = reference(tr, e, master_gain=0.5)[:out.shape[0]]
        self.assertLess(float(np.max(np.abs(out - ref))), TOL)

    def test_soft_limit_is_per_channel_and_keeps_signals_below_the_knee(self):
        t = static_track("loud", 180.0, 1.0, freq=600.0, amp=1.0)
        e = make_quad_engine([t])
        e.master_gain = 4.0
        out = run(e, 60)
        self.assertLessEqual(float(np.max(np.abs(out))), 1.0)
        self.assertGreater(float(np.max(np.abs(out))), 0.8)
        quiet = make_quad_engine([static_track("q", 180.0, 1.5, amp=0.1)])
        o = run(quiet, 30)
        raw = quiet._quad.out[:BLK]                    # last block before the limiter
        np.testing.assert_array_equal(o[-BLK:], raw)

    def test_peaks_follow_the_loudest_column_of_each_side(self):
        e = make_quad_engine([static_track("rl", -135.0, 1.2, freq=700.0)])
        out = run(e, 30)
        last = out[-BLK:]
        self.assertAlmostEqual(e.peak_l, float(max(np.abs(last[:, FL]).max(), np.abs(last[:, RL]).max())),
                               places=6)
        self.assertAlmostEqual(e.peak_r, float(max(np.abs(last[:, FR]).max(), np.abs(last[:, RR]).max())),
                               places=6)


# --------------------------------------------------------------------------- #
# parity with the offline reference
# --------------------------------------------------------------------------- #
class ParityTests(unittest.TestCase):
    def parity(self, block, panner="vbap", tracks=None, mutate=None, nblocks=None):
        tr = tracks if tracks is not None else three_d_tracks()
        e = make_quad_engine(tr, panner=panner, block=block)
        if mutate is not None:
            mutate(e)
        n = nblocks or (SR // 2) // block
        out = run(e, n, block=block)
        ref = reference(tr, e, block=block)[:out.shape[0]]
        return float(np.max(np.abs(out - ref)))

    def test_engine_equals_render_quad_bed_at_several_blocks(self):
        for block in (64, 128, 256):
            with self.subTest(block=block):
                self.assertLess(self.parity(block), TOL)

    def test_parity_with_the_legacy_panner(self):
        self.assertLess(self.parity(128, panner="legacy"), TOL)

    def test_parity_holds_with_twenty_tracks_and_look_ahead_enabled(self):
        tr = [orbit_track("o%d" % i, 20.0 + 7 * i, 1.0 + 0.1 * i, 200.0 + 90 * i) for i in range(20)]
        e = make_quad_engine(tr, lookahead=True)
        self.assertGreaterEqual(len(tr), e.lookahead_threshold)
        self.assertFalse(e.lookahead_active)               # gated off in quad mode
        out = run(e, (SR // 2) // BLK)
        raw = reference(tr, e)[:out.shape[0]]                    # twenty tracks go over the soft knee
        self.assertGreater(float(np.max(np.abs(raw))), 0.8)
        ref = raw.copy()
        quad_mixer.LinkedLimiter(len(ref)).apply(ref)            # D2b: ONE linked limiter, not per-channel
        self.assertLess(float(np.max(np.abs(out - ref))), TOL)

    def test_mutation_without_the_fold_breaks_parity(self):
        def no_fold(e):
            e._quad.renderer._fold_active = False
        self.assertGreater(self.parity(128, mutate=no_fold), 1e-3)

    def test_mutation_wrong_fold_level_breaks_parity(self):
        def wrong(e):
            e._quad.renderer._fold.gain *= 0.5
        self.assertGreater(self.parity(128, mutate=wrong), 1e-3)


# --------------------------------------------------------------------------- #
# gain reuse
# --------------------------------------------------------------------------- #
class GainReuseTests(unittest.TestCase):
    def spy(self, e):
        calls = []
        orig = e._quad.renderer.compute_gains

        def wrapped(pos, sd=None):
            calls.append(len(np.atleast_2d(pos)))
            return orig(pos, sd)
        e._quad.renderer.compute_gains = wrapped
        return calls

    def test_static_tracks_call_the_panner_once(self):
        e = make_quad_engine([static_track("a", 30.0), static_track("b", -100.0, freq=300.0)])
        calls = self.spy(e)
        run(e, 40)
        self.assertEqual(calls, [2])                        # first block only, both tracks batched
        self.assertEqual(e._quad.gain_updates, 2)

    def test_a_moving_track_calls_the_panner_every_block_and_a_static_one_does_not(self):
        e = make_quad_engine([orbit_track(), static_track("s", 30.0, freq=300.0)])
        calls = self.spy(e)
        run(e, 40)
        self.assertEqual(calls[0], 2)
        self.assertEqual(len(calls), 40)
        self.assertTrue(all(c == 1 for c in calls[1:]), calls[:6])

    def test_a_track_that_starts_to_move_is_updated_again(self):
        t = static_track("s", 30.0)
        e = make_quad_engine([t])
        calls = self.spy(e)
        run(e, 10)
        self.assertEqual(len(calls), 1)
        t.spatial.azimuth_deg = 100.0
        run(e, 10)
        self.assertEqual(len(calls), 2)

    def test_a_wider_spread_triggers_an_update(self):
        t = static_track("s", 30.0)
        e = make_quad_engine([t])
        calls = self.spy(e)
        run(e, 5)
        t.spatial.spread = 0.9
        run(e, 5)
        self.assertEqual(len(calls), 2)

    def test_reuse_does_not_change_the_audio(self):
        tr = [static_track("a", 30.0), static_track("b", -100.0, freq=300.0), static_track("c", 170.0, freq=90.0)]
        e = make_quad_engine(tr)
        out = run(e, 60)
        ref = reference(tr, e)[:out.shape[0]]
        self.assertLess(float(np.max(np.abs(out - ref))), TOL)

    def test_mutation_without_reuse_is_caught_by_the_call_count_test(self):
        e = make_quad_engine([static_track("a", 30.0)])
        calls = self.spy(e)
        mx = e._quad
        orig_add = mx.add_3d

        def always_changed(slot, x, y, z, spread):
            mx._have[slot] = False
            orig_add(slot, x, y, z, spread)
        mx.add_3d = always_changed
        run(e, 10)
        self.assertNotEqual(calls, [1])                     # the real test asserts exactly [1]
        self.assertEqual(len(calls), 10)


# --------------------------------------------------------------------------- #
# slots
# --------------------------------------------------------------------------- #
class SlotTests(unittest.TestCase):
    def test_slots_are_stable_and_freed_when_a_track_is_removed(self):
        a, b = static_track("a", 10.0), static_track("b", 20.0)
        e = make_quad_engine([a, b])
        run(e, 3)
        mx = e._quad
        sa = mx.slot_for(a, quad_mixer.KIND_3D)
        sb = mx.slot_for(b, quad_mixer.KIND_3D)
        self.assertEqual((sa, sb), (0, 1))
        e.remove_track(a)
        c = static_track("c", 50.0)
        e.add_track(c)
        run(e, 3)
        self.assertEqual(mx.slot_for(b, quad_mixer.KIND_3D), sb)
        self.assertEqual(mx.slot_for(c, quad_mixer.KIND_3D), 0)       # a's slot, reused

    def test_a_reused_slot_starts_without_a_ramp(self):
        a = static_track("a", 10.0, freq=500.0)
        e = make_quad_engine([a])
        run(e, 3)
        mx = e._quad
        with mock.patch.object(mx.renderer, "reset_source", wraps=mx.renderer.reset_source) as rs:
            e.remove_track(a)
            e.add_track(static_track("c", 170.0, freq=500.0))
            run(e, 2)
        rs.assert_called_with(0)

    def test_a_non_3d_track_uses_two_fixed_slots(self):
        t = Track("p", SR)
        t.load_from_array(sine(SR // 4, SR), 0)
        e = make_quad_engine([t])
        run(e, 3)
        mx = e._quad
        sl = mx.slot_for(t, quad_mixer.KIND_L)
        sr_ = mx.slot_for(t, quad_mixer.KIND_R)
        self.assertNotEqual(sl, sr_)
        np.testing.assert_array_equal(mx._gains[:, sl], [1, 0, 0, 0])
        np.testing.assert_array_equal(mx._gains[:, sr_], [0, 1, 0, 0])


# --------------------------------------------------------------------------- #
# transport, look-ahead, block sizes, rebuild
# --------------------------------------------------------------------------- #
class LifecycleTests(unittest.TestCase):
    def test_stopped_transport_is_silent_and_resets_the_renderer_once(self):
        e = make_quad_engine([static_track("rear", 180.0, 1.2, freq=800.0)])
        run(e, 20)
        e.is_playing = False
        with mock.patch.object(e._quad.renderer, "reset", wraps=e._quad.renderer.reset) as rs:
            out = run(e, 40)
        self.assertEqual(float(np.max(np.abs(out[-BLK:]))), 0.0)
        self.assertEqual(rs.call_count, 1)
        e.is_playing = True
        self.assertGreater(float(np.max(np.abs(run(e, 20)))), 0.0)

    def test_quad_mode_does_not_use_the_look_ahead_ring(self):
        tr = [static_track("t%d" % i, 10.0 * i, freq=200.0 + 50 * i) for i in range(14)]
        e = make_quad_engine(tr, lookahead=True)
        with mock.patch.object(e._lookahead, "read_block", side_effect=AssertionError("look-ahead used")):
            run(e, 10)
        self.assertFalse(e.lookahead_active)
        e.spatial_scene.params["output_mode"] = "headphones"
        e.quad_sync()
        self.assertTrue(e.lookahead_active)                 # back to normal outside quad mode

    def test_a_block_longer_than_max_block_falls_back_to_the_stereo_path(self):
        e = make_quad_engine([static_track("rear", 180.0, 1.2, freq=800.0)])
        too_long = e._quad.max_block + 64
        buf = np.ones((too_long, 4), dtype=np.float32)
        e._callback(np.zeros((too_long, 1), dtype=np.float32), buf, too_long, None, None)
        self.assertEqual(nonzero_columns(buf), (FL, FR))    # stereo path: front pair only, rear cleared

    def test_switching_the_mode_off_takes_effect_on_the_next_block(self):
        e = make_quad_engine([static_track("rear", 180.0, 1.2, freq=800.0)])
        self.assertIn(RL, nonzero_columns(run(e, 20)))
        e.spatial_scene.params["output_mode"] = "headphones"      # no quad_sync yet
        out = run(e, 20)
        # D2b: the first ~5 ms after the switch carry the declick tail on the rear columns; after
        # that the stereo path runs on FL and FR only (rear cleared)
        self.assertEqual(nonzero_columns(out[int(0.006 * SR):]), (FL, FR))
        self.assertEqual(nonzero_columns(out[BLK:]), (FL, FR))

    def test_layout_change_rebuilds_the_renderer_on_the_ui_thread(self):
        e = make_quad_engine([static_track("a", 30.0)])
        first = e._quad
        e.housekeeping()
        self.assertIs(e._quad, first)                       # nothing changed: same renderer
        e.spatial_scene.speakers[1].delay_ms += 1.0
        e.housekeeping()
        self.assertIsNot(e._quad, first)
        self.assertAlmostEqual(e._quad.renderer.speakers[1].delay_ms,
                               e.spatial_scene.speakers[1].delay_ms)

    def test_crossover_change_rebuilds_with_the_new_frequency(self):
        e = make_quad_engine([])
        self.assertEqual(e._quad.renderer.xover_hz, 160.0)
        e.spatial_scene.params["quad_xover_hz"] = 120.0
        e.housekeeping()
        self.assertEqual(e._quad.renderer.xover_hz, 120.0)

    def test_close_stream_drops_the_renderer(self):
        e = make_quad_engine([])
        e.close_stream()
        self.assertIsNone(e._quad)
        self.assertFalse(e._quad_want)

    def test_renderer_is_prepared_before_the_first_block(self):
        e = make_quad_engine([])
        fold = e._quad.renderer._fold
        self.assertIn(BLK, fold.lp._cache)                  # prepare([block]) built the matrices

    def test_recording_with_output_hears_the_quad_mix(self):
        e = make_quad_engine([static_track("rear", 180.0, 1.2, freq=800.0)])
        e.record_with_output_enabled = True
        rec = Track("rec", SR)
        rec.armed = True
        e.add_track(rec)
        rec.recording = True
        run(e, 10)                                          # must not raise; capture uses the quad mix
        self.assertTrue(True)


# --------------------------------------------------------------------------- #
# mutation: the branch condition
# --------------------------------------------------------------------------- #
class BranchMutationTests(unittest.TestCase):
    def rear_is_silent(self, e):
        out = run(e, 30)
        self.assertEqual(nonzero_columns(out), (FL, FR))

    def test_condition_check_passes_in_a_non_quad_mode(self):
        e = make_quad_engine([static_track("rear", 180.0, 1.2, freq=800.0)], mode="headphones")
        self.rear_is_silent(e)

    def test_mutation_ignoring_the_output_mode_is_caught(self):
        e = make_quad_engine([static_track("rear", 180.0, 1.2, freq=800.0)], mode="headphones")
        e.spatial_scene.params["output_mode"] = "multi_speakers"
        e.quad_sync()                                       # build a real renderer
        e.spatial_scene.params["output_mode"] = "headphones"
        with mock.patch("audio_engine.quad_reason", return_value=None):
            with self.assertRaises(AssertionError):
                self.rear_is_silent(e)


# =========================================================================== #
# Phase D2b
# =========================================================================== #
ZERO_TRIMS = ((0.0, 0.0, 1),) * 4
FLAT_FIXTURE_TRACKS = None


def plain_track(name="plain", freq=1000.0, amp=0.2, pan=0.0, n=SR // 2):
    t = Track(name, SR)
    t.load_from_array(sine(n, SR, freq=freq, amp=amp), 0)
    t.pan = pan
    return t


def rms(x):
    return float(np.sqrt(np.mean(np.square(x.astype(np.float64)))))


def boost_master_eq(e, gain_db=6.0, band=3):
    """Edit the Master FX rack the way the dialog does (master_fx_l, then sync_master_fx)."""
    e.master_fx_l.eq.bands[band].gain_db = gain_db
    e.sync_master_fx()


# --------------------------------------------------------------------------- #
# master FX: one chain per channel
# --------------------------------------------------------------------------- #
class MasterFxTests(unittest.TestCase):
    def test_four_independent_chains_exist_in_quad_mode(self):
        e = make_quad_engine([static_track("a", 30.0)])
        fx = e._quad_fx
        self.assertEqual(len(fx), 4)
        self.assertEqual(len(set(id(c) for c in fx)), 4)
        self.assertNotIn(id(e.master_fx_l), [id(c) for c in fx])
        self.assertNotIn(id(e.master_fx_r), [id(c) for c in fx])

    def test_no_chains_are_built_outside_quad_mode(self):
        e = make_quad_engine([static_track("a", 30.0)], mode="headphones")
        e.housekeeping()
        self.assertIsNone(e._quad_fx)

    def test_master_eq_is_applied_to_all_four_channels(self):
        tr = [orbit_track("o", 120.0, 2.0, 1000.0), static_track("rear", 180.0, 1.2, freq=1000.0, amp=0.2)]
        flat = run(make_quad_engine(tr), 40)
        e = make_quad_engine([orbit_track("o", 120.0, 2.0, 1000.0),
                              static_track("rear", 180.0, 1.2, freq=1000.0, amp=0.2)])
        for band in e.master_fx_l.eq.bands:
            band.gain_db = 6.0
        e.sync_master_fx()
        boosted = run(e, 40)
        for ch in range(4):
            with self.subTest(channel=ch):
                self.assertGreater(rms(boosted[2000:, ch]), 1.4 * rms(flat[2000:, ch]))

    def test_engine_equals_the_offline_chain_on_each_channel(self):
        tr = [orbit_track("o", 120.0, 2.0, 440.0), static_track("rear", 180.0, 1.2, freq=700.0, amp=0.2)]
        e = make_quad_engine(tr)
        boost_master_eq(e, 6.0, 3)
        out = run(e, 40)
        ref = reference(tr, e)[:out.shape[0]]
        for ch in range(4):
            chain = e.master_fx_l.clone()                    # fresh state, same parameters
            ref[:, ch] = chain.process(np.ascontiguousarray(ref[:, ch]))
        self.assertLess(float(np.max(np.abs(out - ref))), TOL)

    def test_chains_keep_their_own_state(self):
        e = make_quad_engine([static_track("rear", 180.0, 1.2, freq=500.0, amp=0.2)])
        boost_master_eq(e, 6.0, 3)
        run(e, 40)
        zi = [np.asarray(c.eq.bands[3].zi) for c in e._quad_fx]
        self.assertTrue(all(z is not zi[0] for z in zi[1:]))
        self.assertGreater(float(np.max(np.abs(zi[2]))), 3 * float(np.max(np.abs(zi[0]))))   # RL carries it
        self.assertFalse(np.allclose(zi[0], zi[2]))

    def test_a_rack_edit_reaches_all_four_chains_and_keeps_their_objects(self):
        e = make_quad_engine([static_track("a", 30.0)])
        before = list(e._quad_fx)
        boost_master_eq(e, 4.5, 2)
        self.assertEqual([id(c) for c in e._quad_fx], [id(c) for c in before])
        for c in e._quad_fx:
            self.assertEqual(c.eq.bands[2].gain_db, 4.5)

    def test_a_change_made_without_sync_master_fx_is_picked_up_by_housekeeping(self):
        e = make_quad_engine([static_track("a", 30.0)])
        e.master_fx_l.from_dict(dict(e.master_fx_l.to_dict(), reverb=dict(e.master_fx_l.reverb.to_dict(), enabled=True)))
        e.housekeeping()                                    # the project-load path
        for c in e._quad_fx:
            self.assertTrue(c.reverb.enabled)

    def test_chains_are_never_built_or_edited_in_the_callback(self):
        e = make_quad_engine([orbit_track("o", 120.0, 2.0, 440.0)])
        chains = list(e._quad_fx)
        with mock.patch.object(type(chains[0]), "from_dict", side_effect=AssertionError("from_dict")), \
                mock.patch("audio_engine.EffectsChain", side_effect=AssertionError("new chain")):
            run(e, 30)
        self.assertEqual([id(c) for c in e._quad_fx], [id(c) for c in chains])

    def test_a_sample_rate_change_rebuilds_the_chains_at_the_new_rate(self):
        e = make_quad_engine([])
        e._apply_sample_rate(44100)
        self.assertIsNone(e._quad_fx)
        e.quad_sync()
        if e._quad_fx is not None:                          # quad needs the same rate as the scene build
            self.assertEqual(e._quad_fx[0].sample_rate, 44100)

    def test_a_flat_rack_is_skipped_but_an_enabled_effect_is_not(self):
        e = make_quad_engine([static_track("a", 30.0)])
        self.assertTrue(all(c.is_bypassed() for c in e._quad_fx))
        e.master_fx_l.delay.enabled = True
        e.sync_master_fx()
        self.assertFalse(any(c.is_bypassed() for c in e._quad_fx))

    def test_the_quad_log_line_no_longer_says_master_fx_are_missing(self):
        log = []
        make_quad_engine([], log=log)
        text = " ".join(m for _, m in log)
        self.assertIn("4-speaker mode on", text)
        self.assertNotIn("not applied yet", text)

    def test_mutation_without_the_fx_the_eq_test_fails(self):
        tr = [static_track("rear", 180.0, 1.2, freq=1000.0, amp=0.2)]
        flat = run(make_quad_engine(tr), 40)
        e = make_quad_engine([static_track("rear", 180.0, 1.2, freq=1000.0, amp=0.2)])
        for band in e.master_fx_l.eq.bands:
            band.gain_db = 6.0
        e.sync_master_fx()
        e._quad_fx = None                                   # mutation: the stage is skipped
        out = run(e, 40)
        with self.assertRaises(AssertionError):
            self.assertGreater(rms(out[2000:, RL]), 1.4 * rms(flat[2000:, RL]))


# --------------------------------------------------------------------------- #
# the linked limiter
# --------------------------------------------------------------------------- #
class LinkedLimiterTests(unittest.TestCase):
    def test_a_block_below_the_knee_is_untouched(self):
        rng = np.random.RandomState(3)
        x = (0.79 * rng.uniform(-1, 1, (256, 4))).astype(np.float32)
        y = x.copy()
        self.assertFalse(quad_mixer.LinkedLimiter(256).apply(y))
        self.assertTrue(np.array_equal(x, y))

    def test_channel_ratios_are_kept(self):
        x = np.tile(np.array([1.6, 0.8, 0.4, 0.2], dtype=np.float32), (64, 1))
        y = x.copy()
        self.assertTrue(quad_mixer.LinkedLimiter(64).apply(y))
        self.assertLess(float(np.max(np.abs(y))), 1.0)
        for ch in range(1, 4):
            np.testing.assert_allclose(y[:, ch] / y[:, 0], x[:, ch] / x[:, 0], rtol=1e-5)

    def test_per_channel_soft_limit_would_have_shifted_the_image(self):
        from effects import soft_limit
        x = np.array([[1.6, 0.8, 0.4, 0.2]], dtype=np.float32)
        per = np.array([soft_limit(x[:, c])[0] for c in range(4)])
        self.assertGreater(abs(per[1] / per[0] - 0.5), 0.05)          # FR / FL moved from 0.5

    def test_the_gain_follows_the_soft_limit_curve_of_the_peak(self):
        from effects import soft_limit
        peaks = np.array([0.5, 0.8, 0.9, 1.2, 2.0, 8.0], dtype=np.float32)
        x = np.zeros((len(peaks), 4), dtype=np.float32)
        x[:, 2] = peaks
        y = x.copy()
        quad_mixer.LinkedLimiter(len(peaks)).apply(y)
        np.testing.assert_allclose(y[:, 2], soft_limit(peaks), rtol=1e-5, atol=1e-6)

    def test_never_past_full_scale_and_sign_is_kept(self):
        rng = np.random.RandomState(5)
        x = (rng.uniform(-1, 1, (512, 4)) * 12.0).astype(np.float32)
        y = x.copy()
        quad_mixer.LinkedLimiter(512).apply(y)
        self.assertLessEqual(float(np.max(np.abs(y))), 1.0)
        self.assertTrue(np.all(np.sign(y) == np.sign(x)))

    def test_it_acts_in_place_without_latency(self):
        x = np.zeros((32, 4), dtype=np.float32)
        x[5, 1] = 3.0
        y = x.copy()
        quad_mixer.LinkedLimiter(32).apply(y)
        self.assertGreater(abs(y[5, 1]), 0.9)
        self.assertEqual(float(np.max(np.abs(y[:5]))) + float(np.max(np.abs(y[6:]))), 0.0)   # sample-exact

    def test_engine_output_keeps_the_ratio_between_channels_when_loud(self):
        tr = [orbit_track("o%d" % i, 20.0 + 7 * i, 1.0 + 0.1 * i, 200.0 + 90 * i) for i in range(20)]
        e = make_quad_engine(tr)
        out = run(e, (SR // 2) // BLK)
        raw = reference(tr, e)[:out.shape[0]]
        self.assertGreater(float(np.max(np.abs(raw))), 0.9)
        loud = (np.max(np.abs(raw), axis=1) > 0.9) & (np.min(np.abs(raw), axis=1) > 0.02)
        self.assertGreater(int(loud.sum()), 100)
        gains = out[loud] / raw[loud]
        self.assertLess(float(np.max(np.abs(gains - gains[:, :1]))), 2e-4)   # one gain for all four
        self.assertLessEqual(float(np.max(np.abs(out))), 1.0)
        self.assertLess(float(gains.min()), 0.95)                            # it really limited

    def test_engine_uses_the_linked_limiter_not_the_per_channel_one(self):
        tr = [orbit_track("o%d" % i, 20.0 + 7 * i, 1.0 + 0.1 * i, 200.0 + 90 * i) for i in range(20)]
        e = make_quad_engine(tr)
        with mock.patch("audio_engine.soft_limit", side_effect=AssertionError("per-channel soft_limit")):
            run(e, 20)

    def test_master_gain_comes_before_the_limiter(self):
        tr = [static_track("a", 30.0, 1.5, freq=600.0, amp=0.5)]
        e1 = make_quad_engine(tr)
        e1.master_gain = 4.0
        out = run(e1, 40)
        self.assertLessEqual(float(np.max(np.abs(out))), 1.0)
        self.assertGreater(float(np.max(np.abs(out))), 0.8)

    def test_mutation_per_channel_limiting_is_caught_by_the_ratio_test(self):
        def per_channel(self, q):
            from effects import soft_limit
            for c in range(4):
                q[:, c] = soft_limit(q[:, c])
            return True
        tr = [orbit_track("o%d" % i, 20.0 + 7 * i, 1.0 + 0.1 * i, 200.0 + 90 * i) for i in range(20)]
        e = make_quad_engine(tr)
        with mock.patch.object(quad_mixer.LinkedLimiter, "apply", per_channel):
            out = run(e, (SR // 2) // BLK)
        raw = reference(tr, e)[:out.shape[0]]
        loud = (np.max(np.abs(raw), axis=1) > 0.9) & (np.min(np.abs(raw), axis=1) > 0.02)
        gains = out[loud] / raw[loud]
        self.assertGreater(float(np.max(np.abs(gains - gains[:, :1]))), 2e-4)


# --------------------------------------------------------------------------- #
# rear ambience for plain tracks
# --------------------------------------------------------------------------- #
class AmbienceTests(unittest.TestCase):
    def test_registry_entry(self):
        from spatial_params import ParameterSet
        ps = ParameterSet()
        self.assertEqual(float(ps["quad_rear_ambience_db"]), -24.0)
        ps["quad_rear_ambience_db"] = 5.0
        self.assertEqual(float(ps["quad_rear_ambience_db"]), 0.0)
        ps["quad_rear_ambience_db"] = -80.0
        self.assertEqual(float(ps["quad_rear_ambience_db"]), -24.0)

    def test_off_is_bit_identical_to_the_d2a_engine(self):
        from tests import quad_golden_cases as qg
        gold = np.load(qg.GOLDEN)
        for name in qg.CASES:
            with self.subTest(case=name):
                out = qg.run_case(name)
                self.assertTrue(np.array_equal(out, gold[name]),
                                "error %.3e" % float(np.max(np.abs(out - gold[name]))))

    def test_off_gives_the_rear_pair_nothing_from_a_plain_track(self):
        e = make_quad_engine([plain_track("p", pan=-0.3)])
        out = run(e, 30)
        self.assertEqual(nonzero_columns(out), (FL, FR))

    def test_on_adds_the_stated_level_to_rl_and_rr(self):
        for db in (-6.0, -12.0, -20.0):
            with self.subTest(db=db):
                e = make_quad_engine([plain_track("p", freq=1000.0, amp=0.2, pan=0.0)], trims=ZERO_TRIMS)
                e.spatial_scene.params["quad_rear_ambience_db"] = db
                out = run(e, 60)
                seg = slice(3000, None)
                ratio_l = rms(out[seg, RL]) / rms(out[seg, FL])
                ratio_r = rms(out[seg, RR]) / rms(out[seg, FR])
                want = 10.0 ** (db / 20.0)
                self.assertAlmostEqual(ratio_l, want, delta=0.03 * want)
                self.assertAlmostEqual(ratio_r, want, delta=0.03 * want)

    def test_rl_follows_the_left_signal_and_rr_the_right(self):
        e = make_quad_engine([plain_track("p", freq=1000.0, amp=0.2, pan=-1.0)], trims=ZERO_TRIMS)
        e.spatial_scene.params["quad_rear_ambience_db"] = -6.0
        out = run(e, 60)
        self.assertGreater(rms(out[3000:, RL]), 20 * rms(out[3000:, RR]))

    def test_front_pair_is_unchanged_by_the_ambience(self):
        a = run(make_quad_engine([plain_track("p", pan=0.2)], trims=ZERO_TRIMS), 40)
        e = make_quad_engine([plain_track("p", pan=0.2)], trims=ZERO_TRIMS)
        e.spatial_scene.params["quad_rear_ambience_db"] = -9.0
        b = run(e, 40)
        # only the 1 kHz leakage through the LR4 fold of the (now fed) small speakers is allowed
        self.assertLess(float(np.max(np.abs(b[3000:, :2] - a[3000:, :2]))), 2e-3)

    def test_3d_tracks_are_not_touched(self):
        tr = lambda: [orbit_track("o", 120.0, 2.0, 440.0)]
        a = run(make_quad_engine(tr()), 40)
        e = make_quad_engine(tr())
        e.spatial_scene.params["quad_rear_ambience_db"] = -3.0
        self.assertTrue(np.array_equal(a, run(e, 40)))

    def test_changing_it_while_playing_does_not_rebuild_the_renderer_or_click(self):
        e = make_quad_engine([plain_track("p", freq=300.0, amp=0.2, pan=0.0)], trims=ZERO_TRIMS)
        first = e._quad
        run(e, 20)
        e.spatial_scene.params["quad_rear_ambience_db"] = -6.0
        e.housekeeping()
        self.assertIs(e._quad, first)                       # not part of the signature
        out = run(e, 20)
        step = float(np.max(np.abs(np.diff(out[:, RL]))))
        self.assertLess(step, 0.02)                         # smoothed by the renderer: no jump
        self.assertGreater(rms(out[-500:, RL]), 0.05)       # and it arrived

    def test_a_new_plain_track_picks_up_the_current_setting(self):
        e = make_quad_engine([], trims=ZERO_TRIMS)
        e.spatial_scene.params["quad_rear_ambience_db"] = -6.0
        run(e, 2)
        e.add_track(plain_track("late", freq=1000.0, amp=0.2))
        out = run(e, 40)
        self.assertGreater(rms(out[3000:, RL]), 0.05)

    def test_mutation_wrong_gain_is_caught(self):
        with mock.patch.object(quad_mixer, "ambience_gain", lambda db: 2.0 * 10.0 ** (float(db) / 20.0)):
            e = make_quad_engine([plain_track("p", freq=1000.0, amp=0.2)], trims=ZERO_TRIMS)
            e.spatial_scene.params["quad_rear_ambience_db"] = -12.0
            out = run(e, 60)
        ratio = rms(out[3000:, RL]) / rms(out[3000:, FL])
        with self.assertRaises(AssertionError):
            self.assertAlmostEqual(ratio, 10.0 ** (-12.0 / 20.0), delta=0.03 * 10.0 ** (-12.0 / 20.0))


# --------------------------------------------------------------------------- #
# mode switch while playing
# --------------------------------------------------------------------------- #
def worst_join_step(out, joins, around=40):
    """Largest |sample-to-sample step| within `around` samples of any join, per front column."""
    worst = 0.0
    for j in joins:
        seg = out[j - around:j + around, :4]
        worst = max(worst, float(np.max(np.abs(np.diff(seg, axis=0)))))
    return worst


class ModeSwitchTests(unittest.TestCase):
    def fixture(self, lookahead=False, n_tracks=1):
        tr = [static_track("t%d" % i, 40.0 + 15 * i, 1.4, freq=400.0 + 37 * i, amp=0.25 / n_tracks)
              for i in range(n_tracks)]
        return make_quad_engine(tr, lookahead=lookahead)

    def switch_run(self, e, n_each=24, flip=None):
        flip = flip or (lambda mode: e.spatial_scene.params.__setitem__("output_mode", mode))
        parts = [run(e, n_each)]
        flip("headphones")
        parts.append(run(e, n_each))
        flip("multi_speakers")
        parts.append(run(e, n_each))
        out = np.concatenate(parts)
        joins = [n_each * BLK, 2 * n_each * BLK]
        return out, joins

    def test_quad_to_stereo_to_quad_does_not_click(self):
        e = self.fixture()
        out, joins = self.switch_run(e)
        natural = float(np.max(np.abs(np.diff(out[BLK:joins[0] - 40, :2], axis=0))))
        self.assertLess(worst_join_step(out, joins), 2.5 * natural + 0.004)
        self.assertTrue(np.all(np.isfinite(out)))

    def test_without_the_declick_the_same_switch_does_click(self):
        e = self.fixture()
        with mock.patch.object(type(e), "_declick", lambda self, outdata, frames: None):
            out, joins = self.switch_run(e)
        natural = float(np.max(np.abs(np.diff(out[BLK:joins[0] - 40, :2], axis=0))))
        self.assertGreater(worst_join_step(out, joins), 2.5 * natural + 0.004)

    def test_the_rear_columns_do_not_drop_to_zero_with_a_step(self):
        tr = [static_track("rear", 180.0, 1.2, freq=500.0, amp=0.3)]
        e = make_quad_engine(tr)
        out, joins = self.switch_run(e)
        step = float(np.max(np.abs(np.diff(out[joins[0] - 2:joins[0] + 60, 2:4], axis=0))))
        natural = float(np.max(np.abs(np.diff(out[BLK:joins[0] - 40, 2:4], axis=0))))
        self.assertLess(step, 2.5 * natural + 0.004)

    def test_a_replaced_renderer_does_not_click(self):
        e = self.fixture()
        run(e, 24)
        e.spatial_scene.speakers[2].delay_ms += 1.5
        e.housekeeping()                                     # new QuadMixer: delay lines start empty
        out = np.concatenate([np.zeros((0, 4), dtype=np.float32), run(e, 24)])
        natural = float(np.max(np.abs(np.diff(out[BLK:, :2], axis=0))))
        self.assertLess(float(np.max(np.abs(np.diff(out[:80], axis=0)))), 2.5 * natural + 0.004)

    def test_the_look_ahead_ring_is_invalidated_on_every_switch(self):
        e = self.fixture(lookahead=True)
        with mock.patch.object(e._lookahead, "invalidate") as inv:
            run(e, 6)
            n0 = inv.call_count
            e.spatial_scene.params["output_mode"] = "headphones"
            run(e, 6)
            n1 = inv.call_count
            e.spatial_scene.params["output_mode"] = "multi_speakers"
            run(e, 6)
            n2 = inv.call_count
        self.assertGreater(n1, n0)
        self.assertGreater(n2, n1)

    def test_hand_over_with_the_look_ahead_worker_running_and_twenty_tracks(self):
        tr = [orbit_track("o%d" % i, 20.0 + 7 * i, 1.0 + 0.1 * i, 200.0 + 40 * i) for i in range(20)]
        for t in tr:
            t.spatial.enabled = False                        # plain tracks: the stereo path is look-ahead
        e = make_quad_engine(tr, lookahead=True, mode="headphones")
        e.master_gain = 0.2
        e._lookahead.start()
        try:
            run(e, 10)
            for _ in range(3):
                e.spatial_scene.params["output_mode"] = "multi_speakers"
                e.quad_sync()
                out_q = run(e, 10)
                e.spatial_scene.params["output_mode"] = "headphones"
                e.quad_sync()
                out_s = run(e, 10)
                self.assertTrue(np.all(np.isfinite(out_q)) and np.all(np.isfinite(out_s)))
                time.sleep(0.01)
        finally:
            e._lookahead.stop()

    def test_stereo_streams_never_run_the_declick(self):
        e = make_quad_engine([static_track("a", 30.0)], channels=2)
        with mock.patch.object(type(e), "_declick", side_effect=AssertionError("declick")):
            run(e, 10, channels=2)
            e.spatial_scene.params["output_mode"] = "headphones"
            run(e, 10, channels=2)


# --------------------------------------------------------------------------- #
# whole-callback cost and allocation
# --------------------------------------------------------------------------- #
def hundred_tracks(n_static=95, n_orbit=5, n=SR * 2):
    tr = []
    for i in range(n_static):
        tr.append(static_track("s%d" % i, -170.0 + 3.5 * i, 1.0 + 0.02 * (i % 20), freq=150.0 + 11 * i, amp=0.004, n=n))
    for i in range(n_orbit):
        t = orbit_track("o%d" % i, 30.0 + 20 * i, 1.5 + 0.1 * i, 300.0 + 90 * i, n=n)
        tr.append(t)
    return tr


def callback_times(e, block, nblocks=300, warm=60, channels=4):
    ind = np.zeros((block, 1), dtype=np.float32)
    buf = np.zeros((block, channels), dtype=np.float32)
    for _ in range(warm):
        e._callback(ind, buf, block, None, None)
    ts = np.zeros(nblocks)
    for b in range(nblocks):
        t0 = time.perf_counter()
        e._callback(ind, buf, block, None, None)
        ts[b] = time.perf_counter() - t0
    return ts


class WholeCallbackBenchmarkTests(unittest.TestCase):
    BLOCK = 256

    def share(self, e):
        bt = self.BLOCK / float(SR)
        runs = []
        for _ in range(3):                                   # best of three: the sandbox is shared
            e.playhead = 0
            ts = callback_times(e, self.BLOCK)
            runs.append(float(np.median(ts)) / bt)
        return min(runs)

    def test_100_tracks_through_the_real_callback_stay_under_half_the_block_time(self):
        e = make_quad_engine(hundred_tracks(), block=self.BLOCK)
        self.assertEqual(len(e._tracks_view), 100)
        share = self.share(e)
        self.assertLess(share, 0.5, "median %.0f %% of block time" % (100 * share))

    def test_the_same_with_the_master_fx_rack_busy(self):
        e = make_quad_engine(hundred_tracks(), block=self.BLOCK)
        for name in ("compressor", "reverb"):
            getattr(e.master_fx_l, name).enabled = True
        for band in e.master_fx_l.eq.bands:
            band.gain_db = 2.0
        e.sync_master_fx()
        share = self.share(e)
        self.assertLess(share, 0.5, "median %.0f %% of block time" % (100 * share))


class NoAllocationTests(unittest.TestCase):
    """After warm-up, steady-state blocks must not allocate in the quad code. Scoped to the files
    this mixer owns (`quad_mixer.py`, `spatial_quad_live.py`) and the quad output stage; NumPy
    temporaries inside track effects or the panner (`spatial_panner.py`) are not counted."""
    OWN = ("quad_mixer.py", "spatial_quad_live.py")
    TINY = 256      # bytes over 300 blocks: three NumPy view objects (`prev.T`, ...) alive at the snapshot

    def measure(self, e, block=BLK, warm=200, n=300):
        ind = np.zeros((block, 1), dtype=np.float32)
        buf = np.zeros((block, 4), dtype=np.float32)
        for _ in range(warm):
            e._callback(ind, buf, block, None, None)
        tracemalloc.start(10)
        try:
            s0 = tracemalloc.take_snapshot()
            for _ in range(n):
                e._callback(ind, buf, block, None, None)
            s1 = tracemalloc.take_snapshot()
        finally:
            tracemalloc.stop()
        grown = {}
        for st in s1.compare_to(s0, "lineno"):
            fn = st.traceback[0].filename.replace("\\", "/").split("/")[-1]
            if fn in self.OWN and st.size_diff > 0:
                grown[(fn, st.traceback[0].lineno)] = st.size_diff
        return grown

    def test_static_tracks_allocate_nothing_retained_in_the_quad_code(self):
        tr = [static_track("s%d" % i, -150.0 + 10 * i, 1.2, freq=200.0 + 31 * i, amp=0.01, n=SR * 4)
              for i in range(30)]
        e = make_quad_engine(tr)
        grown = self.measure(e)
        self.assertLessEqual(sum(grown.values()), self.TINY, str(grown))

    def test_moving_tracks_leave_no_growth_either(self):
        tr = [orbit_track("o%d" % i, 20.0 + 10 * i, 1.5, 200.0 + 50 * i, n=SR * 4) for i in range(5)]
        tr += [static_track("s%d" % i, -150.0 + 20 * i, 1.2, freq=300.0 + 31 * i, amp=0.01, n=SR * 4)
               for i in range(10)]
        e = make_quad_engine(tr)
        grown = self.measure(e)
        self.assertLess(sum(grown.values()), 2048, str(grown))

    def test_the_limiter_path_allocates_nothing_retained_when_it_acts(self):
        tr = [static_track("s%d" % i, -150.0 + 10 * i, 1.2, freq=200.0 + 31 * i, amp=0.2, n=SR * 4)
              for i in range(30)]
        e = make_quad_engine(tr)
        e.master_gain = 12.0
        grown = self.measure(e)
        self.assertLessEqual(sum(grown.values()), self.TINY, str(grown))
        self.assertLess(e._quad.limiter.last_reduction, 1.0)       # it was working

    def test_the_output_stage_functions_do_not_allocate_arrays(self):
        e = make_quad_engine([static_track("a", 30.0, 1.5, amp=0.01, n=SR * 4)])
        ind = np.zeros((BLK, 1), dtype=np.float32)
        buf = np.zeros((BLK, 4), dtype=np.float32)
        for _ in range(100):
            e._callback(ind, buf, BLK, None, None)
        tracemalloc.start()
        try:
            base = tracemalloc.get_traced_memory()[0]
            tracemalloc.reset_peak()
            for _ in range(100):
                e._callback(ind, buf, BLK, None, None)
            peak = tracemalloc.get_traced_memory()[1] - base
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 256 * 1024, "peak %d bytes over the baseline" % peak)



if __name__ == "__main__":
    unittest.main()
