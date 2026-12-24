"""
dual_output.py  (Live Looper Pro v2.0, PLAN_612 Full Integration)

Secondary 2-channel USB output bridge for the 6.1.2 dome setup:
  * Strict lock-free SPSC `DriftCompensatedRing` + preallocated Lagrange-3 ASRC (C6/C7)
  * C-speed `LR4SubTap` (`scipy.signal.sosfilt`) with power/mean law & polarity (P07/P09b)
  * Preallocated 6-channel `EarAlignmentDelay` (C1/C18/P05a)
  * Explicit low-latency stream open, rate check (C17), and unplug watchdog (P02b)
"""

import math
import time
from typing import Any, Callable, Dict, Optional

import numpy as np
from scipy import signal as sps

from drift_sync import DriftEstimator, STATE_ACQUIRE, STATE_HOLD, STATE_LOCKED, STATE_LOST

DEFAULT_TARGET_MS = 36.0


def lr4_group_delay_ms(fc_hz: float) -> float:
    """Exact crossover group delay (ms) of a 4th-order Linkwitz-Riley LPF at fc_hz (~5.69 ms @ 80 Hz)."""
    fc = max(30.0, min(200.0, float(fc_hz)))
    return (0.455 / fc) * 1000.0
DEFAULT_CAPACITY_MS = 320.0


class _BiquadMono:
    def __init__(self):
        self.b0 = 1.0; self.b1 = self.b2 = self.a1 = self.a2 = self.z1 = self.z2 = 0.0

    def set_butterworth_lp(self, fc_hz: float, sr: float, q: float = 0.7071067811865476):
        fc = max(15.0, min(float(fc_hz), 0.45 * float(sr)))
        w0 = 2.0 * math.pi * fc / float(sr); cw = math.cos(w0); alpha = math.sin(w0) / (2.0 * float(q)); a0 = 1.0 + alpha
        self.b0 = (1.0 - cw) * 0.5 / a0; self.b1 = (1.0 - cw) / a0; self.b2 = (1.0 - cw) * 0.5 / a0
        self.a1 = (-2.0 * cw) / a0; self.a2 = (1.0 - alpha) / a0

    def set_butterworth_hp(self, fc_hz: float, sr: float, q: float = 0.7071067811865476):
        fc = max(15.0, min(float(fc_hz), 0.45 * float(sr)))
        w0 = 2.0 * math.pi * fc / float(sr); cw = math.cos(w0); alpha = math.sin(w0) / (2.0 * float(q)); a0 = 1.0 + alpha
        self.b0 = (1.0 + cw) * 0.5 / a0; self.b1 = -(1.0 + cw) / a0; self.b2 = (1.0 + cw) * 0.5 / a0
        self.a1 = (-2.0 * cw) / a0; self.a2 = (1.0 - alpha) / a0

    def reset(self): self.z1 = self.z2 = 0.0

    def process_block(self, x: np.ndarray, out: np.ndarray):
        b0, b1, b2, a1, a2, z1, z2 = self.b0, self.b1, self.b2, self.a1, self.a2, self.z1, self.z2
        for i in range(len(x)):
            xi = float(x[i]); yi = b0 * xi + z1; z1 = b1 * xi - a1 * yi + z2; z2 = b2 * xi - a2 * yi; out[i] = yi
        self.z1 = z1 if abs(z1) > 1e-24 else 0.0; self.z2 = z2 if abs(z2) > 1e-24 else 0.0


class LR4SubTap:
    """4th-order Linkwitz-Riley (-24 dB/oct, -6 dB at fc) mono bass-sum tap (C-speed sosfilt)."""

    def __init__(self, fc_hz=80.0, sample_rate=48000.0, max_block=4096, sum_mode="power", polarity=1):
        self.sr = float(sample_rate); self.fc_hz = -1.0
        self.sum_mode = "mean" if str(sum_mode).lower() == "mean" else "power"
        self.polarity = -1 if int(polarity) < 0 else 1
        self._sos = np.zeros((2, 6), dtype=np.float64); self._zi = np.zeros((2, 2), dtype=np.float64)
        self._mono = np.zeros(max_block, dtype=np.float64); self._out = np.zeros(max_block, dtype=np.float64)
        self.set_cutoff(fc_hz)

    def set_cutoff(self, fc_hz: float):
        fc = max(30.0, min(float(fc_hz), 200.0))
        if abs(fc - self.fc_hz) > 0.05 or self.fc_hz < 0.0:
            self.fc_hz = fc; b1 = _BiquadMono(); b1.set_butterworth_lp(fc, self.sr)
            row = (b1.b0, b1.b1, b1.b2, 1.0, b1.a1, b1.a2)
            self._sos[0] = row; self._sos[1] = row

    def set_sum_mode(self, mode: str): self.sum_mode = "mean" if str(mode).lower() == "mean" else "power"

    def set_polarity(self, polarity):
        if isinstance(polarity, str):
            self.polarity = -1 if polarity.strip().lower() in ("invert", "inverted", "-1", "-") else 1
        else:
            self.polarity = -1 if int(polarity) < 0 else 1

    def reset(self): self._zi.fill(0.0)

    def process_mono(self, mono_in: np.ndarray, frames: int) -> np.ndarray:
        n = int(frames)
        if n <= 0: return self._out[:0]
        if n > len(self._mono):
            self._mono = np.zeros(n, dtype=np.float64); self._out = np.zeros(n, dtype=np.float64)
        mono = self._mono[:n]; np.copyto(mono, mono_in[:n], casting="unsafe")
        if self.polarity < 0: np.negative(mono, out=mono)
        y, zf = sps.sosfilt(self._sos, mono, zi=self._zi)
        zf[np.abs(zf) < 1e-24] = 0.0; np.copyto(self._zi, zf)
        out = self._out[:n]; np.copyto(out, y); return out

    def process_ear_level(self, ear_level_6ch: np.ndarray, frames: int) -> np.ndarray:
        n = int(frames)
        if n <= 0: return self._out[:0]
        if n > len(self._mono):
            self._mono = np.zeros(n, dtype=np.float64); self._out = np.zeros(n, dtype=np.float64)
        mono = self._mono[:n]
        np.sum(ear_level_6ch[:n, :6], axis=1, out=mono)
        scale = (1.0 / 6.0) if self.sum_mode == "mean" else (1.0 / math.sqrt(6.0))
        if self.polarity < 0: scale = -scale
        np.multiply(mono, scale, out=mono)
        y, zf = sps.sosfilt(self._sos, mono, zi=self._zi)
        zf[np.abs(zf) < 1e-24] = 0.0; np.copyto(self._zi, zf)
        out = self._out[:n]; np.copyto(out, y); return out


class HighPassStereo:
    def __init__(self, fc_hz=120.0, sample_rate=48000.0):
        self.sr = float(sample_rate); self.fc_hz = -1.0
        self._sos = np.zeros((1, 6), dtype=np.float64)
        self._zi_l = np.zeros((1, 2), dtype=np.float64); self._zi_r = np.zeros((1, 2), dtype=np.float64)
        self.set_cutoff(fc_hz)

    def set_cutoff(self, fc_hz: float):
        fc = max(20.0, min(float(fc_hz), 1000.0))
        if abs(fc - self.fc_hz) > 0.05 or self.fc_hz < 0.0:
            self.fc_hz = fc; b = _BiquadMono(); b.set_butterworth_hp(fc, self.sr)
            self._sos[0] = (b.b0, b.b1, b.b2, 1.0, b.a1, b.a2)

    def reset(self): self._zi_l.fill(0.0); self._zi_r.fill(0.0)

    def process(self, xl, xr, ol, or_):
        yl, zfl = sps.sosfilt(self._sos, xl, zi=self._zi_l); yr, zfr = sps.sosfilt(self._sos, xr, zi=self._zi_r)
        zfl[np.abs(zfl) < 1e-24] = 0.0; zfr[np.abs(zfr) < 1e-24] = 0.0
        np.copyto(self._zi_l, zfl); np.copyto(self._zi_r, zfr)
        np.copyto(ol, yl, casting="unsafe"); np.copyto(or_, yr, casting="unsafe")


class EarAlignmentDelay:
    """Preallocated 6-channel circular delay line with click-free crossfade (P05a, C1/C18)."""

    def __init__(self, sample_rate=48000.0, max_ms=200.0, n_channels=6, max_block=4096):
        self.sr = float(sample_rate); self.n_channels = int(n_channels)
        self.max_delay = max(16, int(math.ceil(float(max_ms) * self.sr / 1000.0)))
        self.cap = self.max_delay + max(int(max_block), 4096) + 16
        self._buf = np.zeros((self.cap, self.n_channels), dtype=np.float32)
        self._tmp_old = np.zeros((max(int(max_block), 4096), self.n_channels), dtype=np.float32)
        self._tmp_new = np.zeros((max(int(max_block), 4096), self.n_channels), dtype=np.float32)
        self._w = self._cur_delay = self._prev_delay = self._target_delay = self._xfade_rem = 0
        self._xfade_len = max(32, int(round(0.010 * self.sr)))

    def reset(self):
        self._buf.fill(0.0); self._w = self._xfade_rem = 0
        self._cur_delay = self._prev_delay = self._target_delay

    @property
    def delay_samples(self) -> int: return int(self._target_delay)

    @property
    def delay_ms(self) -> float: return (self._target_delay / self.sr) * 1000.0 if self.sr > 0 else 0.0

    def set_delay_ms(self, delay_ms: float):
        d = min(self.max_delay, int(round(max(0.0, float(delay_ms)) * self.sr / 1000.0)))
        if d != self._target_delay:
            if self._xfade_rem == 0: self._prev_delay = self._cur_delay
            self._target_delay = d; self._xfade_rem = self._xfade_len

    def _write_block(self, ear_block, n):
        cap = self.cap; c = self.n_channels; w = self._w; pos = w % cap; first = min(n, cap - pos)
        self._buf[pos:pos + first] = ear_block[:first, :c]
        if first < n: self._buf[:n - first] = ear_block[first:n, :c]
        self._w = w + n; return self._w

    def _read_delayed(self, out, n, delay_samp, w_end):
        cap = self.cap; start = (w_end - n - delay_samp) % cap; first = min(n, cap - start)
        out[:first] = self._buf[start:start + first]
        if first < n: out[first:n] = self._buf[:n - first]

    def process_inplace(self, ear_block, frames):
        n = int(frames)
        if n <= 0: return
        if self._cur_delay == 0 and self._target_delay == 0 and self._xfade_rem == 0:
            self._write_block(ear_block, n); return
        if n > self._tmp_new.shape[0]:
            self._tmp_old = np.zeros((n, self.n_channels), dtype=np.float32)
            self._tmp_new = np.zeros((n, self.n_channels), dtype=np.float32)
        w_end = self._write_block(ear_block, n); c = self.n_channels
        if self._xfade_rem <= 0:
            self._cur_delay = self._target_delay
            self._read_delayed(self._tmp_new[:n], n, self._cur_delay, w_end)
            np.copyto(ear_block[:n, :c], self._tmp_new[:n])
        else:
            self._read_delayed(self._tmp_old[:n], n, self._prev_delay, w_end)
            self._read_delayed(self._tmp_new[:n], n, self._target_delay, w_end)
            total = float(self._xfade_len); done = total - float(self._xfade_rem); k = min(n, self._xfade_rem)
            for i in range(k):
                a = (done + float(i) + 1.0) / total
                ear_block[i, :c] = (1.0 - a) * self._tmp_old[i] + a * self._tmp_new[i]
            if k < n: ear_block[k:n, :c] = self._tmp_new[k:n]
            self._xfade_rem -= k
            if self._xfade_rem <= 0: self._xfade_rem = 0; self._cur_delay = self._target_delay


class DriftCompensatedRing:
    """Lock-free SPSC stereo ring with preallocated Lagrange-3 ASRC (P03b, C6/C7)."""

    def __init__(self, sample_rate=48000.0, target_ms=DEFAULT_TARGET_MS, capacity_ms=DEFAULT_CAPACITY_MS,
                 kp=8.0e-7, ki=3.0e-8, err_tau_s=2.0, max_ppm=2000.0, max_block=4096, initial_ratio=1.0):
        self.sr = float(sample_rate); self.target_ms = float(target_ms)
        self.target_frames = max(256.0, float(target_ms) * self.sr / 1000.0)
        self.cap = max(int(self.target_frames * 6), int(round(float(capacity_ms) * self.sr / 1000.0)))
        self._buf = np.zeros((self.cap, 2), dtype=np.float32)
        self._w = 0; self._r = 0.0; self._primed = False
        self.kp = float(kp); self.ki = float(ki); self.err_tau_s = float(err_tau_s); self.max_delta = float(max_ppm) * 1e-6
        self.estimator = DriftEstimator(nominal_sr=self.sr, target_ms=self.target_ms, initial_ratio=initial_ratio)
        self._use_estimator = False
        self._alloc_scratch(max(256, int(max_block)))
        self.reset(initial_ratio=initial_ratio)

    def _alloc_scratch(self, n: int):
        self._max_block = n
        self._arange = np.arange(n, dtype=np.float64); self._pos_arr = np.zeros(n, dtype=np.float64)
        self._flr = np.zeros(n, dtype=np.float64); self._i0 = np.zeros(n, dtype=np.int64)
        self._mu = np.zeros(n, dtype=np.float32); self._idx = np.zeros(n, dtype=np.int64)
        self._w0 = np.zeros((n, 1), dtype=np.float32); self._w1 = np.zeros((n, 1), dtype=np.float32)
        self._w2 = np.zeros((n, 1), dtype=np.float32); self._w3 = np.zeros((n, 1), dtype=np.float32)
        self._m1 = np.zeros(n, dtype=np.float32); self._m2 = np.zeros(n, dtype=np.float32); self._mp1 = np.zeros(n, dtype=np.float32)
        self._tmp2 = np.zeros((n, 2), dtype=np.float32); self._acc = np.zeros((n, 2), dtype=np.float32)
        self._fade_ramp = np.linspace(0.0, 1.0, 64, dtype=np.float32)[:, None]

    def reset(self, initial_ratio=None):
        self._buf.fill(0.0); self._w = 0; self._r = 0.0; self._primed = False
        self._err_ema = self._integrator = self._last_fill = 0.0
        self._ratio = self._ratio_ema = float(initial_ratio) if initial_ratio is not None else 1.0
        self.underruns = self.overruns = self.pushed_frames = self.pulled_frames = 0
        self._fade_in_rem = 0
        self._use_estimator = False; self.estimator.reset(initial_ratio=initial_ratio)

    def prime_silence(self):
        n = int(round(self.target_frames))
        self._buf.fill(0.0); self._w = n; self._r = 0.0; self._primed = True; self._last_fill = float(n)

    def push(self, block_2ch, frames=None, perf_t=None, dac_minus_cur=float("nan"), status_flag=0):
        n = int(block_2ch.shape[0] if frames is None else frames)
        if n <= 0: return
        w = self._w; cap = self.cap; pos = w % cap; first = n if (n <= cap - pos) else (cap - pos)
        self._buf[pos:pos + first] = block_2ch[:first]
        if first < n: self._buf[:n - first] = block_2ch[first:n]
        w_new = w + n; self._w = w_new; self.pushed_frames += n
        if perf_t is not None:
            self._use_estimator = True
            self.estimator.on_master_callback(perf_t, n, w_new, dac_minus_cur=dac_minus_cur, status_flag=status_flag)

    def pull(self, out_2ch, frames, perf_t=None, dac_minus_cur=float("nan"), status_flag=0):
        n = int(frames)
        if n <= 0: return
        out = out_2ch[:n]; w = self._w; r = self._r; avail = float(w) - r
        if not self._primed:
            if avail >= self.target_frames:
                self._primed = True
            else:
                out.fill(0.0); self._last_fill = avail; return
        self._last_fill = avail; xrun_event = False
        if avail >= float(self.cap - 64):
            self.overruns += 1; r = float(w) - self.target_frames; self._r = r; avail = self.target_frames; self._integrator *= 0.5; xrun_event = True; self._fade_in_rem = 64
        need_min = (float(n) * (1.0 + self.max_delta)) + 4.0
        if avail < need_min:
            self.underruns += 1; out.fill(0.0)
            self._r = max(0.0, float(w) - self.target_frames); self._fade_in_rem = 64
            if perf_t is not None or self._use_estimator: self.estimator.notify_xrun(perf_t=perf_t)
            return
        if perf_t is not None:
            self._use_estimator = True
            ratio = self.estimator.on_usb_callback(perf_t, n, w, r, dac_minus_cur=dac_minus_cur, status_flag=status_flag, xrun_event=xrun_event)
            self._ratio = ratio; self._ratio_ema = self.estimator.ratio_ema
        else:
            err = avail - self.target_frames; dt_block = float(n) / self.sr
            alpha_err = min(1.0, dt_block / max(self.err_tau_s, dt_block))
            self._err_ema = (1.0 - alpha_err) * self._err_ema + alpha_err * err
            self._integrator = max(-self.max_delta / max(self.ki, 1e-12), min(self.max_delta / max(self.ki, 1e-12), self._integrator + err * dt_block))
            delta = max(-self.max_delta, min(self.max_delta, self.kp * self._err_ema + self.ki * self._integrator))
            ratio = 1.0 + delta; self._ratio = ratio; self._ratio_ema = 0.99 * self._ratio_ema + 0.01 * ratio
        if n > self._max_block: self._alloc_scratch(n)
        self._lagrange3_into(out, n, r, ratio)
        if self._fade_in_rem > 0:
            k = min(n, self._fade_in_rem)
            start_i = 64 - self._fade_in_rem
            out[:k] *= self._fade_ramp[start_i:start_i + k]
            self._fade_in_rem -= k
        self._r = r + float(n) * ratio; self.pulled_frames += n

    def _lagrange3_into(self, out, n, r, ratio):
        pos = self._pos_arr[:n]; np.multiply(self._arange[:n], ratio, out=pos); np.add(pos, r, out=pos)
        flr = self._flr[:n]; np.floor(pos, out=flr); i0 = self._i0[:n]; np.copyto(i0, flr, casting="unsafe")
        np.subtract(pos, flr, out=pos); mu = self._mu[:n]; np.copyto(mu, pos, casting="unsafe")
        m1 = self._m1[:n]; m2 = self._m2[:n]; mp1 = self._mp1[:n]
        np.subtract(mu, 1.0, out=m1); np.subtract(mu, 2.0, out=m2); np.add(mu, 1.0, out=mp1)
        w0 = self._w0[:n, 0]; np.multiply(mu, m1, out=w0); np.multiply(w0, m2, out=w0); np.multiply(w0, -1.0 / 6.0, out=w0)
        w1 = self._w1[:n, 0]; np.multiply(mp1, m1, out=w1); np.multiply(w1, m2, out=w1); np.multiply(w1, 0.5, out=w1)
        w2 = self._w2[:n, 0]; np.multiply(mp1, mu, out=w2); np.multiply(w2, m2, out=w2); np.multiply(w2, -0.5, out=w2)
        w3 = self._w3[:n, 0]; np.multiply(mp1, mu, out=w3); np.multiply(w3, m1, out=w3); np.multiply(w3, 1.0 / 6.0, out=w3)
        cap = self.cap; buf = self._buf; idx = self._idx[:n]; tmp = self._tmp2[:n]; acc = self._acc[:n]
        np.subtract(i0, 1, out=idx); np.remainder(idx, cap, out=idx); np.take(buf, idx, axis=0, out=tmp); np.multiply(tmp, self._w0[:n], out=acc)
        np.remainder(i0, cap, out=idx); np.take(buf, idx, axis=0, out=tmp); np.multiply(tmp, self._w1[:n], out=tmp); np.add(acc, tmp, out=acc)
        np.add(i0, 1, out=idx); np.remainder(idx, cap, out=idx); np.take(buf, idx, axis=0, out=tmp); np.multiply(tmp, self._w2[:n], out=tmp); np.add(acc, tmp, out=acc)
        np.add(i0, 2, out=idx); np.remainder(idx, cap, out=idx); np.take(buf, idx, axis=0, out=tmp); np.multiply(tmp, self._w3[:n], out=tmp); np.add(acc, tmp, out=acc)
        np.copyto(out, acc)

    def stats(self) -> Dict[str, object]:
        fill_ms = (self._last_fill / self.sr) * 1000.0 if self.sr > 0 else 0.0
        target_ms = (self.target_frames / self.sr) * 1000.0 if self.sr > 0 else 0.0
        xruns = int(self.underruns) + int(self.overruns)
        if self._use_estimator:
            es = self.estimator.stats()
            return {
                "ratio": float(es["ratio"]), "ppm": float(es["ppm"]), "ms_per_min": float(es["ms_per_min"]),
                "fill_ms": float(fill_ms), "target_ms": float(target_ms), "underruns": int(self.underruns),
                "overruns": int(self.overruns), "xruns": xruns, "primed": bool(self._primed),
                "state": str(es["state"]), "align_err_ms": float(es["align_err_ms"]),
                "master_ppm": float(es["master_ppm"]), "usb_ppm": float(es["usb_ppm"]),
            }
        ppm = float((self._ratio_ema - 1.0) * 1e6)
        return {
            "ratio": float(self._ratio_ema), "ppm": ppm, "ms_per_min": float((self._ratio_ema - 1.0) * 60000.0),
            "fill_ms": float(fill_ms), "target_ms": float(target_ms), "underruns": int(self.underruns),
            "overruns": int(self.overruns), "xruns": xruns, "primed": bool(self._primed),
            "state": STATE_LOCKED if (self._primed and xruns == 0) else STATE_ACQUIRE,
            "align_err_ms": float(fill_ms - target_ms), "master_ppm": 0.0, "usb_ppm": ppm,
        }


class DualOutputBridge:
    def __init__(self, device_id, sample_rate=48000, block_size=256, latency="low", exclusive=False,
                 device_name="", hostapi_name="", target_ms=DEFAULT_TARGET_MS, initial_ratio=1.0, on_lost=None):
        self.device_id = int(device_id); self.device_name = str(device_name); self.hostapi_name = str(hostapi_name)
        self.sample_rate = int(sample_rate); self.block_size = int(block_size); self.latency = latency; self.exclusive = bool(exclusive)
        self.ring = DriftCompensatedRing(float(sample_rate), float(target_ms), DEFAULT_CAPACITY_MS, max_block=max(4096, int(block_size) * 4), initial_ratio=float(initial_ratio))
        self._stream = None; self.is_active = self.lost = False; self._on_lost = on_lost
        self._last_cb_perf = self._started_perf = self.actual_latency_ms = 0.0; self.actual_samplerate = float(sample_rate)

    def start(self, sd_module):
        self.stop(); self.ring.reset(initial_ratio=self.ring.estimator.initial_ratio); self.ring.prime_silence()
        self.lost = False; self._last_cb_perf = 0.0
        kw = dict(device=self.device_id, samplerate=self.sample_rate, blocksize=self.block_size, channels=2,
                  dtype="float32", latency=self.latency, callback=self._callback, finished_callback=self._on_stream_finished)
        if self.exclusive and hasattr(sd_module, "WasapiSettings"):
            kw["extra_settings"] = sd_module.WasapiSettings(exclusive=True)
        try: st = sd_module.OutputStream(**kw)
        except TypeError: kw.pop("finished_callback", None); st = sd_module.OutputStream(**kw)
        actual_sr = float(getattr(st, "samplerate", self.sample_rate) or self.sample_rate)
        if abs(actual_sr - float(self.sample_rate)) > 1.0:
            try: st.close()
            except Exception: pass
            raise RuntimeError(f"USB dongle opened at {actual_sr:.0f} Hz instead of requested {self.sample_rate} Hz")
        self.actual_samplerate = actual_sr
        try: self.actual_latency_ms = float(getattr(st, "latency", 0.0) or 0.0) * 1000.0
        except Exception: self.actual_latency_ms = 0.0
        st.start(); self._stream = st; self._started_perf = time.perf_counter(); self.is_active = True

    def _on_stream_finished(self):
        if self.is_active:
            self.lost = True; self.is_active = False; self.ring.estimator.notify_lost()
            if self._on_lost is not None:
                try: self._on_lost()
                except Exception: pass

    def _callback(self, outdata, frames, time_info, status):
        now = time.perf_counter(); self._last_cb_perf = now; dmc = float("nan")
        if time_info is not None:
            try:
                dac_t = float(time_info.outputBufferDacTime); cur_t = float(time_info.currentTime)
                if dac_t > 0.0 and cur_t > 0.0: dmc = dac_t - cur_t
            except Exception: pass
        self.ring.pull(outdata, frames, perf_t=now, dac_minus_cur=dmc, status_flag=1 if status else 0)

    def push(self, stereo_block, frames=None, perf_t=None, dac_minus_cur=float("nan"), status_flag=0):
        if self.is_active:
            self.ring.push(stereo_block, frames=frames, perf_t=perf_t, dac_minus_cur=dac_minus_cur, status_flag=status_flag)

    def is_stalled(self, timeout_s=4.0, now_perf=None):
        if self.lost: return True
        if not self.is_active: return False
        now = time.perf_counter() if now_perf is None else float(now_perf)
        ref = self._last_cb_perf if self._last_cb_perf > 0.0 else self._started_perf
        if ref > 0.0 and (now - ref) > float(timeout_s):
            self.lost = True; self.ring.estimator.notify_lost(); return True
        return False

    def stop(self):
        self.is_active = False; st = self._stream; self._stream = None
        if st is not None:
            for fn in (st.stop, st.close):
                try: fn()
                except Exception: pass

    def stats(self):
        s = self.ring.stats()
        s.update(device_id=self.device_id, device_name=self.device_name, hostapi=self.hostapi_name,
                 active=bool(self.is_active), lost=bool(self.lost),
                 actual_samplerate=float(self.actual_samplerate), actual_latency_ms=float(self.actual_latency_ms))
        if self.lost: s["state"] = STATE_LOST
        return s


def drift_analysis(bridge_stats, primary_measured_sr=None, nominal_sr=48000.0):
    if not bridge_stats:
        return {"status": "IDLE", "state": "IDLE", "primary_ppm": 0.0, "usb_ppm": 0.0,
                "rel_ppm": 0.0, "usb_ms_per_min": 0.0, "align_err_ms": 0.0, "fill_ms": 0.0, "xruns": 0}
    usb_ppm = float(bridge_stats.get("ppm", 0.0)); usb_ms_min = float(bridge_stats.get("ms_per_min", 0.0))
    prim_ppm = ((float(primary_measured_sr) - nominal_sr) / nominal_sr * 1e6) if primary_measured_sr else 0.0
    xruns = int(bridge_stats.get("underruns", 0)) + int(bridge_stats.get("overruns", 0))
    primed = bool(bridge_stats.get("primed", False))
    state = STATE_LOST if bridge_stats.get("lost", False) else str(bridge_stats.get("state", STATE_LOCKED if (primed and xruns == 0) else STATE_ACQUIRE))
    status = state if state in (STATE_ACQUIRE, STATE_LOCKED, STATE_HOLD, STATE_LOST) else (STATE_LOCKED if (primed and xruns == 0) else ("PRIMING" if not primed else f"XRUNS({xruns})"))
    return {
        "status": status, "state": state, "primary_ppm": round(prim_ppm, 1), "usb_ppm": round(usb_ppm, 1),
        "rel_ppm": round(usb_ppm - prim_ppm, 1), "usb_ms_per_min": round(usb_ms_min, 2),
        "align_err_ms": round(float(bridge_stats.get("align_err_ms", 0.0)), 2),
        "fill_ms": round(float(bridge_stats.get("fill_ms", 0.0)), 1), "xruns": xruns,
    }
