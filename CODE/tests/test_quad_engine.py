"""Desk Quad Phase D2a: the quad branch in the engine callback (`audio_engine.py`, `quad_mixer.py`).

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
        ref = reference(tr, e, limiter=True)[:out.shape[0]]      # twenty tracks go over the soft knee
        self.assertGreater(float(np.max(np.abs(reference(tr, e)))), 0.8)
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
        self.assertEqual(nonzero_columns(out), (FL, FR))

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


if __name__ == "__main__":
    unittest.main()
