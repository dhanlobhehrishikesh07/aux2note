"""
speaker_test.py  (Aux2Note / Live Looper Pro, Desk Quad Phase B)

Test signals for the four speaker desk setup (Altec VS4121 front pair FL / FR,
Casio CTK-2500 rear pair RL / RR).  Plan: docs/DESK_QUAD_PLAN.md section 8.

No sound card and no GUI needed to build or check a signal.  A test is a
pre-computed loop of shape (samples, 4) in LOGICAL order

    column 0 = FL, 1 = FR, 2 = RL, 3 = RR       (desk_quad.SPEAKER_IDS)

so the audio callback only copies slices and multiplies by a gain: no
allocation, no locks.  `MultiChannelTestSignal.process` then sends logical
speaker i to output column `column_map[i]` (the Casio orientation swap from
`desk_quad.casio_column_map`; Phase C moves this routing into the shared
output router, the rule stays "one place").

Tests (plan section 8)

    T1 identify   beeps, one speaker at a time: FL 1, FR 2, RR 3, RL 4
    T2 solo       pink noise held on one speaker
    T3 pairs      the same noise on two speakers: FL+FR, RL+RR, FL+RL, FR+RR
    T4 level      pink noise on one speaker at a time, for an SPL app
    T5 delay      one click from all four at once
    T6 polarity   a pair in phase, then the second speaker inverted
    T7 circle     a source going once round the head
    T8 bass       60 Hz sine on RL (played by the Altec sub after Phase D)
    T9 clip       1 kHz sine, one speaker at a time
    T10 all four  independent pink noise on all four at once

Formulas
--------
    pink noise   |X(f)| = f^-1/2  for lo <= f <= hi, else 0; random phase;
                 x = irfft(X); x scaled so RMS over the whole loop is 1.
                 The loop is circular, so it repeats without a seam.
    level        gain = 10^(level_dbfs / 20) on a unit-RMS loop (RMS level).
                 Capped at 0.99 / loop_peak so a loud setting cannot clip.
    circle       azimuth(t) = 360 * t / T  (0 = ahead, + = clockwise, to the
                 right).  Between two neighbouring speakers at azimuths a0, a1:
                     u = (az - a0) / (a1 - a0)
                     g0 = cos(u * pi/2),  g1 = sin(u * pi/2)
                 so g0^2 + g1^2 = 1 (constant power).
    start / stop gain slews at most full scale in 20 ms (no thump).
"""

import math
from typing import Dict, Optional, Sequence, Tuple

import numpy as np

import desk_quad
from desk_quad import SPEAKER_IDS, casio_column_map, ORIENT_BACK
from spatial_params import PARAM_BY_KEY

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #
COLUMN = {sid: i for i, sid in enumerate(SPEAKER_IDS)}     # FL 0, FR 1, RL 2, RR 3

BEEP_ORDER = ("FL", "FR", "RR", "RL")                       # T1 order
BEEP_COUNT = {"FL": 1, "FR": 2, "RR": 3, "RL": 4}           # T1 beeps per speaker
BEEP_FREQ_HZ = 1000.0
BEEP_DUR_S = 0.12
BEEP_GAP_S = 0.18
BEEP_FADE_S = 0.01
IDENTIFY_PAUSE_S = 1.0          # silence after each speaker's beeps

PAIRS = (("FL", "FR"), ("RL", "RR"), ("FL", "RL"), ("FR", "RR"))   # T3

NOISE_LOOP_S = 8.0              # length of a held noise loop
HOLD_S = {"T3": 5.0, "T4": 6.0, "T9": 4.0, "T6": 4.0}              # seconds per segment
SEGMENT_FADE_S = 0.05           # fade in / out of a segment inside a cycle
CLICK_PERIOD_S = 1.0
CLICK_PEAK_UNIT = 4.0           # clicks peak 12 dB above the RMS level
CLICK_LEN_S = 0.001
CLICK_FREQ_HZ = 2000.0
BASS_FREQ_HZ = 60.0
CLIP_FREQ_HZ = 1000.0

PEAK_CEILING = 0.99             # gain is capped so loop_peak * gain <= this
SLEW_S = 0.02                   # full-scale gain change takes at least this long

TEST_INFO = {
    "T1": ("identify", "Identify", "One speaker at a time: FL 1 beep, FR 2, RR 3, RL 4."),
    "T2": ("solo", "Solo hold", "Pink noise held on one speaker; listen for buzz and for sound from the others."),
    "T3": ("pairs", "Pair test", "Pink noise on two speakers; the image should sit on the centre line."),
    "T4": ("level", "Level match", "Pink noise on one speaker at a time; read an SPL app at the head position."),
    "T5": ("delay", "Delay check", "One click from all four speakers; it should be heard as one point at the head."),
    "T6": ("polarity", "Polarity", "A pair in phase (focused), then the second speaker inverted (hollow, wide)."),
    "T7": ("circle", "Circle", "A source going once round the head; note where it jumps."),
    "T8": ("bass", "Bass fold", "60 Hz on RL: should come from the Altec sub after Phase D, not the Casio."),
    "T9": ("clip", "Clip check", "1 kHz sine, one speaker at a time; listen for flattening or buzzing."),
    "T10": ("all", "Slider balance", "Independent pink noise on all four at once."),
}
TEST_IDS = tuple(TEST_INFO)


# --------------------------------------------------------------------------- #
# Signal building blocks (pure functions)
# --------------------------------------------------------------------------- #
def pink_noise(n: int, sample_rate: float, lo_hz: float, hi_hz: float, seed: int = 1) -> np.ndarray:
    """Band-limited pink noise, one circular loop of `n` samples, RMS exactly 1.

    |X(f)| = f^-1/2 inside [lo, hi] (equal energy per octave), zero outside,
    uniform random phase.  Returned as float64.
    """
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
        spec[-1] = spec[-1].real        # the Nyquist bin must be real
    x = np.fft.irfft(spec, n)
    return x / math.sqrt(float(np.mean(x * x)))


def sine_loop(n: int, sample_rate: float, freq_hz: float) -> np.ndarray:
    """Sine of unit RMS, `n` samples; periodic when freq * n / sample_rate is an integer."""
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
    """One beep: unit-RMS sine with raised-cosine edges (no click at start or end)."""
    n = int(round(dur_s * sample_rate))
    return fade_edges(sine_loop(n, sample_rate, freq_hz), int(round(fade_s * sample_rate)))


def click(sample_rate: float) -> np.ndarray:
    """One click: a 1 ms Hann-windowed 2 kHz burst, peak CLICK_PEAK_UNIT."""
    n = max(8, int(round(CLICK_LEN_S * sample_rate)))
    t = np.arange(n, dtype=np.float64)
    win = 0.5 - 0.5 * np.cos(2.0 * math.pi * (t + 0.5) / n)
    burst = win * np.sin(2.0 * math.pi * CLICK_FREQ_HZ * t / float(sample_rate))
    return CLICK_PEAK_UNIT * burst / float(np.max(np.abs(burst)))


def circle_gains(azimuth_deg: np.ndarray, speaker_az_deg: Dict[str, float]) -> np.ndarray:
    """Constant-power pairwise pan gains for a source going round the head.

    `azimuth_deg`: array of source azimuths in degrees (0 = ahead, + = right).
    `speaker_az_deg`: signed azimuths of FL, FR, RL, RR (desk_quad.speaker_azimuths_deg).
    Returns an array (len(azimuth_deg), 4) in logical order FL, FR, RL, RR.
    At a speaker's own azimuth only that speaker is non-zero.
    """
    ring = sorted(((float(speaker_az_deg[s]) % 360.0, COLUMN[s]) for s in SPEAKER_IDS))
    az = np.array([a for a, _ in ring])
    cols = np.array([c for _, c in ring])
    az_ext = np.append(az, az[0] + 360.0)
    a = np.asarray(azimuth_deg, dtype=np.float64) % 360.0
    a = np.where(a < az[0], a + 360.0, a)
    k = np.clip(np.searchsorted(az_ext, a, side="right") - 1, 0, len(az) - 1)
    u = (a - az_ext[k]) / (az_ext[k + 1] - az_ext[k])
    g0 = np.cos(u * math.pi / 2.0)
    g1 = np.sin(u * math.pi / 2.0)
    out = np.zeros((len(a), 4), dtype=np.float64)
    idx = np.arange(len(a))
    out[idx, cols[k]] = g0
    out[idx, cols[(k + 1) % len(az)]] = g1
    return out


# --------------------------------------------------------------------------- #
# Loop builders (unit level; the player applies the gain)
# --------------------------------------------------------------------------- #
def _check_targets(targets, default) -> Tuple[str, ...]:
    t = tuple(default if targets is None else targets)
    for s in t:
        if s not in COLUMN:
            raise ValueError(f"unknown speaker {s!r}; use one of {SPEAKER_IDS}")
    if not t:
        raise ValueError("targets is empty")
    return t


def _one(targets, default, test_id) -> str:
    t = _check_targets(targets, default)
    if len(t) != 1:
        raise ValueError(f"{test_id} plays exactly one speaker; got {len(t)}")
    return t[0]


def _seg(n: int, signals: Dict[str, np.ndarray]) -> np.ndarray:
    out = np.zeros((n, 4), dtype=np.float64)
    for sid, x in signals.items():
        out[:, COLUMN[sid]] = x
    return out


def _cycle(sr, targets, make, hold_s, fade_s=SEGMENT_FADE_S):
    """One segment of `hold_s` per entry of `targets` (an entry is a tuple of speaker ids).

    make(entry, n) -> {speaker_id: mono array of n samples}.  With a single entry the
    signal is held without fades (the loop is already circular).
    """
    n = int(round(hold_s * sr))
    fade = int(round(fade_s * sr))
    segs = []
    for entry in targets:
        sig = make(entry, n)
        if len(targets) > 1:
            sig = {s: fade_edges(x.copy(), fade) for s, x in sig.items()}
        segs.append(_seg(n, sig))
    return np.concatenate(segs, axis=0)


def build_loop(test_id: str, sample_rate: float, *, targets: Optional[Sequence] = None,
               noise_lo_hz: Optional[float] = None, noise_hi_hz: Optional[float] = None,
               circle_period_s: Optional[float] = None,
               azimuths_deg: Optional[Dict[str, float]] = None,
               hold_s: Optional[float] = None) -> np.ndarray:
    """Build the unit-level loop (samples, 4), logical column order FL FR RL RR.

    targets: speaker ids; the meaning depends on the test (see the module docstring and
    the defaults below).  Unit level means pink noise and sines have RMS 1 over the loop
    (sine 1 kHz / 60 Hz, noise, beeps while sounding), clicks have peak CLICK_PEAK_UNIT.
    """
    if test_id not in TEST_INFO:
        raise ValueError(f"unknown test {test_id!r}; use one of {TEST_IDS}")
    sr = float(sample_rate)
    lo = PARAM_BY_KEY["spk_test_noise_lo_hz"].validate(
        PARAM_BY_KEY["spk_test_noise_lo_hz"].default if noise_lo_hz is None else noise_lo_hz)
    hi = PARAM_BY_KEY["spk_test_noise_hi_hz"].validate(
        PARAM_BY_KEY["spk_test_noise_hi_hz"].default if noise_hi_hz is None else noise_hi_hz)
    if hi <= lo:
        raise ValueError("noise high edge must be above the low edge")
    seed = {s: 11 + i for i, s in enumerate(SPEAKER_IDS)}       # independent noise per speaker
    noise = lambda n, sid: pink_noise(n, sr, lo, hi, seed[sid])  # noqa: E731

    if test_id == "T1":                                          # identify
        order = _check_targets(targets, BEEP_ORDER)
        b = beep(sr)
        gap = np.zeros(int(round(BEEP_GAP_S * sr)))
        pause = np.zeros(int(round(IDENTIFY_PAUSE_S * sr)))
        parts = []
        for sid in order:
            col = np.concatenate([np.concatenate([b, gap]) for _ in range(BEEP_COUNT[sid])] + [pause])
            parts.append(_seg(len(col), {sid: col}))
        return np.concatenate(parts, axis=0)

    if test_id == "T2":                                          # solo hold
        sid = _one(targets, ("FL",), "T2")
        n = int(round(NOISE_LOOP_S * sr))
        return _seg(n, {sid: noise(n, sid)})

    if test_id == "T3":                                          # pairs
        if targets is None:
            pairs = PAIRS
        else:
            pair = _check_targets(targets, ())
            if len(pair) != 2 or pair[0] == pair[1]:
                raise ValueError("T3 targets must be two different speakers")
            pairs = (pair,)
        def make_pair(entry, n):
            x = noise(n, entry[0])          # the same samples on both: a centred image
            return {entry[0]: x, entry[1]: x}
        return _cycle(sr, pairs, make_pair, hold_s or HOLD_S["T3"])

    if test_id == "T4":                                          # level match
        order = _check_targets(targets, SPEAKER_IDS)
        return _cycle(sr, [(s,) for s in order], lambda e, n: {e[0]: noise(n, e[0])},
                      hold_s or HOLD_S["T4"])

    if test_id == "T5":                                          # delay check
        every = _check_targets(targets, SPEAKER_IDS)
        n = int(round(CLICK_PERIOD_S * sr))
        c = click(sr)
        x = np.zeros(n)
        x[:len(c)] = c
        return _seg(n, {s: x for s in every})

    if test_id == "T6":                                          # polarity
        pair = _check_targets(targets, ("FL", "FR"))
        if len(pair) != 2 or pair[0] == pair[1]:
            raise ValueError("T6 targets must be two different speakers")
        n = int(round((hold_s or HOLD_S["T6"]) * sr))
        x = noise(n, pair[0])
        fade = int(round(SEGMENT_FADE_S * sr))
        halves = []
        for sign in (1.0, -1.0):             # in phase, then the second speaker inverted
            half = _seg(n, {pair[0]: x, pair[1]: sign * x})
            for c in range(4):
                fade_edges(half[:, c], fade)
            halves.append(half)
        return np.concatenate(halves, axis=0)

    if test_id == "T7":                                          # circle
        period = PARAM_BY_KEY["spk_test_circle_period_s"].validate(
            PARAM_BY_KEY["spk_test_circle_period_s"].default if circle_period_s is None else circle_period_s)
        if azimuths_deg is None:
            azimuths_deg = desk_quad.speaker_azimuths_deg(desk_quad.DeskQuadGeometry())
        n = int(round(period * sr))
        az = 360.0 * np.arange(n) / float(n)
        return circle_gains(az, azimuths_deg) * pink_noise(n, sr, lo, hi, seed["FL"])[:, None]

    if test_id == "T8":                                          # bass fold
        sid = _one(targets, ("RL",), "T8")
        n = int(round(sr))                                       # 1 s: 60 whole cycles
        return _seg(n, {sid: sine_loop(n, sr, BASS_FREQ_HZ)})

    if test_id == "T9":                                          # clip check
        order = _check_targets(targets, SPEAKER_IDS)
        return _cycle(sr, [(s,) for s in order],
                      lambda e, n: {e[0]: sine_loop(n, sr, CLIP_FREQ_HZ)}, hold_s or HOLD_S["T9"])

    # T10: independent noise on all four (or the chosen ones)
    every = _check_targets(targets, SPEAKER_IDS)
    n = int(round(NOISE_LOOP_S * sr))
    return _seg(n, {s: noise(n, s) for s in every})


# --------------------------------------------------------------------------- #
# The player used by the audio callback
# --------------------------------------------------------------------------- #
class MultiChannelTestSignal:
    """Plays one test loop on the output columns; replaces the looper mix while active.

    Usage from the engine: `process(outdata, frames)` once per audio block.  The UI
    thread may call `set_level_dbfs`, `set_column_map` and `stop` at any time; each is
    a single attribute assignment the callback reads once per block (no lock).
    """
    __test__ = False        # not a unittest case

    def __init__(self, test_id: str, sample_rate: float = 48000, level_dbfs: Optional[float] = None,
                 column_map: Sequence[int] = (0, 1, 2, 3), **options):
        if test_id not in TEST_INFO:
            raise ValueError(f"unknown test {test_id!r}; use one of {TEST_IDS}")
        self.test_id = test_id
        self.sr = float(sample_rate)
        self.kind, self.title, self.hint = TEST_INFO[test_id]
        self._loop = np.ascontiguousarray(build_loop(test_id, self.sr, **options), dtype=np.float32)
        self._peak_unit = float(np.max(np.abs(self._loop)))
        self.active_speakers = tuple(SPEAKER_IDS[i] for i in range(4) if np.any(self._loop[:, i]))
        self._active = tuple(COLUMN[s] for s in self.active_speakers)
        self._pos = 0
        self._gain = 0.0                       # current gain; starts silent and slews up
        self._slew = 1.0 / (SLEW_S * self.sr)  # gain change per sample
        self._stopping = False
        self.finished = False
        self._frames = 0
        self._ramp = self._gvec = None
        self.column_map = self._checked_map(column_map)
        spec = PARAM_BY_KEY["spk_test_level_dbfs"]
        self.level_dbfs = spec.default
        self._target_gain = 0.0
        self.set_level_dbfs(spec.default if level_dbfs is None else level_dbfs)

    # ---- UI-thread controls ---------------------------------------------- #
    @staticmethod
    def _checked_map(column_map) -> Tuple[int, int, int, int]:
        m = tuple(int(c) for c in column_map)
        if len(m) != 4 or any(c < 0 for c in m) or len(set(m)) != 4:
            raise ValueError("column_map must be four different non-negative columns")
        return m

    def set_level_dbfs(self, level_dbfs: float) -> float:
        """Set the RMS level (registry range); returns the effective level after the peak cap."""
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
        """Logical speaker i (FL, FR, RL, RR) goes to output column column_map[i]."""
        self.column_map = self._checked_map(column_map)

    def set_orientation(self, orientation: str) -> None:
        """Convenience: apply desk_quad.casio_column_map for the Casio orientation."""
        self.set_column_map(casio_column_map(orientation))

    def stop(self) -> None:
        """Fade out (about 20 ms); `finished` turns True once it is silent."""
        self._stopping = True

    @property
    def loop_seconds(self) -> float:
        return self._loop.shape[0] / self.sr

    # ---- audio thread ----------------------------------------------------- #
    def _ensure(self, frames: int) -> None:
        if frames != self._frames:
            self._ramp = (np.arange(1, frames + 1, dtype=np.float32) / float(frames))
            self._gvec = np.zeros(frames, dtype=np.float32)
            self._frames = frames

    def process(self, outdata: np.ndarray, frames: int) -> float:
        """Fill `outdata` (frames x channels).  Returns an upper bound of the block peak."""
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
        cmap = self.column_map                 # one read: a swap applies from the next block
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
