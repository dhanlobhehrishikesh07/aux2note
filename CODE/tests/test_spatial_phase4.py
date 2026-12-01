"""Phase 4 tests (Aux2Note Spatial Audio v3):
  * Minimum-phase + pure-ITD HRIR decomposition (`to_minimum_phase`,
    `estimate_itd_samples`, `decompose_hrir_pair`, `apply_fractional_itd_to_hrir`).
  * Spherical barycentric interpolation across 3 nearest measured directions
    without ITD timing smear, verified within 1 sample of Woodworth ITD.
  * AES69 SOFA HDF5 round-trip loader (`save_sofa_hdf5` / `load_sofa`, including
    automatic resampling when SOFA rate != engine rate) + `.npz` loader.
  * Uniform partitioned FFT convolution (`PartitionedConvolver`,
    `BatchedBinauralConvolver`) verified bit-close against `np.convolve`.
  * Frequency-domain regularised 2x2 Crosstalk Cancellation FIR (`design_xtc_filters`,
    `CrosstalkCanceller`): >= 15 dB channel separation between 300 Hz and 6 kHz,
    strictly stable causal FIR, real layout geometry, and time-domain 1 kHz verification.
  * Live engine & offline export integration + 100-track real-time budget.
"""

import math
import os
import tempfile
import time
import unittest

import numpy as np
from scipy.signal import butter, lfilter

from tests import _stubs  # noqa: F401
from tests.fake_stream import make_engine, run_blocks, sine
from track import Track
import spatial_binaural as sp_bin
import spatial_export as sexp
import spatial_math as sm
import spatial_params as sp
from spatial_scene import ListenerSpec, SpeakerSpec, SpatialSceneV2

SR = 48000


class MinPhaseAndHRTFInterpolationTests(unittest.TestCase):
    def test_minimum_phase_preserves_magnitude_and_removes_transport_delay(self):
        b, a = butter(2, 0.25)
        imp = np.zeros(256, dtype=np.float64)
        imp[32] = 1.0
        h_delayed = lfilter(b, a, imp)
        h_mp = sp_bin.to_minimum_phase(h_delayed)

        self.assertGreater(int(np.argmax(np.abs(h_delayed))), 30)
        self.assertLess(int(np.argmax(np.abs(h_mp))), 6)

        m_orig = np.abs(np.fft.rfft(h_delayed, n=1024))[:200]
        m_mp = np.abs(np.fft.rfft(h_mp, n=1024))[:200]
        err_db = float(np.max(np.abs(20.0 * np.log10(np.maximum(m_mp, 1e-6) / np.maximum(m_orig, 1e-6)))))
        self.assertLess(err_db, 0.05)

    def test_model_hrtf_and_barycentric_interpolation_match_woodworth_itd_within_1_sample(self):
        """Phase 4 Acceptance: ITD tests within 1 sample of Woodworth across azimuths & elevations."""
        ds = sp_bin.build_model_hrtf_dataset(sample_rate=SR, n_taps=256, temperature_c=20.0)
        self.assertEqual(ds.n_taps, 256)
        self.assertGreaterEqual(ds.n_dirs, 80)

        for az, el in (
            (0.0, 0.0), (+17.5, 0.0), (-38.0, 0.0), (+63.0, 12.0),
            (+90.0, 0.0), (-90.0, 0.0), (+132.0, -18.0), (+45.0, +45.0),
        ):
            p_dir = sm.spherical_to_cartesian(az, el, 1.0)
            idxs, weights = ds.lookup_weights(p_dir)
            self.assertEqual(len(idxs), 3)
            self.assertAlmostEqual(float(np.sum(weights)), 1.0, places=6)
            self.assertTrue(np.all(weights >= -1e-9))

            hl, hr, itd_interp_s = ds.interpolate(p_dir, itd_scale=1.0)
            itd_meas_samp = sp_bin.estimate_itd_samples(hl, hr)
            itd_wood_samp = sm.woodworth_itd(az, el, temperature_c=20.0) * SR
            self.assertLess(abs(itd_meas_samp - itd_wood_samp), 1.0,
                            f"az={az}, el={el}: meas={itd_meas_samp:.2f} vs Woodworth={itd_wood_samp:.2f}")
            self.assertLess(abs(itd_interp_s * SR - itd_wood_samp), 1.0)

        hl0, hr0, itd0 = ds.interpolate(sm.spherical_to_cartesian(90.0, 0.0, 1.0), itd_scale=0.0)
        self.assertAlmostEqual(itd0, 0.0, places=9)
        self.assertLess(abs(sp_bin.estimate_itd_samples(hl0, hr0)), 0.5)

    def test_sofa_hdf5_and_npz_load_round_trip_and_resampling(self):
        ds = sp_bin.build_model_hrtf_dataset(sample_rate=44100, n_taps=128, temperature_c=20.0)
        with tempfile.TemporaryDirectory() as td:
            sofa_path = os.path.join(td, "test_hrtf.sofa")
            sp_bin.save_sofa_hdf5(sofa_path, ds)
            ds_loaded = sp_bin.load_sofa(sofa_path, target_sample_rate=48000)
            self.assertEqual(ds_loaded.sample_rate, 48000)
            self.assertEqual(ds_loaded.n_dirs, ds.n_dirs)
            self.assertIn("MIT", ds_loaded.metadata.get("license", ""))

            hl, hr, _ = ds_loaded.interpolate(sm.spherical_to_cartesian(90.0, 0.0, 1.0))
            itd_meas = sp_bin.estimate_itd_samples(hl, hr)
            itd_wood = sm.woodworth_itd(90.0, 0.0) * 48000.0
            self.assertLess(abs(itd_meas - itd_wood), 1.0)

            npz_path = os.path.join(td, "test_hrtf.npz")
            ir_l = np.stack([
                sp_bin.apply_fractional_itd_to_hrir(ds.hrir_mp_l[i], ds.hrir_mp_r[i], ds.itd_sec[i], 44100)[0]
                for i in range(ds.n_dirs)
            ])
            ir_r = np.stack([
                sp_bin.apply_fractional_itd_to_hrir(ds.hrir_mp_l[i], ds.hrir_mp_r[i], ds.itd_sec[i], 44100)[1]
                for i in range(ds.n_dirs)
            ])
            np.savez_compressed(npz_path, unit_dirs=ds.unit_dirs, hrir_l=ir_l, hrir_r=ir_r, sample_rate=44100)
            ds_npz = sp_bin.load_sofa(npz_path, target_sample_rate=48000)
            self.assertEqual(ds_npz.sample_rate, 48000)
            self.assertEqual(ds_npz.n_dirs, ds.n_dirs)


class PartitionedFFTConvolutionTests(unittest.TestCase):
    def test_partitioned_convolver_matches_direct_linear_convolution(self):
        rng = np.random.RandomState(11)
        x = rng.randn(2048).astype(np.float32) * 0.2
        h = (rng.randn(320) * np.exp(-np.arange(320) / 80.0)).astype(np.float32)
        ref = np.convolve(x.astype(np.float64), h.astype(np.float64))[:len(x)]

        conv = sp_bin.PartitionedConvolver(block_size=128, n_taps=320)
        self.assertEqual(conv.n_parts, 3)
        conv.set_ir(h)
        y = np.zeros_like(x)
        for pos in range(0, len(x), 128):
            y[pos:pos + 128] = conv.process_block(x[pos:pos + 128])
        self.assertLess(float(np.max(np.abs(y - ref))), 1e-5)

    def test_batched_binaural_convolver_matches_direct_sum_and_realtime_budget(self):
        rng = np.random.RandomState(19)
        k_small = 6
        x_s = (rng.randn(k_small, 1024) * 0.1).astype(np.float32)
        h_l = (rng.randn(k_small, 256) * np.exp(-np.arange(256) / 60.0)).astype(np.float32)
        h_r = (rng.randn(k_small, 256) * np.exp(-np.arange(256) / 60.0)).astype(np.float32)

        ref_l = np.zeros(1024, dtype=np.float64)
        ref_r = np.zeros(1024, dtype=np.float64)
        for i in range(k_small):
            ref_l += np.convolve(x_s[i].astype(np.float64), h_l[i].astype(np.float64))[:1024]
            ref_r += np.convolve(x_s[i].astype(np.float64), h_r[i].astype(np.float64))[:1024]

        bc = sp_bin.BatchedBinauralConvolver(k_small, block_size=256, n_taps=256)
        for i in range(k_small):
            bc.set_hrir(i, h_l[i], h_r[i])
        out_l = np.zeros(1024, dtype=np.float32)
        out_r = np.zeros(1024, dtype=np.float32)
        for pos in range(0, 1024, 256):
            ol, or_ = bc.process_batch(x_s[:, pos:pos + 256])
            out_l[pos:pos + 256] = ol
            out_r[pos:pos + 256] = or_
        self.assertLess(float(np.max(np.abs(out_l - ref_l))), 1e-4)
        self.assertLess(float(np.max(np.abs(out_r - ref_r))), 1e-4)

        bc100 = sp_bin.BatchedBinauralConvolver(100, block_size=256, n_taps=256)
        x100 = (rng.randn(100, 256) * 0.05).astype(np.float32)
        for i in range(100):
            bc100.set_hrir(i, h_l[i % k_small], h_r[i % k_small])
        bc100.process_batch(x100)
        times = []
        for _ in range(50):
            t0 = time.perf_counter()
            ol, or_ = bc100.process_batch(x100)
            times.append((time.perf_counter() - t0) * 1000.0)
        self.assertLess(float(np.median(times)), 2.66)


class CrosstalkCancellationTests(unittest.TestCase):
    def test_xtc_channel_separation_at_least_15_db_from_300hz_to_6khz_and_stable(self):
        """Phase 4 Acceptance: channel separation at left ear for right-only target
        is >= 15 dB between 300 Hz and 6 kHz, and all filters are strictly stable."""
        ps = sp.ParameterSet()
        for span in (20.0, 30.0, 45.0, 60.0):
            ps_s = ps.clone()
            ps_s["speaker_span_deg"] = span
            bank = sp_bin.design_xtc_filters(sample_rate=SR, params=ps_s)
            self.assertEqual(bank.h_fir.shape, (2, 2, 256))
            self.assertTrue(np.all(np.isfinite(bank.h_fir)))
            self.assertLess(float(np.max(np.abs(bank.h_fir))), 5.0)
            self.assertLess(float(np.sum(np.abs(bank.h_fir))), 200.0)

            sep_r = bank.measure_separation_db(300.0, 6000.0, target_ear="right")
            sep_l = bank.measure_separation_db(300.0, 6000.0, target_ear="left")
            self.assertGreaterEqual(sep_r["min_db"], 15.0)
            self.assertGreaterEqual(sep_r["broadband_db"], 25.0)
            self.assertAlmostEqual(sep_r["broadband_db"], sep_l["broadband_db"], places=2)

    def test_xtc_automatically_uses_real_layout_geometry_and_time_domain_canceller(self):
        ps = sp.ParameterSet({"xtc_beta": 0.01, "speaker_span_deg": 30.0})
        spks = [
            SpeakerSpec("L", *sm.spherical_to_cartesian(-20.0, 0.0, 2.2)),
            SpeakerSpec("R", *sm.spherical_to_cartesian(+20.0, 0.0, 2.2)),
        ]
        bank = sp_bin.design_xtc_filters(sample_rate=SR, params=ps, speakers=spks, listener=ListenerSpec())
        self.assertAlmostEqual(bank.speaker_span_deg, 40.0, places=2)
        sep = bank.measure_separation_db(300.0, 6000.0, target_ear="right")
        self.assertGreaterEqual(sep["min_db"], 15.0)

        n = 4096
        t = np.arange(n, dtype=np.float64) / SR
        b_l = np.zeros(n, dtype=np.float32)
        b_r = (0.3 * np.sin(2.0 * math.pi * 1000.0 * t)).astype(np.float32)
        xtc = sp_bin.CrosstalkCanceller(bank, block_size=256)
        y_l = np.zeros(n, dtype=np.float32)
        y_r = np.zeros(n, dtype=np.float32)
        for pos in range(0, n, 256):
            yl, yr = xtc.process_block(b_l[pos:pos + 256], b_r[pos:pos + 256])
            y_l[pos:pos + 256] = yl
            y_r[pos:pos + 256] = yr

        seg_l = y_l[1024:3072].astype(np.float64)
        seg_r = y_r[1024:3072].astype(np.float64)
        freqs = np.fft.rfftfreq(len(seg_l), d=1.0 / SR)
        k_1k = int(np.argmin(np.abs(freqs - 1000.0)))
        YL_1k = np.fft.rfft(seg_l * np.hanning(len(seg_l)))[k_1k]
        YR_1k = np.fft.rfft(seg_r * np.hanning(len(seg_r)))[k_1k]
        kc = int(np.argmin(np.abs(bank.freqs_hz - 1000.0)))
        ears_1k = bank.C_plant[kc] @ np.array([YL_1k, YR_1k])
        sep_1k_db = 20.0 * math.log10(max(abs(ears_1k[1]), 1e-12) / max(abs(ears_1k[0]), 1e-12))
        self.assertGreater(sep_1k_db, 18.0)


class LiveAndExportPhase4IntegrationTests(unittest.TestCase):
    def test_live_engine_and_export_with_sofa_hrtf_and_true_xtc(self):
        ds = sp_bin.build_model_hrtf_dataset(sample_rate=SR, n_taps=256)
        t = Track("Lead3D", SR)
        t.load_from_array(sine(SR // 2, SR, freq=500.0, amp=0.3), 0)
        t.spatial.enabled = True
        t.spatial.mode = "orbit_cw"
        t.spatial.speed_rpm = 15.0

        e = make_engine(SR, 256)
        e.spatial_scene.enabled = True
        e.spatial_scene.params["panner"] = "vbap"
        e.spatial_scene.params["output_mode"] = "stereo_speakers"
        e.spatial_scene.params["xtc_enabled"] = True
        e.spatial_scene.params["hrtf_source"] = "sofa"
        e.spatial_scene._hrtf_dataset = ds
        e.add_track(t)
        e.play()
        l, r = run_blocks(e, np.zeros(256 * 24, dtype=np.float32), block=256)
        self.assertTrue(np.all(np.isfinite(l)) and np.all(np.isfinite(r)))
        self.assertGreater(float(np.max(np.abs(l))), 0.02)
        self.assertGreater(float(np.max(np.abs(r))), 0.02)

        sc = SpatialSceneV2()
        sc.params["panner"] = "vbap"
        sc.params["hrtf_source"] = "sofa"
        sc.params["xtc_enabled"] = True
        sc._hrtf_dataset = ds
        st_hp = sexp.render_spatial_stereo([t], SR, scene=sc, listening_mode="headphones", extra_tail_sec=0.05)
        st_xtc = sexp.render_spatial_stereo([t], SR, scene=sc, listening_mode="laptop", extra_tail_sec=0.05)
        self.assertTrue(np.all(np.isfinite(st_hp)) and np.all(np.isfinite(st_xtc)))
        self.assertGreater(float(np.max(np.abs(st_hp))), 0.05)
        self.assertGreater(float(np.max(np.abs(st_xtc))), 0.05)


if __name__ == "__main__":
    unittest.main()
