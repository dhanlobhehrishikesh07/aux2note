"""
speaker_test.py  (Aux2Note / Live Looper Pro, Desk Quad Phase B -> Desk Hex Phase H3)

Test signals for N-speaker desk setups (Quad: 4, Hex: 6, later 8).
Plan: docs/DESK_QUAD_PLAN.md section 8, docs/HEX_PLAN.md Phase H3.

A test is a pre-computed loop of shape (samples, N) in LOGICAL order:
    Quad (4): FL, FR, RL, RR
    Hex  (6): FL, FR, SL, SR, RL, RR

The audio callback only copies slices and multiplies by a gain: no allocation,
no locks. Default `speaker_set` is `QUAD_SET` so all existing quad callers and
tests remain bit-identical.
"""

import math
from typing import Dict, Optional, Sequence, Tuple

import numpy as np

import desk_quad
from desk_quad import casio_column_map, ORIENT_BACK
from speaker_sets import HEX612_SET, HEX_SET, QUAD_SET, SpeakerSet, speaker_set_for_channels
from spatial_params import PARAM_BY_KEY

# --------------------------------------------------------------------------- #
# Quad defaults (preserved as module-level constants for backward compat)
# --------------------------------------------------------------------------- #
SPEAKER_IDS = QUAD_SET.speaker_ids
COLUMN = QUAD_SET.column_of

BEEP_ORDER = QUAD_SET.beep_order                           # ("FL", "FR", "RR", "RL")
BEEP_COUNT = {sid: i + 1 for i, sid in enumerate(BEEP_ORDER)}
BEEP_FREQ_HZ = 1000.0
BEEP_DUR_S = 0.12
BEEP_GAP_S = 0.18
BEEP_FADE_S = 0.01
IDENTIFY_PAUSE_S = 1.0

PAIRS = QUAD_SET.pairs

NOISE_LOOP_S = 8.0
HOLD_S = {"T3": 5.0, "T4": 6.0, "T9": 4.0, "T6": 4.0}
SEGMENT_FADE_S = 0.05
CLICK_PERIOD_S = 1.0
CLICK_PEAK_UNIT = 4.0
CLICK_LEN_S = 0.001
CLICK_FREQ_HZ = 2000.0
BASS_FREQ_HZ = 60.0
CLIP_FREQ_HZ = 1000.0

PEAK_CEILING = 0.99
SLEW_S = 0.02

TEST_INFO = {
    "T1": ("identify", "Identify", "One speaker at a time with 1..N beeps."),
    "T2": ("solo", "Solo hold", "Pink noise held on one speaker; listen for buzz and crosstalk."),
    "T3": ("pairs", "Pair test", "Pink noise on two speakers; the image should sit on the centre line."),
    "T4": ("level", "Level match", "Pink noise on one speaker at a time; read an SPL app at the head position."),
    "T5": ("delay", "Delay check", "One click from all speakers at once; should be heard as one point at the head."),
    "T6": ("polarity", "Polarity", "A pair in phase (focused), then the second speaker inverted (hollow, wide)."),
    "T7": ("circle", "Circle", "A source going once round the head in ring order; note where it jumps."),
    "T8": ("bass", "Bass fold", "60 Hz on RL: checks low-end routing / full-range response."),
    "T9": ("clip", "Clip check", "1 kHz sine, one speaker at a time; listen for flattening or buzzing."),
    "T10": ("all", "Slider balance", "Independent pink noise on all speakers at once."),
}
TEST_IDS = tuple(TEST_INFO)


def _resolve_set(speaker_set: Optional[SpeakerSet] = None,
                 n_channels: Optional[int] = None,
                 targets: Optional[Sequence] = None) -> SpeakerSet:
    if speaker_set is not None:
        return speaker_set
    if n_channels is not None:
        return speaker_set_for_channels(n_channels)
    if targets is not None:
        tset = set(targets)
        if tset - set(HEX_SET.speaker_ids) and tset.issubset(set(HEX612_SET.speaker_ids)): return HEX612_SET
        if tset - set(QUAD_SET.speaker_ids) and tset.issubset(set(HEX_SET.speaker_ids)): return HEX_SET
    return QUAD_SET


# --------------------------------------------------------------------------- #
# Signal building blocks (pure functions)
# --------------------------------------------------------------------------- #
def pink_noise(n: int, sample_rate: float, lo_hz: float, hi_hz: float, seed: int = 1) -> np.ndarray:
    """Band-limited pink noise, one circular loop of `n` samples, RMS exactly 1."""
    n = int(n)
    if n < 16:
        raise ValueError("noise loop too short")
    f = np.fft.rfftfreq(n, 1.0 / float(sample_rate))
    mag = np.zeros_like(f)
    band = (f >= lo_hz) & (f <= hi_hz) & (f > 0.0)
    if not np.any(band):
        raise ValueError("noise band contains no frequency bin")
    mag[band] = f[band] ** -0.5
    phase = np.random.default_rng(seed).uniform(0.0, 2.0 * math.pi, size=f.shape)
    spec = mag * np.exp(1j * phase)
    if n % 2 == 0:
        spec[-1] = spec[-1].real
    x = np.fft.irfft(spec, n)
    return x / math.sqrt(float(np.mean(x * x)))


def sine_loop(n: int, sample_rate: float, freq_hz: float) -> np.ndarray:
    """Sine of unit RMS, `n` samples."""
    t = np.arange(int(n), dtype=np.float64)
    return math.sqrt(2.0) * np.sin(2.0 * math.pi * freq_hz * t / float(sample_rate))


def fade_edges(x: np.ndarray, fade_samples: int) -> np.ndarray:
    """Raised-cosine fade in and out over `fade_samples` (in place, returns x)."""
    k = int(min(fade_samples, len(x) // 2))
    if k > 0:
        ramp = 0.5 - 0.5 * np.cos(np.pi * (np.arange(k) + 0.5) / k)
        x[:k] *= ramp
        x[len(x) - k:] *= ramp[::-1]
    return x


def beep(sample_rate: float, freq_hz=BEEP_FREQ_HZ, dur_s=BEEP_DUR_S, fade_s=BEEP_FADE_S) -> np.ndarray:
    """One beep: unit-RMS sine with raised-cosine edges."""
    n = int(round(dur_s * sample_rate))
    return fade_edges(sine_loop(n, sample_rate, freq_hz), int(round(fade_s * sample_rate)))


def click(sample_rate: float) -> np.ndarray:
    """One click: a 1 ms Hann-windowed 2 kHz burst, peak CLICK_PEAK_UNIT."""
    n = max(8, int(round(CLICK_LEN_S * sample_rate)))
    t = np.arange(n, dtype=np.float64)
    win = 0.5 - 0.5 * np.cos(2.0 * math.pi * (t + 0.5) / n)
    burst = win * np.sin(2.0 * math.pi * CLICK_FREQ_HZ * t / float(sample_rate))
    return CLICK_PEAK_UNIT * burst / float(np.max(np.abs(burst)))


def circle_gains(azimuth_deg: np.ndarray, speaker_az_deg: Dict[str, float],
                 speaker_set: Optional[SpeakerSet] = None) -> np.ndarray:
    """Constant-power pairwise pan gains for a source going round the head in ring order.

    Returns an array `(len(azimuth_deg), N)` in `speaker_set.speaker_ids` column order.
    At a speaker's own azimuth only that speaker is non-zero.
    """
    if speaker_set is None:
        if len(speaker_az_deg) == 8 and set(HEX612_SET.speaker_ids).issubset(speaker_az_deg.keys()): speaker_set = HEX612_SET
        elif len(speaker_az_deg) == 6 and set(HEX_SET.speaker_ids).issubset(speaker_az_deg.keys()): speaker_set = HEX_SET
        else: speaker_set = QUAD_SET
    sids = speaker_set.speaker_ids
    col_of = speaker_set.column_of
    n_spk = speaker_set.n_channels

    ring = sorted(((float(speaker_az_deg[s]) % 360.0, col_of[s]) for s in sids))
    az = np.array([a for a, _ in ring])
    cols = np.array([c for _, c in ring])
    az_ext = np.append(az, az[0] + 360.0)
    a = np.asarray(azimuth_deg, dtype=np.float64) % 360.0
    a = np.where(a < az[0], a + 360.0, a)
    k = np.clip(np.searchsorted(az_ext, a, side="right") - 1, 0, len(az) - 1)
    u = (a - az_ext[k]) / (az_ext[k + 1] - az_ext[k])
    g0 = np.cos(u * math.pi / 2.0)
    g1 = np.sin(u * math.pi / 2.0)
    out = np.zeros((len(a), n_spk), dtype=np.float64)
    idx = np.arange(len(a))
    out[idx, cols[k]] = g0
    out[idx, cols[(k + 1) % len(az)]] = g1
    return out


# --------------------------------------------------------------------------- #
# Loop builders (unit level; the player applies the gain)
# --------------------------------------------------------------------------- #
def _check_targets(targets, default, sset: SpeakerSet) -> Tuple[str, ...]:
    t = tuple(default if targets is None else targets)
    col_of = sset.column_of
    for s in t:
        if s not in col_of:
            raise ValueError(f"unknown speaker {s!r}; use one of {sset.speaker_ids}")
    if not t:
        raise ValueError("targets is empty")
    return t


def _one(targets, default, test_id, sset: SpeakerSet) -> str:
    t = _check_targets(targets, default, sset)
    if len(t) != 1:
        raise ValueError(f"{test_id} plays exactly one speaker; got {len(t)}")
    return t[0]


def _seg(n: int, signals: Dict[str, np.ndarray], sset: SpeakerSet) -> np.ndarray:
    out = np.zeros((n, sset.n_channels), dtype=np.float64)
    col_of = sset.column_of
    for sid, x in signals.items():
        out[:, col_of[sid]] = x
    return out


def _cycle(sr, targets, make, hold_s, sset: SpeakerSet, fade_s=SEGMENT_FADE_S):
    n = int(round(hold_s * sr))
    fade = int(round(fade_s * sr))
    segs = []
    for entry in targets:
        sig = make(entry, n)
        if len(targets) > 1:
            sig = {s: fade_edges(x.copy(), fade) for s, x in sig.items()}
        segs.append(_seg(n, sig, sset))
    return np.concatenate(segs, axis=0)


def build_loop(test_id: str, sample_rate: float, *, targets: Optional[Sequence] = None,
               noise_lo_hz: Optional[float] = None, noise_hi_hz: Optional[float] = None,
               circle_period_s: Optional[float] = None,
               azimuths_deg: Optional[Dict[str, float]] = None,
               hold_s: Optional[float] = None,
               speaker_set: Optional[SpeakerSet] = None,
               n_channels: Optional[int] = None) -> np.ndarray:
    """Build the unit-level loop `(samples, N)` in logical column order of `speaker_set`."""
    if test_id not in TEST_INFO:
        raise ValueError(f"unknown test {test_id!r}; use one of {TEST_IDS}")
    sset = _resolve_set(speaker_set=speaker_set, n_channels=n_channels, targets=targets)
    sr = float(sample_rate)
    lo = PARAM_BY_KEY["spk_test_noise_lo_hz"].validate(
        PARAM_BY_KEY["spk_test_noise_lo_hz"].default if noise_lo_hz is None else noise_lo_hz)
    hi = PARAM_BY_KEY["spk_test_noise_hi_hz"].validate(
        PARAM_BY_KEY["spk_test_noise_hi_hz"].default if noise_hi_hz is None else noise_hi_hz)
    if hi <= lo:
        raise ValueError("noise high edge must be above the low edge")
    sids = sset.speaker_ids
    seed = {s: 11 + i for i, s in enumerate(sids)}
    noise = lambda n, sid: pink_noise(n, sr, lo, hi, seed[sid])  # noqa: E731

    if test_id == "T1":                                          # identify: 1..N beeps
        order = _check_targets(targets, sset.beep_order, sset)
        beep_count = {sid: i + 1 for i, sid in enumerate(sset.beep_order)}
        b = beep(sr)
        gap = np.zeros(int(round(BEEP_GAP_S * sr)))
        pause = np.zeros(int(round(IDENTIFY_PAUSE_S * sr)))
        parts = []
        for sid in order:
            col = np.concatenate([np.concatenate([b, gap]) for _ in range(beep_count[sid])] + [pause])
            parts.append(_seg(len(col), {sid: col}, sset))
        return np.concatenate(parts, axis=0)

    if test_id == "T2":                                          # solo hold
        sid = _one(targets, (sids[0],), "T2", sset)
        n = int(round(NOISE_LOOP_S * sr))
        return _seg(n, {sid: noise(n, sid)}, sset)

    if test_id == "T3":                                          # pairs
        if targets is None:
            pairs = sset.pairs
        else:
            pair = _check_targets(targets, (), sset)
            if len(pair) != 2 or pair[0] == pair[1]:
                raise ValueError("T3 targets must be two different speakers")
            pairs = (pair,)
        def make_pair(entry, n):
            x = noise(n, entry[0])
            return {entry[0]: x, entry[1]: x}
        return _cycle(sr, pairs, make_pair, hold_s or HOLD_S["T3"], sset)

    if test_id == "T4":                                          # level match
        order = _check_targets(targets, sids, sset)
        return _cycle(sr, [(s,) for s in order], lambda e, n: {e[0]: noise(n, e[0])},
                      hold_s or HOLD_S["T4"], sset)

    if test_id == "T5":                                          # delay check
        every = _check_targets(targets, sids, sset)
        n = int(round(CLICK_PERIOD_S * sr))
        c = click(sr)
        x = np.zeros(n)
        x[:len(c)] = c
        return _seg(n, {s: x for s in every}, sset)

    if test_id == "T6":                                          # polarity
        pair = _check_targets(targets, (sids[0], sids[1]), sset)
        if len(pair) != 2 or pair[0] == pair[1]:
            raise ValueError("T6 targets must be two different speakers")
        n = int(round((hold_s or HOLD_S["T6"]) * sr))
        x = noise(n, pair[0])
        fade = int(round(SEGMENT_FADE_S * sr))
        halves = []
        for sign in (1.0, -1.0):
            half = _seg(n, {pair[0]: x, pair[1]: sign * x}, sset)
            for c in range(sset.n_channels):
                fade_edges(half[:, c], fade)
            halves.append(half)
        return np.concatenate(halves, axis=0)

    if test_id == "T7":                                          # circle
        period = PARAM_BY_KEY["spk_test_circle_period_s"].validate(
            PARAM_BY_KEY["spk_test_circle_period_s"].default if circle_period_s is None else circle_period_s)
        if azimuths_deg is None:
            if sset is QUAD_SET:
                azimuths_deg = desk_quad.speaker_azimuths_deg(desk_quad.DeskQuadGeometry())
            else:
                azimuths_deg = sset.azimuths_dict
        n = int(round(period * sr))
        az = 360.0 * np.arange(n) / float(n)
        return circle_gains(az, azimuths_deg, speaker_set=sset) * pink_noise(n, sr, lo, hi, seed[sids[0]])[:, None]

    if test_id == "T8":                                          # bass fold / 60 Hz
        default_t8 = ("RL",) if "RL" in sset.column_of else (sids[-1],)
        sid = _one(targets, default_t8, "T8", sset)
        n = int(round(sr))
        return _seg(n, {sid: sine_loop(n, sr, BASS_FREQ_HZ)}, sset)

    if test_id == "T9":                                          # clip check
        order = _check_targets(targets, sids, sset)
        return _cycle(sr, [(s,) for s in order],
                      lambda e, n: {e[0]: sine_loop(n, sr, CLIP_FREQ_HZ)}, hold_s or HOLD_S["T9"], sset)

    # T10: independent noise on all N speakers
    every = _check_targets(targets, sids, sset)
    n = int(round(NOISE_LOOP_S * sr))
    return _seg(n, {s: noise(n, s) for s in every}, sset)


# --------------------------------------------------------------------------- #
# The player used by the audio callback
# --------------------------------------------------------------------------- #
class MultiChannelTestSignal:
    """Plays one N-speaker test loop on the output columns; replaces the looper mix while active."""
    __test__ = False

    def __init__(self, test_id: str, sample_rate: float = 48000, level_dbfs: Optional[float] = None,
                 column_map: Optional[Sequence[int]] = None,
                 speaker_set: Optional[SpeakerSet] = None,
                 n_channels: Optional[int] = None, **options):
        if test_id not in TEST_INFO:
            raise ValueError(f"unknown test {test_id!r}; use one of {TEST_IDS}")
        if speaker_set is None and n_channels is None and column_map is not None:
            if len(column_map) in (4, 6, 8):
                n_channels = len(column_map)
        self.speaker_set = _resolve_set(speaker_set=speaker_set, n_channels=n_channels,
                                        targets=options.get("targets"))
        self.n_channels = self.speaker_set.n_channels
        self.test_id = test_id
        self.sr = float(sample_rate)
        self.kind, self.title, self.hint = TEST_INFO[test_id]
        self._loop = np.ascontiguousarray(
            build_loop(test_id, self.sr, speaker_set=self.speaker_set, **options),
            dtype=np.float32,
        )
        self._peak_unit = float(np.max(np.abs(self._loop)))
        sids = self.speaker_set.speaker_ids
        col_of = self.speaker_set.column_of
        self.active_speakers = tuple(sids[i] for i in range(self.n_channels) if np.any(self._loop[:, i]))
        self._active = tuple(col_of[s] for s in self.active_speakers)
        self._pos = 0
        self._gain = 0.0
        self._slew = 1.0 / (SLEW_S * self.sr)
        self._stopping = False
        self.finished = False
        self._frames = 0
        self._ramp = self._gvec = None
        default_cmap = self.speaker_set.identity_map
        self.column_map = self._checked_map(default_cmap if column_map is None else column_map)
        spec = PARAM_BY_KEY["spk_test_level_dbfs"]
        self.level_dbfs = spec.default
        self._target_gain = 0.0
        self.set_level_dbfs(spec.default if level_dbfs is None else level_dbfs)

    def _checked_map(self, column_map) -> Tuple[int, ...]:
        m = tuple(int(c) for c in column_map)
        if len(m) != self.n_channels or any(c < 0 for c in m) or len(set(m)) != self.n_channels:
            raise ValueError(f"column_map must be {self.n_channels} different non-negative columns")
        return m

    def set_level_dbfs(self, level_dbfs: float) -> float:
        spec = PARAM_BY_KEY["spk_test_level_dbfs"]
        self.level_dbfs = float(spec.validate(level_dbfs))
        want = 10.0 ** (self.level_dbfs / 20.0)
        cap = PEAK_CEILING / self._peak_unit if self._peak_unit > 0.0 else want
        self._target_gain = min(want, cap)
        return self.effective_level_dbfs

    @property
    def effective_level_dbfs(self) -> float:
        return 20.0 * math.log10(self._target_gain) if self._target_gain > 0.0 else float("-inf")

    def set_column_map(self, column_map: Sequence[int]) -> None:
        self.column_map = self._checked_map(column_map)

    def set_orientation(self, orientation: str) -> None:
        self.set_column_map(casio_column_map(orientation))

    def stop(self) -> None:
        self._stopping = True

    @property
    def loop_seconds(self) -> float:
        return self._loop.shape[0] / self.sr

    def _ensure(self, frames: int) -> None:
        if frames != self._frames:
            self._ramp = (np.arange(1, frames + 1, dtype=np.float32) / float(frames))
            self._gvec = np.zeros(frames, dtype=np.float32)
            self._frames = frames

    def process(self, outdata: np.ndarray, frames: int) -> float:
        """Fill `outdata` (frames x channels). Returns an upper bound of the block peak."""
        outdata.fill(0.0)
        if self.finished or frames <= 0:
            return 0.0
        self._ensure(frames)
        target = 0.0 if self._stopping else self._target_gain
        g0 = self._gain
        step = target - g0
        limit = self._slew * frames
        if step > limit:
            step = limit
        elif step < -limit:
            step = -limit
        g1 = g0 + step
        if self._stopping and abs(target - g1) < 1e-9:
            g1 = 0.0
        gvec = self._gvec
        np.multiply(self._ramp, np.float32(step), out=gvec)
        gvec += np.float32(g0)
        self._gain = g1

        loop = self._loop
        total = loop.shape[0]
        cmap = self.column_map
        n_out = outdata.shape[1]
        pos = self._pos
        done = 0
        while done < frames:
            n = min(frames - done, total - pos)
            for i in self._active:
                col = cmap[i]
                if col < n_out:
                    np.multiply(loop[pos:pos + n, i], gvec[done:done + n],
                                out=outdata[done:done + n, col])
            pos = (pos + n) % total
            done += n
        self._pos = pos
        if self._stopping and g1 == 0.0:
            self.finished = True
        return self._peak_unit * max(g0, g1)


class SingleSpeakerToneSignal:
    """One-shot identification tone played through the running AudioEngine (C11/P08a)."""
    __test__ = False

    TONE_MAP = {
        "FL": ((0,), 440.0, 0.65, 0.22), "FR": ((1,), 505.0, 0.65, 0.22),
        "SL": ((2,), 570.0, 0.65, 0.22), "SR": ((3,), 635.0, 0.65, 0.22),
        "RL": ((4,), 700.0, 0.65, 0.22), "RR": ((5,), 765.0, 0.65, 0.22),
        "SUB": ((6, 7), 60.0, 1.00, 0.35), "TL": ((6,), 880.0, 0.65, 0.22), "TR": ((7,), 1060.0, 0.65, 0.22),
    }

    def __init__(self, code: str, sample_rate: float = 48000.0, freq_hz: Optional[float] = None,
                 duration_s: Optional[float] = None, amp: Optional[float] = None):
        c = str(code).strip().upper()
        if c not in self.TONE_MAP: raise ValueError(f"Unknown speaker code {code!r}")
        cols, def_f, def_d, def_a = self.TONE_MAP[c]
        self.code = c; self.speaker_set = HEX612_SET; self.n_channels = 8
        self.title = f"Single {c}"; self.active_speakers = ("TL", "TR") if c == "SUB" else (c,)
        self.cols = cols; self.sr = float(sample_rate)
        f = float(def_f if freq_hz is None else freq_hz); dur = float(def_d if duration_s is None else duration_s); a = float(def_a if amp is None else amp)
        n = max(64, int(round(self.sr * dur))); t = np.arange(n, dtype=np.float32) / np.float32(self.sr)
        env = np.minimum(1.0, np.minimum(t / 0.015, (dur - t) / 0.015)).astype(np.float32)
        self._buf = (a * np.sin(2.0 * math.pi * f * t) * env).astype(np.float32)
        self._pos = 0; self.finished = False; self.effective_level_dbfs = 20.0 * math.log10(max(1e-6, a))

    def stop(self): self.finished = True

    def process(self, outdata: np.ndarray, frames: int) -> float:
        outdata.fill(0.0)
        if self.finished or frames <= 0: return 0.0
        rem = len(self._buf) - self._pos
        if rem <= 0: self.finished = True; return 0.0
        n = min(int(frames), rem); seg = self._buf[self._pos:self._pos + n]
        for col in self.cols:
            if col < outdata.shape[1]: outdata[:n, col] = seg
        self._pos += n
        if self._pos >= len(self._buf): self.finished = True
        return float(np.max(np.abs(seg))) if n > 0 else 0.0
