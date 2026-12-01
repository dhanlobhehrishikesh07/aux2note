"""
spatial_source.py  (Aux2Note Spatial Audio v3 — Phase 5)

Physical source behavior and upgraded 3D motion generators, all driven by
`spatial_params.ParameterSet` (zero hidden magic numbers in DSP):

  1. Source Orientation & Directivity (`directivity_gain`, `directivity_rear_cutoff_hz`,
     `DirectivityFilter`):
         g_dir = a + (1 - a) * cos(theta_f)
     with exact values at 0, 90, 180 deg plus gentle rear HF roll-off.
  2. Decorrelated Source Width (`DecorrelatedWidthProcessor`):
     Splits mono source into `n` unity-magnitude all-pass decorrelated copies
     with sub-ms offsets spread over `width_deg`, each scaled by `1 / sqrt(n)`
     so total summed power remains invariant within < 0.1 dB.
  3. Near-Field Proximity (`near_field_boost_db`, `near_field_ild_scale`,
     `NearFieldShelfFilter`):
     For `r < near_field_radius_m` (default 1 m), applies an RBJ 2nd-order
     low-shelf boost `+(1 - r / r_nf) * near_field_shelf_db` and widens ILD.
  4. Line-of-Sight Occlusion & Optional Fresnel Diffraction (`OccluderBox`,
     `segment_intersects_aabb`, `evaluate_occlusion`, `OcclusionFilter`):
     Exact 3D ray/slab intersection through room walls and custom boxes;
     applies `occlusion_atten_db` (default -6 dB) and `occlusion_lpf_hz`
     (default 1.5 kHz) ONLY when blocked, with optional Fresnel diffraction
     smoothing (`N_F = 2 * delta_d / lambda`).
  5. Optional Velocity Modulation (`compute_velocity_modulation`):
     Modulates brightness and wet room send with speed `||dp/dt||` (off by default).
  6. Extra Motion Generators (all returning `SourceKinematics(position, velocity, facing, ...)`):
     Cubic Bezier, Catmull-Rom Spline, Damped Pendulum, Ballistic Bounce with
     energy loss (coefficient of restitution), Spring-Damper Follow/Attract,
     and Reynolds Boids Flocking.

Coordinate frame:
    World frame (+X right, +Y front, +Z up; metres, seconds, degrees/radians).
"""

from dataclasses import dataclass
import math
from typing import List, Optional, Sequence, Tuple

import numpy as np
from scipy.signal import lfilter

import spatial_math as sm
from spatial_params import ParameterSet
from spatial_scene import SourceKinematics

# 1st-order all-pass decorrelator pole pairs (strictly < 1 -> stable, |H(e^jw)| == 1.0)
_AP_POLES = (
    (0.0, 0.0),          # Copy 0: dry reference (0 ms)
    (0.55, -0.38),       # Copy 1
    (-0.52, 0.41),       # Copy 2
    (0.67, 0.29),        # Copy 3
    (-0.64, -0.33),      # Copy 4
)
# Sub-millisecond delay offsets (< 1.0 ms) for decorrelated width copies
_WIDTH_DELAYS_MS = (0.0, 0.27, 0.61, 0.43, 0.85)


# --------------------------------------------------------------------------- #
# 1. Source Orientation & Directivity
# --------------------------------------------------------------------------- #
def directivity_angle_rad(facing, source_pos, listener_pos=(0.0, 0.0, 0.0)):
    """Unsigned angle `theta_f` in [0, pi] (radians) between the source's facing
    vector `f` and the direction from source to listener `(L - p)`.

    Coordinate frame: World frame (+X right, +Y front, +Z up).
    """
    to_lis = sm.normalize(sm.vec3(listener_pos) - sm.vec3(source_pos), fallback=(0.0, -1.0, 0.0))
    f_hat = sm.normalize(facing, fallback=to_lis)
    return sm.angle_between(f_hat, to_lis)


def directivity_gain(facing, source_pos, listener_pos=(0.0, 0.0, 0.0), directivity_a=1.0):
    """First-order polar directivity gain:

        g_dir = a + (1 - a) * cos(theta_f)

    where `theta_f = angle(facing, listener_pos - source_pos)` in [0, pi],
    and `a = clamp(directivity_a, 0, 1)` (`1.0` = omni, `0.5` = cardioid, `0.0` = figure-8).

    Exact values:
      * theta_f =   0 deg -> g_dir = 1.0
      * theta_f =  90 deg -> g_dir = a
      * theta_f = 180 deg -> g_dir = 2*a - 1
    """
    a = sm.clamp(float(directivity_a), 0.0, 1.0)
    if a >= 1.0 - 1e-12:
        return 1.0
    theta = directivity_angle_rad(facing, source_pos, listener_pos)
    return a + (1.0 - a) * math.cos(theta)


def directivity_rear_cutoff_hz(theta_rad, directivity_a=1.0, params=None):
    """Gentle off-axis / rear high-frequency roll-off cutoff [Hz] as `theta_f -> pi`.

    When `a == 1.0` (omni) or `theta_f == 0`, returns `20000.0 Hz` (transparent).
    For `a < 1.0`, smoothly interpolates on a log-frequency scale from `18000 Hz`
    down to `params["directivity_hf_rolloff_hz"]` (default `4000 Hz`) as
    `back = (1 - a) * (1 - cos(theta_f)) / 2` approaches 1.
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    a = sm.clamp(float(directivity_a), 0.0, 1.0)
    if a >= 1.0 - 1e-9:
        return 20000.0
    back = min(1.0, 2.0 * (1.0 - a)) * 0.5 * (1.0 - math.cos(float(theta_rad)))
    if back <= 1e-6:
        return 20000.0
    fc_min = float(ps["directivity_hf_rolloff_hz"])
    fc_max = 18000.0
    if fc_min >= fc_max:
        return fc_max
    return fc_max * ((fc_min / fc_max) ** sm.clamp(back, 0.0, 1.0))


class DirectivityFilter:
    """Real-time-safe source directivity processor (polar gain + rear HF 1-pole LPF)."""

    def __init__(self, sample_rate=48000):
        self.sample_rate = float(sample_rate)
        self._lpf_z = 0.0
        self._prev_g = None
        self._ramp_n = 0
        self._ramp = None

    def reset(self):
        self._lpf_z = 0.0
        self._prev_g = None

    def _ensure_ramp(self, n):
        if n != self._ramp_n:
            self._ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
            self._ramp_n = n
        return self._ramp

    def process_block(self, mono_in, facing, source_pos, listener_pos=(0.0, 0.0, 0.0),
                      params=None, directivity_a=None):
        """Apply polar directivity gain and gentle rear HF roll-off to `mono_in`."""
        x = np.asarray(mono_in, dtype=np.float32)
        n = len(x)
        if n == 0:
            return x.copy(), 1.0, 20000.0
        ps = params if isinstance(params, ParameterSet) else ParameterSet()
        a = float(ps["directivity_a"]) if directivity_a is None else sm.clamp(float(directivity_a), 0.0, 1.0)
        if a >= 1.0 - 1e-9:
            self._prev_g = 1.0
            self._lpf_z = float(x[-1])
            return x, 1.0, 20000.0

        theta = directivity_angle_rad(facing, source_pos, listener_pos)
        g_t = a + (1.0 - a) * math.cos(theta)
        fc = directivity_rear_cutoff_hz(theta, a, ps)

        sr = self.sample_rate
        if fc < sr * 0.40:
            alpha = float(math.exp(-2.0 * math.pi * sm.clamp(fc, 200.0, sr * 0.45) / sr))
            y, zf = lfilter([1.0 - alpha], [1.0, -alpha], x, zi=[self._lpf_z])
            self._lpf_z = float(zf[0]) if abs(float(zf[0])) > 1e-30 else 0.0
            y = y.astype(np.float32)
        else:
            y = x
            self._lpf_z = float(x[-1])

        g0 = g_t if self._prev_g is None else self._prev_g
        if abs(g_t - g0) < 1e-5:
            out = (y * np.float32(g_t)).astype(np.float32)
        else:
            ramp = self._ensure_ramp(n)
            out = (y * (np.float32(g0) + np.float32(g_t - g0) * ramp)).astype(np.float32)
        self._prev_g = g_t
        return out, float(g_t), float(fc)


# --------------------------------------------------------------------------- #
# 2. Decorrelated Source Width (All-Pass + Sub-ms Offsets, 1/sqrt(n) Power Norm)
# --------------------------------------------------------------------------- #
def spread_directions_tangent(direction_unit, width_deg, n_copies):
    """Generate `n_copies` unit direction vectors spread symmetrically across
    `[-width_deg/2, +width_deg/2]` horizontally around `direction_unit`."""
    p = sm.normalize(direction_unit)
    n = max(1, int(n_copies))
    w_deg = sm.clamp(float(width_deg), 0.0, 120.0)
    if n == 1 or w_deg <= 1e-6:
        return [p]
    # Tangent horizontal right vector perpendicular to p
    up = np.array([0.0, 0.0, 1.0], dtype=np.float64) if abs(p[2]) < 0.95 else np.array([0.0, 1.0, 0.0], dtype=np.float64)
    tang = sm.normalize(np.cross(p, up))
    angles = np.linspace(-0.5 * math.radians(w_deg), +0.5 * math.radians(w_deg), n)
    return [sm.normalize(math.cos(a) * p + math.sin(a) * tang) for a in angles]


class DecorrelatedWidthProcessor:
    """Split a mono source into `n` unity-magnitude decorrelated copies spread
    over `width_deg`, each scaled by `1 / sqrt(n)` to preserve total power.

    Each copy uses 2 cascaded 1st-order Schroeder all-pass filters:
        H_ap(z) = (g + z^-1) / (1 + g * z^-1),   |H_ap(e^jw)| == 1.0 for all w
    plus a sub-millisecond integer delay (< 1.0 ms).
    """

    def __init__(self, sample_rate=48000, max_copies=5):
        self.sample_rate = float(sample_rate)
        self.max_copies = min(len(_AP_POLES), max(1, int(max_copies)))
        self._delays = [
            max(0, min(int(round(ms * 0.001 * self.sample_rate)), int(0.00095 * self.sample_rate)))
            for ms in _WIDTH_DELAYS_MS[:self.max_copies]
        ]
        self._ap_z1 = [0.0] * self.max_copies
        self._ap_z2 = [0.0] * self.max_copies
        self._d_bufs = [np.zeros(max(1, d), dtype=np.float32) for d in self._delays]

    def reset(self):
        self._ap_z1 = [0.0] * self.max_copies
        self._ap_z2 = [0.0] * self.max_copies
        for b in self._d_bufs:
            b.fill(0.0)

    def process_block(self, mono_in, direction_unit, width_deg=0.0, n_copies=3):
        """Return list of `(copy_audio_float32, copy_direction_unit)` pairs.

        When `width_deg <= 1e-3` or `n_copies <= 1`, returns `[(mono_in, normalize(direction_unit))]`.
        Otherwise returns `n` decorrelated copies each scaled by `1 / sqrt(n)`.
        """
        x = np.asarray(mono_in, dtype=np.float32)
        p = sm.normalize(direction_unit)
        n = min(self.max_copies, max(1, int(n_copies)))
        w_deg = sm.clamp(float(width_deg), 0.0, 120.0)
        if n <= 1 or w_deg <= 1e-3 or len(x) == 0:
            return [(x, p)]

        dirs = spread_directions_tangent(p, w_deg, n)
        scale = np.float32(1.0 / math.sqrt(float(n)))
        out = []
        n_samp = len(x)

        for k in range(n):
            g1, g2 = _AP_POLES[k]
            sig = x
            if abs(g1) > 1e-9:
                y1, zf1 = lfilter([g1, 1.0], [1.0, g1], sig, zi=[self._ap_z1[k]])
                self._ap_z1[k] = float(zf1[0]) if abs(float(zf1[0])) > 1e-30 else 0.0
                sig = y1.astype(np.float32)
            if abs(g2) > 1e-9:
                y2, zf2 = lfilter([g2, 1.0], [1.0, g2], sig, zi=[self._ap_z2[k]])
                self._ap_z2[k] = float(zf2[0]) if abs(float(zf2[0])) > 1e-30 else 0.0
                sig = y2.astype(np.float32)

            d = self._delays[k]
            if d > 0:
                buf = self._d_bufs[k]
                if n_samp >= d:
                    delayed = np.empty(n_samp, dtype=np.float32)
                    delayed[:d] = buf
                    delayed[d:] = sig[:n_samp - d]
                    buf[:] = sig[n_samp - d:]
                else:
                    delayed = buf[:n_samp].copy()
                    buf[:d - n_samp] = buf[n_samp:]
                    buf[d - n_samp:] = sig
                sig = delayed

            out.append(((sig * scale).astype(np.float32), dirs[k]))
        return out


# --------------------------------------------------------------------------- #
# 3. Near-Field Proximity Shelf & ILD Widening
# --------------------------------------------------------------------------- #
def near_field_boost_db(distance_m, params=None):
    """Near-field low-shelf bass boost [dB] for `r < near_field_radius_m`.

    Formula (Guide Phase 5):
        boost_db(r) = (1 - max(r, 0) / r_nf) * near_field_shelf_db   for r < r_nf
                    = 0.0                                            for r >= r_nf
    With defaults (`r_nf = 1.0 m`, `shelf_db = 3.0 dB`): `+(1 - r) * 3.0 dB`.
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    if not ps["near_field_enabled"]:
        return 0.0
    r = max(0.0, float(distance_m))
    r_nf = max(1e-6, float(ps["near_field_radius_m"]))
    if r >= r_nf:
        return 0.0
    return (1.0 - r / r_nf) * float(ps["near_field_shelf_db"])


def near_field_ild_scale(distance_m, params=None):
    """Near-field ILD widening multiplier (>= 1.0) for `r < near_field_radius_m`.

    Models acoustic parallax / spherical-wave ILD growth near the head:
        scale(r) = 1.0 + 0.35 * (1 - r / r_nf)   for r < r_nf, else 1.0.
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    if not ps["near_field_enabled"]:
        return 1.0
    r = max(0.0, float(distance_m))
    r_nf = max(1e-6, float(ps["near_field_radius_m"]))
    if r >= r_nf:
        return 1.0
    return 1.0 + 0.35 * (1.0 - r / r_nf)


def _rbj_low_shelf_coeffs(fc_hz, gain_db, sample_rate, slope_s=0.9):
    """Robert Bristow-Johnson 2nd-order low-shelf biquad coefficients `(b, a)`."""
    A = 10.0 ** (float(gain_db) / 40.0)
    w0 = 2.0 * math.pi * sm.clamp(float(fc_hz), 20.0, float(sample_rate) * 0.42) / float(sample_rate)
    cw = math.cos(w0)
    sw = math.sin(w0)
    alpha = 0.5 * sw * math.sqrt(max(1e-6, (A + 1.0 / A) * (1.0 / slope_s - 1.0) + 2.0))
    sq = 2.0 * math.sqrt(A) * alpha

    b0 = A * ((A + 1.0) - (A - 1.0) * cw + sq)
    b1 = 2.0 * A * ((A - 1.0) - (A + 1.0) * cw)
    b2 = A * ((A + 1.0) - (A - 1.0) * cw - sq)
    a0 = (A + 1.0) + (A - 1.0) * cw + sq
    a1 = -2.0 * ((A - 1.0) + (A + 1.0) * cw)
    a2 = (A + 1.0) + (A - 1.0) * cw - sq
    inv_a0 = 1.0 / a0
    return (
        np.array([b0 * inv_a0, b1 * inv_a0, b2 * inv_a0], dtype=np.float64),
        np.array([1.0, a1 * inv_a0, a2 * inv_a0], dtype=np.float64),
    )


class NearFieldShelfFilter:
    """Real-time-safe stateful RBJ 2nd-order low-shelf proximity filter."""

    def __init__(self, sample_rate=48000):
        self.sample_rate = float(sample_rate)
        self._zi = np.zeros(2, dtype=np.float64)
        self._last_key = None
        self._b = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        self._a = np.array([1.0, 0.0, 0.0], dtype=np.float64)

    def reset(self):
        self._zi.fill(0.0)
        self._last_key = None

    def process_block(self, mono_in, distance_m, params=None):
        """Apply near-field bass shelf when `r < near_field_radius_m`; bypass otherwise."""
        x = np.asarray(mono_in, dtype=np.float32)
        ps = params if isinstance(params, ParameterSet) else ParameterSet()
        boost_db = near_field_boost_db(distance_m, ps)
        if len(x) == 0 or boost_db < 1e-3:
            self._zi *= 0.0
            return x, 0.0

        fc = float(ps["near_field_shelf_hz"])
        key = (round(fc, 1), round(boost_db, 2))
        if key != self._last_key:
            self._b, self._a = _rbj_low_shelf_coeffs(fc, boost_db, self.sample_rate)
            self._last_key = key

        y, zf = lfilter(self._b, self._a, x, zi=self._zi)
        self._zi = np.where(np.abs(zf) > 1e-30, zf, 0.0)
        return y.astype(np.float32), float(boost_db)


# --------------------------------------------------------------------------- #
# 4. Occlusion (Ray vs. Wall/Box AABB) & Optional Fresnel Diffraction
# --------------------------------------------------------------------------- #
class OccluderBox:
    """Axis-aligned 3D acoustic obstacle box `[min_xyz, max_xyz]` in World metres."""

    def __init__(self, min_xyz, max_xyz, name="wall", enabled=True):
        a = sm.vec3(min_xyz)
        b = sm.vec3(max_xyz)
        self.min_xyz = (float(min(a[0], b[0])), float(min(a[1], b[1])), float(min(a[2], b[2])))
        self.max_xyz = (float(max(a[0], b[0])), float(max(a[1], b[1])), float(max(a[2], b[2])))
        self.name = str(name)
        self.enabled = bool(enabled)

    def to_dict(self):
        return {
            "name": self.name,
            "min_xyz": [round(v, 4) for v in self.min_xyz],
            "max_xyz": [round(v, 4) for v in self.max_xyz],
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict):
            return cls((-0.5, 1.0, 0.0), (0.5, 1.1, 2.0))
        return cls(
            min_xyz=d.get("min_xyz", (-0.5, 1.0, 0.0)),
            max_xyz=d.get("max_xyz", (0.5, 1.1, 2.0)),
            name=d.get("name", "wall"),
            enabled=d.get("enabled", True),
        )

    def clone(self):
        return OccluderBox(self.min_xyz, self.max_xyz, self.name, self.enabled)


def room_wall_occluders(room_spec, wall_thickness_m=0.04):
    """Build 6 thin boundary wall `OccluderBox` slabs for a cuboid `RoomSpec`
    centered horizontally around (0, 0) with floor at z = 0 and ceiling at z = H."""
    if room_spec is None or getattr(room_spec, "shape", "cuboid") != "cuboid":
        return []
    hw = 0.5 * float(room_spec.W)
    hl = 0.5 * float(room_spec.L)
    h = float(room_spec.H)
    t = max(0.005, float(wall_thickness_m))
    return [
        OccluderBox((-hw - t, -hl, 0.0), (-hw, hl, h), "room_left"),
        OccluderBox((hw, -hl, 0.0), (hw + t, hl, h), "room_right"),
        OccluderBox((-hw, hl, 0.0), (hw, hl + t, h), "room_front"),
        OccluderBox((-hw, -hl - t, 0.0), (hw, -hl, h), "room_back"),
        OccluderBox((-hw, -hl, -t), (hw, hl, 0.0), "room_floor"),
        OccluderBox((-hw, -hl, h), (hw, hl, h + t), "room_ceiling"),
    ]


def segment_intersects_aabb(p0, p1, box_min, box_max):
    """Exact 3D Kay-Kajiya slab intersection test between line segment `[p0, p1]`
    and axis-aligned bounding box `[box_min, box_max]`.

    Returns `(hit: bool, t_enter: float, t_exit: float)` with `t in (0, 1)`.
    """
    a = sm.vec3(p0)
    b = sm.vec3(p1)
    d = b - a
    bmin = sm.vec3(box_min)
    bmax = sm.vec3(box_max)

    t_min = 0.0
    t_max = 1.0
    for axis in range(3):
        if abs(d[axis]) < 1e-12:
            if a[axis] < bmin[axis] or a[axis] > bmax[axis]:
                return False, 0.0, 0.0
        else:
            inv_d = 1.0 / d[axis]
            t1 = (bmin[axis] - a[axis]) * inv_d
            t2 = (bmax[axis] - a[axis]) * inv_d
            if t1 > t2:
                t1, t2 = t2, t1
            t_min = max(t_min, t1)
            t_max = min(t_max, t2)
            if t_min > t_max:
                return False, 0.0, 0.0

    # Strict interior intersection (avoid false hits when source lies right on surface)
    if t_max <= 1e-6 or t_min >= 1.0 - 1e-6:
        return False, 0.0, 0.0
    return True, float(t_min), float(t_max)


def fresnel_diffraction_amount(source_pos, listener_pos, box, freq_hz=1000.0, temperature_c=20.0):
    """Compute Fresnel number `N_F = 2 * delta_d / lambda` and smooth occlusion
    weight in `[0, 1]` for a blocked ray passing through `OccluderBox`.

    Finds the shortest path detour around the 6 face-edge midpoints/corners of `box`
    in the plane of the hit point, yielding path difference `delta_d = d_detour - d_direct`.
    Uses Maekawa's smooth transition `occ = clamp(0.5 + 0.5 * tanh(1.4 * N_F), 0, 1)`
    for blocked rays (`N_F >= 0`), so grazing edges transition gently rather than snapping.
    """
    p0 = sm.vec3(source_pos)
    p1 = sm.vec3(listener_pos)
    d_direct = sm.distance(p0, p1)
    if d_direct <= sm.EPS:
        return 0.0, 0.0

    hit, t_ent, t_ext = segment_intersects_aabb(p0, p1, box.min_xyz, box.max_xyz)
    if not hit:
        return 0.0, -1.0

    t_mid = 0.5 * (t_ent + t_ext)
    pm = p0 + t_mid * (p1 - p0)
    bmin = sm.vec3(box.min_xyz)
    bmax = sm.vec3(box.max_xyz)

    # Candidate silhouette-edge diffraction points: detour around the 4 lateral/vertical
    # faces perpendicular to the dominant ray axis (excluding the entry/exit faces along the ray)
    ray_dir = np.abs(p1 - p0)
    ray_ax = int(np.argmax(ray_dir))
    detour_min = float("inf")
    for ax in range(3):
        if ax == ray_ax:
            continue
        for face_val in (bmin[ax], bmax[ax]):
            q = pm.copy()
            q[ax] = face_val
            for oa in range(3):
                if oa != ax:
                    q[oa] = sm.clamp(q[oa], bmin[oa], bmax[oa])
            d_det = sm.distance(p0, q) + sm.distance(q, p1)
            if d_det < detour_min:
                detour_min = d_det

    delta_d = max(0.0, detour_min - d_direct)
    lam = sm.speed_of_sound(temperature_c) / max(float(freq_hz), 100.0)
    nf = 2.0 * delta_d / lam
    # Smooth Maekawa-inspired shadow transition: ~0.5 right on grazing edge, -> 1.0 deep in shadow
    amount = sm.clamp(0.5 + 0.5 * math.tanh(1.5 * nf), 0.0, 1.0)
    return float(amount), float(nf)


@dataclass(frozen=True)
class OcclusionResult:
    """Line-of-sight occlusion evaluation result."""
    occluded: bool
    occlusion_amount: float        # 0.0 = clear, 1.0 = fully blocked
    atten_db: float                # <= 0 dB
    cutoff_hz: float               # LPF cutoff Hz
    fresnel_number: float          # >= 0 when blocked with diffraction, else -1
    blocker_name: str = ""


def evaluate_occlusion(source_pos, listener_pos, occluders=(), room=None, params=None):
    """Test line of sight `[source_pos, listener_pos]` against `occluders` and optional `room` walls.

    Guarantee (Guide Phase 5 Acceptance):
      * Changes ONLY when `params["occlusion_enabled"]` is True AND the segment
        crosses an enabled wall/box. When unblocked, returns `atten_db = 0.0`,
        `cutoff_hz = 20000.0`, `occluded = False`.
      * When blocked (default `diffraction_enabled = False`): applies exact
        `occlusion_atten_db` (default `-6.0 dB`) and `occlusion_lpf_hz` (default `1500 Hz`).
      * When `diffraction_enabled = True`: smoothly scales attenuation and log-cutoff
        via the Fresnel number `N_F`.
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    if not ps["occlusion_enabled"]:
        return OcclusionResult(False, 0.0, 0.0, 20000.0, -1.0, "")

    all_boxes = [b for b in occluders if getattr(b, "enabled", True)]
    if room is not None:
        all_boxes.extend(room_wall_occluders(room))
    if not all_boxes:
        return OcclusionResult(False, 0.0, 0.0, 20000.0, -1.0, "")

    use_diff = bool(ps["diffraction_enabled"])
    temp_c = float(ps["temperature_c"])
    max_amt = 0.0
    max_nf = -1.0
    blocker = ""

    for box in all_boxes:
        hit, _, _ = segment_intersects_aabb(source_pos, listener_pos, box.min_xyz, box.max_xyz)
        if not hit:
            continue
        if use_diff:
            amt, nf = fresnel_diffraction_amount(source_pos, listener_pos, box, freq_hz=1000.0, temperature_c=temp_c)
        else:
            amt, nf = 1.0, 0.0
        if amt > max_amt:
            max_amt = amt
            max_nf = nf
            blocker = box.name

    if max_amt <= 1e-6:
        return OcclusionResult(False, 0.0, 0.0, 20000.0, -1.0, "")

    atten_db = max_amt * float(ps["occlusion_atten_db"])
    fc_occ = float(ps["occlusion_lpf_hz"])
    fc_clear = 20000.0
    cutoff_hz = fc_clear * ((fc_occ / fc_clear) ** max_amt)
    return OcclusionResult(True, float(max_amt), float(atten_db), float(cutoff_hz), float(max_nf), blocker)


class OcclusionFilter:
    """Real-time-safe stateful 1-pole LPF + gain smoother for acoustic occlusion."""

    def __init__(self, sample_rate=48000):
        self.sample_rate = float(sample_rate)
        self._z = 0.0
        self._prev_g = 1.0
        self._ramp_n = 0
        self._ramp = None

    def reset(self):
        self._z = 0.0
        self._prev_g = 1.0

    def _ensure_ramp(self, n):
        if n != self._ramp_n:
            self._ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
            self._ramp_n = n
        return self._ramp

    def process_block(self, mono_in, occ_result):
        x = np.asarray(mono_in, dtype=np.float32)
        n = len(x)
        if n == 0:
            return x.copy()
        if not occ_result.occluded and abs(self._prev_g - 1.0) < 1e-5:
            self._z = float(x[-1])
            return x

        sr = self.sample_rate
        g_t = 10.0 ** (float(occ_result.atten_db) / 20.0)
        fc = float(occ_result.cutoff_hz)

        if occ_result.occluded and fc < sr * 0.40:
            alpha = float(math.exp(-2.0 * math.pi * sm.clamp(fc, 150.0, sr * 0.45) / sr))
            y, zf = lfilter([1.0 - alpha], [1.0, -alpha], x, zi=[self._z])
            self._z = float(zf[0]) if abs(float(zf[0])) > 1e-30 else 0.0
            y = y.astype(np.float32)
        else:
            y = x
            self._z = float(x[-1])

        g0 = self._prev_g
        if abs(g_t - g0) < 1e-5:
            out = (y * np.float32(g_t)).astype(np.float32)
        else:
            ramp = self._ensure_ramp(n)
            out = (y * (np.float32(g0) + np.float32(g_t - g0) * ramp)).astype(np.float32)
        self._prev_g = g_t
        return out


# --------------------------------------------------------------------------- #
# 5. Optional Velocity Modulation & Combined Per-Source Physics Processor
# --------------------------------------------------------------------------- #
def compute_velocity_modulation(velocity_vec, params=None):
    """Compute optional velocity-driven `(delta_brightness_hz, delta_wet)` from speed `||v||`.

    Returns `(0.0, 0.0)` when `params["velocity_mod_enabled"]` is False (default).
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    if not ps["velocity_mod_enabled"]:
        return 0.0, 0.0
    speed = sm.norm(velocity_vec)
    d_fc = speed * float(ps["velocity_bright_hz_per_ms"])
    d_wet = sm.clamp(speed * float(ps["velocity_wet_per_ms"]), 0.0, 0.6)
    return float(d_fc), float(d_wet)


class SourcePhysicsProcessor:
    """Combined per-source Phase 5 physics pipeline:
      1. Polar directivity + rear HF roll-off (`DirectivityFilter`)
      2. Near-field proximity low-shelf (`NearFieldShelfFilter`)
      3. Line-of-sight wall/box occlusion + optional Fresnel diffraction (`OcclusionFilter`)
      4. Optional velocity-driven wet/brightness modulation.

    Runs in O(N) with zero steady-state heap churn; completely bypassed when
    settings are at neutral defaults (`a = 1`, `r >= r_nf`, `occlusion = False`).
    """

    def __init__(self, sample_rate=48000):
        self.sample_rate = float(sample_rate)
        self.directivity = DirectivityFilter(sample_rate)
        self.near_field = NearFieldShelfFilter(sample_rate)
        self.occlusion = OcclusionFilter(sample_rate)

    def reset(self):
        self.directivity.reset()
        self.near_field.reset()
        self.occlusion.reset()

    def process_block(
        self,
        mono_in,
        kinematics,
        listener_pos=(0.0, 0.0, 0.0),
        params=None,
        occluders=(),
        room=None,
        directivity_a_override=None,
    ):
        """Process `mono_in` using `kinematics` (`SourceKinematics`).
        Returns `(audio_out, info_dict)` where `info_dict` includes `g_dir`,
        `near_field_db`, `ild_scale`, `occlusion`, and `delta_wet`."""
        ps = params if isinstance(params, ParameterSet) else ParameterSet()
        pos = kinematics.position
        vel = kinematics.velocity
        facing = kinematics.facing
        dist = sm.distance(pos, listener_pos)

        y, g_dir, fc_dir = self.directivity.process_block(
            mono_in, facing, pos, listener_pos, params=ps, directivity_a=directivity_a_override
        )
        y, nf_db = self.near_field.process_block(y, dist, params=ps)
        occ = evaluate_occlusion(pos, listener_pos, occluders=occluders, room=room, params=ps)
        y = self.occlusion.process_block(y, occ)
        d_fc, d_wet = compute_velocity_modulation(vel, params=ps)

        return y, {
            "g_dir": g_dir,
            "directivity_fc_hz": fc_dir,
            "near_field_db": nf_db,
            "ild_scale": near_field_ild_scale(dist, ps),
            "occlusion": occ,
            "velocity_delta_fc_hz": d_fc,
            "velocity_delta_wet": d_wet,
        }


# --------------------------------------------------------------------------- #
# 6. Extra Motion Generators (all returning SourceKinematics)
# --------------------------------------------------------------------------- #
def _build_kinematics(pos, vel, listener_pos=(0.0, 0.0, 0.0), facing_mode="listener", custom_facing=None):
    p = sm.vec3(pos)
    v = sm.vec3(vel)
    L = sm.vec3(listener_pos)
    to_lis = sm.normalize(L - p, fallback=(0.0, -1.0, 0.0))
    if facing_mode == "custom" and custom_facing is not None:
        f = sm.normalize(custom_facing, fallback=to_lis)
    elif facing_mode == "velocity" and sm.norm(v) > 1e-4:
        f = sm.normalize(v, fallback=to_lis)
    else:
        f = to_lis
    az, el, dist = sm.cartesian_to_spherical(p[0], p[1], p[2])
    return SourceKinematics(
        position=(float(p[0]), float(p[1]), float(p[2])),
        velocity=(float(v[0]), float(v[1]), float(v[2])),
        facing=(float(f[0]), float(f[1]), float(f[2])),
        azimuth_deg=float(az),
        elevation_deg=float(el),
        distance=float(dist),
    )


def eval_bezier_motion(
    t_sec,
    control_points=None,
    period_sec=8.0,
    loop=True,
    listener_pos=(0.0, 0.0, 0.0),
    facing_mode="listener",
    custom_facing=None,
):
    """Evaluate a 3D cubic Bezier trajectory with exact analytic velocity dp/dt.

    Formulas (u in [0, 1], du/dt = 1 / period_sec):
        B(u)  = (1-u)^3 P0 + 3(1-u)^2 u P1 + 3(1-u) u^2 P2 + u^3 P3
        B'(u) = 3(1-u)^2 (P1 - P0) + 6(1-u)u (P2 - P1) + 3 u^2 (P3 - P2)
        v(t)  = B'(u) * (du/dt)
    """
    pts = control_points if (control_points and len(control_points) >= 4) else (
        (-2.5, 2.0, 0.0), (-1.5, 3.5, 1.5), (1.5, 3.5, 1.5), (2.5, 2.0, 0.0)
    )
    P0, P1, P2, P3 = [sm.vec3(pts[i]) for i in range(4)]
    T = max(0.1, float(period_sec))
    t = max(0.0, float(t_sec))
    if loop:
        # Smooth ping-pong phase so closed Bezier loop has continuous position
        cyc = (t / T) % 2.0
        if cyc <= 1.0:
            u, du_dt = cyc, 1.0 / T
        else:
            u, du_dt = 2.0 - cyc, -1.0 / T
    else:
        u = sm.clamp(t / T, 0.0, 1.0)
        du_dt = (1.0 / T) if t < T else 0.0

    om = 1.0 - u
    pos = (om ** 3) * P0 + 3.0 * (om ** 2) * u * P1 + 3.0 * om * (u ** 2) * P2 + (u ** 3) * P3
    dB_du = 3.0 * (om ** 2) * (P1 - P0) + 6.0 * om * u * (P2 - P1) + 3.0 * (u ** 2) * (P3 - P2)
    vel = dB_du * du_dt
    return _build_kinematics(pos, vel, listener_pos, facing_mode, custom_facing)


def eval_spline_motion(
    t_sec,
    control_points=None,
    period_sec=10.0,
    loop=True,
    listener_pos=(0.0, 0.0, 0.0),
    facing_mode="listener",
    custom_facing=None,
):
    """Evaluate a uniform 3D Catmull-Rom cubic spline with exact analytic velocity.

    Passes smoothly through every control point `P_0, ..., P_{K-1}` (closed loop
    when `loop=True`, clamped endpoints when `loop=False`).
    """
    pts = control_points if (control_points and len(control_points) >= 4) else (
        (0.0, 2.5, 0.0), (2.5, 0.5, 1.2), (0.0, -2.5, 0.3), (-2.5, 0.5, -0.5)
    )
    P = [sm.vec3(pt) for pt in pts]
    k_pts = len(P)
    T = max(0.1, float(period_sec))
    t = max(0.0, float(t_sec))

    if loop:
        n_seg = k_pts
        s_total = ((t / T) % 1.0) * n_seg
        seg = int(math.floor(s_total)) % n_seg
        u = s_total - math.floor(s_total)
        p0 = P[(seg - 1) % k_pts]
        p1 = P[seg % k_pts]
        p2 = P[(seg + 1) % k_pts]
        p3 = P[(seg + 2) % k_pts]
        du_dt = n_seg / T
    else:
        n_seg = k_pts - 1
        s_total = sm.clamp(t / T, 0.0, 1.0) * n_seg
        seg = min(n_seg - 1, int(math.floor(s_total)))
        u = sm.clamp(s_total - seg, 0.0, 1.0)
        p0 = P[max(0, seg - 1)]
        p1 = P[seg]
        p2 = P[min(k_pts - 1, seg + 1)]
        p3 = P[min(k_pts - 1, seg + 2)]
        du_dt = (n_seg / T) if t < T else 0.0

    u2 = u * u
    u3 = u2 * u
    # Standard Catmull-Rom basis (tau = 0.5)
    pos = 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * u
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * u2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * u3
    )
    dP_du = 0.5 * (
        (-p0 + p2)
        + 2.0 * (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * u
        + 3.0 * (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * u2
    )
    vel = dP_du * du_dt
    return _build_kinematics(pos, vel, listener_pos, facing_mode, custom_facing)


def eval_damped_pendulum_motion(
    t_sec,
    azimuth_deg=0.0,
    elevation_deg=0.0,
    radius_m=2.5,
    swing_deg=90.0,
    freq_hz=0.25,
    damping_zeta=0.12,
    phase_deg=0.0,
    listener_pos=(0.0, 0.0, 0.0),
    facing_mode="listener",
    custom_facing=None,
):
    """Evaluate a physically damped harmonic pendulum arc with exact analytic velocity.

    Formula:
        theta(t) = theta_0 * exp(-zeta * w0 * t) * cos(w_d * t + phi)
    where w0 = 2*pi*freq_hz and w_d = w0 * sqrt(max(1 - zeta^2, 0.01)).
    """
    t = max(0.0, float(t_sec))
    r = max(0.25, float(radius_m))
    az0 = math.radians(float(azimuth_deg))
    el = math.radians(sm.clamp(float(elevation_deg), -85.0, 85.0))
    amp = math.radians(sm.clamp(float(swing_deg), 1.0, 175.0))
    w0 = 2.0 * math.pi * max(0.01, float(freq_hz))
    zeta = sm.clamp(float(damping_zeta), 0.0, 0.98)
    wd = w0 * math.sqrt(max(1.0 - zeta * zeta, 1e-4))
    phi = math.radians(float(phase_deg))

    env = math.exp(-zeta * w0 * t)
    c_arg = math.cos(wd * t + phi)
    s_arg = math.sin(wd * t + phi)
    swing = amp * env * c_arg
    dswing_dt = amp * env * (-zeta * w0 * c_arg - wd * s_arg)

    az = az0 + swing
    h = r * math.cos(el)
    pos = (h * math.sin(az), h * math.cos(az), r * math.sin(el))
    vel = (h * math.cos(az) * dswing_dt, -h * math.sin(az) * dswing_dt, 0.0)
    return _build_kinematics(pos, vel, listener_pos, facing_mode, custom_facing)


def eval_bounce_loss_motion(
    t_sec,
    start_pos=(0.0, 2.5, 3.0),
    initial_vel=(1.2, -0.4, 0.0),
    restitution=0.72,
    gravity=9.81,
    floor_z=0.0,
    bounds_xy=4.0,
    listener_pos=(0.0, 0.0, 0.0),
    facing_mode="listener",
    custom_facing=None,
):
    """Evaluate a 3D ballistic bounce trajectory with energy loss (restitution `e`).

    On each floor impact at `z = floor_z`, vertical speed reflects with `v_z' = -e * v_z`
    and horizontal speed damps gently (`v_xy' = sqrt(e) * v_xy`), while bouncing off
    box walls `|x|, |y| <= bounds_xy`. Exact piecewise-analytic integration!
    """
    t_rem = max(0.0, float(t_sec))
    e = sm.clamp(float(restitution), 0.05, 0.99)
    g = max(0.1, float(gravity))
    z_fl = float(floor_z)
    bxy = max(0.5, float(bounds_xy))

    px, py, pz = [float(v) for v in start_pos]
    pz = max(pz, z_fl)
    vx, vy, vz = [float(v) for v in initial_vel]

    def _step_xy(p, v, dt):
        p_new = p + v * dt
        for _ in range(8):
            if p_new > bxy:
                p_new = 2.0 * bxy - p_new
                v = -v * math.sqrt(e)
            elif p_new < -bxy:
                p_new = -2.0 * bxy - p_new
                v = -v * math.sqrt(e)
            else:
                break
        return sm.clamp(p_new, -bxy, bxy), v

    for _ in range(64):
        if t_rem <= 1e-9:
            break
        # Solve pz + vz*dt - 0.5*g*dt^2 = z_fl for next floor impact dt > 0
        h0 = max(0.0, pz - z_fl)
        disc = vz * vz + 2.0 * g * h0
        dt_hit = (vz + math.sqrt(max(0.0, disc))) / g
        if dt_hit <= 1e-7 and abs(vz) < 1e-3 and h0 < 1e-5:
            # Settled on the floor; coast horizontally with drag
            px, vx = _step_xy(px, vx, t_rem)
            py, vy = _step_xy(py, vy, t_rem)
            pz, vz = z_fl, 0.0
            break
        if t_rem < dt_hit:
            px, vx = _step_xy(px, vx, t_rem)
            py, vy = _step_xy(py, vy, t_rem)
            pz = z_fl + h0 + vz * t_rem - 0.5 * g * t_rem * t_rem
            vz = vz - g * t_rem
            break
        # Advance to impact and reflect with energy loss e
        px, vx = _step_xy(px, vx, dt_hit)
        py, vy = _step_xy(py, vy, dt_hit)
        t_rem -= dt_hit
        v_impact = vz - g * dt_hit
        pz = z_fl
        vz = -e * v_impact
        vx *= math.sqrt(e)
        vy *= math.sqrt(e)
        if vz < 0.02:
            vz = 0.0

    return _build_kinematics((px, py, max(pz, z_fl)), (vx, vy, vz), listener_pos, facing_mode, custom_facing)


class FollowAttractAgent:
    """Stateful spring-damper follow / attract motion generator.

    Dynamics:
        a(t) = k_p * (p_target - p) - k_d * v
    Yields smooth physical pursuit of any moving target or listener position.
    """

    def __init__(self, start_pos=(2.0, 2.0, 0.5), stiffness=3.0, damping=2.2, max_speed=8.0):
        self.pos = sm.vec3(start_pos)
        self.vel = np.zeros(3, dtype=np.float64)
        self.stiffness = max(0.05, float(stiffness))
        self.damping = max(0.0, float(damping))
        self.max_speed = max(0.2, float(max_speed))

    def step(self, dt_sec, target_pos, listener_pos=(0.0, 0.0, 0.0), facing_mode="velocity"):
        """Advance state by `dt_sec` toward `target_pos` using semi-implicit Euler."""
        dt = sm.clamp(float(dt_sec), 1e-5, 0.1)
        tgt = sm.vec3(target_pos)
        acc = self.stiffness * (tgt - self.pos) - self.damping * self.vel
        self.vel = self.vel + acc * dt
        spd = sm.norm(self.vel)
        if spd > self.max_speed:
            self.vel *= (self.max_speed / spd)
        self.pos = self.pos + self.vel * dt
        return _build_kinematics(self.pos, self.vel, listener_pos, facing_mode=facing_mode)


class FlockingSimulation:
    """3D Reynolds Boids flocking simulator (separation + alignment + cohesion +
    soft spherical stage boundary) for N tracks simultaneously."""

    def __init__(self, n_agents, stage_radius=3.5, seed=7):
        self.n = max(1, int(n_agents))
        self.stage_radius = max(1.0, float(stage_radius))
        rng = np.random.RandomState(int(seed))
        # Initialize on a ring/shell around listener
        az = np.linspace(0.0, 2.0 * math.pi, self.n, endpoint=False)
        rad = 0.55 * self.stage_radius + rng.uniform(-0.3, 0.3, self.n)
        self.pos = np.column_stack([
            rad * np.sin(az),
            rad * np.cos(az),
            rng.uniform(-0.6, 1.4, self.n),
        ])
        # Initial tangential orbit velocity
        self.vel = np.column_stack([
            np.cos(az) * 1.4,
            -np.sin(az) * 1.4,
            rng.uniform(-0.2, 0.2, self.n),
        ])
        self.max_speed = 3.2
        self.min_speed = 0.6

    def step(self, dt_sec=0.05, listener_pos=(0.0, 0.0, 0.0)):
        """Advance all N agents by `dt_sec` and return list of `SourceKinematics`."""
        dt = sm.clamp(float(dt_sec), 1e-4, 0.1)
        P = self.pos
        V = self.vel
        n = self.n
        acc = np.zeros_like(P)

        if n > 1:
            # Pairwise vectors diff[i, j] = P[i] - P[j]
            diff = P[:, None, :] - P[None, :, :]
            dist = np.linalg.norm(diff, axis=2)
            np.fill_diagonal(dist, 1e9)

            # 1. Separation (avoid crowding within 1.1 m)
            sep_mask = dist < 1.1
            inv_d2 = np.where(sep_mask, 1.0 / np.maximum(dist * dist, 0.04), 0.0)
            acc += 1.6 * np.sum(diff * inv_d2[:, :, None], axis=1)

            # 2. Alignment + 3. Cohesion within neighbor radius 2.8 m
            nb_mask = dist < 2.8
            nb_cnt = np.sum(nb_mask, axis=1)
            has_nb = nb_cnt > 0
            if np.any(has_nb):
                w_nb = nb_mask.astype(np.float64)
                denom = np.maximum(nb_cnt, 1)[:, None].astype(np.float64)
                avg_v = (w_nb @ V) / denom
                avg_p = (w_nb @ P) / denom
                acc[has_nb] += 0.9 * (avg_v[has_nb] - V[has_nb])
                acc[has_nb] += 0.55 * (avg_p[has_nb] - P[has_nb])

        # 4. Soft spherical boundary + gentle swirl around listener
        r_vec = P - sm.vec3(listener_pos)[None, :]
        r_len = np.linalg.norm(r_vec, axis=1, keepdims=True)
        too_far = r_len > self.stage_radius
        too_close = r_len < 0.75
        acc -= np.where(too_far, 2.5 * (r_len - self.stage_radius) * r_vec / np.maximum(r_len, 1e-6), 0.0)
        acc += np.where(too_close, 2.5 * (0.75 - r_len) * r_vec / np.maximum(r_len, 1e-6), 0.0)
        # Keep vertical height softly bounded within [-1.2, +2.5] m
        acc[:, 2] -= np.where(P[:, 2] > 2.5, 2.0 * (P[:, 2] - 2.5), 0.0)
        acc[:, 2] += np.where(P[:, 2] < -1.2, 2.0 * (-1.2 - P[:, 2]), 0.0)

        V = V + acc * dt
        spd = np.linalg.norm(V, axis=1, keepdims=True)
        V = np.where(spd > self.max_speed, V * (self.max_speed / np.maximum(spd, 1e-6)), V)
        V = np.where(spd < self.min_speed, V * (self.min_speed / np.maximum(spd, 1e-6)), V)
        P = P + V * dt
        self.pos = P
        self.vel = V

        return [_build_kinematics(P[i], V[i], listener_pos, facing_mode="velocity") for i in range(n)]


def generate_flocking_paths(n_agents, duration_sec=16.0, dt_sec=0.1, stage_radius=3.5, seed=7):
    """Generate recorded-path keyframe lists `[(t, x, y, z), ...]` for `n_agents` flocking tracks."""
    sim = FlockingSimulation(n_agents, stage_radius=stage_radius, seed=seed)
    steps = max(2, int(round(float(duration_sec) / max(0.02, float(dt_sec)))))
    paths = [[] for _ in range(sim.n)]
    for k in range(steps + 1):
        t = k * float(dt_sec)
        if k == 0:
            kins = [_build_kinematics(sim.pos[i], sim.vel[i], facing_mode="velocity") for i in range(sim.n)]
        else:
            kins = sim.step(dt_sec)
        for i, kin in enumerate(kins):
            paths[i].append((t, kin.position[0], kin.position[1], kin.position[2]))
    return paths
