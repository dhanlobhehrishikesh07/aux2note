"""
upmix_612.py  (Live Looper Pro v2.0 — Phase A2: Industry-Grade Pure-Math 6.1.2 STFT Upmixer)

Transforms any normal stereo or mono audio stream into an immersive, phase-coherent
8-channel 6.1.2 dome bed (`FL, FR, SL, SR, RL, RR, TL, TR`) in real time using pure
DSP mathematics, psychoacoustics, and zero-allocation vectorized NumPy.
"""

import math
from typing import Dict, Tuple

import numpy as np

UPMIX_PRESETS: Tuple[Tuple[str, str], ...] = (
    ("off", "Off (Direct)"),
    ("music_dome", "Music Dome"),
    ("cinema", "Cinema / Theater"),
    ("wide_concert", "Wide Concert Hall"),
    ("subtle", "Subtle / Purist"),
    ("mono_dome", "Mono-to-3D Dome"),
)
UPMIX_PRESET_KEYS: Tuple[str, ...] = tuple(k for k, _ in UPMIX_PRESETS)
UPMIX_PRESET_LABELS: Dict[str, str] = dict(UPMIX_PRESETS)

UPMIX_SLIDER_SPECS: Tuple[Tuple[str, str], ...] = (
    ("upmix_vocal_lock", "Vocal Lock"),
    ("upmix_surround_wrap", "Surround Wrap"),
    ("upmix_height_lift", "Height Lift"),
    ("upmix_ambience", "Ambience"),
    ("upmix_mono_width", "Mono Width"),
    ("upmix_haas_ms", "Haas Delay (ms)"),
)

PRESET_VALUES: Dict[str, Dict[str, float]] = {
    "off": {"upmix_vocal_lock": 0.75, "upmix_surround_wrap": 0.0, "upmix_height_lift": 0.0, "upmix_ambience": 0.0, "upmix_mono_width": 0.0, "upmix_haas_ms": 0.0},
    "music_dome": {"upmix_vocal_lock": 0.75, "upmix_surround_wrap": 0.65, "upmix_height_lift": 0.50, "upmix_ambience": 0.60, "upmix_mono_width": 0.55, "upmix_haas_ms": 10.0},
    "cinema": {"upmix_vocal_lock": 0.92, "upmix_surround_wrap": 0.78, "upmix_height_lift": 0.58, "upmix_ambience": 0.72, "upmix_mono_width": 0.45, "upmix_haas_ms": 12.0},
    "wide_concert": {"upmix_vocal_lock": 0.60, "upmix_surround_wrap": 0.85, "upmix_height_lift": 0.72, "upmix_ambience": 0.85, "upmix_mono_width": 0.70, "upmix_haas_ms": 15.0},
    "subtle": {"upmix_vocal_lock": 0.88, "upmix_surround_wrap": 0.35, "upmix_height_lift": 0.25, "upmix_ambience": 0.32, "upmix_mono_width": 0.28, "upmix_haas_ms": 6.0},
    "mono_dome": {"upmix_vocal_lock": 0.78, "upmix_surround_wrap": 0.72, "upmix_height_lift": 0.55, "upmix_ambience": 0.75, "upmix_mono_width": 0.85, "upmix_haas_ms": 11.0},
}

_AP_PRIMES_48K = (131, 179, 227, 281, 193, 251)
_HAAS_WEIGHTS = (0.0, 0.0, 0.45, 0.48, 0.95, 1.00, 0.70, 0.76)


def apply_upmix_preset(params, preset_key: str) -> str:
    key = str(preset_key or "off").strip().lower()
    if key not in PRESET_VALUES:
        key = "off"
    params.set("upmix_preset", key, strict=False)
    if key != "off":
        for pk, pv in PRESET_VALUES[key].items():
            params.set(pk, pv, strict=False)
    return key


class _VectorSchroederAllPass:
    def __init__(self, delay_samples: int):
        self.m = max(16, int(delay_samples))
        self._ring = np.zeros(self.m, dtype=np.float32)
        self._pos = 0
        self._d = np.zeros(self.m, dtype=np.float32)
        self._y = np.zeros(self.m, dtype=np.float32)
        self._w = np.zeros(self.m, dtype=np.float32)

    def reset(self):
        self._ring.fill(0.0)
        self._pos = 0

    def process_inplace(self, buf: np.ndarray, n: int, g: float):
        if n <= 0 or abs(g) < 1e-5:
            return
        g32 = np.float32(max(-0.78, min(0.78, float(g))))
        m = self.m
        ring = self._ring
        pos = self._pos
        off = 0
        while off < n:
            k = min(m, n - off)
            x = buf[off:off + k]
            d = self._d[:k]
            first = min(k, m - pos)
            np.copyto(d[:first], ring[pos:pos + first])
            if first < k:
                np.copyto(d[first:k], ring[:k - first])
            y = self._y[:k]
            np.multiply(x, g32, out=y)
            np.add(y, d, out=y)
            w = self._w[:k]
            np.multiply(y, g32, out=w)
            np.subtract(x, w, out=w)
            np.copyto(x, y)
            np.copyto(ring[pos:pos + first], w[:first])
            if first < k:
                np.copyto(ring[:k - first], w[first:k])
            pos = (pos + k) % m
            off += k
        self._pos = pos


class _MultiChannelMicroDelay:
    def __init__(self, sample_rate: float, max_delay_ms: float = 35.0, max_block: int = 4096):
        self.sr = float(sample_rate)
        self.max_delay = max(16, int(math.ceil(float(max_delay_ms) * self.sr / 1000.0)))
        self.cap = self.max_delay + max(int(max_block), 4096) + 16
        self._buf = np.zeros((self.cap, 8), dtype=np.float32)
        self._tmp = np.zeros(max(int(max_block), 4096), dtype=np.float32)
        self._w = 0

    def reset(self):
        self._buf.fill(0.0)
        self._w = 0

    def process_inplace(self, block_8ch: np.ndarray, frames: int, haas_ms: float):
        n = int(frames)
        if n <= 0:
            return
        cap = self.cap
        w = self._w
        pos = w % cap
        first = min(n, cap - pos)
        self._buf[pos:pos + first] = block_8ch[:first, :8]
        if first < n:
            self._buf[:n - first] = block_8ch[first:n, :8]
        w_end = w + n
        self._w = w_end
        hms = max(0.0, min(25.0, float(haas_ms)))
        if hms < 0.05:
            return
        if n > len(self._tmp):
            self._tmp = np.zeros(n, dtype=np.float32)
        tmp = self._tmp[:n]
        sr_ms = self.sr / 1000.0
        for ch in range(2, 8):
            d_samp = min(self.max_delay, int(round(hms * _HAAS_WEIGHTS[ch] * sr_ms)))
            if d_samp <= 0:
                continue
            start = (w_end - n - d_samp) % cap
            f1 = min(n, cap - start)
            np.copyto(tmp[:f1], self._buf[start:start + f1, ch])
            if f1 < n:
                np.copyto(tmp[f1:n], self._buf[:n - f1, ch])
            np.copyto(block_8ch[:n, ch], tmp)


class Upmixer612:
    N_FFT = 512
    HOP = 256
    N_BINS = N_FFT // 2 + 1

    def __init__(self, sample_rate: float = 48000.0, max_block: int = 4096):
        self.sr = float(sample_rate)
        self.max_block = max(1024, int(max_block))
        n_idx = np.arange(self.N_FFT, dtype=np.float32)
        self._win = np.sin(np.pi * n_idx / float(self.N_FFT)).astype(np.float32)
        freqs = np.fft.rfftfreq(self.N_FFT, d=1.0 / self.sr).astype(np.float32)
        self._freqs = freqs
        self._w_bass = np.clip((140.0 - freqs) / 60.0, 0.0, 1.0).astype(np.float32)
        lo_v = np.clip((freqs - 120.0) / 140.0, 0.0, 1.0)
        hi_v = np.clip((6500.0 - freqs) / 2500.0, 0.0, 1.0)
        self._w_vocal_band = (0.35 + 0.65 * (lo_v * hi_v)).astype(np.float32)
        ht_t = np.clip((freqs - 180.0) / 180.0, 0.0, 1.0)
        self._w_height_hp = (0.5 * (1.0 - np.cos(np.pi * ht_t))).astype(np.float32)
        air_t = np.clip((freqs - 1400.0) / 2200.0, 0.0, 1.0)
        self._w_air = (0.5 * (1.0 - np.cos(np.pi * air_t))).astype(np.float32)
        mc_t = np.clip((freqs - 110.0) / 110.0, 0.0, 1.0)
        self._w_mono_hi = (0.5 * (1.0 - np.cos(np.pi * mc_t))).astype(np.float32)

        fifo_cap = max(self.max_block * 2 + self.N_FFT * 4, 8192)
        self._in_fifo = np.zeros((fifo_cap, 2), dtype=np.float32)
        self._out_fifo = np.zeros((fifo_cap, 8), dtype=np.float32)
        self._in_len = 0
        self._out_len = 0

        self._frame_in = np.zeros((self.N_FFT, 2), dtype=np.float32)
        self._win_in = np.zeros((2, self.N_FFT), dtype=np.float32)
        self._ola_tail = np.zeros((self.HOP, 8), dtype=np.float32)
        self._Y_spec = np.zeros((8, self.N_BINS), dtype=np.complex64)
        self._hop_out = np.zeros((self.HOP, 8), dtype=np.float32)
        self._tmp_f = np.zeros(self.N_BINS, dtype=np.float32)
        self._tmp_f2 = np.zeros(self.N_BINS, dtype=np.float32)
        self._tmp_f3 = np.zeros(self.N_BINS, dtype=np.float32)
        self._erb_tmp = np.zeros(self.N_BINS, dtype=np.float32)

        self._p_ll = np.zeros(self.N_BINS, dtype=np.float32)
        self._p_rr = np.zeros(self.N_BINS, dtype=np.float32)
        self._p_lr_re = np.zeros(self.N_BINS, dtype=np.float32)
        self._p_lr_im = np.zeros(self.N_BINS, dtype=np.float32)
        self._e_fast = np.zeros(self.N_BINS, dtype=np.float32)
        self._e_slow = np.zeros(self.N_BINS, dtype=np.float32)

        sr_scale = self.sr / 48000.0
        self._allpass = tuple(_VectorSchroederAllPass(max(19, int(round(p * sr_scale)))) for p in _AP_PRIMES_48K)
        self._haas = _MultiChannelMicroDelay(self.sr, max_delay_ms=35.0, max_block=self.max_block)

        self.preset = "off"
        self.vocal_lock = 0.75
        self.surround_wrap = 0.65
        self.height_lift = 0.50
        self.ambience = 0.60
        self.mono_width = 0.55
        self.haas_ms = 10.0

        self.mean_coherence = 1.0
        self.mono_blend = 0.0
        self.transient_ratio = 0.0
        self.reset()

    @property
    def algorithmic_latency_samples(self) -> int:
        return self.N_FFT

    @property
    def algorithmic_latency_ms(self) -> float:
        return (self.N_FFT / self.sr) * 1000.0 if self.sr > 0 else 0.0

    def reset(self):
        self._in_fifo.fill(0.0); self._out_fifo.fill(0.0); self._frame_in.fill(0.0); self._ola_tail.fill(0.0)
        self._p_ll.fill(0.0); self._p_rr.fill(0.0); self._p_lr_re.fill(0.0); self._p_lr_im.fill(0.0)
        self._e_fast.fill(0.0); self._e_slow.fill(0.0)
        self._in_len = 0; self._out_len = self.HOP
        for ap in self._allpass: ap.reset()
        self._haas.reset()
        self.mean_coherence = 1.0; self.mono_blend = 0.0; self.transient_ratio = 0.0

    def update_from_params(self, params):
        if params is None: return
        try:
            self.preset = str(params["upmix_preset"])
            self.vocal_lock = float(params["upmix_vocal_lock"])
            self.surround_wrap = float(params["upmix_surround_wrap"])
            self.height_lift = float(params["upmix_height_lift"])
            self.ambience = float(params["upmix_ambience"])
            self.mono_width = float(params["upmix_mono_width"])
            self.haas_ms = float(params["upmix_haas_ms"])
        except Exception:
            pass

    def _erb_smooth3(self, arr: np.ndarray, out: np.ndarray):
        out[0] = np.float32(0.75) * arr[0] + np.float32(0.25) * arr[1]
        out[-1] = np.float32(0.25) * arr[-2] + np.float32(0.75) * arr[-1]
        np.multiply(arr[1:-1], np.float32(0.5), out=out[1:-1])
        out[1:-1] += np.float32(0.25) * arr[:-2]
        out[1:-1] += np.float32(0.25) * arr[2:]

    def _process_hop(self):
        np.multiply(self._frame_in[:, 0], self._win, out=self._win_in[0])
        np.multiply(self._frame_in[:, 1], self._win, out=self._win_in[1])
        X = np.fft.rfft(self._win_in, axis=1)
        L, R = X[0], X[1]

        ll_i = (L.real * L.real + L.imag * L.imag).astype(np.float32, copy=False)
        rr_i = (R.real * R.real + R.imag * R.imag).astype(np.float32, copy=False)
        lr_re_i = (L.real * R.real + L.imag * R.imag).astype(np.float32, copy=False)
        lr_im_i = (L.imag * R.real - L.real * R.imag).astype(np.float32, copy=False)

        a_t = np.float32(0.26); om_a = np.float32(1.0) - a_t
        self._p_ll *= om_a; self._p_ll += a_t * ll_i
        self._p_rr *= om_a; self._p_rr += a_t * rr_i
        self._p_lr_re *= om_a; self._p_lr_re += a_t * lr_re_i
        self._p_lr_im *= om_a; self._p_lr_im += a_t * lr_im_i

        p_ll = self._tmp_f; self._erb_smooth3(self._p_ll, p_ll)
        p_rr = self._tmp_f2; self._erb_smooth3(self._p_rr, p_rr)
        p_lr_re = self._tmp_f3; self._erb_smooth3(self._p_lr_re, p_lr_re)
        p_lr_im = self._erb_tmp; self._erb_smooth3(self._p_lr_im, p_lr_im)

        eps = np.float32(1e-12)
        denom = np.sqrt(np.maximum(p_ll * p_rr, np.float32(0.0))) + eps
        cross_mag = np.sqrt(p_lr_re * p_lr_re + p_lr_im * p_lr_im)
        gamma = np.clip(cross_mag / denom, np.float32(0.0), np.float32(1.0))
        phi_pos = np.clip(p_lr_re / denom, np.float32(0.0), np.float32(1.0))
        psi = (p_rr - p_ll) / (p_ll + p_rr + eps)
        abs_psi = np.abs(psi)

        diff_p = float(np.sum((L.real - R.real) ** 2 + (L.imag - R.imag) ** 2))
        sum_p = float(np.sum((L.real + R.real) ** 2 + (L.imag + R.imag) ** 2)) + 1e-12
        mono_inst = 1.0 if (diff_p / sum_p) < 0.015 else max(0.0, 1.0 - (diff_p / sum_p) / 0.12)
        if self.preset == "mono_dome":
            mono_inst = max(mono_inst, 0.85)
        self.mono_blend = 0.85 * self.mono_blend + 0.15 * mono_inst
        self.mean_coherence = 0.85 * self.mean_coherence + 0.15 * float(np.mean(gamma[4:120]))

        mag = np.sqrt(np.float32(0.5) * (ll_i + rr_i) + eps)
        self._e_fast = np.float32(0.45) * self._e_fast + np.float32(0.55) * mag
        self._e_slow = np.float32(0.91) * self._e_slow + np.float32(0.09) * mag
        trans = np.clip((self._e_fast - self._e_slow) / (self._e_fast + np.float32(1e-7)), np.float32(0.0), np.float32(1.0))
        sust = np.float32(1.0) - trans
        self.transient_ratio = 0.85 * self.transient_ratio + 0.15 * float(np.mean(trans[4:120]))

        d_mask = np.power(gamma, np.float32(1.15))
        a_mask = np.sqrt(np.maximum(np.float32(0.0), np.float32(1.0) - d_mask * d_mask))

        v_lock = np.float32(max(0.0, min(1.0, self.vocal_lock)))
        wrap = np.float32(max(0.0, min(1.0, self.surround_wrap)))
        h_lift = np.float32(max(0.0, min(1.0, self.height_lift)))
        amb_g = np.float32(max(0.0, min(1.0, self.ambience)))
        m_wid = np.float32(max(0.0, min(1.0, self.mono_width)))
        m_blend = np.float32(self.mono_blend)

        center_raw = d_mask * phi_pos * np.power(np.maximum(np.float32(0.0), np.float32(1.0) - abs_psi), np.float32(1.4))
        c_mask = np.clip(center_raw * (np.float32(0.35) + np.float32(0.65) * v_lock * self._w_vocal_band), np.float32(0.0), np.float32(1.0))

        pan_wide = np.clip(abs_psi * np.float32(1.15), np.float32(0.0), np.float32(1.0)) * d_mask * (np.float32(1.0) - self._w_bass)
        pan_l = np.clip(-psi, np.float32(0.0), np.float32(1.0)) * d_mask * (np.float32(1.0) - self._w_bass)
        pan_r = np.clip(psi, np.float32(0.0), np.float32(1.0)) * d_mask * (np.float32(1.0) - self._w_bass)

        M = np.float32(0.5) * (L + R); S_diff = np.float32(0.5) * (L - R)
        V_c = (c_mask * v_lock) * M
        D_l = (d_mask * L) - V_c; D_r = (d_mask * R) - V_c
        A_l = a_mask * (L + np.float32(0.45) * S_diff); A_r = a_mask * (R - np.float32(0.45) * S_diff)

        mono_exp = (m_blend * m_wid) * sust * self._w_mono_hi * M
        mono_ht = (m_blend * m_wid) * sust * self._w_height_hp * M
        steer_s = wrap * np.float32(0.75) * pan_wide
        keep_f = np.sqrt(np.maximum(np.float32(0.10), np.float32(1.0) - steer_s * steer_s))

        Y = self._Y_spec
        Y[0] = V_c + keep_f * D_l + (np.float32(0.28) * (np.float32(1.0) - np.float32(0.5) * amb_g)) * A_l + (m_blend * trans) * M + self._w_bass * (np.float32(0.85) * L)
        Y[1] = V_c + keep_f * D_r + (np.float32(0.28) * (np.float32(1.0) - np.float32(0.5) * amb_g)) * A_r + (m_blend * trans) * M + self._w_bass * (np.float32(0.85) * R)

        side_amb = (amb_g * np.float32(0.68) + wrap * np.float32(0.22)) * (np.float32(1.0) - np.float32(0.45) * self._w_bass)
        Y[2] = (wrap * np.float32(0.85)) * (pan_l * L + np.float32(0.20) * steer_s * D_l) + side_amb * A_l + np.float32(0.55) * mono_exp + (self._w_bass * wrap * np.float32(0.32)) * L
        Y[3] = (wrap * np.float32(0.85)) * (pan_r * R + np.float32(0.20) * steer_s * D_r) + side_amb * A_r - np.float32(0.55) * mono_exp + (self._w_bass * wrap * np.float32(0.32)) * R

        rear_amb = (amb_g * wrap * np.float32(0.78)) * (np.float32(1.0) - np.float32(0.55) * self._w_bass)
        Y[4] = (wrap * wrap * np.float32(0.30)) * pan_l * L + rear_amb * (A_l + np.float32(0.30) * S_diff) + np.float32(0.42) * mono_exp
        Y[5] = (wrap * wrap * np.float32(0.30)) * pan_r * R + rear_amb * (A_r - np.float32(0.30) * S_diff) - np.float32(0.42) * mono_exp

        vocal_duck = np.float32(1.0) - np.float32(0.88) * v_lock * c_mask
        ht_env = h_lift * self._w_height_hp * vocal_duck * (np.float32(0.55) + np.float32(0.45) * self._w_air)
        ht_amb_g = np.float32(0.35) + np.float32(0.65) * amb_g
        Y[6] = ht_env * (ht_amb_g * A_l + np.float32(0.22) * wrap * pan_l * L + np.float32(0.25) * sust * D_l) + (h_lift * np.float32(0.55)) * mono_ht
        Y[7] = ht_env * (ht_amb_g * A_r + np.float32(0.22) * wrap * pan_r * R + np.float32(0.25) * sust * D_r) - (h_lift * np.float32(0.55)) * mono_ht

        p_in = ll_i + rr_i
        p_out = np.sum(Y.real * Y.real + Y.imag * Y.imag, axis=0)
        norm = np.clip(np.sqrt((p_in + eps) / (p_out + eps)), np.float32(0.45), np.float32(1.45))
        Y *= norm[None, :]

        y_time = np.fft.irfft(Y, n=self.N_FFT, axis=1)
        y_time *= self._win[None, :]
        np.add(self._ola_tail, y_time[:, :self.HOP].T, out=self._hop_out)
        np.copyto(self._ola_tail, y_time[:, self.HOP:].T)

        ap_g = float(0.18 + 0.42 * max(float(amb_g), float(m_blend * m_wid)))
        for idx_ap, ch in enumerate((2, 3, 4, 5, 6, 7)):
            self._allpass[idx_ap].process_inplace(self._hop_out[:, ch], self.HOP, ap_g)
        self._haas.process_inplace(self._hop_out, self.HOP, self.haas_ms)

    def process_block(self, stereo_in: np.ndarray, out_8ch: np.ndarray, frames: int):
        n = int(frames)
        if n <= 0: return
        if self.preset == "off":
            np.copyto(out_8ch[:n, 0], stereo_in[:n, 0])
            np.copyto(out_8ch[:n, 1], stereo_in[:n, 1])
            out_8ch[:n, 2:8] = 0.0
            return
        in_len = self._in_len
        if in_len + n > self._in_fifo.shape[0]:
            new_cap = max(in_len + n + self.N_FFT * 2, self._in_fifo.shape[0] * 2)
            new_in = np.zeros((new_cap, 2), dtype=np.float32); new_in[:in_len] = self._in_fifo[:in_len]; self._in_fifo = new_in
            new_out = np.zeros((new_cap, 8), dtype=np.float32); new_out[:self._out_len] = self._out_fifo[:self._out_len]; self._out_fifo = new_out
        np.copyto(self._in_fifo[in_len:in_len + n], stereo_in[:n, :2])
        in_len += n
        hop = self.HOP; in_pos = 0; out_len = self._out_len
        while (in_len - in_pos) >= hop:
            np.copyto(self._frame_in[:hop], self._frame_in[hop:])
            np.copyto(self._frame_in[hop:], self._in_fifo[in_pos:in_pos + hop])
            in_pos += hop
            self._process_hop()
            np.copyto(self._out_fifo[out_len:out_len + hop], self._hop_out)
            out_len += hop
        rem_in = in_len - in_pos
        if in_pos > 0 and rem_in > 0:
            self._in_fifo[:rem_in] = self._in_fifo[in_pos:in_len]
        self._in_len = rem_in
        if out_len >= n:
            np.copyto(out_8ch[:n], self._out_fifo[:n])
            rem_out = out_len - n
            if rem_out > 0: self._out_fifo[:rem_out] = self._out_fifo[n:out_len]
            self._out_len = rem_out
        else:
            if out_len > 0: np.copyto(out_8ch[:out_len], self._out_fifo[:out_len])
            out_8ch[out_len:n] = 0.0
            self._out_len = 0

    def status_dict(self) -> Dict[str, object]:
        return {
            "preset": str(self.preset),
            "coherence": round(float(self.mean_coherence), 3),
            "mono_blend": round(float(self.mono_blend), 3),
            "transient_ratio": round(float(self.transient_ratio), 3),
            "is_mono": bool(self.mono_blend >= 0.65),
            "latency_ms": round(float(self.algorithmic_latency_ms), 2),
        }
