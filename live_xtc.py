"""Live system audio -> widen -> crosstalk cancellation -> laptop speakers (Windows).

Routing:  any app -> "CABLE Input" (Windows default output) -> this script -> real speakers
Setup:    1) install VB-CABLE (vb-audio.com/Cable) and reboot
          2) pip install numpy sounddevice
          3) set Windows output to "CABLE Input"
          4) python live_xtc.py --list      then   python live_xtc.py --in 12 --out 9
Keys:     b + Enter = bypass on/off,  q + Enter = quit
"""
import argparse
import threading

import numpy as np

SR = 48000
BLOCK = 256
TAPS = 512


def design_xtc(spacing_cm=28.0, distance_cm=50.0, beta=0.01, max_gain_db=6.0):
    """2x2 FIR [ear/speaker out][input] for a symmetric speaker pair."""
    nfft, c, a = 4096, 343.0, 0.0875
    f = np.fft.rfftfreq(nfft, 1 / SR)
    w = 2 * np.pi * f
    s, d = spacing_cm / 200.0, distance_cm / 100.0
    C = np.zeros((len(f), 2, 2), complex)
    for ear, ex in enumerate((-a, a)):
        for spk, sx in enumerate((-s, s)):
            r = np.hypot(sx - ex, d)
            cos_th = (sx - ex) / r * np.sign(ex)          # >0: speaker on the ear's side
            alpha = 1.0 + 0.9 * cos_th                    # simple head shadow
            shadow = (1 + 1j * alpha * w * a / c) / (1 + 1j * w * a / c)
            C[:, ear, spk] = np.exp(-1j * w * (r - np.hypot(s, d)) / c) / r * shadow * d
    CH = C.conj().transpose(0, 2, 1)
    H = CH @ np.linalg.inv(C @ CH + beta * np.eye(2))
    # cancel only where small speakers and a moving head allow it
    fs = np.maximum(f, 1.0)
    band = 1 / ((1 + (150 / fs) ** 4) * (1 + (fs / 10000) ** 4))
    H = band[:, None, None] * H + (1 - band)[:, None, None] * np.eye(2)
    # shared tone EQ (does not change separation)
    level = np.sqrt(0.5 * (np.abs(H[:, 0, 0] + H[:, 0, 1]) ** 2 + np.sum(np.abs(H[:, :, 0]) ** 2, 1)))
    H *= np.clip(1 / level, 0.25, 3.0)[:, None, None]
    h = np.fft.irfft(H.transpose(1, 2, 0), nfft)
    h = np.roll(h, TAPS // 2, axis=-1)[..., :TAPS]
    ramp = np.hanning(TAPS // 4)
    h[..., :TAPS // 8] *= ramp[:TAPS // 8]
    h[..., -TAPS // 8:] *= ramp[TAPS // 8:]
    peak = np.abs(np.fft.rfft(h, nfft)).sum(axis=1).max()
    return h * min(1.0, 10 ** (max_gain_db / 20) / peak)


class Processor:
    def __init__(self, h, width=1.3, spread=0.0, gain_db=-4.0):
        self.nfft = 1024                                   # >= BLOCK + TAPS - 1
        self.H = np.fft.rfft(h, self.nfft)
        self.hist = np.zeros((2, self.nfft))
        self.width, self.spread = width, spread
        self.gain = 10 ** (gain_db / 20)
        self.ap_buf = np.zeros(337)                        # 7 ms all-pass delay
        self.lim = 1.0

    def _allpass(self, x, g=0.5):
        d = len(self.ap_buf)                               # d > BLOCK, so vectorised
        old = self.ap_buf[:len(x)]
        v = x + g * old
        y = old - g * v
        self.ap_buf = np.concatenate((self.ap_buf[len(x):], v))[-d:]
        return y

    def process(self, x):
        """x: (BLOCK, 2) stereo -> (BLOCK, 2)."""
        mid = 0.5 * (x[:, 0] + x[:, 1])
        side = 0.5 * (x[:, 0] - x[:, 1]) * self.width
        side = side + self.spread * self._allpass(mid)     # optional phase-shift widening
        wide = np.stack((mid + side, mid - side))
        self.hist = np.roll(self.hist, -len(x), axis=1)
        self.hist[:, -len(x):] = wide
        X = np.fft.rfft(self.hist)
        y = np.fft.irfft(np.einsum("oik,ik->ok", self.H, X), self.nfft)[:, -len(x):]
        y = y.T * self.gain
        peak = np.abs(y).max()
        target = min(1.0, 0.98 / max(peak, 1e-9))
        self.lim = target if target < self.lim else self.lim + 0.02 * (target - self.lim)
        return y * self.lim


class Fifo:
    """Buffer between capture and playback; absorbs clock drift of the two devices."""
    def __init__(self):
        self.data = np.zeros((0, 2))
        self.lock = threading.Lock()
        self.ready = False

    def push(self, x):
        with self.lock:
            self.data = np.concatenate((self.data, x))
            if len(self.data) > 8 * BLOCK:                 # too much delay: skip ahead
                self.data = self.data[-3 * BLOCK:]

    def pop(self, n):
        with self.lock:
            if not self.ready and len(self.data) >= 3 * BLOCK:
                self.ready = True
            if not self.ready or len(self.data) < n:
                self.ready = False
                return np.zeros((n, 2))
            out, self.data = self.data[:n], self.data[n:]
            return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--list", action="store_true")
    p.add_argument("--in", dest="inp", type=int, help="CABLE Output (WASAPI) device number")
    p.add_argument("--out", type=int, help="real speaker (WASAPI) device number")
    p.add_argument("--spacing", type=float, default=28.0, help="speaker spacing, cm")
    p.add_argument("--distance", type=float, default=50.0, help="head to screen, cm")
    p.add_argument("--width", type=float, default=1.3, help="1 = original stereo")
    p.add_argument("--spread", type=float, default=0.0, help="0..0.4 phase-shift widening")
    p.add_argument("--gain", type=float, default=-4.0, help="dB")
    args = p.parse_args()

    import sounddevice as sd
    if args.list or args.inp is None or args.out is None:
        apis = sd.query_hostapis()
        for i, d in enumerate(sd.query_devices()):
            if "WASAPI" in apis[d["hostapi"]]["name"]:
                kind = "input " if d["max_input_channels"] else "output"
                print(f"{i:3d}  {kind}  {d['name']}")
        return
    if "cable" in sd.query_devices(args.out)["name"].lower():
        raise SystemExit("--out must be your real speakers, not the cable (feedback loop).")

    proc = Processor(design_xtc(args.spacing, args.distance), args.width, args.spread, args.gain)
    fifo, state = Fifo(), {"bypass": False}

    def capture(indata, frames, time, status):
        fifo.push(indata.astype(float))

    def play(outdata, frames, time, status):
        x = fifo.pop(frames)
        y = proc.process(x)                                # always run, keeps filters warm
        outdata[:] = x * proc.gain if state["bypass"] else y

    try:
        extra = sd.WasapiSettings(auto_convert=True)
    except TypeError:
        extra = None
    common = dict(samplerate=SR, blocksize=BLOCK, channels=2, dtype="float32",
                  latency="low", extra_settings=extra)
    with sd.InputStream(device=args.inp, callback=capture, **common), \
         sd.OutputStream(device=args.out, callback=play, **common):
        print("Running. b = bypass, q = quit")
        while (key := input().strip().lower()) != "q":
            if key == "b":
                state["bypass"] = not state["bypass"]
                print("BYPASS" if state["bypass"] else "XTC ON")


if __name__ == "__main__":
    main()
