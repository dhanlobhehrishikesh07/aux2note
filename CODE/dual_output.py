"""
dual_output.py  (Live Looper Pro v2.0, Desk Hex 6.1.2 — v072)

Secondary 2-channel USB output bridge for the 6.1.2 dome setup:
  * Primary (6ch master clock): Speakers (Realtek(R) Audio)
      FL, FR (Pink  -> ch 2,3 via dh_column_map="2,3,0,1,4,5")
      SL, SR (Green -> ch 0,1)
      RL, RR (Blue  -> ch 4,5)
  * Secondary (2ch USB slave clock): Headphones (AB17X USB Audio)
      Altec Lansing VS4121 2.1 -> TL, TR (overhead +45 deg) + floor subwoofer (.1)

Key guarantees:
  * Subwoofer bass (<= sub_xover_hz, default 80 Hz LR4) is tapped ONLY from the
    6 ear-level speakers (FL..RR) and sent ONLY to the Altec Lansing VS4121 via
    the AB17X USB Audio dongle. The 6 Chandan 555A ear-level speakers stay 100%
    unfiltered full-range.
  * PI-controlled 4-point Lagrange-3 cubic fractional resampling ring buffer
    (kp=8e-7, ki=3e-8, err_tau=2.0 s, ~106 dB SNR at 1 kHz / 48 kHz) eliminates
    clock drift between the Realtek crystal and the USB dongle crystal.
  * Live drift telemetry exposed via `.stats()` (`ppm`, `ms_per_min`, `ratio`,
    `fill_ms`, `underruns`, `overruns`).
"""

import math
import time
from typing import Dict, Optional

import numpy as np


class _BiquadMono:
    """Direct Form II Transposed biquad in float64 (zero allocation)."""

    def __init__(self):
        self.b0 = 1.0
        self.b1 = 0.0
        self.b2 = 0.0
        self.a1 = 0.0
        self.a2 = 0.0
        self.z1 = 0.0
        self.z2 = 0.0

    def set_butterworth_lp(self, fc_hz: float, sr: float, q: float = 0.7071067811865476):
        fc = max(15.0, min(float(fc_hz), 0.45 * float(sr)))
        w0 = 2.0 * math.pi * fc / float(sr)
        cw = math.cos(w0)
        alpha = math.sin(w0) / (2.0 * float(q))
        a0 = 1.0 + alpha
        self.b0 = (1.0 - cw) * 0.5 / a0
        self.b1 = (1.0 - cw) / a0
        self.b2 = (1.0 - cw) * 0.5 / a0
        self.a1 = (-2.0 * cw) / a0
        self.a2 = (1.0 - alpha) / a0

    def reset(self):
        self.z1 = 0.0
        self.z2 = 0.0

    def process_block(self, x: np.ndarray, out: np.ndarray):
        b0, b1, b2, a1, a2 = self.b0, self.b1, self.b2, self.a1, self.a2
        z1, z2 = self.z1, self.z2
        for i in range(len(x)):
            xi = float(x[i])
            yi = b0 * xi + z1
            z1 = b1 * xi - a1 * yi + z2
            z2 = b2 * xi - a2 * yi
            out[i] = yi
        self.z1 = z1 if abs(z1) > 1e-24 else 0.0
        self.z2 = z2 if abs(z2) > 1e-24 else 0.0


class LR4SubTap:
    """4th-order Linkwitz-Riley (-24 dB/oct, -6 dB at fc) mono bass-sum tap.

    Sums the 6 ear-level speakers (FL..RR), low-passes at `fc_hz` (default 80 Hz),
    and returns the mono sub signal to be added ONLY to the secondary USB output
    (Altec Lansing VS4121 2.1 floor subwoofer).
    """

    def __init__(self, fc_hz: float = 80.0, sample_rate: float = 48000.0, max_block: int = 4096):
        self.sr = float(sample_rate)
        self.fc_hz = float(fc_hz)
        self._s1 = _BiquadMono()
        self._s2 = _BiquadMono()
        self._mono = np.zeros(max_block, dtype=np.float64)
        self._tmp = np.zeros(max_block, dtype=np.float64)
        self._out = np.zeros(max_block, dtype=np.float64)
        self.set_cutoff(fc_hz)

    def set_cutoff(self, fc_hz: float):
        fc = max(30.0, min(float(fc_hz), 200.0))
        if abs(fc - self.fc_hz) > 0.05 or self._s1.b0 == 1.0:
            self.fc_hz = fc
            self._s1.set_butterworth_lp(fc, self.sr)
            self._s2.set_butterworth_lp(fc, self.sr)

    def reset(self):
        self._s1.reset()
        self._s2.reset()

    def process_ear_level(self, ear_level_6ch: np.ndarray, frames: int) -> np.ndarray:
        """Read `ear_level_6ch[:frames, :6]` (read-only!) and return `sub[:frames]` (float64)."""
        n = int(frames)
        if n > len(self._mono):
            self._mono = np.zeros(n, dtype=np.float64)
            self._tmp = np.zeros(n, dtype=np.float64)
            self._out = np.zeros(n, dtype=np.float64)
        mono = self._mono[:n]
        tmp = self._tmp[:n]
        out = self._out[:n]
        # Average of the 6 ear-level speakers (never modifies ear_level_6ch)
        np.sum(ear_level_6ch[:n, :6], axis=1, out=mono)
        np.multiply(mono, 1.0 / 6.0, out=mono)
        self._s1.process_block(mono, tmp)
        self._s2.process_block(tmp, out)
        return out


class DriftCompensatedRing:
    """Single-producer / single-consumer stereo ring with PI-controlled Lagrange-3 ASRC."""

    def __init__(
        self,
        sample_rate: float = 48000.0,
        target_ms: float = 48.0,
        capacity_ms: float = 280.0,
        kp: float = 8.0e-7,
        ki: float = 3.0e-8,
        err_tau_s: float = 2.0,
        max_ppm: float = 5000.0,
    ):
        self.sr = float(sample_rate)
        self.target_frames = max(256.0, float(target_ms) * self.sr / 1000.0)
        cap = max(int(self.target_frames * 4), int(round(capacity_ms * self.sr / 1000.0)))
        self.cap = cap
        self._buf = np.zeros((cap, 2), dtype=np.float32)
        self._w = 0
        self._r = 0.0
        self._primed = False
        self.kp = float(kp)
        self.ki = float(ki)
        self.err_tau_s = float(err_tau_s)
        self.max_delta = float(max_ppm) * 1e-6
        self._integrator = 0.0
        self._err_ema = 0.0
        self._ratio = 1.0
        self._ratio_ema = 1.0
        self.pushed_frames = 0
        self.pulled_frames = 0
        self.underruns = 0
        self.overruns = 0
        self._t0 = None
        self._last_fill = 0.0

    def reset(self):
        self._buf.fill(0.0)
        self._w = 0
        self._r = 0.0
        self._primed = False
        self._integrator = 0.0
        self._err_ema = 0.0
        self._ratio = 1.0
        self._ratio_ema = 1.0
        self._t0 = None
        self._last_fill = 0.0

    def prime_silence(self):
        """Pre-fill `target_frames` of silence so consumer starts immediately without stall."""
        self._buf.fill(0.0)
        self._w = int(round(self.target_frames))
        self._r = 0.0
        self._primed = True
        self._last_fill = float(self._w)

    def push(self, block_2ch: np.ndarray, frames: Optional[int] = None):
        n = int(block_2ch.shape[0] if frames is None else frames)
        if n <= 0:
            return
        if self._t0 is None:
            self._t0 = time.perf_counter()
        w = self._w
        cap = self.cap
        avail = w - self._r
        if self._primed and (avail + n) >= (cap - 64):
            self.overruns += 1
            self._r = float(w) - self.target_frames
            self._integrator *= 0.5
        elif self._primed and avail < -float(self.cap // 2):
            self._r = float(w) - self.target_frames
        pos = w % cap
        first = min(n, cap - pos)
        self._buf[pos:pos + first] = block_2ch[:first]
        if first < n:
            rem = n - first
            self._buf[:rem] = block_2ch[first:n]
        self._w = w + n
        self.pushed_frames += n
        if not self._primed and (self._w - self._r) >= self.target_frames:
            self._r = float(self._w) - self.target_frames
            self._primed = True

    def pull(self, out_2ch: np.ndarray, frames: int):
        n = int(frames)
        if n <= 0:
            return
        out = out_2ch[:n]
        if not self._primed:
            out.fill(0.0)
            return
        w = self._w
        r = self._r
        avail = float(w) - r
        self._last_fill = avail
        need_min = (n * (1.0 + self.max_delta)) + 4.0
        if avail < need_min:
            self.underruns += 1
            out.fill(0.0)
            self._primed = False
            self._r = max(0.0, float(w) - self.target_frames)
            return
        err = avail - self.target_frames
        dt_block = n / self.sr
        alpha_err = min(1.0, dt_block / max(self.err_tau_s, dt_block))
        self._err_ema = (1.0 - alpha_err) * self._err_ema + alpha_err * err
        self._integrator += err * dt_block
        max_int = self.max_delta / max(self.ki, 1e-12)
        self._integrator = max(-max_int, min(max_int, self._integrator))
        delta = self.kp * self._err_ema + self.ki * self._integrator
        delta = max(-self.max_delta, min(self.max_delta, delta))
        ratio = 1.0 + delta
        self._ratio = ratio
        self._ratio_ema = 0.99 * self._ratio_ema + 0.01 * ratio

        cap = self.cap
        buf = self._buf
        pos_arr = r + np.arange(n, dtype=np.float64) * ratio
        i0 = np.floor(pos_arr).astype(np.int64)
        mu = (pos_arr - i0).astype(np.float32)
        y0 = buf[(i0 - 1) % cap]
        y1 = buf[i0 % cap]
        y2 = buf[(i0 + 1) % cap]
        y3 = buf[(i0 + 2) % cap]
        m = mu[:, None]
        w0 = -m * (m - 1.0) * (m - 2.0) * (1.0 / 6.0)
        w1 = (m + 1.0) * (m - 1.0) * (m - 2.0) * 0.5
        w2 = -(m + 1.0) * m * (m - 2.0) * 0.5
        w3 = (m + 1.0) * m * (m - 1.0) * (1.0 / 6.0)
        np.copyto(out, w0 * y0 + w1 * y1 + w2 * y2 + w3 * y3)
        self._r = r + n * ratio
        self.pulled_frames += n

    def stats(self) -> Dict[str, float]:
        fill_ms = (self._last_fill / self.sr) * 1000.0 if self.sr > 0 else 0.0
        target_ms = (self.target_frames / self.sr) * 1000.0 if self.sr > 0 else 0.0
        return {
            "ratio": float(self._ratio_ema),
            "ppm": float((self._ratio_ema - 1.0) * 1e6),
            "ms_per_min": float((self._ratio_ema - 1.0) * 60000.0),
            "fill_ms": float(fill_ms),
            "target_ms": float(target_ms),
            "underruns": int(self.underruns),
            "overruns": int(self.overruns),
            "primed": bool(self._primed),
        }


class DualOutputBridge:
    """Owns the secondary 2-channel `sounddevice.OutputStream` (AB17X USB Audio)."""

    def __init__(self, device_id: int, sample_rate: int = 48000, block_size: int = 256):
        self.device_id = int(device_id)
        self.sample_rate = int(sample_rate)
        self.block_size = int(block_size)
        self.ring = DriftCompensatedRing(sample_rate=float(sample_rate), target_ms=48.0, capacity_ms=280.0)
        self._stream = None
        self.is_active = False

    def start(self, sd_module):
        self.stop()
        self.ring.reset()
        self.ring.prime_silence()
        self._stream = sd_module.OutputStream(
            device=self.device_id,
            samplerate=self.sample_rate,
            blocksize=self.block_size,
            channels=2,
            dtype="float32",
            callback=self._callback,
        )
        self._stream.start()
        self.is_active = True

    def _callback(self, outdata, frames, time_info, status):
        self.ring.pull(outdata, frames)

    def push(self, stereo_block: np.ndarray, frames: Optional[int] = None):
        if self.is_active:
            self.ring.push(stereo_block, frames=frames)

    def stop(self):
        self.is_active = False
        st = self._stream
        self._stream = None
        if st is not None:
            try:
                st.stop()
                st.close()
            except Exception:
                pass

    def stats(self) -> Dict[str, float]:
        s = self.ring.stats()
        s["device_id"] = self.device_id
        s["active"] = bool(self.is_active)
        return s


def drift_analysis(bridge_stats: Optional[Dict[str, float]], primary_measured_sr: Optional[float] = None, nominal_sr: float = 48000.0) -> Dict[str, object]:
    """Summarize Realtek <-> USB dongle clock drift, compensation ratio, and lock status."""
    if not bridge_stats:
        return {"status": "IDLE", "usb_ppm": 0.0, "usb_ms_per_min": 0.0, "rel_ppm": 0.0, "fill_ms": 0.0, "xruns": 0}
    usb_ppm = float(bridge_stats.get("ppm", 0.0))
    usb_ms_min = float(bridge_stats.get("ms_per_min", 0.0))
    prim_ppm = ((float(primary_measured_sr) - nominal_sr) / nominal_sr * 1e6) if primary_measured_sr else 0.0
    rel_ppm = usb_ppm - prim_ppm
    xruns = int(bridge_stats.get("underruns", 0)) + int(bridge_stats.get("overruns", 0))
    primed = bool(bridge_stats.get("primed", False))
    status = "LOCKED" if (primed and xruns == 0) else ("PRIMING" if not primed else f"XRUNS({xruns})")
    return {
        "status": status,
        "primary_ppm": round(prim_ppm, 1),
        "usb_ppm": round(usb_ppm, 1),
        "rel_ppm": round(rel_ppm, 1),
        "usb_ms_per_min": round(usb_ms_min, 2),
        "fill_ms": round(float(bridge_stats.get("fill_ms", 0.0)), 1),
        "xruns": xruns,
    }
