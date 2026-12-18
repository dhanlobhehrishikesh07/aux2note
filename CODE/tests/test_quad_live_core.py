"""Desk Quad Phase D1b: live quad renderer core (`spatial_quad_live.LiveSpeakerRenderer`).

  * parity: live output equals `spatial_export.render_quad_bed` (the D1a reference, itself
    proven against `tests/reference_quad.py`) within 1e-5 before any limiter, at blocks
    64, 256, 1024, a block size that does not divide the length, and a `max_block` larger
    than the block in use; both the vbap and the legacy panner
  * the pieces on their own: LR4 fold equals the whole-signal LR4 and
    `BassManagementProcessor.process_fold_block`; delay equals `StaticFractionalDelay`;
    smoothing rules (first block no ramp, silent source keeps its gains)
  * no allocation after `__init__` (tracemalloc over 1000 blocks)
  * benchmark: renderer alone under 25 % of block time at block 256 with 100 sources
  * mutation checks: no delay, no trim, no fold, no smoothing each break parity
  * the crossover setting `quad_xover_hz` (default 160 Hz) and its use

No sound card, no tkinter, no engine.
"""

import time
import tracemalloc
import unittest

import numpy as np
from scipy.signal import sosfilt, sosfreqz

from tests import _stubs  # noqa: F401
from tests.test_quad_reference import SR, XOVER, _scene, _speakers, _tracks
import spatial_export as sexp
import spatial_params as sp_params
from spatial_calibration import BassManagementProcessor, design_lr4_crossover
from spatial_quad_live import LiveSpeakerRenderer, _LiveFold

PARITY_TOL = 1e-5
TAIL = 0.2


def live_render(tracks, sc, spk, block, tail=TAIL, max_block=None, mutate=None, **kw):
    """Drive `LiveSpeakerRenderer` block by block the way the engine will (D2): mono sources,
    positions at the block centre, spread in degrees, one `process` call per block."""
    arr_len, loops, total = sexp._arrangement_total(tracks, SR, 1, tail)
    assert loops == 1
    active = sexp._active_tracks(tracks)
    chains = [t.effects.clone() for t in active]
    mb = max_block or block
    kw.setdefault("xover_hz", XOVER)
    r = LiveSpeakerRenderer(spk, SR, sc.params, max_block=mb, max_sources=len(active) + 1, **kw)
    if mutate is not None:
        mutate(r)
    out = np.zeros((total, 4), np.float32)
    buf = np.zeros((mb, 4), np.float32)
    pos = 0
    while pos < total:
        n = min(block, total - pos)
        t_mid = (pos + 0.5 * n) / SR
        x = np.zeros((len(active), n), np.float32)
        p = np.zeros((len(active), 3))
        sp = np.zeros(len(active))
        for i, (t, c) in enumerate(zip(active, chains)):
            x[i] = sexp._render_track_mono(t, c, pos, n)
            p[i] = sexp._track_3d_pos(t, t_mid, sc)[:3]
            sp[i] = t.spatial.spread
        out[pos:pos + n] = r.process(x, p, buf, spread_degs=r.spread_degs_for(sp))
        pos += n
    return out


def offline(tracks, sc, spk, block, tail=TAIL, **kw):
    kw.setdefault("xover_hz", XOVER)
    return sexp.render_quad_bed(tracks, SR, scene=sc, speakers=spk, extra_tail_sec=tail,
                                block_size=block, **kw)


def _err(a, b):
    return float(np.max(np.abs(a.astype(np.float64) - b.astype(np.float64))))


# --------------------------------------------------------------------------- #
class ParityTests(unittest.TestCase):
    def _check(self, panner, block, max_block=None):
        sc = _scene(panner)
        spk = _speakers(sc.params)
        tr = _tracks()
        off = offline(tr, sc, spk, block)
        live = live_render(tr, sc, spk, block, max_block=max_block)
        self.assertEqual(off.shape, live.shape)
        self.assertGreater(float(np.max(np.abs(off[:, 2:]))), 0.05, "scene must reach the rear pair")
        self.assertLess(_err(off, live), PARITY_TOL, "panner=%s block=%s" % (panner, block))

    def test_vbap_block_64(self):
        self._check("vbap", 64)

    def test_vbap_block_256(self):
        self._check("vbap", 256)

    def test_vbap_block_1024(self):
        self._check("vbap", 1024)

    def test_vbap_block_that_does_not_divide_the_length(self):
        self._check("vbap", 1000)

    def test_legacy_block_256(self):
        self._check("legacy", 256)

    def test_legacy_odd_block(self):
        self._check("legacy", 333)

    def test_max_block_larger_than_the_block_in_use(self):
        self._check("vbap", 100, max_block=1024)

    def test_block_longer_than_the_fold_chunk(self):
        # 1024 frames = four fold chunks; 700 = two chunks and a remainder
        self._check("vbap", 700, max_block=1024)

    def test_fold_off_and_master_gain(self):
        sc = _scene("vbap")
        spk = _speakers(sc.params)
        tr = _tracks()
        off = offline(tr, sc, spk, 256, fold=False, master_gain=0.5)
        live = live_render(tr, sc, spk, 256, fold=False, master_gain=0.5)
        self.assertLess(_err(off, live), PARITY_TOL)

    def test_xover_comes_from_the_registry_when_not_given(self):
        sc = _scene("vbap")
        spk = _speakers(sc.params)
        tr = _tracks()
        sc.params["quad_xover_hz"] = 180.0
        off = offline(tr, sc, spk, 256, xover_hz=180.0)
        live = live_render(tr, sc, spk, 256, xover_hz=None)
        self.assertLess(_err(off, live), PARITY_TOL)
        # and offline with no argument picks the same registry value
        off_default = sexp.render_quad_bed(tr, SR, scene=sc, speakers=spk, extra_tail_sec=TAIL,
                                           block_size=256)
        self.assertLess(_err(off, off_default), 1e-9)


# --------------------------------------------------------------------------- #
class CrossoverSettingTests(unittest.TestCase):
    def test_registry_default_and_range(self):
        spec = sp_params.PARAM_BY_KEY["quad_xover_hz"]
        self.assertEqual(spec.default, 160.0)
        self.assertEqual((spec.min, spec.max), (80.0, 200.0))
        self.assertEqual(spec.group, "Desk Quad")

    def test_clamped_to_range(self):
        ps = sp_params.ParameterSet()
        ps["quad_xover_hz"] = 1000.0
        self.assertEqual(ps["quad_xover_hz"], 200.0)

    def test_seven_one_four_crossover_is_untouched(self):
        self.assertEqual(sp_params.ParameterSet()["xover_hz"], 80.0)

    def test_renderer_uses_it(self):
        sc = _scene("vbap")
        spk = _speakers(sc.params)
        r = LiveSpeakerRenderer(spk, SR, sc.params, max_block=256, max_sources=4)
        self.assertEqual(r.xover_hz, 160.0)
        r = LiveSpeakerRenderer(spk, SR, sc.params, max_block=256, max_sources=4, xover_hz=200.0)
        self.assertEqual(r.xover_hz, 200.0)


# --------------------------------------------------------------------------- #
class FoldTests(unittest.TestCase):
    def _feeds(self, n=5000, seed=3):
        rng = np.random.default_rng(seed)
        return (rng.standard_normal((n, 4)) * 0.2).astype(np.float64)

    def test_matches_the_whole_signal_lr4(self):
        sc = _scene("vbap")
        spk = _speakers(sc.params)
        feeds = self._feeds()
        fold = _LiveFold([2, 3], [0, 1], XOVER, SR, -3.0, 1024)
        got = feeds.copy()
        pos = 0
        for n in (1024, 100, 700, 256, 257, 1, 63, 999, 1024, 576):   # odd splits, > one chunk
            blk = np.zeros((1024, 4))
            blk[:n] = got[pos:pos + n]
            fold.process(blk, n)
            got[pos:pos + n] = blk[:n]
            pos += n
        self.assertEqual(pos, len(feeds))
        sos_lp, sos_hp = design_lr4_crossover(XOVER, SR)
        want = feeds.copy()
        lp = sum(sosfilt(sos_lp, feeds[:, c]) for c in (2, 3))
        for c in (2, 3):
            want[:, c] = sosfilt(sos_hp, feeds[:, c])
        g = 10.0 ** (-3.0 / 20.0)
        want[:, 0] += g * lp
        want[:, 1] += g * lp
        self.assertLess(float(np.max(np.abs(got - want))), 1e-9)

    def test_matches_process_fold_block(self):
        sc = _scene("vbap")
        spk = _speakers(sc.params)
        ps = sc.params.clone()
        ps["xover_hz"] = XOVER
        proc = BassManagementProcessor(spk, SR, ps)
        feeds = self._feeds(3000, seed=8)
        want = np.concatenate([proc.process_fold_block(feeds[i:i + 512].copy(), fold_gain_db=-3.0)
                               for i in range(0, 3000, 512)])
        fold = _LiveFold([2, 3], [0, 1], XOVER, SR, -3.0, 1024)
        got = feeds.copy()
        for i in range(0, 3000, 512):
            n = min(512, 3000 - i)
            blk = np.zeros((1024, 4))
            blk[:n] = got[i:i + n]
            fold.process(blk, n)
            got[i:i + n] = blk[:n]
        self.assertLess(float(np.max(np.abs(got - want))), 1e-9)

    def test_sixty_hz_on_a_casio_speaker_goes_to_the_front_at_minus_3_db(self):
        sc = _scene("vbap")
        spk = _speakers(sc.params, trims=((0, 0, 1),) * 4)
        r = LiveSpeakerRenderer(spk, SR, sc.params, max_block=512, max_sources=2, xover_hz=XOVER)
        n = SR
        t = np.arange(n) / SR
        feed = np.zeros((1, 512), np.float32)
        out = np.zeros((512, 4), np.float32)
        gains = np.zeros((4, 1), np.float32)
        gains[3, 0] = 1.0                                        # all of it on RR
        res = np.zeros((n, 4))
        for i in range(0, n - 511, 512):
            feed[0] = 0.5 * np.sin(2 * np.pi * 60.0 * t[i:i + 512])
            res[i:i + 512] = r.process_with_gains(feed, gains, out)
        h = res[SR // 2:SR // 2 + 8192]
        amp = lambda c: float(np.sqrt(2.0 * np.mean(h[:, c] ** 2)))
        sos_lp, _ = design_lr4_crossover(XOVER, SR)
        lp60 = float(abs(sosfreqz(sos_lp, worN=[2 * np.pi * 60.0 / SR])[1][0]))   # LR4 low-pass at 60 Hz
        want = 0.5 * lp60 * 10.0 ** (-3.0 / 20.0)
        self.assertAlmostEqual(amp(0) / want, 1.0, delta=0.01)
        self.assertAlmostEqual(amp(1) / want, 1.0, delta=0.01)
        self.assertLess(amp(2), 1e-6)
        self.assertLess(amp(3), 0.1 * 0.5)


# --------------------------------------------------------------------------- #
class DelayTrimTests(unittest.TestCase):
    def test_delay_equals_static_fractional_delay_any_split(self):
        sc = _scene("vbap")
        spk = _speakers(sc.params, trims=((1.25, 0.0, 1), (0.0, 0.0, 1), (2.5, 0.0, 1), (3.1, 0.0, 1)))
        r = LiveSpeakerRenderer(spk, SR, sc.params, max_block=1024, max_sources=4, fold=False)
        refs = [sexp.StaticFractionalDelay(s.delay_ms * SR / 1000.0) for s in spk]
        rng = np.random.default_rng(5)
        gains = np.eye(4, dtype=np.float32)
        out = np.zeros((1024, 4), np.float32)
        for n in (1024, 1, 200, 513, 64, 1000):
            src = (rng.standard_normal((4, n)) * 0.3).astype(np.float32)
            res = r.process_with_gains(src, gains, out).copy()
            for ch in range(4):
                want = refs[ch].process(src[ch])
                self.assertLess(float(np.max(np.abs(res[:, ch] - want))), 2e-7, (n, ch))

    def test_impulse_lands_at_delay_ms_and_trim_and_polarity_are_exact(self):
        sc = _scene("vbap")
        spk = _speakers(sc.params, trims=((0, 0, 1), (0, 0, 1), (3.37, -6.0, -1), (0, 0, 1)))
        r = LiveSpeakerRenderer(spk, SR, sc.params, max_block=512, max_sources=1, fold=False)
        src = np.zeros((1, 512), np.float32)
        src[0, 10] = 1.0
        g = np.zeros((4, 1), np.float32)
        g[2, 0] = 1.0
        out = np.zeros((512, 4), np.float32)
        y = r.process_with_gains(src, g, out)[:, 2].astype(np.float64)
        centroid = float(np.sum(np.arange(512) * y) / np.sum(y))
        self.assertAlmostEqual(centroid, 10 + 3.37 * SR / 1000.0, delta=0.05)
        self.assertAlmostEqual(float(np.sum(y)), -(10.0 ** (-6.0 / 20.0)), places=5)


# --------------------------------------------------------------------------- #
class SmoothingRuleTests(unittest.TestCase):
    def _renderer(self):
        sc = _scene("vbap")
        spk = _speakers(sc.params, trims=((0, 0, 1),) * 4)
        return LiveSpeakerRenderer(spk, SR, sc.params, max_block=64, max_sources=3, fold=False)

    def test_first_block_has_no_ramp_then_ramps_to_the_new_gain(self):
        r = self._renderer()
        out = np.zeros((64, 4), np.float32)
        x = np.ones((1, 64), np.float32)
        ga = np.array([[0.2], [0.0], [0.0], [0.0]], np.float32)
        gb = np.array([[0.8], [0.0], [0.0], [0.0]], np.float32)
        y = r.process_with_gains(x, ga, out)[:, 0].copy()
        self.assertTrue(np.allclose(y, 0.2, atol=1e-6))
        y = r.process_with_gains(x, gb, out)[:, 0].copy()
        want = 0.2 + (0.8 - 0.2) * np.linspace(0.0, 1.0, 64)
        self.assertLess(float(np.max(np.abs(y - want))), 1e-6)

    def test_silent_source_keeps_its_gains(self):
        r = self._renderer()
        out = np.zeros((64, 4), np.float32)
        x = np.ones((1, 64), np.float32)
        z = np.zeros((1, 64), np.float32)
        ga = np.array([[0.2], [0.0], [0.0], [0.0]], np.float32)
        gb = np.array([[0.8], [0.0], [0.0], [0.0]], np.float32)
        r.process_with_gains(x, ga, out)
        y = r.process_with_gains(z, gb, out)[:, 0]
        self.assertEqual(float(np.max(np.abs(y))), 0.0)           # silent: nothing, gains unchanged
        y = r.process_with_gains(x, gb, out)[:, 0].copy()         # ramps from 0.2, not from 0.8
        want = 0.2 + 0.6 * np.linspace(0.0, 1.0, 64)
        self.assertLess(float(np.max(np.abs(y - want))), 1e-6)

    def test_reset_source_starts_without_a_ramp(self):
        r = self._renderer()
        out = np.zeros((64, 4), np.float32)
        x = np.ones((1, 64), np.float32)
        ga = np.array([[0.2], [0.0], [0.0], [0.0]], np.float32)
        gb = np.array([[0.8], [0.0], [0.0], [0.0]], np.float32)
        r.process_with_gains(x, ga, out)
        r.reset_source(0)
        y = r.process_with_gains(x, gb, out)[:, 0]
        self.assertTrue(np.allclose(y, 0.8, atol=1e-6))

    def test_no_sources_is_silence_and_inputs_are_checked(self):
        r = self._renderer()
        out = np.ones((64, 4), np.float32)
        y = r.process(np.zeros((0, 64), np.float32), np.zeros((0, 3)), out)
        self.assertEqual(y.shape, (64, 4))
        self.assertEqual(float(np.max(np.abs(y))), 0.0)
        with self.assertRaises(ValueError):
            r.process_with_gains(np.zeros((1, 65), np.float32), np.zeros((4, 1), np.float32), out)
        with self.assertRaises(ValueError):
            r.process_with_gains(np.zeros((4, 64), np.float32), np.zeros((4, 4), np.float32), out)
        with self.assertRaises(ValueError):
            LiveSpeakerRenderer(_speakers(_scene("vbap").params)[:3], SR)


# --------------------------------------------------------------------------- #
class NoAllocationTests(unittest.TestCase):
    def test_no_allocation_after_init_over_1000_blocks(self):
        sc = _scene("vbap")
        spk = _speakers(sc.params)
        n, k = 256, 100
        r = LiveSpeakerRenderer(spk, SR, sc.params, max_block=1024, max_sources=128, xover_hz=XOVER)
        rng = np.random.default_rng(1)
        x = (rng.standard_normal((k, n)) * 0.1).astype(np.float32)
        pos = rng.uniform(-3.0, 3.0, (k, 3))
        g = r.engine.compute_gain_matrix(pos)
        out = np.zeros((1024, 4), np.float32)
        r.prepare([n])
        for _ in range(20):                                       # warm-up
            r.process_with_gains(x, g, out)
        bufs = {name: id(v) for name, v in vars(r).items() if isinstance(v, np.ndarray)}
        tracemalloc.start()
        try:
            base, _ = tracemalloc.get_traced_memory()
            tracemalloc.reset_peak()
            for _ in range(1000):
                r.process_with_gains(x, g, out)
            cur, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertLess(cur - base, 1024, "memory grew by %d bytes" % (cur - base))
        # one block of the input alone is 100 KB; a stray temporary would show here
        self.assertLess(peak - base, 8192, "transient allocation of %d bytes" % (peak - base))
        self.assertEqual(bufs, {name: id(v) for name, v in vars(r).items() if isinstance(v, np.ndarray)})

    def test_odd_block_sizes_after_prepare_do_not_allocate_matrices(self):
        sc = _scene("vbap")
        spk = _speakers(sc.params)
        r = LiveSpeakerRenderer(spk, SR, sc.params, max_block=1024, max_sources=8, xover_hz=XOVER)
        sizes = (1024, 700, 64, 1)
        r.prepare(sizes)
        rng = np.random.default_rng(2)
        out = np.zeros((1024, 4), np.float32)
        g = np.full((4, 3), 0.3, np.float32)
        for n in sizes:                                           # warm each length once
            r.process_with_gains((rng.standard_normal((3, n)) * 0.1).astype(np.float32), g, out)
        inputs = [np.full((3, n), 0.1, np.float32) for n in sizes]
        tracemalloc.start()
        try:
            base, _ = tracemalloc.get_traced_memory()
            tracemalloc.reset_peak()
            for _ in range(50):
                for x in inputs:
                    r.process_with_gains(x, g, out)
            cur, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertLess(cur - base, 2048)
        self.assertLess(peak - base, 8192)


# --------------------------------------------------------------------------- #
class BenchmarkTests(unittest.TestCase):
    BLOCK = 256
    SOURCES = 100
    LIMIT = 0.25

    def _calibration_s(self):
        a = np.random.rand(256, 256).astype(np.float32)
        t0 = time.perf_counter()
        for _ in range(200):
            a @ a
        return time.perf_counter() - t0

    def test_renderer_under_25_percent_of_block_time(self):
        cal = self._calibration_s()
        if cal > 0.8:                                             # ~0.01 s on a normal PC
            self.skipTest("machine too slow for a meaningful benchmark (calibration %.2f s)" % cal)
        sc = _scene("vbap")
        spk = _speakers(sc.params)
        n, k = self.BLOCK, self.SOURCES
        r = LiveSpeakerRenderer(spk, SR, sc.params, max_block=1024, max_sources=128, xover_hz=XOVER)
        rng = np.random.default_rng(4)
        x = (rng.standard_normal((k, n)) * 0.1).astype(np.float32)
        pos = rng.uniform(-3.0, 3.0, (k, 3))
        spread = r.spread_degs_for(np.zeros(k))                  # every track at the default spread
        g = r.compute_gains(pos, spread)
        out = np.zeros((1024, 4), np.float32)
        for _ in range(50):
            r.process_with_gains(x, g, out)
        core, full = [], []
        for _ in range(300):
            t0 = time.perf_counter()
            r.process_with_gains(x, g, out)
            core.append(time.perf_counter() - t0)
        for _ in range(100):
            t0 = time.perf_counter()
            r.process(x, pos, out, spread_degs=spread)
            full.append(time.perf_counter() - t0)
        wide = r.spread_degs_for(np.where(np.arange(k) < 5, 0.8, 0.0))     # 5 of 100 tracks wide
        mixed = []
        for _ in range(30):
            t0 = time.perf_counter()
            r.process(x, pos, out, spread_degs=wide)
            mixed.append(time.perf_counter() - t0)
        block_s = n / float(SR)
        core_frac = float(np.median(core)) / block_s
        full_frac = float(np.median(full)) / block_s
        print("\n  renderer core %.1f %% of block time, with the batched panner %.1f %%, "
              "with 5 wide-spread tracks %.1f %% (block %d, %d sources)"
              % (100 * core_frac, 100 * full_frac, 100 * float(np.median(mixed)) / block_s, n, k))
        self.assertLess(core_frac, self.LIMIT)
        self.assertLess(full_frac, self.LIMIT)


# --------------------------------------------------------------------------- #
class MutationTests(unittest.TestCase):
    """Each removed stage must make the parity check fail; the unbroken one passes."""

    def _error(self, mutate):
        sc = _scene("vbap")
        spk = _speakers(sc.params)
        tr = _tracks()
        off = offline(tr, sc, spk, 256)
        return _err(off, live_render(tr, sc, spk, 256, mutate=mutate))

    def test_unbroken_passes(self):
        self.assertLess(self._error(None), PARITY_TOL)

    def test_no_delay_fails(self):
        def mut(r):
            r._steps = [[(1.0, hl)] for hl in r._hl]
        self.assertGreater(self._error(mut), 1e-3)

    def test_no_trim_fails(self):
        def mut(r):
            r._trims = [1.0] * 4
        self.assertGreater(self._error(mut), 1e-3)

    def test_no_fold_fails(self):
        def mut(r):
            r._fold_active = False
        self.assertGreater(self._error(mut), 1e-3)

    def test_wrong_fold_level_fails(self):
        def mut(r):
            r._fold.gain *= 10.0 ** (-3.0 / 20.0)               # -6 dB instead of -3 dB
        self.assertGreater(self._error(mut), PARITY_TOL)

    def test_no_smoothing_fails(self):
        def mut(r):
            r._smooth = False
        self.assertGreater(self._error(mut), PARITY_TOL)


if __name__ == "__main__":
    unittest.main()
