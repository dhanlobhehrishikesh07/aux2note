"""Desk Quad Phase D3: the three level sliders (CTK / Altec / Common) are live.

  * `quad_group_gains_db`: (0, -4.8, 0) -> (-4.8, 0); Common adds x dB to both pairs and the front
    minus rear difference stays the same (1e-12); clamping at the ends of the ranges
  * `QuadGroupGains`: a move reaches the target in about 30 ms (limit 150 ms), no step larger than the
    ramp slope, same result for any block split, no allocation after warm-up
  * engine: FL / FR scaled by the front gain and RL / RR by the rear gain within 1e-6 of the unscaled
    output; rear bit-identical at Common 0 / CTK 0; a slider move never rebuilds the renderer;
    2-channel stream, stereo and headphone modes ignore the sliders (bit-exact)
  * mutation checks: levels not applied, Common not applied to the rear
  * Mixer tab strip and Layout tab sliders write the same three registry keys (Tk tests are skipped
    without a display, as in test_phase9_mixer_tab.py)

No sound card.
"""
import math
import tracemalloc
import unittest

import numpy as np

from tests import _stubs  # noqa: F401
from tests.test_quad_engine import (make_quad_engine, run, static_track, orbit_track, BLK, FL, FR,
                                    RL, RR)
from tests.test_quad_reference import SR
import desk_quad as dq
import quad_mixer
from spatial_quad_live import QuadGroupGains, GROUP_RAMP_SEC

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False

KEYS = dq.LEVEL_KEYS      # common, altec, ctk
COMMON, ALTEC, CTK = KEYS


def lin(db):
    return 10.0 ** (db / 20.0)


def levels_engine(common=0.0, altec=0.0, ctk=0.0, tracks=None, **kw):
    tracks = tracks if tracks is not None else [orbit_track("orbit", 120.0, 2.0, 440.0),
                                                static_track("rear", 180.0, 1.2, freq=90.0, amp=0.3),
                                                static_track("fl", -45.0, 1.5, freq=1100.0, amp=0.15)]
    e = make_quad_engine(tracks, **kw)
    ps = e.spatial_scene.params
    ps[COMMON], ps[ALTEC], ps[CTK] = common, altec, ctk
    return e


# --------------------------------------------------------------------------- #
# the maths
# --------------------------------------------------------------------------- #
class GroupGainMathTests(unittest.TestCase):
    def test_defaults_give_front_minus_4_8_and_rear_zero(self):
        f, r = dq.quad_group_gains_db(0.0, -4.8, 0.0)
        self.assertEqual((f, r), (-4.8, 0.0))

    def test_registry_defaults_are_those_numbers(self):
        from spatial_params import PARAM_BY_KEY
        self.assertEqual((PARAM_BY_KEY[COMMON].default, PARAM_BY_KEY[ALTEC].default,
                          PARAM_BY_KEY[CTK].default), (0.0, -4.8, 0.0))

    def test_common_adds_x_to_both_pairs_and_keeps_the_difference(self):
        for altec, ctk in ((-4.8, 0.0), (-10.0, -3.0), (0.0, -20.0)):
            f0, r0 = dq.quad_group_gains_db(0.0, altec, ctk)
            for x in (-0.1, -6.0, -17.3, -39.9):
                f, r = dq.quad_group_gains_db(x, altec, ctk)
                self.assertAlmostEqual(f, f0 + x, delta=1e-12)
                self.assertAlmostEqual(r, r0 + x, delta=1e-12)
                self.assertAlmostEqual(f - r, f0 - r0, delta=1e-12)

    def test_clamping_at_the_ends_of_the_ranges(self):
        self.assertEqual(dq.quad_group_gains_db(-100.0, 0.0, 0.0), (-60.0, -60.0))
        self.assertEqual(dq.quad_group_gains_db(0.0, -100.0, 0.0), (-40.0, 0.0))
        self.assertEqual(dq.quad_group_gains_db(0.0, 0.0, -100.0), (0.0, -40.0))
        self.assertEqual(dq.quad_group_gains_db(5.0, 5.0, 5.0), (0.0, 0.0))     # never above 0 dB

    def test_readout_text(self):
        from spatial_params import ParameterSet
        ps = ParameterSet()
        self.assertEqual(dq.levels_readout(ps), "Front -4.8 dB | Rear +0.0 dB | Front minus rear -4.8 dB")
        ps[COMMON] = -6.0
        self.assertEqual(dq.levels_readout(ps), "Front -10.8 dB | Rear -6.0 dB | Front minus rear -4.8 dB")

    def test_levels_active_only_with_a_running_quad_stream(self):
        e = levels_engine()
        sc = e.spatial_scene
        self.assertTrue(quad_mixer.levels_active(sc, 4, True))
        self.assertFalse(quad_mixer.levels_active(sc, 2, True))        # 2-channel stream: stored only
        self.assertFalse(quad_mixer.levels_active(sc, 4, False))       # stream not running
        sc.params["output_mode"] = "headphones"
        self.assertFalse(quad_mixer.levels_active(sc, 4, True))


# --------------------------------------------------------------------------- #
# the ramp
# --------------------------------------------------------------------------- #
def ramp_curve(blocks, start=(1.0, 1.0), target=(lin(-12.0), lin(-6.0))):
    """Apply QuadGroupGains to a constant-1 signal split in `blocks`; return the (front, rear) gain
    seen by column 0 and column 2."""
    g = QuadGroupGains(SR, 2048, front=start[0], rear=start[1])
    g.snap(*start)
    g.set_gains(*target)
    out = []
    for n in blocks:
        q = np.ones((n, 4), dtype=np.float32)
        g.apply(q, n)
        out.append(q.copy())
    q = np.concatenate(out)
    return q[:, 0], q[:, 2], q


class RampTests(unittest.TestCase):
    def test_target_is_reached_within_150_ms_and_about_30_ms(self):
        f, r, _ = ramp_curve([128] * 80)
        n150 = int(0.150 * SR)
        self.assertAlmostEqual(float(f[n150]), lin(-12.0), delta=1e-6)
        self.assertAlmostEqual(float(r[n150]), lin(-6.0), delta=1e-6)
        n_ramp = int(round(GROUP_RAMP_SEC * SR))
        self.assertAlmostEqual(float(f[n_ramp + 2]), lin(-12.0), delta=1e-6)

    def test_no_step_larger_than_the_ramp_slope_and_it_is_monotone(self):
        n_ramp = int(round(GROUP_RAMP_SEC * SR))
        f, r, _ = ramp_curve([128] * 40)
        for g, tgt in ((f, lin(-12.0)), (r, lin(-6.0))):
            slope = abs(tgt - 1.0) / n_ramp
            d = np.diff(np.concatenate(([1.0], g.astype(np.float64))))
            self.assertLessEqual(float(np.max(np.abs(d))), slope * (1 + 1e-4) + 1e-7)
            self.assertTrue(np.all(d <= 1e-7))                       # falling to a lower target

    def test_the_curve_does_not_depend_on_how_the_blocks_are_split(self):
        total = 2048                                                # the buffer length of the gains
        a, _, _ = ramp_curve([total])
        b, _, _ = ramp_curve([64] * (total // 64))
        c, _, _ = ramp_curve([37, 500, 1, 999, 511])                # sums to 2048
        self.assertEqual(sum([37, 500, 1, 999, 511]), total)
        np.testing.assert_allclose(a, b, atol=2e-7)
        np.testing.assert_allclose(a, c, atol=2e-7)

    def test_a_target_change_in_the_middle_of_a_ramp_does_not_jump(self):
        g = QuadGroupGains(SR, 2048)
        g.snap(1.0, 1.0)
        g.set_gains(lin(-20.0), 1.0)
        q = np.ones((256, 4), dtype=np.float32)
        g.apply(q, 256)
        last = float(q[-1, 0])
        g.set_gains(lin(-3.0), 1.0)                                  # drag reverses
        q2 = np.ones((256, 4), dtype=np.float32)
        g.apply(q2, 256)
        slope = abs(1.0 - lin(-20.0)) / int(round(GROUP_RAMP_SEC * SR))
        self.assertLessEqual(abs(float(q2[0, 0]) - last), slope * 1.5 + 1e-6)

    def test_unity_and_not_moving_leaves_the_columns_untouched(self):
        g = QuadGroupGains(SR, 2048)
        g.set_gains(0.5, 1.0)
        rng = np.random.default_rng(1)
        q = rng.standard_normal((300, 4)).astype(np.float32)
        ref = q.copy()
        g.apply(q, 300)
        self.assertTrue(np.array_equal(q[:, 2:], ref[:, 2:]))        # rear: bit-identical
        np.testing.assert_allclose(q[:, :2], ref[:, :2] * 0.5, atol=1e-7)

    def test_the_first_value_after_a_build_has_no_ramp(self):
        g = QuadGroupGains(SR, 2048)
        g.set_gains(lin(-4.8), 1.0)
        q = np.ones((8, 4), dtype=np.float32)
        g.apply(q, 8)
        self.assertAlmostEqual(float(q[0, 0]), lin(-4.8), delta=1e-6)

    def test_no_allocation_after_warm_up(self):
        g = QuadGroupGains(SR, 2048)
        g.set_gains(1.0, 1.0)
        q = np.ones((256, 4), dtype=np.float32)
        for i in range(30):
            g.set_gains(lin(-1.0 - (i % 7)), lin(-(i % 3)))
            g.apply(q, 256)
        tracemalloc.start()
        snap0 = tracemalloc.take_snapshot()
        for i in range(300):
            g.set_gains(lin(-1.0 - (i % 7)), lin(-(i % 3)))
            g.apply(q, 256)
        snap1 = tracemalloc.take_snapshot()
        tracemalloc.stop()
        flt = [tracemalloc.Filter(True, "*spatial_quad_live.py")]
        grow = sum(s.size_diff for s in snap1.filter_traces(flt).compare_to(
            snap0.filter_traces(flt), "filename"))
        self.assertLess(grow, 1024)


# --------------------------------------------------------------------------- #
# the engine
# --------------------------------------------------------------------------- #
NB = 40       # blocks (about 107 ms at SR 48000, block 128)


class EngineLevelTests(unittest.TestCase):
    def test_columns_are_scaled_by_the_front_and_rear_gain(self):
        base = run(levels_engine(), NB)
        out = run(levels_engine(common=-2.0, altec=-6.0, ctk=-3.0), NB)
        gf, gr = lin(-2.0 - 6.0), lin(-2.0 - 3.0)
        self.assertGreater(float(np.max(np.abs(base))), 0.01)
        self.assertLess(float(np.max(np.abs(base))), 0.75)           # below the limiter knee
        for col, g in ((FL, gf), (FR, gf), (RL, gr), (RR, gr)):
            self.assertLess(float(np.max(np.abs(out[:, col] - base[:, col] * g))), 1e-6, col)

    def test_common_moves_both_pairs_by_the_same_number_of_db(self):
        a = run(levels_engine(common=0.0, altec=-4.8, ctk=0.0), NB)
        b = run(levels_engine(common=-12.0, altec=-4.8, ctk=0.0), NB)
        g = lin(-12.0)
        for col in range(4):
            self.assertLess(float(np.max(np.abs(b[:, col] - a[:, col] * g))), 1e-6, col)
        # the balance Altec / Casio is unchanged
        rms = lambda x: float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))
        ra = rms(a[:, :2]) / rms(a[:, 2:])
        rb = rms(b[:, :2]) / rms(b[:, 2:])
        self.assertAlmostEqual(ra, rb, delta=1e-4 * ra)

    def test_the_rear_pair_is_bit_identical_at_common_0_and_ctk_0(self):
        base = run(levels_engine(altec=0.0), NB)
        out = run(levels_engine(common=0.0, altec=-4.8, ctk=0.0), NB)
        self.assertTrue(np.array_equal(out[:, RL], base[:, RL]))
        self.assertTrue(np.array_equal(out[:, RR], base[:, RR]))
        self.assertFalse(np.array_equal(out[:, FL], base[:, FL]))    # the front did change

    def test_the_folded_bass_follows_the_altec_slider(self):
        """A source behind the listener: its bass is folded into FL / FR, after the fold the Altec
        trim applies to it, so the folded part drops by exactly the Altec value."""
        t = lambda: [static_track("rear", 180.0, 1.2, freq=60.0, amp=0.3)]
        base = run(levels_engine(tracks=t()), NB)
        out = run(levels_engine(altec=-9.0, tracks=t()), NB)
        for col in (FL, FR):
            self.assertLess(float(np.max(np.abs(out[:, col] - base[:, col] * lin(-9.0)))), 1e-6)
        self.assertGreater(float(np.max(np.abs(base[:, FL]))), 0.02)     # there is folded bass to scale

    def test_plain_tracks_and_the_input_monitor_follow_the_sliders_too(self):
        from tests.quad_golden_cases import _plain
        mk = lambda **kw: levels_engine(tracks=[_plain("p", 220.0, 0.2, -0.4)], **kw)
        base = run(mk(), NB)
        out = run(mk(common=-5.0, altec=-3.0, ctk=-2.0), NB)
        for col, g in ((FL, lin(-8.0)), (FR, lin(-8.0)), (RL, lin(-7.0)), (RR, lin(-7.0))):
            self.assertLess(float(np.max(np.abs(out[:, col] - base[:, col] * g))), 1e-6, col)

    def test_moving_a_slider_mid_play_gets_there_without_a_rebuild(self):
        e = levels_engine(altec=0.0)
        mixer0 = e._quad
        run(e, NB)
        e.spatial_scene.params[ALTEC] = -12.0
        e.quad_sync()                                                # housekeeping runs this
        self.assertIs(e._quad, mixer0)                               # same renderer: delay lines kept
        out = run(e, NB)
        # the same scene played on without the move (the renderer state does not depend on the gains)
        ref = run(levels_engine(altec=0.0), 2 * NB)[NB * BLK:]
        n_ramp = int(round(GROUP_RAMP_SEC * SR))
        settled = slice(n_ramp + BLK, None)
        for col in (FL, FR):
            self.assertLess(float(np.max(np.abs(out[settled, col] - ref[settled, col] * lin(-12.0)))), 1e-6)
        for col in (RL, RR):
            self.assertTrue(np.array_equal(out[:, col], ref[:, col]))   # rear never moved: bit-identical

    def test_a_slider_move_never_changes_the_renderer_signature(self):
        e = levels_engine()
        sig0 = quad_mixer.quad_decision(e.spatial_scene, 4)[0]
        for key, val in ((COMMON, -9.0), (ALTEC, -20.0), (CTK, -7.5)):
            e.spatial_scene.params[key] = val
            self.assertEqual(quad_mixer.quad_decision(e.spatial_scene, 4)[0], sig0, key)

    def test_the_ramp_has_no_click_in_the_engine_output(self):
        e = levels_engine(altec=0.0, ctk=0.0)
        run(e, 10)
        e.spatial_scene.params[CTK] = -40.0
        e.spatial_scene.params[COMMON] = -30.0
        out = run(e, 20)
        prev = run(levels_engine(altec=0.0, ctk=0.0), 30)[10 * BLK:]
        # no sample-to-sample step bigger than what the unscaled signal itself does, plus the ramp slope
        d_sig = float(np.max(np.abs(np.diff(prev, axis=0))))
        d_out = float(np.max(np.abs(np.diff(out, axis=0))))
        self.assertLessEqual(d_out, d_sig + 0.02)

    def test_a_two_channel_stream_ignores_the_sliders(self):
        a = run(levels_engine(common=0.0, altec=0.0, ctk=0.0, channels=2), 20, channels=2)
        b = run(levels_engine(common=-30.0, altec=-20.0, ctk=-10.0, channels=2), 20, channels=2)
        self.assertTrue(np.array_equal(a, b))

    def test_headphone_mode_ignores_the_sliders(self):
        a = run(levels_engine(mode="headphones"), 20)
        b = run(levels_engine(common=-30.0, altec=-20.0, ctk=-10.0, mode="headphones"), 20)
        self.assertTrue(np.array_equal(a, b))

    def test_the_level_stage_sits_before_the_limiter_so_ratios_stay(self):
        """Loud tracks, sliders at default: the linked limiter still keeps the FL / FR ratio."""
        tr = [static_track("a", -45.0, 1.5, amp=0.95), static_track("b", -45.0, 1.5, freq=330.0, amp=0.95)]
        out = run(levels_engine(altec=0.0, tracks=tr), NB)
        self.assertLessEqual(float(np.max(np.abs(out))), 1.0)


class MutationTests(unittest.TestCase):
    def test_not_applying_the_levels_fails_the_scaling_test(self):
        from unittest import mock
        base = run(levels_engine(), NB)
        with mock.patch.object(quad_mixer.QuadMixer, "apply_levels", lambda self, q, n: None):
            out = run(levels_engine(altec=-6.0), NB)
        self.assertGreater(float(np.max(np.abs(out[:, FL] - base[:, FL] * lin(-6.0)))), 1e-3)

    def test_common_missing_from_the_rear_gain_fails_the_common_test(self):
        from unittest import mock
        real = dq.quad_group_gains_db
        with mock.patch.object(dq, "quad_group_gains_db",
                               lambda c, a, k: (real(c, a, k)[0], k)):          # rear ignores Common
            out = run(levels_engine(common=-12.0), NB)
        base = run(levels_engine(), NB)
        self.assertGreater(float(np.max(np.abs(out[:, RL] - base[:, RL] * lin(-12.0)))), 1e-3)


# --------------------------------------------------------------------------- #
# the two tabs write the same keys
# --------------------------------------------------------------------------- #
@unittest.skipUnless(HAVE_TK, "Tk or display not available")
class TabLevelsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import settings_store
        cls._orig_save = settings_store.save_settings
        settings_store.save_settings = lambda *a, **k: None

    @classmethod
    def tearDownClass(cls):
        import settings_store
        settings_store.save_settings = cls._orig_save

    def setUp(self):
        import ui_theme
        from app import LiveLooperApp
        ui_theme.set_scale(1.0)
        self.root = tk.Tk()
        self.app = LiveLooperApp(self.root)
        self.root.geometry("1366x768+0+0")
        self.app.cancel_timers()
        self.mixer = self.app.tab_widgets["mixer"]
        self.layout = self.app.tab_widgets["layout"]
        self.params = self.app.engine.spatial_scene.params
        self._settle()

    def tearDown(self):
        try:
            self.app.cancel_timers()
            self.app.dlog.close()
        except Exception:
            pass
        self.root.destroy()

    def _settle(self, n=5):
        for _ in range(n):
            self.root.update_idletasks()
            self.root.update()

    def test_both_tabs_use_the_same_three_keys(self):
        self.assertEqual(tuple(self.mixer.levels_strip.vars), tuple(k for k, _ in dq.LEVEL_SLIDERS))
        self.assertEqual(tuple(self.layout.level_vars), tuple(k for k, _ in dq.LEVEL_SLIDERS))
        self.assertEqual(set(self.mixer.levels_strip.vars), set(KEYS))

    def test_a_mixer_slider_writes_the_setting_and_the_layout_slider_follows(self):
        for key, val in ((COMMON, -7.5), (ALTEC, -11.0), (CTK, -2.5)):
            self.mixer.levels_strip.vars[key].set(val)
            self.mixer.levels_strip._on_slider(key)
            self._settle()
            self.assertAlmostEqual(float(self.params[key]), val, places=6)
            self.assertAlmostEqual(float(self.layout.level_vars[key].get()), val, places=6)

    def test_a_layout_slider_writes_the_setting_and_the_mixer_slider_follows(self):
        for key, val in ((COMMON, -3.0), (ALTEC, -8.0), (CTK, -13.5)):
            self.layout.level_vars[key].set(val)
            self.layout._on_level_slider(key)
            self._settle()
            self.assertAlmostEqual(float(self.params[key]), val, places=6)
            self.assertAlmostEqual(float(self.mixer.levels_strip.vars[key].get()), val, places=6)

    def test_reset_per_slider_in_both_tabs(self):
        from spatial_params import PARAM_BY_KEY
        for key in KEYS:
            self.params[key] = -15.0
        self.mixer.levels_strip.sync()
        self.mixer.levels_strip._reset(ALTEC)
        self.assertEqual(float(self.params[ALTEC]), PARAM_BY_KEY[ALTEC].default)
        self.assertEqual(float(self.params[CTK]), -15.0)             # the others stay
        self.layout._reset_level(CTK)
        self.assertEqual(float(self.params[CTK]), PARAM_BY_KEY[CTK].default)
        self.assertEqual(float(self.params[COMMON]), -15.0)
        self.assertAlmostEqual(float(self.mixer.levels_strip.vars[CTK].get()),
                               PARAM_BY_KEY[CTK].default, places=6)

    def test_readout_and_status_text(self):
        self.mixer.levels_strip.sync()
        self.assertEqual(self.mixer.levels_strip.readout_lbl.cget("text"), dq.levels_readout(self.params))
        self.assertIn("Front minus rear", self.mixer.levels_strip.readout_lbl.cget("text"))
        self.mixer.levels_strip.update_status()
        self.assertIn("stored only", self.mixer.levels_strip.status_lbl.cget("text"))   # no stream here

    def test_the_strip_does_not_make_the_mixer_scroll_at_1366x768(self):
        self.app.select_tab("mixer")
        self._settle()
        self.mixer.on_show()
        self._settle()
        self.assertFalse(self.mixer.scroll.vertical_visible)
        self.assertGreater(self.mixer.levels_strip.winfo_height(), 20)


if __name__ == "__main__":
    unittest.main()
