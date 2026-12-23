"""
upmix_612.py  (Live Looper Pro v2.0 — Phase A2 v2: Rich Cinema/Dome Pure-Math 6.1.2 STFT Upmixer)

Tailored specifically for a 6.1.2 dome:
  * 6 identical full-range ear-level speakers in a hexagon: FL/FR (±30°), SL/SR (±90°), RL/RR (±150°)
  * 2 overhead height speakers: TL/TR (±90°, +45° elevation)
  * 1 front floor subwoofer (.1 via downstream LR4SubTap < 80 Hz)

Core DSP Architecture (48 kHz, N_FFT=512, HOP=256 -> 10.67 ms):
  1. Exact COLA Sqrt-Hann STFT with arbitrary block-size FIFOs.
  2. Avendano/Jot ERB-Smoothed Primary-Ambient Extraction (PAE) + Subtractive Hexagonal Steering.
  3. Dedicated Overhead Canopy (>240 Hz -> TL/TR) with vocal-core protection & air shimmer.
  4. Lauridsen ERB Complementary-Band + 90-deg Hilbert Quadrature Mono-to-3D Synthesis.
  5. Kendall Frequency-Domain Bounded-Group-Delay All-Pass Phase Diffusion + Single-Stage
     Mutually-Prime Schroeder All-Pass + Haas Precedence Micro-Delays.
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
    "music_dome": {"upmix_vocal_lock": 0.70, "upmix_surround_wrap": 0.78, "upmix_height_lift": 0.68, "upmix_ambience": 0.72, "upmix_mono_width": 0.75, "upmix_haas_ms": 9.5},
    "cinema": {"upmix_vocal_lock": 0.85, "upmix_surround_wrap": 0.88, "upmix_height_lift": 0.80, "upmix_ambience": 0.85, "upmix_mono_width": 0.78, "upmix_haas_ms": 12.0},
    "wide_concert": {"upmix_vocal_lock": 0.55, "upmix_surround_wrap": 0.95, "upmix_height_lift": 0.90, "upmix_ambience": 0.92, "upmix_mono_width": 0.90, "upmix_haas_ms": 15.0},
    "subtle": {"upmix_vocal_lock": 0.88, "upmix_surround_wrap": 0.45, "upmix_height_lift": 0.40, "upmix_ambience": 0.42, "upmix_mono_width": 0.45, "upmix_haas_ms": 6.0},
    "mono_dome": {"upmix_vocal_lock": 0.72, "upmix_surround_wrap": 0.86, "upmix_height_lift": 0.78, "upmix_ambience": 0.85, "upmix_mono_width": 0.95, "upmix_haas_ms": 11.5},
}

_AP_PRIMES_48K = (131, 179, 227, 281, 193, 251)
_HAAS_WEIGHTS = (0.0, 0.0, 0.42, 0.47, 0.92, 1.00, 0.68, 0.77)


def apply_upmix_preset(params, preset_key: str) -> str:
    key = str(preset_key or "off").strip().lower()
    if key not in PRESET_VALUES:
        key = "off"
    params.set("upmix_preset", key, strict=False)
    if key != "off":
        for pk, pv in PRESET_VALUES[key].items():
            params.set(pk, pv, strict=False)
    return key


def _build_kendall_phase_diffusers(n_bins: int, freqs: np.ndarray) -> np.ndarray:
    rng = np.random.default_rng(612084)
    out = np.ones((6, n_bins), dtype=np.complex64)
    hi_w = np.clip((freqs - 120.0) / 140.0, 0.0, 1.0).astype(np.float64)
    for ch in range(6):
        steps = rng.uniform(-0.75, 0.75, size=n_bins)
        if ch % 2 == 1:
            steps = -steps + rng.uniform(-0.35, 0.35, size=n_bins)
        phi = np.cumsum(steps) * hi_w
        phi[0] = 0.0
        phi[-1] = 0.0
        out[ch] = np.exp(1j * phi).astype(np.complex64)
    return out


class _VectorSchroederAllPass:
    def __init__(self, delay_samples: int):
        self.m = max(16, int(delay_samples))
        self._ring = np.zeros(self.m, dtype=np.float32)
        self._pos = 0
        self._d = np.zeros(self.m, dtype=np.float32)
        self._y = np.zeros(self.m, dtype=np.float32)
        self._w = np.zeros(self.m, dtype=np.float32)

    def reset(self):
        self._ring.fill(0.0); self._pos = 0

    def process_inplace(self, buf: np.ndarray, n: int, g: float):
        if n <= 0 or abs(g) < 1e-5: return
        g32 = np.float32(max(-0.78, min(0.78, float(g))))
        m = self.m; ring = self._ring; pos = self._pos; off = 0
        while off < n:
            k = min(m, n - off); x = buf[off:off + k]; d = self._d[:k]
            first = min(k, m - pos)
            np.copyto(d[:first], ring[pos:pos + first])
            if first < k: np.copyto(d[first:k], ring[:k - first])
            y = self._y[:k]; np.multiply(x, g32, out=y); np.add(y, d, out=y)
            w = self._w[:k]; np.multiply(y, g32, out=w); np.subtract(x, w, out=w)
            np.copyto(x, y)
            np.copyto(ring[pos:pos + first], w[:first])
            if first < k: np.copyto(ring[:k - first], w[first:k])
            pos = (pos + k) % m; off += k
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
        self._buf.fill(0.0); self._w = 0

    def process_inplace(self, block_8ch: np.ndarray, frames: int, haas_ms: float):
        n = int(frames)
        if n <= 0: return
        cap = self.cap; w = self._w; pos = w % cap; first = min(n, cap - pos)
        self._buf[pos:pos + first] = block_8ch[:first, :8]
        if first < n: self._buf[:n - first] = block_8ch[first:n, :8]
        w_end = w + n; self._w = w_end
        hms = max(0.0, min(25.0, float(haas_ms)))
        if hms < 0.05: return
        if n > len(self._tmp): self._tmp = np.zeros(n, dtype=np.float32)
        tmp = self._tmp[:n]; sr_ms = self.sr / 1000.0
        for ch in range(2, 8):
            d_samp = min(self.max_delay, int(round(hms * _HAAS_WEIGHTS[ch] * sr_ms)))
            if d_samp <= 0: continue
            start = (w_end - n - d_samp) % cap; f1 = min(n, cap - start)
            np.copyto(tmp[:f1], self._buf[start:start + f1, ch])
            if f1 < n: np.copyto(tmp[f1:n], self._buf[:n - f1, ch])
            np.copyto(block_8ch[:n, ch], tmp)


class Upmixer612:
    N_FFT = 512
    HOP = 256
    N_BINS = N_FFT // 2 + 1

    def __init__(self, sample_rate: float = 48000.0, max_block: int = 4096):
        self.sr = float(sample_rate); self.max_block = max(1024, int(max_block))
        n_idx = np.arange(self.N_FFT, dtype=np.float32)
        self._win = np.sin(np.pi * n_idx / float(self.N_FFT)).astype(np.float32)
        freqs = np.fft.rfftfreq(self.N_FFT, d=1.0 / self.sr).astype(np.float32)
        self._freqs = freqs

        self._w_bass = np.clip((140.0 - freqs) / 60.0, 0.0, 1.0).astype(np.float32)
        lo_v = np.clip((freqs - 150.0) / 140.0, 0.0, 1.0)
        hi_v = np.clip((4800.0 - freqs) / 2000.0, 0.0, 1.0)
        self._w_vocal_band = (0.25 + 0.75 * (lo_v * hi_v)).astype(np.float32)
        ht_t = np.clip((freqs - 170.0) / 160.0, 0.0, 1.0)
        self._w_height_hp = (0.5 * (1.0 - np.cos(np.pi * ht_t))).astype(np.float32)
        air_t = np.clip((freqs - 900.0) / 1800.0, 0.0, 1.0)
        self._w_air = (0.5 * (1.0 - np.cos(np.pi * air_t))).astype(np.float32)
        mc_t = np.clip((freqs - 100.0) / 100.0, 0.0, 1.0)
        self._w_mono_hi = (0.5 * (1.0 - np.cos(np.pi * mc_t))).astype(np.float32)

        erb = 21.4 * np.log10(1.0 + 0.00437 * np.maximum(freqs, 1.0))
        phase_s = np.pi * 0.45 * erb
        self._erb_l = (0.28 + 0.72 * (np.cos(phase_s) ** 2)).astype(np.float32)
        self._erb_r = (0.28 + 0.72 * (np.sin(phase_s) ** 2)).astype(np.float32)
        phase_r = np.pi * 0.45 * erb + np.pi * 0.25
        self._erb_rl = (0.28 + 0.72 * (np.cos(phase_r) ** 2)).astype(np.float32)
        self._erb_rr = (0.28 + 0.72 * (np.sin(phase_r) ** 2)).astype(np.float32)
        self._phase_diff = _build_kendall_phase_diffusers(self.N_BINS, freqs)

        fifo_cap = max(self.max_block * 2 + self.N_FFT * 4, 8192)
        self._in_fifo = np.zeros((fifo_cap, 2), dtype=np.float32)
        self._out_fifo = np.zeros((fifo_cap, 8), dtype=np.float32)
        self._in_len = 0; self._out_len = 0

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

        self.preset = "off"; self.vocal_lock = 0.70; self.surround_wrap = 0.78; self.height_lift = 0.68
        self.ambience = 0.72; self.mono_width = 0.75; self.haas_ms = 9.5
        self.mean_coherence = 1.0; self.mono_blend = 0.0; self.transient_ratio = 0.0
        self.surround_share_pct = 0.0; self.height_share_pct = 0.0
        self.reset()

    @property
    def algorithmic_latency_samples(self) -> int: return self.N_FFT

    @property
    def algorithmic_latency_ms(self) -> float: return (self.N_FFT / self.sr) * 1000.0 if self.sr > 0 else 0.0

    def reset(self):
        self._in_fifo.fill(0.0); self._out_fifo.fill(0.0); self._frame_in.fill(0.0); self._ola_tail.fill(0.0)
        self._p_ll.fill(0.0); self._p_rr.fill(0.0); self._p_lr_re.fill(0.0); self._p_lr_im.fill(0.0)
        self._e_fast.fill(0.0); self._e_slow.fill(0.0)
        self._in_len = 0; self._out_len = self.HOP
        for ap in self._allpass: ap.reset()
        self._haas.reset()
        self.mean_coherence = 1.0; self.mono_blend = 0.0; self.transient_ratio = 0.0
        self.surround_share_pct = 0.0; self.height_share_pct = 0.0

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

        a_t = np.float32(0.28); om_a = np.float32(1.0) - a_t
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
        mono_inst = 1.0 if (diff_p / sum_p) < 0.015 else max(0.0, 1.0 - (diff_p / sum_p) / 0.14)
        if self.preset == "mono_dome":
            mono_inst = max(mono_inst, 0.90)
        self.mono_blend = 0.85 * self.mono_blend + 0.15 * mono_inst
        self.mean_coherence = 0.85 * self.mean_coherence + 0.15 * float(np.mean(gamma[4:120]))

        mag = np.sqrt(np.float32(0.5) * (ll_i + rr_i) + eps)
        self._e_fast = np.float32(0.45) * self._e_fast + np.float32(0.55) * mag
        self._e_slow = np.float32(0.90) * self._e_slow + np.float32(0.10) * mag
        trans = np.clip((self._e_fast - self._e_slow) / (self._e_fast + np.float32(1e-7)) * np.float32(1.6), np.float32(0.0), np.float32(1.0))
        sust = np.float32(1.0) - trans
        self.transient_ratio = 0.85 * self.transient_ratio + 0.15 * float(np.mean(trans[4:120]))

        # Avendano/Jot PAE: direct sound = coherent OR strongly panned; ambience = uncorrelated & balanced
        d_mask = np.clip(np.maximum(np.power(gamma, np.float32(1.25)), abs_psi), np.float32(0.0), np.float32(1.0))
        a_mask = np.sqrt(np.maximum(np.float32(0.0), np.float32(1.0) - d_mask * d_mask))

        v_lock = np.float32(max(0.0, min(1.0, self.vocal_lock)))
        wrap = np.float32(max(0.0, min(1.0, self.surround_wrap)))
        h_lift = np.float32(max(0.0, min(1.0, self.height_lift)))
        amb_g = np.float32(max(0.0, min(1.0, self.ambience)))
        m_wid = np.float32(max(0.0, min(1.0, self.mono_width)))
        m_blend = np.float32(self.mono_blend)
        s_blend = np.float32(1.0) - m_blend

        center_raw = d_mask * phi_pos * np.power(np.maximum(np.float32(0.0), np.float32(1.0) - abs_psi), np.float32(1.6))
        c_mask = np.clip(center_raw * (np.float32(0.25) + np.float32(0.75) * v_lock * self._w_vocal_band), np.float32(0.0), np.float32(1.0))

        nb = np.float32(1.0) - self._w_bass
        pan_l = np.clip(-psi * np.float32(1.25), np.float32(0.0), np.float32(1.0)) * d_mask * nb
        pan_r = np.clip(psi * np.float32(1.25), np.float32(0.0), np.float32(1.0)) * d_mask * nb
        pan_wide = np.clip(abs_psi * np.float32(1.25), np.float32(0.0), np.float32(1.0)) * d_mask * nb

        M = np.float32(0.5) * (L + R); S_diff = np.float32(0.5) * (L - R)

        V_c = (c_mask * v_lock) * M
        D_l = (d_mask * L) - V_c; D_r = (d_mask * R) - V_c
        s_diff_unpanned = (np.float32(1.0) - abs_psi) * S_diff * nb
        A_l = a_mask * L + (np.float32(0.75) + np.float32(0.40) * amb_g) * s_diff_unpanned
        A_r = a_mask * R - (np.float32(0.75) + np.float32(0.40) * amb_g) * s_diff_unpanned

        steer = np.clip(wrap * np.float32(0.84) * pan_wide, np.float32(0.0), np.float32(0.88))
        keep_f = np.sqrt(np.maximum(np.float32(0.36), np.float32(1.0) - steer * steer))
        front_amb_k = np.float32(0.28) * (np.float32(1.0) - np.float32(0.70) * amb_g)

        mono_front_keep = np.float32(0.78) + np.float32(0.25) * trans + np.float32(0.25) * v_lock * self._w_vocal_band
        mono_sustain = m_wid * self._w_mono_hi * (np.float32(0.38) + np.float32(0.62) * sust) * M
        mono_v_duck = np.float32(1.0) - np.float32(0.58) * v_lock * self._w_vocal_band * (np.float32(1.0) - np.float32(0.65) * self._w_air)
        mono_ht_sig = m_wid * self._w_height_hp * mono_v_duck * (np.float32(0.38) + np.float32(0.62) * sust) * (np.float32(0.75) + np.float32(0.65) * self._w_air) * M
        quad_j = np.complex64(1j)

        Y = self._Y_spec
        Y_fl_st = V_c + keep_f * D_l + front_amb_k * (a_mask * L) + self._w_bass * (np.float32(0.72) * L)
        Y_fr_st = V_c + keep_f * D_r + front_amb_k * (a_mask * R) + self._w_bass * (np.float32(0.72) * R)
        Y_fl_mo = mono_front_keep * M + self._w_bass * (np.float32(0.68) * M)
        Y[0] = s_blend * Y_fl_st + m_blend * Y_fl_mo
        Y[1] = s_blend * Y_fr_st + m_blend * Y_fl_mo

        sl_st = (wrap * np.float32(1.10)) * (pan_l * L + np.float32(0.40) * steer * D_l) + (np.float32(0.50) * wrap + np.float32(0.75) * amb_g) * A_l + (self._w_bass * wrap * np.float32(0.35)) * L
        sr_st = (wrap * np.float32(1.10)) * (pan_r * R + np.float32(0.40) * steer * D_r) + (np.float32(0.50) * wrap + np.float32(0.75) * amb_g) * A_r + (self._w_bass * wrap * np.float32(0.35)) * R
        sl_mo = (np.float32(0.55) + np.float32(0.58) * wrap) * self._erb_l * mono_sustain + (self._w_bass * wrap * np.float32(0.28)) * M
        sr_mo = ((np.float32(0.55) + np.float32(0.58) * wrap) * self._erb_r * mono_sustain) * quad_j + (self._w_bass * wrap * np.float32(0.28)) * M
        Y[2] = s_blend * sl_st + m_blend * sl_mo
        Y[3] = s_blend * sr_st + m_blend * sr_mo

        rl_st = (wrap * wrap * np.float32(0.52)) * pan_l * L + (wrap * amb_g * np.float32(1.10)) * (A_l + np.float32(0.35) * s_diff_unpanned) + (self._w_bass * wrap * np.float32(0.24)) * L
        rr_st = (wrap * wrap * np.float32(0.52)) * pan_r * R + (wrap * amb_g * np.float32(1.10)) * (A_r - np.float32(0.35) * s_diff_unpanned) + (self._w_bass * wrap * np.float32(0.24)) * R
        rl_mo = (np.float32(0.48) + np.float32(0.58) * wrap * amb_g) * self._erb_rl * mono_sustain
        rr_mo = ((np.float32(0.48) + np.float32(0.58) * wrap * amb_g) * self._erb_rr * mono_sustain) * quad_j
        Y[4] = s_blend * rl_st + m_blend * rl_mo
        Y[5] = s_blend * rr_st + m_blend * rr_mo

        vocal_duck = np.float32(1.0) - np.float32(0.75) * v_lock * c_mask * (np.float32(1.0) - np.float32(0.55) * self._w_air)
        ht_shape = h_lift * self._w_height_hp * vocal_duck * (np.float32(0.75) + np.float32(0.70) * self._w_air)
        tl_st = ht_shape * ((np.float32(0.58) + np.float32(0.85) * amb_g) * A_l + np.float32(0.42) * wrap * pan_l * L + np.float32(0.35) * sust * D_l)
        tr_st = ht_shape * ((np.float32(0.58) + np.float32(0.85) * amb_g) * A_r + np.float32(0.42) * wrap * pan_r * R + np.float32(0.35) * sust * D_r)
        tl_mo = (h_lift * np.float32(1.55)) * self._erb_l * mono_ht_sig
        tr_mo = ((h_lift * np.float32(1.55)) * self._erb_r * mono_ht_sig) * quad_j
        Y[6] = s_blend * tl_st + m_blend * tl_mo
        Y[7] = s_blend * tr_st + m_blend * tr_mo

        Y[2:8] *= self._phase_diff

        p_in = ll_i + rr_i
        p_ch = Y.real * Y.real + Y.imag * Y.imag
        p_out = np.sum(p_ch, axis=0)
        dome_comp = np.float32(1.0 + 0.08 * max(float(wrap), float(h_lift)))
        norm = np.clip(dome_comp * np.sqrt((p_in + eps) / (p_out + eps)), np.float32(0.15), np.float32(1.40))
        Y *= norm[None, :]

        e_tot = float(np.sum(p_out)) + 1e-12
        self.surround_share_pct = 0.85 * self.surround_share_pct + 0.15 * (100.0 * float(np.sum(p_ch[2:6])) / e_tot)
        self.height_share_pct = 0.85 * self.height_share_pct + 0.15 * (100.0 * float(np.sum(p_ch[6:8])) / e_tot)

        y_time = np.fft.irfft(Y, n=self.N_FFT, axis=1)
        y_time *= self._win[None, :]
        np.add(self._ola_tail, y_time[:, :self.HOP].T, out=self._hop_out)
        np.copyto(self._ola_tail, y_time[:, self.HOP:].T)

        ap_g = float(0.22 + 0.38 * max(float(amb_g), float(m_blend * m_wid)))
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
        if in_pos > 0 and rem_in > 0: self._in_fifo[:rem_in] = self._in_fifo[in_pos:in_len]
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
            "surround_pct": round(float(self.surround_share_pct), 0),
            "height_pct": round(float(self.height_share_pct), 0),
            "latency_ms": round(float(self.algorithmic_latency_ms), 2),
        }
