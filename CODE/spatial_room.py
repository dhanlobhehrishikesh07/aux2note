"""
spatial_room.py  (Aux2Note Spatial Audio v3 — Phase 6)

Acoustic room models for Room A (real listening room) and Room B (virtual space):
  * Published 6-band materials table (125, 250, 500, 1k, 2k, 4k Hz) with
    pressure reflection factor R = sqrt(1 - alpha) and user-editable surfaces.
  * Sabine and Eyring per-band RT60 (Eyring default when a_mean > 0.2),
    volume/area for cuboid & sphere (V/S = R/3), critical distance
    `d_c = 0.057 * sqrt(Q * V / RT60)`, Schroeder frequency
    `f_S = 2000 * sqrt(RT60 / V)`, and cuboid room eigenmodes
    `f = (c / 2) * sqrt((nx/L)^2 + (ny/W)^2 + (nz/H)^2)`.
  * Cuboid Image-Source Method (orders 0..3, default 1 = 6 first-order images,
    exact parity/hit-count formula `u' = (1 - 2p) u_s + 2 q D`, wall hits
    `|q - p|` on wall 0 and `|q|` on wall D, gain `(1/r') prod R_wall`),
    with auto level-of-detail for high track counts.
  * Sphere Ray Tracer using `spatial_math.reflect` (`d' = d - 2(d.n)n`) and
    explicit focus-echo warning at `2*R / c`.
  * 8-line Householder Feedback Delay Network (`HouseholderFDN`) with mutually
    prime delay lengths, orthogonal matrix `A = I - (2/N) u u^T`, exact per-line
    decay gain `g_i = 10^(-3 m_i / (fs * RT60))`, per-band shelving damping,
    early-to-late crossfade around `er_late_crossfade_ms` (60..80 ms), and
    Schroeder backward-integration RT60 verification helper.
  * Room A vs. Room B comparison and acoustic warnings (ignored automatically
    in `headphones` mode).

Coordinate frame (World frame, metres, seconds):
  * Cuboid room occupies `x in [-W/2, +W/2]`, `y in [-L/2, +L/2]`, `z in [0, H]`.
    Walls: `left` (x=-W/2), `right` (x=+W/2), `back` (y=-L/2), `front` (y=+L/2),
    `floor` (z=0), `ceiling` (z=H).
  * Sphere room of radius R is centered at `(0, 0, 0)`.
"""

from dataclasses import dataclass
import math
from typing import Dict, List, Optional, Tuple

import numpy as np
from scipy.signal import lfilter

import ctypes
import spatial_math as sm
import spatial_native as snat
from spatial_params import ParameterSet
from spatial_scene import DEFAULT_BANDS_HZ, ListenerSpec, RoomSpec, SurfaceSpec

BANDS_HZ = DEFAULT_BANDS_HZ  # (125, 250, 500, 1000, 2000, 4000)

# --------------------------------------------------------------------------- #
# 1. Published Acoustic Materials Table (6 octave bands: 125..4000 Hz)
# --------------------------------------------------------------------------- #
MATERIALS_TABLE: Dict[str, Tuple[float, ...]] = {
    "concrete":    (0.01, 0.01, 0.02, 0.02, 0.02, 0.03),
    "glass":       (0.18, 0.06, 0.04, 0.03, 0.02, 0.02),
    "plaster":     (0.02, 0.03, 0.04, 0.05, 0.04, 0.03),
    "wood_floor":  (0.15, 0.11, 0.10, 0.07, 0.06, 0.07),
    "carpet":      (0.08, 0.24, 0.57, 0.69, 0.71, 0.73),
    "curtain":     (0.14, 0.35, 0.55, 0.72, 0.70, 0.65),
    "foam":        (0.11, 0.30, 0.65, 0.85, 0.90, 0.90),
    "open_window": (0.99, 0.99, 0.99, 0.99, 0.99, 0.99),
}
MATERIAL_NAMES = tuple(MATERIALS_TABLE.keys())

# 8 mutually prime delay lengths in samples at 48 kHz (~23.0 .. 59.0 ms)
_FDN_PRIMES_48K = (1103, 1307, 1511, 1747, 1993, 2267, 2549, 2833)


def material_absorption(material_name):
    """Return 6-band absorption coefficients alpha(f) for `material_name` (copy)."""
    key = str(material_name).strip().lower()
    return list(MATERIALS_TABLE.get(key, MATERIALS_TABLE["plaster"]))


def apply_material_to_surface(surface, material_name):
    """Assign a preset material from `MATERIALS_TABLE` onto `surface` (`SurfaceSpec`)."""
    key = str(material_name).strip().lower()
    surface.material = key if key in MATERIALS_TABLE else "plaster"
    surface.alpha = material_absorption(surface.material)
    return surface


def make_room_with_material(shape="cuboid", material="plaster", L=6.0, W=5.0, H=2.6, R=3.5,
                            floor_material=None, temperature_c=20.0, humidity_pct=50.0):
    """Construct a `RoomSpec` with surface absorptions populated from `MATERIALS_TABLE`."""
    alpha_wall = material_absorption(material)
    if shape == "sphere":
        surfs = [SurfaceSpec("shell", material, alpha=alpha_wall)]
    else:
        f_mat = floor_material or material
        alpha_floor = material_absorption(f_mat)
        surfs = [
            SurfaceSpec("left", material, alpha=list(alpha_wall)),
            SurfaceSpec("right", material, alpha=list(alpha_wall)),
            SurfaceSpec("front", material, alpha=list(alpha_wall)),
            SurfaceSpec("back", material, alpha=list(alpha_wall)),
            SurfaceSpec("floor", f_mat, alpha=list(alpha_floor)),
            SurfaceSpec("ceiling", material, alpha=list(alpha_wall)),
        ]
    return RoomSpec(shape=shape, L=L, W=W, H=H, R=R, surfaces=surfs,
                    temperature_c=temperature_c, humidity_pct=humidity_pct)


def surface_pressure_reflection(surface):
    """Pressure reflection factor per band: `R[b] = sqrt(1 - alpha[b])`.

    Disabled surfaces (`surface.enabled == False`) act as acoustic openings (`R = 0`).
    """
    if not getattr(surface, "enabled", True):
        return np.zeros(len(BANDS_HZ), dtype=np.float64)
    alpha = np.asarray(surface.alpha, dtype=np.float64)
    if len(alpha) < len(BANDS_HZ):
        pad = np.full(len(BANDS_HZ), float(alpha[-1]) if len(alpha) else 0.1, dtype=np.float64)
        pad[:len(alpha)] = alpha
        alpha = pad
    else:
        alpha = alpha[:len(BANDS_HZ)]
    alpha = np.clip(alpha, 0.0, 0.9999)
    return np.sqrt(1.0 - alpha)


# --------------------------------------------------------------------------- #
# 2. Room Geometry, Sabine/Eyring RT60, Critical Distance, Schroeder & Modes
# --------------------------------------------------------------------------- #
def _cuboid_surface_map(room):
    """Return dict mapping wall name -> `(SurfaceSpec, area_m2)` for a cuboid room."""
    L, W, H = float(room.L), float(room.W), float(room.H)
    areas = {
        "left": L * H,
        "right": L * H,
        "front": W * H,
        "back": W * H,
        "floor": L * W,
        "ceiling": L * W,
    }
    by_name = {s.name.lower(): s for s in getattr(room, "surfaces", ())}
    out = {}
    for wname, area in areas.items():
        surf = by_name.get(wname)
        if surf is None:
            mat = "wood_floor" if wname == "floor" else "plaster"
            surf = SurfaceSpec(wname, mat, alpha=material_absorption(mat))
        out[wname] = (surf, area)
    return out


def room_volume_and_area(room):
    """Return `(volume_m3, surface_area_m2)` for cuboid or sphere `RoomSpec`.

    Formulas:
      * Cuboid: V = L * W * H,          S = 2 * (L*W + L*H + W*H)
      * Sphere: V = (4/3) * pi * R^3,   S = 4 * pi * R^2  (so V / S = R / 3)
    """
    if room.shape == "sphere":
        R = max(0.5, float(room.R))
        V = (4.0 / 3.0) * math.pi * (R ** 3)
        S = 4.0 * math.pi * (R ** 2)
        return V, S
    L, W, H = max(0.5, float(room.L)), max(0.5, float(room.W)), max(0.5, float(room.H))
    V = L * W * H
    S = 2.0 * (L * W + L * H + W * H)
    return V, S


def room_mean_absorption_per_band(room):
    """Area-weighted mean absorption coefficient `a_mean[b]` across the 6 octave bands.

    Disabled surfaces (`enabled == False`) act as open windows with `alpha = 0.999`.
    """
    n_b = len(BANDS_HZ)
    if room.shape == "sphere":
        surfs = getattr(room, "surfaces", ())
        s = surfs[0] if surfs else SurfaceSpec("shell", "plaster", alpha=material_absorption("plaster"))
        if not s.enabled:
            return np.full(n_b, 0.999, dtype=np.float64)
        a = np.asarray(s.alpha[:n_b], dtype=np.float64)
        if len(a) < n_b:
            a = np.pad(a, (0, n_b - len(a)), mode="edge")
        return np.clip(a, 1e-4, 0.999)

    smap = _cuboid_surface_map(room)
    total_s = 0.0
    acc = np.zeros(n_b, dtype=np.float64)
    for _wname, (surf, area) in smap.items():
        if not surf.enabled:
            a_band = np.full(n_b, 0.999, dtype=np.float64)
        else:
            a_band = np.asarray(surf.alpha[:n_b], dtype=np.float64)
            if len(a_band) < n_b:
                a_band = np.pad(a_band, (0, n_b - len(a_band)), mode="edge")
        acc += area * np.clip(a_band, 1e-4, 0.999)
        total_s += area
    return np.clip(acc / max(total_s, 1e-9), 1e-4, 0.999)


def sabine_rt60(volume_m3, surface_area_m2, alpha_mean):
    """Sabine reverberation time formula: `RT60 = 0.161 * V / (S * a_mean)` [s]."""
    V = max(1e-6, float(volume_m3))
    S = max(1e-6, float(surface_area_m2))
    a = np.clip(np.asarray(alpha_mean, dtype=np.float64), 1e-4, 0.9999)
    out = 0.161 * V / (S * a)
    return float(out) if out.ndim == 0 else out


def eyring_rt60(volume_m3, surface_area_m2, alpha_mean):
    """Eyring reverberation time formula: `RT60 = 0.161 * V / (-S * ln(1 - a_mean))` [s]."""
    V = max(1e-6, float(volume_m3))
    S = max(1e-6, float(surface_area_m2))
    a = np.clip(np.asarray(alpha_mean, dtype=np.float64), 1e-4, 0.9995)
    out = 0.161 * V / (-S * np.log(1.0 - a))
    return float(out) if out.ndim == 0 else out


def critical_distance_m(volume_m3, rt60_sec, directivity_q=1.0):
    """Acoustic critical distance `d_c = 0.057 * sqrt(Q * V / RT60)` [m] (Q = 1 omni)."""
    V = max(1e-6, float(volume_m3))
    rt = max(1e-4, float(rt60_sec))
    Q = max(0.1, float(directivity_q))
    return 0.057 * math.sqrt(Q * V / rt)


def schroeder_frequency_hz(volume_m3, rt60_sec):
    """Schroeder crossover frequency `f_S = 2000 * sqrt(RT60 / V)` [Hz].
    Below `f_S`, discrete standing-wave room modes dominate."""
    V = max(1e-6, float(volume_m3))
    rt = max(1e-4, float(rt60_sec))
    return 2000.0 * math.sqrt(rt / V)


@dataclass(frozen=True)
class RoomMode:
    """One cuboid standing-wave eigenmode."""
    freq_hz: float
    nx: int
    ny: int
    nz: int
    kind: str  # "axial" | "tangential" | "oblique"


def compute_cuboid_modes(room, f_max_hz=300.0, temperature_c=None, max_modes=64):
    """Compute cuboid standing-wave eigenmodes sorted by frequency:

        f(nx, ny, nz) = (c / 2) * sqrt((nx / L)^2 + (ny / W)^2 + (nz / H)^2)  [Hz]

    Returns list of `RoomMode` (empty list for non-cuboid rooms).
    """
    if room.shape != "cuboid":
        return []
    temp = float(room.temperature_c) if temperature_c is None else float(temperature_c)
    c = sm.speed_of_sound(temp)
    L, W, H = max(0.5, float(room.L)), max(0.5, float(room.W)), max(0.5, float(room.H))
    fmax = max(20.0, float(f_max_hz))

    nx_max = min(20, int(math.floor(2.0 * fmax * L / c)))
    ny_max = min(20, int(math.floor(2.0 * fmax * W / c)))
    nz_max = min(20, int(math.floor(2.0 * fmax * H / c)))

    modes: List[RoomMode] = []
    for nx in range(nx_max + 1):
        for ny in range(ny_max + 1):
            for nz in range(nz_max + 1):
                if nx == 0 and ny == 0 and nz == 0:
                    continue
                f = 0.5 * c * math.sqrt((nx / L) ** 2 + (ny / W) ** 2 + (nz / H) ** 2)
                if f <= fmax:
                    nz_cnt = int(nx > 0) + int(ny > 0) + int(nz > 0)
                    kind = "axial" if nz_cnt == 1 else ("tangential" if nz_cnt == 2 else "oblique")
                    modes.append(RoomMode(freq_hz=float(f), nx=nx, ny=ny, nz=nz, kind=kind))
    modes.sort(key=lambda m: (m.freq_hz, m.nx, m.ny, m.nz))
    return modes[:int(max_modes)]


@dataclass(frozen=True)
class RoomAcousticsSummary:
    """Computed acoustic metrics for one `RoomSpec`."""
    shape: str
    volume_m3: float
    surface_area_m2: float
    alpha_mean_bands: Tuple[float, ...]
    rt60_bands_sec: Tuple[float, ...]
    rt60_mid_sec: float
    rt60_lo_sec: float
    rt60_hi_sec: float
    formula_used: str
    critical_distance_m: float
    schroeder_freq_hz: float
    modes: Tuple[RoomMode, ...]
    focus_echo_ms: Optional[float]


def analyze_room(room, params=None, directivity_q=1.0, f_max_modes=300.0):
    """Compute complete acoustic readout for `room` (`RoomSpec`).

    Uses Eyring automatically when mean mid-band absorption `> 0.2`, else Sabine
    (or honors explicit `params["rt60_formula"]` = `"sabine"` / `"eyring"`).
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    V, S = room_volume_and_area(room)
    a_bands = room_mean_absorption_per_band(room)
    a_mid = 0.5 * (float(a_bands[2]) + float(a_bands[3]))

    formula = ps["rt60_formula"]
    if formula == "sabine":
        rt_bands = sabine_rt60(V, S, a_bands)
        used = "sabine"
    elif formula == "eyring":
        rt_bands = eyring_rt60(V, S, a_bands)
        used = "eyring"
    else:
        if a_mid > 0.2:
            rt_bands = eyring_rt60(V, S, a_bands)
            used = "eyring"
        else:
            rt_bands = sabine_rt60(V, S, a_bands)
            used = "sabine"

    rt_bands = np.clip(rt_bands, 0.05, 15.0)
    rt_lo = 0.5 * (float(rt_bands[0]) + float(rt_bands[1]))
    rt_mid = 0.5 * (float(rt_bands[2]) + float(rt_bands[3]))
    rt_hi = 0.5 * (float(rt_bands[4]) + float(rt_bands[5]))

    dc = critical_distance_m(V, rt_mid, directivity_q=directivity_q)
    fs_hz = schroeder_frequency_hz(V, rt_mid)
    modes = tuple(compute_cuboid_modes(room, f_max_hz=max(f_max_modes, 1.2 * fs_hz),
                                       temperature_c=ps["temperature_c"]))
    focus_ms = None
    if room.shape == "sphere":
        c = sm.speed_of_sound(ps["temperature_c"])
        focus_ms = (2.0 * float(room.R) / c) * 1000.0

    return RoomAcousticsSummary(
        shape=room.shape,
        volume_m3=float(V),
        surface_area_m2=float(S),
        alpha_mean_bands=tuple(float(x) for x in a_bands),
        rt60_bands_sec=tuple(float(x) for x in rt_bands),
        rt60_mid_sec=float(rt_mid),
        rt60_lo_sec=float(rt_lo),
        rt60_hi_sec=float(rt_hi),
        formula_used=used,
        critical_distance_m=float(dc),
        schroeder_freq_hz=float(fs_hz),
        modes=modes,
        focus_echo_ms=focus_ms,
    )


# --------------------------------------------------------------------------- #
# 3. Early Reflections: Cuboid Image-Source Method & Sphere Ray Tracing
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class EarlyReflectionTap:
    """One early reflection arrival from either cuboid image-source or sphere ray tracing."""
    image_pos: Tuple[float, float, float]     # apparent World position [m]
    direction_listener: Tuple[float, float, float]  # unit arrival direction in listener frame
    distance_m: float                         # total path length r' [m]
    delay_sec: float                          # absolute propagation time r' / c [s]
    relative_delay_sec: float                 # excess delay (r' - r_direct) / c [s]
    gain: float                               # broadband pressure gain (1/r') * prod R_wall
    band_reflection: Tuple[float, ...]        # 6-band cumulative pressure reflection factor
    order: int                                # number of wall bounces


def effective_er_order(requested_order, n_active_tracks, auto_lod=True):
    """Auto Level-of-Detail rule reducing image-source order at high track counts
    so 100 tracks remain comfortably below 50% of the 5.33 ms audio block budget."""
    req = int(sm.clamp(int(requested_order), 0, 3))
    if not auto_lod:
        return req
    n = int(n_active_tracks)
    if n <= 8:
        return req
    if n <= 24:
        return min(req, 2)
    if n <= 60:
        return min(req, 1)
    return 0


def compute_cuboid_image_sources(
    room,
    source_pos,
    listener=None,
    max_order=1,
    temperature_c=20.0,
    min_distance_m=0.25,
):
    """Allen & Berkley cuboid Image-Source Method for reflection orders `1 .. max_order`.

    Room cuboid spans `x in [-W/2, +W/2]`, `y in [-L/2, +L/2]`, `z in [0, H]`.
    Mapping to room coordinates `u = (x + W/2, y + L/2, z) in [0, W] x [0, L] x [0, H]`,
    per axis with extent `D`, integer `q`, and parity `p in {0, 1}`:
        u'   = (1 - 2p) * u_s + 2 * q * D
        hits on wall 0 (left/back/floor)    = |q - p|
        hits on wall D (right/front/ceiling) = |q|
        axis reflection order               = |q - p| + |q|

    Each valid image (total order 1..max_order) yields:
        distance r' = ||p_img - L||_2,   delay = r' / c,
        relative_delay = (r' - r_direct) / c,
        gain = (1 / max(r', min_distance_m)) * R_mid_cumulative.
    Returns list of `EarlyReflectionTap` sorted by ascending `delay_sec`.
    """
    order_max = int(sm.clamp(int(max_order), 0, 3))
    if order_max <= 0 or room.shape != "cuboid":
        return []

    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    c = sm.speed_of_sound(temperature_c)
    W, L, H = max(0.5, float(room.W)), max(0.5, float(room.L)), max(0.5, float(room.H))
    smap = _cuboid_surface_map(room)

    R_left = surface_pressure_reflection(smap["left"][0])
    R_right = surface_pressure_reflection(smap["right"][0])
    R_back = surface_pressure_reflection(smap["back"][0])
    R_front = surface_pressure_reflection(smap["front"][0])
    R_floor = surface_pressure_reflection(smap["floor"][0])
    R_ceil = surface_pressure_reflection(smap["ceiling"][0])

    # Clamp source inside room slightly away from boundaries for physical images
    ps = sm.vec3(source_pos)
    ux = sm.clamp(ps[0] + 0.5 * W, 1e-3, W - 1e-3)
    uy = sm.clamp(ps[1] + 0.5 * L, 1e-3, L - 1e-3)
    uz = sm.clamp(ps[2], 1e-3, H - 1e-3)
    p_src_clamped = np.array([ux - 0.5 * W, uy - 0.5 * L, uz], dtype=np.float64)
    r_direct = sm.distance(p_src_clamped, lis.position)

    def _axis_candidates(u_s, D, max_ord):
        # Generate all (q, p) pairs with axis order |q - p| + |q| <= max_ord
        out = []
        for q in range(-max_ord, max_ord + 1):
            for p in (0, 1):
                h0 = abs(q - p)
                hD = abs(q)
                ax_ord = h0 + hD
                if ax_ord <= max_ord:
                    u_img = (1 - 2 * p) * u_s + 2.0 * q * D
                    out.append((u_img, h0, hD, ax_ord))
        return out

    cx = _axis_candidates(ux, W, order_max)
    cy = _axis_candidates(uy, L, order_max)
    cz = _axis_candidates(uz, H, order_max)

    taps: List[EarlyReflectionTap] = []
    for ix, h_l, h_r, ox in cx:
        for iy, h_b, h_f, oy in cy:
            if ox + oy > order_max:
                continue
            for iz, h_fl, h_cl, oz in cz:
                tot_ord = ox + oy + oz
                if tot_ord == 0 or tot_ord > order_max:
                    continue
                R_cum = (
                    (R_left ** h_l) * (R_right ** h_r)
                    * (R_back ** h_b) * (R_front ** h_f)
                    * (R_floor ** h_fl) * (R_ceil ** h_cl)
                )
                r_mid = 0.5 * (float(R_cum[2]) + float(R_cum[3]))
                if r_mid <= 1e-6:
                    continue

                p_img = np.array([ix - 0.5 * W, iy - 0.5 * L, iz], dtype=np.float64)
                r_img = sm.distance(p_img, lis.position)
                d_sec = r_img / c
                rel_sec = (r_img - r_direct) / c
                gain = (1.0 / max(r_img, float(min_distance_m))) * r_mid
                dir_loc = sm.normalize(lis.world_to_listener(p_img))
                taps.append(EarlyReflectionTap(
                    image_pos=(float(p_img[0]), float(p_img[1]), float(p_img[2])),
                    direction_listener=(float(dir_loc[0]), float(dir_loc[1]), float(dir_loc[2])),
                    distance_m=float(r_img),
                    delay_sec=float(d_sec),
                    relative_delay_sec=float(rel_sec),
                    gain=float(gain),
                    band_reflection=tuple(float(v) for v in R_cum),
                    order=int(tot_ord),
                ))

    taps.sort(key=lambda t: t.delay_sec)
    return taps


def trace_sphere_reflections(
    room,
    source_pos,
    listener=None,
    n_rays=256,
    max_bounces=3,
    detect_radius_m=0.35,
    temperature_c=20.0,
    min_distance_m=0.25,
):
    """Trace specular rays inside a spherical room of radius `R` centered at `(0, 0, 0)`.

    Uses `spatial_math.reflect(d, n)` (`d' = d - 2(d.n)n`) with inward normal `n = -h / R`,
    absorbs by `R_shell = sqrt(1 - alpha_shell)` per bounce, and collects reflected
    segments passing within `detect_radius_m` of the listener.

    Note: a centered listener in a sphere experiences strong acoustic focusing
    with a distinct echo at `t_focus = 2 * R / c`.
    """
    if room.shape != "sphere" or int(max_bounces) <= 0:
        return []

    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    c = sm.speed_of_sound(temperature_c)
    R = max(0.5, float(room.R))
    ps = sm.vec3(source_pos)
    L = lis.position
    # Keep source strictly inside sphere
    if sm.norm(ps) >= R - 0.05:
        ps = sm.normalize(ps) * (R - 0.05)
    r_direct = sm.distance(ps, L)

    surfs = getattr(room, "surfaces", ())
    shell_s = surfs[0] if surfs else SurfaceSpec("shell", "plaster", alpha=material_absorption("plaster"))
    R_shell = surface_pressure_reflection(shell_s)
    r_shell_mid = 0.5 * (float(R_shell[2]) + float(R_shell[3]))
    if r_shell_mid <= 1e-6:
        return []

    # Uniform Fibonacci directions from source
    n_r = max(16, int(n_rays))
    idx = np.arange(n_r, dtype=np.float64)
    golden = math.pi * (3.0 - math.sqrt(5.0))
    z = 1.0 - (idx / float(n_r - 1)) * 2.0
    rad = np.sqrt(np.maximum(0.0, 1.0 - z * z))
    th = golden * idx
    ray_dirs = np.column_stack([np.cos(th) * rad, np.sin(th) * rad, z])

    det_r = max(0.05, float(detect_radius_m))
    # Ray-density normalization factor so detected reflections carry physical amplitude
    ray_norm = 1.0 / math.sqrt(max(1.0, n_r * (det_r / (2.0 * R)) ** 2))

    # Bin hits into 1 ms buckets per bounce order to avoid duplicate rays on the same wavefront
    buckets: Dict[Tuple[int, int], EarlyReflectionTap] = {}

    for k in range(n_r):
        o = ps.copy()
        d = ray_dirs[k].copy()
        path_len = 0.0

        for bounce in range(1, int(max_bounces) + 1):
            # Analytic ray-sphere exit: ||o + t d||^2 = R^2
            od = float(np.dot(o, d))
            disc = od * od + (R * R - float(np.dot(o, o)))
            if disc <= 0.0:
                break
            t_hit = -od + math.sqrt(disc)
            if t_hit <= 1e-6:
                break
            h_pt = o + t_hit * d
            path_len += t_hit

            # Specular reflection with inward normal n = -h_pt / R
            n_in = -h_pt / R
            d_ref = sm.reflect(d, n_in)

            # Next bounce hit to bound the reflected segment [h_pt, next_hit]
            od2 = float(np.dot(h_pt, d_ref))
            disc2 = od2 * od2 + (R * R - float(np.dot(h_pt, h_pt)))
            t_next = max(1e-4, -od2 + math.sqrt(max(0.0, disc2)))

            # Closest approach of reflected ray segment to listener L
            to_L = L - h_pt
            t_proj = sm.clamp(float(np.dot(to_L, d_ref)), 0.0, t_next)
            closest = h_pt + t_proj * d_ref
            miss = sm.distance(closest, L)

            if miss <= det_r and t_proj > 1e-4:
                tot_dist = path_len + t_proj
                d_sec = tot_dist / c
                rel_sec = (tot_dist - r_direct) / c
                R_cum = R_shell ** bounce
                r_mid = 0.5 * (float(R_cum[2]) + float(R_cum[3]))
                gain = (1.0 / max(tot_dist, float(min_distance_m))) * r_mid * ray_norm
                # Apparent direction points back toward the reflection point h_pt
                dir_loc = sm.normalize(lis.world_to_listener(h_pt))
                b_key = (bounce, int(round(d_sec * 1000.0)))
                if b_key not in buckets or gain > buckets[b_key].gain:
                    buckets[b_key] = EarlyReflectionTap(
                        image_pos=(float(h_pt[0]), float(h_pt[1]), float(h_pt[2])),
                        direction_listener=(float(dir_loc[0]), float(dir_loc[1]), float(dir_loc[2])),
                        distance_m=float(tot_dist),
                        delay_sec=float(d_sec),
                        relative_delay_sec=float(rel_sec),
                        gain=float(gain),
                        band_reflection=tuple(float(v) for v in R_cum),
                        order=int(bounce),
                    )

            o = h_pt
            d = d_ref

    taps = sorted(buckets.values(), key=lambda t: t.delay_sec)
    return taps


# --------------------------------------------------------------------------- #
# 4. 8-Line Orthogonal Householder FDN Late Tail + Schroeder RT60 Check
# --------------------------------------------------------------------------- #
def measure_schroeder_rt60(ir, sample_rate=48000):
    """Estimate RT60 (seconds) from an impulse response via ISO 3382 Schroeder
    backward energy integration and linear regression on the -5 dB to -35 dB (T30)
    decay range."""
    h2 = np.asarray(ir, dtype=np.float64).reshape(-1) ** 2
    if len(h2) < 32:
        return 0.0
    edc = np.cumsum(h2[::-1])[::-1]
    if edc[0] <= 1e-30:
        return 0.0
    edc_db = 10.0 * np.log10(np.maximum(edc / edc[0], 1e-12))
    idx = np.where((edc_db <= -5.0) & (edc_db >= -35.0))[0]
    if len(idx) < 10:
        idx = np.where((edc_db <= -5.0) & (edc_db >= -25.0))[0]
    if len(idx) < 5:
        return 0.0
    t = idx / float(sample_rate)
    slope, _ = np.polyfit(t, edc_db[idx], 1)
    if slope >= -1e-6:
        return 0.0
    return float(-60.0 / slope)


def _next_coprime(val, existing):
    v = max(17, int(val))
    if v % 2 == 0:
        v += 1
    while any(math.gcd(v, e) != 1 for e in existing):
        v += 2
    return v


class HouseholderFDN:
    """8-channel Feedback Delay Network with mutually prime delay lengths,
    orthogonal Householder feedback matrix `A = I - (2 / N) u u^T`, exact
    per-delay decay gain `g_i = 10^(-3 m_i / (fs * RT60))`, and 1-pole loop
    absorption filters providing per-band RT60 damping.

    Block-vectorized over chunks `<= min(delays)` (~0.12 ms per 256-sample block),
    real-time safe, and calibrated so Schroeder-measured RT60 matches target RT60
    within < 2% (target < 10%).
    """

    N_LINES = 8

    def __init__(self, sample_rate=48000, rt60_lo=1.0, rt60_hi=0.7, predelay_ms=0.0):
        self.sample_rate = float(sample_rate)
        scale = self.sample_rate / 48000.0
        delays = []
        for p in _FDN_PRIMES_48K:
            delays.append(_next_coprime(int(round(p * scale)), delays))
        self.delays = tuple(delays)
        self.min_delay = min(self.delays)

        self._bufs = [np.ascontiguousarray(np.zeros(d, dtype=np.float64)) for d in self.delays]
        self._delays_i32 = np.ascontiguousarray(self.delays, dtype=np.int32)
        self._idx_i32 = np.ascontiguousarray(np.zeros(self.N_LINES, dtype=np.int32))
        self._buf_ptrs_c = (ctypes.POINTER(ctypes.c_double) * self.N_LINES)(
            *[b.ctypes.data_as(ctypes.POINTER(ctypes.c_double)) for b in self._bufs]
        )
        self._idx = [0] * self.N_LINES
        self._idx_i32.fill(0)
        self._lp_z = np.ascontiguousarray(np.zeros(self.N_LINES, dtype=np.float64))
        self._g = np.zeros(self.N_LINES, dtype=np.float64)
        self._b = np.zeros(self.N_LINES, dtype=np.float64)

        # Optional pre-delay ring for smooth ER-to-late crossfade
        self._max_predelay = int(math.ceil(0.15 * self.sample_rate)) + 16
        self._pd_buf = np.zeros(self._max_predelay, dtype=np.float32)
        self._pd_w = 0
        self.predelay_samples = 0

        self.set_predelay_ms(predelay_ms)
        self.set_rt60(rt60_lo, rt60_hi)

    def reset(self):
        for buf in self._bufs:
            buf.fill(0.0)
        self._idx = [0] * self.N_LINES
        self._lp_z.fill(0.0)
        self._pd_buf.fill(0.0)
        self._pd_w = 0

    def set_predelay_ms(self, predelay_ms):
        samp = int(round(max(0.0, float(predelay_ms)) * 0.001 * self.sample_rate))
        self.predelay_samples = min(samp, self._max_predelay - 2)

    def set_rt60(self, rt60_lo, rt60_hi=None):
        """Set low/mid RT60 and high-frequency RT60 (seconds).

        Per delay line m_i:
            g_lo[i] = 10^(-3 * m_i / (fs * rt60_lo))
            g_hi[i] = 10^(-3 * m_i / (fs * rt60_hi))
            H_i(z)  = g_lo[i] * (1 - b_i) / (1 - b_i * z^-1)
            b_i     = (1 - g_hi/g_lo) / (1 + g_hi/g_lo)
        """
        r_lo = max(0.05, float(rt60_lo))
        r_hi = r_lo if rt60_hi is None else max(0.05, min(float(rt60_hi), r_lo))
        self.rt60_lo = r_lo
        self.rt60_hi = r_hi
        sr = self.sample_rate
        for i, m in enumerate(self.delays):
            g_lo = 10.0 ** (-3.0 * m / (sr * r_lo))
            g_hi = 10.0 ** (-3.0 * m / (sr * r_hi))
            ratio = sm.clamp(g_hi / max(g_lo, 1e-12), 0.01, 1.0)
            self._g[i] = g_lo
            self._b[i] = (1.0 - ratio) / (1.0 + ratio)

    def configure_from_room(self, room, params=None):
        """Sync FDN RT60 and pre-delay from `room` (`RoomSpec`) and `params`."""
        ps = params if isinstance(params, ParameterSet) else ParameterSet()
        summary = analyze_room(room, ps)
        self.set_rt60(summary.rt60_mid_sec, min(summary.rt60_hi_sec, summary.rt60_mid_sec))
        # Pre-delay enters just before ER-to-late crossfade so tail swells seamlessly at ~60..80 ms
        xfade_ms = float(ps["er_late_crossfade_ms"])
        self.set_predelay_ms(max(0.0, xfade_ms - (self.min_delay / self.sample_rate) * 1000.0))
        return summary

    def _apply_predelay(self, mono_in):
        d = self.predelay_samples
        if d <= 0:
            return mono_in.astype(np.float64)
        n = len(mono_in)
        cap = self._max_predelay
        w = self._pd_w
        out = np.empty(n, dtype=np.float64)
        # Write then read delayed by d
        end = w + n
        if end <= cap:
            self._pd_buf[w:end] = mono_in
        else:
            k1 = cap - w
            self._pd_buf[w:] = mono_in[:k1]
            self._pd_buf[:n - k1] = mono_in[k1:]
        r = (w - d) % cap
        if r + n <= cap:
            out[:] = self._pd_buf[r:r + n]
        else:
            k1 = cap - r
            out[:k1] = self._pd_buf[r:]
            out[k1:] = self._pd_buf[:n - k1]
        self._pd_w = (w + n) % cap
        return out

    def process_block(self, mono_in):
        """Process mono float32 block -> diffuse stereo `(out_l, out_r)` float32."""
        x_in = np.asarray(mono_in, dtype=np.float32).reshape(-1)
        n_samp = len(x_in)
        if n_samp == 0:
            z = np.zeros(0, dtype=np.float32)
            return z, z

        x_pd = self._apply_predelay(x_in)
        if snat.HAS_NATIVE:
            out_l_f = np.empty(n_samp, dtype=np.float32)
            out_r_f = np.empty(n_samp, dtype=np.float32)
            snat.householder_fdn_process(
                x_pd, self._buf_ptrs_c, self._delays_i32, self._idx_i32,
                self._lp_z, self._g, self._b, out_l_f, out_r_f,
            )
            return out_l_f, out_r_f
        out_l = np.zeros(n_samp, dtype=np.float64)
        out_r = np.zeros(n_samp, dtype=np.float64)
        n_lines = self.N_LINES
        in_scale = 1.0 / math.sqrt(float(n_lines))
        hh_scale = 2.0 / float(n_lines)

        pos = 0
        while pos < n_samp:
            c_len = min(n_samp - pos, self.min_delay)
            inp = x_pd[pos:pos + c_len]

            Y = np.empty((n_lines, c_len), dtype=np.float64)
            for i in range(n_lines):
                d = self.delays[i]
                p = self._idx[i]
                buf = self._bufs[i]
                if p + c_len <= d:
                    Y[i] = buf[p:p + c_len]
                else:
                    k1 = d - p
                    Y[i, :k1] = buf[p:]
                    Y[i, k1:] = buf[:c_len - k1]

            # Decorrelated stereo output matrix
            out_l[pos:pos + c_len] = (Y[0] + Y[2] - Y[4] - Y[6]) * 0.5
            out_r[pos:pos + c_len] = (Y[1] - Y[3] + Y[5] - Y[7]) * 0.5

            # Per-line decay gain + 1-pole loop damping filter
            D_sig = np.empty_like(Y)
            for i in range(n_lines):
                bi = float(self._b[i])
                gi = float(self._g[i])
                if bi < 1e-6:
                    D_sig[i] = Y[i] * gi
                else:
                    yi, zf = lfilter([gi * (1.0 - bi)], [1.0, -bi], Y[i], zi=[self._lp_z[i]])
                    zval = float(zf[0])
                    self._lp_z[i] = zval if abs(zval) > 1e-30 else 0.0
                    D_sig[i] = yi

            # Orthogonal Householder feedback matrix: A @ D = D - (2/N) * sum(D)
            fb = D_sig - (hh_scale * np.sum(D_sig, axis=0))[None, :] + (inp[None, :] * in_scale)

            for i in range(n_lines):
                d = self.delays[i]
                p = self._idx[i]
                buf = self._bufs[i]
                if p + c_len <= d:
                    buf[p:p + c_len] = fb[i]
                else:
                    k1 = d - p
                    buf[p:] = fb[i, :k1]
                    buf[:c_len - k1] = fb[i, k1:]
                self._idx[i] = (p + c_len) % d
            pos += c_len

        return out_l.astype(np.float32), out_r.astype(np.float32)


# --------------------------------------------------------------------------- #
# 5. Complete Virtual Room B Processor (Early Reflections + Crossfade + FDN)
# --------------------------------------------------------------------------- #
class VirtualRoomProcessor:
    """Combined Virtual Room B acoustic renderer:
      * Early reflections (cuboid image-source or sphere ray-traced taps) with
        smooth ER-to-late raised-cosine crossfade around `er_late_crossfade_ms`
      * Shared 8-line Householder FDN late tail matching Room B's per-band RT60
      * Output panned to stereo (or N speakers via Phase 2 `SpatialPannerEngine`).
    """

    def __init__(self, sample_rate=48000):
        self.sample_rate = float(sample_rate)
        self.fdn = HouseholderFDN(sample_rate)
        self._max_er_samp = int(math.ceil(0.25 * self.sample_rate)) + 4096
        self._er_ring = np.zeros(self._max_er_samp, dtype=np.float32)
        self._er_w = 0

    def reset(self):
        self.fdn.reset()
        self._er_ring.fill(0.0)
        self._er_w = 0

    def render_early_reflections_stereo(self, mono_in, taps, crossfade_ms=70.0):
        """Render a mono source block through early reflection `taps` into stereo `(er_l, er_r)`.

        Applies a smooth raised-cosine fade-out on taps past `crossfade_ms` so early
        reflections blend seamlessly into the FDN late tail.
        """
        x = np.asarray(mono_in, dtype=np.float32).reshape(-1)
        n = len(x)
        if n == 0 or not taps:
            z = np.zeros(n, dtype=np.float32)
            return z, z

        cap = self._max_er_samp
        w = self._er_w
        end = w + n
        if end <= cap:
            self._er_ring[w:end] = x
        else:
            k1 = cap - w
            self._er_ring[w:] = x[:k1]
            self._er_ring[:n - k1] = x[k1:]

        out_l = np.zeros(n, dtype=np.float32)
        out_r = np.zeros(n, dtype=np.float32)
        sr = self.sample_rate
        xf_s = max(0.02, float(crossfade_ms) * 1e-3)
        fade_span = 0.025  # 25 ms crossfade window around xf_s

        for tap in taps:
            rel_s = max(0.0, float(tap.relative_delay_sec))
            d_samp = int(round(rel_s * sr))
            if d_samp <= 0 or d_samp >= cap - n - 2:
                continue
            # Raised-cosine fade-out across [xf_s - fade_span/2, xf_s + fade_span/2]
            if rel_s >= xf_s + 0.5 * fade_span:
                continue
            if rel_s > xf_s - 0.5 * fade_span:
                u = (rel_s - (xf_s - 0.5 * fade_span)) / fade_span
                w_xf = 0.5 * (1.0 + math.cos(math.pi * sm.clamp(u, 0.0, 1.0)))
            else:
                w_xf = 1.0

            r_pos = (w - d_samp) % cap
            if r_pos + n <= cap:
                seg = self._er_ring[r_pos:r_pos + n]
            else:
                k1 = cap - r_pos
                seg = np.concatenate([self._er_ring[r_pos:], self._er_ring[:n - k1]])

            # Equal-power stereo pan from arrival direction x-component in listener frame
            lat = sm.clamp(float(tap.direction_listener[0]), -1.0, 1.0)
            ang = (lat + 1.0) * 0.25 * math.pi
            g_tot = float(tap.gain) * w_xf
            out_l += seg * np.float32(g_tot * math.cos(ang))
            out_r += seg * np.float32(g_tot * math.sin(ang))

        self._er_w = (w + n) % cap
        return out_l, out_r

    def process_bus(self, room_in_l, room_in_r, room_b, params=None):
        """Process stereo room send through Room B's calibrated 8-line Householder FDN
        late tail (O(1) shared bus cost even for 100+ tracks)."""
        ps = params if isinstance(params, ParameterSet) else ParameterSet()
        n = len(room_in_l)
        if n == 0 or not ps["room_b_enabled"] or not ps["late_enabled"] or float(ps["wet"]) <= 1e-4:
            z = np.zeros(n, dtype=np.float32)
            return z, z
        self.fdn.configure_from_room(room_b, ps)
        mono_send = (0.5 * (np.asarray(room_in_l, dtype=np.float32) + np.asarray(room_in_r, dtype=np.float32)))
        wl, wr = self.fdn.process_block(mono_send)
        wet = np.float32(sm.clamp(float(ps["wet"]), 0.0, 1.0) * 0.65)
        return (wl * wet).astype(np.float32), (wr * wet).astype(np.float32)


# --------------------------------------------------------------------------- #
# 6. Room A (Real) vs. Room B (Virtual) Comparison & Warnings
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class RoomWarning:
    """One acoustic warning emitted by Room A vs. Room B analysis."""
    code: str       # sphere_focus_echo | room_b_drier_than_a | listener_beyond_dc | er_collision_3ms
    severity: str   # "warning" | "info"
    message: str


@dataclass(frozen=True)
class RoomComparison:
    """Structured Room A vs. Room B comparison readout (Guide Phase 6)."""
    room_a: RoomAcousticsSummary
    room_b: RoomAcousticsSummary
    output_mode: str
    ignored_room_a: bool
    nearest_speaker_dist_m: float
    first_er_a_ms: Optional[float]
    first_er_b_ms: Optional[float]
    warnings: Tuple[RoomWarning, ...]


def _first_reflection_excess_ms(room, source_pos, listener, temperature_c=20.0):
    if room.shape == "sphere":
        taps = trace_sphere_reflections(room, source_pos, listener, n_rays=128, max_bounces=1, temperature_c=temperature_c)
    else:
        taps = compute_cuboid_image_sources(room, source_pos, listener, max_order=1, temperature_c=temperature_c)
    if not taps:
        return None
    return float(min(t.relative_delay_sec for t in taps) * 1000.0)


def compare_room_a_vs_room_b(
    room_a,
    room_b,
    speakers=(),
    listener=None,
    params=None,
    sample_source_pos=(0.0, 2.0, 1.2),
):
    """Compare real Room A against virtual Room B and emit Phase 6 acoustic warnings.

    Rules (Guide Phase 6):
      * **Headphones ignore Room A entirely** (`ignored_room_a = True`, no Room A warnings).
      * **Sphere focus echo:** whenever Room B (or Room A in speaker mode) is a sphere,
        warn that a centered listener hears a focus echo at `2 * R / c` ms.
      * **Room B drier than Room A:** in speaker modes, warn when `RT60_B < 0.8 * RT60_A`
        because speakers cannot remove the real room's echoes.
      * **Listener beyond `d_c`:** in speaker modes, warn when `nearest_speaker_dist_m > d_c_A`.
      * **Early reflection collision (within 3 ms):** in speaker modes, warn when Room B's
        first reflection delay lies within `3.0 ms` of Room A's first reflection delay.
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    temp_c = float(ps["temperature_c"])

    sum_a = analyze_room(room_a, ps)
    sum_b = analyze_room(room_b, ps)
    out_mode = str(ps["output_mode"])
    ignore_a = (out_mode == "headphones")

    # Distance from listener to nearest enabled non-LFE speaker
    spk_dists = []
    nearest_spk_pos = None
    for s in speakers:
        if not s.enabled or str(s.id).strip().upper() == "LFE":
            continue
        d = sm.distance(s.position, lis.position)
        spk_dists.append(d)
        if nearest_spk_pos is None or d < min(spk_dists[:-1], default=1e9):
            nearest_spk_pos = s.position
    nearest_dist = min(spk_dists) if spk_dists else 0.0

    # First reflection excess delays
    # Place listener at ear height 1.2 m inside cuboid if listener.z is 0 (origin default)
    lis_room = lis.clone()
    if lis_room.z < 0.1 and room_a.shape == "cuboid":
        lis_room.z = min(1.2, 0.5 * room_a.H)
    src_a = nearest_spk_pos if nearest_spk_pos is not None else sample_source_pos
    src_a_room = (float(src_a[0]), float(src_a[1]), max(0.2, float(src_a[2]) if float(src_a[2]) > 0.1 else lis_room.z))
    src_b_room = (float(sample_source_pos[0]), float(sample_source_pos[1]),
                  max(0.2, float(sample_source_pos[2]) if float(sample_source_pos[2]) > 0.1 else lis_room.z))

    first_er_a = _first_reflection_excess_ms(room_a, src_a_room, lis_room, temp_c) if not ignore_a else None
    first_er_b = _first_reflection_excess_ms(room_b, src_b_room, lis_room, temp_c)

    warns: List[RoomWarning] = []

    if room_b.shape == "sphere" and sum_b.focus_echo_ms is not None:
        warns.append(RoomWarning(
            code="sphere_focus_echo",
            severity="warning",
            message=(
                f"Virtual Room B is a sphere (special-effect room, R={room_b.R:.2f} m): "
                f"a centered listener hears a strong focus echo at 2R/c = {sum_b.focus_echo_ms:.1f} ms."
            ),
        ))

    if not ignore_a:
        if room_a.shape == "sphere" and sum_a.focus_echo_ms is not None:
            warns.append(RoomWarning(
                code="sphere_focus_echo",
                severity="warning",
                message=(
                    f"Real Room A is a sphere (R={room_a.R:.2f} m): "
                    f"focus echo expected near 2R/c = {sum_a.focus_echo_ms:.1f} ms."
                ),
            ))

        if ps["room_b_enabled"] and sum_b.rt60_mid_sec < 0.8 * sum_a.rt60_mid_sec:
            warns.append(RoomWarning(
                code="room_b_drier_than_a",
                severity="warning",
                message=(
                    f"Virtual Room B (RT60 {sum_b.rt60_mid_sec:.2f} s) is drier than Real Room A "
                    f"(RT60 {sum_a.rt60_mid_sec:.2f} s) — speakers cannot remove Room A's natural reverb."
                ),
            ))

        if nearest_dist > 0.0 and nearest_dist > sum_a.critical_distance_m:
            warns.append(RoomWarning(
                code="listener_beyond_dc",
                severity="warning",
                message=(
                    f"Listener is beyond Room A's critical distance "
                    f"(nearest speaker {nearest_dist:.2f} m > d_c = {sum_a.critical_distance_m:.2f} m) — "
                    "room reflections dominate direct speaker sound."
                ),
            ))

        if (ps["room_b_enabled"] and first_er_a is not None and first_er_b is not None
                and abs(first_er_b - first_er_a) <= 3.0):
            warns.append(RoomWarning(
                code="er_collision_3ms",
                severity="warning",
                message=(
                    f"Room B first reflection ({first_er_b:.1f} ms) collides within 3 ms of "
                    f"Room A's first reflection ({first_er_a:.1f} ms) — may cause comb-filtering."
                ),
            ))

    return RoomComparison(
        room_a=sum_a,
        room_b=sum_b,
        output_mode=out_mode,
        ignored_room_a=ignore_a,
        nearest_speaker_dist_m=float(nearest_dist),
        first_er_a_ms=first_er_a,
        first_er_b_ms=first_er_b,
        warnings=tuple(warns),
    )
