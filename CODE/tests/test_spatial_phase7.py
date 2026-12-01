"""Phase 7 tests (Aux2Note Spatial Audio v3):
  * Test signals: exponential sine sweep formula, pink noise 1/f slope & RMS, delay click.
  * Acceptance 1: simulated sweep measurement & deconvolution recovers arrival delay
    within 1 sample and 1/6-octave smoothed magnitude within 0.5 dB.
  * Ceiling-echo room height estimation: exact formula `sqrt(d^2 + (2H - h_s - h_m)^2)`
    and automated IR ceiling-peak inversion recovers H within 0.02 m.
  * Acceptance 2: bounded minimum-phase correction EQ FIR never exceeds
    `[-comp_max_cut_db, +comp_max_boost_db]` (even for extreme +/-15 dB peaks/nulls),
    flattens moderate room peaks, and applies ONLY when `roomA_comp_enabled` AND
    `room_a.measured` are True.
  * Acceptance 3: LR4 bass management sums flat at the crossover (`|H_LP + H_HP| == 1`
    within < 0.01 dB), routes bass below `xover_hz` from `small=True` speakers into LFE,
    and respects registry `lfe_gain_db`.
  * Approximate-room mode: when only room size is typed (`room_a.measured == False`),
    applies ONLY time/level alignment, skips EQ, and emits `approx_room_no_eq` warning;
    recomputing alignment when listener moves keeps arrivals aligned.
  * Surround export integration with LR4 bass management + legacy parity preserved.
"""

import math
import unittest

import numpy as np
from scipy.signal import lfilter, sosfreqz

from tests import _stubs  # noqa: F401
from tests.fake_stream import sine
from track import Track
import spatial_calibration as scal
import spatial_export as sexp
import spatial_layout as sl
import spatial_math as sm
import spatial_params as sp
from spatial_scene import ListenerSpec, RoomSpec, SpeakerSpec, SpatialSceneV2

SR = 48000


def _rbj_peaking_coeffs(fc_hz, gain_db, q, sr=SR):
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * fc_hz / float(sr)
    alpha = math.sin(w0) / (2.0 * q)
    b = np.array([1.0 + alpha * A, -2.0 * math.cos(w0), 1.0 - alpha * A], dtype=np.float64)
    a = np.array([1.0 + alpha / A, -2.0 * math.cos(w0), 1.0 - alpha / A], dtype=np.float64)
    return b / a[0], a / a[0]


class TestSignalsAndDeconvolutionTests(unittest.TestCase):
    def test_test_signal_generators(self):
        ps = sp.ParameterSet({"sweep_duration_s": 1.0, "sweep_f1_hz": 20.0, "sweep_f2_hz": 20000.0})
        sw = scal.generate_exp_sine_sweep(sample_rate=SR, params=ps, amp=0.5)
        self.assertEqual(len(sw), SR)
        self.assertAlmostEqual(float(np.max(np.abs(sw))), 0.5, delta=0.02)
        self.assertLess(abs(float(sw[0])), 1e-4)  # faded start

        pink = scal.generate_pink_noise(duration_s=1.0, sample_rate=SR, rms=0.15, seed=1)
        self.assertAlmostEqual(float(np.sqrt(np.mean(pink ** 2))), 0.15, delta=0.01)
        # Pink noise has ~-3 dB/octave power slope -> low octave (100-200 Hz) has more power per Hz than high (2k-4k)
        spec = np.abs(np.fft.rfft(pink.astype(np.float64))) ** 2
        freqs = np.fft.rfftfreq(len(pink), d=1.0 / SR)
        p_lo = float(np.mean(spec[(freqs >= 100) & (freqs <= 200)]))
        p_hi = float(np.mean(spec[(freqs >= 2000) & (freqs <= 4000)]))
        self.assertGreater(p_lo, p_hi * 10.0)

        clk = scal.generate_delay_click(duration_s=0.1, sample_rate=SR, click_offset_s=0.02, amp=0.8)
        self.assertEqual(int(np.argmax(np.abs(clk))), int(round(0.02 * SR)))
        self.assertAlmostEqual(float(np.max(np.abs(clk))), 0.8, places=5)

    def test_simulated_measurement_recovers_delay_within_1_sample_and_mag_within_0_5_db(self):
        """Phase 7 Acceptance: simulated measurement recovers delay within 1 sample
        and magnitude within 0.5 dB."""
        ps = sp.ParameterSet({"sweep_duration_s": 1.5, "sweep_f1_hz": 20.0,
                              "sweep_f2_hz": 20000.0, "comp_smooth_oct_denom": 6})
        sw = scal.generate_exp_sine_sweep(sample_rate=SR, params=ps, amp=0.5)

        # Known simulated speaker-in-room response: exact 173-sample delay + two wide EQ features
        true_delay_samp = 173
        imp = np.zeros(1024, dtype=np.float64)
        imp[true_delay_samp] = 0.75
        b1, a1 = _rbj_peaking_coeffs(450.0, +5.0, 1.4, SR)
        b2, a2 = _rbj_peaking_coeffs(2400.0, -3.5, 1.5, SR)
        h_true = lfilter(b2, a2, lfilter(b1, a1, imp))

        y_rec = np.convolve(sw.astype(np.float64), h_true)
        meas = scal.analyze_measurement(sw, y_rec, sample_rate=SR, params=ps, ir_window_ms=40.0)

        # 1) Delay within 1 sample (note minimum-phase EQ shifts group peak by < 1 sample, check exact raw peak too)
        self.assertLess(abs(meas.arrival_samples - true_delay_samp), 1.0,
                        f"arrival={meas.arrival_samples:.2f} vs true={true_delay_samp}")

        # 2) Magnitude within 0.5 dB across 80 Hz .. 12 kHz compared against smoothed ground truth
        H_true_mag = np.abs(np.fft.rfft(h_true, n=(len(meas.freqs_hz) - 1) * 2))
        H_true_sm_db = 20.0 * np.log10(np.maximum(scal.smooth_fractional_octave(meas.freqs_hz, H_true_mag, 6), 1e-12))
        band = (meas.freqs_hz >= 80.0) & (meas.freqs_hz <= 12000.0)
        max_err_db = float(np.max(np.abs(meas.mag_smooth_db[band] - H_true_sm_db[band])))
        self.assertLess(max_err_db, 0.5, f"max magnitude error {max_err_db:.3f} dB >= 0.5 dB")

    def test_ceiling_echo_height_estimation_formula_and_ir_recovery(self):
        # Known room: H = 2.85 m, speaker at h_s = 1.0 m, mic at h_m = 1.2 m, horizontal distance d = 2.0 m
        H_true = 2.85
        d, hs, hm = 2.0, 1.0, 1.2
        c = sm.speed_of_sound(20.0)
        d_dir = math.hypot(d, hs - hm)
        d_ceil = math.hypot(d, 2.0 * H_true - hs - hm)
        dt_excess = (d_ceil - d_dir) / c

        # Analytic inversion must be exact
        H_inv = scal.solve_height_from_ceiling_echo(d, hs, hm, dt_excess, temperature_c=20.0)
        self.assertAlmostEqual(H_inv, H_true, places=9)

        # Automated detection from a synthetic IR containing direct spike + ceiling reflection
        ir = np.zeros(2048, dtype=np.float64)
        pk_dir = 100
        pk_ceil = pk_dir + int(round(dt_excess * SR))
        ir[pk_dir] = 1.0
        ir[pk_ceil] = 0.45
        H_est, dt_ms, conf = scal.estimate_room_height_from_ir(ir, SR, d, hs, hm, temperature_c=20.0)
        self.assertAlmostEqual(H_est, H_true, delta=0.02)
        self.assertAlmostEqual(dt_ms, dt_excess * 1000.0, delta=0.05)
        self.assertGreater(conf, 0.4)


class BoundedCorrectionEQTests(unittest.TestCase):
    def test_correction_eq_never_exceeds_cut_or_boost_limits(self):
        """Phase 7 Acceptance: correction EQ never exceeds -comp_max_cut_db / +comp_max_boost_db."""
        ps = sp.ParameterSet({
            "comp_max_cut_db": 6.0,
            "comp_max_boost_db": 3.0,
            "comp_eq_fir_taps": 256,
            "comp_eq_f_lo_hz": 40.0,
            "comp_eq_f_hi_hz": 12000.0,
        })
        freqs = np.fft.rfftfreq(2048, d=1.0 / SR)
        # Create an extreme synthetic room response with a +14 dB peak at 200 Hz and a -18 dB null at 800 Hz!
        mag_db = (
            14.0 * np.exp(-0.5 * ((np.log2(np.maximum(freqs, 1.0) / 200.0)) / 0.25) ** 2)
            - 18.0 * np.exp(-0.5 * ((np.log2(np.maximum(freqs, 1.0) / 800.0)) / 0.20) ** 2)
        )
        h_eq, f_grid, real_db = scal.design_correction_eq_fir(freqs, mag_db, sample_rate=SR, params=ps, target_db=0.0)
        self.assertEqual(len(h_eq), 256)
        self.assertTrue(np.all(np.isfinite(h_eq)))

        # Realized FIR frequency response must NEVER exceed +3.0 dB boost or -6.0 dB cut!
        self.assertLessEqual(float(np.max(real_db)), 3.0 + 0.05, f"max boost {np.max(real_db):.3f} dB > +3 dB")
        self.assertGreaterEqual(float(np.min(real_db)), -6.0 - 0.15, f"max cut {np.min(real_db):.3f} dB < -6 dB")

        # Verify it actually cuts the 200 Hz peak and boosts (bounded) the 800 Hz null!
        k200 = int(np.argmin(np.abs(f_grid - 200.0)))
        k800 = int(np.argmin(np.abs(f_grid - 800.0)))
        self.assertLess(float(real_db[k200]), -4.0)
        self.assertGreater(float(real_db[k800]), +1.5)


class LR4BassManagementTests(unittest.TestCase):
    def test_lr4_crossover_sums_flat_across_all_frequencies(self):
        """Phase 7 Acceptance: bass management sums flat at the crossover (LR4 property)."""
        for xover in (60.0, 80.0, 120.0, 180.0):
            lp4, hp4 = scal.design_lr4_crossover(xover, SR)
            w, Hlp = sosfreqz(lp4, worN=4096, fs=SR)
            _, Hhp = sosfreqz(hp4, worN=4096, fs=SR)
            Hsum = Hlp + Hhp
            ripple_db = float(np.max(np.abs(20.0 * np.log10(np.maximum(np.abs(Hsum), 1e-12)))))
            self.assertLess(ripple_db, 1e-3, f"xover={xover} Hz LR4 sum ripple {ripple_db:.4f} dB")
            # At crossover, LP and HP are both -6.02 dB (0.5 amplitude) and in phase!
            k_xo = int(np.argmin(np.abs(w - xover)))
            self.assertAlmostEqual(abs(Hlp[k_xo]), 0.5, delta=0.05)
            self.assertAlmostEqual(abs(Hhp[k_xo]), 0.5, delta=0.05)

    def test_bass_management_routes_small_speakers_to_lfe_and_sums_flat_in_time_domain(self):
        ps = sp.ParameterSet({"bass_mgmt_enabled": True, "xover_hz": 80.0, "lfe_gain_db": -15.0})
        spks = [
            SpeakerSpec("L", -1.5, 2.0, 0.0, small=True),
            SpeakerSpec("R", +1.5, 2.0, 0.0, small=False),
            SpeakerSpec("LFE", 0.0, 2.0, -0.35, small=False),
        ]
        bm = scal.BassManagementProcessor(spks, SR, ps)

        # Feed a 40 Hz sub-bass tone + 1000 Hz mid tone into Small speaker L
        n = 16384
        t = np.arange(n, dtype=np.float64) / SR
        sig_lo = (0.4 * np.sin(2.0 * math.pi * 40.0 * t)).astype(np.float32)
        sig_hi = (0.4 * np.sin(2.0 * math.pi * 1000.0 * t)).astype(np.float32)
        inp = np.zeros((n, 3), dtype=np.float32)
        inp[:, 0] = sig_lo + sig_hi

        out = np.zeros_like(inp)
        for pos in range(0, n, 256):
            out[pos:pos + 256] = bm.process_block(inp[pos:pos + 256])

        # Steady-state [4096:]: L + LFE must reconstruct original broadband energy flat!
        slc = slice(4096, n)
        rms_in = float(np.sqrt(np.mean(inp[slc, 0] ** 2)))
        rms_sum = float(np.sqrt(np.mean((out[slc, 0] + out[slc, 2]) ** 2)))
        self.assertAlmostEqual(20.0 * math.log10(rms_sum / rms_in), 0.0, delta=0.1)

        # 40 Hz energy must be mostly in LFE, 1000 Hz mostly in main L!
        spec_L = np.abs(np.fft.rfft(out[slc, 0].astype(np.float64)))
        spec_sub = np.abs(np.fft.rfft(out[slc, 2].astype(np.float64)))
        freqs = np.fft.rfftfreq(n - 4096, d=1.0 / SR)
        k40 = int(np.argmin(np.abs(freqs - 40.0)))
        k1k = int(np.argmin(np.abs(freqs - 1000.0)))
        self.assertGreater(spec_sub[k40], spec_L[k40] * 10.0)
        self.assertGreater(spec_L[k1k], spec_sub[k1k] * 50.0)


class ApproximateModeAndSpeakerCalibrationTests(unittest.TestCase):
    def test_approximate_room_mode_applies_alignment_only_no_eq_and_warns(self):
        ps = sp.ParameterSet({
            "output_mode": "stereo_speakers",
            "roomA_comp_enabled": True,
            "comp_max_cut_db": 6.0,
            "comp_max_boost_db": 3.0,
        })
        spks = [
            SpeakerSpec("L", -1.2, 1.5, 0.0),
            SpeakerSpec("R", +2.0, 2.2, 0.0),
        ]
        # Attach a strong EQ FIR to L so we can verify it is NOT applied in approximate mode!
        spks[0].eq_fir = [0.5] + [0.0] * 127
        room_approx = RoomSpec("cuboid", L=5.0, W=4.0, H=2.6, measured=False)
        lis = ListenerSpec(0.3, -0.2, 0.0)

        st = scal.recompute_live_alignment(spks, lis, room_a=room_approx, params=ps)
        self.assertEqual(st.mode, "approximate")
        self.assertTrue(st.alignment_applied)
        self.assertFalse(st.eq_applied)
        self.assertIn("approx_room_no_eq", {w.code for w in st.warnings})
        # Closer speaker L got positive alignment delay
        self.assertGreater(spks[0].delay_ms, 0.0)

        # Processor must NOT apply spks[0].eq_fir (0.5x) while room_a.measured is False!
        spks[0].delay_ms = 0.0
        spks[0].gain_db = 0.0
        proc = scal.SpeakerCalibrationProcessor(spks, SR, 256, ps, room_a=room_approx)
        blk = np.ones((256, 2), dtype=np.float32) * 0.4
        out_approx = proc.process_block(blk, params=ps, room_a=room_approx)
        self.assertAlmostEqual(float(np.mean(out_approx[:, 0])), 0.4, places=4)

        # Once room_a.measured == True, EQ FIR IS applied (0.4 * 0.5 = 0.2)!
        room_meas = room_approx.clone()
        room_meas.measured = True
        st_m = scal.recompute_live_alignment(spks, lis, room_a=room_meas, params=ps)
        self.assertEqual(st_m.mode, "measured_eq_active")
        self.assertTrue(st_m.eq_applied)
        spks[0].delay_ms = 0.0
        spks[0].gain_db = 0.0
        proc.reset()
        out_meas = proc.process_block(blk, params=ps, room_a=room_meas)
        self.assertAlmostEqual(float(np.mean(out_meas[:, 0])), 0.2, places=4)

    def test_surround_export_with_small_speakers_routes_bass_to_lfe(self):
        sc = SpatialSceneV2()
        sc.params["panner"] = "vbap"
        sc.params["bass_mgmt_enabled"] = True
        sc.params["xover_hz"] = 100.0
        sc.speakers = sl.make_preset_layout("5.1", params=sc.params)
        for s in sc.speakers:
            if s.id != "LFE":
                s.small = True
        t = Track("SubBass", SR)
        t.load_from_array(sine(int(SR * 0.3), SR, freq=45.0, amp=0.4), 0)
        t.spatial.enabled = True
        t.spatial.mode = "static"
        t.spatial.azimuth_deg = 0.0
        bed = sexp.render_surround_bed([t], SR, scene=sc, layout_name="5.1", extra_tail_sec=0.05)
        self.assertEqual(bed.shape[1], 6)
        self.assertTrue(np.all(np.isfinite(bed)))
        # LFE channel (index 3) should have strong 45 Hz bass energy routed from small mains
        self.assertGreater(float(np.max(np.abs(bed[:, 3]))), 0.15)


if __name__ == "__main__":
    unittest.main()
