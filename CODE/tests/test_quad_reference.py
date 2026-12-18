"""Desk Quad Phase D1a: offline quad reference.

  * Lagrange-3 constant delay (taps, centroid, phase, block independence)
  * bass fold into FL / FR (`BassManagementProcessor.process_fold_block`), and the
    7.1.4 LFE behaviour unchanged
  * `spatial_export.render_quad_bed` equals the independent `tests/reference_quad.py`
    within 1e-5 at several block sizes, moving and static sources, spread, non-3D track
  * a source at a speaker azimuth lands mostly in that speaker; delay and trim exact
  * mutation checks: removing the delay, the trim, the fold or the smoothing must make
    the parity test fail
  * `render_surround_bed` source unchanged

No sound card, no tkinter.
"""

import hashlib
import inspect
import math
import unittest
from unittest import mock

import numpy as np

from tests import _stubs  # noqa: F401
from tests import reference_quad as ref
from tests.fake_stream import sine
from track import Track
import desk_quad as dq
import spatial_export as sexp
import spatial_panner as sp_pan
from spatial_audio import spherical_to_cartesian
from spatial_calibration import BassManagementProcessor, FOLD_GAIN_DB
from spatial_scene import ListenerSpec, SpatialSceneV2, SpeakerSpec

SR = 48000
PARITY_TOL = 1e-5
XOVER = 160.0
# Per speaker (FL, FR, RL, RR): delay_ms, gain_db, polarity. Non-trivial on purpose.
TRIMS = ((1.25, -1.0, 1), (0.0, 0.0, 1), (2.5, -2.5, 1), (3.1, -0.5, -1))
SURROUND_SOURCE_SHA256 = "4a5bd5b12effbc05fa7af664237e2a90fba7239ba73af71da1eb25debf9e823b"


def _scene(panner="legacy"):
    sc = SpatialSceneV2()
    sc.params["panner"] = panner
    return sc


def _speakers(params, trims=TRIMS):
    spk = dq.make_desk_quad_preset("desk_quad_rect", params)
    for sp, (d, g, p) in zip(spk, trims):
        sp.delay_ms, sp.gain_db, sp.polarity = d, g, p
    return spk


def _tracks():
    """Orbiting track (full circle in 0.5 s so the rear pair is reached), a 3D-off track
    panned right, a wide orbiting track and a static bass source behind the listener."""
    n = int(SR * 0.5)
    a = Track("orbit", SR)
    a.load_from_array(sine(n, SR, freq=440.0, amp=0.3), 0)
    a.spatial.enabled = True
    a.spatial.mode = "orbit_cw"
    a.spatial.speed_rpm = 120.0
    a.spatial.orbit_radius = 2.0
    b = Track("bass", SR)
    b.load_from_array(sine(n, SR, freq=110.0, amp=0.3), 0)
    b.pan = 0.4
    b.spatial.spread = 0.5
    c = Track("wide", SR)
    c.load_from_array(sine(n, SR, freq=1500.0, amp=0.2), 0)
    c.spatial.enabled = True
    c.spatial.mode = "orbit_ccw"
    c.spatial.speed_rpm = 45.0
    c.spatial.orbit_radius = 1.4
    c.spatial.spread = 0.8
    d = Track("rear_bass", SR)                       # static, behind the listener: feeds the fold
    d.load_from_array(sine(n, SR, freq=90.0, amp=0.3), 0)
    d.spatial.enabled = True
    d.spatial.mode = "static"
    d.spatial.azimuth_deg, d.spatial.distance = 180.0, 1.2
    return [a, b, c, d]


def _speaker_dicts(spk):
    return [dict(x=s.x, y=s.y, z=s.z, delay_ms=s.delay_ms, gain_db=s.gain_db,
                 polarity=s.polarity, small=s.small, enabled=s.enabled) for s in spk]


def _reference(tracks, sc, spk, block, tail, fold=True, gain_fn=None, xover=XOVER):
    arr_len, loops, total = sexp._arrangement_total(tracks, SR, 1, tail)
    active = sexp._active_tracks(tracks)
    sigs = []
    for t in active:
        x = np.zeros(total)
        x[:t.length] = t.buffer.astype(np.float64) * float(t.gain)
        sigs.append(x)
    n_blocks = (total + block - 1) // block
    pos = [[sexp._track_3d_pos(t, (b * block + 0.5 * min(block, total - b * block)) / SR, sc)[:3]
            for b in range(n_blocks)] for t in active]
    p = sc.params
    return ref.reference_quad_render(
        sigs, pos, _speaker_dicts(spk), SR, block,
        spreads=[t.spatial.spread for t in active],
        ref_distance_m=p["ref_distance_m"], min_distance_m=p["min_distance_m"],
        distance_law_exp=p["distance_law_exp"], xover_hz=xover, fold=fold, gain_fn=gain_fn,
    )


def _render(tracks, sc, spk, block, tail, **kw):
    kw.setdefault("xover_hz", XOVER)
    return sexp.render_quad_bed(tracks, SR, scene=sc, speakers=spk, extra_tail_sec=tail,
                                block_size=block, **kw)


def _amp(x):
    """Steady-state sine amplitude from the second half of x."""
    h = x[len(x) // 2:].astype(np.float64)
    return float(np.sqrt(2.0 * np.mean(h * h)))


# --------------------------------------------------------------------------- #
class LagrangeDelayTests(unittest.TestCase):
    DELAYS = (0.0, 0.4, 1.0, 1.5, 7.3, 96.37, 161.76, 192.0)

    def test_taps_sum_to_one_and_first_moment_is_the_delay(self):
        for d in self.DELAYS:
            b, w = sexp.lagrange3_static_taps(d)
            self.assertAlmostEqual(float(w.sum()), 1.0, places=12, msg=d)
            self.assertAlmostEqual(float(np.sum(w * (b + np.arange(4)))), d, places=9, msg=d)

    def test_two_independent_derivations_give_the_same_taps(self):
        for d in self.DELAYS:
            b, w = sexp.lagrange3_static_taps(d)
            h = ref.lagrange3_fir(d)
            mine = np.zeros(len(h))
            mine[b:b + 4] = w
            self.assertLess(float(np.max(np.abs(mine - h))), 1e-9, d)

    def test_zero_delay_is_identity(self):
        x = np.random.RandomState(1).randn(1000)
        np.testing.assert_allclose(sexp.StaticFractionalDelay(0.0).process(x), x, atol=1e-15)

    def test_impulse_response_centroid_equals_the_delay_to_0p05_sample(self):
        for d in self.DELAYS:
            x = np.zeros(600)
            x[100] = 1.0
            y = sexp.StaticFractionalDelay(d).process(x)
            centroid = float(np.sum(np.arange(600) * y) / np.sum(y)) - 100.0
            self.assertLess(abs(centroid - d), 0.05, d)

    def test_sine_phase_delay_at_1khz_within_0p05_sample(self):
        f, d = 1000.0, 96.37
        n = np.arange(8000)
        x = np.sin(2 * math.pi * f * n / SR)
        y = sexp.StaticFractionalDelay(d).process(x)[2000:]
        m = n[2000:]
        basis = np.stack([np.sin(2 * math.pi * f * m / SR), np.cos(2 * math.pi * f * m / SR)], axis=1)
        a, c = np.linalg.lstsq(basis, y, rcond=None)[0]
        lag = -math.atan2(c, a) / (2 * math.pi * f) * SR      # y = sin(w (n - lag)), known modulo the period
        period = SR / f
        err = (lag - d + 0.5 * period) % period - 0.5 * period
        self.assertLess(abs(err), 0.05)

    def test_block_split_does_not_change_the_output(self):
        x = np.random.RandomState(2).randn(5000)
        whole = sexp.StaticFractionalDelay(161.76).process(x)
        dl = sexp.StaticFractionalDelay(161.76)
        parts, pos = [], 0
        for n in (1, 7, 64, 255, 1000, 17, 3000, 656):
            parts.append(dl.process(x[pos:pos + n]))
            pos += n
        np.testing.assert_allclose(np.concatenate(parts), whole[:pos], atol=1e-12)


# --------------------------------------------------------------------------- #
def _fold_speakers(xover=XOVER):
    spk = [SpeakerSpec("FL", -0.3, 0.7, 0.0), SpeakerSpec("FR", 0.3, 0.7, 0.0),
           SpeakerSpec("RL", -0.3, -0.7, 0.0, small=True), SpeakerSpec("RR", 0.3, -0.7, 0.0, small=True)]
    sc = _scene()
    sc.params["xover_hz"] = xover
    return spk, sc.params


def _tone(f, n=SR, amp=1.0):
    return amp * np.sin(2 * math.pi * f * np.arange(n) / SR)


class BassFoldTests(unittest.TestCase):
    def test_60hz_on_one_casio_speaker_folds_to_fl_and_fr_at_minus_3_db(self):
        spk, ps = _fold_speakers()
        blk = np.zeros((SR, 4))
        blk[:, 2] = _tone(60.0)                                   # RL only
        out = BassManagementProcessor(spk, SR, ps).process_fold_block(blk)
        want = 10 ** (FOLD_GAIN_DB / 20) * ref.lr4_lowpass_magnitude(60.0, XOVER)
        for ch in (0, 1):
            self.assertAlmostEqual(_amp(out[:, ch]) / want, 1.0, delta=0.01, msg=ch)
        self.assertAlmostEqual(20 * math.log10(_amp(out[:, 0])), -3.0 + 20 * math.log10(
            ref.lr4_lowpass_magnitude(60.0, XOVER)), delta=0.1)
        # rear speaker keeps only its high band: LR4 high-pass at 60 Hz is about -34 dB
        self.assertLess(_amp(out[:, 2]), 1.2 * ref.lr4_highpass_magnitude(60.0, XOVER))
        self.assertLess(_amp(out[:, 2]), 0.03)
        self.assertEqual(float(np.max(np.abs(out[:, 3]))), 0.0)

    def test_both_casio_speakers_add_up_in_each_front_speaker(self):
        spk, ps = _fold_speakers()
        blk = np.zeros((SR, 4))
        blk[:, 2] = _tone(60.0)
        blk[:, 3] = _tone(60.0)
        out = BassManagementProcessor(spk, SR, ps).process_fold_block(blk)
        want = 2 * 10 ** (FOLD_GAIN_DB / 20) * ref.lr4_lowpass_magnitude(60.0, XOVER)
        self.assertAlmostEqual(_amp(out[:, 0]) / want, 1.0, delta=0.01)
        self.assertAlmostEqual(_amp(out[:, 1]) / want, 1.0, delta=0.01)

    def test_1khz_is_untouched(self):
        spk, ps = _fold_speakers()
        blk = np.zeros((SR, 4))
        blk[:, 2] = _tone(1000.0)
        out = BassManagementProcessor(spk, SR, ps).process_fold_block(blk)
        self.assertAlmostEqual(_amp(out[:, 2]), 1.0, delta=0.003)
        self.assertLess(_amp(out[:, 0]), 0.002)
        self.assertLess(_amp(out[:, 1]), 0.002)

    def test_front_speakers_are_not_filtered(self):
        spk, ps = _fold_speakers()
        blk = np.zeros((SR, 4))
        blk[:, 0] = _tone(40.0)
        out = BassManagementProcessor(spk, SR, ps).process_fold_block(blk)
        np.testing.assert_array_equal(out[:, 0], blk[:, 0])

    def test_matches_the_independent_lr4_whole_signal(self):
        spk, ps = _fold_speakers()
        rs = np.random.RandomState(3)
        blk = rs.randn(6000, 4) * 0.2
        proc = BassManagementProcessor(spk, SR, ps)
        parts, pos = [], 0
        for n in (1, 100, 512, 33, 2000, 3354):                    # block state carried over
            parts.append(proc.process_fold_block(blk[pos:pos + n]))
            pos += n
        out = np.concatenate(parts)
        feeds = blk.copy()
        bass = np.zeros(len(blk))
        for ch in (2, 3):
            hp, lp = ref.lr4_split(blk[:, ch], XOVER, SR)
            feeds[:, ch] = hp
            bass += lp
        for t in (0, 1):
            feeds[:, t] += 10 ** (-3 / 20) * bass
        np.testing.assert_allclose(out, feeds, atol=1e-10)

    def test_dtype_is_kept_and_input_is_not_modified(self):
        spk, ps = _fold_speakers()
        blk = (np.random.RandomState(4).randn(512, 4) * 0.2).astype(np.float32)
        keep = blk.copy()
        out = BassManagementProcessor(spk, SR, ps).process_fold_block(blk)
        self.assertEqual(out.dtype, np.float32)
        np.testing.assert_array_equal(blk, keep)

    def test_returns_an_unchanged_copy_when_nothing_can_be_folded(self):
        spk, ps = _fold_speakers()
        blk = np.random.RandomState(5).randn(256, 4) * 0.2
        off = ps.clone()
        off["bass_mgmt_enabled"] = False
        out = BassManagementProcessor(spk, SR, off).process_fold_block(blk)
        np.testing.assert_array_equal(out, blk)
        self.assertIsNot(out, blk)
        # no small speaker, or no target: bass must not be removed
        none_small = [SpeakerSpec(s.id, s.x, s.y, s.z) for s in spk]
        np.testing.assert_array_equal(BassManagementProcessor(none_small, SR, ps).process_fold_block(blk), blk)
        np.testing.assert_array_equal(
            BassManagementProcessor(spk, SR, ps).process_fold_block(blk, fold_targets=[]), blk)

    def test_714_style_lfe_routing_is_unchanged(self):
        spk, ps = _fold_speakers()
        lay = spk[:3] + [SpeakerSpec("LFE", 0.0, 2.0, -0.35)]
        blk = np.zeros((SR, 4))
        blk[:, 2] = _tone(60.0)
        out = BassManagementProcessor(lay, SR, ps).process_block(blk)
        self.assertAlmostEqual(_amp(out[:, 3]) / ref.lr4_lowpass_magnitude(60.0, XOVER), 1.0, delta=0.01)
        self.assertLess(_amp(out[:, 2]), 0.03)
        self.assertEqual(float(np.max(np.abs(out[:, 0]))), 0.0)


# --------------------------------------------------------------------------- #
class QuadBedParityTests(unittest.TestCase):
    TAIL = 0.05

    def _check(self, block, panner="legacy", fold=True):
        sc = _scene(panner)
        spk = _speakers(sc.params)
        tracks = _tracks()
        gain_fn = None
        if panner != "legacy":
            eng = sp_pan.SpatialPannerEngine(spk, ListenerSpec(), sc.params)
            vs = float(sc.params["vbap_spread_deg"])
            gain_fn = lambda p, s: eng.compute_gains(p, True, max(vs, s * 90.0))   # noqa: E731
        out = _render(tracks, sc, spk, block, self.TAIL, fold=fold)
        want = _reference(tracks, sc, spk, block, self.TAIL, fold=fold, gain_fn=gain_fn)
        self.assertEqual(out.shape, want.shape)
        return out, want

    def test_equals_the_independent_reference_at_several_block_sizes(self):
        for block in (64, 256, 1000, 1024, sexp.RENDER_BLOCK):
            out, want = self._check(block)
            self.assertLess(float(np.max(np.abs(out - want))), PARITY_TOL, block)

    def test_the_scene_really_drives_every_speaker_and_the_fold(self):
        out, _ = self._check(256)
        for ch in range(4):
            self.assertGreater(float(np.max(np.abs(out[:, ch]))), 0.02, ch)
        folded, _ = self._check(256, fold=False)
        self.assertGreater(float(np.max(np.abs(out - folded))), 0.01)

    def test_stages_after_the_panner_match_with_vbap_gains(self):
        out, want = self._check(256, panner="vbap")
        self.assertLess(float(np.max(np.abs(out - want))), PARITY_TOL)

    def test_limiter_false_is_before_limiting(self):
        sc = _scene()
        spk = _speakers(sc.params, trims=((0, 0, 1),) * 4)
        t = Track("loud", SR)
        t.load_from_array(sine(int(SR * 0.2), SR, freq=300.0, amp=1.9), 0)
        t.spatial.enabled = True
        t.spatial.mode = "static"
        t.spatial.azimuth_deg = -30.0
        t.spatial.distance = 1.0
        raw = _render([t], sc, spk, 256, 0.02, limiter=False)
        lim = _render([t], sc, spk, 256, 0.02, limiter=True)
        self.assertGreater(float(np.max(np.abs(raw))), 1.2)
        self.assertLessEqual(float(np.max(np.abs(lim))), 1.0 + 1e-6)

    def test_inputs_are_not_modified_and_master_gain_scales(self):
        sc = _scene()
        spk = _speakers(sc.params)
        before = [(s.delay_ms, s.gain_db, s.polarity) for s in spk]
        tracks = _tracks()
        a = _render(tracks, sc, spk, 256, 0.02)
        b = _render(tracks, sc, spk, 256, 0.02, master_gain=0.5)
        self.assertEqual(before, [(s.delay_ms, s.gain_db, s.polarity) for s in spk])
        self.assertEqual(a.dtype, np.float32)
        np.testing.assert_allclose(b, 0.5 * a, atol=1e-6)

    def test_argument_checks(self):
        sc = _scene()
        spk = _speakers(sc.params)
        empty = sexp.render_quad_bed([], SR, scene=sc, speakers=spk)
        self.assertEqual(empty.shape, (SR, 4))
        with self.assertRaises(ValueError):
            sexp.render_quad_bed(_tracks(), SR, scene=sc, speakers=spk[:3])
        with self.assertRaises(ValueError):
            sexp.render_quad_bed(_tracks(), SR, scene=sc, speakers=spk, block_size=0)


# --------------------------------------------------------------------------- #
def _static_track(az, el, dist, sig, freq=None):
    t = Track("src", SR)
    t.load_from_array(sig, 0)
    t.spatial.enabled = True
    t.spatial.mode = "static"
    t.spatial.azimuth_deg, t.spatial.elevation_deg, t.spatial.distance = az, el, dist
    return t


def _az_el(sp):
    az = math.degrees(math.atan2(sp.x, sp.y))
    el = math.degrees(math.atan2(sp.z, math.hypot(sp.x, sp.y)))
    return az, el


class QuadBedBehaviourTests(unittest.TestCase):
    def _flat(self, panner="vbap"):
        sc = _scene(panner)
        return sc, _speakers(sc.params, trims=((0, 0, 1),) * 4)

    def test_angle_helper_points_at_the_speaker(self):
        sc, spk = self._flat()
        for sp in spk:
            az, el = _az_el(sp)
            x, y, z = spherical_to_cartesian(az, el, 1.0)
            u = np.array([sp.x, sp.y, sp.z]) / np.linalg.norm([sp.x, sp.y, sp.z])
            self.assertLess(float(np.linalg.norm(np.array([x, y, z]) - u)), 0.01, sp.id)

    def test_source_at_a_speaker_azimuth_lands_mostly_in_that_speaker(self):
        sc, spk = self._flat()
        sig = sine(SR // 2, SR, freq=1000.0, amp=0.3)           # 1 kHz: the fold stays negligible
        for k, sp in enumerate(spk):
            az, el = _az_el(sp)
            out = _render([_static_track(az, el, 1.5, sig)], sc, spk, 256, 0.02)
            e = np.sum(out.astype(np.float64) ** 2, axis=0)
            self.assertGreater(e[k] / e.sum(), 0.95, "%s energy fraction %s" % (sp.id, e / e.sum()))

    def test_delay_trim_and_polarity_are_exact_on_an_impulse(self):
        sc = _scene("vbap")
        trims = ((0, 0, 1), (0, 0, 1), (3.37, -6.0, -1), (0, 0, 1))
        spk = _speakers(sc.params, trims=trims)
        az, el = _az_el(spk[2])
        x = np.zeros(SR // 2, dtype=np.float32)
        x[2000] = 1.0
        out = _render([_static_track(az, el, 1.0, x)], sc, spk, 256, 0.02, fold=False)
        col = out[:, 2].astype(np.float64)
        d_want = 3.37 * SR / 1000.0
        centroid = float(np.sum(np.arange(len(col)) * col) / np.sum(col)) - 2000.0
        self.assertLess(abs(centroid - d_want), 0.05)
        self.assertAlmostEqual(float(np.sum(col)), -10 ** (-6.0 / 20), places=4)
        self.assertLess(float(np.max(np.abs(out[:, [0, 1, 3]]))), 1e-4)

    def test_front_speakers_are_aligned_with_no_delay_when_delay_is_zero(self):
        sc, spk = self._flat()
        az, el = _az_el(spk[0])
        x = np.zeros(SR // 2, dtype=np.float32)
        x[1000] = 1.0
        out = _render([_static_track(az, el, 1.0, x)], sc, spk, 256, 0.02)
        self.assertEqual(int(np.argmax(np.abs(out[:, 0]))), 1000)


# --------------------------------------------------------------------------- #
class MutationChecksTests(unittest.TestCase):
    """The parity comparison must be sensitive to each stage: break one on the render
    side only and the error against the (unbroken) reference must be large."""
    BLOCK = 1024
    TAIL = 0.05

    def _err(self, spk_mod=None, render_kw=None, patch=None):
        sc = _scene()
        spk = _speakers(sc.params)
        tracks = _tracks()
        want = _reference(tracks, sc, spk, self.BLOCK, self.TAIL)
        spk_r = [s.clone() for s in spk]
        if spk_mod:
            spk_mod(spk_r)
        kw = dict(render_kw or {})
        if patch is not None:
            with patch():
                out = _render(tracks, sc, spk_r, self.BLOCK, self.TAIL, **kw)
        else:
            out = _render(tracks, sc, spk_r, self.BLOCK, self.TAIL, **kw)
        return float(np.max(np.abs(out - want)))

    def test_unbroken_render_passes(self):
        self.assertLess(self._err(), PARITY_TOL)

    def test_removing_the_delay_fails(self):
        def zero_delay(spk):
            for s in spk:
                s.delay_ms = 0.0
        self.assertGreater(self._err(spk_mod=zero_delay), 1e-3)

    def test_removing_the_trim_fails(self):
        def flat(spk):
            for s in spk:
                s.gain_db, s.polarity = 0.0, 1
        self.assertGreater(self._err(spk_mod=flat), 1e-3)

    def test_removing_only_the_polarity_fails(self):
        def pol(spk):
            for s in spk:
                s.polarity = 1
        self.assertGreater(self._err(spk_mod=pol), 1e-3)

    def test_removing_the_fold_fails(self):
        self.assertGreater(self._err(render_kw=dict(fold=False)), 1e-3)

    def test_a_wrong_fold_level_fails(self):
        self.assertGreater(self._err(render_kw=dict(fold_gain_db=-6.0)), 1e-3)

    def test_removing_the_gain_smoothing_fails(self):
        def no_ramp(self_, mono_block, target_gains, out_multi):
            g1 = np.asarray(target_gains, dtype=np.float32)
            for ch in range(len(g1)):
                out_multi[:, ch] += mono_block * g1[ch]
        patch = lambda: mock.patch.object(sp_pan.GainVectorSmoother, "apply_add", no_ramp)   # noqa: E731
        self.assertGreater(self._err(patch=patch), 1e-4)


# --------------------------------------------------------------------------- #
class LegacyExportUntouchedTests(unittest.TestCase):
    def test_render_surround_bed_source_is_unchanged(self):
        src = inspect.getsource(sexp.render_surround_bed)
        self.assertEqual(hashlib.sha256(src.encode()).hexdigest(), SURROUND_SOURCE_SHA256,
                         "render_surround_bed was edited: legacy exports must stay bit-exact")


if __name__ == "__main__":
    unittest.main()
