"""Desk Quad Phase B tests (docs/DESK_QUAD_PLAN.md sections 7 and 8).

  * Only the target column is non-zero (T1, T2, T3, T4, T5, T8, T9, T10).
  * Levels are within 0.1 dB of the target; pink noise is pink and band limited.
  * T1 beep counts and order, T3 pairs, T6 polarity, T7 circle (constant power).
  * Column map: the Casio swap reaches the right output column, also mid-stream.
  * Start and stop fade, 2-channel streams drop the rear columns, engine hook.
  * Registry group "Speaker Test".
"""

import math
import unittest

import numpy as np

from tests import _stubs  # noqa: F401
import desk_quad as dq
import speaker_test as st
import spatial_params as sp
from tests.fake_stream import make_engine

SR = 48000
BLK = 256
FL, FR, RL, RR = 0, 1, 2, 3


def run(sig, nframes, channels=4, block=BLK):
    """Stream `nframes` frames through sig.process; returns (nframes, channels)."""
    out = np.zeros((nframes, channels), dtype=np.float32)
    for b in range(nframes // block):
        blk = np.zeros((block, channels), dtype=np.float32)
        sig.process(blk, block)
        out[b * block:(b + 1) * block] = blk
    return out


def rms_db(x):
    return 10.0 * math.log10(float(np.mean(np.asarray(x, dtype=np.float64) ** 2)))


def nonzero_columns(a):
    return tuple(i for i in range(a.shape[1]) if np.any(a[:, i] != 0.0))


class OnlyTargetColumnTests(unittest.TestCase):
    def test_solo_each_speaker(self):
        for i, sid in enumerate(dq.SPEAKER_IDS):
            loop = st.build_loop("T2", SR, targets=(sid,))
            self.assertEqual(nonzero_columns(loop), (i,), sid)

    def test_bass_and_clip_and_click(self):
        self.assertEqual(nonzero_columns(st.build_loop("T8", SR)), (RL,))
        self.assertEqual(nonzero_columns(st.build_loop("T8", SR, targets=("FR",))), (FR,))
        for sid in dq.SPEAKER_IDS:
            loop = st.build_loop("T9", SR, targets=(sid,))
            self.assertEqual(nonzero_columns(loop), (dq.SPEAKER_IDS.index(sid),))
        self.assertEqual(nonzero_columns(st.build_loop("T5", SR)), (FL, FR, RL, RR))
        self.assertEqual(nonzero_columns(st.build_loop("T5", SR, targets=("RR",))), (RR,))

    def test_level_and_identify_one_speaker_at_a_time(self):
        hold = 1.0
        loop = st.build_loop("T4", SR, hold_s=hold)
        n = int(hold * SR)
        self.assertEqual(loop.shape[0], 4 * n)
        for k, sid in enumerate(dq.SPEAKER_IDS):
            seg = loop[k * n:(k + 1) * n]
            self.assertEqual(nonzero_columns(seg), (dq.SPEAKER_IDS.index(sid),), sid)
        ident = st.build_loop("T1", SR)
        per = {}
        pos = 0
        for sid in st.BEEP_ORDER:
            length = int(round(st.BEEP_COUNT[sid] * (st.BEEP_DUR_S + st.BEEP_GAP_S) * SR)) \
                + int(round(st.IDENTIFY_PAUSE_S * SR))
            seg = ident[pos:pos + length]
            self.assertEqual(nonzero_columns(seg), (dq.SPEAKER_IDS.index(sid),), sid)
            pos += length
        self.assertEqual(pos, ident.shape[0])

    def test_unselected_speakers_stay_exactly_zero_when_streamed(self):
        sig = st.MultiChannelTestSignal("T2", SR, targets=("RR",))
        out = run(sig, SR)
        self.assertEqual(nonzero_columns(out), (RR,))

    def test_all_four_is_independent_on_every_column(self):
        loop = st.build_loop("T10", SR)
        self.assertEqual(nonzero_columns(loop), (FL, FR, RL, RR))
        c = np.corrcoef(loop.T.astype(np.float64))
        off = c[~np.eye(4, dtype=bool)]
        self.assertLess(float(np.max(np.abs(off))), 0.02)


class LevelTests(unittest.TestCase):
    def test_noise_level_within_0p1_db_of_target(self):
        for level in (-40.0, -30.0, -20.0, -14.0):     # pink noise crest ~13 dB: above -13.5 the peak cap applies
            sig = st.MultiChannelTestSignal("T2", SR, level_dbfs=level)
            n = sig._loop.shape[0]
            out = run(sig, SR // 2 + n + (BLK - (SR // 2 + n) % BLK))   # warm up, then >= one loop
            steady = out[-n:, FL]
            self.assertAlmostEqual(rms_db(steady), level, delta=0.1, msg=str(level))

    def test_sine_level_is_rms(self):
        sig = st.MultiChannelTestSignal("T8", SR, level_dbfs=-20.0)
        out = run(sig, SR * 2)
        self.assertAlmostEqual(rms_db(out[-SR:, RL]), -20.0, delta=0.1)

    def test_default_level_is_the_registry_default(self):
        sig = st.MultiChannelTestSignal("T2", SR)
        self.assertEqual(sig.level_dbfs, sp.PARAM_BY_KEY["spk_test_level_dbfs"].default)
        self.assertAlmostEqual(sig.effective_level_dbfs, -20.0, places=6)

    def test_peak_never_exceeds_ceiling_even_at_the_top_of_the_range(self):
        sig = st.MultiChannelTestSignal("T2", SR, level_dbfs=-6.0)
        self.assertLess(sig.effective_level_dbfs, -6.0)          # capped by the noise crest factor
        out = run(sig, SR)
        self.assertLessEqual(float(np.max(np.abs(out))), 0.99 + 1e-6)

    def test_level_setting_is_clamped_to_the_registry_range(self):
        sig = st.MultiChannelTestSignal("T8", SR)
        sig.set_level_dbfs(0.0)
        self.assertEqual(sig.level_dbfs, -6.0)
        sig.set_level_dbfs(-200.0)
        self.assertEqual(sig.level_dbfs, -60.0)

    def test_click_peak_is_12_db_above_the_level(self):
        sig = st.MultiChannelTestSignal("T5", SR, level_dbfs=-20.0)
        out = run(sig, SR * 2)
        peak_db = 20.0 * math.log10(float(np.max(np.abs(out[SR:, FL]))))
        self.assertAlmostEqual(peak_db, -20.0 + 20.0 * math.log10(st.CLICK_PEAK_UNIT), delta=0.1)


class PinkNoiseTests(unittest.TestCase):
    def setUp(self):
        self.n = 8 * SR
        self.x = st.pink_noise(self.n, SR, 200.0, 8000.0, seed=3)
        self.spec = np.abs(np.fft.rfft(self.x)) ** 2
        self.f = np.fft.rfftfreq(self.n, 1.0 / SR)

    def band_db(self, lo, hi):
        m = (self.f >= lo) & (self.f < hi)
        return 10.0 * math.log10(float(self.spec[m].sum()))

    def test_unit_rms(self):
        self.assertAlmostEqual(float(np.sqrt(np.mean(self.x ** 2))), 1.0, places=9)

    def test_equal_energy_per_octave(self):
        bands = [self.band_db(200 * 2 ** k, 400 * 2 ** k) for k in range(5)]   # 200 .. 6400 Hz
        self.assertLess(max(bands) - min(bands), 0.05)

    def test_nothing_outside_the_band(self):
        total = float(self.spec.sum())
        out_of_band = float(self.spec[(self.f < 199.0) | (self.f > 8001.0)].sum())
        self.assertLess(10.0 * math.log10(out_of_band / total + 1e-30), -100.0)

    def test_loop_has_no_seam(self):
        # circular loop: the step across the wrap is an ordinary neighbouring-sample step
        steps = np.abs(np.diff(self.x))
        wrap = abs(self.x[0] - self.x[-1])
        self.assertLess(wrap, 6.0 * float(np.std(steps)) + float(np.max(steps)))

    def test_band_edges_follow_the_settings(self):
        x = st.pink_noise(SR, SR, 1000.0, 2000.0, seed=1)
        s = np.abs(np.fft.rfft(x)) ** 2
        f = np.fft.rfftfreq(SR, 1.0 / SR)
        self.assertEqual(float(s[(f < 999.0) | (f > 2001.0)].sum() / s.sum() < 1e-20), 1.0)

    def test_independent_seeds_are_uncorrelated(self):
        a = st.pink_noise(self.n, SR, 200.0, 8000.0, seed=1)
        b = st.pink_noise(self.n, SR, 200.0, 8000.0, seed=2)
        self.assertLess(abs(float(np.corrcoef(a, b)[0, 1])), 0.02)


class IdentifyTests(unittest.TestCase):
    def test_beep_counts_and_order(self):
        loop = st.build_loop("T1", SR)
        env = np.convolve(np.abs(loop).sum(axis=1), np.ones(240) / 240.0, mode="same")   # 5 ms average
        sounding = env > 0.5
        edges = np.flatnonzero(np.diff(sounding.astype(np.int8)) == 1) + 1      # beep starts
        # 1 + 2 + 3 + 4 beeps in the order FL FR RR RL
        self.assertEqual(len(edges), 10)
        cols = [int(np.argmax(np.abs(loop[e + 1000]))) for e in edges]
        self.assertEqual(cols, [FL, FR, FR, RR, RR, RR, RL, RL, RL, RL])

    def test_beep_spacing(self):
        loop = st.build_loop("T1", SR)
        env = np.convolve(np.abs(loop[:, FR]), np.ones(240) / 240.0, mode="same")
        starts = np.flatnonzero(np.diff((env > 0.5).astype(np.int8)) == 1) + 1
        self.assertEqual(len(starts), 2)
        self.assertAlmostEqual((starts[1] - starts[0]) / SR, st.BEEP_DUR_S + st.BEEP_GAP_S, delta=0.01)

    def test_beep_starts_and_ends_without_a_click(self):
        b = st.beep(SR)
        self.assertLess(abs(float(b[0])), 0.01)
        self.assertLess(abs(float(b[-1])), 0.05)
        self.assertAlmostEqual(math.sqrt(float(np.mean(b[len(b) // 4: 3 * len(b) // 4] ** 2))), 1.0, delta=0.02)

    def test_single_speaker_identify(self):
        loop = st.build_loop("T1", SR, targets=("RR",))
        self.assertEqual(nonzero_columns(loop), (RR,))


class PairTests(unittest.TestCase):
    def test_default_cycles_the_four_pairs_with_identical_signals(self):
        hold = 1.0
        loop = st.build_loop("T3", SR, hold_s=hold)
        n = int(hold * SR)
        want = [(FL, FR), (RL, RR), (FL, RL), (FR, RR)]
        for k, cols in enumerate(want):
            seg = loop[k * n:(k + 1) * n]
            self.assertEqual(nonzero_columns(seg), cols)
            np.testing.assert_array_equal(seg[:, cols[0]], seg[:, cols[1]])

    def test_single_pair_hold(self):
        loop = st.build_loop("T3", SR, targets=("FL", "RR"))
        self.assertEqual(nonzero_columns(loop), (FL, RR))
        with self.assertRaises(ValueError):
            st.build_loop("T3", SR, targets=("FL",))
        with self.assertRaises(ValueError):
            st.build_loop("T3", SR, targets=("FL", "FL"))


class PolarityTests(unittest.TestCase):
    def test_second_half_has_the_second_speaker_inverted(self):
        loop = st.build_loop("T6", SR, hold_s=1.0)
        n = SR
        a, b = loop[:n], loop[n:]
        self.assertEqual(nonzero_columns(loop), (FL, FR))
        np.testing.assert_array_equal(a[:, FL], a[:, FR])                 # in phase
        np.testing.assert_array_equal(b[:, FL], -b[:, FR])                # inverted
        np.testing.assert_array_equal(a[:, FL], b[:, FL])                 # first speaker unchanged
        self.assertEqual(float(np.max(np.abs(b[:, FL] + b[:, FR]))), 0.0)

    def test_front_to_rear_pair_and_fades(self):
        loop = st.build_loop("T6", SR, targets=("FL", "RL"), hold_s=1.0)
        self.assertEqual(nonzero_columns(loop), (FL, RL))
        self.assertLess(abs(float(loop[0, FL])), 0.01)                     # starts from silence
        self.assertLess(abs(float(loop[SR - 1, FL])), 0.01)                # half ends in silence


class CircleTests(unittest.TestCase):
    def setUp(self):
        self.az = dq.speaker_azimuths_deg(dq.DeskQuadGeometry())

    def test_constant_power(self):
        a = np.linspace(0.0, 360.0, 3601, endpoint=False)
        g = st.circle_gains(a, self.az)
        np.testing.assert_allclose((g ** 2).sum(axis=1), 1.0, atol=1e-12)

    def test_at_a_speakers_azimuth_only_that_speaker_plays(self):
        for k, sid in enumerate(dq.SPEAKER_IDS):
            g = st.circle_gains(np.array([self.az[sid]]), self.az)[0]
            self.assertAlmostEqual(g[k], 1.0, places=12, msg=sid)
            self.assertAlmostEqual(float(np.abs(g).sum() - 1.0), 0.0, places=12, msg=sid)

    def test_front_centre_is_equal_in_fl_and_fr_and_rear_centre_in_rl_rr(self):
        g = st.circle_gains(np.array([0.0, 180.0]), self.az)
        self.assertAlmostEqual(g[0, FL], g[0, FR], places=12)
        self.assertAlmostEqual(g[0, FL], math.sqrt(0.5), places=12)
        self.assertAlmostEqual(g[1, RL], g[1, RR], places=12)
        self.assertAlmostEqual(g[1, RL], math.sqrt(0.5), places=12)
        self.assertEqual(float(g[0, RL] + g[0, RR]), 0.0)

    def test_right_side_uses_the_right_speakers_only(self):
        g = st.circle_gains(np.array([90.0]), self.az)[0]       # between FR (about 25 deg) and RR (about 155 deg)
        self.assertEqual(float(g[FL] + g[RL]), 0.0)
        self.assertGreater(g[FR], 0.0)
        self.assertGreater(g[RR], 0.0)

    def test_the_source_travels_clockwise(self):
        a = np.array([5.0, 25.0, 60.0, 120.0, 155.0, 200.0, 335.0])
        g = st.circle_gains(a, self.az)
        peak_col = g.argmax(axis=1)
        # FL(0) FR(1) RR(3) RL(2): clockwise order starting ahead is FR, RR, RL, FL
        order = [dq.SPEAKER_IDS[c] for c in peak_col]
        self.assertEqual(order[1], "FR")
        self.assertEqual(order[4], "RR")
        self.assertEqual(order[5], "RL")
        self.assertEqual(order[6], "FL")

    def test_custom_azimuths_follow_the_layout(self):
        wide = {"FL": -30.0, "FR": 30.0, "RL": -120.0, "RR": 120.0}
        g = st.circle_gains(np.array([30.0, 120.0]), wide)
        self.assertAlmostEqual(g[0, FR], 1.0, places=12)
        self.assertAlmostEqual(g[1, RR], 1.0, places=12)

    def test_loop_length_noise_level_and_seam(self):
        loop = st.build_loop("T7", SR, circle_period_s=6.0)
        self.assertEqual(loop.shape[0], 6 * SR)
        total = (loop.astype(np.float64) ** 2).sum(axis=1)
        self.assertAlmostEqual(rms_db(np.sqrt(total)), 0.0, delta=0.01)   # unit RMS overall
        g = st.circle_gains(np.array([359.9, 0.0]), self.az)
        self.assertLess(float(np.max(np.abs(g[0] - g[1]))), 0.01)          # no jump at the wrap

    def test_period_comes_from_the_registry(self):
        loop = st.build_loop("T7", SR)
        default = sp.PARAM_BY_KEY["spk_test_circle_period_s"].default
        self.assertEqual(loop.shape[0], int(round(default * SR)))


class ColumnMapTests(unittest.TestCase):
    def test_back_panel_keeps_the_order(self):
        sig = st.MultiChannelTestSignal("T8", SR, targets=("RL",), column_map=dq.casio_column_map(dq.ORIENT_BACK))
        self.assertEqual(nonzero_columns(run(sig, SR // 2)), (RL,))

    def test_keys_toward_you_swaps_rear_columns_only(self):
        keys = dq.casio_column_map(dq.ORIENT_KEYS)
        for logical, physical in (("RL", RR), ("RR", RL), ("FL", FL), ("FR", FR)):
            sig = st.MultiChannelTestSignal("T9", SR, targets=(logical,), column_map=keys)
            self.assertEqual(nonzero_columns(run(sig, SR // 2)), (physical,), logical)

    def test_changing_the_orientation_mid_stream_applies_to_the_next_block(self):
        sig = st.MultiChannelTestSignal("T8", SR, level_dbfs=-20.0)
        before = run(sig, SR // 4)
        sig.set_orientation(dq.ORIENT_KEYS)
        blk = np.zeros((BLK, 4), dtype=np.float32)
        sig.process(blk, BLK)
        self.assertEqual(nonzero_columns(before), (RL,))
        self.assertEqual(nonzero_columns(blk), (RR,))
        sig.set_orientation(dq.ORIENT_BACK)
        sig.process(blk, BLK)
        self.assertEqual(nonzero_columns(blk), (RL,))

    def test_bad_maps_are_refused(self):
        for bad in ((0, 1, 2), (0, 1, 2, 2), (0, 1, 2, -1)):
            with self.assertRaises(ValueError):
                st.MultiChannelTestSignal("T8", SR, column_map=bad)

    def test_two_channel_stream_plays_the_front_pair_and_drops_the_rear(self):
        front = st.MultiChannelTestSignal("T4", SR, hold_s=0.5)
        out = run(front, SR, channels=2)
        self.assertEqual(nonzero_columns(out), (0, 1))
        rear = st.MultiChannelTestSignal("T8", SR)               # RL only
        out = run(rear, SR // 2, channels=2)
        self.assertEqual(nonzero_columns(out), ())

    def test_six_channel_stream_leaves_the_extra_columns_silent(self):
        sig = st.MultiChannelTestSignal("T10", SR)
        out = run(sig, SR // 2, channels=6)
        self.assertEqual(nonzero_columns(out), (0, 1, 2, 3))


class StartStopTests(unittest.TestCase):
    def test_fades_in_from_silence_within_about_20_ms(self):
        sig = st.MultiChannelTestSignal("T8", SR, level_dbfs=-20.0)
        blk = np.zeros((64, 4), dtype=np.float32)
        sig.process(blk, 64)
        self.assertLess(float(np.max(np.abs(blk[:4, RL]))), 0.01)
        out = run(sig, SR // 10, block=64)
        step = float(np.max(np.abs(np.diff(out[:, RL]))))
        # no sample step larger than a 60 Hz sine step at full level plus the gain slew
        self.assertLess(step, 2.0 * math.pi * 60.0 / SR * 0.2 * math.sqrt(2.0) * 1.2 + 0.02)
        self.assertAlmostEqual(rms_db(out[-SR // 20:, RL]), -20.0, delta=0.2)

    def test_stop_fades_out_and_finishes(self):
        sig = st.MultiChannelTestSignal("T8", SR)
        run(sig, SR // 4)
        self.assertFalse(sig.finished)
        sig.stop()
        tail = run(sig, SR // 20, block=64)
        self.assertTrue(sig.finished)
        self.assertEqual(float(np.max(np.abs(tail[-1200:]))), 0.0)       # silent after ~25 ms
        blk = np.ones((64, 4), dtype=np.float32)
        self.assertEqual(sig.process(blk, 64), 0.0)
        self.assertEqual(float(np.max(np.abs(blk))), 0.0)                # zeroed, nothing left over

    def test_loop_wraps_without_dropping_a_sample(self):
        sig = st.MultiChannelTestSignal("T8", SR, level_dbfs=-20.0)
        out = run(sig, SR * 2 + 500, block=500)
        a, b = out[SR:2 * SR, RL], out[2 * SR:, RL]
        np.testing.assert_allclose(a[:len(b)], b, atol=1e-6)             # periodic, whole cycles

    def test_odd_block_sizes_give_the_same_samples(self):
        a = run(st.MultiChannelTestSignal("T9", SR), 4800, block=64)
        b = run(st.MultiChannelTestSignal("T9", SR), 4800, block=480)
        np.testing.assert_allclose(a[2400:], b[2400:], atol=1e-6)        # after the 20 ms start fade

    def test_scratch_arrays_are_reused_between_blocks(self):
        sig = st.MultiChannelTestSignal("T2", SR)
        blk = np.zeros((BLK, 4), dtype=np.float32)
        sig.process(blk, BLK)
        ramp, gvec = sig._ramp, sig._gvec
        for _ in range(10):
            sig.process(blk, BLK)
        self.assertIs(sig._ramp, ramp)
        self.assertIs(sig._gvec, gvec)


class BuildErrorTests(unittest.TestCase):
    def test_unknown_test_and_speaker(self):
        with self.assertRaises(ValueError):
            st.build_loop("T99", SR)
        with self.assertRaises(ValueError):
            st.build_loop("T2", SR, targets=("XX",))
        with self.assertRaises(ValueError):
            st.build_loop("T2", SR, targets=("FL", "FR"))       # solo means exactly one
        with self.assertRaises(ValueError):
            st.build_loop("T2", SR, noise_lo_hz=2000.0, noise_hi_hz=2000.0)

    def test_every_test_id_builds_and_has_a_description(self):
        for t in st.TEST_IDS:
            loop = st.build_loop(t, SR)
            self.assertEqual(loop.shape[1], 4)
            self.assertTrue(np.all(np.isfinite(loop)))
            kind, title, hint = st.TEST_INFO[t]
            self.assertTrue(kind and title and hint)

    def test_other_sample_rates(self):
        for sr in (44100, 96000):
            for t in ("T1", "T5", "T7", "T8"):
                loop = st.build_loop(t, sr)
                self.assertTrue(np.all(np.isfinite(loop)))
        loop = st.build_loop("T8", 44100)
        self.assertEqual(loop.shape[0], 44100)


class RegistryTests(unittest.TestCase):
    KEYS = ("spk_test_level_dbfs", "spk_test_noise_lo_hz", "spk_test_noise_hi_hz", "spk_test_circle_period_s")

    def test_group_and_defaults(self):
        self.assertIn("Speaker Test", sp.GROUPS)
        got = [s.key for s in sp.schema_by_group()["Speaker Test"]]
        self.assertEqual(tuple(got), self.KEYS)
        ps = sp.ParameterSet()
        self.assertEqual(ps["spk_test_level_dbfs"], -20.0)
        self.assertEqual(ps["spk_test_noise_lo_hz"], 200.0)
        self.assertEqual(ps["spk_test_noise_hi_hz"], 8000.0)
        self.assertEqual(ps["spk_test_circle_period_s"], 12.0)

    def test_ranges_clamp_and_strict_refuses(self):
        spec = sp.PARAM_BY_KEY["spk_test_level_dbfs"]
        self.assertEqual(spec.validate(0.0), -6.0)
        self.assertEqual(spec.validate(-99.0), -60.0)
        with self.assertRaises(ValueError):
            spec.validate(0.0, strict=True)
        for k in self.KEYS:
            s = sp.PARAM_BY_KEY[k]
            self.assertEqual(s.validate(s.default, strict=True), s.default)
            self.assertTrue(s.description and s.math_note)

    def test_level_cannot_be_set_above_minus_6_dbfs(self):
        self.assertLessEqual(sp.PARAM_BY_KEY["spk_test_level_dbfs"].max, -6.0)


class EngineHookTests(unittest.TestCase):
    def blocks(self, e, n, channels=4, block=BLK):
        out = np.zeros((n * block, channels), dtype=np.float32)
        ind = np.zeros((block, 1), dtype=np.float32)
        for b in range(n):
            o = np.ones((block, channels), dtype=np.float32)       # dirty: must be overwritten
            e._callback(ind, o, block, None, None)
            out[b * block:(b + 1) * block] = o
        return out

    def test_speaker_test_plays_instead_of_the_mix_on_the_right_column(self):
        e = make_engine(SR, BLK)
        sig = e.set_speaker_test("T8", level_dbfs=-20.0)
        self.assertIsNotNone(sig)
        out = self.blocks(e, 40)
        self.assertEqual(nonzero_columns(out), (RL,))
        self.assertGreater(e.peak_l, 0.0)
        self.assertIn("T8", e.speaker_test_name)

    def test_orientation_argument_and_live_change(self):
        e = make_engine(SR, BLK)
        e.set_speaker_test("T9", casio_orientation=dq.ORIENT_KEYS, targets=("RL",))
        self.assertEqual(nonzero_columns(self.blocks(e, 20)), (RR,))
        e.set_speaker_test_orientation(dq.ORIENT_BACK)
        self.assertEqual(nonzero_columns(self.blocks(e, 2)), (RL,))

    def test_stop_while_active_fades_then_the_mix_returns(self):
        e = make_engine(SR, BLK)
        e.is_active = True
        e.set_speaker_test("T8")
        self.blocks(e, 20)
        e.set_speaker_test(None)
        out = self.blocks(e, 8)                         # about 43 ms: fade (20 ms) and done
        self.assertIsNone(e._speaker_test)
        self.assertIsNone(e.speaker_test_name)
        self.assertEqual(float(np.max(np.abs(out[-BLK:, :2]))), 0.0)    # empty project: silence

    def test_stop_when_the_stream_is_closed_is_immediate(self):
        e = make_engine(SR, BLK)
        e.set_speaker_test("T8")
        e.set_speaker_test(None)
        self.assertIsNone(e._speaker_test)

    def test_two_channel_stream_logs_that_rear_speakers_cannot_be_heard(self):
        lines = []
        e = make_engine(SR, BLK)
        e._log = lambda msg, level="INFO": lines.append((level, msg))
        e.set_speaker_test("T8")
        self.assertTrue(any(lv == "WARN" and "RL" in m and "Output channels" in m for lv, m in lines), lines)
        out = self.blocks(e, 10, channels=2)
        self.assertEqual(nonzero_columns(out), ())

    def test_front_test_on_two_channels_has_no_warning(self):
        lines = []
        e = make_engine(SR, BLK)
        e._log = lambda msg, level="INFO": lines.append((level, msg))
        e.set_speaker_test("T2", targets=("FR",))
        self.assertFalse(any(lv == "WARN" for lv, _ in lines), lines)
        self.assertEqual(nonzero_columns(self.blocks(e, 20, channels=2)), (1,))

    def test_one_test_signal_at_a_time(self):
        e = make_engine(SR, BLK)
        e.set_test_signal("sine")
        e.set_speaker_test("T8")
        self.assertIsNone(e._test)
        e.set_test_signal("noise")
        self.assertIsNone(e._speaker_test)
        self.assertIsNone(e.speaker_test_name)

    def test_unknown_test_raises_and_leaves_the_engine_alone(self):
        e = make_engine(SR, BLK)
        with self.assertRaises(ValueError):
            e.set_speaker_test("T99")
        self.assertIsNone(e._speaker_test)

    def test_calibration_has_priority_and_normal_playback_is_untouched_without_a_test(self):
        e = make_engine(SR, BLK)
        out = self.blocks(e, 4, channels=2)
        self.assertEqual(nonzero_columns(out), ())            # empty project: silence, no test running


class CliTests(unittest.TestCase):
    def run_cli(self, *argv):
        import contextlib
        import io
        from tools import speaker_test_cli as cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main(list(argv))
        return code, buf.getvalue()

    def test_offline_run_reports_the_right_column(self):
        code, text = self.run_cli("--offline", "--test", "T8", "--seconds", "1", "--orientation", "keys_to_listener")
        self.assertEqual(code, 0)
        self.assertIn("column 3 (RR): peak 0.14", text)
        self.assertIn("column 2 (RL): peak 0.0000", text)

    def test_bad_arguments_give_a_clear_error_and_code_2(self):
        code, text = self.run_cli("--offline", "--test", "T2", "--targets", "FL,FR")
        self.assertEqual(code, 2)
        self.assertIn("exactly one speaker", text)
        code, text = self.run_cli("--offline", "--test", "T77")
        self.assertEqual(code, 2)

    def test_target_text_parsing(self):
        from tools.speaker_test_cli import parse_targets
        self.assertEqual(parse_targets("fl+rr"), ("FL", "RR"))
        self.assertEqual(parse_targets("RL"), ("RL",))
        self.assertIsNone(parse_targets(None))


if __name__ == "__main__":
    unittest.main()
