"""Quad 4.0 math: Altec VS4121 (front) + Casio CTK-2500 (rear). No GUI, no sound card."""
import math
import numpy as np
from scipy.signal import butter, sosfilt

SPEED = 343.0
NAMES = ("FL", "FR", "RL", "RR")
# front angle (deg), rear level (dB), extra rear delay (ms), rear content
PRESETS = {
    "Music - same sound all round": dict(angle=30, rear_db=-3.0, extra_ms=0.0, mode="copy"),
    "Movie - surround ambience":    dict(angle=30, rear_db=0.0, extra_ms=15.0, mode="ambience"),
    "Wide - party":                 dict(angle=45, rear_db=0.0, extra_ms=0.0, mode="copy"),
    "Front only (compare)":         dict(angle=30, rear_db=-120.0, extra_ms=0.0, mode="copy"),
}


def geometry(angle_deg, front_m, ctk_spacing_m, behind_m):
    """Where the speakers go. CTK spacing is fixed, so its angle follows from the distance."""
    a = math.radians(angle_deg)
    rear_m = math.hypot(ctk_spacing_m / 2.0, behind_m)
    far = max(front_m, rear_m)
    return dict(front_width_m=2 * front_m * math.sin(a),
                front_ahead_m=front_m * math.cos(a),
                rear_m=rear_m,
                rear_az=180.0 - math.degrees(math.atan2(ctk_spacing_m / 2.0, behind_m)),
                front_delay_ms=(far - front_m) / SPEED * 1000.0,
                rear_delay_ms=(far - rear_m) / SPEED * 1000.0)


def _delay(x, ms, sr):
    n = int(round(ms * sr / 1000.0))
    return np.concatenate([np.zeros(n), x])


def upmix(stereo, sr, preset, geo, trim_db=0.0, swap_rear=True):
    """(n,2) stereo -> (m,4) in FL, FR, RL, RR order."""
    L, R = stereo[:, 0], stereo[:, 1]
    if preset["mode"] == "ambience":          # L-R difference carries the reverb and room sound
        side = 0.5 * (L - R)
        rl, rr = 0.35 * L + side, 0.35 * R - side
        sos = butter(2, 7000, "low", fs=sr, output="sos")
        rl, rr = sosfilt(sos, rl), sosfilt(sos, rr)
    else:
        rl, rr = L, R
    db = preset["rear_db"] + trim_db
    g = 0.0 if preset["rear_db"] <= -100 else 10 ** (db / 20.0)
    rl, rr = rl * g, rr * g
    if swap_rear:                              # keys facing you: CTK left speaker is on your right
        rl, rr = rr, rl
    rd = geo["rear_delay_ms"] + preset["extra_ms"]
    ch = [_delay(L, geo["front_delay_ms"], sr), _delay(R, geo["front_delay_ms"], sr),
          _delay(rl, rd, sr), _delay(rr, rd, sr)]
    n = max(len(c) for c in ch)
    out = np.stack([np.pad(c, (0, n - len(c))) for c in ch], axis=1)
    peak = np.abs(out).max() if n else 0.0
    return (out / peak * 0.98 if peak > 0.98 else out).astype(np.float32)


def to_device(quad, channels):
    """Put the 4 channels on the device outputs. 6 or 8 channel devices keep centre/LFE silent."""
    if channels < 4:
        raise ValueError("Device has fewer than 4 outputs. Set Windows to Quadraphonic first.")
    out = np.zeros((len(quad), channels), dtype=np.float32)
    idx = (0, 1, 4, 5) if channels >= 6 else (0, 1, 2, 3)
    for src, dst in enumerate(idx):
        out[:, dst] = quad[:, src]
    return out


def test_noise(sr, seconds=1.0, level=0.15):
    """Band limited noise (300 Hz - 6 kHz): a range both speaker sets can play."""
    x = np.random.default_rng(1).standard_normal(int(sr * seconds))
    x = sosfilt(butter(4, [300, 6000], "bandpass", fs=sr, output="sos"), x)
    fade = np.minimum(1.0, np.minimum(np.arange(len(x)), np.arange(len(x))[::-1]) / (0.02 * sr))
    return x / np.abs(x).max() * level * fade


def test_signal(sr, order, swap_rear=True):
    """One burst per listed speaker (names as the LISTENER sees them)."""
    burst, gap = test_noise(sr), np.zeros(int(sr * 0.3))
    parts = []
    for name in order:
        i = NAMES.index(name)
        if swap_rear and i >= 2:
            i = 5 - i
        block = np.zeros((len(burst) + len(gap), 4), dtype=np.float32)
        block[:len(burst), i] = burst
        parts.append(block)
    return np.concatenate(parts)
