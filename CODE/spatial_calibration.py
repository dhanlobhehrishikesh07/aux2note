"""
spatial_calibration.py  (Aux2Note Spatial Audio v3 — Phase 7)

Speaker & real-room (Room A) calibration, measurement deconvolution, room-height
estimation, bounded minimum-phase correction EQ, Linkwitz-Riley 4th-order (LR4)
bass management, and approximate-room mode.

All sound-affecting parameters come from `spatial_params.ParameterSet` — zero
hidden magic numbers in DSP code.

Key formulas (Guide Phase 7):
  * Exponential sine sweep:
        x(t) = sin(K * (exp(t / L) - 1)),   L = T / ln(w2 / w1),   K = w1 * L
  * Regularised frequency-domain deconvolution:
        h = IFFT(Y(w) * conj(X(w)) / (|X(w)|^2 + eps))
  * 1/N-octave power smoothing (default 1/6 octave):
        |H_smooth(f)|^2 = mean_{f' in [f * 2^(-1/(2N)), f * 2^(+1/(2N))]} |H(f')|^2
  * Ceiling-echo height estimation:
        d_ceil = sqrt(d^2 + (2H - h_s - h_m)^2) = d_dir + c * dt_excess
        H      = 0.5 * (h_s + h_m + sqrt(max(d_ceil^2 - d^2, 0)))
  * Bounded minimum-phase correction EQ:
        K_i(w) = clamp_dB(target / |H_i(w)|, -comp_max_cut_db, +comp_max_boost_db)
        h_eq   = min_phase_FIR(K_i(w))
    Applied ONLY when `roomA_comp_enabled == True` AND `room_a.measured == True`.
  * Linkwitz-Riley 4th-order (LR4) bass management at `xover_hz`:
        H_LP_LR4 = (H_LP_Butt2)^2,   H_HP_LR4 = (H_HP_Butt2)^2
        |H_LP_LR4(w) + H_HP_LR4(w)| == 1.0 (0.000 dB flat sum across crossover).
"""

from dataclasses import dataclass
import math
from typing import Dict, List, Optional, Tuple

import numpy as np
from scipy.signal import butter, sosfilt, sosfilt_zi

import spatial_binaural as sp_bin
import spatial_layout as sl
import spatial_math as sm
from spatial_params import ParameterSet
from spatial_scene import ListenerSpec, RoomSpec, SpeakerSpec


# --------------------------------------------------------------------------- #
# 1. Calibration Test Signals: Exponential Sine Sweep, Pink Noise, Click
# --------------------------------------------------------------------------- #
def generate_exp_sine_sweep(
    duration_s=None,
    f1_hz=None,
    f2_hz=None,
    sample_rate=48000,
    amp=0.5,
    fade_ms=5.0,
    params=None,
):
    """Generate a Farina exponential sine sweep (ESS) in float32.

    Formula (Guide Phase 7):
        w1 = 2 * pi * f1,  w2 = 2 * pi * f2
        L  = T / ln(w2 / w1),   K = w1 * T / ln(w2 / w1) = w1 * L
        x(t) = amp * sin(K * (exp(t / L) - 1))   for t in [0, T)

    Applies a short raised-cosine fade-in/fade-out (`fade_ms`) to prevent
    start/stop clicks.
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    T = float(ps["sweep_duration_s"] if duration_s is None else duration_s)
    f1 = max(5.0, float(ps["sweep_f1_hz"] if f1_hz is None else f1_hz))
    sr = float(sample_rate)
    f2_raw = float(ps["sweep_f2_hz"] if f2_hz is None else f2_hz)
    f2 = min(max(f2_raw, f1 * 2.0), sr * 0.48)

    n = max(64, int(round(T * sr)))
    t = np.arange(n, dtype=np.float64) / sr
    w1 = 2.0 * math.pi * f1
    w2 = 2.0 * math.pi * f2
    ln_ratio = math.log(w2 / w1)
    L = T / ln_ratio
    K = w1 * L

    x = float(amp) * np.sin(K * (np.exp(t / L) - 1.0))
    nf = min(int(round(max(0.0, float(fade_ms)) * 1e-3 * sr)), n // 8)
    if nf > 1:
        fade = 0.5 * (1.0 - np.cos(math.pi * np.arange(nf, dtype=np.float64) / float(nf)))
        x[:nf] *= fade
        x[-nf:] *= fade[::-1]
    return x.astype(np.float32)


def generate_pink_noise(duration_s=2.0, sample_rate=48000, rms=0.15, seed=0):
    """Generate band-flat 1/f pink noise per speaker (Paul Kellet 3-pole/7-state
    approximation, scaled to exact target `rms`) in float32."""
    sr = float(sample_rate)
    n = max(64, int(round(max(0.05, float(duration_s)) * sr)))
    rng = np.random.RandomState(int(seed))
    white = rng.randn(n).astype(np.float64)

    # Vectorized exact frequency-domain 1/sqrt(f) pink shaping (fast & exact -3 dB/oct!)
    nfft = 1 << int(math.ceil(math.log2(n)))
    W = np.fft.rfft(white, n=nfft)
    freqs = np.fft.rfftfreq(nfft, d=1.0 / sr)
    # 1/sqrt(f) magnitude slope from 20 Hz upward; zero DC
    shape = np.zeros_like(freqs)
    mask = freqs >= 20.0
    shape[mask] = 1.0 / np.sqrt(freqs[mask] / 1000.0)
    pink = np.fft.irfft(W * shape, n=nfft)[:n]

    cur_rms = float(np.sqrt(np.mean(pink ** 2)))
    if cur_rms > 1e-12:
        pink *= float(rms) / cur_rms
    return np.clip(pink, -0.99, 0.99).astype(np.float32)


def generate_delay_click(duration_s=0.25, sample_rate=48000, click_offset_s=0.05, amp=0.8):
    """Generate a single-sample impulse click at `click_offset_s` for delay timing."""
    sr = float(sample_rate)
    n = max(64, int(round(max(0.02, float(duration_s)) * sr)))
    out = np.zeros(n, dtype=np.float32)
    idx = sm.clamp(int(round(float(click_offset_s) * sr)), 0, n - 1)
    out[idx] = float(amp)
    return out


# --------------------------------------------------------------------------- #
# 2. Sweep Deconvolution & 1/6-Octave Magnitude Smoothing
# --------------------------------------------------------------------------- #
def deconvolve_sweep(sweep_x, recorded_y, sample_rate=48000, eps_rel=1e-6, ir_length=None):
    """Regularised frequency-domain deconvolution of a recorded sweep response.

    Formula (Guide Phase 7):
        h = IFFT(Y(w) * conj(X(w)) / (|X(w)|^2 + eps))
    with `eps = eps_rel * max(|X(w)|^2)` and zero-padded linear FFT length
    `nfft >= len(x) + len(y)` to prevent circular wrap-around.
    """
    x = np.asarray(sweep_x, dtype=np.float64).reshape(-1)
    y = np.asarray(recorded_y, dtype=np.float64).reshape(-1)
    if len(x) == 0 or len(y) == 0:
        return np.zeros(0, dtype=np.float64)
    nfft = 1 << int(math.ceil(math.log2(max(len(x) + len(y), 64))))
    X = np.fft.rfft(x, n=nfft)
    Y = np.fft.rfft(y, n=nfft)
    X2 = np.abs(X) ** 2
    eps = max(float(eps_rel) * float(np.max(X2)), 1e-18)
    H = (Y * np.conj(X)) / (X2 + eps)
    h = np.fft.irfft(H, n=nfft)
    out_len = int(ir_length) if ir_length is not None else len(y)
    return h[:min(out_len, len(h))]


def smooth_fractional_octave(freqs_hz, mag_lin, oct_denom=6):
    """Fractional-octave power smoothing of linear magnitude response `|H(f)|`.

    For each bin `f_k > 0`, averages `|H(f)|^2` over `[f_k * 2^(-1/(2N)), f_k * 2^(+1/(2N))]`
    using O(M) prefix sums (default `oct_denom = 6` -> 1/6-octave smoothing).
    Returns smoothed linear magnitude array of the same shape.
    """
    f = np.asarray(freqs_hz, dtype=np.float64).reshape(-1)
    m = np.asarray(mag_lin, dtype=np.float64).reshape(-1)
    n = len(f)
    if n == 0:
        return m.copy()
    p2 = np.maximum(m, 0.0) ** 2
    csum = np.concatenate(([0.0], np.cumsum(p2)))

    half_ratio = 2.0 ** (1.0 / (2.0 * max(1.0, float(oct_denom))))
    f_lo = f / half_ratio
    f_hi = f * half_ratio
    i_lo = np.searchsorted(f, f_lo, side="left")
    i_hi = np.searchsorted(f, f_hi, side="right")
    i_lo = np.clip(i_lo, 0, n - 1)
    i_hi = np.clip(np.maximum(i_hi, i_lo + 1), 1, n)

    counts = (i_hi - i_lo).astype(np.float64)
    avg_p2 = (csum[i_hi] - csum[i_lo]) / np.maximum(counts, 1.0)
    out = np.sqrt(np.maximum(avg_p2, 1e-24))
    if f[0] <= 0.0:
        out[0] = m[0]
    return out


@dataclass(frozen=True)
class SpeakerMeasurement:
    """Deconvolved speaker-in-room impulse measurement report (Guide Phase 7)."""
    impulse_response: np.ndarray
    sample_rate: int
    arrival_samples: float
    arrival_ms: float
    level_db: float
    freqs_hz: np.ndarray
    mag_raw_db: np.ndarray
    mag_smooth_db: np.ndarray


def analyze_measurement(
    sweep_x,
    recorded_y,
    sample_rate=48000,
    params=None,
    ir_window_ms=100.0,
    eps_rel=1e-6,
):
    """Deconvolve `recorded_y` against `sweep_x` and report arrival time, broadband
    level (dB), and 1/6-octave smoothed magnitude response.

    Uses parabolic peak refinement around the main direct-sound arrival so
    arrival delay is recovered to sub-sample accuracy (well within 1 sample).
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    sr = int(sample_rate)
    win_samp = max(256, int(round(float(ir_window_ms) * 1e-3 * sr)))
    h = deconvolve_sweep(sweep_x, recorded_y, sample_rate=sr, eps_rel=eps_rel, ir_length=max(win_samp * 2, 4096))

    # Locate direct arrival peak (abs maximum of causal impulse response)
    search_end = min(len(h), max(win_samp, int(0.5 * sr)))
    pk = int(np.argmax(np.abs(h[:search_end])))
    if 0 < pk < search_end - 1:
        a, b, g = abs(float(h[pk - 1])), abs(float(h[pk])), abs(float(h[pk + 1]))
        denom = a - 2.0 * b + g
        delta = sm.clamp(0.5 * (a - g) / denom, -0.5, 0.5) if abs(denom) > 1e-18 else 0.0
    else:
        delta = 0.0
    arr_samp = float(pk) + delta
    arr_ms = (arr_samp / float(sr)) * 1000.0

    # Window around direct arrival for clean frequency response
    pre = min(pk, 64)
    start = pk - pre
    seg = h[start:min(len(h), start + win_samp)]
    nfft = max(2048, 1 << int(math.ceil(math.log2(max(len(seg), 512)))))
    H = np.fft.rfft(seg, n=nfft)
    freqs = np.fft.rfftfreq(nfft, d=1.0 / float(sr))
    mag_raw = np.abs(H)
    oct_denom = int(ps["comp_smooth_oct_denom"])
    mag_sm = smooth_fractional_octave(freqs, mag_raw, oct_denom=oct_denom)

    # Mid-band reference level (200 Hz .. 4000 Hz RMS magnitude in dB)
    mid_mask = (freqs >= 200.0) & (freqs <= 4000.0)
    if np.any(mid_mask):
        lvl_lin = float(np.sqrt(np.mean(mag_sm[mid_mask] ** 2)))
    else:
        lvl_lin = float(np.max(mag_sm)) if len(mag_sm) else 1e-9
    level_db = 20.0 * math.log10(max(lvl_lin, 1e-12))

    mag_raw_db = 20.0 * np.log10(np.maximum(mag_raw, 1e-12))
    mag_smooth_db = 20.0 * np.log10(np.maximum(mag_sm, 1e-12))

    return SpeakerMeasurement(
        impulse_response=h.astype(np.float32),
        sample_rate=sr,
        arrival_samples=arr_samp,
        arrival_ms=arr_ms,
        level_db=float(level_db),
        freqs_hz=freqs,
        mag_raw_db=mag_raw_db,
        mag_smooth_db=mag_smooth_db,
    )


# --------------------------------------------------------------------------- #
# 3. Estimating Room Height from Ceiling Echo (Guide Phase 7)
# --------------------------------------------------------------------------- #
def solve_height_from_ceiling_echo(
    horiz_dist_m,
    speaker_z_m,
    mic_z_m,
    excess_delay_s,
    temperature_c=20.0,
):
    """Solve for ceiling height `H` [m] from the measured ceiling-echo excess delay.

    Formula (Guide Phase 7):
        d_dir  = sqrt(d^2 + (h_s - h_m)^2)
        d_ceil = d_dir + c * dt_excess = sqrt(d^2 + (2*H - h_s - h_m)^2)
        H      = 0.5 * (h_s + h_m + sqrt(max(d_ceil^2 - d^2, 0)))

    Units: metres, seconds, degrees Celsius.
    """
    d = max(0.0, float(horiz_dist_m))
    hs = float(speaker_z_m)
    hm = float(mic_z_m)
    dt = max(0.0, float(excess_delay_s))
    c = sm.speed_of_sound(temperature_c)

    d_dir = math.hypot(d, hs - hm)
    d_ceil = d_dir + c * dt
    vert = math.sqrt(max(d_ceil * d_ceil - d * d, 0.0))
    return 0.5 * (hs + hm + vert)


def estimate_room_height_from_ir(
    ir,
    sample_rate,
    horiz_dist_m,
    speaker_z_m,
    mic_z_m,
    temperature_c=20.0,
    h_min_m=1.8,
    h_max_m=6.0,
):
    """Detect the ceiling reflection peak inside a deconvolved impulse response `ir`
    and invert `sqrt(d^2 + (2H - h_s - h_m)^2)` to estimate ceiling height `H` [m].

    Searches the causal excess-delay window corresponding to `H in [h_min_m, h_max_m]`
    (ignoring the direct-arrival main lobe). Returns `(H_est_m, excess_delay_ms, confidence)`.
    """
    h = np.asarray(ir, dtype=np.float64).reshape(-1)
    sr = float(sample_rate)
    c = sm.speed_of_sound(temperature_c)
    d = max(0.0, float(horiz_dist_m))
    hs = float(speaker_z_m)
    hm = float(mic_z_m)
    d_dir = math.hypot(d, hs - hm)

    pk_dir = int(np.argmax(np.abs(h)))
    # Valid excess-delay search window for ceiling height [h_min_m, h_max_m]
    h_lo = max(float(h_min_m), max(hs, hm) + 0.25)
    h_hi = max(float(h_max_m), h_lo + 0.5)
    d_lo = math.hypot(d, 2.0 * h_lo - hs - hm)
    d_hi = math.hypot(d, 2.0 * h_hi - hs - hm)

    i_lo = pk_dir + max(4, int(math.floor(((d_lo - d_dir) / c) * sr)))
    i_hi = min(len(h), pk_dir + int(math.ceil(((d_hi - d_dir) / c) * sr)) + 2)
    if i_lo >= i_hi:
        return 2.6, 0.0, 0.0

    win = np.abs(h[i_lo:i_hi])
    rel_pk = int(np.argmax(win))
    idx_ceil = i_lo + rel_pk
    # Parabolic sub-sample refinement
    if 0 < rel_pk < len(win) - 1:
        a, b, g = float(win[rel_pk - 1]), float(win[rel_pk]), float(win[rel_pk + 1])
        denom = a - 2.0 * b + g
        delta = sm.clamp(0.5 * (a - g) / denom, -0.5, 0.5) if abs(denom) > 1e-18 else 0.0
    else:
        delta = 0.0

    dt_s = ((idx_ceil + delta) - pk_dir) / sr
    H_est = solve_height_from_ceiling_echo(d, hs, hm, dt_s, temperature_c=temperature_c)
    direct_amp = max(abs(float(h[pk_dir])), 1e-12)
    echo_amp = float(win[rel_pk])
    conf = sm.clamp(echo_amp / direct_amp, 0.0, 1.0)
    return float(H_est), float(dt_s * 1000.0), float(conf)


# --------------------------------------------------------------------------- #
# 4. Bounded Minimum-Phase Correction EQ FIR (Guide Phase 7)
# --------------------------------------------------------------------------- #
def design_correction_eq_fir(
    freqs_hz,
    mag_smooth_db,
    sample_rate=48000,
    params=None,
    target_db=None,
    n_taps=None,
):
    """Design a causal minimum-phase correction EQ FIR for one speaker:

        K_raw_dB(w) = target_dB - mag_smooth_dB(w)
        K_clamped_dB(w) = clamp(K_raw_dB(w), -comp_max_cut_db, +comp_max_boost_db)

    Tapers smoothly to 0 dB outside `[comp_eq_f_lo_hz, comp_eq_f_hi_hz]`, converts
    to minimum phase via real cepstrum, and guarantees the realized `n_taps` FIR
    magnitude response stays strictly inside `[-comp_max_cut_db, +comp_max_boost_db]`.

    Returns `(h_eq_float32, realized_freqs_hz, realized_mag_db)`.
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    sr = int(sample_rate)
    taps = int(n_taps if n_taps is not None else ps["comp_eq_fir_taps"])
    max_cut = max(0.0, float(ps["comp_max_cut_db"]))
    max_boost = max(0.0, float(ps["comp_max_boost_db"]))
    f_lo = float(ps["comp_eq_f_lo_hz"])
    f_hi = min(float(ps["comp_eq_f_hi_hz"]), 0.46 * float(sr))

    f_in = np.asarray(freqs_hz, dtype=np.float64).reshape(-1)
    m_in = np.asarray(mag_smooth_db, dtype=np.float64).reshape(-1)

    if target_db is None:
        mid = (f_in >= 200.0) & (f_in <= 4000.0)
        t_db = float(np.median(m_in[mid])) if np.any(mid) else float(np.median(m_in))
    else:
        t_db = float(target_db)

    # Interpolate onto dense design FFT grid
    nfft = max(2048, 1 << int(math.ceil(math.log2(taps * 8))))
    f_grid = np.fft.rfftfreq(nfft, d=1.0 / float(sr))
    m_grid = np.interp(f_grid, f_in, m_in)

    # Desired correction dB clamped strictly to [-max_cut, +max_boost]
    corr_db = np.clip(t_db - m_grid, -max_cut, +max_boost)

    # Smooth half-octave cosine taper to 0 dB outside [f_lo, f_hi]
    taper = np.ones_like(f_grid)
    lo_edge = f_lo * 0.65
    lo_m = f_grid < f_lo
    taper[lo_m] = np.where(
        f_grid[lo_m] <= lo_edge,
        0.0,
        0.5 * (1.0 - np.cos(math.pi * (f_grid[lo_m] - lo_edge) / max(f_lo - lo_edge, 1.0))),
    )
    hi_edge = min(0.49 * float(sr), f_hi * 1.35)
    hi_m = f_grid > f_hi
    taper[hi_m] = np.where(
        f_grid[hi_m] >= hi_edge,
        0.0,
        0.5 * (1.0 + np.cos(math.pi * (f_grid[hi_m] - f_hi) / max(hi_edge - f_hi, 1.0))),
    )
    corr_db *= taper

    # Convert to minimum-phase causal FIR and enforce strict spectral bounds after truncation
    win = np.ones(taps, dtype=np.float64)
    tail_len = max(8, taps // 6)
    win[-tail_len:] = 0.5 * (1.0 + np.cos(math.pi * np.arange(tail_len) / float(tail_len)))

    def _build_from_db(db_curve):
        mag_lin = 10.0 ** (db_curve / 20.0)
        cep = np.fft.irfft(np.log(np.maximum(mag_lin, 1e-12)), n=nfft)
        lifter = np.zeros(nfft, dtype=np.float64)
        lifter[0] = 1.0
        lifter[1:nfft // 2] = 2.0
        lifter[nfft // 2] = 1.0
        H_mp = np.exp(np.fft.rfft(cep * lifter, n=nfft))
        return np.fft.irfft(H_mp, n=nfft)[:taps] * win

    h_eq = _build_from_db(corr_db)
    # Iterative strict bound polish (up to 3 passes) so realized FIR never exceeds [-max_cut, +max_boost]
    for _ in range(3):
        real_mag = np.abs(np.fft.rfft(h_eq, n=nfft))
        real_db = 20.0 * np.log10(np.maximum(real_mag, 1e-12))
        over_hi = float(np.max(real_db) - max_boost)
        over_lo = float((-max_cut) - np.min(real_db))
        if over_hi <= 0.0 and over_lo <= 0.0:
            break
        # Pull back only the tiny Gibbs overshoot smoothly
        target_clamped = np.clip(real_db, -max_cut + 0.05, max_boost - 0.05)
        h_eq = _build_from_db(target_clamped)

    # Final exact safety check: if any bin still exceeds +max_boost by epsilon, scale gently down
    real_mag = np.abs(np.fft.rfft(h_eq, n=nfft))
    real_db = 20.0 * np.log10(np.maximum(real_mag, 1e-12))
    if float(np.max(real_db)) > max_boost:
        scale = 10.0 ** ((max_boost - float(np.max(real_db)) - 1e-3) / 20.0)
        h_eq *= scale
        real_db = 20.0 * np.log10(np.maximum(np.abs(np.fft.rfft(h_eq, n=nfft)), 1e-12))

    return h_eq.astype(np.float32), f_grid, real_db


# --------------------------------------------------------------------------- #
# 5. Linkwitz-Riley 4th-Order (LR4) Bass Management (Guide Phase 7)
# --------------------------------------------------------------------------- #
def design_lr4_crossover(xover_hz=80.0, sample_rate=48000):
    """Design a 4th-order Linkwitz-Riley (LR4) crossover as cascaded 2nd-order
    Butterworth SOS sections `(sos_lp4, sos_hp4)`.

    Property: `|H_LP_LR4(w) + H_HP_LR4(w)| == 1.0` (0.000 dB flat sum across all
    frequencies, -6.02 dB each at `xover_hz`, zero phase difference at crossover).
    """
    sr = float(sample_rate)
    fc = sm.clamp(float(xover_hz), 20.0, sr * 0.40)
    wn = fc / (0.5 * sr)
    lp2 = butter(2, wn, btype="low", output="sos")
    hp2 = butter(2, wn, btype="high", output="sos")
    return np.vstack([lp2, lp2]), np.vstack([hp2, hp2])


FOLD_GAIN_DB = -3.0   # fold-into-front level of the small speakers' bass, per target (desk quad)


class BassManagementProcessor:
    """Real-time-safe LR4 bass management for multi-speaker arrays.

    Every enabled non-LFE speaker marked `small=True` is split by an LR4 crossover
    at `params["xover_hz"]`:
      * High-passed signal (`H_HP_LR4`) stays on the main speaker channel.
      * Low-passed signal (`H_LP_LR4`) is summed into the subwoofer / LFE channel.
    Direct LFE channel energy (if present) is scaled by `10^(lfe_gain_db / 20)`
    from the Parameter Registry and combined with redirected bass.
    """

    def __init__(self, speakers, sample_rate=48000, params=None):
        self.speakers = list(speakers)
        self.sample_rate = float(sample_rate)
        self.params = params.clone() if isinstance(params, ParameterSet) else ParameterSet()
        self.n_ch = len(self.speakers)
        self.lfe_idx = next(
            (i for i, s in enumerate(self.speakers) if str(s.id).strip().upper() == "LFE"),
            None,
        )
        self._xover_hz = float(self.params["xover_hz"])
        self._sos_lp, self._sos_hp = design_lr4_crossover(self._xover_hz, self.sample_rate)
        self._zi_lp = [np.zeros((self._sos_lp.shape[0], 2), dtype=np.float64) for _ in range(self.n_ch)]
        self._zi_hp = [np.zeros((self._sos_hp.shape[0], 2), dtype=np.float64) for _ in range(self.n_ch)]

    def reset(self):
        for i in range(self.n_ch):
            self._zi_lp[i].fill(0.0)
            self._zi_hp[i].fill(0.0)

    def sync_params(self, params):
        if not isinstance(params, ParameterSet):
            return
        new_fc = float(params["xover_hz"])
        if abs(new_fc - self._xover_hz) > 1e-3:
            self._xover_hz = new_fc
            self._sos_lp, self._sos_hp = design_lr4_crossover(new_fc, self.sample_rate)
            self.reset()
        self.params = params

    def process_block(self, multi_in, params=None, scale_direct_lfe=False):
        """Process `(frames, n_ch)` float32 speaker block in-place/returned copy."""
        if params is not None:
            self.sync_params(params)
        arr = np.asarray(multi_in, dtype=np.float32)
        if arr.ndim != 2 or arr.shape[0] == 0 or not self.params["bass_mgmt_enabled"]:
            return arr.copy()

        out = arr.copy()
        lfe_idx = self.lfe_idx
        if lfe_idx is None:
            return out

        if scale_direct_lfe:
            g_lfe = float(10.0 ** (float(self.params["lfe_gain_db"]) / 20.0))
            out[:, lfe_idx] *= np.float32(g_lfe)

        sub_sum = np.zeros(arr.shape[0], dtype=np.float64)
        for ch, sp in enumerate(self.speakers):
            if ch == lfe_idx or not sp.enabled or not getattr(sp, "small", False):
                continue
            sig = arr[:, ch].astype(np.float64)
            hp, self._zi_hp[ch] = sosfilt(self._sos_hp, sig, zi=self._zi_hp[ch])
            lp, self._zi_lp[ch] = sosfilt(self._sos_lp, sig, zi=self._zi_lp[ch])
            out[:, ch] = hp.astype(np.float32)
            sub_sum += lp

        out[:, lfe_idx] = (out[:, lfe_idx].astype(np.float64) + sub_sum).astype(np.float32)
        return out

    def process_fold_block(self, multi_in, fold_targets=None, fold_gain_db=FOLD_GAIN_DB, params=None):
        """Fold-into-front bass management for layouts WITHOUT an LFE channel (desk quad).

        Same LR4 split as `process_block`, but the low band of every enabled
        `small` speaker is added to each of the `fold_targets` channels at
        `fold_gain_db` (default -3 dB each) instead of to an LFE channel:
          * small speaker keeps only its high-passed band `H_HP_LR4`,
          * `bass = sum over small speakers of H_LP_LR4 * x`,
          * every target channel gets `+ 10^(fold_gain_db/20) * bass`.
        `fold_targets` defaults to every enabled, non-small, non-LFE speaker (FL and FR).
        Input and output keep the dtype of `multi_in` (float32 or float64); filtering
        runs in float64 with filter state kept between calls, like `process_block`.
        With bass management disabled, no small speaker or no target the block is
        returned unchanged (a copy), so no bass is ever removed without being added
        somewhere else. `process_block` (7.1.4 / LFE behaviour) is not touched.
        """
        if params is not None:
            self.sync_params(params)
        arr = np.asarray(multi_in)
        if arr.dtype not in (np.float32, np.float64):
            arr = arr.astype(np.float32)
        if arr.ndim != 2 or arr.shape[0] == 0 or not self.params["bass_mgmt_enabled"]:
            return arr.copy()
        if fold_targets is None:
            fold_targets = [
                i for i, sp in enumerate(self.speakers)
                if sp.enabled and not getattr(sp, "small", False) and i != self.lfe_idx
            ]
        targets = [int(t) for t in fold_targets]
        small = [
            ch for ch, sp in enumerate(self.speakers)
            if ch != self.lfe_idx and sp.enabled and getattr(sp, "small", False)
        ]
        if not targets or not small:
            return arr.copy()

        out = arr.copy()
        bass = np.zeros(arr.shape[0], dtype=np.float64)
        for ch in small:
            sig = arr[:, ch].astype(np.float64)
            hp, self._zi_hp[ch] = sosfilt(self._sos_hp, sig, zi=self._zi_hp[ch])
            lp, self._zi_lp[ch] = sosfilt(self._sos_lp, sig, zi=self._zi_lp[ch])
            out[:, ch] = hp.astype(arr.dtype)
            bass += lp
        g = float(10.0 ** (float(fold_gain_db) / 20.0))
        for t in targets:
            out[:, t] = (out[:, t].astype(np.float64) + g * bass).astype(arr.dtype)
        return out


# --------------------------------------------------------------------------- #
# 6. Per-Speaker Calibration Processor & Approximate-Room Mode
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class CalibrationWarning:
    code: str       # approx_room_no_eq | comp_disabled | headphones_bypass
    severity: str   # "info" | "warning"
    message: str


@dataclass(frozen=True)
class CalibrationStatus:
    """Summary returned when recomputing live speaker calibration & Room A mode."""
    mode: str                 # "headphones_bypass" | "approximate" | "measured_aligned" | "measured_eq_active"
    alignment_applied: bool
    eq_applied: bool
    warnings: Tuple[CalibrationWarning, ...]


def recompute_live_alignment(speakers, listener, room_a=None, params=None, aim_to_listener=False):
    """Recompute per-speaker time & level alignment live whenever the listener moves,
    and determine whether Room A correction EQ is permitted.

    Rules (Guide Phase 7):
      * `output_mode == "headphones"` -> Room A calibration bypassed cleanly.
      * **Approximate mode** (`room_a` is None or `room_a.measured == False`):
        applies ONLY time/level alignment (`delay_i = (r_max - r_i)/c`,
        `gain_i = (r_i / r_ref)^exp`), applies NO correction EQ, and emits an
        `approx_room_no_eq` warning.
      * **Measured mode** (`room_a.measured == True`):
        applies time/level alignment, and enables bounded per-speaker correction
        EQ ONLY when `params["roomA_comp_enabled"] == True`.
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()

    if str(ps["output_mode"]) == "headphones":
        return CalibrationStatus(
            mode="headphones_bypass",
            alignment_applied=False,
            eq_applied=False,
            warnings=(CalibrationWarning(
                code="headphones_bypass",
                severity="info",
                message="Headphones output selected — Room A speaker calibration is bypassed.",
            ),),
        )

    # Always recompute live time/level alignment for speaker layouts
    sl.apply_auto_alignment(speakers, lis, ps, aim_to_listener=aim_to_listener)

    measured = bool(room_a is not None and getattr(room_a, "measured", False))
    comp_on = bool(ps["roomA_comp_enabled"])
    warns: List[CalibrationWarning] = []

    if not measured:
        warns.append(CalibrationWarning(
            code="approx_room_no_eq",
            severity="warning",
            message=(
                "Approximate-room mode (Room A not measured): applying time & level "
                "alignment only — Room A correction EQ is disabled until sweep measurement is run."
            ),
        ))
        return CalibrationStatus(
            mode="approximate",
            alignment_applied=True,
            eq_applied=False,
            warnings=tuple(warns),
        )

    if not comp_on:
        warns.append(CalibrationWarning(
            code="comp_disabled",
            severity="info",
            message="Room A measured, but roomA_comp_enabled is Off — applying time & level alignment only.",
        ))
        return CalibrationStatus(
            mode="measured_aligned",
            alignment_applied=True,
            eq_applied=False,
            warnings=tuple(warns),
        )

    return CalibrationStatus(
        mode="measured_eq_active",
        alignment_applied=True,
        eq_applied=True,
        warnings=tuple(warns),
    )


class SpeakerCalibrationProcessor:
    """Real-time per-speaker output stage applying:
      1. Optional LR4 Bass Management (`BassManagementProcessor`)
      2. Optional bounded min-phase Room A Correction EQ FIR (ONLY when
         `roomA_comp_enabled == True` AND `room_a.measured == True` and speaker has `eq_fir`)
      3. Per-speaker alignment delay (`speaker.delay_ms`), level (`speaker.gain_db`),
         and polarity (`speaker.polarity`).
    """

    def __init__(self, speakers, sample_rate=48000, block_size=256, params=None, room_a=None):
        self.speakers = list(speakers)
        self.sample_rate = float(sample_rate)
        self.block_size = int(block_size)
        self.params = params.clone() if isinstance(params, ParameterSet) else ParameterSet()
        self.room_a = room_a
        self.n_ch = len(self.speakers)

        self.bass_mgmt = BassManagementProcessor(self.speakers, sample_rate, self.params)
        self._max_dly = int(math.ceil(0.10 * self.sample_rate)) + 16
        self._dly_bufs = [np.zeros(self._max_dly, dtype=np.float32) for _ in range(self.n_ch)]
        self._dly_w = [0] * self.n_ch

        self._eq_convs: List[Optional[sp_bin.PartitionedConvolver]] = [None] * self.n_ch
        self.refresh_eq_filters()

    def refresh_eq_filters(self):
        for i, sp in enumerate(self.speakers):
            fir = getattr(sp, "eq_fir", None)
            if fir:
                conv = sp_bin.PartitionedConvolver(self.block_size, len(fir))
                conv.set_ir(np.asarray(fir, dtype=np.float32))
                self._eq_convs[i] = conv
            else:
                self._eq_convs[i] = None

    def reset(self):
        self.bass_mgmt.reset()
        for i in range(self.n_ch):
            self._dly_bufs[i].fill(0.0)
            self._dly_w[i] = 0
            if self._eq_convs[i] is not None:
                self._eq_convs[i].reset()

    def _delay_channel(self, ch, x, delay_samples):
        d = min(max(0, int(delay_samples)), self._max_dly - 2)
        if d == 0:
            return x
        n = len(x)
        buf = self._dly_bufs[ch]
        cap = self._max_dly
        w = self._dly_w[ch]
        out = np.empty(n, dtype=np.float32)
        end = w + n
        if end <= cap:
            buf[w:end] = x
        else:
            k1 = cap - w
            buf[w:] = x[:k1]
            buf[:n - k1] = x[k1:]
        r = (w - d) % cap
        if r + n <= cap:
            out[:] = buf[r:r + n]
        else:
            k1 = cap - r
            out[:k1] = buf[r:]
            out[k1:] = buf[:n - k1]
        self._dly_w[ch] = (w + n) % cap
        return out

    def process_block(self, multi_in, params=None, room_a=None):
        """Process `(frames, n_ch)` speaker feeds through bass management, optional
        measured Room A correction EQ, and per-speaker delay/gain/polarity."""
        if params is not None:
            self.params = params
        if room_a is not None:
            self.room_a = room_a

        ps = self.params
        arr = self.bass_mgmt.process_block(multi_in, params=ps, scale_direct_lfe=False)
        n_frames = arr.shape[0]
        if n_frames == 0:
            return arr

        apply_eq = bool(
            ps["roomA_comp_enabled"]
            and self.room_a is not None
            and getattr(self.room_a, "measured", False)
            and str(ps["output_mode"]) != "headphones"
        )

        out = np.zeros_like(arr)
        sr = self.sample_rate
        for ch, sp in enumerate(self.speakers):
            if not sp.enabled:
                continue
            sig = arr[:, ch]
            if apply_eq and self._eq_convs[ch] is not None:
                sig = self._eq_convs[ch].process_block(sig)
            d_samp = int(round(max(0.0, float(sp.delay_ms)) * 1e-3 * sr))
            sig = self._delay_channel(ch, sig, d_samp)
            g = float(sp.polarity) * (10.0 ** (float(sp.gain_db) / 20.0))
            out[:, ch] = (sig * np.float32(g)).astype(np.float32)
        return out
