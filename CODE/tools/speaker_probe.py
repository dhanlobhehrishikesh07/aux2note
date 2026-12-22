"""
Desk Quad speaker probe (Phase E): measure the arrival-time and level differences between the
four speakers with a phone recording, and write the result into the layout JSON.

  python tools/speaker_probe.py list-devices
  python tools/speaker_probe.py play    --mode delay --device 5        (record this with the phone)
  python tools/speaker_probe.py analyze recording.wav --mode delay --layout my_layout.json
  python tools/speaker_probe.py play    --mode delay --device 5 --apply-layout my_layout.json   (verify)
  python tools/speaker_probe.py play    --mode level --device 5
  python tools/speaker_probe.py analyze recording.wav --mode level --layout my_layout.json
  python tools/speaker_probe.py selftest                  (no sound card, no phone: synthetic check)

DELAY mode (plan section 7, Phase E).  The tool plays a train of short sweeps ("clicks"), one
speaker at a time, in the order FL, FR, RL, RR, FL, FR ...  1.000 s apart, `spk_probe_rounds`
times round.  A start marker (the same sweep twice, 0.4 s apart, from all four speakers) comes
first so the analysis knows which sweep belongs to which speaker.  Put the phone at the
listening spot (between your ears), start recording, wait 2 s, then start the probe; stop the
recording 2 s after it ends.  Save as WAV (phones: any voice-recorder app that exports WAV,
or convert with Audacity).

How the delays are found.  Every sweep is located with a matched filter (peak interpolated
to a fraction of a sample).  The arrival time of sweep n from speaker k is modelled as

    t(n) = a + (1 + eps) * n * period + tau_k

a = phone start offset and the common sound-card latency, eps = clock difference between
phone and sound card (positive = phone fast), tau_k = the arrival time of speaker k.  Only differences of tau_k are
used, so `a` cancels, and `eps` is fitted, so the phone's clock drift cancels too (a
least-squares fit over all sweeps).  The result is `delay_ms` for speaker k such that all four
arrive together at the phone:  delay_k = max(tau) - tau_k  (never negative).  The probe plays
the sweeps with no delay, so these numbers REPLACE the geometry delays in the layout (they
contain the distance differences and any latency inside the Casio).  Do not press
"Apply auto alignment" in the Layout tab afterwards: it would write the geometry numbers back.

LEVEL mode.  Band-limited pink noise (the Speaker Test band) is played on one speaker at a
time, `spk_probe_level_passes` times round; the tool measures the level of each speaker in
the recording (band-passed, noise floor subtracted) and suggests the Altec and CTK sliders
that make the front and the rear pair equally loud.  The weakest pair stays at 0 dB (the
sliders never go above 0 dB).  The layout's own `gain_db` distance trims are separate and are
not included.  Phone level and microphone gain cancel; only the differences are used.

Both modes play through the same OutputRouter as the live engine, so FL FR RL RR mean the
physical speakers once `casio_orientation` is right (T1).  The tool has been tested only
with synthetic recordings (tests/test_speaker_probe.py), never with a real phone.
"""
import argparse
import datetime
import json
import math
import os
import shutil
import sys
import threading
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402
from scipy import interpolate as spi  # noqa: E402
from scipy import signal as sps  # noqa: E402

import speaker_test as st  # noqa: E402
from spatial_export import lagrange3_static_taps  # noqa: E402
import spatial_params as sp  # noqa: E402
from desk_quad import SPEAKER_IDS, CASIO_ORIENTATIONS, ORIENT_BACK, casio_column_map  # noqa: E402
from output_router import OutputRouter  # noqa: E402

SPEAKERS = tuple(SPEAKER_IDS)                  # ("FL", "FR", "RL", "RR") = columns 0 .. 3
LEAD_S = 1.0                                   # silence before the start marker
HEADER_GAP_S = 0.4                             # start marker: two sweeps this far apart
HEADER_TOL_S = 0.03
FIRST_SLOT_S = 1.0                             # first sweep / first noise segment after the marker
TAIL_S = 1.5                                   # silence after the last sweep
SLOT_TOL_S = 0.03                              # a sweep may sit this far from its nominal time
OUTLIER_MIN_S = 0.5e-3                         # a sweep is an outlier only if it is off by more than this
MIN_LEVEL_SNR_DB = 3.0                         # level probe: a speaker must beat the room noise by this
LEVEL_GAP_S = 1.0                              # silence after each noise segment
LEVEL_EDGE_S = 0.4                             # not measured: start and end of each segment
LEVEL_FADE_S = 0.05
MIN_SWEEPS_PER_SPEAKER = 3
MAX_COMFORT_SPREAD_MS = 10.0                   # larger spreads are almost surely a wrong detection
PROBE_KEYS = tuple(s.key for s in sp.PARAM_REGISTRY if s.group == "Speaker Probe")
OVERRIDABLE = PROBE_KEYS + ("spk_test_noise_lo_hz", "spk_test_noise_hi_hz")


class ProbeError(Exception):
    """The recording cannot be analysed; the message says what to do."""


# --------------------------------------------------------------------------- #
# Settings (all values come from the registry)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ProbeSettings:
    level_dbfs: float = -20.0
    rounds: int = 8
    period_s: float = 1.0
    sweep_lo_hz: float = 600.0
    sweep_hi_hz: float = 8000.0
    sweep_ms: float = 20.0
    level_hold_s: float = 4.0
    level_passes: int = 2
    noise_lo_hz: float = 200.0
    noise_hi_hz: float = 8000.0

    @classmethod
    def from_params(cls, params=None):
        ps = params if params is not None else sp.ParameterSet()
        return cls(
            level_dbfs=float(ps["spk_probe_level_dbfs"]),
            rounds=int(ps["spk_probe_rounds"]),
            period_s=float(ps["spk_probe_period_s"]),
            sweep_lo_hz=float(ps["spk_probe_sweep_lo_hz"]),
            sweep_hi_hz=float(ps["spk_probe_sweep_hi_hz"]),
            sweep_ms=float(ps["spk_probe_sweep_ms"]),
            level_hold_s=float(ps["spk_probe_level_hold_s"]),
            level_passes=int(ps["spk_probe_level_passes"]),
            noise_lo_hz=float(ps["spk_test_noise_lo_hz"]),
            noise_hi_hz=float(ps["spk_test_noise_hi_hz"]),
        )

    @property
    def n_sweeps(self) -> int:
        return 4 * int(self.rounds)

    @property
    def n_segments(self) -> int:
        return 4 * int(self.level_passes)


def settings_with_overrides(pairs: Sequence[str]) -> ProbeSettings:
    """`--set key=value` overrides, validated by the registry (strict)."""
    ps = sp.ParameterSet()
    for item in pairs or ():
        if "=" not in item:
            raise ProbeError(f"--set expects key=value, got {item!r}")
        key, _, text = item.partition("=")
        key = key.strip()
        if key not in OVERRIDABLE:
            raise ProbeError(f"--set: {key!r} is not a probe setting (allowed: {', '.join(OVERRIDABLE)})")
        spec = sp.PARAM_BY_KEY[key]
        try:
            value = int(text) if spec.kind == "int" else float(text)
            value = spec.validate(value, strict=True)
        except ValueError as e:
            raise ProbeError(f"--set {item}: {e}")
        ps.update({key: value})
    return ProbeSettings.from_params(ps)


# --------------------------------------------------------------------------- #
# Signals
# --------------------------------------------------------------------------- #
def make_sweep(sample_rate: float, s: ProbeSettings, level_dbfs: Optional[float] = None) -> np.ndarray:
    """One probe 'click': a Hann-windowed linear chirp lo -> hi, RMS = level inside the burst.

    A chirp is used instead of a 1 ms pulse because the matched filter turns its energy into a
    sharp peak (time resolution about 1 / (hi - lo)), so it survives room noise and a quiet
    Casio while the arrival time stays as precise as a pulse's.
    """
    n = max(16, int(round(s.sweep_ms * 1e-3 * sample_rate)))
    t = np.arange(n, dtype=np.float64) / float(sample_rate)
    x = sps.chirp(t, f0=s.sweep_lo_hz, t1=n / float(sample_rate), f1=s.sweep_hi_hz, method="linear")
    x *= 0.5 - 0.5 * np.cos(2.0 * math.pi * (np.arange(n) + 0.5) / n)
    x /= math.sqrt(float(np.mean(x * x)))
    level = s.level_dbfs if level_dbfs is None else level_dbfs
    gain = min(10.0 ** (level / 20.0), 0.99 / float(np.max(np.abs(x))))
    return x * gain


def _put(buf: np.ndarray, col, start_s: float, x: np.ndarray, sr: float):
    i = int(round(start_s * sr))
    buf[i:i + len(x), col] += x.astype(buf.dtype)


def _header(buf: np.ndarray, sr: float, sweep: np.ndarray):
    h1 = LEAD_S
    h2 = LEAD_S + HEADER_GAP_S
    for c in range(4):
        _put(buf, c, h1, sweep, sr)
        _put(buf, c, h2, sweep, sr)
    return h2


def build_delay_train(sample_rate: float, s: ProbeSettings) -> Tuple[np.ndarray, Dict[str, object]]:
    """The delay probe: (N, 4) float32 in logical columns FL FR RL RR, plus its schedule."""
    sr = float(sample_rate)
    sweep = make_sweep(sr, s)
    h2 = LEAD_S + HEADER_GAP_S
    last = h2 + FIRST_SLOT_S + (s.n_sweeps - 1) * s.period_s
    n = int(round((last + TAIL_S) * sr)) + len(sweep)
    buf = np.zeros((n, 4), dtype=np.float32)
    _header(buf, sr, sweep)
    for m in range(s.n_sweeps):
        _put(buf, m % 4, h2 + FIRST_SLOT_S + m * s.period_s, sweep, sr)
    return buf, {"header2_s": h2, "first_s": h2 + FIRST_SLOT_S, "period_s": s.period_s,
                 "n_sweeps": s.n_sweeps, "duration_s": n / sr}


def build_level_train(sample_rate: float, s: ProbeSettings) -> Tuple[np.ndarray, Dict[str, object]]:
    """The level probe: start marker, then pink noise on FL, FR, RL, RR in turn, `level_passes` times."""
    sr = float(sample_rate)
    sweep = make_sweep(sr, s)
    h2 = LEAD_S + HEADER_GAP_S
    seg_len = s.level_hold_s + LEVEL_GAP_S
    last = h2 + FIRST_SLOT_S + (s.n_segments - 1) * seg_len + s.level_hold_s
    n = int(round((last + TAIL_S) * sr)) + len(sweep)
    buf = np.zeros((n, 4), dtype=np.float32)
    _header(buf, sr, sweep)
    gain = 10.0 ** (s.level_dbfs / 20.0)
    nh = int(round(s.level_hold_s * sr))
    for idx in range(s.n_segments):
        k = idx % 4
        noise = st.pink_noise(nh, sr, s.noise_lo_hz, s.noise_hi_hz, seed=1 + idx)
        noise = st.fade_edges(noise * min(gain, 0.99 / float(np.max(np.abs(noise)))), int(round(LEVEL_FADE_S * sr)))
        _put(buf, k, h2 + FIRST_SLOT_S + idx * seg_len, noise, sr)
    return buf, {"header2_s": h2, "first_s": h2 + FIRST_SLOT_S, "segment_s": seg_len,
                 "hold_s": s.level_hold_s, "n_segments": s.n_segments, "duration_s": n / sr}


def apply_layout_delays(train: np.ndarray, sample_rate: float, delay_ms: Dict[str, float]) -> np.ndarray:
    """Delay each column by the layout's `delay_ms` with the live renderer's own Lagrange-3 taps.

    Used by `play --apply-layout` to VERIFY a probed layout: play the probe through these delays,
    record again, analyse again: the four arrivals should now agree (spread near 0).
    """
    sr = float(sample_rate)
    extra = int(math.ceil(max(delay_ms.get(k, 0.0) for k in SPEAKERS) * sr / 1000.0)) + 8
    out = np.zeros((train.shape[0] + extra, train.shape[1]), dtype=np.float64)
    for c, k in enumerate(SPEAKERS[:train.shape[1]]):
        b, w = lagrange3_static_taps(float(delay_ms.get(k, 0.0)) * sr / 1000.0)
        x = train[:, c].astype(np.float64)
        for j in range(4):
            if w[j] != 0.0:
                out[b + j:b + j + len(x), c] += w[j] * x
    return out.astype(np.float32)


def layout_delays(data: dict) -> Dict[str, float]:
    return {s_["id"]: float(s_.get("delay_ms", 0.0)) for s_ in data["speakers"] if s_.get("id") in SPEAKERS}


# --------------------------------------------------------------------------- #
# Finding the sweeps in a recording
# --------------------------------------------------------------------------- #
def find_sweeps(x: np.ndarray, sample_rate: float, s: ProbeSettings) -> Tuple[np.ndarray, np.ndarray]:
    """Matched filter. Returns (times in s, heights), sorted by time, peaks refined to sub-sample."""
    sr = float(sample_rate)
    x = np.asarray(x, dtype=np.float64)
    x = x - float(np.mean(x))
    tmpl = make_sweep(sr, s, level_dbfs=0.0)
    tmpl = tmpl / math.sqrt(float(np.sum(tmpl * tmpl)))
    if len(x) < 4 * len(tmpl):
        raise ProbeError("the recording is too short")
    corr = sps.fftconvolve(x, tmpl[::-1], mode="full")[len(tmpl) - 1:len(tmpl) - 1 + len(x)]
    env = np.abs(sps.hilbert(corr))
    med = float(np.median(env))
    mad = float(np.median(np.abs(env - med)))
    peak = float(env.max())
    if peak <= 0.0:
        raise ProbeError("the recording is silent")
    thr = max(med + 12.0 * 1.4826 * mad, 0.03 * peak)
    idx, _ = sps.find_peaks(env, height=thr, distance=max(1, int(0.003 * sr)))
    times = np.empty(len(idx))
    heights = np.empty(len(idx))
    for n, i in enumerate(idx):
        d = 0.0
        if 0 < i < len(env) - 1:
            y0, y1, y2 = env[i - 1], env[i], env[i + 1]
            den = y0 - 2.0 * y1 + y2
            if den != 0.0:
                d = float(np.clip(0.5 * (y0 - y2) / den, -0.5, 0.5))
        times[n] = (i + d) / sr
        heights[n] = env[i]
    return times, heights


def assign_slots(times, heights, ref_s, n_slots, period_s, first_offset_s=FIRST_SLOT_S, tol_s=SLOT_TOL_S):
    """Match detected sweeps to the nominal grid ref + first_offset + m * period.

    In each window the earliest peak that is at least half as tall as the tallest is taken, so a
    strong room reflection after the direct sound is not mistaken for it.
    """
    out = []
    for m in range(n_slots):
        nom = ref_s + first_offset_s + m * period_s
        i0 = int(np.searchsorted(times, nom - tol_s))
        i1 = int(np.searchsorted(times, nom + tol_s, side="right"))
        if i1 <= i0:
            continue
        h = heights[i0:i1]
        j = i0 + int(np.argmax(h >= 0.5 * float(h.max())))
        out.append((m, float(times[j])))
    return out


def _header_pairs(times):
    for i in range(len(times)):
        for j in range(i + 1, len(times)):
            gap = times[j] - times[i]
            if gap > HEADER_GAP_S + HEADER_TOL_S:
                break
            if abs(gap - HEADER_GAP_S) <= HEADER_TOL_S:
                yield i, j


def locate_header_by_grid(times, heights, n_slots, period_s):
    """The start marker is the pair of sweeps 0.4 s apart that is followed by the most grid slots."""
    best = None
    for i, j in _header_pairs(times):
        slots = assign_slots(times, heights, times[j], n_slots, period_s)
        key = (len(slots), min(heights[i], heights[j]))
        if best is None or key > best[0]:
            best = (key, float(times[j]), slots)
    if best is None or best[0][0] < max(2 * MIN_SWEEPS_PER_SPEAKER, n_slots // 2):
        raise ProbeError(
            "could not find the start marker followed by the click train. Start the phone recording "
            "BEFORE the probe, keep the phone still at the listening spot, and check that all four "
            "speakers play (run_speaker_test.bat T1). The probe settings of the recording and of the "
            "analysis (rounds, click gap) must match.")
    return best[1], best[2]


def locate_header_loud(times, heights):
    """Level mode: the tallest pair of sweeps 0.4 s apart (the marker is four speakers at once)."""
    best = None
    for i, j in _header_pairs(times):
        sc = min(heights[i], heights[j])
        if best is None or sc > best[0]:
            best = (sc, float(times[j]))
    if best is None or best[0] < 0.5 * float(heights.max()):
        raise ProbeError("could not find the start marker. Start the phone recording BEFORE the probe "
                         "and keep the phone at the listening spot.")
    return best[1]


# --------------------------------------------------------------------------- #
# Delay analysis
# --------------------------------------------------------------------------- #
@dataclass
class DelayResult:
    arrival_ms: Dict[str, float]            # tau_k, mean over the four speakers = 0
    delay_ms: Dict[str, float]              # max(tau) - tau_k  (>= 0)
    spread_ms: float                        # max(tau) - min(tau)
    clock_ppm: float                        # phone clock minus sound-card clock
    residual_rms_ms: float
    per_speaker_std_ms: Dict[str, float]
    n_used: Dict[str, int]
    n_rejected: int
    warnings: List[str] = field(default_factory=list)


def _design(m, period_s):
    A = np.zeros((len(m), 5))
    A[:, 0] = 1.0
    A[:, 1] = m * period_s
    for k in range(1, 4):
        A[:, 1 + k] = ((m % 4) == k)
    return A


def fit_arrivals(slots, period_s, n_expected_per_speaker):
    """Least-squares fit of  t = a + (1 + eps) * m * period + tau_(m mod 4)  (tau mean-zero).

    Outliers (a wrong peak, a door slam) are removed one at a time, worst first, and the fit is
    repeated: removing all large residuals at once would also remove the good sweeps of the
    speaker whose delay the one bad peak had dragged along.
    """
    m = np.array([a for a, _ in slots], dtype=np.int64)
    t = np.array([b for _, b in slots], dtype=np.float64)
    A = _design(m, period_s)
    keep = np.ones(len(m), dtype=bool)
    max_reject = len(m) // 4
    rejected = 0
    while True:
        spk = m[keep] % 4
        for k in range(4):
            if int(np.sum(spk == k)) < MIN_SWEEPS_PER_SPEAKER:
                raise ProbeError(
                    f"only {int(np.sum(spk == k))} sweep(s) of {SPEAKERS[k]} were found (need "
                    f"{MIN_SWEEPS_PER_SPEAKER}). Is that speaker playing, and loud enough for the phone? "
                    "Raise spk_probe_level_dbfs or move the phone closer.")
        coef, *_ = np.linalg.lstsq(A[keep], t[keep], rcond=None)
        resid = t - A @ coef
        rk = resid[keep]
        sig = 1.4826 * float(np.median(np.abs(rk - np.median(rk))))
        limit = max(5.0 * sig, OUTLIER_MIN_S)
        worst = int(np.argmax(np.where(keep, np.abs(resid), -1.0)))
        if np.abs(resid[worst]) <= limit or rejected >= max_reject:
            break
        keep[worst] = False
        rejected += 1
    tau = np.array([0.0, coef[2], coef[3], coef[4]])
    tau -= tau.mean()
    return tau, float(coef[1] - 1.0), resid, keep, rejected


def analyze_delay_recording(x, sample_rate, s: Optional[ProbeSettings] = None) -> DelayResult:
    s = s or ProbeSettings.from_params()
    times, heights = find_sweeps(x, sample_rate, s)
    _, slots = locate_header_by_grid(times, heights, s.n_sweeps, s.period_s)
    tau, eps, resid, keep, rejected = fit_arrivals(slots, s.period_s, s.rounds)
    m = np.array([a for a, _ in slots])
    spk = m % 4
    tau_ms = tau * 1e3
    delay = tau_ms.max() - tau_ms
    std = {SPEAKERS[k]: float(np.std(resid[(spk == k) & keep]) * 1e3) for k in range(4)}
    used = {SPEAKERS[k]: int(np.sum((spk == k) & keep)) for k in range(4)}
    res = DelayResult(
        arrival_ms={SPEAKERS[k]: float(tau_ms[k]) for k in range(4)},
        delay_ms={SPEAKERS[k]: float(delay[k]) for k in range(4)},
        spread_ms=float(tau_ms.max() - tau_ms.min()),
        clock_ppm=float(eps * 1e6),
        residual_rms_ms=float(np.sqrt(np.mean(resid[keep] ** 2)) * 1e3),
        per_speaker_std_ms=std, n_used=used, n_rejected=int(rejected))
    if res.spread_ms > MAX_COMFORT_SPREAD_MS:
        res.warnings.append(f"the speakers differ by {res.spread_ms:.1f} ms, more than {MAX_COMFORT_SPREAD_MS:.0f} ms: "
                            "check the detection (move the phone closer, raise the level) before using these numbers")
    if res.residual_rms_ms > 0.15:
        res.warnings.append(f"the sweep times scatter by {res.residual_rms_ms:.2f} ms RMS: noisy recording or phone moved; "
                            "numbers are less certain (more rounds or a louder probe help)")
    if rejected > 0.25 * len(slots):
        res.warnings.append(f"{rejected} of {len(slots)} sweeps were thrown away as outliers")
    missing = s.n_sweeps - len(slots)
    if missing:
        res.warnings.append(f"{missing} of {s.n_sweeps} sweeps were not found")
    if abs(res.clock_ppm) > 500.0:
        res.warnings.append(f"the phone clock differs by {res.clock_ppm:.0f} ppm: unusual (it was removed from the result)")
    return res


# --------------------------------------------------------------------------- #
# Level analysis
# --------------------------------------------------------------------------- #
@dataclass
class LevelResult:
    level_db: Dict[str, float]              # band level per speaker, arbitrary reference
    relative_db: Dict[str, float]           # relative to the weakest speaker (0 = weakest)
    pass_std_db: Dict[str, float]
    snr_db: float
    altec_db: float                         # suggested quad_level_altec_db
    ctk_db: float                           # suggested quad_level_ctk_db
    front_minus_rear_db: float              # measured, before the sliders
    pair_imbalance_db: Dict[str, float]     # FL - FR and RL - RR
    warnings: List[str] = field(default_factory=list)


def suggest_sliders(level_db: Dict[str, float]) -> Tuple[float, float, float]:
    """(altec, ctk, front_minus_rear).  The louder pair is lowered, the weaker stays at 0 dB."""
    front = 0.5 * (level_db["FL"] + level_db["FR"])
    rear = 0.5 * (level_db["RL"] + level_db["RR"])
    d = front - rear
    lo_a = float(sp.PARAM_BY_KEY["quad_level_altec_db"].min)
    lo_c = float(sp.PARAM_BY_KEY["quad_level_ctk_db"].min)
    if d >= 0.0:
        return max(lo_a, -d), 0.0, d
    return 0.0, max(lo_c, d), d


def analyze_level_recording(x, sample_rate, s: Optional[ProbeSettings] = None) -> LevelResult:
    s = s or ProbeSettings.from_params()
    sr = float(sample_rate)
    x = np.asarray(x, dtype=np.float64)
    times, heights = find_sweeps(x, sr, s)
    h2 = locate_header_loud(times, heights)
    hi = min(s.noise_hi_hz, 0.45 * sr)
    if hi <= s.noise_lo_hz * 1.5:
        raise ProbeError("the recording sample rate is too low for the noise band")
    sos = sps.butter(4, [s.noise_lo_hz, hi], btype="bandpass", fs=sr, output="sos")
    xf = sps.sosfiltfilt(sos, x - float(np.mean(x)))
    cs = np.concatenate(([0.0], np.cumsum(xf * xf)))

    def power(a_s, b_s):
        i, j = int(round(a_s * sr)), int(round(b_s * sr))
        if i < 0 or j > len(xf) or j - i < int(0.1 * sr):
            raise ProbeError("the recording ends before the last noise segment: record until 2 s after the probe stops")
        return (cs[j] - cs[i]) / (j - i)

    seg = s.level_hold_s + LEVEL_GAP_S
    first = h2 + FIRST_SLOT_S
    gaps = []
    for idx in range(s.n_segments):
        end = first + idx * seg + s.level_hold_s
        gaps.append(power(end + 0.3, end + LEVEL_GAP_S - 0.2))
    h1 = h2 - HEADER_GAP_S
    if h1 - 0.2 > 0.35:
        gaps.append(power(0.05, h1 - 0.2))
    floor = max(float(min(gaps)), 1e-18)
    per = {k: [] for k in SPEAKERS}
    snr = []
    for idx in range(s.n_segments):
        a = first + idx * seg
        p = power(a + LEVEL_EDGE_S, a + s.level_hold_s - LEVEL_EDGE_S)
        snr.append(10.0 * math.log10(max(p, 1e-18) / floor))
        if snr[-1] < MIN_LEVEL_SNR_DB:
            raise ProbeError(f"{SPEAKERS[idx % 4]} is less than {MIN_LEVEL_SNR_DB:.0f} dB above the room noise: "
                             "raise spk_probe_level_dbfs, move the phone closer or make the room quieter")
        per[SPEAKERS[idx % 4]].append(10.0 * math.log10(p - floor))
    level = {k: float(np.mean(v)) for k, v in per.items()}
    std = {k: float(np.std(v)) for k, v in per.items()}
    weakest = min(level.values())
    altec, ctk, d = suggest_sliders(level)
    res = LevelResult(
        level_db=level, relative_db={k: v - weakest for k, v in level.items()}, pass_std_db=std,
        snr_db=float(min(snr)), altec_db=altec, ctk_db=ctk, front_minus_rear_db=d,
        pair_imbalance_db={"FL-FR": level["FL"] - level["FR"], "RL-RR": level["RL"] - level["RR"]})
    if res.snr_db < 15.0:
        res.warnings.append(f"the quietest speaker is only {res.snr_db:.0f} dB above the room noise: "
                            "raise spk_probe_level_dbfs for better numbers")
    if max(std.values()) > 1.5:
        res.warnings.append("the passes differ by more than 1.5 dB: the room is noisy or the phone moved")
    for pair, v in res.pair_imbalance_db.items():
        if abs(v) > 1.0:
            res.warnings.append(f"{pair} differ by {v:+.1f} dB inside one pair: the sliders cannot fix that "
                                "(check the speaker aim and the phone position; use the layout gain_db trims)")
    return res


# --------------------------------------------------------------------------- #
# Layout JSON
# --------------------------------------------------------------------------- #
def load_layout(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        raise ProbeError(f"cannot read layout {path}: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("speakers"), list):
        raise ProbeError(f"{path} is not a layout file (no 'speakers' list)")
    ids = {str(sp_.get("id")) for sp_ in data["speakers"] if isinstance(sp_, dict)}
    if not set(SPEAKERS) <= ids:
        raise ProbeError(f"{path} has speakers {sorted(ids)}; a desk quad layout with FL FR RL RR is needed")
    return data


def apply_delays_to_layout(data: dict, delay_ms: Dict[str, float], meta: Optional[dict] = None) -> dict:
    """Pure: set delay_ms of FL FR RL RR (other speakers untouched) and record how it was measured."""
    for spk in data["speakers"]:
        if isinstance(spk, dict) and spk.get("id") in delay_ms:
            spk["delay_ms"] = round(max(0.0, float(delay_ms[spk["id"]])), 4)
    if meta is not None:
        data.setdefault("speaker_probe", {})["delay"] = meta
    return data


def apply_levels_to_layout(data: dict, altec_db: float, ctk_db: float, meta: Optional[dict] = None) -> dict:
    """Pure: set quad_level_altec_db and quad_level_ctk_db (validated and clamped by the registry)."""
    params = data.setdefault("params", {})
    params["quad_level_altec_db"] = sp.PARAM_BY_KEY["quad_level_altec_db"].validate(round(float(altec_db), 1))
    params["quad_level_ctk_db"] = sp.PARAM_BY_KEY["quad_level_ctk_db"].validate(round(float(ctk_db), 1))
    if meta is not None:
        data.setdefault("speaker_probe", {})["level"] = meta
    return data


def write_layout(path: str, data: dict, backup: bool = True) -> Optional[str]:
    """Write the layout (a timestamped .bak copy of the old file first). Returns the backup path."""
    bak = None
    if backup and os.path.exists(path):
        bak = f"{path}.bak-{datetime.datetime.now():%Y%m%d-%H%M%S}"
        shutil.copy2(path, bak)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, path)
    return bak


def geometry_extra_ms(data: dict, arrival_ms: Dict[str, float]) -> Optional[Dict[str, float]]:
    """Measured arrival minus the arrival the layout geometry predicts (distance / c), mean-zero.

    A large value for one speaker is latency or placement the geometry does not know about (for
    example the Casio's own electronics, or a speaker that is not where the layout says).
    """
    try:
        lis = data.get("listener", {})
        lp = np.array([float(lis.get("x", 0.0)), float(lis.get("y", 0.0)), float(lis.get("z", 0.0))])
        temp = float(data.get("params", {}).get("temperature_c", 20.0))
        c = 331.3 + 0.606 * temp
        prop = {}
        for spk in data["speakers"]:
            if spk.get("id") in SPEAKERS:
                p = np.array([float(spk["x"]), float(spk["y"]), float(spk["z"])])
                prop[spk["id"]] = float(np.linalg.norm(p - lp)) / c * 1e3
        if set(prop) != set(SPEAKERS):
            return None
        mp = sum(prop.values()) / 4.0
        return {k: arrival_ms[k] - (prop[k] - mp) for k in SPEAKERS}
    except (KeyError, TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# Recording I/O and synthetic recordings
# --------------------------------------------------------------------------- #
def read_recording(path: str) -> Tuple[np.ndarray, int]:
    """WAV (any common bit depth) -> (mono float64, sample rate)."""
    try:
        import soundfile as sf
        data, sr = sf.read(path, dtype="float64", always_2d=True)
        return data.mean(axis=1), int(sr)
    except ImportError:
        pass
    except Exception as e:
        raise ProbeError(f"cannot read {path}: {e}. Export the phone recording as WAV.")
    try:
        from scipy.io import wavfile
        sr, data = wavfile.read(path)
    except Exception as e:
        raise ProbeError(f"cannot read {path} ({e}). Export the phone recording as WAV (16 or 24 bit) "
                         "or install soundfile (pip install soundfile) for FLAC / OGG.")
    data = np.asarray(data)
    if data.dtype.kind == "u":
        data = (data.astype(np.float64) - 128.0) / 128.0
    elif data.dtype.kind == "i":
        data = data.astype(np.float64) / float(np.iinfo(data.dtype).max)
    else:
        data = data.astype(np.float64)
    if data.ndim > 1:
        data = data.mean(axis=1)
    return data, int(sr)


def simulate_recording(train: np.ndarray, sample_rate: float, delays_ms: Dict[str, float], *,
                       gains_db: Optional[Dict[str, float]] = None, rec_rate: Optional[float] = None,
                       drift_ppm: float = 0.0, offset_s: float = 0.0, snr_db: Optional[float] = None,
                       reflection_db: Optional[float] = None, reflection_ms=4.0,
                       seed: int = 7) -> Tuple[np.ndarray, float]:
    """A synthetic phone recording of `train` (for tests and `selftest`; not used for real data).

    Each speaker is delayed by its `delays_ms` (exact fractional delay, FFT phase), scaled by
    `gains_db`, optionally followed by a reflection (`reflection_ms`: one number, or a dict per
    speaker: in a real room every speaker has its own reflections); the sum is resampled to `rec_rate` with the
    phone clock `drift_ppm` fast (negative = slow), started `offset_s` late, and white noise is
    added at `snr_db` relative to the RMS inside one speaker's bursts (so 0 dB = noise as loud
    as the sweep itself).
    """
    sr = float(sample_rate)
    gains_db = gains_db or {}
    pad = int(0.05 * sr)
    n = train.shape[0] + 2 * pad
    nfft = int(2 ** math.ceil(math.log2(n)))
    f = np.fft.rfftfreq(nfft, 1.0 / sr)
    mix = np.zeros(nfft)
    for k, spk in enumerate(SPEAKERS):
        col = np.zeros(nfft)
        col[pad:pad + train.shape[0]] = train[:, k]
        spec = np.fft.rfft(col)
        g = 10.0 ** (gains_db.get(spk, 0.0) / 20.0)
        shift = np.exp(-2j * math.pi * f * (delays_ms.get(spk, 0.0) * 1e-3))
        y = np.fft.irfft(spec * shift, nfft) * g
        if reflection_db is not None:
            extra = reflection_ms.get(spk, 4.0) if isinstance(reflection_ms, dict) else float(reflection_ms)
            shift2 = np.exp(-2j * math.pi * f * ((delays_ms.get(spk, 0.0) + extra) * 1e-3))
            y = y + np.fft.irfft(spec * shift2, nfft) * g * 10.0 ** (reflection_db / 20.0)
        mix += y
    rate = float(rec_rate or sr)
    if rate == sr and drift_ppm == 0.0 and offset_s == 0.0:
        rec = mix[:n]
    else:
        t_out = (np.arange(int((nfft / sr - offset_s) * rate)) / rate) / (1.0 + drift_ppm * 1e-6) + offset_s
        t_out = t_out[t_out < (nfft - 1) / sr]
        rec = spi.CubicSpline(np.arange(nfft) / sr, mix)(t_out)
    if snr_db is not None:
        tr = train.astype(np.float64)
        active = max(1, int(np.count_nonzero(tr[:, 0])))        # RMS inside the bursts, one speaker
        ref = math.sqrt(float(np.sum(tr[:, 0] ** 2)) / active) * 10.0 ** (max(gains_db.values(), default=0.0) / 20.0)
        rng = np.random.default_rng(seed)
        rec = rec + rng.standard_normal(len(rec)) * ref * 10.0 ** (-snr_db / 20.0)
    return rec, rate


# --------------------------------------------------------------------------- #
# Reports
# --------------------------------------------------------------------------- #
def format_delay_report(r: DelayResult, extra: Optional[Dict[str, float]] = None) -> str:
    lines = ["Delay probe result (arrival at the phone, relative; all four mean = 0):"]
    for k in SPEAKERS:
        line = (f"  {k}: arrives {r.arrival_ms[k]:+7.3f} ms   scatter {r.per_speaker_std_ms[k]:.3f} ms   "
                f"sweeps used {r.n_used[k]}   -> delay_ms {r.delay_ms[k]:.3f}")
        if extra is not None:
            line += f"   (geometry predicts it {extra[k] - r.arrival_ms[k]:+.3f} ms off)"
        lines.append(line)
    lines.append(f"  spread {r.spread_ms:.3f} ms; fit residual {r.residual_rms_ms:.3f} ms RMS; "
                 f"phone clock {r.clock_ppm:+.1f} ppm vs the sound card (removed)")
    if extra is not None:
        lines.append("  'off' = measured minus geometry (distance / c). Large for one speaker = latency or "
                     "placement the layout does not know about.")
    lines += [f"  WARNING: {w}" for w in r.warnings]
    return "\n".join(lines)


def format_level_report(r: LevelResult) -> str:
    lines = ["Level probe result (band level at the phone, relative to the weakest speaker):"]
    for k in SPEAKERS:
        lines.append(f"  {k}: {r.relative_db[k]:5.1f} dB above the weakest   (passes differ {r.pass_std_db[k]:.2f} dB)")
    lines.append(f"  front minus rear (before the sliders): {r.front_minus_rear_db:+.1f} dB; "
                 f"quietest speaker {r.snr_db:.0f} dB above the room noise")
    lines.append(f"  suggested sliders: Altec {r.altec_db:.1f} dB, CTK {r.ctk_db:.1f} dB (Common unchanged)")
    lines += [f"  WARNING: {w}" for w in r.warnings]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Playback
# --------------------------------------------------------------------------- #
def run_offline(train: np.ndarray, sr: float, orientation: str, block: int = 512) -> np.ndarray:
    """Pass the train through the output router on a fake stream; returns the peak per output column."""
    router = OutputRouter(block)
    peak = np.zeros(train.shape[1])
    for i in range(0, train.shape[0] - block + 1, block):
        out = np.array(train[i:i + block], dtype=np.float32)
        router.route(out, block, orientation)
        peak = np.maximum(peak, np.abs(out).max(axis=0))
    return peak


def play(train: np.ndarray, sr: int, device, orientation: str, block: int, channels: int) -> int:
    import sounddevice as sd
    router = OutputRouter(block)
    pos = [0]
    done = threading.Event()
    if channels > 4:
        pad = np.zeros((train.shape[0], channels), dtype=np.float32)
        pad[:, :4] = train
        train = pad
    elif channels < 4:
        print("The probe needs 4 output channels (see run_speaker_test.bat T1).")
        return 2

    def callback(outdata, frames, time_info, status):
        if status:
            print(f"  [{status}]")
        n = min(frames, train.shape[0] - pos[0])
        outdata[:n] = train[pos[0]:pos[0] + n]
        outdata[n:] = 0.0
        pos[0] += n
        router.route(outdata, frames, orientation)
        if pos[0] >= train.shape[0]:
            done.set()

    try:
        with sd.OutputStream(samplerate=sr, blocksize=block, device=device, channels=channels,
                             dtype="float32", callback=callback):
            try:
                while not done.wait(0.1):
                    pass
            except KeyboardInterrupt:
                print("stopped")
            done.wait(0.3)
    except Exception as e:
        print(f"Could not open {channels} output channels: {e}")
        print("Check Windows: blue jack = Rear speakers, setup = Quadraphonic, and try --device with a "
              "WASAPI shared device from list-devices.")
        return 1
    return 0


# --------------------------------------------------------------------------- #
# Command line
# --------------------------------------------------------------------------- #
def cmd_list_devices(args) -> int:
    import sounddevice as sd
    apis = sd.query_hostapis()
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] > 0:
            print(f"{i:3d}  {d['max_output_channels']} ch  {apis[d['hostapi']]['name']:<18} {d['name']}")
    return 0


def _train(args, s):
    return build_delay_train(args.rate, s) if args.mode == "delay" else build_level_train(args.rate, s)


def cmd_play(args) -> int:
    s = settings_with_overrides(args.set)
    train, info = _train(args, s)
    if args.apply_layout:
        delays = layout_delays(load_layout(args.apply_layout))
        train = apply_layout_delays(train, args.rate, delays)
        print("Verify run: each speaker delayed by the layout's delay_ms: "
              + ", ".join(f"{k} {delays.get(k, 0.0):.3f} ms" for k in SPEAKERS)
              + ".\nAnalyse this recording: all four should now arrive together (spread near 0).")
    how = ("Put the phone at the listening spot, start recording, wait 2 s, then this plays."
           if not args.dry_run else "Dry run: no sound card used.")
    print(f"{args.mode} probe: {info['duration_s']:.0f} s, level {s.level_dbfs:.1f} dBFS RMS; Casio {args.orientation}; "
          f"output columns {casio_column_map(args.orientation)}.\n{how}")
    if args.dry_run:
        for c, p in enumerate(run_offline(train, args.rate, args.orientation, args.block)):
            print(f"  column {c} ({SPEAKERS[c] if c < 4 else '-'}): peak {p:.4f}")
        return 0
    device = args.device
    if device is not None and str(device).isdigit():
        device = int(device)
    code = play(train, args.rate, device, args.orientation, args.block, args.channels)
    if code == 0:
        print("Done. Stop the recording after 2 s, save it as WAV, then run:\n"
              f"  python tools/speaker_probe.py analyze recording.wav --mode {args.mode} --layout YOUR_LAYOUT.json")
    return code


def cmd_analyze(args) -> int:
    s = settings_with_overrides(args.set)
    x, sr = read_recording(args.recording)
    print(f"{args.recording}: {len(x) / sr:.1f} s at {sr} Hz")
    data = load_layout(args.layout) if args.layout else None
    now = datetime.datetime.now().isoformat(timespec="seconds")
    if args.mode == "delay":
        r = analyze_delay_recording(x, sr, s)
        print(format_delay_report(r, geometry_extra_ms(data, r.arrival_ms) if data else None))
        if data is not None and not args.dry_run:
            if r.spread_ms > MAX_COMFORT_SPREAD_MS and not args.force:
                print(f"Not written: spread above {MAX_COMFORT_SPREAD_MS:.0f} ms (use --force to write anyway).")
                return 3
            apply_delays_to_layout(data, r.delay_ms, {"date": now, "recording": os.path.basename(args.recording),
                                                      "arrival_ms": r.arrival_ms, "residual_rms_ms": r.residual_rms_ms})
            bak = write_layout(args.layout, data)
            print(f"delay_ms written to {args.layout} (backup {bak}). Load it in the Layout tab; "
                  "do NOT press 'Apply auto alignment' afterwards (it writes the geometry delays back).")
    else:
        r = analyze_level_recording(x, sr, s)
        print(format_level_report(r))
        if data is not None and not args.dry_run:
            apply_levels_to_layout(data, r.altec_db, r.ctk_db, {"date": now, "recording": os.path.basename(args.recording),
                                                                "level_db": r.level_db})
            bak = write_layout(args.layout, data)
            print(f"quad_level_altec_db / quad_level_ctk_db written to {args.layout} (backup {bak}).")
        elif data is None:
            print("Give --layout FILE to write the two sliders into a layout, or set them by hand "
                  "(Mixer tab, Quad levels).")
    return 0


def cmd_selftest(args) -> int:
    s = ProbeSettings.from_params()
    inj = {"FL": 0.0, "FR": 0.30, "RL": 2.00, "RR": 2.40}
    train, _ = build_delay_train(48000, s)
    rec, rate = simulate_recording(train, 48000, inj, rec_rate=44100, drift_ppm=60.0, offset_s=0.37,
                                   snr_db=25.0, reflection_db=-4.0)
    r = analyze_delay_recording(rec, rate, s)
    print("selftest: injected arrival differences FL 0, FR 0.30, RL 2.00, RR 2.40 ms, phone 44.1 kHz, +60 ppm, "
          "noise 25 dB, reflections")
    print(format_delay_report(r))
    want = {k: max(inj.values()) - v for k, v in inj.items()}
    err = max(abs(r.delay_ms[k] - want[k]) for k in SPEAKERS)
    print(f"largest error {err:.3f} ms -> {'OK' if err < 0.1 else 'FAILED'}")
    return 0 if err < 0.1 else 1


def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list-devices", help="list output devices").set_defaults(fn=cmd_list_devices)
    for name, fn, help_ in (("play", cmd_play, "play the probe (record it with the phone)"),
                            ("analyze", cmd_analyze, "analyse a phone recording")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("--mode", choices=("delay", "level"), default="delay")
        p.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                       help="override a probe setting (must match between play and analyze)")
        p.set_defaults(fn=fn)
        if name == "play":
            p.add_argument("--device", help="output device index or part of its name")
            p.add_argument("--orientation", default=ORIENT_BACK, choices=CASIO_ORIENTATIONS)
            p.add_argument("--rate", type=int, default=48000)
            p.add_argument("--block", type=int, default=512)
            p.add_argument("--channels", type=int, default=4)
            p.add_argument("--dry-run", action="store_true", help="no sound card; report the peak per column")
            p.add_argument("--apply-layout", metavar="FILE",
                           help="verify: delay each speaker by the delay_ms in this layout, then record and analyse again")
        else:
            p.add_argument("recording", help="phone recording, WAV")
            p.add_argument("--layout", help="layout JSON to update (a .bak copy is kept)")
            p.add_argument("--dry-run", action="store_true", help="analyse only, write nothing")
            p.add_argument("--force", action="store_true", help="write even if the result looks wrong")
    sub.add_parser("selftest", help="synthetic recording, no hardware").set_defaults(fn=cmd_selftest)
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except ProbeError as e:
        print(f"error: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())


# PLAN_612 Phase P08b: 8-speaker (6.1.2) phone delay calibration
SPEAKERS_612 = ("FL", "FR", "SL", "SR", "RL", "RR", "TL", "TR")


def build_delay_train_612(sr: int, settings: Optional["ProbeSettings"] = None):
    s = settings or ProbeSettings(); sw = make_sweep(sr, s); n_sw = len(sw)
    first_s = LEAD_S + HEADER_GAP_S + FIRST_SLOT_S; n_sweeps = int(s.rounds) * 8
    train = np.zeros((int(math.ceil((first_s + n_sweeps * s.period_s + TAIL_S) * sr)), 8), dtype=np.float32)
    for h in (LEAD_S, LEAD_S + HEADER_GAP_S):
        i = int(round(h * sr))
        for c in range(8): train[i:i + n_sw, c] = sw
    for m in range(n_sweeps):
        i = int(round((first_s + m * s.period_s) * sr)); train[i:i + n_sw, m % 8] = sw
    return train, {"first_s": first_s, "n_sweeps": n_sweeps, "speakers": SPEAKERS_612}


def analyze_hex612_delays(recording: np.ndarray, sr: int, settings: Optional["ProbeSettings"] = None) -> Dict[str, object]:
    s = settings or ProbeSettings(); rec = np.asarray(recording, dtype=np.float64)
    if rec.ndim > 1: rec = rec.mean(axis=1)
    sw = make_sweep(sr, s).astype(np.float64)
    corr = sps.fftconvolve(rec, sw[::-1], mode="full")[len(sw) - 1:]; env = np.abs(sps.hilbert(corr))
    peak0 = int(np.argmax(env[:min(len(env), int((LEAD_S + 8.0) * sr))]))
    gap_samp = int(round(HEADER_GAP_S * sr)); tol_samp = int(round(HEADER_TOL_S * sr))
    p2_lo, p2_hi = max(0, peak0 + gap_samp - tol_samp), min(len(env), peak0 + gap_samp + tol_samp)
    p1_lo, p1_hi = max(0, peak0 - gap_samp - tol_samp), min(len(env), peak0 - gap_samp + tol_samp)
    marker1 = (p1_lo + int(np.argmax(env[p1_lo:p1_hi]))) if (float(np.max(env[p1_lo:p1_hi])) if p1_hi > p1_lo else 0.0) > (float(np.max(env[p2_lo:p2_hi])) if p2_hi > p2_lo else 0.0) else peak0
    first_slot = marker1 + int(round((HEADER_GAP_S + FIRST_SLOT_S) * sr)); n_sweeps = int(s.rounds) * 8; win = int(round(SLOT_TOL_S * sr))
    obs_n, obs_k, obs_t = [], [], []
    for m in range(n_sweeps):
        center = first_slot + int(round(m * s.period_s * sr)); lo, hi = max(0, center - win), min(len(env), center + win)
        if hi <= lo + 4: continue
        seg = env[lo:hi]; pk = int(np.argmax(seg)); delta = 0.0
        if 0 < pk < len(seg) - 1:
            y0, y1, y2 = float(seg[pk - 1]), float(seg[pk]), float(seg[pk + 1]); denom = y0 - 2.0 * y1 + y2
            if abs(denom) > 1e-12: delta = max(-0.5, min(0.5, 0.5 * (y0 - y2) / denom))
        obs_n.append(m); obs_k.append(m % 8); obs_t.append((lo + pk + delta) / float(sr))
    if len(obs_t) < 16: raise ValueError("Too few sweeps detected for 8-speaker 6.1.2 fit.")
    M = len(obs_t); A = np.zeros((M, 9), dtype=np.float64); y = np.zeros(M, dtype=np.float64)
    for ri, (m, k, tm) in enumerate(zip(obs_n, obs_k, obs_t)):
        A[ri, 0] = 1.0; A[ri, 1] = m * s.period_s
        if k > 0: A[ri, 1 + k] = 1.0
        y[ri] = tm - m * s.period_s
    coef, _, _, _ = np.linalg.lstsq(A, y, rcond=None)
    eps = float(coef[1]); tau = np.zeros(8, dtype=np.float64); tau[1:] = coef[2:]; tau_ms = tau * 1000.0; max_tau = float(np.max(tau_ms))
    return {
        "delay_ms": {SPEAKERS_612[k]: round(max_tau - float(tau_ms[k]), 3) for k in range(8)},
        "arrival_ms": {SPEAKERS_612[k]: round(float(tau_ms[k] - np.min(tau_ms)), 3) for k in range(8)},
        "D_ms": round(max(0.0, float(np.mean(tau_ms[6:8])) - float(np.median(tau_ms[:6]))), 3),
        "clock_ppm": round(eps * 1e6, 2), "sweeps_used": M,
    }
