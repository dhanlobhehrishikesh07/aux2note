import unittest
import numpy as np
import quad_core as qc


class QuadTest(unittest.TestCase):
    def test_all_presets_and_mapping(self):
        x = np.random.default_rng(0).uniform(-0.5, 0.5, (4800, 2))
        for p in qc.PRESETS.values():
            g = qc.geometry(p["angle"], 1.2, 0.75, 0.75)
            y = qc.upmix(x, 48000, p, g)
            self.assertEqual(y.shape[1], 4)
            self.assertLessEqual(np.abs(y).max(), 0.981)
        self.assertEqual(qc.to_device(y, 6)[:, 2:4].max(), 0)
        with self.assertRaises(ValueError):
            qc.to_device(y, 2)

    def test_each_button_drives_one_channel(self):
        for name, ch in (("FL", 0), ("FR", 1), ("RL", 3), ("RR", 2)):
            y = qc.test_signal(48000, [name])
            self.assertEqual([i for i in range(4) if np.abs(y[:, i]).max() > 0], [ch])


if __name__ == "__main__":
    unittest.main()
