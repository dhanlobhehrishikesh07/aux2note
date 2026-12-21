"""Independent slow reference for the 6-speaker Desk Hex bed (Phase H4).

Imports NOTHING from the project: only numpy.
A bug in `spatial_export.render_hex_bed` cannot hide by shared code.

Signal path (logical order FL, FR, SL, SR, RL, RR):
    1. Pairwise 2D VBAP panner on the horizontal plane (or injected `gain_fn`)
       * distance law: (r_ref / max(r, r_min)) ** exp
    2. Per-block linear gain smoothing: g[n] = g_prev + (g_new - g_prev) * n / (N - 1)
       (a track that is silent in a block keeps its previous gains)
    3. Per-speaker whole-sample delay: d = round(delay_ms * sample_rate / 1000)
    4. Per-speaker trim: polarity * 10 ** (gain_db / 20)
    5. Master gain. NO EQ, NO crossover, NO bass fold, NO filter.
"""

import numpy as np


def vbap_2d_gains(u_src, speaker_dirs, enabled):
    """Closed-form 2D pairwise VBAP on the horizontal XY plane, L2-normalized."""
    n = len(speaker_dirs)
    ang_src = float(np.arctan2(u_src[0], u_src[1])) % (2.0 * np.pi)
    active = []
    for i, d in enumerate(speaker_dirs):
        if enabled[i]:
            ang = float(np.arctan2(d[0], d[1])) % (2.0 * np.pi)
            active.append((ang, i, np.array([d[0], d[1]], dtype=np.float64)))
    if not active:
        return np.zeros(n, dtype=np.float64)
    active.sort(key=lambda item: item[0])
    m = len(active)
    best_g = np.zeros(n, dtype=np.float64)
    u2 = np.array([u_src[0], u_src[1]], dtype=np.float64)
    u2_n = float(np.linalg.norm(u2))
    if u2_n < 1e-12:
        g = np.array([1.0 if e else 0.0 for e in enabled], dtype=np.float64)
        return g / np.linalg.norm(g)
    u2 = u2 / u2_n

    for k in range(m):
        _, i0, d0 = active[k]
        _, i1, d1 = active[(k + 1) % m]
        d0 = d0 / np.linalg.norm(d0)
        d1 = d1 / np.linalg.norm(d1)
        mat = np.column_stack([d0, d1])
        det = float(np.linalg.det(mat))
        if abs(det) < 1e-10:
            continue
        w = np.linalg.solve(mat, u2)
        if w[0] >= -1e-9 and w[1] >= -1e-9:
            w = np.maximum(w, 0.0)
            nrm = float(np.linalg.norm(w))
            if nrm > 1e-12:
                best_g[i0] = w[0] / nrm
                best_g[i1] = w[1] / nrm
                return best_g
    # Fallback to nearest speaker
    dots = [float(np.dot(u2, d / np.linalg.norm(d))) for _, _, d in active]
    best_idx = active[int(np.argmax(dots))][1]
    best_g[best_idx] = 1.0
    return best_g


def distance_law(r, ref_distance_m, min_distance_m, exp):
    return (ref_distance_m / max(r, min_distance_m)) ** exp


def whole_sample_shift(x, delay_samples):
    """Exact integer-sample causal delay: y[n] = x[n - d] for n >= d, else 0."""
    d = max(0, int(round(float(delay_samples))))
    if d == 0:
        return x.copy()
    y = np.zeros_like(x)
    if d < len(x):
        y[d:] = x[:-d]
    return y


def reference_hex_render(
    signals,
    positions,
    speakers,
    sample_rate,
    block_size,
    ref_distance_m=1.0,
    min_distance_m=0.1,
    distance_law_exp=1.0,
    master_gain=1.0,
    gain_fn=None,
    keep_gains_on_silent_blocks=True,
):
    """Return `(N, 6)` float64 in logical order FL FR SL SR RL RR."""
    n_spk = len(speakers)
    if n_spk != 6:
        raise ValueError(f"expected 6 speakers, got {n_spk}")
    n_total = len(signals[0])
    n_trk = len(signals)

    dirs = []
    for sp in speakers:
        v = np.array([sp["x"], sp["y"], sp["z"]], dtype=np.float64)
        dirs.append(v / np.linalg.norm(v))
    enabled = [bool(sp.get("enabled", True)) for sp in speakers]

    mix = np.zeros((n_total, 6), dtype=np.float64)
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
                g_new = np.asarray(gain_fn(p), dtype=np.float64)
            else:
                r = float(np.linalg.norm(p))
                u = p / r if r > 1e-9 else np.array([0.0, 1.0, 0.0])
                g_new = vbap_2d_gains(u, dirs, enabled) * distance_law(
                    r, ref_distance_m, min_distance_m, distance_law_exp
                )
            g_old = g_new if prev[k] is None else prev[k]
            prev[k] = g_new
            for ch in range(6):
                curve = g_old[ch] + (g_new[ch] - g_old[ch]) * ramp
                mix[lo:hi, ch] += seg * curve

    feeds = np.zeros_like(mix)
    for ch, sp in enumerate(speakers):
        d_samp = float(sp["delay_ms"]) * float(sample_rate) / 1000.0
        delayed = whole_sample_shift(mix[:, ch], d_samp)
        trim = float(sp["polarity"]) * (10.0 ** (float(sp["gain_db"]) / 20.0))
        feeds[:, ch] = delayed * trim

    return feeds * float(master_gain)
