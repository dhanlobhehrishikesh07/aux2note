import unittest

import numpy as np

from tests.fake_stream import make_engine


class Integration612Test(unittest.TestCase):
    def test_ear_delay_is_exact_and_heights_untouched(self):
        e = make_engine(sr=48000, block=256)
        e.usb_align_ms = 10.0                      # 480 samples
        x = np.arange(1, 256 * 400 + 1, dtype=np.float32)
        out = []
        for i in range(400):                       # wraps the ring
            q = np.repeat(x[i * 256:(i + 1) * 256, None], 8, axis=1)
            e._align_ears(q)
            out.append(q)
        out = np.concatenate(out)
        np.testing.assert_array_equal(out[480:, 0], x[:-480])
        self.assertFalse(np.any(out[:480, :6]))
        np.testing.assert_array_equal(out[:, 7], x)

    def test_close_stream_stops_the_dongle(self):
        e = make_engine()
        stopped = []
        e.dual_bridge = type("B", (), {"stop": lambda self: stopped.append(1)})()
        e.close_stream()
        self.assertEqual(stopped, [1])
        self.assertIsNone(e.dual_bridge)


if __name__ == "__main__":
    unittest.main()
