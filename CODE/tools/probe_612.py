"""P00a: measure the Realtek (6 ch) and USB dongle (2 ch) streams together.

Plays a click on FL (1 kHz) every 2 s and on TL (3 kHz) 0.5 s later, and logs
every callback of both streams. Each device counts its own samples, so the
FL-to-TL spacing in a phone recording shows latency difference and drift.
"""
import argparse, csv, json, os, sys, time

import numpy as np

SR = 48000
PERIOD_S = 2.0
TL_OFFSET_S = 0.5
FIELDS = ["device", "n0", "frames", "dac_time", "current_time", "perf_counter", "status"]


def make_click(freq, sr=SR, ms=4.0, amp=0.3):
    n = int(sr * ms / 1000.0)
    return (amp * np.hanning(n) * np.sin(2 * np.pi * freq * np.arange(n) / sr)).astype(np.float32)


class Probe:
    """Callback for one device. Preallocated log; no file I/O while running."""

    def __init__(self, column, freq, offset_s, rows, sr=SR):
        self.column = column
        self.click = make_click(freq, sr)
        self.period = int(PERIOD_S * sr)
        self.offset = int(offset_s * sr)
        self.log = np.zeros((rows, 6), dtype=np.float64)
        self.rows = 0
        self.dropped = 0
        self.n = 0

    def callback(self, outdata, frames, time_info, status):
        now = time.perf_counter()
        outdata.fill(0.0)
        first = (self.n - self.offset) // self.period
        for k in (first, first + 1):
            if k < 0:
                continue
            start = self.offset + k * self.period - self.n   # click start within this block
            a = max(0, start)
            b = min(frames, start + len(self.click))
            if b > a:
                outdata[a:b, self.column] = self.click[a - start:b - start]
        i = self.rows
        if i < len(self.log):
            row = self.log[i]
            row[0] = self.n
            row[1] = frames
            row[2] = time_info.outputBufferDacTime
            row[3] = time_info.currentTime
            row[4] = now
            row[5] = 1.0 if status else 0.0
            self.rows = i + 1
        else:
            self.dropped += 1
        self.n += frames


def write_csv(path, probes):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for name, p in probes:
            for r in p.log[:p.rows]:
                w.writerow([name, int(r[0]), int(r[1]), "%.9f" % r[2], "%.9f" % r[3],
                            "%.9f" % r[4], int(r[5])])


def list_devices(sd):
    apis = sd.query_hostapis()
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] > 0:
            print("%3d  %-20s out=%d  low latency %.1f ms  %s" % (
                i, apis[d["hostapi"]]["name"], d["max_output_channels"],
                d["default_low_output_latency"] * 1000.0, d["name"]))


def run(sd, realtek, usb, seconds, block, fl_column, exclusive, out_dir, sleep=time.sleep):
    rows = int(seconds * SR / block * 1.5) + 1000
    main = Probe(fl_column, 1000.0, 0.0, rows)
    dongle = Probe(0, 3000.0, TL_OFFSET_S, rows)
    extra = sd.WasapiSettings(exclusive=True) if exclusive else None
    common = dict(samplerate=SR, blocksize=block, dtype="float32")
    streams, info = [], {"seconds": seconds, "block": block, "fl_column": fl_column,
                         "realtek_exclusive": exclusive}
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.join(out_dir, "probe_612_" + time.strftime("%Y%m%d_%H%M%S"))
    try:
        streams.append(sd.OutputStream(device=realtek, channels=6, callback=main.callback,
                                       extra_settings=extra, **common))
        # No latency request: same as DualOutputBridge today (problem C17).
        streams.append(sd.OutputStream(device=usb, channels=2, callback=dongle.callback, **common))
        info["latency_s"] = [float(s.latency) for s in streams]
        for s in streams:
            s.start()
        print("Running for %.0f s. Ctrl+C stops early and still saves." % seconds)
        sleep(seconds)
    except KeyboardInterrupt:
        print("Stopped early.")
    finally:
        for s in streams:
            try:
                s.stop()
                s.close()
            except Exception as e:
                print("close failed:", e)
        if main.rows or dongle.rows:
            write_csv(stem + ".csv", [("realtek", main), ("usb", dongle)])
            info.update(rows=[main.rows, dongle.rows], dropped=[main.dropped, dongle.dropped])
            with open(stem + ".json", "w") as f:
                json.dump(info, f, indent=2)
            print("Saved", stem + ".csv")
    return stem


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list", action="store_true", help="list output devices")
    ap.add_argument("--realtek", type=int)
    ap.add_argument("--usb", type=int)
    ap.add_argument("--minutes", type=float, default=30.0)
    ap.add_argument("--block", type=int, default=256)
    ap.add_argument("--fl-column", type=int, default=2, choices=range(6))
    ap.add_argument("--shared", action="store_true", help="open Realtek in shared mode")
    a = ap.parse_args(argv)
    import sounddevice as sd
    if a.list or a.realtek is None or a.usb is None:
        list_devices(sd)
        print("\nThen: run_probe_612.bat --realtek N --usb M")
        return 0
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "logs")
    run(sd, a.realtek, a.usb, a.minutes * 60.0, a.block, a.fl_column, not a.shared,
        os.path.normpath(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
