"""Tests for PLAN_612 Phase P00a: tools/probe_612.py, run_probe_612.bat, MEASUREMENTS_612.md."""
import os, tempfile, types, unittest
import numpy as np
from tests import _stubs  # noqa: F401
from tools import probe_612 as p612

FAKE_HOSTAPIS = [{"name": "MME"}, {"name": "Windows WASAPI"}]
FAKE_DEVICES = [
    {"name": "Speakers (Realtek(R) Audio)", "hostapi": 1, "max_input_channels": 0, "max_output_channels": 6,
     "default_samplerate": 48000.0, "default_low_input_latency": 0.003, "default_high_input_latency": 0.01,
     "default_low_output_latency": 0.003, "default_high_output_latency": 0.01},
    {"name": "Headphones (AB17X USB Audio)", "hostapi": 1, "max_input_channels": 0, "max_output_channels": 2,
     "default_samplerate": 48000.0, "default_low_input_latency": 0.003, "default_high_input_latency": 0.01,
     "default_low_output_latency": 0.004, "default_high_output_latency": 0.02},
]


class _FakeClock:
    def __init__(self, start=100.0): self.t = float(start)
    def __call__(self): return self.t


class _FakeSD:
    def __init__(self, clock, usb_ppm=150.0, dac_offset_usb=0.0):
        self.clock = clock; self.usb_ppm = float(usb_ppm); self.dac_offset_usb = float(dac_offset_usb)
        self.streams = []; self.captured = {}

    def query_devices(self): return list(FAKE_DEVICES)
    def query_hostapis(self): return list(FAKE_HOSTAPIS)
    def WasapiSettings(self, exclusive=False): return types.SimpleNamespace(exclusive=bool(exclusive))

    def OutputStream(self, **kw):
        sd_ref = self
        class _S:
            def __init__(self, k):
                self.kw = dict(k); self.samplerate = float(k["samplerate"]); self.blocksize = int(k["blocksize"])
                self.channels = int(k["channels"]); self.callback = k["callback"]
                self.latency = 0.010 if self.channels == 6 else 0.018
                self.started = self.stopped = self.closed = False; self.next_t = sd_ref.clock.t
                self.true_sr = self.samplerate if self.channels == 6 else self.samplerate * (1.0 + sd_ref.usb_ppm * 1e-6)
                self.dac_off = 0.0 if self.channels == 6 else sd_ref.dac_offset_usb
                sd_ref.captured[self.channels] = []
            def start(self): self.started = True; self.next_t = sd_ref.clock.t
            def stop(self): self.stopped = True
            def close(self): self.closed = True
        st = _S(kw); self.streams.append(st); return st

    def make_sleep(self):
        def _sleep(dt):
            target = self.clock.t + float(dt)
            while True:
                act = [s for s in self.streams if s.started and not s.stopped]
                if not act: break
                nxt = min(act, key=lambda s: s.next_t)
                if nxt.next_t > target: break
                self.clock.t = nxt.next_t
                out = np.zeros((nxt.blocksize, nxt.channels), dtype=np.float32)
                ti = types.SimpleNamespace(currentTime=self.clock.t + nxt.dac_off, outputBufferDacTime=self.clock.t + nxt.dac_off + nxt.latency)
                nxt.callback(out, nxt.blocksize, ti, None)
                self.captured[nxt.channels].append(out.copy())
                nxt.next_t += nxt.blocksize / nxt.true_sr
            self.clock.t = target
        return _sleep


class Probe612Tests(unittest.TestCase):
    def test_list_run_clicks_and_drift_recovery(self):
        clk = _FakeClock(1000.0); sd = _FakeSD(clk, usb_ppm=150.0, dac_offset_usb=0.0)
        rows = p612.get_devices_table(sd); r_dev, u_dev = p612.resolve_devices(rows)
        self.assertEqual((r_dev["id"], u_dev["id"]), (0, 1))
        with tempfile.TemporaryDirectory() as tmp:
            csv_p = os.path.join(tmp, "probe.csv")
            meta = p612.run_probe(p612.ProbeConfig(realtek_id=0, usb_id=1, duration_s=5.0, out_csv=csv_p), sd, clock=clk, sleep_fn=sd.make_sleep())
            self.assertEqual(meta["dropped_rows"], {"realtek": 0, "usb": 0})
            self.assertAlmostEqual(meta["analysis"]["relative_drift_ppm"], 150.0, delta=0.5)
            self.assertTrue(meta["analysis"]["dac_shared_timebase_likely"])
            r_audio = np.concatenate(sd.captured[6], axis=0); u_audio = np.concatenate(sd.captured[2], axis=0)
            self.assertGreater(float(np.max(np.abs(r_audio[:, 2]))), 0.4)
            self.assertEqual(float(np.max(np.abs(r_audio[:, 0]))), 0.0)
            self.assertGreater(float(np.max(np.abs(u_audio[:, 0]))), 0.4)
            self.assertEqual(float(np.max(np.abs(u_audio[:, 1]))), 0.0)

    def test_separate_timebase_and_deliverables(self):
        clk = _FakeClock(50.0); sd = _FakeSD(clk, usb_ppm=-250.0, dac_offset_usb=5000.0)
        with tempfile.TemporaryDirectory() as tmp:
            csv_p = os.path.join(tmp, "sep.csv")
            meta = p612.run_probe(p612.ProbeConfig(realtek_id=0, usb_id=1, duration_s=4.0, out_csv=csv_p), sd, clock=clk, sleep_fn=sd.make_sleep())
            self.assertAlmostEqual(meta["analysis"]["relative_drift_ppm"], -250.0, delta=0.5)
            self.assertFalse(meta["analysis"]["dac_shared_timebase_likely"])
        with open(os.path.join(p612.ROOT, "run_probe_612.bat"), encoding="utf-8") as fh:
            self.assertIn("probe_612.py", fh.read())
        with open(os.path.join(p612.ROOT, "docs", "PLAN_612", "MEASUREMENTS_612.md"), encoding="utf-8") as fh:
            self.assertIn("outputBufferDacTime", fh.read())


if __name__ == "__main__":
    unittest.main()
