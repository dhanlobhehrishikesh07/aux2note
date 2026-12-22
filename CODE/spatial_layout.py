"""
spatial_layout.py  (Aux2Note Spatial Audio v3 — Phase 1)

Speaker layout presets, real-geometry derived readouts (distance, azimuth,
elevation, time alignment delay, 1/r gain compensation), layout validity
warnings, mirror-symmetry & snapping helpers, JSON layout save/load, and
a click-arrival acoustic verification model.

Coordinate frame: World frame (+X right, +Y front, +Z up; metres, seconds).
All physical constants (speed of sound via `temperature_c`, `ref_distance_m`,
`min_distance_m`, `distance_law_exp`, `speaker_span_deg`) come from the
Parameter Registry (`spatial_params.ParameterSet`) — zero hidden magic numbers.
"""

from dataclasses import dataclass
import json
import math
from typing import List, Optional, Tuple

import numpy as np
from scipy.spatial import ConvexHull, QhullError

import spatial_math as sm
from spatial_params import ParameterSet
from spatial_scene import ListenerSpec, SpeakerSpec, SpatialSceneV2

LAYOUT_FILE_VERSION = 1

# Warning threshold constants (Guide Phase 1)
COINCIDENT_DIST_M = 0.05       # Speakers effectively on top of each other
MIN_SPEAKER_SEP_M = 0.30       # Speakers closer than 0.3 m
MAX_SPHERE_HOLE_DEG = 90.0     # Hole > 90 deg in sphere of directions
SPHERE_HOLE_TOL_DEG = 0.5      # Tolerance so exact equator rings (90.0 deg at poles) pass
HULL_TOL_M = 1e-4              # Distance tolerance for convex-hull inclusion

LAYOUT_PRESETS = (
    ("stereo", "Stereo (30° Span)"),
    ("5.1", "5.1 Surround"),
    ("7.1.4", "7.1.4 Dolby Atmos"),
    ("quad", "Quadraphonic (4.0)"),
    ("cube", "3D Cube (8-Speaker)"),
    ("custom", "Custom Layout"),
    # Desk Quad (Altec front + Casio rear); built by desk_quad.py from registry values
    ("desk_quad_rect", "Desk Quad: Rectangle"),
    ("desk_quad_wide", "Desk Quad: Wide Front"),
    ("desk_quad_close", "Desk Quad: Close Rear"),
    ("desk_quad_custom", "Desk Quad: Custom"),
    # Desk Hex (6 full-range speakers on 5.1 jacks); built by speaker_sets.py
    ("desk_hex", "Desk Hex (6.0)"),
    ("desk_hex_612", "Desk Hex 6.1.2 (Dome + USB Sub)"),
)
PRESET_KEYS = tuple(k for k, _ in LAYOUT_PRESETS)
PRESET_LABEL_MAP = dict(LAYOUT_PRESETS)

SNAP_MODES = (
    ("off", "Snap: Off"),
    ("grid_0.1", "Snap: 0.10 m Grid"),
    ("grid_0.25", "Snap: 0.25 m Grid"),
    ("grid_0.5", "Snap: 0.50 m Grid"),
    ("ring_15", "Snap: 15° / 0.25 m Ring"),
)
SNAP_LABEL_MAP = dict(SNAP_MODES)

# Precomputed Fibonacci sphere directions (600 uniform points + 6 exact cardinal poles)
def _build_sphere_grid(n=600):
    i = np.arange(n, dtype=np.float64)
    golden = math.pi * (3.0 - math.sqrt(5.0))
    z = 1.0 - (i / float(n - 1)) * 2.0
    r = np.sqrt(np.maximum(0.0, 1.0 - z * z))
    theta = golden * i
    x = np.cos(theta) * r
    y = np.sin(theta) * r
    fib = np.stack([x, y, z], axis=1)
    poles = np.array([
        [1.0, 0.0, 0.0], [-1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0], [0.0, -1.0, 0.0],
        [0.0, 0.0, 1.0], [0.0, 0.0, -1.0],
    ], dtype=np.float64)
    return np.vstack([fib, poles])


_SPHERE_GRID = _build_sphere_grid(600)


# --------------------------------------------------------------------------- #
# Presets
# --------------------------------------------------------------------------- #
def make_preset_layout(preset_name, params=None, radius_m=2.0, listener_pos=(0.0, 0.0, 0.0)):
    """Build a list of `SpeakerSpec` objects for a standard layout preset.

    Supported presets:
      * "stereo" : L, R at +/- (speaker_span_deg / 2) from Parameter Registry (default 30 deg -> +/-15 deg)
      * "5.1"    : L (-30), R (+30), C (0), Ls (-110), Rs (+110), LFE (front floor offset)
      * "7.1.4"  : 7 ear-level + 4 height (+45 deg el) + LFE
      * "quad"   : FL (-45), FR (+45), RL (-135), RR (+135)
      * "cube"   : 8 vertices (+/-s, +/-s, +/-s) with s = radius_m / sqrt(3) enclosing the listener in 3D
      * "custom" : falls back to stereo starting pair.
      * "desk_quad_rect" / "desk_quad_wide" / "desk_quad_close" / "desk_quad_custom" :
        Altec front pair + Casio rear pair from the "Desk Quad" registry group (see desk_quad.py).
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    r = max(0.5, float(radius_m))
    lx, ly, lz = float(listener_pos[0]), float(listener_pos[1]), float(listener_pos[2])

    def _spk_sph(sid, az, el, dist=r):
        dx, dy, dz = sm.spherical_to_cartesian(az, el, dist)
        s = SpeakerSpec(sid, lx + dx, ly + dy, lz + dz)
        s.aim_at((lx, ly, lz))
        return s

    name = str(preset_name).strip().lower()
    if name.startswith("desk_quad_"):
        import desk_quad as dq   # local import: desk_quad imports this module lazily
        return dq.make_desk_quad_preset(name, ps, listener_pos)

    if name == "desk_hex_612":
        import speaker_sets as spk_sets
        return spk_sets.make_desk_hex_612_preset(ps, listener_pos)

    if name == "desk_hex":
        import speaker_sets as spk_sets
        return spk_sets.make_desk_hex_preset(ps, listener_pos)

    if name == "5.1":
        spks = [
            _spk_sph("L", -30.0, 0.0),
            _spk_sph("R", +30.0, 0.0),
            _spk_sph("C", 0.0, 0.0),
            _spk_sph("Ls", -110.0, 0.0),
            _spk_sph("Rs", +110.0, 0.0),
        ]
        # Place LFE on front floor slightly right of C (> 0.55 m from C at r=2m)
        lfe = SpeakerSpec("LFE", lx + 0.25 * r, ly + 0.92 * r, lz - 0.35)
        lfe.aim_at((lx, ly, lz))
        spks.append(lfe)
        return spks

    if name == "7.1.4":
        spks = [
            _spk_sph("L", -30.0, 0.0),
            _spk_sph("R", +30.0, 0.0),
            _spk_sph("C", 0.0, 0.0),
            _spk_sph("Ls", -90.0, 0.0),
            _spk_sph("Rs", +90.0, 0.0),
            _spk_sph("Lrs", -135.0, 0.0),
            _spk_sph("Rrs", +135.0, 0.0),
            _spk_sph("Ltf", -45.0, 45.0),
            _spk_sph("Rtf", +45.0, 45.0),
            _spk_sph("Ltr", -135.0, 45.0),
            _spk_sph("Rtr", +135.0, 45.0),
        ]
        lfe = SpeakerSpec("LFE", lx + 0.25 * r, ly + 0.92 * r, lz - 0.35)
        lfe.aim_at((lx, ly, lz))
        spks.append(lfe)
        return spks

    if name == "quad":
        return [
            _spk_sph("FL", -45.0, 0.0),
            _spk_sph("FR", +45.0, 0.0),
            _spk_sph("RL", -135.0, 0.0),
            _spk_sph("RR", +135.0, 0.0),
        ]

    if name == "cube":
        s = r / math.sqrt(3.0)
        coords = (
            ("FL_lo", -s, +s, -s),
            ("FR_lo", +s, +s, -s),
            ("RL_lo", -s, -s, -s),
            ("RR_lo", +s, -s, -s),
            ("FL_hi", -s, +s, +s),
            ("FR_hi", +s, +s, +s),
            ("RL_hi", -s, -s, +s),
            ("RR_hi", +s, -s, +s),
        )
        out = []
        for sid, dx, dy, dz in coords:
            sp = SpeakerSpec(sid, lx + dx, ly + dy, lz + dz)
            sp.aim_at((lx, ly, lz))
            out.append(sp)
        return out

    # Default: "stereo" (or "custom" initial)
    half_span = 0.5 * float(ps["speaker_span_deg"])
    return [
        _spk_sph("L", -half_span, 0.0),
        _spk_sph("R", +half_span, 0.0),
    ]


# --------------------------------------------------------------------------- #
# Derived metrics & time/level alignment
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class SpeakerMetrics:
    """Derived geometric and time/level alignment values for one speaker
    relative to the current listener position and orientation.

    Formulas (Guide Phase 1):
        p_loc        = M_listener^-1 * p_speaker
        r_i          = ||p_speaker - L||_2                  [m]
        (az, el, r)  = cartesian_to_spherical(p_loc)        [deg, deg, m]
        c            = 331.3 + 0.606 * temperature_c        [m/s]
        auto_delay_i = (r_max - r_i) / c * 1000.0           [ms]
        auto_gain_i  = (max(r_i, r_min) / r_ref) ** exp     [linear]
        auto_gain_db = 20 * log10(auto_gain_i)              [dB]
    """
    speaker_id: str
    enabled: bool
    distance_m: float
    azimuth_deg: float
    elevation_deg: float
    propagation_ms: float
    auto_delay_ms: float
    auto_gain_lin: float
    auto_gain_db: float
    applied_delay_ms: float
    applied_gain_db: float
    total_arrival_ms: float


def compute_speaker_metrics(speakers, listener=None, params=None):
    """Compute live derived distance, azimuth, elevation, and default time/level
    alignment for every speaker in `speakers` relative to `listener`.

    Uses `temperature_c`, `ref_distance_m`, `min_distance_m`, and `distance_law_exp`
    from `params` (`ParameterSet`).
    """
    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    ps = params if isinstance(params, ParameterSet) else ParameterSet()

    c = sm.speed_of_sound(ps["temperature_c"])
    r_ref = max(1e-6, float(ps["ref_distance_m"]))
    r_min = max(1e-6, float(ps["min_distance_m"]))
    exp = float(ps["distance_law_exp"])

    # Compute local coordinates & distances first to determine r_max across enabled speakers
    local_info = []
    enabled_dists = []
    for sp in speakers:
        p_loc = lis.world_to_listener(sp.position)
        az, el, dist = sm.cartesian_to_spherical(p_loc[0], p_loc[1], p_loc[2])
        local_info.append((sp, az, el, dist))
        if sp.enabled:
            enabled_dists.append(dist)

    r_max = max(enabled_dists) if enabled_dists else 0.0

    results = []
    for sp, az, el, dist in local_info:
        prop_ms = (dist / c) * 1000.0
        auto_delay_ms = max(0.0, ((r_max - dist) / c) * 1000.0) if sp.enabled else 0.0
        r_eff = max(dist, r_min)
        auto_gain_lin = (r_eff / r_ref) ** exp
        auto_gain_db = 20.0 * math.log10(max(auto_gain_lin, 1e-9))
        total_arrival_ms = prop_ms + float(sp.delay_ms)
        results.append(SpeakerMetrics(
            speaker_id=sp.id,
            enabled=sp.enabled,
            distance_m=dist,
            azimuth_deg=az,
            elevation_deg=el,
            propagation_ms=prop_ms,
            auto_delay_ms=auto_delay_ms,
            auto_gain_lin=auto_gain_lin,
            auto_gain_db=auto_gain_db,
            applied_delay_ms=float(sp.delay_ms),
            applied_gain_db=float(sp.gain_db),
            total_arrival_ms=total_arrival_ms,
        ))
    return results


def apply_auto_alignment(speakers, listener=None, params=None, aim_to_listener=False):
    """Apply computed time alignment `delay_i = (r_max - r_i)/c` and level alignment
    `gain_i = (r_i / r_ref)^exp` to all enabled speakers. Returns the updated metrics."""
    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    metrics = compute_speaker_metrics(speakers, lis, params)
    for sp, m in zip(speakers, metrics):
        if sp.enabled:
            sp.delay_ms = round(m.auto_delay_ms, 4)
            sp.gain_db = round(m.auto_gain_db, 3)
            if aim_to_listener:
                sp.aim_at(lis.position)
    return compute_speaker_metrics(speakers, lis, params)


# --------------------------------------------------------------------------- #
# Click Time-Alignment Verification Model (Guide Phase 1 Acceptance)
# --------------------------------------------------------------------------- #
def simulate_aligned_click(
    speakers,
    listener=None,
    sample_rate=48000,
    params=None,
    use_auto_alignment=True,
    buffer_len=None,
):
    """Acoustic click-arrival test model verifying that time alignment makes
    every enabled speaker's arrival coincide at the listener within 1 sample.

    Physical propagation model for speaker i:
        t_arrive_i = r_i / c + delay_i                          [s]
        n_arrive_i = t_arrive_i * sample_rate                   [samples]
        amp_i      = 10^(gain_db_i / 20) * (r_ref / max(r_i, r_min))^exp * polarity_i

    Uses fractional linear impulse placement at `n_arrive_i` so sub-sample
    alignment accuracy can be inspected both in peak-sample and exact-sample terms.

    Returns dict:
        {
            "arrivals_samples": {speaker_id: exact_sample_float, ...},
            "peak_samples":     {speaker_id: int_peak_sample, ...},
            "max_spread_samples": float,
            "amplitudes_at_listener": {speaker_id: float, ...},
            "summed_signal": np.ndarray (float64),
        }
    """
    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    sr = float(sample_rate)
    c = sm.speed_of_sound(ps["temperature_c"])
    r_ref = max(1e-6, float(ps["ref_distance_m"]))
    r_min = max(1e-6, float(ps["min_distance_m"]))
    exp = float(ps["distance_law_exp"])

    metrics = compute_speaker_metrics(speakers, lis, ps)
    arrivals = {}
    peaks = {}
    amps = {}
    max_n = 16

    for sp, m in zip(speakers, metrics):
        if not sp.enabled:
            continue
        delay_ms = m.auto_delay_ms if use_auto_alignment else float(sp.delay_ms)
        gain_db = m.auto_gain_db if use_auto_alignment else float(sp.gain_db)

        t_arrive_s = (m.distance_m / c) + (delay_ms * 1e-3)
        n_exact = t_arrive_s * sr
        n_peak = int(round(n_exact))
        arrivals[sp.id] = n_exact
        peaks[sp.id] = n_peak

        g_spk = 10.0 ** (gain_db / 20.0)
        g_prop = (r_ref / max(m.distance_m, r_min)) ** exp
        amps[sp.id] = float(sp.polarity) * g_spk * g_prop
        max_n = max(max_n, n_peak + 16)

    length = max(max_n, int(buffer_len or 0))
    summed = np.zeros(length, dtype=np.float64)
    for sid, n_exact in arrivals.items():
        i0 = int(math.floor(n_exact))
        frac = n_exact - i0
        a = amps[sid]
        if 0 <= i0 < length:
            summed[i0] += a * (1.0 - frac)
        if 0 <= i0 + 1 < length:
            summed[i0 + 1] += a * frac

    if len(arrivals) >= 2:
        vals = list(arrivals.values())
        spread = max(vals) - min(vals)
    else:
        spread = 0.0

    return {
        "arrivals_samples": arrivals,
        "peak_samples": peaks,
        "max_spread_samples": float(spread),
        "amplitudes_at_listener": amps,
        "summed_signal": summed,
    }


# --------------------------------------------------------------------------- #
# Layout Validity Checks (Guide Phase 1)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class LayoutWarning:
    """One geometric layout validity warning shown live in the 3D Layout Editor."""
    code: str          # coincident_speakers | too_close | listener_too_close | sphere_hole_gt_90 | listener_outside_hull | too_few_speakers
    severity: str      # "error" | "warning" | "info"
    message: str
    speaker_ids: Tuple[str, ...] = ()


def max_sphere_hole_deg(speakers, listener=None):
    """Maximum angular distance (degrees) from any direction on the unit sphere S^2
    to the nearest enabled speaker direction (as seen from `listener`).

    Formula:
        theta_cover = max_{u in S^2} min_{i} arccos(clamp(u . s_hat_i, -1, 1))
    If `theta_cover > 90 deg`, there is an uncovered spherical hole wider than a
    hemisphere radius where 3D VBAP cannot form positive-weight speaker triplets.
    """
    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    dirs = []
    for sp in speakers:
        if not sp.enabled:
            continue
        v = sp.position - lis.position
        n = sm.norm(v)
        if n > sm.EPS:
            dirs.append(v / n)
    if not dirs:
        return 180.0
    U = np.asarray(dirs, dtype=np.float64)
    dots = np.clip(_SPHERE_GRID @ U.T, -1.0, 1.0)
    nearest_deg = np.degrees(np.arccos(np.max(dots, axis=1)))
    return float(np.max(nearest_deg))


def is_listener_inside_hull(speakers, listener=None):
    """Test whether `listener.position` lies inside (or on the boundary of) the
    convex hull of the enabled speakers.

    Handles both full 3D layouts (>= 4 non-coplanar speakers via 3D `ConvexHull`)
    and planar horizontal layouts (>= 3 non-collinear speakers via 2D XY `ConvexHull`,
    verifying the listener is within 0.5 m vertically of the speaker plane).
    Returns `(inside: bool, hull_dim: int)`.
    """
    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    pts = [sp.position for sp in speakers if sp.enabled]
    if len(pts) < 3:
        return (False, len(pts) - 1 if pts else 0)

    P = np.asarray(pts, dtype=np.float64)
    L = lis.position

    # Check dimensionality via centered SVD singular values
    centered = P - P.mean(axis=0)
    svals = np.linalg.svd(centered, compute_uv=False)

    # Full 3D hull if 3rd singular value is non-trivial
    if len(pts) >= 4 and len(svals) >= 3 and svals[2] > 1e-3:
        try:
            hull = ConvexHull(P)
            # Halfspace equations: A @ x + b <= 0 inside hull
            vals = hull.equations[:, :3] @ L + hull.equations[:, 3]
            return (bool(np.all(vals <= HULL_TOL_M)), 3)
        except QhullError:
            pass

    # Planar 2D hull in XY (e.g., quad, 5.1)
    if len(svals) >= 2 and svals[1] > 1e-3:
        try:
            hull2 = ConvexHull(P[:, :2])
            vals2 = hull2.equations[:, :2] @ L[:2] + hull2.equations[:, 2]
            in_xy = bool(np.all(vals2 <= HULL_TOL_M))
            z_lo, z_hi = float(np.min(P[:, 2])) - 0.5, float(np.max(P[:, 2])) + 0.5
            in_z = (z_lo <= L[2] <= z_hi)
            return (in_xy and in_z, 2)
        except QhullError:
            pass

    return (False, 1)


def check_layout_warnings(speakers, listener=None):
    """Run all Phase 1 geometric validity checks on `(speakers, listener)`.

    Checks:
      1. Fewer than 2 enabled speakers (`too_few_speakers`).
      2. Speakers on top of each other (< 0.05 m: `coincident_speakers`).
      3. Speakers closer than 0.30 m (`too_close`).
      4. Speaker closer than 0.30 m to listener (`listener_too_close`).
      5. Angular hole > 90 deg in the sphere of directions (`sphere_hole_gt_90`).
      6. Listener outside the speaker convex hull (`listener_outside_hull`).
    """
    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    enabled = [sp for sp in speakers if sp.enabled]
    warnings: List[LayoutWarning] = []

    if len(enabled) < 2:
        warnings.append(LayoutWarning(
            code="too_few_speakers",
            severity="error",
            message=f"Only {len(enabled)} speaker enabled — need at least 2 for spatial panning.",
            speaker_ids=tuple(sp.id for sp in enabled),
        ))
        return warnings

    # 1. Pairwise speaker distances
    for i in range(len(enabled)):
        for j in range(i + 1, len(enabled)):
            a, b = enabled[i], enabled[j]
            d = sm.distance(a.position, b.position)
            if d < COINCIDENT_DIST_M:
                warnings.append(LayoutWarning(
                    code="coincident_speakers",
                    severity="error",
                    message=f"Speakers '{a.id}' and '{b.id}' are on top of each other ({d:.3f} m).",
                    speaker_ids=(a.id, b.id),
                ))
            elif d < MIN_SPEAKER_SEP_M:
                warnings.append(LayoutWarning(
                    code="too_close",
                    severity="warning",
                    message=f"Speakers '{a.id}' and '{b.id}' are closer than 0.30 m ({d:.2f} m).",
                    speaker_ids=(a.id, b.id),
                ))

    # 2. Listener proximity to each speaker
    for sp in enabled:
        dl = sm.distance(sp.position, lis.position)
        if dl < MIN_SPEAKER_SEP_M:
            warnings.append(LayoutWarning(
                code="listener_too_close",
                severity="warning",
                message=f"Speaker '{sp.id}' is very close to the listener ({dl:.2f} m < 0.30 m).",
                speaker_ids=(sp.id,),
            ))

    # 3. Spherical direction hole > 90 deg
    hole_deg = max_sphere_hole_deg(enabled, lis)
    if hole_deg > MAX_SPHERE_HOLE_DEG + SPHERE_HOLE_TOL_DEG:
        warnings.append(LayoutWarning(
            code="sphere_hole_gt_90",
            severity="warning",
            message=(
                f"Uncovered direction hole of {hole_deg:.1f}° (> 90°) — "
                "3D VBAP will pan poorly in that gap."
            ),
        ))

    # 4. Listener outside speaker hull
    inside, hull_dim = is_listener_inside_hull(enabled, lis)
    if not inside:
        msg = (
            "Listener is outside the speaker convex hull — "
            "surround panning works best inside the speaker ring/enclosure."
            if hull_dim >= 2 else
            "Stereo/linear layout does not enclose the listener (front-stage only)."
        )
        warnings.append(LayoutWarning(
            code="listener_outside_hull",
            severity="warning" if hull_dim >= 2 else "info",
            message=msg,
        ))

    return warnings


# --------------------------------------------------------------------------- #
# Editing helpers: Snap & Mirror Symmetry
# --------------------------------------------------------------------------- #
def snap_position(x, y, z, snap_mode="off", listener_pos=(0.0, 0.0, 0.0)):
    """Snap a 3D coordinate (x, y, z) [m] according to `snap_mode`."""
    x, y, z = float(x), float(y), float(z)
    if snap_mode == "grid_0.1":
        return (round(x, 1), round(y, 1), round(z, 1))
    if snap_mode == "grid_0.25":
        return (round(x * 4.0) / 4.0, round(y * 4.0) / 4.0, round(z * 4.0) / 4.0)
    if snap_mode == "grid_0.5":
        return (round(x * 2.0) / 2.0, round(y * 2.0) / 2.0, round(z * 2.0) / 2.0)
    if snap_mode == "ring_15":
        lx, ly, lz = float(listener_pos[0]), float(listener_pos[1]), float(listener_pos[2])
        rho, phi, dz = sm.cartesian_to_cylindrical(x - lx, y - ly, z - lz)
        rho_s = max(0.25, round(rho * 4.0) / 4.0)
        phi_s = round(phi / 15.0) * 15.0
        dz_s = round(dz * 4.0) / 4.0
        rx, ry, rz = sm.cylindrical_to_cartesian(rho_s, phi_s, dz_s)
        return (lx + rx, ly + ry, lz + rz)
    return (x, y, z)


def _mirror_id_candidate(sid):
    """Guess a symmetric left/right speaker ID partner (e.g. L<->R, FL<->FR, Ltf<->Rtf)."""
    s = str(sid)
    pairs = (
        ("L", "R"),
        ("Ls", "Rs"),
        ("Lrs", "Rrs"),
        ("Ltf", "Rtf"),
        ("Ltr", "Rtr"),
        ("FL", "FR"),
        ("RL", "RR"),
        ("FL_lo", "FR_lo"),
        ("RL_lo", "RR_lo"),
        ("FL_hi", "FR_hi"),
        ("RL_hi", "RR_hi"),
    )
    for a, b in pairs:
        if s == a:
            return b
        if s == b:
            return a
    return None


def find_mirror_partner(speakers, speaker, axis_x=0.0):
    """Find the left/right mirror partner of `speaker` across `x = axis_x`.

    First checks canonical L/R naming pairs (`L`<->`R`, `Ls`<->`Rs`, `FL`<->`FR`, etc.);
    otherwise looks for the closest speaker near the mirrored coordinate `(2*axis_x - x, y, z)`.
    Returns partner `SpeakerSpec` or `None` for center/unpaired speakers.
    """
    cand_id = _mirror_id_candidate(speaker.id)
    if cand_id is not None:
        for sp in speakers:
            if sp is not speaker and sp.id == cand_id:
                return sp

    if abs(speaker.x - axis_x) < 0.05:
        return None
    target = (2.0 * axis_x - speaker.x, speaker.y, speaker.z)
    best, best_d = None, 0.75
    for sp in speakers:
        if sp is speaker:
            continue
        d = sm.distance(sp.position, target)
        if d < best_d:
            best, best_d = sp, d
    return best


def apply_mirror_edit(speakers, speaker, new_xyz, listener=None):
    """Move `speaker` to `new_xyz` and mirror its L/R partner across the listener's X axis.

    Returns the partner speaker that was updated (or `None` if no partner exists).
    """
    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    partner = find_mirror_partner(speakers, speaker, axis_x=lis.x)
    speaker.position = new_xyz
    speaker.aim_at(lis.position)
    if partner is not None:
        mx = 2.0 * lis.x - speaker.x
        partner.position = (mx, speaker.y, speaker.z)
        partner.aim_at(lis.position)
    return partner


# --------------------------------------------------------------------------- #
# Standalone Layout JSON Save / Load (Guide Phase 1 Acceptance)
# --------------------------------------------------------------------------- #
def layout_to_dict(scene):
    """Serialize listener, speakers, layout preset, and layout-relevant parameters."""
    ps = scene.params if isinstance(scene, SpatialSceneV2) else ParameterSet()
    return {
        "layout_version": LAYOUT_FILE_VERSION,
        "layout_preset": str(getattr(scene, "layout_preset", "custom")),
        "listener": scene.listener.to_dict(),
        "speakers": [sp.to_dict() for sp in scene.speakers],
        "params": {
            k: ps[k]
            for k in (
                "output_mode",
                "temperature_c",
                "ref_distance_m",
                "min_distance_m",
                "distance_law_exp",
                "speaker_span_deg",
                # Desk Quad group (absent in old layout files; defaults apply)
                "dq_front_spacing_cm", "dq_front_distance_cm", "dq_front_height_cm",
                "dq_rear_spacing_cm", "dq_rear_distance_cm", "dq_rear_height_cm",
                "dq_ear_height_cm", "dq_altec_cable_cm", "casio_orientation",
                "casio_spacing_measured",
                "quad_level_common_db", "quad_level_altec_db", "quad_level_ctk_db",
                # Desk Hex group (absent in old layout files; defaults apply)
                "dh_radius_m", "dh_level_common_db", "dh_level_front_db",
                "dh_level_side_db", "dh_level_rear_db", "dh_rear_ambience_db",
                "dh_column_map",
            )
            if k in ps
        },
    }


def apply_layout_dict(scene, data):
    """Apply a deserialized layout dict onto `scene` (`SpatialSceneV2`)."""
    if not isinstance(data, dict):
        raise ValueError("Layout file must contain a JSON object.")
    if "layout_preset" in data:
        scene.layout_preset = str(data["layout_preset"])
    if isinstance(data.get("listener"), dict):
        scene.listener.from_dict(data["listener"])
    if isinstance(data.get("speakers"), list) and data["speakers"]:
        scene.speakers = [SpeakerSpec.from_dict(s) for s in data["speakers"]]
    if isinstance(data.get("params"), dict) and hasattr(scene, "params"):
        scene.params.update(data["params"])
    return scene


def save_layout_json(path, scene):
    """Save the speaker + listener layout to a standalone `.json` file."""
    payload = layout_to_dict(scene)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    return path


def load_layout_json(path, scene=None):
    """Load a speaker + listener layout `.json` file into `scene` (or a new `SpatialSceneV2`)."""
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    target = scene if scene is not None else SpatialSceneV2()
    return apply_layout_dict(target, data)
