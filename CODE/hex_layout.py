"""6-speaker hexagon (5.1 jacks, six full-range speakers). No filters: only gain and whole-sample delay."""
import numpy as np

NAMES = ("FL", "FR", "SL", "SR", "RL", "RR")        # Windows 5.1 columns 0..5 (C = SL, LFE = SR)
AZIMUTH = {"FL": -30, "FR": 30, "SL": -90, "SR": 90, "RL": -150, "RR": 150}   # + = right
RING = ("FL", "FR", "SR", "RR", "RL", "SL")         # clockwise, starting at -30 deg
C_MS = 343.0


def pan_gains(az_deg):
    """Constant-power pairwise VBAP between the two neighbouring speakers (60 deg apart)."""
    pos = ((az_deg + 30.0) % 360.0) / 60.0
    i = int(pos) % 6
    frac = pos - int(pos)
    a, b = np.sin(np.radians(60 * (1 - frac))), np.sin(np.radians(60 * frac))
    norm = np.hypot(a, b)
    g = np.zeros(6)
    g[NAMES.index(RING[i])] = a / norm
    g[NAMES.index(RING[(i + 1) % 6])] = b / norm
    return g


def balance(distance_m, trim_db, sample_rate):
    """Delay (samples) and linear gain per speaker so all arrive together and equally loud.
    delay = (r_max - r) / c ; level = 20 log10(r / r_max) + trim ; loudest is set to 0 dB."""
    r = np.array([distance_m[n] for n in NAMES], dtype=float)
    if np.any(r <= 0):
        raise ValueError("distances must be above 0")
    delay = np.rint((r.max() - r) / C_MS * sample_rate).astype(int)
    db = 20 * np.log10(r / r.max()) + np.array([trim_db[n] for n in NAMES], dtype=float)
    return delay, 10 ** ((db - db.max()) / 20)


def apply_balance(x, delay, gain):
    """x: (N, 6) logical signal -> delayed, scaled copy (longer by the largest delay)."""
    out = np.zeros((len(x) + int(delay.max()), 6), dtype=np.float32)
    for k in range(6):
        out[delay[k]:delay[k] + len(x), k] = x[:, k] * gain[k]
    return out
