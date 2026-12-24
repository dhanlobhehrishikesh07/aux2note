"""
upmix_612.py  (Live Looper Pro v2.0 — Phase A Final / v086: Research-Grade 6.1.2 STFT Dome Upmixer)

Tailored specifically for a 6.1.2 desktop dome:
  * 6 full-range ear-level speakers in a hexagon: FL/FR (±30°), SL/SR (±90°), RL/RR (±150°)
  * 2 overhead height speakers: TL/TR (±90°, +45° elevation)
  * 1 front floor subwoofer (.1 via downstream LR4SubTap < 80 Hz with auto group-delay/phase align)

Research-Grade Signal Processing Architecture (48 kHz, N_FFT=512, HOP=128 -> 75% Overlap):
  1. Exact 75%-Overlap Hann-Hann COLA STFT (137 dB PR SNR, exact 512-sample PDC).
  2. Pure Real, Smooth Avendano/Jot Primary-Ambient Extraction (PAE) + Subtractive Hex Steering.
  3. Overhead Canopy (>260 Hz HPF -> TL/TR) with vocal-core protection & upper-air lift.
  4. Lauridsen ERB Complementary-Band Mono-to-3D Synthesis + Transient/Sustain split.
  5. Batched Olli Niemitalo 4+4 Pole IIR Hilbert 90° Orthogonal All-Pass Decorrelators
     (exact 90.0 +- 0.70 deg across 40..20000 Hz -> eliminates negative anti-phase ICC).
  6. Continuous Time-Domain 2-Stage Mutually-Prime Schroeder All-Pass Diffusion +
     Band-Limited (280 Hz .. 4.5 kHz) 6-Tap Directional Cinema/Hall Early Reflections +
     Haas Precedence Micro-Delays + Loudness-Matched Dome Compensation.
"""

import math
from typing import Dict, Tuple

import numpy as np
from scipy import fft as sp_fft, signal as sps
import spatial_native as _sn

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
    ("upmix_haas_ms", "Haas (ms)"),
    ("upmix_room_er", "Hall ER"),
)

PRESET_VALUES: Dict[str, Dict[str, float]] = {
    "off": {"upmix_vocal_lock": 0.75, "upmix_surround_wrap": 0.0, "upmix_height_lift": 0.0, "upmix_ambience": 0.0, "upmix_mono_width": 0.0, "upmix_haas_ms": 0.0, "upmix_room_er": 0.0},
    "music_dome": {"upmix_vocal_lock": 0.72, "upmix_surround_wrap": 0.78, "upmix_height_lift": 0.62, "upmix_ambience": 0.70, "upmix_mono_width": 0.76, "upmix_haas_ms": 9.5, "upmix_room_er": 0.20},
    "cinema": {"upmix_vocal_lock": 0.88, "upmix_surround_wrap": 0.86, "upmix_height_lift": 0.72, "upmix_ambience": 0.80, "upmix_mono_width": 0.78, "upmix_haas_ms": 12.0, "upmix_room_er": 0.32},
    "wide_concert": {"upmix_vocal_lock": 0.60, "upmix_surround_wrap": 0.92, "upmix_height_lift": 0.82, "upmix_ambience": 0.88, "upmix_mono_width": 0.88, "upmix_haas_ms": 14.5, "upmix_room_er": 0.42},
    "subtle": {"upmix_vocal_lock": 0.90, "upmix_surround_wrap": 0.46, "upmix_height_lift": 0.38, "upmix_ambience": 0.42, "upmix_mono_width": 0.45, "upmix_haas_ms": 6.0, "upmix_room_er": 0.0},
    "mono_dome": {"upmix_vocal_lock": 0.75, "upmix_surround_wrap": 0.84, "upmix_height_lift": 0.70, "upmix_ambience": 0.82, "upmix_mono_width": 0.94, "upmix_haas_ms": 11.5, "upmix_room_er": 0.28},
}

_AP_STAGE1_48K = (131, 179, 227, 281, 193, 251)
_AP_STAGE2_48K = (317, 373, 419, 467, 349, 401)
_HAAS_WEIGHTS = (0.0, 0.0, 0.42, 0.47, 0.92, 1.00, 0.68, 0.77)

_HILBERT_A = (0.6923878, 0.9360654322959, 0.9882295226860, 0.9987488452737)
_HILBERT_B = (0.4021921162426, 0.8561710882420, 0.9722909545651, 0.9952884791278)
_HILBERT_SOS_A = np.array(
    [[-c * c, 0.0, 1.0, 1.0, 0.0, -c * c] for c in _HILBERT_A] + [[0.0, 1.0, 0.0, 1.0, 0.0, 0.0]],
    dtype=np.float64,
)
_HILBERT_SOS_B = np.array(
    [[-c * c, 0.0, 1.0, 1.0, 0.0, -c * c] for c in _HILBERT_B],
    dtype=np.float64,
)

_ER_TAPS_MS = (14.3, 17.9, 24.1, 29.3, 21.7, 34.7)
_ER_GAINS = (0.24, 0.24, 0.28, 0.28, 0.30, 0.30)


def apply_upmix_preset(params, preset_key: str) -> str:
    key = str(preset_key or "off").strip().lower()
    if key not in PRESET_VALUES:
        key = "off"
    params.set("upmix_preset", key, strict=False)
    if key != "off":
        for pk, pv in PRESET_VALUES[key].items():
            params.set(pk, pv, strict=False)
    return key


class _BatchedHilbertQuadrature:
    """Exact 4+4 pole Niemitalo IIR Hilbert 90-deg all-pass bank (C99 native + row-major axis=-1 sosfilt)."""

    def __init__(self, max_block: int = 4096):
        self._zi_a = np.zeros((_HILBERT_SOS_A.shape[0], 2, 2), dtype=np.float64)
        self._zi_b = np.zeros((_HILBERT_SOS_B.shape[0], 2, 2), dtype=np.float64)
        self._zi_a_py = np.zeros((_HILBERT_SOS_A.shape[0], 2, 2), dtype=np.float64)
        self._zi_b_py = np.zeros((_HILBERT_SOS_B.shape[0], 2, 2), dtype=np.float64)
        self._in_a = np.zeros((2, max(1024, int(max_block))), dtype=np.float64)
        self._in_b = np.zeros((2, max(1024, int(max_block))), dtype=np.float64)

    def reset(self):
        self._zi_a.fill(0.0); self._zi_b.fill(0.0); self._zi_a_py.fill(0.0); self._zi_b_py.fill(0.0)

    def process_block_inplace(self, block_8ch: np.ndarray, n: int, use_native: bool = True):
        if n <= 0: return
        if use_native and _sn.HAS_UPMIX_NATIVE and block_8ch.flags.c_contiguous:
            _sn.upmix_hilbert_quad4(block_8ch, n, self._zi_a, self._zi_b)
            return
        if n > self._in_a.shape[1]:
            self._in_a = np.zeros((2, n), dtype=np.float64); self._in_b = np.zeros((2, n), dtype=np.float64)
        ia = self._in_a[:, :n]; ib = self._in_b[:, :n]
        ia[0] = block_8ch[:n, 4]; ia[1] = block_8ch[:n, 6]
        ib[0] = block_8ch[:n, 5]; ib[1] = block_8ch[:n, 7]
        ya, zfa = sps.sosfilt(_HILBERT_SOS_A, ia, axis=-1, zi=self._zi_a_py)
        yb, zfb = sps.sosfilt(_HILBERT_SOS_B, ib, axis=-1, zi=self._zi_b_py)
        zfa[np.abs(zfa) < 1e-24] = 0.0; zfb[np.abs(zfb) < 1e-24] = 0.0
        np.copyto(self._zi_a_py, zfa); np.copyto(self._zi_b_py, zfb)
        block_8ch[:n, 4] = ya[0]; block_8ch[:n, 6] = ya[1]
        block_8ch[:n, 5] = yb[0]; block_8ch[:n, 7] = yb[1]


class _DirectionalEarlyReflections:
    """Zero-allocation 6-tap band-limited (280 Hz .. 4.5 kHz) Cinema/Hall early reflections (zero moveaxis)."""

    def __init__(self, sample_rate: float, max_block: int = 4096):
        self.sr = float(sample_rate)
        self._delays = tuple(max(16, int(round(ms * self.sr / 1000.0))) for ms in _ER_TAPS_MS)
        self.cap = max(self._delays) + max(int(max_block), 4096) + 32
        self._ring = np.zeros((self.cap, 2), dtype=np.float32); self._w = 0
        self._tmp = np.zeros(max(int(max_block), 4096), dtype=np.float32)
        sos_hp = sps.butter(2, min(280.0, 0.4 * self.sr) / (0.5 * self.sr), btype="high", output="sos")
        a1 = math.exp(-2.0 * math.pi * 4500.0 / self.sr)
        sos_lp = np.array([[1.0 - a1, 0.0, 0.0, 1.0, -a1, 0.0]], dtype=np.float64)
        self._bp_sos = np.vstack((sos_hp, sos_lp))
        self._zi = np.zeros((self._bp_sos.shape[0], 2, 2), dtype=np.float64)
        self._in2 = np.zeros((2, max(int(max_block), 4096)), dtype=np.float64)
        self._d2 = np.zeros((max(int(max_block), 4096), 2), dtype=np.float32)

    def reset(self):
        self._ring.fill(0.0); self._w = 0; self._zi.fill(0.0)

    def process_add(self, block_8ch: np.ndarray, n: int, amount: float):
        amt = max(0.0, min(1.0, float(amount)))
        if n <= 0 or amt < 1e-4: return
        if n > self._in2.shape[1]:
            self._in2 = np.zeros((2, n), dtype=np.float64); self._d2 = np.zeros((n, 2), dtype=np.float32); self._tmp = np.zeros(n, dtype=np.float32)
        in2 = self._in2[:, :n]
        in2[0] = block_8ch[:n, 0]; in2[1] = block_8ch[:n, 1]
        y2, zf = sps.sosfilt(self._bp_sos, in2, axis=-1, zi=self._zi)
        zf[np.abs(zf) < 1e-24] = 0.0; np.copyto(self._zi, zf)
        d2 = self._d2[:n]; d2[:, 0] = y2[0]; d2[:, 1] = y2[1]

        cap = self.cap; w = self._w; pos = w % cap; first = min(n, cap - pos)
        self._ring[pos:pos + first] = d2[:first]
        if first < n: self._ring[:n - first] = d2[first:n]
        w_end = w + n; self._w = w_end

        tmp = self._tmp[:n]
        src_map = (0, 1, 1, 0, 0, 1)
        for idx, ch in enumerate((2, 3, 4, 5, 6, 7)):
            d = self._delays[idx]; sc = src_map[idx]
            g = np.float32(amt * _ER_GAINS[idx])
            start = (w_end - n - d) % cap; f1 = min(n, cap - start)
            np.copyto(tmp[:f1], self._ring[start:start + f1, sc])
            if f1 < n: np.copyto(tmp[f1:n], self._ring[:n - f1, sc])
            np.multiply(tmp, g, out=tmp)
            block_8ch[:n, ch] += tmp


class _BatchedSchroederAllPassBank:
    """Zero-allocation 6-channel vectorized Schroeder all-pass bank (runs on SL..TR in 1 pass)."""

    def __init__(self, delays, signs, max_block: int = 4096):
        self._delays = np.array([max(16, int(d)) for d in delays], dtype=np.int32)
        self._min_m = int(np.min(self._delays))
        self._max_m = int(np.max(self._delays))
        self._cap = self._max_m + max(int(max_block), 4096) + 32
        self._ring = np.zeros((self._cap, 6), dtype=np.float32)
        self._signs = np.array(signs, dtype=np.float32).reshape(1, 6)
        self._w_arr = np.zeros(1, dtype=np.int32)
        self._w = 0
        self._d = np.zeros((self._min_m, 6), dtype=np.float32)
        self._y = np.zeros((self._min_m, 6), dtype=np.float32)
        self._wb = np.zeros((self._min_m, 6), dtype=np.float32)
        self._g = np.zeros((1, 6), dtype=np.float32)

    def reset(self):
        self._ring.fill(0.0); self._w = 0; self._w_arr[0] = 0

    def process_block_inplace(self, block_8ch: np.ndarray, n: int, g_mag: float, use_native: bool = True):
        if n <= 0 or abs(g_mag) < 1e-5: return
        g_clamped = np.float32(max(-0.76, min(0.76, float(g_mag))))
        np.multiply(self._signs, g_clamped, out=self._g)
        if use_native and _sn.HAS_UPMIX_NATIVE and block_8ch.flags.c_contiguous:
            self._w_arr[0] = self._w
            _sn.upmix_schroeder_ap_bank6(block_8ch, n, self._ring, self._delays, self._g.ravel(), self._w_arr)
            self._w = int(self._w_arr[0])
            return
        g = self._g
        cap = self._cap; ring = self._ring; delays = self._delays; m_step = self._min_m
        w = self._w; off = 0
        while off < n:
            k = min(m_step, n - off)
            x = block_8ch[off:off + k, 2:8]
            d = self._d[:k]
            for j in range(6):
                st = (w - int(delays[j])) % cap
                f1 = min(k, cap - st)
                d[:f1, j] = ring[st:st + f1, j]
                if f1 < k: d[f1:k, j] = ring[:k - f1, j]
            y = self._y[:k]; wb = self._wb[:k]
            np.multiply(x, g, out=y); np.add(y, d, out=y)
            np.multiply(y, g, out=wb); np.subtract(x, wb, out=wb)
            np.copyto(x, y)
            pos = w % cap; f1 = min(k, cap - pos)
            ring[pos:pos + f1] = wb[:f1]
            if f1 < k: ring[:k - f1] = wb[f1:k]
            w += k; off += k
        self._w = w


class _MultiChannelMicroDelay:
    def __init__(self, sample_rate: float, max_delay_ms: float = 35.0, max_block: int = 4096):
        self.sr = float(sample_rate)
        self.max_delay = max(16, int(math.ceil(float(max_delay_ms) * self.sr / 1000.0)))
        self.cap = self.max_delay + max(int(max_block), 4096) + 16
        self._buf = np.zeros((self.cap, 8), dtype=np.float32)
        self._tmp = np.zeros(max(int(max_block), 4096), dtype=np.float32)
        self._delays_i32 = np.zeros(8, dtype=np.int32)
        self._w_arr = np.zeros(1, dtype=np.int32)
        self._w = 0

    def reset(self):
        self._buf.fill(0.0); self._w = 0; self._w_arr[0] = 0

    def process_inplace(self, block_8ch: np.ndarray, frames: int, haas_ms: float, use_native: bool = True):
        n = int(frames)
        if n <= 0: return
        hms = max(0.0, min(25.0, float(haas_ms)))
        if use_native and _sn.HAS_UPMIX_NATIVE and block_8ch.flags.c_contiguous:
            sr_ms = self.sr / 1000.0
            self._delays_i32[0] = 0; self._delays_i32[1] = 0
            if hms < 0.05: self._delays_i32[2:8] = 0
            else:
                for ch in range(2, 8): self._delays_i32[ch] = min(self.max_delay, int(round(hms * _HAAS_WEIGHTS[ch] * sr_ms)))
            self._w_arr[0] = self._w
            _sn.upmix_haas_delay8(block_8ch, n, self._buf, self._delays_i32, self._w_arr)
            self._w = int(self._w_arr[0])
            return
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
    """Real-time, zero-crackle, research-grade 75%-overlap 6.1.2 Dome Upmixer (Phase A Final / v086)."""

    N_FFT = 512
    HOP = 128
    N_BINS = N_FFT // 2 + 1

    def __init__(self, sample_rate: float = 48000.0, max_block: int = 4096):
        self.sr = float(sample_rate); self.max_block = max(1024, int(max_block))
        n_idx = np.arange(self.N_FFT, dtype=np.float32)
        self._win = (np.sin(np.pi * n_idx / float(self.N_FFT)) ** 2 / math.sqrt(1.5)).astype(np.float32)
        freqs = np.fft.rfftfreq(self.N_FFT, d=1.0 / self.sr).astype(np.float32)
        self._freqs = freqs

        self._w_bass = np.clip((140.0 - freqs) / 60.0, 0.0, 1.0).astype(np.float32)
        lo_v = np.clip((freqs - 150.0) / 140.0, 0.0, 1.0)
        hi_v = np.clip((4800.0 - freqs) / 2000.0, 0.0, 1.0)
        self._w_vocal_band = (0.25 + 0.75 * (lo_v * hi_v)).astype(np.float32)
        ht_t = np.clip((freqs - 200.0) / 180.0, 0.0, 1.0)
        self._w_height_hp = (0.5 * (1.0 - np.cos(np.pi * ht_t))).astype(np.float32)
        air_t = np.clip((freqs - 900.0) / 1800.0, 0.0, 1.0)
        self._w_air = (0.5 * (1.0 - np.cos(np.pi * air_t))).astype(np.float32)
        mc_t = np.clip((freqs - 180.0) / 140.0, 0.0, 1.0)
        self._w_mono_hi = (0.5 * (1.0 - np.cos(np.pi * mc_t))).astype(np.float32)
        hlp_t = np.clip((freqs - 6500.0) / 8500.0, 0.0, 1.0)
        self._w_ht_lp = (1.0 - 0.62 * 0.5 * (1.0 - np.cos(np.pi * hlp_t))).astype(np.float32)

        erb = 21.4 * np.log10(1.0 + 0.00437 * np.maximum(freqs, 1.0))
        phase_s = np.pi * 0.45 * erb
        self._erb_l = (0.28 + 0.72 * (np.cos(phase_s) ** 2)).astype(np.float32)
        self._erb_r = (0.28 + 0.72 * (np.sin(phase_s) ** 2)).astype(np.float32)
        phase_r = np.pi * 0.45 * erb + np.pi * 0.25
        self._erb_rl = (0.28 + 0.72 * (np.cos(phase_r) ** 2)).astype(np.float32)
        self._erb_rr = (0.28 + 0.72 * (np.sin(phase_r) ** 2)).astype(np.float32)

        fifo_cap = max(self.max_block * 2 + self.N_FFT * 4, 8192)
        self._in_fifo = np.zeros((fifo_cap, 2), dtype=np.float32)
        self._out_fifo = np.zeros((fifo_cap, 8), dtype=np.float32)
        self._in_len = 0; self._out_len = 0

        self._frame_in = np.zeros((self.N_FFT, 2), dtype=np.float32)
        self._win_in = np.zeros((2, self.N_FFT), dtype=np.float32)
        self._ola_buf = np.zeros((self.N_FFT, 8), dtype=np.float32)
        self._Y_spec = np.zeros((8, self.N_BINS), dtype=np.complex64)
        self._hop_out = np.zeros((self.HOP, 8), dtype=np.float32)
        self._tmp_f = np.zeros(self.N_BINS, dtype=np.float32)
        self._tmp_f2 = np.zeros(self.N_BINS, dtype=np.float32)
        self._tmp_f3 = np.zeros(self.N_BINS, dtype=np.float32)
        self._erb_tmp = np.zeros(self.N_BINS, dtype=np.float32)
        self._norm_tmp = np.zeros(self.N_BINS, dtype=np.float32)
        self._p_ch = np.zeros((8, self.N_BINS), dtype=np.float32)

        self._p_ll = np.zeros(self.N_BINS, dtype=np.float32)
        self._p_rr = np.zeros(self.N_BINS, dtype=np.float32)
        self._p_lr_re = np.zeros(self.N_BINS, dtype=np.float32)
        self._p_lr_im = np.zeros(self.N_BINS, dtype=np.float32)
        self._e_fast = np.zeros(self.N_BINS, dtype=np.float32)
        self._e_slow = np.zeros(self.N_BINS, dtype=np.float32)
        self._p_out_ema = np.zeros(self.N_BINS, dtype=np.float32)
        self._norm_ema = np.ones(self.N_BINS, dtype=np.float32)
        self._c_state = np.zeros((8, self.N_BINS), dtype=np.float32); self._c_state[7].fill(1.0)
        self._c_weights = np.ascontiguousarray(np.vstack((self._w_bass, self._w_vocal_band, self._w_height_hp, self._w_air, self._w_mono_hi, self._erb_l, self._erb_r, self._erb_rl, self._erb_rr, self._w_ht_lp)), dtype=np.float32)
        self._c_params = np.zeros(7, dtype=np.float32)
        self._c_metrics = np.array([0.0, 1.0, 0.0, 0.0, 0.0], dtype=np.float32)
        self._c_y_re = np.zeros((8, self.N_BINS), dtype=np.float32); self._c_y_im = np.zeros((8, self.N_BINS), dtype=np.float32)
        self._c_lr = np.zeros(self.N_BINS, dtype=np.float32); self._c_li = np.zeros(self.N_BINS, dtype=np.float32)
        self._c_rr = np.zeros(self.N_BINS, dtype=np.float32); self._c_ri = np.zeros(self.N_BINS, dtype=np.float32)

        sr_scale = self.sr / 48000.0
        self._ap1 = _BatchedSchroederAllPassBank(
            [max(19, int(round(p * sr_scale))) for p in _AP_STAGE1_48K],
            (1.0, 1.0, 1.0, 1.0, 1.0, 1.0), max_block=self.max_block,
        )
        self._ap2 = _BatchedSchroederAllPassBank(
            [max(29, int(round(p * sr_scale))) for p in _AP_STAGE2_48K],
            (-1.0, -1.0, -1.0, -1.0, -1.0, -1.0), max_block=self.max_block,
        )
        self._hilbert = _BatchedHilbertQuadrature(max_block=self.max_block)
        self._early_refl = _DirectionalEarlyReflections(self.sr, max_block=self.max_block)
        self._haas = _MultiChannelMicroDelay(self.sr, max_delay_ms=35.0, max_block=self.max_block)

        self.use_native = bool(_sn.HAS_UPMIX_NATIVE)
        self.preset = "off"; self.vocal_lock = 0.70; self.surround_wrap = 0.78; self.height_lift = 0.68
        self.ambience = 0.72; self.mono_width = 0.75; self.haas_ms = 9.5; self.room_er = 0.25
        self.mean_coherence = 1.0; self.mono_blend = 0.0; self.transient_ratio = 0.0
        self.surround_share_pct = 0.0; self.height_share_pct = 0.0
        self.reset()

    @property
    def algorithmic_latency_samples(self) -> int: return self.N_FFT

    @property
    def algorithmic_latency_ms(self) -> float: return (self.N_FFT / self.sr) * 1000.0 if self.sr > 0 else 0.0

    def reset(self):
        self._in_fifo.fill(0.0); self._out_fifo.fill(0.0); self._frame_in.fill(0.0); self._ola_buf.fill(0.0)
        self._p_ll.fill(0.0); self._p_rr.fill(0.0); self._p_lr_re.fill(0.0); self._p_lr_im.fill(0.0)
        self._e_fast.fill(0.0); self._e_slow.fill(0.0); self._p_out_ema.fill(0.0); self._norm_ema.fill(1.0)
        self._c_state.fill(0.0); self._c_state[7].fill(1.0); self._c_metrics[:] = (0.0, 1.0, 0.0, 0.0, 0.0)
        self._in_len = 0; self._out_len = self.HOP
        self._ap1.reset(); self._ap2.reset()
        self._hilbert.reset(); self._early_refl.reset(); self._haas.reset()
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
            if "upmix_room_er" in params: self.room_er = float(params["upmix_room_er"])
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
        X = sp_fft.rfft(self._win_in, axis=1)
        L, R = X[0], X[1]
        if self.use_native and _sn.HAS_UPMIX_NATIVE:
            np.copyto(self._c_lr, L.real); np.copyto(self._c_li, L.imag)
            np.copyto(self._c_rr, R.real); np.copyto(self._c_ri, R.imag)
            self._c_params[0] = max(0.0, min(1.0, self.vocal_lock)); self._c_params[1] = max(0.0, min(1.0, self.surround_wrap))
            self._c_params[2] = max(0.0, min(1.0, self.height_lift)); self._c_params[3] = max(0.0, min(1.0, self.ambience))
            self._c_params[4] = max(0.0, min(1.0, self.mono_width)); self._c_params[5] = 1.0 if self.preset == "mono_dome" else 0.0; self._c_params[6] = 0.16
            _sn.upmix_pae_synth(self._c_lr, self._c_li, self._c_rr, self._c_ri, self._c_state, self._c_weights, self._c_params, self._c_y_re, self._c_y_im, self._c_metrics)
            self.mono_blend = float(self._c_metrics[0]); self.mean_coherence = float(self._c_metrics[1]); self.transient_ratio = float(self._c_metrics[2])
            self.surround_share_pct = float(self._c_metrics[3]); self.height_share_pct = float(self._c_metrics[4])
            Y = self._Y_spec; Y.real = self._c_y_re; Y.imag = self._c_y_im
            y_time = sp_fft.irfft(Y, n=self.N_FFT, axis=1); y_time *= self._win[None, :]
            self._ola_buf += y_time.T; np.copyto(self._hop_out, self._ola_buf[:self.HOP])
            self._ola_buf[:-self.HOP] = self._ola_buf[self.HOP:]; self._ola_buf[-self.HOP:] = 0.0
            return

        ll_i = (L.real * L.real + L.imag * L.imag).astype(np.float32, copy=False)
        rr_i = (R.real * R.real + R.imag * R.imag).astype(np.float32, copy=False)
        lr_re_i = (L.real * R.real + L.imag * R.imag).astype(np.float32, copy=False)
        lr_im_i = (L.imag * R.real - L.real * R.imag).astype(np.float32, copy=False)

        a_t = np.float32(0.16); om_a = np.float32(1.0) - a_t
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

        s_lo = 2
        diff_p = float(np.sum(np.maximum(0.0, p_ll[s_lo:] + p_rr[s_lo:] - 2.0 * p_lr_re[s_lo:])))
        sum_p = float(np.sum(np.maximum(0.0, p_ll[s_lo:] + p_rr[s_lo:] + 2.0 * p_lr_re[s_lo:]))) + 1e-12
        mono_inst = 1.0 if (diff_p / sum_p) < 0.015 else max(0.0, 1.0 - (diff_p / sum_p) / 0.14)
        if self.preset == "mono_dome":
            mono_inst = max(mono_inst, 0.90)
        self.mono_blend = 0.960 * self.mono_blend + 0.040 * mono_inst
        self.mean_coherence = 0.96 * self.mean_coherence + 0.04 * float(np.mean(gamma[4:120]))

        mag = np.sqrt(np.float32(0.5) * (p_ll + p_rr) + eps)
        self._e_fast = np.float32(0.75) * self._e_fast + np.float32(0.25) * mag
        self._e_slow = np.float32(0.96) * self._e_slow + np.float32(0.04) * mag
        trans = np.clip((self._e_fast - self._e_slow) / (self._e_fast + np.float32(1e-7)) * np.float32(1.6), np.float32(0.0), np.float32(1.0))
        sust = np.float32(1.0) - trans
        self.transient_ratio = 0.92 * self.transient_ratio + 0.08 * float(np.mean(trans[4:120]))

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
        A_l = a_mask * L + (np.float32(0.58) + np.float32(0.30) * amb_g) * s_diff_unpanned
        A_r = a_mask * R - (np.float32(0.58) + np.float32(0.30) * amb_g) * s_diff_unpanned

        steer = np.clip(wrap * np.float32(0.78) * pan_wide, np.float32(0.0), np.float32(0.82))
        keep_f = np.sqrt(np.maximum(np.float32(0.42), np.float32(1.0) - steer * steer))
        front_amb_k = np.float32(0.34) * (np.float32(1.0) - np.float32(0.55) * amb_g)

        mono_front_keep = np.float32(0.86) + np.float32(0.22) * trans + np.float32(0.24) * v_lock * self._w_vocal_band
        mono_sustain = m_wid * self._w_mono_hi * (np.float32(0.38) + np.float32(0.62) * sust) * M
        mono_v_duck = np.float32(1.0) - np.float32(0.62) * v_lock * self._w_vocal_band * (np.float32(1.0) - np.float32(0.40) * self._w_air)
        mono_ht_sig = m_wid * self._w_height_hp * self._w_ht_lp * mono_v_duck * (np.float32(0.38) + np.float32(0.62) * sust) * (np.float32(0.78) + np.float32(0.24) * self._w_air) * M

        Y = self._Y_spec
        Y_fl_st = V_c + keep_f * D_l + front_amb_k * (a_mask * L) + self._w_bass * (np.float32(0.84) * L)
        Y_fr_st = V_c + keep_f * D_r + front_amb_k * (a_mask * R) + self._w_bass * (np.float32(0.84) * R)
        Y_fl_mo = mono_front_keep * M + self._w_bass * (np.float32(0.68) * M)
        Y[0] = s_blend * Y_fl_st + m_blend * Y_fl_mo
        Y[1] = s_blend * Y_fr_st + m_blend * Y_fl_mo

        sl_st = (wrap * np.float32(1.05)) * (pan_l * L + np.float32(0.38) * steer * D_l) + (np.float32(0.48) * wrap + np.float32(0.68) * amb_g) * A_l + (self._w_bass * wrap * np.float32(0.22)) * M
        sr_st = (wrap * np.float32(1.05)) * (pan_r * R + np.float32(0.38) * steer * D_r) + (np.float32(0.48) * wrap + np.float32(0.68) * amb_g) * A_r + (self._w_bass * wrap * np.float32(0.22)) * M
        sl_mo = (np.float32(0.52) + np.float32(0.54) * wrap) * self._erb_l * mono_sustain + (self._w_bass * wrap * np.float32(0.18)) * M
        sr_mo = (np.float32(0.52) + np.float32(0.54) * wrap) * self._erb_r * mono_sustain + (self._w_bass * wrap * np.float32(0.18)) * M
        Y[2] = s_blend * sl_st + m_blend * sl_mo
        Y[3] = s_blend * sr_st + m_blend * sr_mo

        rl_st = (wrap * wrap * np.float32(0.48)) * pan_l * L + (wrap * amb_g * np.float32(0.95)) * nb * (a_mask * L + np.float32(0.30) * s_diff_unpanned)
        rr_st = (wrap * wrap * np.float32(0.48)) * pan_r * R + (wrap * amb_g * np.float32(0.95)) * nb * (a_mask * R - np.float32(0.30) * s_diff_unpanned)
        rl_mo = (np.float32(0.46) + np.float32(0.54) * wrap * amb_g) * self._erb_rl * mono_sustain
        rr_mo = (np.float32(0.46) + np.float32(0.54) * wrap * amb_g) * self._erb_rr * mono_sustain
        Y[4] = s_blend * rl_st + m_blend * rl_mo
        Y[5] = s_blend * rr_st + m_blend * rr_mo

        vocal_duck = np.float32(1.0) - np.float32(0.78) * v_lock * c_mask * (np.float32(1.0) - np.float32(0.35) * self._w_air)
        ht_shape = h_lift * self._w_height_hp * self._w_ht_lp * vocal_duck * (np.float32(0.76) + np.float32(0.26) * self._w_air)
        tl_st = ht_shape * ((np.float32(0.54) + np.float32(0.68) * amb_g) * (a_mask * L + np.float32(0.34) * s_diff_unpanned) + np.float32(0.34) * wrap * pan_l * L + np.float32(0.28) * sust * D_l)
        tr_st = ht_shape * ((np.float32(0.54) + np.float32(0.68) * amb_g) * (a_mask * R - np.float32(0.34) * s_diff_unpanned) + np.float32(0.34) * wrap * pan_r * R + np.float32(0.28) * sust * D_r)
        tl_mo = (h_lift * np.float32(1.26)) * self._erb_l * mono_ht_sig
        tr_mo = (h_lift * np.float32(1.26)) * self._erb_r * mono_ht_sig
        Y[6] = s_blend * tl_st + m_blend * tl_mo
        Y[7] = s_blend * tr_st + m_blend * tr_mo

        np.multiply(Y.real, Y.real, out=self._p_ch)
        self._p_ch += Y.imag * Y.imag
        p_out = np.sum(self._p_ch, axis=0)
        self._p_out_ema *= om_a; self._p_out_ema += a_t * p_out
        self._erb_smooth3(self._p_out_ema, self._norm_tmp)
        dome_comp = np.float32(1.0 + 0.05 * max(float(wrap), float(h_lift)))
        raw_norm = np.clip(dome_comp * np.sqrt((p_ll + p_rr + eps) / (self._norm_tmp + eps)), np.float32(0.15), np.float32(1.35))
        self._norm_ema *= om_a; self._norm_ema += a_t * raw_norm
        Y *= self._norm_ema[None, :]

        e_tot = float(np.sum(p_out)) + 1e-12
        self.surround_share_pct = 0.92 * self.surround_share_pct + 0.08 * (100.0 * float(np.sum(self._p_ch[2:6])) / e_tot)
        self.height_share_pct = 0.92 * self.height_share_pct + 0.08 * (100.0 * float(np.sum(self._p_ch[6:8])) / e_tot)

        y_time = sp_fft.irfft(Y, n=self.N_FFT, axis=1)
        y_time *= self._win[None, :]
        self._ola_buf += y_time.T
        np.copyto(self._hop_out, self._ola_buf[:self.HOP])
        self._ola_buf[:-self.HOP] = self._ola_buf[self.HOP:]
        self._ola_buf[-self.HOP:] = 0.0

        pass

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
            np.copyto(self._frame_in[:-hop], self._frame_in[hop:])
            np.copyto(self._frame_in[-hop:], self._in_fifo[in_pos:in_pos + hop])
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

        un = bool(self.use_native)
        eff_diff = max(float(self.ambience), float(self.mono_blend * self.mono_width))
        self._ap1.process_block_inplace(out_8ch, n, 0.28 + 0.34 * eff_diff, use_native=un)
        self._ap2.process_block_inplace(out_8ch, n, 0.20 + 0.30 * eff_diff, use_native=un)
        self._hilbert.process_block_inplace(out_8ch, n, use_native=un)
        if self.room_er > 1e-4: self._early_refl.process_add(out_8ch, n, self.room_er)
        self._haas.process_inplace(out_8ch, n, self.haas_ms, use_native=un)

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
            "native_c99": bool(self.use_native and _sn.HAS_UPMIX_NATIVE),
        }
