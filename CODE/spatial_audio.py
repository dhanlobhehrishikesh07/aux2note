"""
spatial_audio.py
3D spatial positioning, trajectory choreography, recorded motion paths, and
real-time-safe binaural / laptop-speaker 3D audio DSP for Live Looper Pro.

Coordinate system (right-handed, listener at origin (0, 0, 0) facing +Y):
    +X = Right,  -X = Left
    +Y = Front,  -Y = Back
    +Z = Up,     -Z = Down

Spherical angles:
    azimuth_deg   : 0 = Front (+Y), +90 = Right (+X), -90 = Left (-X), +/-180 = Rear (-Y)
    elevation_deg : 0 = Ear level, +90 = Directly overhead (+Z), -90 = Below (-Z)
    distance      : meters from listener (0.25 .. 12.0 m)

Designed to scale cleanly to 100+ tracks:
  * Per-track SpatialPanner uses lightweight vectorized NumPy fractional-delay
    ITD + 1-pole head-shadow / pinna filtering with click-free block gliding.
  * Shared SpatialRoomFX bus runs once per block regardless of track count,
    giving convincing distance, rear-field, and height depth on both headphones
    and normal laptop speakers.
"""

import math
import numpy as np
from scipy.signal import lfilter

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #
MOTION_MODES = (
    "static",
    "orbit_cw",
    "orbit_ccw",
    "figure8",
    "pendulum",
    "spiral",
    "bounce",
    "bezier",
    "spline",
    "damped_pendulum",
    "bounce_loss",
    "recorded",
)

MOTION_LABELS = {
    "static": "Static (Manual / Fixed)",
    "orbit_cw": "Orbit Clockwise",
    "orbit_ccw": "Orbit Counter-CW",
    "figure8": "Figure-8 Weave",
    "pendulum": "Pendulum Arc",
    "spiral": "3D Helix Spiral",
    "bounce": "3D Room Bounce",
    "bezier": "Cubic Bezier Curve",
    "spline": "Catmull-Rom Spline",
    "damped_pendulum": "Damped Pendulum",
    "bounce_loss": "Ballistic Bounce (Loss)",
    "recorded": "Recorded Motion Path",
}

LISTENING_MODES = ("headphones", "laptop", "monitors")

LISTENING_LABELS = {
    "headphones": "Headphones (3D Binaural HRTF)",
    "laptop": "Laptop Speakers (Wide 3D)",
    "monitors": "Studio Monitors (Surround Fold)",
}

BULK_PRESETS = (
    ("carousel", "360° Carousel Ring"),
    ("counter_rings", "Counter-Rotating Rings"),
    ("orchestra_dome", "3D Orchestra Dome"),
    ("spiral_galaxy", "3D Spiral Galaxy"),
    ("swarm", "Dynamic 3D Swarm"),
    ("flocking", "3D Boids Flocking"),
    ("enable_all", "Enable 3D (All Tracks)"),
    ("disable_all", "Disable 3D (All Tracks)"),
)

MIN_DIST = 0.25
MAX_DIST = 12.0
HEAD_RADIUS_M = 0.0875
SPEED_OF_SOUND = 343.0
DEFAULT_STAGE_RADIUS = 5.0


# --------------------------------------------------------------------------- #
# Coordinate helpers
# --------------------------------------------------------------------------- #
def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def wrap_deg(deg):
    """Wrap angle to (-180, 180]."""
    d = (float(deg) + 180.0) % 360.0 - 180.0
    return 180.0 if d == -180.0 else d


def spherical_to_cartesian(azimuth_deg, elevation_deg, distance):
    """(az_deg, el_deg, dist) -> (x, y, z) in meters."""
    az = math.radians(float(azimuth_deg))
    el = math.radians(clamp(float(elevation_deg), -89.9, 89.9))
    d = max(MIN_DIST, float(distance))
    h = d * math.cos(el)
    x = h * math.sin(az)
    y = h * math.cos(az)
    z = d * math.sin(el)
    return x, y, z


def cartesian_to_spherical(x, y, z):
    """(x, y, z) -> (azimuth_deg, elevation_deg, distance)."""
    x, y, z = float(x), float(y), float(z)
    d = math.sqrt(x * x + y * y + z * z)
    if d < 1e-6:
        return 0.0, 0.0, MIN_DIST
    az = math.degrees(math.atan2(x, y))
    el = math.degrees(math.asin(clamp(z / d, -1.0, 1.0)))
    return wrap_deg(az), el, max(MIN_DIST, d)


def rotate_xy(x, y, angle_deg):
    """Rotate (x, y) clockwise in top-down view (increasing azimuth) by angle_deg."""
    if abs(angle_deg) < 1e-9:
        return x, y
    rad = math.radians(float(angle_deg))
    c, s = math.cos(rad), math.sin(rad)
    return x * c + y * s, -x * s + y * c


def cartesian_to_adm(x, y, z, stage_radius=DEFAULT_STAGE_RADIUS):
    """Map meters (x, y, z) into Dolby Atmos ADM Cartesian cube [-1, +1]."""
    r = max(0.5, float(stage_radius))
    return (
        clamp(x / r, -1.0, 1.0),
        clamp(y / r, -1.0, 1.0),
        clamp(z / r, -1.0, 1.0),
    )


# --------------------------------------------------------------------------- #
# Per-track 3D SpatialConfig
# --------------------------------------------------------------------------- #
class SpatialConfig:
    """Per-track 3D position, automated trajectory, manual rotation, and
    recorded motion keyframes. Pure Python / plain numbers: safe to read
    from the audio callback without locks."""

    def __init__(self):
        self.enabled = False
        self.mode = "orbit_cw"

        # Base spherical position (used by static mode and as center/base)
        self.azimuth_deg = 0.0
        self.elevation_deg = 0.0
        self.distance = 2.5

        # Manual rotation/revolution offset (always applied on top of any mode)
        self.manual_angle_deg = 0.0

        # Automated motion parameters
        self.speed_rpm = 4.0            # revolutions per minute (-60..60)
        self.phase_deg = 0.0            # starting phase (degrees)
        self.orbit_radius = 2.5         # meters (0.25..12.0)
        self.orbit_eccentricity = 0.0   # 0 = circular, up to 0.75 = elliptical
        self.orbit_tilt_deg = 0.0       # tilt of orbital plane (-75..+75 deg)
        self.height_amp = 0.4           # vertical wave amplitude (meters, 0..5)
        self.height_freq_hz = 0.12      # vertical oscillation Hz

        # Spatial acoustics / object width
        self.room_send = 0.28           # 0..1 send to shared 3D early reflections
        self.spread = 0.0               # 0..1 object divergence

        # Phase 5: Source physics & extra motion parameters
        self.facing_mode = "listener"          # "listener" | "velocity" | "custom"
        self.custom_facing = (0.0, -1.0, 0.0)
        self.directivity_a_override = None     # None -> use Parameter Registry directivity_a
        self.width_deg_override = None         # None -> use Parameter Registry width_deg
        self.control_points = ()               # optional tuple of (x, y, z) for bezier / spline
        self.damping_zeta = 0.12               # damped_pendulum damping ratio
        self.restitution = 0.72                # bounce_loss energy restitution coefficient

        # Recorded path: immutable tuple of (t_sec, x, y, z) for lock-free reads
        self.path_loop = True
        self._recorded_path = ()

    @property
    def recorded_path(self):
        return self._recorded_path

    @recorded_path.setter
    def recorded_path(self, pts):
        if not pts:
            self._recorded_path = ()
            return
        cleaned = []
        for p in pts:
            if len(p) >= 4:
                cleaned.append((float(p[0]), float(p[1]), float(p[2]), float(p[3])))
        cleaned.sort(key=lambda item: item[0])
        self._recorded_path = tuple(cleaned)

    def set_position_cartesian(self, x, y, z):
        """Move base static/orbit coordinates from a 3D viewport drag."""
        az, el, dist = cartesian_to_spherical(x, y, z)
        self.azimuth_deg = az
        self.elevation_deg = clamp(el, -85.0, 85.0)
        self.distance = clamp(dist, MIN_DIST, MAX_DIST)
        horiz = math.hypot(x, y)
        if horiz >= MIN_DIST:
            self.orbit_radius = clamp(horiz, MIN_DIST, 8.0)

    def record_point(self, t_sec, x, y, z, min_dt=0.025):
        """Append or overwrite a recorded motion keyframe at timeline second t_sec."""
        t = max(0.0, float(t_sec))
        pt = (t, float(x), float(y), float(z))
        cur = list(self._recorded_path)
        if not cur:
            self._recorded_path = (pt,)
            return
        if t < cur[-1][0] - 0.5:
            cur = [p for p in cur if p[0] < t - 1e-4]
        elif cur and abs(t - cur[-1][0]) < min_dt:
            cur[-1] = pt
            self._recorded_path = tuple(cur)
            return
        cur.append(pt)
        cur.sort(key=lambda item: item[0])
        self._recorded_path = tuple(cur)

    def clear_recorded_path(self):
        self._recorded_path = ()

    def _eval_recorded(self, t_sec):
        pts = self._recorded_path
        if not pts:
            return spherical_to_cartesian(self.azimuth_deg, self.elevation_deg, self.distance)
        if len(pts) == 1:
            return pts[0][1], pts[0][2], pts[0][3]
        t0, t1 = pts[0][0], pts[-1][0]
        span = t1 - t0
        if span <= 1e-6:
            return pts[-1][1], pts[-1][2], pts[-1][3]
        t = float(t_sec)
        if self.path_loop and t > t1:
            t = t0 + ((t - t0) % span)
        if t <= t0:
            return pts[0][1], pts[0][2], pts[0][3]
        if t >= t1:
            return pts[-1][1], pts[-1][2], pts[-1][3]
        lo, hi = 0, len(pts) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if pts[mid][0] <= t:
                lo = mid
            else:
                hi = mid
        a, b = pts[lo], pts[hi]
        dt = max(b[0] - a[0], 1e-9)
        u = (t - a[0]) / dt
        return (
            a[1] + (b[1] - a[1]) * u,
            a[2] + (b[2] - a[2]) * u,
            a[3] + (b[3] - a[3]) * u,
        )

    def evaluate(self, t_sec, master_rot_deg=0.0):
        """Evaluate 3D position at timeline second `t_sec`.
        Returns (x, y, z, azimuth_deg, elevation_deg, distance)."""
        t = max(0.0, float(t_sec))
        mode = self.mode
        omega = 2.0 * math.pi * (float(self.speed_rpm) / 60.0)
        phi0 = math.radians(float(self.phase_deg) + float(self.azimuth_deg))
        radius = clamp(float(self.orbit_radius), MIN_DIST, MAX_DIST)
        ecc = clamp(float(self.orbit_eccentricity), 0.0, 0.75)
        tilt = math.radians(clamp(float(self.orbit_tilt_deg), -75.0, 75.0))
        base_z = float(self.distance) * math.sin(math.radians(clamp(float(self.elevation_deg), -85.0, 85.0)))
        h_amp = max(0.0, float(self.height_amp))
        h_wave = h_amp * math.sin(2.0 * math.pi * float(self.height_freq_hz) * t + math.radians(float(self.phase_deg)))

        if mode == "recorded" and self._recorded_path:
            x, y, z = self._eval_recorded(t)
        elif mode == "static" or (mode == "recorded" and not self._recorded_path):
            x, y, z = spherical_to_cartesian(self.azimuth_deg, self.elevation_deg, self.distance)
        elif mode in ("orbit_cw", "orbit_ccw"):
            direction = 1.0 if mode == "orbit_cw" else -1.0
            theta = phi0 + direction * omega * t
            rx = radius
            ry = radius * (1.0 - ecc)
            x0 = rx * math.sin(theta)
            y0 = ry * math.cos(theta)
            y = y0 * math.cos(tilt)
            z = base_z + y0 * math.sin(tilt) + h_wave
            x = x0
        elif mode == "figure8":
            theta = phi0 + omega * t
            x = radius * math.sin(theta)
            y = radius * 0.75 * math.sin(2.0 * theta) * math.cos(tilt)
            z = base_z + radius * 0.4 * math.sin(2.0 * theta) * math.sin(tilt) + h_wave
        elif mode == "pendulum":
            swing = math.radians(110.0) * math.sin(omega * t + math.radians(float(self.phase_deg)))
            az = math.radians(float(self.azimuth_deg)) + swing
            el = math.radians(clamp(float(self.elevation_deg), -80.0, 80.0)) + tilt * 0.5 * math.cos(omega * t)
            x = radius * math.cos(el) * math.sin(az)
            y = radius * math.cos(el) * math.cos(az)
            z = radius * math.sin(el) + h_wave * 0.5
        elif mode == "spiral":
            theta = phi0 + omega * t
            breathe = 0.65 + 0.35 * math.sin(0.5 * omega * t + math.radians(float(self.phase_deg)))
            r_now = max(MIN_DIST, radius * breathe)
            x = r_now * math.sin(theta)
            y = r_now * math.cos(theta)
            z = base_z + max(h_amp, 1.2) * math.sin(0.35 * omega * t + math.radians(float(self.phase_deg)))
        elif mode == "bounce":
            ph = float(self.phase_deg) / 360.0
            f = max(0.01, abs(float(self.speed_rpm)) / 60.0)
            def _tri(u):
                return 2.0 * abs(2.0 * (u - math.floor(u + 0.5))) - 1.0
            x = radius * _tri(f * t + ph)
            y = radius * _tri(f * 0.73 * t + ph + 0.25)
            z = base_z + max(h_amp, 0.8) * _tri(f * 0.51 * t + ph + 0.5)
        elif mode == "bezier":
            from spatial_source import eval_bezier_motion
            period = (60.0 / abs(float(self.speed_rpm))) if abs(float(self.speed_rpm)) > 0.05 else 8.0
            kin = eval_bezier_motion(t, control_points=self.control_points or None,
                                     period_sec=period, loop=self.path_loop)
            x, y, z = kin.position
        elif mode == "spline":
            from spatial_source import eval_spline_motion
            period = (60.0 / abs(float(self.speed_rpm))) if abs(float(self.speed_rpm)) > 0.05 else 10.0
            kin = eval_spline_motion(t, control_points=self.control_points or None,
                                     period_sec=period, loop=self.path_loop)
            x, y, z = kin.position
        elif mode == "damped_pendulum":
            from spatial_source import eval_damped_pendulum_motion
            f_hz = max(0.02, abs(float(self.speed_rpm)) / 60.0)
            kin = eval_damped_pendulum_motion(
                t, azimuth_deg=self.azimuth_deg, elevation_deg=self.elevation_deg,
                radius_m=radius, swing_deg=95.0, freq_hz=f_hz,
                damping_zeta=self.damping_zeta, phase_deg=self.phase_deg,
            )
            x, y, z = kin.position
        elif mode == "bounce_loss":
            from spatial_source import eval_bounce_loss_motion
            sx, sy, sz = spherical_to_cartesian(self.azimuth_deg, max(15.0, self.elevation_deg), radius)
            kin = eval_bounce_loss_motion(
                t, start_pos=(sx, sy, max(1.5, sz + max(h_amp, 1.5))),
                initial_vel=(0.9 * math.cos(phi0), -0.9 * math.sin(phi0), 0.0),
                restitution=self.restitution, bounds_xy=max(2.0, radius),
            )
            x, y, z = kin.position
        else:
            x, y, z = spherical_to_cartesian(self.azimuth_deg, self.elevation_deg, self.distance)

        total_rot = float(self.manual_angle_deg) + float(master_rot_deg)
        if abs(total_rot) > 1e-9:
            x, y = rotate_xy(x, y, total_rot)

        az_deg, el_deg, dist = cartesian_to_spherical(x, y, z)
        return x, y, z, az_deg, el_deg, dist

    def evaluate_kinematics(self, t_sec, master_rot_deg=0.0,
                            listener_pos=(0.0, 0.0, 0.0), dt=1e-3,
                            facing_mode=None, custom_facing=None):
        """Return SourceKinematics(position, velocity, facing, az, el, dist)
        by wrapping `self.evaluate(...)` with central-difference velocity dp/dt."""
        from spatial_scene import evaluate_source_kinematics
        fm = self.facing_mode if facing_mode is None else facing_mode
        cf = self.custom_facing if custom_facing is None else custom_facing
        return evaluate_source_kinematics(
            self, t_sec, master_rot_deg=master_rot_deg,
            listener_pos=listener_pos, dt=dt,
            facing_mode=fm, custom_facing=cf,
        )

    def sample_trail(self, t_now, duration=12.0, steps=64, master_rot_deg=0.0):
        """Sample (x, y, z) trajectory points for UI trail drawing."""
        if self.mode == "recorded" and self._recorded_path:
            pts = self._recorded_path
            stride = max(1, len(pts) // max(steps, 1))
            out = []
            tot_rot = float(self.manual_angle_deg) + float(master_rot_deg)
            for p in pts[::stride]:
                x, y, z = p[1], p[2], p[3]
                if abs(tot_rot) > 1e-9:
                    x, y = rotate_xy(x, y, tot_rot)
                out.append((x, y, z))
            return out
        if self.mode == "static":
            return []
        rpm = abs(float(self.speed_rpm))
        period = (60.0 / rpm) if rpm > 0.05 else duration
        span = min(max(period, 2.0), 30.0)
        out = []
        for i in range(steps + 1):
            ti = float(t_now) + span * (i / float(steps))
            x, y, z, _, _, _ = self.evaluate(ti, master_rot_deg=master_rot_deg)
            out.append((x, y, z))
        return out

    def to_dict(self):
        return {
            "enabled": bool(self.enabled),
            "mode": str(self.mode),
            "azimuth_deg": round(float(self.azimuth_deg), 3),
            "elevation_deg": round(float(self.elevation_deg), 3),
            "distance": round(float(self.distance), 3),
            "manual_angle_deg": round(float(self.manual_angle_deg), 3),
            "speed_rpm": round(float(self.speed_rpm), 3),
            "phase_deg": round(float(self.phase_deg), 3),
            "orbit_radius": round(float(self.orbit_radius), 3),
            "orbit_eccentricity": round(float(self.orbit_eccentricity), 3),
            "orbit_tilt_deg": round(float(self.orbit_tilt_deg), 3),
            "height_amp": round(float(self.height_amp), 3),
            "height_freq_hz": round(float(self.height_freq_hz), 4),
            "room_send": round(float(self.room_send), 3),
            "spread": round(float(self.spread), 3),
            "facing_mode": str(self.facing_mode),
            "custom_facing": [round(float(v), 4) for v in self.custom_facing],
            "directivity_a_override": None if self.directivity_a_override is None else round(float(self.directivity_a_override), 4),
            "width_deg_override": None if self.width_deg_override is None else round(float(self.width_deg_override), 3),
            "control_points": [[round(float(v), 4) for v in pt] for pt in self.control_points],
            "damping_zeta": round(float(self.damping_zeta), 4),
            "restitution": round(float(self.restitution), 4),
            "path_loop": bool(self.path_loop),
            "recorded_path": [[round(p[0], 4), round(p[1], 4), round(p[2], 4), round(p[3], 4)]
                              for p in self._recorded_path],
        }

    def from_dict(self, d):
        if not isinstance(d, dict):
            return
        self.enabled = bool(d.get("enabled", self.enabled))
        mode = str(d.get("mode", self.mode))
        self.mode = mode if mode in MOTION_MODES else "static"
        self.azimuth_deg = float(d.get("azimuth_deg", self.azimuth_deg))
        self.elevation_deg = clamp(float(d.get("elevation_deg", self.elevation_deg)), -89.0, 89.0)
        self.distance = clamp(float(d.get("distance", self.distance)), MIN_DIST, MAX_DIST)
        self.manual_angle_deg = float(d.get("manual_angle_deg", self.manual_angle_deg))
        self.speed_rpm = clamp(float(d.get("speed_rpm", self.speed_rpm)), -60.0, 60.0)
        self.phase_deg = float(d.get("phase_deg", self.phase_deg))
        self.orbit_radius = clamp(float(d.get("orbit_radius", self.orbit_radius)), MIN_DIST, MAX_DIST)
        self.orbit_eccentricity = clamp(float(d.get("orbit_eccentricity", self.orbit_eccentricity)), 0.0, 0.75)
        self.orbit_tilt_deg = clamp(float(d.get("orbit_tilt_deg", self.orbit_tilt_deg)), -75.0, 75.0)
        self.height_amp = clamp(float(d.get("height_amp", self.height_amp)), 0.0, 5.0)
        self.height_freq_hz = clamp(float(d.get("height_freq_hz", self.height_freq_hz)), 0.0, 5.0)
        self.room_send = clamp(float(d.get("room_send", self.room_send)), 0.0, 1.0)
        self.spread = clamp(float(d.get("spread", self.spread)), 0.0, 1.0)
        self.path_loop = bool(d.get("path_loop", self.path_loop))
        if "facing_mode" in d and d["facing_mode"] in ("listener", "velocity", "custom"):
            self.facing_mode = str(d["facing_mode"])
        if isinstance(d.get("custom_facing"), (list, tuple)) and len(d["custom_facing"]) == 3:
            self.custom_facing = tuple(float(v) for v in d["custom_facing"])
        if "directivity_a_override" in d:
            v = d["directivity_a_override"]
            self.directivity_a_override = None if v is None else clamp(float(v), 0.0, 1.0)
        if "width_deg_override" in d:
            v = d["width_deg_override"]
            self.width_deg_override = None if v is None else clamp(float(v), 0.0, 120.0)
        if isinstance(d.get("control_points"), (list, tuple)):
            self.control_points = tuple(tuple(float(c) for c in pt[:3]) for pt in d["control_points"] if len(pt) >= 3)
        if "damping_zeta" in d:
            self.damping_zeta = clamp(float(d["damping_zeta"]), 0.0, 0.98)
        if "restitution" in d:
            self.restitution = clamp(float(d["restitution"]), 0.05, 0.99)
        if "recorded_path" in d:
            self.recorded_path = d.get("recorded_path") or []

    def clone(self):
        c = SpatialConfig()
        c.from_dict(self.to_dict())
        return c


# --------------------------------------------------------------------------- #
# Project-wide 3D SpatialScene
# --------------------------------------------------------------------------- #
class SpatialScene:
    """Global 3D stage settings stored on AudioEngine and saved in .llproj."""

    def __init__(self):
        self.enabled = True
        self.listening_mode = "headphones"     # headphones | laptop | monitors
        self.master_rotation_deg = 0.0         # manual global stage rotation
        self.master_spin_rpm = 0.0             # global auto-revolution RPM
        self.room_wet = 0.24                   # 0..1 shared 3D room reflection bus
        self.room_size = 0.55                  # 0.1..1.0
        self.stage_radius = DEFAULT_STAGE_RADIUS

    def effective_rotation_deg(self, t_sec):
        return float(self.master_rotation_deg) + float(self.master_spin_rpm) * 6.0 * float(t_sec)

    def to_dict(self):
        return {
            "enabled": bool(self.enabled),
            "listening_mode": str(self.listening_mode),
            "master_rotation_deg": round(float(self.master_rotation_deg), 3),
            "master_spin_rpm": round(float(self.master_spin_rpm), 3),
            "room_wet": round(float(self.room_wet), 3),
            "room_size": round(float(self.room_size), 3),
            "stage_radius": round(float(self.stage_radius), 3),
        }

    def from_dict(self, d):
        if not isinstance(d, dict):
            return
        self.enabled = bool(d.get("enabled", self.enabled))
        lm = str(d.get("listening_mode", self.listening_mode))
        self.listening_mode = lm if lm in LISTENING_MODES else "headphones"
        self.master_rotation_deg = float(d.get("master_rotation_deg", self.master_rotation_deg))
        self.master_spin_rpm = clamp(float(d.get("master_spin_rpm", self.master_spin_rpm)), -30.0, 30.0)
        self.room_wet = clamp(float(d.get("room_wet", self.room_wet)), 0.0, 1.0)
        self.room_size = clamp(float(d.get("room_size", self.room_size)), 0.1, 1.0)
        self.stage_radius = clamp(float(d.get("stage_radius", self.stage_radius)), 1.0, 20.0)

    def clone(self):
        s = SpatialScene()
        s.from_dict(self.to_dict())
        return s


# --------------------------------------------------------------------------- #
# Bulk 100-instrument choreography presets
# --------------------------------------------------------------------------- #
def apply_bulk_preset(tracks, preset_key):
    """Apply a 3D spatial choreography preset across all tracks (1 to 100+)."""
    n = len(tracks)
    if n == 0:
        return

    if preset_key == "enable_all":
        for t in tracks:
            t.spatial.enabled = True
        return
    if preset_key == "disable_all":
        for t in tracks:
            t.spatial.enabled = False
        return
    if preset_key == "flocking":
        from spatial_source import generate_flocking_paths
        paths = generate_flocking_paths(n, duration_sec=16.0, dt_sec=0.1, stage_radius=3.6, seed=7)
        for t, path_pts in zip(tracks, paths):
            sp = t.spatial
            sp.enabled = True
            sp.mode = "recorded"
            sp.facing_mode = "velocity"
            sp.path_loop = True
            sp.recorded_path = path_pts
            sp.room_send = 0.28
        return

    golden_angle = 137.50776405003785
    for i, t in enumerate(tracks):
        sp = t.spatial
        sp.enabled = True
        frac = i / float(max(n, 1))

        if preset_key == "carousel":
            sp.mode = "orbit_cw"
            sp.azimuth_deg = wrap_deg(360.0 * frac)
            sp.phase_deg = 0.0
            sp.orbit_radius = 2.6 + 0.4 * math.sin(i * 1.7)
            sp.distance = sp.orbit_radius
            sp.elevation_deg = 12.0 * math.sin(2.0 * math.pi * frac * 3.0)
            sp.speed_rpm = 3.5
            sp.orbit_tilt_deg = 10.0 * math.cos(2.0 * math.pi * frac)
            sp.height_amp = 0.35
            sp.height_freq_hz = 0.12
            sp.room_send = 0.25

        elif preset_key == "counter_rings":
            inner = (i % 2 == 0)
            ring_idx = i // 2
            ring_n = max(1, (n + (1 if inner else 0)) // 2)
            sp.mode = "orbit_cw" if inner else "orbit_ccw"
            sp.azimuth_deg = wrap_deg(360.0 * (ring_idx / float(ring_n)))
            sp.phase_deg = 0.0
            sp.orbit_radius = 2.0 if inner else 3.6
            sp.distance = sp.orbit_radius
            sp.elevation_deg = -4.0 if inner else 28.0
            sp.speed_rpm = 4.5 if inner else 2.8
            sp.orbit_tilt_deg = 8.0 if inner else -18.0
            sp.height_amp = 0.25 if inner else 0.55
            sp.height_freq_hz = 0.14 if inner else 0.09
            sp.room_send = 0.20 if inner else 0.38

        elif preset_key == "orchestra_dome":
            az = wrap_deg(i * golden_angle)
            el = 65.0 * (1.0 - math.sqrt(max(0.0, 1.0 - frac * 0.92)))
            rad = 2.2 + 2.2 * (0.3 + 0.7 * (1.0 - el / 70.0))
            sp.mode = "pendulum"
            sp.azimuth_deg = az
            sp.elevation_deg = el
            sp.distance = rad
            sp.orbit_radius = rad
            sp.phase_deg = wrap_deg(i * 29.0)
            sp.speed_rpm = 1.2 + 0.8 * ((i % 5) / 4.0)
            sp.orbit_tilt_deg = 12.0 * ((i % 3) - 1)
            sp.height_amp = 0.2
            sp.height_freq_hz = 0.08
            sp.room_send = 0.30

        elif preset_key == "spiral_galaxy":
            arm = i % 3
            sp.mode = "spiral"
            sp.azimuth_deg = wrap_deg(arm * 120.0 + frac * 540.0)
            sp.phase_deg = wrap_deg(i * 24.0)
            sp.orbit_radius = 1.4 + 3.2 * frac
            sp.distance = sp.orbit_radius
            sp.elevation_deg = -10.0 + 50.0 * frac
            sp.speed_rpm = 6.0 - 3.5 * frac
            sp.orbit_tilt_deg = 20.0 * (arm - 1)
            sp.height_amp = 0.9
            sp.height_freq_hz = 0.15
            sp.room_send = 0.22 + 0.25 * frac

        elif preset_key == "swarm":
            modes = ("orbit_cw", "orbit_ccw", "figure8", "spiral", "pendulum")
            sp.mode = modes[i % len(modes)]
            sp.azimuth_deg = wrap_deg(i * golden_angle)
            sp.phase_deg = wrap_deg(i * 47.0)
            sp.orbit_radius = 1.6 + 2.8 * ((i * 37) % 100) / 100.0
            sp.distance = sp.orbit_radius
            sp.elevation_deg = -15.0 + 65.0 * (((i * 53) % 100) / 100.0)
            sp.speed_rpm = 1.8 + 5.5 * (((i * 19) % 100) / 100.0)
            sp.orbit_tilt_deg = -35.0 + 70.0 * (((i * 29) % 100) / 100.0)
            sp.height_amp = 0.3 + 0.9 * (((i * 41) % 100) / 100.0)
            sp.height_freq_hz = 0.08 + 0.18 * (((i * 13) % 100) / 100.0)
            sp.room_send = 0.28


# --------------------------------------------------------------------------- #
# Real-time-safe 3D Binaural / Laptop Speaker Panner
# --------------------------------------------------------------------------- #
class SpatialPanner:
    """Per-track stateful 3D binaural & laptop-speaker spatializer.

    Uses:
      * Woodworth spherical-head ITD via fractional linear delay interpolation
      * Frequency-dependent head-shadowing one-pole low-pass on contralateral ear
      * Front/back pinna darkening & overhead elevation presence cues
      * Inverse-distance rolloff + air absorption
      * Laptop-speaker wide-field cross-talk-enhanced mode so normal laptop
        speakers deliver unmistakable 3D revolving motion.
    """

    MAX_DELAY_SAMPLES = 96     # ~2.0 ms at 48 kHz (ample for Woodworth ITD)

    def __init__(self, sample_rate=48000):
        self.sample_rate = float(sample_rate)
        self._hist = np.zeros(self.MAX_DELAY_SAMPLES, dtype=np.float32)
        self._lpf_l = 0.0
        self._lpf_r = 0.0
        self._air_z = 0.0
        self._el_z = 0.0
        self._prev_gl = None
        self._prev_gr = None
        self._prev_dl = None
        self._prev_dr = None
        self._prev_room = None
        self._idx_n = 0
        self._idx_arr = None
        self._ramp_arr = None

    def reset(self):
        self._hist.fill(0.0)
        self._lpf_l = 0.0
        self._lpf_r = 0.0
        self._air_z = 0.0
        self._el_z = 0.0
        self._prev_gl = None
        self._prev_gr = None
        self._prev_dl = None
        self._prev_dr = None
        self._prev_room = None

    def _ensure_idx(self, n):
        if n != self._idx_n:
            self._idx_arr = np.arange(n, dtype=np.float32)
            self._ramp_arr = np.linspace(0.0, 1.0, n, dtype=np.float32)
            self._idx_n = n

    @staticmethod
    def _one_pole_alpha(cutoff_hz, sr):
        fc = clamp(float(cutoff_hz), 180.0, sr * 0.45)
        return float(math.exp(-2.0 * math.pi * fc / sr))

    def _read_frac_delay(self, buf, n, d0, d1):
        """Read `n` samples from `buf` (length MAX_DELAY_SAMPLES + n) with delay
        linearly gliding from `d0` to `d1` samples. Zero Python loops."""
        M = self.MAX_DELAY_SAMPLES
        d0 = clamp(float(d0), 0.0, float(M - 2))
        d1 = clamp(float(d1), 0.0, float(M - 2))
        if abs(d0 - d1) < 1e-4:
            if d0 < 1e-4:
                return buf[M:M + n]
            pos = (M - d0) + self._idx_arr
        else:
            d = d0 + (d1 - d0) * self._ramp_arr
            pos = (M + self._idx_arr) - d
        max_idx = len(buf) - 1
        i0 = np.clip(pos.astype(np.int32), 0, max_idx)
        i1 = np.minimum(i0 + 1, max_idx)
        frac = np.clip(pos - i0, 0.0, 1.0)
        return buf[i0] * (1.0 - frac) + buf[i1] * frac

    def process(self, mono, az_deg, el_deg, dist, listening_mode="headphones",
                room_send=0.25, spread=0.0):
        """Process one mono float32 block -> (left, right, room_l, room_r)."""
        n = len(mono)
        if n == 0:
            z = np.zeros(0, dtype=np.float32)
            return z, z, z, z

        self._ensure_idx(n)
        sr = self.sample_rate
        az_rad = math.radians(wrap_deg(az_deg))
        el_rad = math.radians(clamp(el_deg, -89.0, 89.0))
        dist = max(MIN_DIST, float(dist))
        spread = clamp(float(spread), 0.0, 1.0)

        cos_el = math.cos(el_rad)
        sin_el = math.sin(el_rad)
        lat = math.sin(az_rad) * cos_el
        front = math.cos(az_rad) * cos_el

        lat_eff = lat * (1.0 - 0.65 * spread)
        dist_gain = 1.0 / (1.0 + 0.34 * max(0.0, dist - 0.9))
        rear_factor = 1.0 - 0.16 * max(0.0, -front)
        base_gain = dist_gain * rear_factor

        air_fc = 18000.0 / (1.0 + 0.28 * max(0.0, dist - 1.0))
        if front < 0.0:
            rear_amt = -front
            air_fc = min(air_fc, 12000.0 - 8200.0 * rear_amt)
        if air_fc < sr * 0.40:
            a_air = self._one_pole_alpha(air_fc, sr)
            src, zf = lfilter([1.0 - a_air], [1.0, -a_air], mono, zi=[self._air_z])
            self._air_z = float(zf[0]) if abs(float(zf[0])) > 1e-30 else 0.0
            src = src.astype(np.float32)
        else:
            src = mono
            self._air_z *= 0.5

        if abs(sin_el) > 0.05:
            a_el = self._one_pole_alpha(2800.0, sr)
            lp_el, zf_el = lfilter([1.0 - a_el], [1.0, -a_el], src, zi=[self._el_z])
            self._el_z = float(zf_el[0]) if abs(float(zf_el[0])) > 1e-30 else 0.0
            hp_el = src - lp_el.astype(np.float32)
            shelf_amt = 0.42 * sin_el if sin_el > 0.0 else 0.28 * sin_el
            src = (src + hp_el * shelf_amt).astype(np.float32)

        M = self.MAX_DELAY_SAMPLES
        buf = np.empty(M + n, dtype=np.float32)
        buf[:M] = self._hist
        buf[M:] = src
        if n >= M:
            self._hist[:] = src[n - M:]
        else:
            self._hist[:M - n] = self._hist[n:]
            self._hist[M - n:] = src

        theta = math.asin(clamp(abs(lat_eff), 0.0, 1.0))
        if listening_mode == "headphones":
            itd_sec = (HEAD_RADIUS_M / SPEED_OF_SOUND) * (math.sin(theta) + theta)
            itd_samp = itd_sec * sr
            pan_ang = (lat_eff + 1.0) * 0.25 * math.pi
            gl_t = base_gain * (math.cos(pan_ang) * 1.18)
            gr_t = base_gain * (math.sin(pan_ang) * 1.18)
            shadow_fc = 16000.0 - 14600.0 * (abs(lat_eff) ** 1.15)
        elif listening_mode == "laptop":
            itd_samp = 0.00024 * sr * abs(lat_eff)
            p_side = math.copysign(abs(lat_eff) ** 0.82, lat_eff)
            pan_ang = (p_side + 1.0) * 0.25 * math.pi
            gl_t = base_gain * (math.cos(pan_ang) * 1.25)
            gr_t = base_gain * (math.sin(pan_ang) * 1.25)
            shadow_fc = 16000.0 - 11500.0 * abs(lat_eff)
        else:  # monitors
            itd_samp = 0.00018 * sr * abs(lat_eff)
            pan_ang = (lat_eff + 1.0) * 0.25 * math.pi
            gl_t = base_gain * (math.cos(pan_ang) * 1.12)
            gr_t = base_gain * (math.sin(pan_ang) * 1.12)
            shadow_fc = 16000.0 - 8000.0 * abs(lat_eff)

        if lat_eff >= 0.0:
            dl_t, dr_t = itd_samp, 0.0
        else:
            dl_t, dr_t = 0.0, itd_samp

        room_t = clamp(float(room_send), 0.0, 1.0) * (
            0.35 + 0.14 * min(dist, 8.0) + 0.28 * max(0.0, -front)
        )
        room_t = min(room_t, 1.2)

        if self._prev_gl is None:
            self._prev_gl, self._prev_gr = gl_t, gr_t
            self._prev_dl, self._prev_dr = dl_t, dr_t
            self._prev_room = room_t

        sig_l = self._read_frac_delay(buf, n, self._prev_dl, dl_t)
        sig_r = self._read_frac_delay(buf, n, self._prev_dr, dr_t)

        if abs(lat_eff) > 0.08 and shadow_fc < sr * 0.40:
            a_sh = self._one_pole_alpha(shadow_fc, sr)
            if lat_eff > 0.0:
                yl, zfl = lfilter([1.0 - a_sh], [1.0, -a_sh], sig_l, zi=[self._lpf_l])
                self._lpf_l = float(zfl[0]) if abs(float(zfl[0])) > 1e-30 else 0.0
                sig_l = yl.astype(np.float32)
                self._lpf_r = float(sig_r[-1])
            else:
                yr, zfr = lfilter([1.0 - a_sh], [1.0, -a_sh], sig_r, zi=[self._lpf_r])
                self._lpf_r = float(zfr[0]) if abs(float(zfr[0])) > 1e-30 else 0.0
                sig_r = yr.astype(np.float32)
                self._lpf_l = float(sig_l[-1])
        else:
            self._lpf_l = float(sig_l[-1])
            self._lpf_r = float(sig_r[-1])

        ramp = self._ramp_arr
        gl = self._prev_gl + (gl_t - self._prev_gl) * ramp
        gr = self._prev_gr + (gr_t - self._prev_gr) * ramp
        rm = self._prev_room + (room_t - self._prev_room) * ramp

        out_l = (sig_l * gl).astype(np.float32)
        out_r = (sig_r * gr).astype(np.float32)

        if listening_mode == "laptop" and abs(lat_eff) > 0.12:
            xtc = 0.19 * abs(lat_eff)
            xtc_d = max(1.0, 0.00022 * sr)
            if lat_eff > 0.0:
                cancel = self._read_frac_delay(buf, n, xtc_d, xtc_d) * (gr * xtc)
                out_l = (out_l - cancel).astype(np.float32)
            else:
                cancel = self._read_frac_delay(buf, n, xtc_d, xtc_d) * (gl * xtc)
                out_r = (out_r - cancel).astype(np.float32)

        room_l = (src * rm * (0.65 - 0.25 * lat_eff)).astype(np.float32)
        room_r = (src * rm * (0.65 + 0.25 * lat_eff)).astype(np.float32)

        self._prev_gl, self._prev_gr = gl_t, gr_t
        self._prev_dl, self._prev_dr = dl_t, dr_t
        self._prev_room = room_t
        return out_l, out_r, room_l, room_r


# --------------------------------------------------------------------------- #
# Shared 3D Spatial Room Bus (O(1) cost even for 100 tracks!)
# --------------------------------------------------------------------------- #
class SpatialRoomFX:
    """Lightweight stereo early-reflection & spatial air bus shared across all
    3D tracks. Runs once per audio block regardless of track count."""

    TAPS_L = ((7.3, 0.36), (13.9, 0.27), (21.1, 0.21), (31.7, 0.16), (43.3, 0.11))
    TAPS_R = ((9.1, 0.36), (16.3, 0.27), (24.7, 0.21), (35.3, 0.16), (47.9, 0.11))

    def __init__(self, sample_rate=48000):
        self.sample_rate = float(sample_rate)
        self._max_len = int(0.14 * self.sample_rate) + 4096
        self._buf_l = np.zeros(self._max_len, dtype=np.float32)
        self._buf_r = np.zeros(self._max_len, dtype=np.float32)
        self._w = 0
        self._lp_l = 0.0
        self._lp_r = 0.0

    def reset(self):
        self._buf_l.fill(0.0)
        self._buf_r.fill(0.0)
        self._w = 0
        self._lp_l = 0.0
        self._lp_r = 0.0

    def _circ_write(self, buf, start, data):
        blen = len(buf)
        n = len(data)
        end = start + n
        if end <= blen:
            buf[start:end] = data
        else:
            k = blen - start
            buf[start:] = data[:k]
            buf[:n - k] = data[k:]

    def _circ_read(self, buf, start, n):
        blen = len(buf)
        start = start % blen
        end = start + n
        if end <= blen:
            return buf[start:end]
        k = blen - start
        out = np.empty(n, dtype=np.float32)
        out[:k] = buf[start:]
        out[k:] = buf[:n - k]
        return out

    def process(self, in_l, in_r, wet=0.24, room_size=0.55):
        """Process stereo room send -> stereo early-reflection return."""
        n = len(in_l)
        if n == 0 or wet <= 1e-4:
            return np.zeros(n, dtype=np.float32), np.zeros(n, dtype=np.float32)

        sr = self.sample_rate
        size_scale = 0.55 + 0.90 * clamp(float(room_size), 0.1, 1.0)
        blen = self._max_len
        w = self._w

        a = float(math.exp(-2.0 * math.pi * 5500.0 / sr))
        dl, zl = lfilter([1.0 - a], [1.0, -a], in_l, zi=[self._lp_l])
        dr, zr = lfilter([1.0 - a], [1.0, -a], in_r, zi=[self._lp_r])
        self._lp_l = float(zl[0]) if abs(float(zl[0])) > 1e-30 else 0.0
        self._lp_r = float(zr[0]) if abs(float(zr[0])) > 1e-30 else 0.0

        fb = 0.22 * clamp(float(room_size), 0.1, 1.0)
        tail_d = max(n + 1, int(0.059 * sr * size_scale))
        tail_d = min(tail_d, blen - n - 2)
        fb_l = self._circ_read(self._buf_r, w - tail_d, n)
        fb_r = self._circ_read(self._buf_l, w - tail_d, n)

        self._circ_write(self._buf_l, w, (dl.astype(np.float32) + fb_l * fb))
        self._circ_write(self._buf_r, w, (dr.astype(np.float32) + fb_r * fb))

        out_l = np.zeros(n, dtype=np.float32)
        out_r = np.zeros(n, dtype=np.float32)
        for ms, g in self.TAPS_L:
            d = min(max(1, int(ms * 0.001 * sr * size_scale)), blen - n - 2)
            out_l += self._circ_read(self._buf_l, w - d, n) * g
        for ms, g in self.TAPS_R:
            d = min(max(1, int(ms * 0.001 * sr * size_scale)), blen - n - 2)
            out_r += self._circ_read(self._buf_r, w - d, n) * g

        self._w = (w + n) % blen
        w_gain = clamp(float(wet), 0.0, 1.0) * 0.65
        return (out_l * w_gain).astype(np.float32), (out_r * w_gain).astype(np.float32)


# --------------------------------------------------------------------------- #
# High-Performance Batched BLAS 3D Spatial Mixer (122+ instruments in ~1 ms!)
# --------------------------------------------------------------------------- #
class DelayBankSpatialMixer:
    """Linearity-based Delay-Bank BLAS 3D Binaural / Laptop-Speaker Engine.

    Packs all active 3D tracks into one contiguous `(K, frames)` float32 matrix
    and folds exact fractional Woodworth ITD, frequency-dependent head shadow,
    rear pinna darkening, overhead elevation shelf, distance attenuation, and
    laptop cross-talk cancellation into two sparse `(MAX_BINS, K)` filter
    matrices `W_l` and `W_r`.

    One native OpenBLAS matrix multiply (`W_l @ X`, `W_r @ X` — releasing the
    Python GIL and executing across SIMD/multi-core BLAS) spatializes ALL 122+
    tracks simultaneously, followed by a 48-bin overlap-add into one stereo ring.
    """

    MAX_BINS = 48  # 0..47 samples (~1.0 ms @ 48 kHz: full Woodworth ITD + shadow + XTC)

    def __init__(self, sample_rate=48000):
        self.sample_rate = float(sample_rate)
        self._frames = 0
        self._cap_k = 0
        self._ring_l = None
        self._ring_r = None
        self._w_l = None
        self._w_r = None
        self._k_idx = None

    def reset(self):
        if self._ring_l is not None:
            self._ring_l.fill(0.0)
            self._ring_r.fill(0.0)

    def _ensure_capacity(self, k, frames):
        M = self.MAX_BINS
        if frames != self._frames:
            old_tail_l = self._ring_l[self._frames:self._frames + M].copy() if self._ring_l is not None else None
            old_tail_r = self._ring_r[self._frames:self._frames + M].copy() if self._ring_r is not None else None
            self._ring_l = np.zeros(M + frames, dtype=np.float32)
            self._ring_r = np.zeros(M + frames, dtype=np.float32)
            if old_tail_l is not None:
                m = min(len(old_tail_l), M)
                self._ring_l[:m] = old_tail_l[:m]
                self._ring_r[:m] = old_tail_r[:m]
            self._frames = frames
        if k > self._cap_k or self._w_l is None:
            cap = max(k, 16)
            self._w_l = np.zeros((M, cap), dtype=np.float32)
            self._w_r = np.zeros((M, cap), dtype=np.float32)
            self._k_idx = np.arange(cap, dtype=np.int32)
            self._cap_k = cap

    def process_batch(self, src_2d, az_deg, el_deg, dist, gains, room_send, spread,
                      listening_mode="headphones"):
        """Spatialize K tracks of shape `(K, frames)` float32 in one BLAS pass."""
        k, frames = src_2d.shape
        if k == 0 or frames == 0:
            z = np.zeros(frames, dtype=np.float32)
            return z, z, z, z

        self._ensure_capacity(k, frames)
        sr = np.float32(self.sample_rate)
        deg2rad = np.float32(math.pi / 180.0)
        M = self.MAX_BINS
        max_itd = np.float32(M - 5.0)

        az_r = az_deg * deg2rad
        el_r = np.clip(el_deg, np.float32(-89.0), np.float32(89.0)) * deg2rad
        d_m = np.maximum(np.float32(MIN_DIST), dist)
        sp = np.clip(spread, np.float32(0.0), np.float32(1.0))

        cos_el = np.cos(el_r)
        sin_el = np.sin(el_r)
        lat = np.sin(az_r) * cos_el
        front = np.cos(az_r) * cos_el
        lat_eff = lat * (np.float32(1.0) - np.float32(0.65) * sp)

        dist_gain = np.float32(1.0) / (
            np.float32(1.0) + np.float32(0.34) * np.maximum(np.float32(0.0), d_m - np.float32(0.9))
        )
        rear_factor = np.float32(1.0) - np.float32(0.16) * np.maximum(np.float32(0.0), -front)
        base_gain = dist_gain * rear_factor * gains

        abs_lat = np.abs(lat_eff)
        theta = np.arcsin(np.clip(abs_lat, np.float32(0.0), np.float32(1.0)))

        if listening_mode == "headphones":
            itd_samp = np.clip(np.float32(HEAD_RADIUS_M / SPEED_OF_SOUND) * sr * (np.sin(theta) + theta),
                               np.float32(0.0), max_itd)
            pan_ang = (lat_eff + np.float32(1.0)) * np.float32(0.25 * math.pi)
            gl = base_gain * np.cos(pan_ang) * np.float32(1.18)
            gr = base_gain * np.sin(pan_ang) * np.float32(1.18)
            sh_scale = np.float32(0.38)
        elif listening_mode == "laptop":
            itd_samp = np.clip(np.float32(0.00024) * sr * abs_lat, np.float32(0.0), max_itd)
            p_side = np.sign(lat_eff) * (abs_lat ** np.float32(0.82))
            pan_ang = (p_side + np.float32(1.0)) * np.float32(0.25 * math.pi)
            gl = base_gain * np.cos(pan_ang) * np.float32(1.25)
            gr = base_gain * np.sin(pan_ang) * np.float32(1.25)
            sh_scale = np.float32(0.30)
        else:  # monitors
            itd_samp = np.clip(np.float32(0.00018) * sr * abs_lat, np.float32(0.0), max_itd)
            pan_ang = (lat_eff + np.float32(1.0)) * np.float32(0.25 * math.pi)
            gl = base_gain * np.cos(pan_ang) * np.float32(1.12)
            gr = base_gain * np.sin(pan_ang) * np.float32(1.12)
            sh_scale = np.float32(0.22)

        dl = np.where(lat_eff >= np.float32(0.0), itd_samp, np.float32(0.0))
        dr = np.where(lat_eff < np.float32(0.0), itd_samp, np.float32(0.0))

        rear_dark = np.clip(
            np.float32(0.36) * np.maximum(np.float32(0.0), -front)
            + np.float32(0.035) * np.maximum(np.float32(0.0), d_m - np.float32(1.0)),
            np.float32(0.0), np.float32(0.46),
        )
        sh_l = np.clip(rear_dark + sh_scale * np.maximum(np.float32(0.0), lat_eff),
                       np.float32(0.0), np.float32(0.49))
        sh_r = np.clip(rear_dark + sh_scale * np.maximum(np.float32(0.0), -lat_eff),
                       np.float32(0.0), np.float32(0.49))

        el_shelf = np.where(sin_el > np.float32(0.0),
                            np.float32(0.24) * sin_el,
                            np.float32(0.18) * sin_el)

        W_l = self._w_l[:, :k]
        W_r = self._w_r[:, :k]
        W_l.fill(0.0)
        W_r.fill(0.0)
        k_idx = self._k_idx[:k]

        il = dl.astype(np.int32)
        fl = dl - il
        om_fl = np.float32(1.0) - fl
        om_shl = np.float32(1.0) - sh_l
        W_l[il, k_idx] = (om_fl * om_shl + el_shelf * om_fl) * gl
        W_l[il + 1, k_idx] += (fl * om_shl + om_fl * sh_l - el_shelf * (np.float32(1.0) - np.float32(2.0) * fl)) * gl
        W_l[il + 2, k_idx] += (fl * sh_l - el_shelf * fl) * gl

        ir = dr.astype(np.int32)
        fr = dr - ir
        om_fr = np.float32(1.0) - fr
        om_shr = np.float32(1.0) - sh_r
        W_r[ir, k_idx] = (om_fr * om_shr + el_shelf * om_fr) * gr
        W_r[ir + 1, k_idx] += (fr * om_shr + om_fr * sh_r - el_shelf * (np.float32(1.0) - np.float32(2.0) * fr)) * gr
        W_r[ir + 2, k_idx] += (fr * sh_r - el_shelf * fr) * gr

        if listening_mode == "laptop":
            xtc_bin = min(M - 1, max(1, int(round(0.00022 * self.sample_rate))))
            off_center = abs_lat > np.float32(0.12)
            xtc_amt = np.where(off_center, np.float32(0.19) * abs_lat, np.float32(0.0))
            W_l[xtc_bin, k_idx] -= np.where(lat_eff > np.float32(0.0), gr * xtc_amt, np.float32(0.0))
            W_r[xtc_bin, k_idx] -= np.where(lat_eff < np.float32(0.0), gl * xtc_amt, np.float32(0.0))

        # Single native OpenBLAS SGEMM for all K tracks (GIL-free, SIMD multi-core)
        bins_l = W_l @ src_2d
        bins_r = W_r @ src_2d

        # Overlap-add delay bins into continuous stereo ring (safe for any block size including 32!)
        rl_buf = self._ring_l
        rr_buf = self._ring_r
        tail_l = rl_buf[frames:frames + M].copy()
        tail_r = rr_buf[frames:frames + M].copy()
        rl_buf[:M] = tail_l
        rl_buf[M:] = 0.0
        rr_buf[:M] = tail_r
        rr_buf[M:] = 0.0
        for d in range(M):
            rl_buf[d:d + frames] += bins_l[d]
            rr_buf[d:d + frames] += bins_r[d]

        # Shared 3D room send via single BLAS vector-matrix product
        rm = np.minimum(
            np.float32(1.2),
            np.clip(room_send, np.float32(0.0), np.float32(1.0))
            * (np.float32(0.35) + np.float32(0.14) * np.minimum(d_m, np.float32(8.0))
               + np.float32(0.28) * np.maximum(np.float32(0.0), -front)),
        ) * gains
        room_l = (rm * (np.float32(0.65) - np.float32(0.25) * lat_eff)).astype(np.float32) @ src_2d
        room_r = (rm * (np.float32(0.65) + np.float32(0.25) * lat_eff)).astype(np.float32) @ src_2d

        return rl_buf[:frames].copy(), rr_buf[:frames].copy(), room_l, room_r
