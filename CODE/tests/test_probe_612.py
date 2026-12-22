import csv
import tempfile
import types
import unittest

import numpy as np

from tools import probe_612 as p


class FakeStream:
    latency = 0.01

    def __init__(self, channels, blocksize, callback, **kw):
        self.ch, self.n, self.cb, self.out = channels, blocksize, callback, []

    def start(self):
        t = types.SimpleNamespace(outputBufferDacTime=1.0, currentTime=0.9)
        for _ in range(800):
            buf = np.ones((self.n, self.ch), dtype=np.float32)
            self.cb(buf, self.n, t, None)
            self.out.append(buf)

    def stop(self):
        pass

    close = stop


class ProbeTest(unittest.TestCase):
    def test_run_with_fake_streams(self):
        made = []
        sd = types.SimpleNamespace(
            OutputStream=lambda **kw: made.append(FakeStream(**kw)) or made[-1],
            WasapiSettings=lambda **kw: None)
        with tempfile.TemporaryDirectory() as d:
            stem = p.run(sd, 1, 2, 1, 256, 2, False, d, sleep=lambda s: None)
            with open(stem + ".csv") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 1600)
        main, usb = (np.concatenate(s.out) for s in made)
        click = p.make_click(1000.0)
        for k in (0, 1, 2):                                   # every 2 s on FL only
            s = k * 96000
            np.testing.assert_array_equal(main[s:s + len(click), 2], click)
        self.assertFalse(np.any(main[:, [0, 1, 3, 4, 5]]))
        np.testing.assert_array_equal(usb[24000:24000 + len(click), 0], p.make_click(3000.0))
        self.assertFalse(np.any(usb[:24000]))
        self.assertFalse(np.any(usb[:, 1]))


if __name__ == "__main__":
    unittest.main()
