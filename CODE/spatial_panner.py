"""
spatial_panner.py  (Aux2Note Spatial Audio v3 — Phase 2)

Renderer core implementing exact directional panning for arbitrary 3D and 2D
speaker layouts, Ambisonics (orders 1 to 3, AmbiX ACN/SN3D with max-rE decoding
and spherical-harmonic rotation), legacy v1 panning, distance attenuation,
click-free linear block gain smoothing, and Gerzon vector diagnostics (r_V, r_E,
angular error, and full-sphere coverage map).

Coordinate frame:
    World / Listener frame (+X right, +Y front, +Z up; metres, degrees/radians).
    All speaker directions are transformed into the listener-local frame via
    `listener.world_to_listener(speaker.position)` before triangulation or
    spherical-harmonic projection.
    All sound-affecting parameters are read from `spatial_params.ParameterSet`.
"""

from dataclasses import dataclass
import math
from typing import Tuple

import numpy as np
from scipy.spatial import ConvexHull, QhullError

import spatial_math as sm
import spatial_native as snat
from spatial_params import ParameterSet
from spatial_scene import ListenerSpec

_BARY_TOL = -1e-9
_MDAP_RING_COUNT = 8


# --------------------------------------------------------------------------- #
# Distance Gain Law (Guide Phase 2)
# --------------------------------------------------------------------------- #
def distance_gain(distance_m, params=None):
    """Inverse-distance attenuation law driven by Parameter Registry settings.

    Formula:
        g_dist(r) = (r_ref / max(r, r_min)) ** distance_law_exp

    Units: distance_m, r_ref, r_min in metres; returns dimensionless linear gain.
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    r = float(distance_m)
    r_ref = max(1e-6, float(ps["ref_distance_m"]))
    r_min = max(1e-6, float(ps["min_distance_m"]))
    exp = float(ps["distance_law_exp"])
    return (r_ref / max(r, r_min)) ** exp


def _normalize_gains(g, norm_mode="power"):
    """Normalize gain vector `g` according to `norm_mode`:
      * "power"     : g / ||g||_2                              (constant acoustic power, ||g||_2 = 1)
      * "amplitude" : g / ||g||_1                              (constant coherent amplitude, ||g||_1 = 1)
      * "energy"    : sqrt(max(g, 0)) / ||sqrt(max(g, 0))||_2  (VBIP: exact r_E direction, ||g||_2 = 1)
    """
    arr = np.asarray(g, dtype=np.float64)
    if norm_mode == "energy":
        arr = np.sqrt(np.maximum(0.0, arr))
        denom = float(np.linalg.norm(arr))
        return arr / denom if denom > sm.EPS else arr
    if norm_mode == "amplitude":
        denom = float(np.sum(np.abs(arr)))
        return arr / denom if denom > sm.EPS else arr
    denom = float(np.linalg.norm(arr))
    return arr / denom if denom > sm.EPS else arr


def _extract_panning_speakers(speakers, listener):
    """Return `(n_all, real_indices, unit_dirs)` for all enabled non-LFE speakers
    in the listener's local coordinate frame (+X right, +Y front, +Z up)."""
    n_all = len(speakers)
    real_idx = []
    dirs = []
    for i, sp in enumerate(speakers):
        if not sp.enabled or str(sp.id).strip().upper() == "LFE":
            continue
        p_loc = listener.world_to_listener(sp.position)
        n = sm.norm(p_loc)
        if n > sm.EPS:
            real_idx.append(i)
            dirs.append(p_loc / n)
    U = np.asarray(dirs, dtype=np.float64) if dirs else np.zeros((0, 3), dtype=np.float64)
    return n_all, real_idx, U


# --------------------------------------------------------------------------- #
# VBAP + Imaginary Speakers + MDAP Width (Guide Phase 2)
# --------------------------------------------------------------------------- #
class VBAPPanner:
    """Vector Base Amplitude Panning (Pulkki 1997) with:
      * 3D spherical convex-hull triangulation and precomputed `L^-1` per triplet
      * Single-BLAS vectorized batch lookup (`pan_batch`) for 100+ tracks in real time
      * Automatic imaginary nadir speaker (0, 0, -1) when no speakers lie below
        the horizontal plane (and imaginary zenith (0, 0, +1) for planar rings),
        redistributed with fixed real-neighbor weights so gains remain strictly
        C^0 continuous across every triplet edge
      * Pairwise 2x2 VBAP (`g~ = p_2d^T L_2x2^-1`) for 2-speaker stereo layouts
        with continuous rear crossfade wedge
      * MDAP (`vbap_spread_deg`) width spreading with post-normalization so
        perceived loudness stays invariant to source width.
    """

    def __init__(self, speakers, listener=None):
        self.speakers = list(speakers)
        self.listener = listener.clone() if isinstance(listener, ListenerSpec) else ListenerSpec()
        self.n_all, self.real_indices, self.unit_dirs = _extract_panning_speakers(
            self.speakers, self.listener
        )
        self.n_real = len(self.real_indices)
        self.mode = "empty"
        self.triplets = []
        self.virt_weights = {}
        self.has_imaginary_nadir = False
        self.has_imaginary_zenith = False

        self._pair_e0 = None
        self._pair_e1 = None
        self._pair_linv = None
        self._pair_az = (0.0, 0.0)

        self._trip_linvs = None
        self._trip_linvs_flat = None
        self._trip_verts = None
        self._virt_weights_2d = None
        self._build()

    def _build(self):
        m = self.n_real
        if m == 0:
            self.mode = "empty"
        elif m == 1:
            self.mode = "single"
        elif m == 2:
            self._build_pair()
        else:
            self._build_3d()

    def _build_pair(self):
        """Precompute 2x2 pairwise VBAP basis and inverse `L^-1` in `span(l0, l1)`."""
        self.mode = "pair"
        l0, l1 = self.unit_dirs[0], self.unit_dirs[1]
        e0 = l0.copy()
        e1 = l1 - float(np.dot(l1, e0)) * e0
        n1 = sm.norm(e1)
        if n1 > 1e-6:
            e1 /= n1
            L2 = np.array([
                [float(np.dot(l0, e0)), float(np.dot(l0, e1))],
                [float(np.dot(l1, e0)), float(np.dot(l1, e1))],
            ], dtype=np.float64)
            self._pair_e0 = e0
            self._pair_e1 = e1
            self._pair_linv = np.linalg.inv(L2)
        self._pair_az = (
            sm.cartesian_to_spherical(*l0)[0],
            sm.cartesian_to_spherical(*l1)[0],
        )

    def _build_3d(self):
        """Triangulate speaker unit directions on S^2 via 3D ConvexHull, adding an
        imaginary nadir (0, 0, -1) if no real speaker is below z < -0.05 and an
        imaginary zenith (0, 0, +1) if no real speaker is above z > +0.05."""
        self.mode = "3d"
        U = self.unit_dirs
        m = self.n_real
        verts = [U[i] for i in range(m)]
        virt_indices = []

        if float(np.min(U[:, 2])) > -0.05:
            self.has_imaginary_nadir = True
            virt_indices.append(len(verts))
            verts.append(np.array([0.0, 0.0, -1.0], dtype=np.float64))

        hi_idx = [i for i in range(m) if float(U[i, 2]) > 0.05]
        need_sparse_height_sym = (1 <= len(hi_idx) <= 2 and float(np.max(U[:, 2])) < 0.92)
        v_nadir_idx = virt_indices[0] if self.has_imaginary_nadir else -1
        v_zenith_idx = -1

        if float(np.max(U[:, 2])) < 0.05 or need_sparse_height_sym:
            self.has_imaginary_zenith = True
            v_zenith_idx = len(verts)
            virt_indices.append(v_zenith_idx)
            verts.append(np.array([0.0, 0.0, +1.0], dtype=np.float64))

        V = np.asarray(verts, dtype=np.float64)
        try:
            hull = ConvexHull(V)
        except QhullError:
            self.mode = "degenerate"
            return

        for v_idx in virt_indices:
            if need_sparse_height_sym and v_idx == v_zenith_idx:
                nb = hi_idx
            else:
                neighbors = set()
                for simp in hull.simplices:
                    if v_idx in simp:
                        for u in simp:
                            if int(u) < m:
                                neighbors.add(int(u))
                nb = sorted(neighbors) if neighbors else list(range(m))
            w = np.zeros(m, dtype=np.float64)
            inv_n = 1.0 / float(len(nb))
            for u in nb:
                w[u] = inv_n
            self.virt_weights[v_idx] = w

        if need_sparse_height_sym:
            groups = []
            for s_idx, eq in enumerate(hull.equations):
                nrm = eq[:3]; placed = False
                for g_nrm, g_list in groups:
                    if float(np.dot(g_nrm, nrm)) > 1.0 - 1e-5:
                        g_list.append(s_idx); placed = True; break
                if not placed:
                    groups.append((nrm, [s_idx]))
            added_center = False
            for _, s_list in groups:
                if len(s_list) < 2: continue
                vset = sorted(set(int(v) for si in s_list for v in hull.simplices[si]))
                if v_nadir_idx in vset or len([v for v in vset if v < m]) < 3: continue
                center = sm.normalize(np.mean(V[vset], axis=0))
                v_new = len(verts); verts.append(center)
                w = np.zeros(m, dtype=np.float64); inv_k = 1.0 / float(len(vset))
                for v in vset:
                    if v < m: w[v] += inv_k
                    else: w += self.virt_weights[v] * inv_k
                self.virt_weights[v_new] = w; added_center = True
            if added_center:
                V = np.asarray(verts, dtype=np.float64)
                try: hull = ConvexHull(V)
                except QhullError: self.mode = "degenerate"; return

        triplets = []
        for simp in hull.simplices:
            i0, i1, i2 = int(simp[0]), int(simp[1]), int(simp[2])
            L = np.vstack([V[i0], V[i1], V[i2]])
            if abs(float(np.linalg.det(L))) < 1e-8:
                continue
            triplets.append(((i0, i1, i2), np.linalg.inv(L)))

        self.triplets = triplets
        if triplets:
            self._trip_verts = np.array([t[0] for t in triplets], dtype=np.int32)
            self._trip_linvs = np.stack([t[1] for t in triplets], axis=0)  # (T, 3, 3)
            self._trip_linvs_flat = np.ascontiguousarray(
                self._trip_linvs.transpose(1, 0, 2).reshape(3, -1)
            )
            if self.virt_weights:
                v_keys = sorted(self.virt_weights.keys())
                self._virt_weights_2d = np.ascontiguousarray(
                    np.stack([self.virt_weights[k] for k in v_keys], axis=0), dtype=np.float64
                )
            else:
                self._virt_weights_2d = None

    def _raw_gains_single_dir(self, p_unit):
        """Compute unnormalized nonnegative real-speaker weights (length `n_real`)
        for a single unit direction `p_unit` in the listener frame."""
        m = self.n_real
        g_real = np.zeros(m, dtype=np.float64)
        if m == 0:
            return g_real
        if m == 1:
            g_real[0] = 1.0
            return g_real

        if self.mode == "pair":
            if self._pair_linv is None:
                g_real[:] = 0.5
                return g_real
            p2 = np.array([
                float(np.dot(p_unit, self._pair_e0)),
                float(np.dot(p_unit, self._pair_e1)),
            ], dtype=np.float64)
            gt = p2 @ self._pair_linv
            if gt[0] >= _BARY_TOL and gt[1] >= _BARY_TOL:
                g_real = np.maximum(0.0, gt)
                if float(np.sum(g_real)) > sm.EPS:
                    return g_real
            l0, l1 = self.unit_dirs[0], self.unit_dirs[1]
            mid = sm.normalize(l0 + l1, fallback=(0.0, 1.0, 0.0))
            side = sm.normalize(l1 - l0, fallback=(1.0, 0.0, 0.0))
            d_mid = float(np.dot(p_unit, mid))
            d_side = float(np.dot(p_unit, side))
            rear_wedge = 0.5
            if d_mid < 0.0 and abs(d_side) < rear_wedge:
                u = 0.5 * (d_side / rear_wedge + 1.0)
                g_real[0] = 1.0 - u
                g_real[1] = u
            elif d_side >= 0.0:
                g_real[1] = 1.0
            else:
                g_real[0] = 1.0
            return g_real

        if self.mode != "3d" or self._trip_linvs_flat is None:
            dots = self.unit_dirs @ p_unit
            g_real[int(np.argmax(dots))] = 1.0
            return g_real

        G_all = (p_unit @ self._trip_linvs_flat).reshape(len(self.triplets), 3)
        best_t = int(np.argmax(np.min(G_all, axis=1)))
        gt = np.maximum(0.0, G_all[best_t])
        verts = self._trip_verts[best_t]

        for k in range(3):
            gv = float(gt[k])
            if gv <= 0.0:
                continue
            v_idx = int(verts[k])
            if v_idx < m:
                g_real[v_idx] += gv
            else:
                g_real += gv * self.virt_weights[v_idx]
        return g_real

    @staticmethod
    def _mdap_subdirections(p_unit, spread_deg):
        """Generate primary + 8 ring sub-directions around `p_unit` within `spread_deg / 2`
        for Pulkki's Multiple-Direction Amplitude Panning (MDAP)."""
        alpha = math.radians(sm.clamp(float(spread_deg), 0.0, 90.0) * 0.5)
        if alpha <= 1e-6:
            return [p_unit]
        ref = np.array([0.0, 0.0, 1.0], dtype=np.float64) if abs(p_unit[2]) < 0.92 else np.array([1.0, 0.0, 0.0], dtype=np.float64)
        u1 = sm.normalize(np.cross(ref, p_unit))
        u2 = np.cross(p_unit, u1)
        ca, sa = math.cos(alpha), math.sin(alpha)
        dirs = [p_unit]
        for k in range(_MDAP_RING_COUNT):
            phi = 2.0 * math.pi * k / float(_MDAP_RING_COUNT)
            d = ca * p_unit + sa * (math.cos(phi) * u1 + math.sin(phi) * u2)
            dirs.append(sm.normalize(d))
        return dirs

    def pan(self, direction_listener, spread_deg=0.0, norm_mode="power"):
        """Compute normalized speaker gain vector (length `len(speakers)`, LFE=0)
        for listener-local direction `direction_listener`."""
        g_out = np.zeros(self.n_all, dtype=np.float64)
        if self.n_real == 0:
            return g_out
        p = sm.normalize(direction_listener)

        if float(spread_deg) > 1e-3:
            sub_dirs = self._mdap_subdirections(p, spread_deg)
            g_acc = np.zeros(self.n_real, dtype=np.float64)
            for sd in sub_dirs:
                g_sub = self._raw_gains_single_dir(sd)
                n_sub = float(np.linalg.norm(g_sub))
                if n_sub > sm.EPS:
                    g_acc += g_sub / n_sub
            g_real = _normalize_gains(g_acc, norm_mode=norm_mode)
        else:
            g_real = _normalize_gains(self._raw_gains_single_dir(p), norm_mode=norm_mode)

        for k, ch in enumerate(self.real_indices):
            g_out[ch] = g_real[k]
        return g_out

    def pan_batch(self, unit_dirs_listener, spread_deg=0.0, norm_mode="power"):
        """Vectorized batch VBAP for `(M, 3)` listener-local unit directions -> `(n_all, M)` float64.

        Uses one BLAS matrix multiply `U @ Linv_flat` across all M sources and all T
        triplets simultaneously so 100+ tracks pan well within real-time budgets.
        """
        U = np.asarray(unit_dirs_listener, dtype=np.float64).reshape(-1, 3)
        m_src = U.shape[0]
        G_out = np.zeros((self.n_all, m_src), dtype=np.float64)
        if m_src == 0 or self.n_real == 0:
            return G_out
        if float(spread_deg) > 1e-3 or self.mode != "3d" or self._trip_linvs_flat is None:
            for j in range(m_src):
                G_out[:, j] = self.pan(U[j], spread_deg=spread_deg, norm_mode=norm_mode)
            return G_out

        if snat.HAS_NATIVE and self._trip_linvs is not None:
            nm_int = 2 if norm_mode == "energy" else (1 if norm_mode == "amplitude" else 0)
            G_real = snat.vbap_pan_batch(
                U, self.n_real, self._trip_verts, self._trip_linvs, self._virt_weights_2d, nm_int
            )
            if G_real is not None:
                for k, ch in enumerate(self.real_indices):
                    G_out[ch, :] = G_real[:, k]
                return G_out

        n_trip = len(self.triplets)
        G_all = (U @ self._trip_linvs_flat).reshape(m_src, n_trip, 3)
        best_t = np.argmax(np.min(G_all, axis=2), axis=1)
        src_idx = np.arange(m_src, dtype=np.int32)
        gt = np.maximum(0.0, G_all[src_idx, best_t, :])
        verts = self._trip_verts[best_t]

        G_real = np.zeros((m_src, self.n_real), dtype=np.float64)
        m_real = self.n_real
        for k in range(3):
            vk = verts[:, k]
            gk = gt[:, k]
            real_mask = vk < m_real
            if np.any(real_mask):
                np.add.at(G_real, (src_idx[real_mask], vk[real_mask]), gk[real_mask])
            if not np.all(real_mask):
                for v_idx, w_vec in self.virt_weights.items():
                    vmask = (vk == v_idx)
                    if np.any(vmask):
                        G_real[vmask] += gk[vmask, None] * w_vec[None, :]

        if norm_mode == "energy":
            G_real = np.sqrt(np.maximum(0.0, G_real))
            norms = np.linalg.norm(G_real, axis=1, keepdims=True)
            G_real = np.where(norms > sm.EPS, G_real / np.maximum(norms, sm.EPS), G_real)
        elif norm_mode == "amplitude":
            norms = np.sum(np.abs(G_real), axis=1, keepdims=True)
            G_real = np.where(norms > sm.EPS, G_real / np.maximum(norms, sm.EPS), G_real)
        else:
            norms = np.linalg.norm(G_real, axis=1, keepdims=True)
            G_real = np.where(norms > sm.EPS, G_real / np.maximum(norms, sm.EPS), G_real)

        for k, ch in enumerate(self.real_indices):
            G_out[ch, :] = G_real[:, k]
        return G_out


# --------------------------------------------------------------------------- #
# Ambisonics Order 1..3 (AmbiX ACN / SN3D) + max-rE + Rotation (Guide Phase 2)
# --------------------------------------------------------------------------- #
def sh_channel_count(order):
    """Number of 3D spherical-harmonic channels K = (N + 1)^2 for order N in {1, 2, 3}."""
    n = int(sm.clamp(int(order), 1, 3))
    return (n + 1) * (n + 1)


def sh_encode_sn3d(order, directions):
    """Evaluate real 3D spherical harmonics Y_n^m in AmbiX ACN order with SN3D normalization.

    Coordinate mapping from World/Listener frame (+X right, +Y front, +Z up)
    to Ambisonics ACN frame (x_a = front = +Y, y_a = left = -X, z_a = up = +Z):
        ACN index k = n^2 + n + m,  n = 0..order,  m = -n..+n.
    """
    n_ord = int(sm.clamp(int(order), 1, 3))
    D = np.asarray(directions, dtype=np.float64)
    single = (D.ndim == 1)
    D = D.reshape(-1, 3)
    norms = np.linalg.norm(D, axis=1, keepdims=True)
    D = np.where(norms > sm.EPS, D / np.maximum(norms, sm.EPS), np.array([[0.0, 1.0, 0.0]]))

    x = D[:, 1]    # Front
    y = -D[:, 0]   # Left
    z = D[:, 2]    # Up
    m_pts = D.shape[0]

    cols = [np.ones(m_pts, dtype=np.float64)]
    if n_ord >= 1:
        cols.extend([y, z, x])
    if n_ord >= 2:
        s3 = math.sqrt(3.0)
        cols.extend([
            s3 * x * y,
            s3 * y * z,
            0.5 * (3.0 * z * z - 1.0),
            s3 * x * z,
            0.5 * s3 * (x * x - y * y),
        ])
    if n_ord >= 3:
        s58 = math.sqrt(5.0 / 8.0)
        s15 = math.sqrt(15.0)
        s38 = math.sqrt(3.0 / 8.0)
        cols.extend([
            s58 * y * (3.0 * x * x - y * y),
            s15 * x * y * z,
            s38 * y * (5.0 * z * z - 1.0),
            0.5 * z * (5.0 * z * z - 3.0),
            s38 * x * (5.0 * z * z - 1.0),
            0.5 * s15 * z * (x * x - y * y),
            s58 * x * (x * x - 3.0 * y * y),
        ])
    Y = np.column_stack(cols)
    return Y[0] if single else Y


def max_re_weights_3d(order):
    """Exact 3D max-rE per-channel order weights a_n = P_n(x_max) for orders 1..3,
    where x_max is the largest root of Legendre polynomial P_{N+1}(x) (Daniel 2000)."""
    n_ord = int(sm.clamp(int(order), 1, 3))
    x_max = {
        1: 1.0 / math.sqrt(3.0),
        2: math.sqrt(3.0 / 5.0),
        3: math.sqrt((15.0 + 2.0 * math.sqrt(30.0)) / 35.0),
    }[n_ord]

    def _leg_p(n, x):
        if n == 0:
            return 1.0
        if n == 1:
            return x
        if n == 2:
            return 0.5 * (3.0 * x * x - 1.0)
        return 0.5 * x * (5.0 * x * x - 3.0)

    weights = []
    for n in range(n_ord + 1):
        an = _leg_p(n, x_max)
        weights.extend([an] * (2 * n + 1))
    return np.asarray(weights, dtype=np.float64)


def _sh_rot_sample_sphere(n=64):
    i = np.arange(n, dtype=np.float64)
    g = math.pi * (3.0 - math.sqrt(5.0))
    z = 1.0 - (i / float(n - 1)) * 2.0
    r = np.sqrt(np.maximum(0.0, 1.0 - z * z))
    th = g * i
    return np.column_stack([np.cos(th) * r, np.sin(th) * r, z])


_SH_ROT_PTS = _sh_rot_sample_sphere(64)
_SH_ROT_Y = {o: sh_encode_sn3d(o, _SH_ROT_PTS) for o in (1, 2, 3)}
_SH_ROT_PINV = {o: np.linalg.pinv(_SH_ROT_Y[o]) for o in (1, 2, 3)}


def sh_rotation_matrix(order, rotation_3x3):
    """Exact block-diagonal (N+1)^2 x (N+1)^2 real spherical-harmonic rotation matrix
    `R_sh` for a 3x3 world-frame rotation `R`.

    Satisfies: sh_encode_sn3d(order, R @ p) == R_sh @ sh_encode_sn3d(order, p)
    to machine precision (< 1e-13). Scene rotation is one matrix multiply: `b' = R_sh @ b`.
    """
    n_ord = int(sm.clamp(int(order), 1, 3))
    R = np.asarray(rotation_3x3, dtype=np.float64).reshape(3, 3)
    Y_rot = sh_encode_sn3d(n_ord, _SH_ROT_PTS @ R.T)
    return (_SH_ROT_PINV[n_ord] @ Y_rot).T


class AmbisonicPanner:
    """AmbiX (ACN / SN3D) Ambisonic encoder + pseudo-inverse max-rE speaker decoder.

    Formulas (Guide Phase 2):
        Encode : b = Y(az, el) * s             (length (N+1)^2)
        Rotate : b' = R_sh @ b                 (optional scene rotation)
        Decode : g = D @ b',  D = pinv(Y_spk^T) * diag(a_max_rE)
    """

    def __init__(self, speakers, listener=None, order=1, use_max_re=True):
        self.speakers = list(speakers)
        self.listener = listener.clone() if isinstance(listener, ListenerSpec) else ListenerSpec()
        self.order = int(sm.clamp(int(order), 1, 3))
        self.use_max_re = bool(use_max_re)
        self.n_all, self.real_indices, self.unit_dirs = _extract_panning_speakers(
            self.speakers, self.listener
        )
        self.n_real = len(self.real_indices)
        self.n_sh = sh_channel_count(self.order)
        self.decoder_matrix = self._build_decoder()

    def _build_decoder(self):
        if self.n_real == 0:
            return np.zeros((0, self.n_sh), dtype=np.float64)
        Y_spk = sh_encode_sn3d(self.order, self.unit_dirs)
        D = np.linalg.pinv(Y_spk.T, rcond=1e-3)
        if self.use_max_re:
            D = D * max_re_weights_3d(self.order)[None, :]
        return D

    def encode(self, direction_listener):
        return sh_encode_sn3d(self.order, direction_listener)

    def decode(self, b_vec, norm_mode="power"):
        g_out = np.zeros(self.n_all, dtype=np.float64)
        if self.n_real == 0:
            return g_out
        g_real = self.decoder_matrix @ np.asarray(b_vec, dtype=np.float64)
        if norm_mode == "amplitude":
            denom = float(np.sum(np.abs(g_real)))
        else:
            denom = float(np.linalg.norm(g_real))
        if denom > sm.EPS:
            g_real = g_real / denom
        for k, ch in enumerate(self.real_indices):
            g_out[ch] = g_real[k]
        return g_out

    def pan(self, direction_listener, norm_mode="power", rotation_3x3=None):
        b = self.encode(direction_listener)
        if rotation_3x3 is not None:
            b = sh_rotation_matrix(self.order, rotation_3x3) @ b
        return self.decode(b, norm_mode=norm_mode)

    def pan_batch(self, unit_dirs_listener, norm_mode="power", rotation_3x3=None):
        """Vectorized batch Ambisonic encode + decode for `(M, 3)` directions -> `(n_all, M)` float64."""
        U = np.asarray(unit_dirs_listener, dtype=np.float64).reshape(-1, 3)
        m_src = U.shape[0]
        G_out = np.zeros((self.n_all, m_src), dtype=np.float64)
        if m_src == 0 or self.n_real == 0:
            return G_out
        B = sh_encode_sn3d(self.order, U)
        if rotation_3x3 is not None:
            B = B @ sh_rotation_matrix(self.order, rotation_3x3).T
        G_real = self.decoder_matrix @ B.T
        if norm_mode == "amplitude":
            norms = np.sum(np.abs(G_real), axis=0, keepdims=True)
        else:
            norms = np.linalg.norm(G_real, axis=0, keepdims=True)
        G_real = np.where(norms > sm.EPS, G_real / np.maximum(norms, sm.EPS), G_real)
        for k, ch in enumerate(self.real_indices):
            G_out[ch, :] = G_real[k, :]
        return G_out


# --------------------------------------------------------------------------- #
# Legacy v1 Speaker Panner (preserved for v1 projects: panner == "legacy")
# --------------------------------------------------------------------------- #
class LegacyPanner:
    """v1 directional vector-base power law `w_i = ((u . s_i + 1) / 2)^p`,
    energy-normalized to ||g||_2 = 1. Kept strictly for `panner == "legacy"`."""

    def __init__(self, speakers, listener=None, sharpness=4.5):
        self.speakers = list(speakers)
        self.listener = listener.clone() if isinstance(listener, ListenerSpec) else ListenerSpec()
        self.sharpness = float(sharpness)
        self.n_all, self.real_indices, self.unit_dirs = _extract_panning_speakers(
            self.speakers, self.listener
        )
        self.n_real = len(self.real_indices)

    def pan(self, direction_listener, spread_01=0.0):
        g_out = np.zeros(self.n_all, dtype=np.float64)
        if self.n_real == 0:
            return g_out
        u = sm.normalize(direction_listener)
        sp = sm.clamp(float(spread_01), 0.0, 1.0)
        p = max(1.0, self.sharpness * (1.0 - 0.72 * sp))
        dots = self.unit_dirs @ u
        w = np.maximum(0.0, 0.5 * (dots + 1.0)) ** p
        nrm = float(np.linalg.norm(w))
        if nrm > sm.EPS:
            w /= nrm
        for k, ch in enumerate(self.real_indices):
            g_out[ch] = w[k]
        return g_out


# --------------------------------------------------------------------------- #
# Unified Phase 2 Spatial Panner Engine & Block Gain Smoother
# --------------------------------------------------------------------------- #
class SpatialPannerEngine:
    """Unified multi-speaker directional renderer backed by `SpatialSceneV2`
    and `spatial_params.ParameterSet`."""

    def __init__(self, speakers, listener=None, params=None):
        self.speakers = [s.clone() for s in speakers]
        self.listener = listener.clone() if isinstance(listener, ListenerSpec) else ListenerSpec()
        self.params = params.clone() if isinstance(params, ParameterSet) else ParameterSet()
        self.vbap = VBAPPanner(self.speakers, self.listener)
        self.ambisonic = AmbisonicPanner(
            self.speakers,
            self.listener,
            order=self.params["ambisonic_order"],
            use_max_re=self.params["ambisonic_max_re"],
        )
        self.legacy = LegacyPanner(self.speakers, self.listener)

    @classmethod
    def from_scene(cls, scene):
        return cls(scene.speakers, scene.listener, scene.params)

    def pan_direction(self, direction_listener, spread_deg=None, panner_override=None, norm_override=None):
        mode = panner_override or self.params["panner"]
        norm_mode = norm_override or self.params["vbap_norm"]
        sp_deg = float(self.params["vbap_spread_deg"]) if spread_deg is None else float(spread_deg)

        if mode == "ambisonic":
            return self.ambisonic.pan(direction_listener, norm_mode=norm_mode)
        if mode == "legacy":
            return self.legacy.pan(direction_listener, spread_01=sp_deg / 90.0)
        return self.vbap.pan(direction_listener, spread_deg=sp_deg, norm_mode=norm_mode)

    def compute_gains(self, p_world, include_distance=True, spread_deg=None):
        p_loc = self.listener.world_to_listener(p_world)
        r = sm.norm(p_loc)
        g = self.pan_direction(p_loc, spread_deg=spread_deg)
        if include_distance:
            g = g * distance_gain(r, self.params)
        return g

    def compute_gain_matrix(self, positions_world, include_distance=True, spread_degs=None):
        """Compute `(N_speakers, M_sources)` float32 gain matrix `G` so rendering
        all M sources is one BLAS matrix multiply `Y = G @ X` (real-time vectorized)."""
        P = np.asarray(positions_world, dtype=np.float64).reshape(-1, 3)
        m_src = P.shape[0]
        if m_src == 0:
            return np.zeros((len(self.speakers), 0), dtype=np.float32)

        M_inv = sm.invert_transform(self.listener.transform_matrix())
        P_loc = sm.transform_points(M_inv, P)
        dists = np.linalg.norm(P_loc, axis=1)
        U_src = np.where(
            dists[:, None] > sm.EPS,
            P_loc / np.maximum(dists[:, None], sm.EPS),
            np.array([[0.0, 1.0, 0.0]]),
        )

        mode = self.params["panner"]
        norm_mode = self.params["vbap_norm"]
        default_sp = float(self.params["vbap_spread_deg"])

        if spread_degs is None and mode == "vbap":
            G64 = self.vbap.pan_batch(U_src, spread_deg=default_sp, norm_mode=norm_mode)
        elif spread_degs is None and mode == "ambisonic":
            G64 = self.ambisonic.pan_batch(U_src, norm_mode=norm_mode)
        else:
            G64 = np.zeros((len(self.speakers), m_src), dtype=np.float64)
            for j in range(m_src):
                sp_j = default_sp if spread_degs is None else float(spread_degs[j])
                G64[:, j] = self.pan_direction(U_src[j], spread_deg=sp_j)

        if include_distance:
            r_ref = max(1e-6, float(self.params["ref_distance_m"]))
            r_min = max(1e-6, float(self.params["min_distance_m"]))
            exp = float(self.params["distance_law_exp"])
            g_dist = (r_ref / np.maximum(dists, r_min)) ** exp
            G64 *= g_dist[None, :]

        return G64.astype(np.float32)


class GainVectorSmoother:
    """Real-time-safe linear gain-vector interpolator across audio blocks.

    Formula: g[n] = g_prev + (g_target - g_prev) * (n / (frames - 1))
    Eliminates zipper noise when moving across triplet edges.
    """

    def __init__(self, n_channels):
        self.n_channels = int(n_channels)
        self._prev = None
        self._ramp_n = 0
        self._ramp = None

    def reset(self):
        self._prev = None

    def _ensure_ramp(self, frames):
        if frames != self._ramp_n:
            self._ramp = np.linspace(0.0, 1.0, frames, dtype=np.float32)
            self._ramp_n = frames
        return self._ramp

    def apply_add(self, mono_block, target_gains, out_multi):
        frames = len(mono_block)
        if frames == 0:
            return
        g1 = np.asarray(target_gains, dtype=np.float32)
        if self._prev is None or len(self._prev) != len(g1):
            self._prev = g1.copy()
        g0 = self._prev
        ramp = self._ensure_ramp(frames)
        for ch in range(len(g1)):
            a = float(g0[ch])
            b = float(g1[ch])
            if abs(a) < 1e-7 and abs(b) < 1e-7:
                continue
            if abs(b - a) < 1e-6:
                out_multi[:, ch] += mono_block * b
            else:
                out_multi[:, ch] += mono_block * (a + (b - a) * ramp)
        self._prev[:] = g1


# --------------------------------------------------------------------------- #
# Gerzon Vector Diagnostics: r_V, r_E, Angular Error, Sphere Coverage Map
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class GerzonMetrics:
    """Gerzon localization vectors and norms for one source direction.

    Formulas (Guide Section 2.2):
        r_V = (sum_i g_i u_i)   / (sum_i g_i)      (low-frequency velocity vector)
        r_E = (sum_i g_i^2 u_i) / (sum_i g_i^2)    (high-frequency energy vector)
    """
    r_v: Tuple[float, float, float]
    r_e: Tuple[float, float, float]
    r_v_len: float
    r_e_len: float
    r_v_err_deg: float
    r_e_err_deg: float
    norm_l2: float
    norm_l1: float


def compute_gerzon_vectors(gains, speakers, listener, target_dir_listener):
    """Compute Gerzon velocity vector `r_V`, energy vector `r_E`, their lengths,
    and angular errors (degrees) relative to `target_dir_listener`."""
    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    p = sm.normalize(target_dir_listener)
    g = np.asarray(gains, dtype=np.float64)

    rv = np.zeros(3, dtype=np.float64)
    re = np.zeros(3, dtype=np.float64)
    sum_g = 0.0
    sum_g2 = 0.0
    for i, sp in enumerate(speakers):
        if i >= len(g):
            break
        gi = float(g[i])
        if abs(gi) < 1e-15:
            continue
        u = sm.normalize(lis.world_to_listener(sp.position))
        rv += gi * u
        re += (gi * gi) * u
        sum_g += gi
        sum_g2 += gi * gi

    if abs(sum_g) > sm.EPS:
        rv = rv / sum_g
    if sum_g2 > sm.EPS:
        re = re / sum_g2

    rv_len = sm.norm(rv)
    re_len = sm.norm(re)
    rv_err = math.degrees(sm.angle_between(rv, p)) if rv_len > 1e-9 else 180.0
    re_err = math.degrees(sm.angle_between(re, p)) if re_len > 1e-9 else 180.0

    return GerzonMetrics(
        r_v=(float(rv[0]), float(rv[1]), float(rv[2])),
        r_e=(float(re[0]), float(re[1]), float(re[2])),
        r_v_len=float(rv_len),
        r_e_len=float(re_len),
        r_v_err_deg=float(rv_err),
        r_e_err_deg=float(re_err),
        norm_l2=float(np.linalg.norm(g)),
        norm_l1=float(np.sum(np.abs(g))),
    )


@dataclass(frozen=True)
class CoverageMap:
    """Equirectangular spherical diagnostics map of `r_E` and `r_V` error over S^2."""
    az_grid_deg: np.ndarray
    el_grid_deg: np.ndarray
    r_e_err_deg: np.ndarray
    r_v_err_deg: np.ndarray
    r_e_len: np.ndarray
    mean_r_e_err_deg: float
    max_r_e_err_deg: float
    pct_under_5_deg: float


def compute_layout_coverage_map(panner_engine, n_az=36, n_el=19):
    """Evaluate `r_E` and `r_V` angular error over an equirectangular Azimuth x Elevation
    sphere grid for the given `SpatialPannerEngine` (accelerated via batch pan + C99)."""
    az_grid = np.linspace(-180.0, 180.0, int(n_az), endpoint=False)
    el_grid = np.linspace(-90.0, 90.0, int(n_el))
    ne, na = len(el_grid), len(az_grid)
    n_pts = ne * na

    # Vectorized unit direction grid (n_pts, 3)
    az_r = np.deg2rad(az_grid)[None, :]
    el_r = np.deg2rad(el_grid)[:, None]
    ce = np.cos(el_r)
    dirs = np.stack([
        np.broadcast_to(ce * np.sin(az_r), (ne, na)),
        np.broadcast_to(ce * np.cos(az_r), (ne, na)),
        np.broadcast_to(np.sin(el_r), (ne, na)),
    ], axis=2).reshape(n_pts, 3)

    mode = panner_engine.params["panner"]
    norm_mode = panner_engine.params["vbap_norm"]
    sp_deg = float(panner_engine.params["vbap_spread_deg"])

    if mode == "vbap":
        G_all = panner_engine.vbap.pan_batch(dirs, spread_deg=sp_deg, norm_mode=norm_mode)
    elif mode == "ambisonic":
        G_all = panner_engine.ambisonic.pan_batch(dirs, norm_mode=norm_mode)
    else:
        G_all = np.column_stack([panner_engine.pan_direction(dirs[i]) for i in range(n_pts)])

    # Extract real speaker gains (n_pts, n_real) and unit directions (n_real, 3)
    vb = panner_engine.vbap
    if snat.HAS_NATIVE and vb.n_real > 0:
        G_real = np.ascontiguousarray(G_all[vb.real_indices, :].T, dtype=np.float64)
        res_c = snat.gerzon_metrics_batch(G_real, dirs, vb.unit_dirs)
        re_err = res_c[0].reshape(ne, na)
        rv_err = res_c[1].reshape(ne, na)
        re_len = res_c[2].reshape(ne, na)
    else:
        re_err = np.zeros((ne, na), dtype=np.float64)
        rv_err = np.zeros((ne, na), dtype=np.float64)
        re_len = np.zeros((ne, na), dtype=np.float64)
        for i in range(n_pts):
            ie, ia = divmod(i, na)
            gm = compute_gerzon_vectors(G_all[:, i], panner_engine.speakers, panner_engine.listener, dirs[i])
            re_err[ie, ia] = gm.r_e_err_deg
            rv_err[ie, ia] = gm.r_v_err_deg
            re_len[ie, ia] = gm.r_e_len

    return CoverageMap(
        az_grid_deg=az_grid,
        el_grid_deg=el_grid,
        r_e_err_deg=re_err,
        r_v_err_deg=rv_err,
        r_e_len=re_len,
        mean_r_e_err_deg=float(np.mean(re_err)),
        max_r_e_err_deg=float(np.max(re_err)),
        pct_under_5_deg=float(100.0 * np.mean(re_err < 5.0)),
    )
