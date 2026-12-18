"""Independent slow reference for the desk quad bed (Phase D1a).

Written from the maths in docs/SPATIAL_MATH.md and docs/DESK_QUAD_PLAN.md section 7.
It imports NOTHING from the project: only numpy and scipy.signal (butter, sosfilt).
A bug copied into both `spatial_export.render_quad_bed` and this file cannot happen
by sharing code, because there is none shared.

Signal path (per speaker i in order FL FR RL RR):

    gains   g_i(block) = pan_i(u_src) * (r_ref / max(r, r_min)) ** exp      (law below)
    smooth  g_i[n]     = g_prev + (g_new - g_prev) * n / (N - 1)            per block
    mix     m_i[n]     = sum over tracks s_k[n] * g_ik[n]
    delay   d_i[n]     = sum_j w_j * m_i[n - b - j]   (Lagrange-3, whole signal, np.convolve)
    trim    t_i[n]     = polarity_i * 10 ** (gain_db_i / 20) * d_i[n]
    fold    for every small speaker s: hp = LR4_HP(t_s), lp = LR4_LP(t_s)
            feed_s = hp ; every non-small speaker f gets += 10 ** (fold_db / 20) * sum_s lp
    master  y = master_gain * feed

Everything outside the per-block gain ramps is done on the whole signal at once
(float64, no block state), so it also proves that block processing does not change
the result.

Positions are an INPUT (the listener sits at the origin with no rotation, so a world
position is already in the listener frame). Panning is the closed-form legacy law
(or an injected `gain_fn`, used to isolate the stages after the panner).
"""

import numpy as np
from scipy.signal import butter, sosfilt


# --------------------------------------------------------------------------- #
# Panning law (legacy, closed form) and distance law
# --------------------------------------------------------------------------- #
def legacy_pan(u_src, speaker_dirs, enabled, spread01=0.0, sharpness=4.5):
    """w_i = ((u . s_i + 1) / 2) ** p, then w / ||w||_2.
    p = max(1, sharpness * (1 - 0.72 * spread01)); disabled speakers get 0."""
    sp = min(1.0, max(0.0, float(spread01)))
    p = max(1.0, sharpness * (1.0 - 0.72 * sp))
    w = np.zeros(len(speaker_dirs))
    for i, s in enumerate(speaker_dirs):
        if not enabled[i]:
            continue
        dot = float(np.dot(u_src, s))
        w[i] = max(0.0, 0.5 * (dot + 1.0)) ** p
    nrm = float(np.sqrt(np.sum(w * w)))
    if nrm > 1e-9:
        w = w / nrm
    return w


def distance_law(r, ref_distance_m, min_distance_m, exp):
    return (ref_distance_m / max(r, min_distance_m)) ** exp


# --------------------------------------------------------------------------- #
# Lagrange-3 constant delay, derived by solving for polynomial exactness
# --------------------------------------------------------------------------- #
def lagrange3_fir(delay_samples):
    """FIR h (length b + 4) so that y = conv(x, h) delays x by `delay_samples`.
    Nodes b..b+3, b = max(floor(D) - 1, 0). Weights w solve sum_k w_k * k**m = t**m
    for m = 0..3 with t = D - b (exact for every polynomial up to degree 3)."""
    d = max(0.0, float(delay_samples))
    b = max(int(np.floor(d)) - 1, 0)
    t = d - b
    k = np.arange(4, dtype=np.float64)
    vander = np.array([k ** m for m in range(4)])           # rows m, columns k
    rhs = np.array([t ** m for m in range(4)])
    w = np.linalg.solve(vander, rhs)
    h = np.zeros(b + 4)
    h[b:b + 4] = w
    return h


# --------------------------------------------------------------------------- #
# Linkwitz-Riley 4th order = two cascaded 2nd-order Butterworth sections
# --------------------------------------------------------------------------- #
def lr4_split(x, fc_hz, sample_rate):
    wn = fc_hz / (0.5 * sample_rate)
    lo = butter(2, wn, btype="low", output="sos")
    hi = butter(2, wn, btype="high", output="sos")
    lo4 = np.concatenate([lo, lo], axis=0)
    hi4 = np.concatenate([hi, hi], axis=0)
    return sosfilt(hi4, x), sosfilt(lo4, x)


def lr4_lowpass_magnitude(f_hz, fc_hz):
    """|H_LP_LR4| = 1 / (1 + (f/fc)**4); |H_HP_LR4| = x**4 / (1 + x**4)."""
    x = f_hz / fc_hz
    return 1.0 / (1.0 + x ** 4)


def lr4_highpass_magnitude(f_hz, fc_hz):
    x = f_hz / fc_hz
    return x ** 4 / (1.0 + x ** 4)


# --------------------------------------------------------------------------- #
# The render
# --------------------------------------------------------------------------- #
def reference_quad_render(
    signals,
    positions,
    speakers,
    sample_rate,
    block_size,
    spreads=None,
    sharpness=4.5,
    ref_distance_m=1.0,
    min_distance_m=0.1,
    distance_law_exp=1.0,
    xover_hz=80.0,
    fold=True,
    fold_gain_db=-3.0,
    master_gain=1.0,
    gain_fn=None,
    keep_gains_on_silent_blocks=True,
):
    """Return `(N, 4)` float64 in order FL FR RL RR.

    signals    list of 1-D arrays, all the same length N (track gain already applied)
    positions  list (per track) of lists (per block) of (x, y, z) world positions
    speakers   list of 4 dicts: x y z delay_ms gain_db polarity small enabled
    spreads    per-track source spread in 0..1 (default 0); spread01 enters the
               legacy law as is (vbap_spread_deg = 0)
    gain_fn    optional `f(position, spread01) -> 4 gains` replacing the panning and
               distance laws, to test the stages after the panner on their own
    keep_gains_on_silent_blocks
               a track whose block is exactly zero adds nothing and does not move
               its smoother (it keeps the gains of its last non-silent block)
    """
    n_total = len(signals[0])
    n_trk = len(signals)
    spreads = [0.0] * n_trk if spreads is None else list(spreads)
    dirs = []
    for sp in speakers:
        v = np.array([sp["x"], sp["y"], sp["z"]], dtype=np.float64)
        dirs.append(v / np.linalg.norm(v))
    enabled = [bool(sp.get("enabled", True)) for sp in speakers]

    mix = np.zeros((n_total, 4), dtype=np.float64)
    prev = [None] * n_trk
    n_blocks = (n_total + block_size - 1) // block_size
    for b in range(n_blocks):
        lo = b * block_size
        hi = min(lo + block_size, n_total)
        n = hi - lo
        ramp = np.linspace(0.0, 1.0, n) if n > 1 else np.zeros(1)
        for k in range(n_trk):
            seg = signals[k][lo:hi].astype(np.float64)
            if keep_gains_on_silent_blocks and not np.any(seg):
                continue
            p = np.asarray(positions[k][b], dtype=np.float64)
            if gain_fn is not None:
                g_new = np.asarray(gain_fn(p, spreads[k]), dtype=np.float64)
            else:
                r = float(np.linalg.norm(p))
                u = p / r if r > 1e-9 else np.array([0.0, 1.0, 0.0])
                g_new = legacy_pan(u, dirs, enabled, spreads[k], sharpness)
                g_new = g_new * distance_law(r, ref_distance_m, min_distance_m, distance_law_exp)
            g_old = g_new if prev[k] is None else prev[k]
            prev[k] = g_new
            for ch in range(4):
                curve = g_old[ch] + (g_new[ch] - g_old[ch]) * ramp
                mix[lo:hi, ch] += seg * curve

    feeds = np.zeros_like(mix)
    for ch, sp in enumerate(speakers):
        h = lagrange3_fir(float(sp["delay_ms"]) * sample_rate / 1000.0)
        delayed = np.convolve(mix[:, ch], h)[:n_total]
        trim = float(sp["polarity"]) * 10.0 ** (float(sp["gain_db"]) / 20.0)
        feeds[:, ch] = delayed * trim

    small = [i for i, sp in enumerate(speakers) if sp.get("small") and enabled[i]]
    targets = [i for i, sp in enumerate(speakers) if enabled[i] and not sp.get("small")]
    if fold and small and targets:
        bass = np.zeros(n_total)
        for ch in small:
            hp, lp = lr4_split(feeds[:, ch], xover_hz, sample_rate)
            feeds[:, ch] = hp
            bass += lp
        g = 10.0 ** (fold_gain_db / 20.0)
        for t in targets:
            feeds[:, t] += g * bass
    return feeds * master_gain
