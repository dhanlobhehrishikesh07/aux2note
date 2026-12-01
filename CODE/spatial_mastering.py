"""
spatial_mastering.py  (Aux2Note Spatial Audio v3 — Phase 9)

Master output processing, standards-compliant surround downmix, ITU-R BS.1770-4
integrated LUFS loudness metering, 4x oversampled look-ahead true-peak limiting,
mono-compatibility phase/comb-filter checking, and a built-in randomized Blind A/B
listening test engine.
"""

from dataclasses import dataclass
import math
import random
from typing import List, Optional, Tuple

import numpy as np
from scipy.signal import bilinear, lfilter, resample_poly

import spatial_math as sm
import spatial_native as snat
from spatial_params import ParameterSet

SQRT_HALF = math.sqrt(0.5)


def downmix_51_to_stereo(audio_51, center_gain=SQRT_HALF, surround_gain=SQRT_HALF, lfe_gain=0.0):
    """ITU-R BS.775 stereo fold from SMPTE 6-channel 5.1 `(frames, 6)` [L, R, C, LFE, Ls, Rs]."""
    a = np.asarray(audio_51, dtype=np.float64)
    if a.ndim != 2 or a.shape[1] < 6:
        raise ValueError(f"Expected (frames, 6) 5.1 array, got {a.shape}")
    L, R, C, LFE, Ls, Rs = a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5]
    cg, sg, lg = float(center_gain), float(surround_gain), float(lfe_gain)
    return np.column_stack([L + cg * C + sg * Ls + lg * LFE, R + cg * C + sg * Rs + lg * LFE]).astype(np.float32)


def downmix_714_to_51(audio_714, params=None, height_db=None, rear_db=-3.0103):
    """Fold SMPTE 12-channel 7.1.4 `(frames, 12)` down to 6-channel 5.1."""
    a = np.asarray(audio_714, dtype=np.float64)
    if a.ndim != 2 or a.shape[1] < 12:
        raise ValueError(f"Expected (frames, 12) 7.1.4 array, got {a.shape}")
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    h_db = float(ps["downmix_height_db"] if height_db is None else height_db)
    g_h = 10.0 ** (h_db / 20.0)
    g_r = 10.0 ** (float(rear_db) / 20.0)
    out = np.zeros((a.shape[0], 6), dtype=np.float64)
    out[:, 0], out[:, 1], out[:, 2], out[:, 3] = a[:, 0], a[:, 1], a[:, 2], a[:, 3]
    out[:, 4] = a[:, 4] + g_r * a[:, 6] + g_h * (a[:, 8] + a[:, 10])
    out[:, 5] = a[:, 5] + g_r * a[:, 7] + g_h * (a[:, 9] + a[:, 11])
    return out.astype(np.float32)


def downmix_714_to_stereo(audio_714, params=None, height_db=None):
    """Cascade 7.1.4 -> 5.1 -> ITU Stereo fold."""
    return downmix_51_to_stereo(downmix_714_to_51(audio_714, params=params, height_db=height_db))


def measure_true_peak_dbtp(audio, oversample=4):
    """Measure inter-sample true peak in dBTP using 4x polyphase oversampling."""
    a = np.asarray(audio, dtype=np.float64)
    if a.size == 0:
        return -120.0
    if a.ndim == 1:
        a = a[:, None]
    os_fac = max(1, int(oversample))
    pk = float(np.max(np.abs(resample_poly(a, os_fac, 1, axis=0)))) if (os_fac > 1 and a.shape[0] >= 8) else float(np.max(np.abs(a)))
    return 20.0 * math.log10(max(pk, 1e-12))


class LookaheadTruePeakLimiter:
    """Multi-channel linked look-ahead true-peak limiter driven by `ParameterSet`."""

    def __init__(self, sample_rate=48000, params=None, release_ms=60.0):
        self.sample_rate = float(sample_rate)
        self.params = params.clone() if isinstance(params, ParameterSet) else ParameterSet()
        self.release_ms = max(5.0, float(release_ms))

    def process(self, audio, params=None):
        ps = params if isinstance(params, ParameterSet) else self.params
        a = np.asarray(audio, dtype=np.float64)
        was_1d = (a.ndim == 1)
        if was_1d:
            a = a[:, None]
        n, _ = a.shape
        if n == 0:
            return audio.astype(np.float32)

        ceiling_db = float(ps["limiter_ceiling_dbtp"])
        ceil_lin = 10.0 ** ((ceiling_db - 0.05) / 20.0)
        la_ms = max(0.5, float(ps["limiter_lookahead_ms"]))
        n_la = max(1, int(round(la_ms * 1e-3 * self.sample_rate)))

        if n >= 8:
            os4 = resample_poly(a, 4, 1, axis=0)
            m4 = np.max(np.abs(os4), axis=1)
            pad = (-len(m4)) % 4
            if pad:
                m4 = np.pad(m4, (0, pad))
            pk_env = np.max(m4.reshape(-1, 4), axis=1)[:n]
        else:
            pk_env = np.max(np.abs(a), axis=1)
        pk_env = np.maximum(pk_env, np.max(np.abs(a), axis=1))

        if float(np.max(pk_env)) <= ceil_lin:
            return (a[:, 0] if was_1d else a).astype(np.float32)

        win = max(3, min(n, 2 * n_la + 1))
        half = win // 2
        padded = np.pad(pk_env, (half, half), mode="edge")
        m_len = len(padded)
        k_blocks = (m_len + win - 1) // win
        p_ext = np.pad(padded, (0, k_blocks * win - m_len), mode="edge").reshape(k_blocks, win)
        pref_f = np.maximum.accumulate(p_ext, axis=1).ravel()
        suff_f = np.maximum.accumulate(p_ext[:, ::-1], axis=1)[:, ::-1].ravel()
        idx_start = np.arange(n, dtype=np.int64)
        dilated = np.maximum(suff_f[idx_start], pref_f[idx_start + win - 1])

        g_raw = np.minimum(1.0, ceil_lin / np.maximum(dilated, 1e-12))
        rel_coeff = math.exp(-1.0 / max(1.0, self.release_ms * 1e-3 * self.sample_rate))
        g_rel = snat.limiter_release_envelope(g_raw, rel_coeff) if snat.HAS_NATIVE else None
        if g_rel is None:
            g_rel = g_raw.copy()
            cur = 1.0
            for i in range(n):
                gr = float(g_raw[i])
                if gr < cur:
                    cur = gr
                else:
                    cur = gr + rel_coeff * (cur - gr)
                    if cur > gr:
                        cur = gr
                g_rel[i] = cur

        if n_la >= 2 and n > n_la:
            k_att = min(n_la, n // 2)
            kern = np.hanning(k_att + 2)[1:-1]
            kern /= np.sum(kern)
            g_sm = np.convolve(np.pad(g_rel, (k_att // 2, k_att - 1 - k_att // 2), mode="edge"), kern, mode="valid")[:n]
            g_final = np.minimum(g_sm, np.minimum(1.0, ceil_lin / np.maximum(pk_env, 1e-12)))
        else:
            g_final = g_rel

        out = a * g_final[:, None]
        tp_after = measure_true_peak_dbtp(out, oversample=4)
        if tp_after > ceiling_db:
            out *= 10.0 ** ((ceiling_db - tp_after - 0.02) / 20.0)
        return (out[:, 0] if was_1d else out).astype(np.float32)


def apply_true_peak_limiter(audio, sample_rate=48000, params=None):
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    if not ps["limiter_enabled"]:
        return np.asarray(audio, dtype=np.float32)
    return LookaheadTruePeakLimiter(sample_rate, ps).process(audio, ps)


def _bs1770_k_weighting_coeffs(sample_rate=48000):
    sr = float(sample_rate)
    f0_1, G_db, Q_1 = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    Vh = 10.0 ** (G_db / 20.0)
    Vb = Vh ** 0.4996667741545416
    w1 = 2.0 * math.pi * f0_1
    b1, a1 = bilinear(
        np.array([Vh, (w1 * Vb / Q_1), w1 * w1], dtype=np.float64),
        np.array([1.0, (w1 / Q_1), w1 * w1], dtype=np.float64),
        fs=sr,
    )
    f0_2, Q_2 = 38.13547087602444, 0.5003270373238773
    w2 = 2.0 * math.pi * f0_2
    b2, a2 = bilinear(
        np.array([1.0, 0.0, 0.0], dtype=np.float64),
        np.array([1.0, w2 / Q_2, w2 * w2], dtype=np.float64),
        fs=sr,
    )
    return b1, a1, b2, a2


def k_weighting_filter(audio, sample_rate=48000):
    a = np.asarray(audio, dtype=np.float64)
    b1, a1, b2, a2 = _bs1770_k_weighting_coeffs(sample_rate)
    return lfilter(b2, a2, lfilter(b1, a1, a, axis=0), axis=0)


@dataclass(frozen=True)
class LoudnessReport:
    integrated_lufs: float
    momentary_max_lufs: float
    short_term_max_lufs: float
    true_peak_dbtp: float
    sample_peak_dbfs: float
    duration_sec: float


def measure_integrated_lufs(audio, sample_rate=48000, channel_weights=None):
    """Compute ITU-R BS.1770-4 integrated loudness (LUFS), momentary/short-term max, & true peak."""
    a = np.asarray(audio, dtype=np.float64)
    if a.size == 0:
        return LoudnessReport(-120.0, -120.0, -120.0, -120.0, -120.0, 0.0)
    if a.ndim == 1:
        a = a[:, None]
    n, n_ch = a.shape
    sr = float(sample_rate)

    if channel_weights is not None:
        w = np.asarray(channel_weights, dtype=np.float64)[:n_ch]
    elif n_ch == 6:
        w = np.array([1.0, 1.0, 1.0, 0.0, 1.4125375, 1.4125375], dtype=np.float64)
    elif n_ch == 12:
        w = np.array([1.0, 1.0, 1.0, 0.0, 1.4125375, 1.4125375, 1.4125375, 1.4125375,
                      1.0, 1.0, 1.0, 1.0], dtype=np.float64)
    else:
        w = np.ones(n_ch, dtype=np.float64)

    sp_dbfs = 20.0 * math.log10(max(float(np.max(np.abs(a))), 1e-12))
    tp_dbtp = measure_true_peak_dbtp(a, oversample=4)
    kw = k_weighting_filter(a, sr)
    p_weighted = np.sum((kw ** 2) * w[None, :], axis=1)

    blk_n = max(1, int(round(0.400 * sr)))
    hop_n = max(1, int(round(0.100 * sr)))
    if n < blk_n:
        lufs = -0.691 + 10.0 * math.log10(max(float(np.mean(p_weighted)), 1e-12))
        return LoudnessReport(lufs, lufs, lufs, tp_dbtp, sp_dbfs, n / sr)

    cs = np.concatenate(([0.0], np.cumsum(p_weighted)))
    starts = np.arange(0, n - blk_n + 1, hop_n, dtype=np.int64)
    z_blocks = (cs[starts + blk_n] - cs[starts]) / float(blk_n)
    l_blocks = -0.691 + 10.0 * np.log10(np.maximum(z_blocks, 1e-12))
    mom_max = float(np.max(l_blocks))

    st_n = max(1, int(round(3.0 * sr)))
    if n >= st_n:
        st_starts = np.arange(0, n - st_n + 1, hop_n, dtype=np.int64)
        z_st = (cs[st_starts + st_n] - cs[st_starts]) / float(st_n)
        st_max = float(np.max(-0.691 + 10.0 * np.log10(np.maximum(z_st, 1e-12))))
    else:
        st_max = mom_max

    abs_mask = l_blocks > -70.0
    if not np.any(abs_mask):
        return LoudnessReport(-120.0, mom_max, st_max, tp_dbtp, sp_dbfs, n / sr)
    z_abs = float(np.mean(z_blocks[abs_mask]))
    gamma_r = (-0.691 + 10.0 * math.log10(max(z_abs, 1e-12))) - 10.0

    rel_mask = abs_mask & (l_blocks > gamma_r)
    z_final = float(np.mean(z_blocks[rel_mask])) if np.any(rel_mask) else z_abs
    integ = -0.691 + 10.0 * math.log10(max(z_final, 1e-12))
    return LoudnessReport(float(integ), mom_max, st_max, float(tp_dbtp), float(sp_dbfs), float(n / sr))


@dataclass(frozen=True)
class MonoCompatReport:
    mono_loss_db: float
    correlation: float
    warning: Optional[str]
    passed: bool


def check_mono_compatibility(stereo_or_multi, threshold_db=3.0):
    """Check phase cancellation / comb-filtering when summing to mono (warns if loss > 3 dB)."""
    a = np.asarray(stereo_or_multi, dtype=np.float64)
    if a.size == 0 or a.ndim == 1:
        return MonoCompatReport(0.0, 1.0, None, True)
    if a.shape[1] == 12:
        a = downmix_714_to_stereo(a).astype(np.float64)
    elif a.shape[1] == 6:
        a = downmix_51_to_stereo(a).astype(np.float64)
    elif a.shape[1] > 2:
        e_ch = float(np.sum(np.mean(a ** 2, axis=0)))
        if e_ch <= 1e-18:
            return MonoCompatReport(0.0, 1.0, None, True)
        m = np.sum(a, axis=1) / math.sqrt(float(a.shape[1]))
        loss = 10.0 * math.log10(e_ch / max(float(np.mean(m ** 2)), 1e-18))
        warn = (f"Mono sum loses {loss:.1f} dB (> {threshold_db:.1f} dB) — possible phase cancellation."
                if loss > float(threshold_db) else None)
        return MonoCompatReport(float(loss), 0.0, warn, warn is None)

    L, R = a[:, 0], a[:, 1]
    e_l, e_r = float(np.mean(L * L)), float(np.mean(R * R))
    e_stereo = e_l + e_r
    if e_stereo <= 1e-18:
        return MonoCompatReport(0.0, 1.0, None, True)

    M = (L + R) * SQRT_HALF
    loss_db = 10.0 * math.log10(e_stereo / max(float(np.mean(M * M)), 1e-18))
    denom = math.sqrt(max(e_l * e_r, 1e-24))
    corr = sm.clamp(float(np.mean(L * R)) / denom, -1.0, 1.0) if denom > 1e-12 else 1.0
    warn = (
        f"Mono sum loses {loss_db:.2f} dB (> {threshold_db:.1f} dB limit, corr={corr:+.2f}) — "
        "check XTC/decorrelation/phase polarity."
    ) if loss_db > float(threshold_db) else None
    return MonoCompatReport(float(loss_db), float(corr), warn, warn is None)


@dataclass(frozen=True)
class BlindABTrial:
    trial_index: int
    x_is_a: bool
    choice: Optional[str] = None
    picked_setting: Optional[str] = None


@dataclass(frozen=True)
class BlindABSummary:
    label_a: str
    label_b: str
    n_trials: int
    picked_a: int
    picked_b: int
    picked_same: int
    binomial_p_value: float
    trials: Tuple[BlindABTrial, ...]


def _two_sided_binomial_p(k, n):
    if n <= 0:
        return 1.0
    m = min(k, n - k)
    return min(1.0, 2.0 * sum(math.comb(n, i) for i in range(0, m + 1)) * (0.5 ** n))


class BlindABSession:
    """Built-in randomized Blind A/B listening test controller."""

    def __init__(self, label_a, params_a, label_b, params_b, n_trials=6, seed=None):
        self.label_a = str(label_a)
        self.params_a = params_a.clone() if isinstance(params_a, ParameterSet) else ParameterSet(params_a)
        self.label_b = str(label_b)
        self.params_b = params_b.clone() if isinstance(params_b, ParameterSet) else ParameterSet(params_b)
        self.n_trials = max(1, int(n_trials))
        rng = random.Random(seed)
        self._order = [bool(rng.getrandbits(1)) for _ in range(self.n_trials)]
        self._choices: List[Optional[str]] = [None] * self.n_trials
        self.current_index = 0

    def get_hidden_params(self, trial_index, slot):
        x_is_a = self._order[int(trial_index)]
        return (self.params_a if x_is_a else self.params_b) if str(slot).strip().upper() == "X" else (self.params_b if x_is_a else self.params_a)

    def record_choice(self, choice, trial_index=None):
        idx = self.current_index if trial_index is None else int(trial_index)
        c = str(choice).strip().upper()
        if c not in ("X", "Y", "SAME"):
            raise ValueError(f"Choice must be 'X', 'Y', or 'same', got {choice!r}")
        self._choices[idx] = "same" if c == "SAME" else c
        if trial_index is None and self.current_index < self.n_trials:
            self.current_index += 1

    def is_complete(self):
        return all(c is not None for c in self._choices)

    def finalize(self):
        trials = []
        n_a = n_b = n_same = 0
        for i, (x_is_a, ch) in enumerate(zip(self._order, self._choices)):
            if ch == "X":
                picked = "A" if x_is_a else "B"
            elif ch == "Y":
                picked = "B" if x_is_a else "A"
            else:
                picked = "same"
            if picked == "A":
                n_a += 1
            elif picked == "B":
                n_b += 1
            else:
                n_same += 1
            trials.append(BlindABTrial(i, x_is_a, ch, picked))
        decided = n_a + n_b
        p_val = _two_sided_binomial_p(max(n_a, n_b), decided) if decided > 0 else 1.0
        return BlindABSummary(self.label_a, self.label_b, self.n_trials, n_a, n_b, n_same, float(p_val), tuple(trials))
