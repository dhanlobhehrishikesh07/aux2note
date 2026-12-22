"""Tests for PLAN_612 Phases P03a & P03b: drift_sync.py & lock-free DriftCompensatedRing."""
import math, unittest
import numpy as np
from tests import _stubs  # noqa: F401
import drift_sync as ds
from dual_output import DriftCompensatedRing


class DriftEstimatorTests(unittest.TestCase):
    def test_lock_and_accuracy_across_minus500_to_plus500_ppm(self):
        for ppm in (-500.0, -150.0, 0.0, 150.0, 500.0):
            res = ds.simulate_two_clocks(duration_s=25.0, usb_ppm=ppm, jitter_ms=0.5)
            self.assertEqual(res["final_state"], ds.STATE_LOCKED, f"ppm={ppm}")
            self.assertIsNotNone(res["lock_time_s"])
            self.assertLess(res["lock_time_s"], 10.0, f"ppm={ppm}")
            self.assertLess(res["max_err_after_10s_ms"], 0.5, f"ppm={ppm}")
            self.assertEqual(res["xruns"], 0, f"ppm={ppm}")

    def test_disabling_correction_fails_error_bound(self):
        res = ds.simulate_two_clocks(duration_s=30.0, usb_ppm=500.0, enable_correction=False)
        self.assertGreater(res["max_err_after_10s_ms"], 5.0)

    def test_wander_burst_zero_timestamps_and_dropped_block(self):
        res = ds.simulate_two_clocks(
            duration_s=30.0, usb_ppm=180.0, jitter_ms=0.5, wander_ppm=20.0,
            burst_at_s=15.0, burst_delay_ms=6.0, zero_dac_timestamps=True, drop_usb_blocks=(200,),
        )
        self.assertEqual(res["final_state"], ds.STATE_LOCKED)
        self.assertEqual(res["xruns"], 0)

    def test_one_simulated_hour_zero_xruns(self):
        res = ds.simulate_two_clocks(duration_s=3600.0, usb_ppm=220.0, jitter_ms=0.5, wander_ppm=15.0)
        self.assertEqual(res["xruns"], 0)
        self.assertEqual(res["final_state"], ds.STATE_LOCKED)
        self.assertLess(res["max_err_after_10s_ms"], 0.5)


class LockFreeRingTests(unittest.TestCase):
    def test_spsc_ownership_producer_never_writes_r(self):
        ring = DriftCompensatedRing(sample_rate=48000.0, target_ms=20.0, capacity_ms=100.0)
        ring.prime_silence(); r_before = ring._r
        blk = np.ones((256, 2), dtype=np.float32) * 0.25
        for _ in range(40): ring.push(blk)
        self.assertEqual(ring._r, r_before)
        out = np.zeros((256, 2), dtype=np.float32); ring.pull(out, 256)
        self.assertEqual(ring.overruns, 1); self.assertGreater(ring._r, r_before)

    def test_lagrange3_1khz_snr_above_90db(self):
        sr = 48000.0; ring = DriftCompensatedRing(sample_rate=sr, target_ms=20.0)
        t = np.arange(8192, dtype=np.float64) / sr
        src = np.column_stack((0.5 * np.sin(2.0 * math.pi * 1000.0 * t), 0.5 * np.sin(2.0 * math.pi * 1000.0 * t))).astype(np.float32)
        ring.push(src[:4096]); ring.push(src[4096:]); ring._r = 1000.0; ring._primed = True; ring._integrator = 300e-6 / ring.ki
        out = np.zeros((2048, 2), dtype=np.float32); ring.pull(out, 2048)
        pos = 1000.0 + np.arange(2048, dtype=np.float64) * ring._ratio
        exact = 0.5 * np.sin(2.0 * math.pi * 1000.0 * (pos / sr))
        err = out[:, 0].astype(np.float64) - exact
        snr = 10.0 * math.log10(float(np.mean(exact ** 2)) / max(1e-18, float(np.mean(err ** 2))))
        self.assertGreater(snr, 90.0)


if __name__ == "__main__":
    unittest.main()
