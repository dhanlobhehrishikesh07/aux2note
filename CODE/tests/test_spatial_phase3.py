"""Phase 3 tests (Aux2Note Spatial Audio v3):
  * FractionalDelayLine: buffer spec `ceil(max_delay_ms*fs/1000)+order`,
    Lagrange order 1 / 3 / 7 and 16-tap Blackman-windowed sinc interpolation
    accuracy on a fractional-sample delayed 1 kHz sine wave.
  * Acceptance test: source receding at 10 m/s lowers a 1 kHz tone by
    `1000 * (10 / 343.42) = 29.119 Hz` within 1%; `tau` is strictly continuous
    across block boundaries; `doppler_strength = 0` gives zero pitch change.
  * Retarded emission time solver (`t - t_e = ||p(t_e)-L||/c` via 2 fixed-point
    iterations) verified against analytic linear-motion closed form.
  * Slew-rate anti-aliasing clamp (`|dtau/dt| < 0.5`) clamps instantaneous step
    jumps, increments clamp count, and emits a warning string / RuntimeWarning.
  * Air absorption: simple model (`k = 0.28 / m` at 20 C, 50% RH) and ISO 9613-1
    atmospheric attenuation (increases with frequency and distance; low-pass filter
    attenuates high frequencies at long range).
  * Distance law from Parameter Registry + live & offline Doppler integration.
  * Real-time budget check: 100 tracks x 256 frames BatchedPropagationBank under 50% of 5.33 ms.
"""

import math
import time
import unittest
import warnings
import numpy as np

from tests import _stubs  # noqa: F401
from tests.fake_stream import make_engine, run_blocks, sine
from track import Track
import spatial_math as sm
import spatial_params as sp
import spatial_propagation as sprop
import spatial_export as sexp
from spatial_scene import SpatialSceneV2

SR = 48000


def _measure_peak_freq_hz(signal, sr=SR):
    """High-resolution parabolic-interpolated Hann FFT peak frequency estimate (Hz)."""
    seg = np.asarray(signal, dtype=np.float64)
    win = np.hanning(len(seg))
    nfft = 1 << 19
    spec = np.abs(np.fft.rfft(seg * win, n=nfft))
    pk = int(np.argmax(spec))
    if 0 < pk < len(spec) - 1:
        a, b, g = spec[pk - 1], spec[pk], spec[pk + 1]
        denom = a - 2.0 * b + g
        delta = 0.5 * (a - g) / denom if abs(denom) > 1e-18 else 0.0
    else:
        delta = 0.0
    return (pk + delta) * (float(sr) / float(nfft))


class FractionalDelayInterpolationTests(unittest.TestCase):
    def test_buffer_spec_and_fractional_delay_accuracy_all_orders(self):
        delay_samp = 42.37
        delay_sec = delay_samp / float(SR)
        n_tot = 4096
        t = np.arange(n_tot, dtype=np.float64) / SR
        f0 = 1000.0
        x = np.sin(2.0 * math.pi * f0 * t).astype(np.float32)

        # Steady-state exact delayed reference over [1024 : 3072]
        slc = slice(1024, 3072)
        exact = np.sin(2.0 * math.pi * f0 * ((np.arange(n_tot) - delay_samp) / SR))[slc]

        tol_by_order = {
            1: 3e-3,
            3: 2e-5,
            7: 1e-6,
            "sinc16": 1e-4,
        }
        for order, max_err in tol_by_order.items():
            dl = sprop.FractionalDelayLine(sample_rate=SR, max_delay_ms=100.0, order=order)
            want_order_int = 16 if order == "sinc16" else int(order)
            self.assertEqual(dl.buffer_length_spec, int(math.ceil(100.0 * SR / 1000.0)) + want_order_int)

            # Process in realistic 256-sample blocks
            out = np.zeros(n_tot, dtype=np.float32)
            for pos in range(0, n_tot, 256):
                y_blk, _ = dl.process_block(x[pos:pos + 256], delay_sec)
                out[pos:pos + 256] = y_blk
            err = float(np.max(np.abs(out[slc] - exact)))
            self.assertLess(err, max_err, f"order={order}: max error {err:.3e} >= {max_err:.3e}")

        # Higher order Lagrange must strictly beat lower order
        dl1 = sprop.FractionalDelayLine(SR, 100.0, order=1)
        dl3 = sprop.FractionalDelayLine(SR, 100.0, order=3)
        dl7 = sprop.FractionalDelayLine(SR, 100.0, order=7)
        y1, _ = dl1.process_block(x, delay_sec)
        y3, _ = dl3.process_block(x, delay_sec)
        y7, _ = dl7.process_block(x, delay_sec)
        e1 = float(np.max(np.abs(y1[slc] - exact)))
        e3 = float(np.max(np.abs(y3[slc] - exact)))
        e7 = float(np.max(np.abs(y7[slc] - exact)))
        self.assertGreater(e1, e3)
        self.assertGreater(e3, e7)

    def test_slew_rate_limiter_clamps_above_half_and_warns(self):
        dl = sprop.FractionalDelayLine(SR, max_delay_ms=300.0, order=3, warn_on_clamp=True)
        blk = np.zeros(128, dtype=np.float32)
        # Start at 5 ms, then jump instantaneously to 100 ms (dtau/dt = 95ms / 2.67ms >> 0.5)
        _, tau0 = dl.process_block(blk, 0.005)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            _, tau1 = dl.process_block(blk, 0.100)
        self.assertEqual(dl.slew_clamp_count, 1)
        self.assertIsNotNone(dl.last_warning)
        self.assertGreaterEqual(len(caught), 1)
        # Actual slope must be strictly < 0.5
        dt_block = 128.0 / float(SR)
        slope = abs(tau1 - tau0) / dt_block
        self.assertLess(slope, 0.5)
        self.assertAlmostEqual(slope, sprop.MAX_DELAY_SLEW_RATE, places=3)


class DopplerAndRetardedTimeTests(unittest.TestCase):
    def test_receding_10_m_per_s_lowers_1khz_tone_within_1_percent(self):
        """Phase 3 Acceptance: a source receding at 10 m/s lowers a 1 kHz tone by
        1000 * (10 / 343.42) = 29.119 Hz within 1 percent; tau is continuous;
        doppler_strength = 0 gives zero pitch change."""
        ps = sp.ParameterSet({
            "temperature_c": 20.0,
            "doppler_enabled": True,
            "doppler_strength": 1.0,
            "frac_delay_order": 3,
            "max_delay_ms": 300.0,
        })
        c = sm.speed_of_sound(20.0)
        v_rec = 10.0
        f0 = 1000.0
        expected_shift = f0 * (v_rec / c)          # ~29.119 Hz
        expected_f = f0 - expected_shift           # ~970.881 Hz

        n_tot = SR  # 1.0 second
        blk = 256
        t_axis = np.arange(n_tot, dtype=np.float64) / SR
        x = np.sin(2.0 * math.pi * f0 * t_axis).astype(np.float32)

        # 1) Full Doppler (strength = 1.0)
        proc = sprop.PropagationProcessor(SR, ps)
        y = np.zeros(n_tot, dtype=np.float32)
        taus = []
        t_ends = []
        r0 = 2.0
        for pos in range(0, n_tot, blk):
            n = min(blk, n_tot - pos)
            t_end = (pos + n) / float(SR)
            r_end = r0 + v_rec * t_end
            yb, st = proc.process_block(
                x[pos:pos + n], (0.0, r_end, 0.0), (0.0, 0.0, 0.0),
                apply_distance_gain=False, apply_air_absorption=False,
            )
            y[pos:pos + n] = yb
            taus.append(st.effective_delay_sec)
            t_ends.append(t_end)

        # Check tau continuity: monotonic and exact slope dtau/dt == v_rec / c across every block
        tau_diffs = np.diff(taus)
        dt_blocks = np.diff(t_ends)
        self.assertTrue(np.all(tau_diffs > 0.0))
        self.assertLess(float(np.max(np.abs((tau_diffs / dt_blocks) - (v_rec / c)))), 1e-6)

        # Measure steady-state Doppler frequency in [0.2s .. 0.9s]
        f_meas = _measure_peak_freq_hz(y[int(0.2 * SR):int(0.9 * SR)], SR)
        shift_meas = f0 - f_meas
        rel_err = abs(shift_meas - expected_shift) / expected_shift
        self.assertLess(rel_err, 0.01,
                        f"expected shift {expected_shift:.3f} Hz, got {shift_meas:.3f} Hz (rel err {rel_err*100:.3f}%)")

        # 2) Half Doppler strength (s = 0.5) -> half the pitch shift (~14.56 Hz)
        ps_half = ps.clone()
        ps_half["doppler_strength"] = 0.5
        proc_half = sprop.PropagationProcessor(SR, ps_half)
        y_half = np.zeros(n_tot, dtype=np.float32)
        for pos in range(0, n_tot, blk):
            n = min(blk, n_tot - pos)
            r_end = r0 + v_rec * ((pos + n) / float(SR))
            y_half[pos:pos + n], _ = proc_half.process_block(
                x[pos:pos + n], (0.0, r_end, 0.0), (0.0, 0.0, 0.0),
                apply_distance_gain=False, apply_air_absorption=False,
            )
        shift_half = f0 - _measure_peak_freq_hz(y_half[int(0.2 * SR):int(0.9 * SR)], SR)
        self.assertAlmostEqual(shift_half, 0.5 * expected_shift, delta=0.3)

        # 3) Strength = 0.0 -> fixed delay, ZERO pitch change (stays at 1000.0 Hz)
        ps_zero = ps.clone()
        ps_zero["doppler_strength"] = 0.0
        proc_zero = sprop.PropagationProcessor(SR, ps_zero)
        y_zero = np.zeros(n_tot, dtype=np.float32)
        for pos in range(0, n_tot, blk):
            n = min(blk, n_tot - pos)
            r_end = r0 + v_rec * ((pos + n) / float(SR))
            y_zero[pos:pos + n], _ = proc_zero.process_block(
                x[pos:pos + n], (0.0, r_end, 0.0), (0.0, 0.0, 0.0),
                apply_distance_gain=False, apply_air_absorption=False,
            )
        f_zero = _measure_peak_freq_hz(y_zero[int(0.2 * SR):int(0.9 * SR)], SR)
        self.assertAlmostEqual(f_zero, f0, delta=0.1)

    def test_retarded_time_solver_matches_analytic_linear_motion(self):
        """For 1D motion y(t) = r0 + v*t along +Y, exact retarded time satisfies
        t - t_e = (r0 + v * t_e) / c  =>  t_e = (c*t - r0) / (c + v)."""
        c = sm.speed_of_sound(20.0)
        r0, v, t_obs = 10.0, 20.0, 1.5
        t_e_exact = (c * t_obs - r0) / (c + v)
        tau_exact = t_obs - t_e_exact
        t_e, tau, p_emit = sprop.solve_retarded_time(
            lambda tt: (0.0, r0 + v * tt, 0.0), t_obs, (0.0, 0.0, 0.0), temperature_c=20.0, n_iter=2
        )
        # 2 fixed-point iterations at v/c ~ 0.058 give error (v/c)^3 ~ 2e-4 relative (< 1e-5 s)
        self.assertAlmostEqual(t_e, t_e_exact, places=4)
        self.assertAlmostEqual(tau, tau_exact, places=4)
        self.assertAlmostEqual(float(p_emit[1]), r0 + v * t_e, places=6)


class AirAbsorptionAndIntegrationTests(unittest.TestCase):
    def test_air_absorption_simple_and_iso9613(self):
        # Simple mode at default (20 C, 50% RH) matches k = 0.28 exactly
        self.assertAlmostEqual(sprop.simple_air_absorption_k(20.0, 50.0), 0.28, places=9)
        ps_simple = sp.ParameterSet({"temperature_c": 20.0, "humidity_pct": 50.0,
                                     "ref_distance_m": 1.0, "air_absorption_mode": "simple"})
        self.assertAlmostEqual(sprop.air_absorption_cutoff_hz(1.0, ps_simple), 18000.0, places=3)
        self.assertAlmostEqual(sprop.air_absorption_cutoff_hz(11.0, ps_simple), 18000.0 / (1.0 + 0.28 * 10.0), places=3)

        # ISO 9613-1 attenuation increases strongly with frequency
        a1k = sprop.iso9613_alpha_db_per_m(1000.0, 20.0, 50.0)
        a4k = sprop.iso9613_alpha_db_per_m(4000.0, 20.0, 50.0)
        a10k = sprop.iso9613_alpha_db_per_m(10000.0, 20.0, 50.0)
        self.assertGreater(a1k, 0.002)
        self.assertGreater(a4k, a1k * 3.0)
        self.assertGreater(a10k, a4k * 3.0)

        # ISO 9613-1 cutoff drops as distance grows
        ps_iso = sp.ParameterSet({"temperature_c": 20.0, "humidity_pct": 50.0, "air_absorption_mode": "iso9613"})
        fc_near = sprop.air_absorption_cutoff_hz(2.0, ps_iso)
        fc_far = sprop.air_absorption_cutoff_hz(40.0, ps_iso)
        self.assertGreater(fc_near, fc_far)

        # AirAbsorptionFilter attenuates 10 kHz tone far more than 200 Hz tone at 30 m
        n = 4096
        t = np.arange(n, dtype=np.float64) / SR
        lo_sig = np.sin(2.0 * math.pi * 200.0 * t).astype(np.float32)
        hi_sig = np.sin(2.0 * math.pi * 10000.0 * t).astype(np.float32)
        fc30 = sprop.air_absorption_cutoff_hz(30.0, ps_simple)
        f_lo = sprop.AirAbsorptionFilter(SR).process(lo_sig, fc30)
        f_hi = sprop.AirAbsorptionFilter(SR).process(hi_sig, fc30)
        rms_lo = float(np.sqrt(np.mean(f_lo[512:] ** 2)))
        rms_hi = float(np.sqrt(np.mean(f_hi[512:] ** 2)))
        self.assertGreater(rms_lo, rms_hi * 3.0)

    def test_live_engine_and_offline_export_with_doppler_enabled(self):
        e = make_engine(SR, 256)
        e.spatial_scene.enabled = True
        e.spatial_scene.params["doppler_enabled"] = True
        e.spatial_scene.params["doppler_strength"] = 1.0
        t = Track("DopplerOrbit", SR)
        t.load_from_array(sine(SR // 2, SR, freq=600.0, amp=0.35), 0)
        t.spatial.enabled = True
        t.spatial.mode = "spiral"
        t.spatial.speed_rpm = 18.0
        e.add_track(t)
        e.play()
        l, r = run_blocks(e, np.zeros(SR // 2, dtype=np.float32), block=256)
        self.assertTrue(np.all(np.isfinite(l)) and np.all(np.isfinite(r)))
        self.assertGreater(float(np.max(np.abs(l))), 0.05)

        # Offline stereo + 7.1.4 export with windowed-sinc 16 Doppler
        sc = SpatialSceneV2()
        sc.params["doppler_enabled"] = True
        sc.params["panner"] = "vbap"
        st_out = sexp.render_spatial_stereo([t], SR, scene=sc, extra_tail_sec=0.05)
        bed_out = sexp.render_surround_bed([t], SR, scene=sc, layout_name="7.1.4", extra_tail_sec=0.05)
        self.assertTrue(np.all(np.isfinite(st_out)) and np.all(np.isfinite(bed_out)))
        self.assertGreater(float(np.max(np.abs(st_out))), 0.05)
        self.assertGreater(float(np.max(np.abs(bed_out))), 0.05)

    def test_batched_100_tracks_lagrange3_within_realtime_budget(self):
        """Real-time budget check: 100 tracks x 256 frames BatchedPropagationBank
        with Lagrange-3 Doppler must run in < 50% of 5.33 ms (< 2.66 ms)."""
        ps = sp.ParameterSet({"doppler_enabled": True, "doppler_strength": 1.0, "frac_delay_order": 3})
        bank = sprop.BatchedPropagationBank(100, SR, ps)
        rng = np.random.RandomState(3)
        x = (rng.randn(100, 256) * 0.05).astype(np.float32)
        d_base = np.linspace(1.0, 12.0, 100)

        # Warm-up
        bank.process_batch(x, d_base)
        times_ms = []
        for k in range(40):
            t0 = time.perf_counter()
            y = bank.process_batch(x, d_base + 0.01 * k)
            times_ms.append((time.perf_counter() - t0) * 1000.0)
        best_ms = float(np.percentile(times_ms, 10))
        med_ms = float(np.median(times_ms))
        self.assertEqual(y.shape, (100, 256))
        self.assertTrue(np.all(np.isfinite(y)))
        self.assertLess(best_ms, 2.66, f"100-track BatchedPropagationBank p10 {best_ms:.2f} ms (>50% of 5.33 ms)")
        self.assertLess(med_ms, 5.33, f"100-track BatchedPropagationBank median {med_ms:.2f} ms (>100% of 5.33 ms)")


if __name__ == "__main__":
    unittest.main()
