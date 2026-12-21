import os, sys, unittest
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]
import hex_layout as hx
import hex_test


class TestHex(unittest.TestCase):
    def test_on_speaker_and_constant_power(self):
        for k, n in enumerate(hx.NAMES):
            np.testing.assert_allclose(hx.pan_gains(hx.AZIMUTH[n]), np.eye(6)[k], atol=1e-12)
        for az in range(-180, 181):
            self.assertAlmostEqual(np.sum(hx.pan_gains(az) ** 2), 1.0)

    def test_between_and_behind(self):
        for az, pair in ((0, ("FL", "FR")), (180, ("RL", "RR"))):
            g = hx.pan_gains(az)
            for n in pair:
                self.assertAlmostEqual(g[hx.NAMES.index(n)], np.sqrt(0.5))

    def test_balance(self):
        d = dict.fromkeys(hx.NAMES, 1.0); d["FL"] = 0.657
        delay, gain = hx.balance(d, dict.fromkeys(hx.NAMES, 0.0), 48000)
        self.assertEqual(delay[0], 48)
        self.assertAlmostEqual(gain[0], 0.657)
        self.assertEqual(gain.max(), 1.0)

    def test_identify_plays_one_speaker_at_a_time(self):
        x = hex_test.build("identify")
        self.assertTrue(np.all((np.abs(x) > 0).sum(axis=1) <= 1))
        self.assertTrue(np.all(np.abs(x).max(axis=0) > 0.1))

    def test_equal_noise_level(self):
        x = hex_test.build("noise")
        e = (x.astype(float) ** 2).sum(axis=0)
        np.testing.assert_allclose(e, e[0], rtol=1e-6)


if __name__ == "__main__":
    unittest.main()
