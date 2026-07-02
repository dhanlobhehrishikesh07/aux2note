"""
effects.py
Real-time-safe DSP building blocks used by every track and by the master bus.

All effects are *stateful* (they carry filter memory / delay lines between
calls) so they can be fed one audio block at a time from the sounddevice
callback without clicks or discontinuities.
"""

import numpy as np
from scipy.signal import lfilter, lfilter_zi


# --------------------------------------------------------------------------- #
# Parametric / graphic EQ band (RBJ "Audio EQ Cookbook" biquad design)
# --------------------------------------------------------------------------- #
class EQBand:
    KIND_PEAK = "peak"
    KIND_LOWSHELF = "lowshelf"
    KIND_HIGHSHELF = "highshelf"

    def __init__(self, sample_rate, freq, gain_db=0.0, q=0.9, kind=KIND_PEAK):
        self.sample_rate = sample_rate
        self.freq = freq
        self.gain_db = gain_db
        self.q = q
        self.kind = kind
        self.b = [1.0, 0.0, 0.0]
        self.a = [1.0, 0.0, 0.0]
        self.zi = np.zeros(2)
        self._design()

    def _design(self):
        sr = self.sample_rate
        freq = min(max(self.freq, 20.0), sr / 2 - 100)
        A = 10 ** (self.gain_db / 40.0)
        w0 = 2 * np.pi * freq / sr
        cosw0 = np.cos(w0)
        sinw0 = np.sin(w0)
        alpha = sinw0 / (2 * max(self.q, 0.05))

        if self.kind == self.KIND_PEAK:
            b0 = 1 + alpha * A
            b1 = -2 * cosw0
            b2 = 1 - alpha * A
            a0 = 1 + alpha / A
            a1 = -2 * cosw0
            a2 = 1 - alpha / A
        elif self.kind == self.KIND_LOWSHELF:
            sqrtA = np.sqrt(A)
            b0 = A * ((A + 1) - (A - 1) * cosw0 + 2 * sqrtA * alpha)
            b1 = 2 * A * ((A - 1) - (A + 1) * cosw0)
            b2 = A * ((A + 1) - (A - 1) * cosw0 - 2 * sqrtA * alpha)
            a0 = (A + 1) + (A - 1) * cosw0 + 2 * sqrtA * alpha
            a1 = -2 * ((A - 1) + (A + 1) * cosw0)
            a2 = (A + 1) + (A - 1) * cosw0 - 2 * sqrtA * alpha
        else:  # high shelf
            sqrtA = np.sqrt(A)
            b0 = A * ((A + 1) + (A - 1) * cosw0 + 2 * sqrtA * alpha)
            b1 = -2 * A * ((A - 1) + (A + 1) * cosw0)
            b2 = A * ((A + 1) + (A - 1) * cosw0 - 2 * sqrtA * alpha)
            a0 = (A + 1) - (A - 1) * cosw0 + 2 * sqrtA * alpha
            a1 = 2 * ((A - 1) - (A + 1) * cosw0)
            a2 = (A + 1) - (A - 1) * cosw0 - 2 * sqrtA * alpha

        self.b = [b0 / a0, b1 / a0, b2 / a0]
        self.a = [1.0, a1 / a0, a2 / a0]

    def set_gain(self, gain_db):
        self.gain_db = gain_db
        self._design()

    def set_freq(self, freq):
        self.freq = freq
        self._design()

    def process(self, x):
        if abs(self.gain_db) < 0.001:
            return x
        y, self.zi = lfilter(self.b, self.a, x, zi=self.zi)
        return y.astype(np.float32)

    def reset(self):
        self.zi = np.zeros(2)


# Standard 5-band "total equalizer" layout, mirrors a typical studio graphic EQ
DEFAULT_EQ_BANDS = [
    (60,    EQBand.KIND_LOWSHELF),
    (250,   EQBand.KIND_PEAK),
    (1000,  EQBand.KIND_PEAK),
    (4000,  EQBand.KIND_PEAK),
    (12000, EQBand.KIND_HIGHSHELF),
]


class Equalizer:
    """A full multi-band equalizer made of cascaded EQBand biquads."""

    def __init__(self, sample_rate, layout=None):
        layout = layout or DEFAULT_EQ_BANDS
        self.sample_rate = sample_rate
        self.bands = [EQBand(sample_rate, f, 0.0, 0.9, k) for f, k in layout]
        self.enabled = True

    def process(self, x):
        if not self.enabled:
            return x
        for band in self.bands:
            x = band.process(x)
        return x

    def to_dict(self):
        return {
            "enabled": self.enabled,
            "bands": [{"freq": b.freq, "gain_db": b.gain_db, "q": b.q, "kind": b.kind} for b in self.bands],
        }

    def from_dict(self, d):
        self.enabled = d.get("enabled", True)
        for band, bd in zip(self.bands, d.get("bands", [])):
            band.freq = bd.get("freq", band.freq)
            band.gain_db = bd.get("gain_db", 0.0)
            band.q = bd.get("q", band.q)
            band._design()


# --------------------------------------------------------------------------- #
# Feedback delay / echo
# --------------------------------------------------------------------------- #
class Delay:
    def __init__(self, sample_rate, time_sec=0.35, feedback=0.35, mix=0.25, max_seconds=3.0):
        self.sample_rate = sample_rate
        self.enabled = False
        self.time_sec = time_sec
        self.feedback = feedback
        self.mix = mix
        self._buf = np.zeros(int(max_seconds * sample_rate), dtype=np.float32)
        self._write = 0

    def process(self, x):
        if not self.enabled:
            return x
        n = len(x)
        buf = self._buf
        blen = len(buf)
        delay_samples = int(self.time_sec * self.sample_rate)
        delay_samples = max(1, min(delay_samples, blen - 1))
        out = np.empty(n, dtype=np.float32)
        w = self._write
        fb = self.feedback
        mix = self.mix
        for i in range(n):
            read_idx = (w - delay_samples) % blen
            delayed = buf[read_idx]
            out[i] = x[i] + delayed * mix
            buf[w] = x[i] + delayed * fb
            w = (w + 1) % blen
        self._write = w
        return out

    def to_dict(self):
        return {"enabled": self.enabled, "time_sec": self.time_sec, "feedback": self.feedback, "mix": self.mix}

    def from_dict(self, d):
        self.enabled = d.get("enabled", False)
        self.time_sec = d.get("time_sec", self.time_sec)
        self.feedback = d.get("feedback", self.feedback)
        self.mix = d.get("mix", self.mix)


# --------------------------------------------------------------------------- #
# Schroeder-style reverb (4 parallel combs -> 2 series allpass)
# --------------------------------------------------------------------------- #
class _Comb:
    def __init__(self, delay_len, feedback):
        self.buf = np.zeros(delay_len, dtype=np.float32)
        self.idx = 0
        self.feedback = feedback

    def process_sample(self, x):
        out = self.buf[self.idx]
        self.buf[self.idx] = x + out * self.feedback
        self.idx = (self.idx + 1) % len(self.buf)
        return out


class _AllPass:
    def __init__(self, delay_len, gain=0.5):
        self.buf = np.zeros(delay_len, dtype=np.float32)
        self.idx = 0
        self.gain = gain

    def process_sample(self, x):
        buffered = self.buf[self.idx]
        out = -x * self.gain + buffered
        self.buf[self.idx] = x + buffered * self.gain
        self.idx = (self.idx + 1) % len(self.buf)
        return out


class Reverb:
    COMB_TUNINGS_MS = [29.7, 37.1, 41.1, 43.7]
    ALLPASS_TUNINGS_MS = [5.0, 1.7]

    def __init__(self, sample_rate, room_size=0.6, damping=0.3, mix=0.25):
        self.sample_rate = sample_rate
        self.enabled = False
        self.room_size = room_size
        self.mix = mix
        self.damping = damping
        self._build()

    def _build(self):
        sr = self.sample_rate
        fb = 0.6 + self.room_size * 0.38  # 0.6 .. 0.98
        self.combs = [_Comb(max(2, int(sr * ms / 1000.0)), fb) for ms in self.COMB_TUNINGS_MS]
        self.allpasses = [_AllPass(max(2, int(sr * ms / 1000.0)), 0.5) for ms in self.ALLPASS_TUNINGS_MS]
        self._lp_state = 0.0

    def set_room_size(self, val):
        self.room_size = val
        self._build()

    def process(self, x):
        if not self.enabled:
            return x
        n = len(x)
        out = np.empty(n, dtype=np.float32)
        damp = self.damping
        lp = self._lp_state
        for i in range(n):
            s = x[i]
            # simple damping low-pass feeding the comb network for a darker tail
            lp = lp + damp * (s - lp)
            wet = 0.0
            for c in self.combs:
                wet += c.process_sample(lp)
            wet *= 0.25
            for ap in self.allpasses:
                wet = ap.process_sample(wet)
            out[i] = s + wet * self.mix
        self._lp_state = lp
        return out

    def to_dict(self):
        return {"enabled": self.enabled, "room_size": self.room_size, "damping": self.damping, "mix": self.mix}

    def from_dict(self, d):
        self.enabled = d.get("enabled", False)
        self.room_size = d.get("room_size", self.room_size)
        self.damping = d.get("damping", self.damping)
        self.mix = d.get("mix", self.mix)
        self._build()


# --------------------------------------------------------------------------- #
# Soft-clip distortion / saturation
# --------------------------------------------------------------------------- #
class Distortion:
    def __init__(self, drive=1.0, mix=1.0):
        self.enabled = False
        self.drive = drive
        self.mix = mix

    def process(self, x):
        if not self.enabled:
            return x
        amt = 1.0 + self.drive * 9.0
        wet = np.tanh(x * amt) / np.tanh(amt)
        return (x * (1 - self.mix) + wet * self.mix).astype(np.float32)

    def to_dict(self):
        return {"enabled": self.enabled, "drive": self.drive, "mix": self.mix}

    def from_dict(self, d):
        self.enabled = d.get("enabled", False)
        self.drive = d.get("drive", self.drive)
        self.mix = d.get("mix", self.mix)


# --------------------------------------------------------------------------- #
# Dynamics compressor (RMS envelope follower + soft-knee gain reduction)
# --------------------------------------------------------------------------- #
class Compressor:
    def __init__(self, sample_rate, threshold_db=-18.0, ratio=3.0, attack_ms=8.0,
                 release_ms=120.0, makeup_db=0.0):
        self.sample_rate = sample_rate
        self.enabled = False
        self.threshold_db = threshold_db
        self.ratio = ratio
        self.attack_ms = attack_ms
        self.release_ms = release_ms
        self.makeup_db = makeup_db
        self._env = 1e-6

    def process(self, x):
        if not self.enabled:
            return x
        sr = self.sample_rate
        atk = np.exp(-1.0 / (0.001 * self.attack_ms * sr + 1))
        rel = np.exp(-1.0 / (0.001 * self.release_ms * sr + 1))
        thresh = 10 ** (self.threshold_db / 20.0)
        makeup = 10 ** (self.makeup_db / 20.0)
        out = np.empty_like(x)
        env = self._env
        for i in range(len(x)):
            rect = abs(x[i])
            coeff = atk if rect > env else rel
            env = coeff * env + (1 - coeff) * rect
            if env > thresh and env > 1e-9:
                over_db = 20 * np.log10(env / thresh)
                reduction_db = over_db * (1 - 1.0 / self.ratio)
                gain = 10 ** (-reduction_db / 20.0)
            else:
                gain = 1.0
            out[i] = x[i] * gain * makeup
        self._env = env
        return out.astype(np.float32)

    def to_dict(self):
        return {
            "enabled": self.enabled, "threshold_db": self.threshold_db, "ratio": self.ratio,
            "attack_ms": self.attack_ms, "release_ms": self.release_ms, "makeup_db": self.makeup_db,
        }

    def from_dict(self, d):
        self.enabled = d.get("enabled", False)
        self.threshold_db = d.get("threshold_db", self.threshold_db)
        self.ratio = d.get("ratio", self.ratio)
        self.attack_ms = d.get("attack_ms", self.attack_ms)
        self.release_ms = d.get("release_ms", self.release_ms)
        self.makeup_db = d.get("makeup_db", self.makeup_db)


# --------------------------------------------------------------------------- #
# Per-track effects chain: EQ -> Compressor -> Distortion -> Delay -> Reverb
# --------------------------------------------------------------------------- #
class EffectsChain:
    def __init__(self, sample_rate):
        self.sample_rate = sample_rate
        self.eq = Equalizer(sample_rate)
        self.compressor = Compressor(sample_rate)
        self.distortion = Distortion()
        self.delay = Delay(sample_rate)
        self.reverb = Reverb(sample_rate)

    def process(self, x):
        x = self.eq.process(x)
        x = self.compressor.process(x)
        x = self.distortion.process(x)
        x = self.delay.process(x)
        x = self.reverb.process(x)
        return x

    def clone(self):
        """Return a fresh chain with identical parameters but empty filter memory,
        used for offline (non-realtime) mixdown rendering."""
        c = EffectsChain(self.sample_rate)
        c.from_dict(self.to_dict())
        return c

    def to_dict(self):
        return {
            "eq": self.eq.to_dict(),
            "compressor": self.compressor.to_dict(),
            "distortion": self.distortion.to_dict(),
            "delay": self.delay.to_dict(),
            "reverb": self.reverb.to_dict(),
        }

    def from_dict(self, d):
        if "eq" in d:
            self.eq.from_dict(d["eq"])
        if "compressor" in d:
            self.compressor.from_dict(d["compressor"])
        if "distortion" in d:
            self.distortion.from_dict(d["distortion"])
        if "delay" in d:
            self.delay.from_dict(d["delay"])
        if "reverb" in d:
            self.reverb.from_dict(d["reverb"])
