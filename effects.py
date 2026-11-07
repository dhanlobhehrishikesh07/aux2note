"""
effects.py
Real-time-safe DSP building blocks used by every track and by the master bus.

All effects are *stateful* (they carry filter memory / delay lines between
calls) so they can be fed one audio block at a time from the sounddevice
callback without clicks or discontinuities.
"""

import numpy as np
from scipy.signal import lfilter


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
# Circular-buffer helpers (slice reads / writes, no per-sample Python loop)
# --------------------------------------------------------------------------- #
def _circ_read(buf, start, n):
    """Return a COPY of n samples starting at `start`, wrapping at len(buf)."""
    end = start + n
    if end <= len(buf):
        return buf[start:end].copy()
    k = len(buf) - start
    out = np.empty(n, dtype=buf.dtype)
    out[:k] = buf[start:]
    out[k:] = buf[:end - len(buf)]
    return out


def _circ_write(buf, start, data):
    n = len(data)
    end = start + n
    if end <= len(buf):
        buf[start:end] = data
        return
    k = len(buf) - start
    buf[start:] = data[:k]
    buf[:end - len(buf)] = data[k:]


# --------------------------------------------------------------------------- #
# Feedback delay / echo (vectorized)
# --------------------------------------------------------------------------- #
class Delay:
    MAX_FEEDBACK = 0.98          # safety clamp so extreme settings cannot blow up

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
        d = int(self.time_sec * self.sample_rate)
        d = max(1, min(d, blen - 1))
        fb = min(max(self.feedback, 0.0), self.MAX_FEEDBACK)
        mix = self.mix
        out = np.empty(n, dtype=np.float32)
        w = self._write
        # A chunk may be as long as the delay: inside one chunk the samples we
        # read were all written before it started, so slices are exact.
        pos = 0
        while pos < n:
            m = min(d, n - pos)
            xs = x[pos:pos + m]
            delayed = _circ_read(buf, (w - d) % blen, m)
            out[pos:pos + m] = xs + delayed * mix
            _circ_write(buf, w, xs + delayed * fb)
            w = (w + m) % blen
            pos += m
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
# Schroeder-style reverb (4 parallel combs -> 2 series allpass), vectorized
# --------------------------------------------------------------------------- #
class _Comb:
    def __init__(self, delay_len, feedback):
        self.buf = np.zeros(delay_len, dtype=np.float32)
        self.idx = 0
        self.feedback = feedback

    def process_chunk(self, x):
        """x is at most len(buf) samples long."""
        i, n = self.idx, len(x)
        out = _circ_read(self.buf, i, n)
        _circ_write(self.buf, i, x + out * self.feedback)
        self.idx = (i + n) % len(self.buf)
        return out


class _AllPass:
    def __init__(self, delay_len, gain=0.5):
        self.buf = np.zeros(delay_len, dtype=np.float32)
        self.idx = 0
        self.gain = gain

    def process_chunk(self, x):
        i, n = self.idx, len(x)
        buffered = _circ_read(self.buf, i, n)
        _circ_write(self.buf, i, x + buffered * self.gain)
        self.idx = (i + n) % len(self.buf)
        return buffered - x * self.gain

    def process_all(self, x):
        """Whole block, in chunks no longer than this all-pass's own delay line."""
        n, step = len(x), len(self.buf)
        if n <= step:
            return self.process_chunk(x)
        out = np.empty(n, dtype=np.float32)
        for pos in range(0, n, step):
            seg = x[pos:pos + step]
            out[pos:pos + len(seg)] = self.process_chunk(seg)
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
        self._fb_dirty = False
        self._build()

    @staticmethod
    def _feedback_for(room_size):
        return 0.6 + min(max(room_size, 0.0), 1.0) * 0.38      # 0.6 .. 0.98

    def _build(self):
        """Allocate the delay lines. Only called at start-up and by reset();
        a UI change never calls it, so a tail is never wiped."""
        sr = self.sample_rate
        fb = self._feedback_for(self.room_size)
        self.combs = [_Comb(max(2, int(sr * ms / 1000.0)), fb) for ms in self.COMB_TUNINGS_MS]
        self.allpasses = [_AllPass(max(2, int(sr * ms / 1000.0)), 0.5) for ms in self.ALLPASS_TUNINGS_MS]
        self._chunk = min(len(l.buf) for l in self.combs + self.allpasses)
        self._comb_chunk = min(len(c.buf) for c in self.combs)   # combs are long (>1400 samples)
        self._lp_state = 0.0

    def reset(self):
        self._build()

    def set_room_size(self, val):
        """UI thread. Only a float and a flag change; the audio thread picks the
        new comb feedback up at the start of its next block (buffers are kept)."""
        self.room_size = val
        self._fb_dirty = True

    def _apply_pending(self):
        self._fb_dirty = False                      # clear first, then read
        fb = self._feedback_for(self.room_size)
        for c in self.combs:
            c.feedback = fb

    def process(self, x):
        if not self.enabled:
            return x
        if self._fb_dirty:
            self._apply_pending()
        n = len(x)
        d = min(max(self.damping, 0.0), 1.0)
        # damping low-pass: y[i] = y[i-1] + d*(x[i]-y[i-1])
        if d >= 1.0:
            lp = x.astype(np.float64)
        else:
            lp, _ = lfilter([d], [1.0, -(1.0 - d)], x, zi=[(1.0 - d) * self._lp_state])
        self._lp_state = float(lp[-1])
        lp = lp.astype(np.float32)
        mix = self.mix
        # Stage by stage over the whole block. Each stage is causal and only
        # limited by its own delay length, so this gives the same samples as
        # the old "all stages per 81-sample chunk" loop with far fewer Python calls.
        cstep = self._comb_chunk
        if n <= cstep:
            wet = self.combs[0].process_chunk(lp)
            for c in self.combs[1:]:
                wet = wet + c.process_chunk(lp)
            wet = wet * 0.25
        else:
            wet = np.empty(n, dtype=np.float32)
            for pos in range(0, n, cstep):
                ls = lp[pos:pos + cstep]
                w = self.combs[0].process_chunk(ls)
                for c in self.combs[1:]:
                    w = w + c.process_chunk(ls)
                wet[pos:pos + len(ls)] = w * 0.25
        for ap in self.allpasses:
            wet = ap.process_all(wet)
        return x + wet * mix

    def to_dict(self):
        return {"enabled": self.enabled, "room_size": self.room_size, "damping": self.damping, "mix": self.mix}

    def from_dict(self, d):
        self.enabled = d.get("enabled", False)
        self.room_size = d.get("room_size", self.room_size)
        self.damping = d.get("damping", self.damping)
        self.mix = d.get("mix", self.mix)
        self._fb_dirty = True                       # no rebuild, tail is kept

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
# Dynamics compressor (vectorized envelope follower + soft-knee gain reduction)
# --------------------------------------------------------------------------- #
class Compressor:
    """Same maths as v1.1. The envelope follower is
        env[i] = c[i]*env[i-1] + (1-c[i])*|x[i]|,  c = attack if |x|>env else release
    which depends on its own past, so a plain Python loop was needed. Here the
    attack/release choice c[i] is first estimated for the whole block, then the
    recurrence for that c is solved in closed form with cumprod/cumsum, and the
    choice is refined (REFINE passes). Because env moves only ~0.3% per sample,
    the estimate is almost always already right; the golden test confirms it."""
    CHUNK = 256      # keeps cumprod far from float64 underflow
    REFINE = 1       # was 2; measured max error vs the v1.1 reference stays below -99 dBFS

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

    def _follow(self, rect, env0, atk, rel):
        """Envelope for one chunk (float64 in, float64 out)."""
        env = np.full(len(rect), env0)
        prev = env
        for _ in range(self.REFINE + 1):
            c = np.where(rect > prev, atk, rel)
            p = np.cumprod(c)
            env = p * (env0 + np.cumsum((1.0 - c) * rect / p))
            prev = np.empty_like(env)
            prev[0] = env0
            prev[1:] = env[:-1]
        return env

    def process(self, x):
        if not self.enabled:
            return x
        sr = self.sample_rate
        atk = np.exp(-1.0 / (0.001 * max(self.attack_ms, 0.0) * sr + 1))
        rel = np.exp(-1.0 / (0.001 * max(self.release_ms, 0.0) * sr + 1))
        rect = np.abs(x).astype(np.float64)
        n = len(rect)
        if n <= self.CHUNK:
            env_arr = self._follow(rect, self._env, atk, rel)
        else:
            env_arr = np.empty(n, dtype=np.float64)
            e = self._env
            for s in range(0, n, self.CHUNK):
                seg = self._follow(rect[s:s + self.CHUNK], e, atk, rel)
                env_arr[s:s + len(seg)] = seg
                e = float(seg[-1])
        self._env = float(env_arr[-1])
        thresh = 10 ** (self.threshold_db / 20.0)
        makeup = 10 ** (self.makeup_db / 20.0)
        k = 1.0 - 1.0 / max(self.ratio, 1.0)       # 0 .. 1  (ratio < 1 would expand)
        over = np.maximum(env_arr, thresh) / thresh
        gain = np.where(env_arr > 1e-9, over ** (-k), 1.0)
        return (x * (gain * makeup)).astype(np.float32)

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


# --------------------------------------------------------------------------- #
# Quick benchmark (used by tools/dsp_bench.py and the FX dialog cost labels)
# --------------------------------------------------------------------------- #
def benchmark_costs(sample_rate=48000, block=64, reps=300):
    """Cost of each effect (and of the whole chain with everything on) as a
    percent of one audio block's duration. Takes well under a second."""
    import time
    rs = np.random.RandomState(0)
    x = (0.3 * rs.randn(block)).astype(np.float32)
    budget = block / float(sample_rate)

    def cost(chain):
        for _ in range(20):                       # warm-up
            chain.process(x)
        best = float("inf")
        for _ in range(3):                        # best of 3 rejects OS hiccups
            t0 = time.perf_counter()
            for _ in range(reps):
                chain.process(x)
            best = min(best, (time.perf_counter() - t0) / reps)
        return 100.0 * best / budget

    def chain_with(**on):
        c = EffectsChain(sample_rate)
        for name in on:
            if name == "eq":
                for b in c.eq.bands:
                    b.set_gain(3.0)
            else:
                getattr(c, name).enabled = True
        return c

    out = {}
    for label, key in (("EQ (5 band)", "eq"), ("Compressor", "compressor"),
                       ("Distortion", "distortion"), ("Delay", "delay"), ("Reverb", "reverb")):
        out[label] = cost(chain_with(**{key: True}))
    out["ALL (chain)"] = cost(chain_with(eq=1, compressor=1, distortion=1, delay=1, reverb=1))
    return out
