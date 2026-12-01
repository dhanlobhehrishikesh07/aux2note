"""
spatial_scene.py  (Aux2Note Spatial Audio v3 — Phase 0)

Version 2 spatial scene model holding:
  * ListenerSpec  (3D position + unit quaternion orientation)
  * SpeakerSpec   (physical/virtual speaker placement & calibration fields)
  * RoomSpec      (Room A real room, Room B virtual room; cuboid or sphere)
  * ParameterSet  (all settings from spatial_params.PARAM_REGISTRY)
  * SpatialSceneV2 (spatial_version = 2) with backwards-compatible properties
    and automatic v1 -> v2 project migration (`panner = "legacy"` so old
    projects sound identical).
  * SourceKinematics + `evaluate_source_kinematics(...)` wrapping
    `SpatialConfig.evaluate` to return (position, velocity, facing).
"""

from dataclasses import dataclass
from typing import Tuple

import numpy as np

import spatial_math as sm
from spatial_params import ParameterSet

SPATIAL_VERSION = 2

DEFAULT_ROOM_HEIGHT_M = 2.6   # Typical home ceiling height (Guide Section 1)
DEFAULT_BANDS_HZ = (125, 250, 500, 1000, 2000, 4000)

_V1_LISTENING_TO_OUTPUT = {
    "headphones": "headphones",
    "laptop": "stereo_speakers",
    "monitors": "multi_speakers",
}
_OUTPUT_TO_V1_LISTENING = {
    "headphones": "headphones",
    "stereo_speakers": "laptop",
    "multi_speakers": "monitors",
}


# --------------------------------------------------------------------------- #
# Listener, Speaker, Surface, Room models
# --------------------------------------------------------------------------- #
class ListenerSpec:
    """Listener position (metres) and unit quaternion orientation `(w, x, y, z)`
    in the World frame (+X right, +Y front, +Z up)."""

    def __init__(self, x=0.0, y=0.0, z=0.0, orientation=(1.0, 0.0, 0.0, 0.0)):
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)
        self.orientation = tuple(float(v) for v in sm.quat_normalize(orientation))

    @property
    def position(self):
        return np.array([self.x, self.y, self.z], dtype=np.float64)

    @position.setter
    def position(self, p):
        v = sm.vec3(p)
        self.x, self.y, self.z = float(v[0]), float(v[1]), float(v[2])

    @property
    def orientation_quaternion(self):
        return self.orientation

    @orientation_quaternion.setter
    def orientation_quaternion(self, quat):
        self.set_orientation(quat)

    def set_orientation(self, quat):
        self.orientation = tuple(float(v) for v in sm.quat_normalize(quat))

    def set_ypr(self, yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0):
        """Set listener orientation from yaw, pitch, roll in degrees."""
        self.set_orientation(sm.quat_from_ypr(yaw_deg, pitch_deg, roll_deg))

    def transform_matrix(self):
        """4x4 homogeneous matrix M_listener (listener -> world): M = [R t; 0 1]."""
        return sm.make_transform((self.x, self.y, self.z), self.orientation)

    def world_to_listener(self, p_world):
        """Transform world point `p_world` [m] into listener-local frame: M^-1 p_world."""
        return sm.world_to_listener(p_world, (self.x, self.y, self.z), self.orientation)

    def to_dict(self):
        q = [round(v, 6) for v in self.orientation]
        return {
            "x": round(self.x, 4),
            "y": round(self.y, 4),
            "z": round(self.z, 4),
            "orientation_quaternion": q,
            "orientation": q,
        }

    def from_dict(self, d):
        if not isinstance(d, dict):
            return self
        self.x = float(d.get("x", self.x))
        self.y = float(d.get("y", self.y))
        self.z = float(d.get("z", self.z))
        q = d.get("orientation_quaternion") or d.get("orientation")
        if q is not None and len(q) == 4:
            self.set_orientation(q)
        return self

    def clone(self):
        return ListenerSpec(self.x, self.y, self.z, self.orientation)


class SpeakerSpec:
    """Single physical or virtual loudspeaker specification (metres, dB, ms)."""

    def __init__(
        self,
        speaker_id="L",
        x=-1.0,
        y=1.732,
        z=0.0,
        aim_vector=None,
        delay_ms=0.0,
        gain_db=0.0,
        eq=None,
        polarity=1,
        enabled=True,
        small=False,
        eq_fir=None,
    ):
        self.id = str(speaker_id)
        self.x = float(x)
        self.y = float(y)
        self.z = float(z)
        if aim_vector is None:
            # Default aim points from speaker toward origin (0, 0, 0)
            aim = sm.normalize((-self.x, -self.y, -self.z), fallback=(0.0, -1.0, 0.0))
            self.aim_vector = tuple(float(v) for v in aim)
        else:
            aim = sm.normalize(aim_vector, fallback=(0.0, -1.0, 0.0))
            self.aim_vector = tuple(float(v) for v in aim)
        self.delay_ms = max(0.0, float(delay_ms))
        self.gain_db = float(gain_db)
        self.eq = list(eq) if eq else []
        self.polarity = -1 if int(polarity) < 0 else 1
        self.enabled = bool(enabled)
        self.small = bool(small)
        self.eq_fir = [float(v) for v in eq_fir] if eq_fir else []

    @property
    def position(self):
        return np.array([self.x, self.y, self.z], dtype=np.float64)

    @position.setter
    def position(self, p):
        v = sm.vec3(p)
        self.x, self.y, self.z = float(v[0]), float(v[1]), float(v[2])

    def aim_at(self, target=(0.0, 0.0, 0.0)):
        """Point speaker `aim_vector` unit vector toward `target` [m]."""
        t = sm.vec3(target)
        v = sm.normalize((t[0] - self.x, t[1] - self.y, t[2] - self.z), fallback=(0.0, -1.0, 0.0))
        self.aim_vector = (float(v[0]), float(v[1]), float(v[2]))

    def to_dict(self):
        return {
            "id": self.id,
            "x": round(self.x, 4),
            "y": round(self.y, 4),
            "z": round(self.z, 4),
            "aim_vector": [round(v, 5) for v in self.aim_vector],
            "delay_ms": round(self.delay_ms, 4),
            "gain_db": round(self.gain_db, 3),
            "eq": list(self.eq),
            "polarity": self.polarity,
            "enabled": self.enabled,
            "small": self.small,
            "eq_fir": [round(v, 7) for v in self.eq_fir],
        }

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict):
            return cls()
        return cls(
            speaker_id=d.get("id", "S"),
            x=d.get("x", 0.0),
            y=d.get("y", 1.5),
            z=d.get("z", 0.0),
            aim_vector=d.get("aim_vector"),
            delay_ms=d.get("delay_ms", 0.0),
            gain_db=d.get("gain_db", 0.0),
            eq=d.get("eq", []),
            polarity=d.get("polarity", 1),
            enabled=d.get("enabled", True),
            small=d.get("small", False),
            eq_fir=d.get("eq_fir", []),
        )

    def clone(self):
        return SpeakerSpec(
            speaker_id=self.id,
            x=self.x, y=self.y, z=self.z,
            aim_vector=self.aim_vector,
            delay_ms=self.delay_ms,
            gain_db=self.gain_db,
            eq=list(self.eq),
            polarity=self.polarity,
            enabled=self.enabled,
            small=self.small,
            eq_fir=list(self.eq_fir),
        )


def default_stereo_speakers(span_deg=30.0, distance_m=2.0):
    """Build a default symmetric stereo speaker pair at +/- span_deg/2, `distance_m`."""
    half = 0.5 * float(span_deg)
    lx, ly, lz = sm.spherical_to_cartesian(-half, 0.0, distance_m)
    rx, ry, rz = sm.spherical_to_cartesian(+half, 0.0, distance_m)
    return [
        SpeakerSpec("L", lx, ly, lz),
        SpeakerSpec("R", rx, ry, rz),
    ]


class SurfaceSpec:
    """One acoustic boundary surface with per-band absorption alpha(f) and scattering."""

    def __init__(self, name="wall", material="plaster", alpha=None, scattering=0.15, enabled=True):
        self.name = str(name)
        self.material = str(material)
        self.alpha = [sm.clamp(float(a), 0.0, 0.999) for a in (alpha or [0.10] * len(DEFAULT_BANDS_HZ))]
        self.scattering = sm.clamp(float(scattering), 0.0, 1.0)
        self.enabled = bool(enabled)

    def to_dict(self):
        return {
            "name": self.name,
            "material": self.material,
            "alpha": [round(v, 4) for v in self.alpha],
            "scattering": round(self.scattering, 3),
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict):
            return cls()
        return cls(
            name=d.get("name", "wall"),
            material=d.get("material", "plaster"),
            alpha=d.get("alpha"),
            scattering=d.get("scattering", 0.15),
            enabled=d.get("enabled", True),
        )

    def clone(self):
        return SurfaceSpec.from_dict(self.to_dict())


class RoomSpec:
    """Acoustic room description (Room A real listening room or Room B virtual space).

    Shapes:
      * "cuboid": dimensions L (length along Y), W (width along X), H (height along Z) [m].
      * "sphere": radius R [m] (ray-tracing special-effect room).
    """

    def __init__(
        self,
        shape="cuboid",
        L=6.0,
        W=5.0,
        H=DEFAULT_ROOM_HEIGHT_M,
        R=3.5,
        surfaces=None,
        temperature_c=20.0,
        humidity_pct=50.0,
        measured=False,
    ):
        self.shape = shape if shape in ("cuboid", "sphere") else "cuboid"
        self.L = max(0.5, float(L))
        self.W = max(0.5, float(W))
        self.H = max(0.5, float(H))
        self.R = max(0.5, float(R))
        self.surfaces = [s.clone() if isinstance(s, SurfaceSpec) else SurfaceSpec.from_dict(s)
                         for s in (surfaces or self._default_surfaces(self.shape))]
        self.temperature_c = float(temperature_c)
        self.humidity_pct = float(humidity_pct)
        self.measured = bool(measured)

    @staticmethod
    def _default_surfaces(shape):
        if shape == "sphere":
            return [SurfaceSpec("shell", "plaster")]
        return [
            SurfaceSpec("left", "plaster"),
            SurfaceSpec("right", "plaster"),
            SurfaceSpec("front", "plaster"),
            SurfaceSpec("back", "plaster"),
            SurfaceSpec("floor", "wood_floor"),
            SurfaceSpec("ceiling", "plaster"),
        ]

    def to_dict(self):
        return {
            "shape": self.shape,
            "L": round(self.L, 3),
            "W": round(self.W, 3),
            "H": round(self.H, 3),
            "R": round(self.R, 3),
            "surfaces": [s.to_dict() for s in self.surfaces],
            "temperature_c": round(self.temperature_c, 2),
            "humidity_pct": round(self.humidity_pct, 2),
            "measured": self.measured,
        }

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict):
            return cls()
        return cls(
            shape=d.get("shape", "cuboid"),
            L=d.get("L", 6.0),
            W=d.get("W", 5.0),
            H=d.get("H", DEFAULT_ROOM_HEIGHT_M),
            R=d.get("R", 3.5),
            surfaces=d.get("surfaces"),
            temperature_c=d.get("temperature_c", 20.0),
            humidity_pct=d.get("humidity_pct", 50.0),
            measured=d.get("measured", False),
        )

    def clone(self):
        return RoomSpec.from_dict(self.to_dict())


# --------------------------------------------------------------------------- #
# Source Kinematics Wrapper (position, velocity dp/dt, facing vector)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class SourceKinematics:
    """Instantaneous 3D kinematic state of a moving audio source in World frame.

    Fields:
        position      : (x, y, z) in metres
        velocity      : (vx, vy, vz) = dp/dt in metres/second
        facing        : unit direction vector (fx, fy, fz) the source points toward
        azimuth_deg   : spherical azimuth (deg, 0=+Y, +90=+X)
        elevation_deg : spherical elevation (deg, +90=+Z)
        distance      : Euclidean distance from origin (m)
    """
    position: Tuple[float, float, float]
    velocity: Tuple[float, float, float]
    facing: Tuple[float, float, float]
    azimuth_deg: float
    elevation_deg: float
    distance: float


def evaluate_source_kinematics(
    spatial_config,
    t_sec,
    master_rot_deg=0.0,
    listener_pos=(0.0, 0.0, 0.0),
    dt=1e-3,
    facing_mode="listener",
    custom_facing=None,
):
    """Evaluate position, velocity (dp/dt), and facing unit vector for a `SpatialConfig`.

    Keeps `spatial_config.evaluate(...)` completely unchanged while providing
    kinematic quantities needed by Doppler, directivity, and velocity FX:
      * Position: p(t) from `spatial_config.evaluate(t, master_rot_deg)`
      * Velocity: central finite difference
            v(t) = (p(t + dt) - p(t - dt)) / (2 * dt)   [m/s]
        (uses forward difference `(p(t + dt) - p(t)) / dt` when `t < dt`).
      * Facing unit vector:
          - "listener" (default): unit vector from source toward `listener_pos`
          - "velocity": unit tangent along velocity (falls back to listener when stationary)
          - "custom": normalized `custom_facing` vector.
    """
    t = max(0.0, float(t_sec))
    h = max(1e-5, float(dt))
    x, y, z, az, el, dist = spatial_config.evaluate(t, master_rot_deg=master_rot_deg)

    if t >= h:
        xm, ym, zm, _, _, _ = spatial_config.evaluate(t - h, master_rot_deg=master_rot_deg)
        xp, yp, zp, _, _, _ = spatial_config.evaluate(t + h, master_rot_deg=master_rot_deg)
        inv2h = 0.5 / h
        vx, vy, vz = (xp - xm) * inv2h, (yp - ym) * inv2h, (zp - zm) * inv2h
    else:
        xp, yp, zp, _, _, _ = spatial_config.evaluate(t + h, master_rot_deg=master_rot_deg)
        invh = 1.0 / h
        vx, vy, vz = (xp - x) * invh, (yp - y) * invh, (zp - z) * invh

    lx, ly, lz = float(listener_pos[0]), float(listener_pos[1]), float(listener_pos[2])
    to_listener = sm.normalize((lx - x, ly - y, lz - z), fallback=(0.0, -1.0, 0.0))

    if facing_mode == "custom" and custom_facing is not None:
        f_vec = sm.normalize(custom_facing, fallback=to_listener)
    elif facing_mode == "velocity" and sm.norm((vx, vy, vz)) > 1e-4:
        f_vec = sm.normalize((vx, vy, vz), fallback=to_listener)
    else:
        f_vec = to_listener

    return SourceKinematics(
        position=(float(x), float(y), float(z)),
        velocity=(float(vx), float(vy), float(vz)),
        facing=(float(f_vec[0]), float(f_vec[1]), float(f_vec[2])),
        azimuth_deg=float(az),
        elevation_deg=float(el),
        distance=float(dist),
    )


# --------------------------------------------------------------------------- #
# Version 2 Spatial Scene & v1 -> v2 Migration
# --------------------------------------------------------------------------- #
class SpatialSceneV2:
    """Full v3 spatial scene holding listener, speakers, Room A, Room B, and
    the Parameter Registry (`ParameterSet`), with full backwards compatibility
    with the v1 `SpatialScene` API (`enabled`, `listening_mode`, `room_wet`,
    `room_size`, `stage_radius`, `master_rotation_deg`, `master_spin_rpm`)."""

    def __init__(self):
        self.spatial_version = SPATIAL_VERSION
        self.enabled = True
        self.listener = ListenerSpec()
        self.layout_preset = "stereo"
        self.speakers = default_stereo_speakers()
        self.room_a = RoomSpec(shape="cuboid", L=4.0, W=3.5, H=DEFAULT_ROOM_HEIGHT_M, measured=False)
        self.room_b = RoomSpec(shape="cuboid", L=6.0, W=5.0, H=3.2, measured=False)
        self.occluders = []
        self.params = ParameterSet()

        # Global stage motion + legacy room_size kept synced for v1 compatibility
        self.master_rotation_deg = 0.0
        self.master_spin_rpm = 0.0
        self.room_size = 0.55
        self.sofa_path = ""
        self._hrtf_dataset = None

    # ---- Backwards-compatible v1 properties ---------------------------- #
    @property
    def listening_mode(self):
        return _OUTPUT_TO_V1_LISTENING.get(self.params["output_mode"], "headphones")

    @listening_mode.setter
    def listening_mode(self, mode):
        self.params["output_mode"] = _V1_LISTENING_TO_OUTPUT.get(str(mode), "headphones")

    @property
    def room_wet(self):
        return float(self.params["wet"])

    @room_wet.setter
    def room_wet(self, val):
        self.params["wet"] = val

    @property
    def stage_radius(self):
        return float(self.params["stage_radius_m"])

    @stage_radius.setter
    def stage_radius(self, val):
        self.params["stage_radius_m"] = val

    def effective_rotation_deg(self, t_sec):
        """Total global stage rotation angle (deg) at timeline second `t_sec`."""
        return float(self.master_rotation_deg) + float(self.master_spin_rpm) * 6.0 * float(t_sec)

    # ---- Serialization ------------------------------------------------- #
    def to_dict(self):
        return {
            "spatial_version": SPATIAL_VERSION,
            "enabled": bool(self.enabled),
            "listening_mode": self.listening_mode,
            "master_rotation_deg": round(float(self.master_rotation_deg), 3),
            "master_spin_rpm": round(float(self.master_spin_rpm), 3),
            "room_wet": round(float(self.room_wet), 3),
            "room_size": round(float(self.room_size), 3),
            "stage_radius": round(float(self.stage_radius), 3),
            "listener": self.listener.to_dict(),
            "layout_preset": str(self.layout_preset),
            "speakers": [s.to_dict() for s in self.speakers],
            "room_a": self.room_a.to_dict(),
            "room_b": self.room_b.to_dict(),
            "occluders": [o.to_dict() for o in self.occluders],
            "sofa_path": str(self.sofa_path),
            "params": self.params.to_dict(),
        }

    def from_dict(self, d):
        """Load either a version 2 scene dict or automatically migrate a version 1 dict."""
        if not isinstance(d, dict):
            return self
        ver = int(d.get("spatial_version", 1))
        if ver < 2:
            migrated = migrate_v1_scene(d)
            self._copy_from(migrated)
            return self

        self.spatial_version = SPATIAL_VERSION
        self.enabled = bool(d.get("enabled", True))
        self.master_rotation_deg = float(d.get("master_rotation_deg", 0.0))
        self.master_spin_rpm = sm.clamp(float(d.get("master_spin_rpm", 0.0)), -30.0, 30.0)
        self.room_size = sm.clamp(float(d.get("room_size", 0.55)), 0.1, 1.0)
        if isinstance(d.get("params"), dict):
            self.params.from_dict(d["params"])
        else:
            self.params.reset()
        # Keep legacy top-level overrides in sync if explicitly passed without params
        if "params" not in d:
            if "listening_mode" in d:
                self.listening_mode = d["listening_mode"]
            if "room_wet" in d:
                self.room_wet = d["room_wet"]
            if "stage_radius" in d:
                self.stage_radius = d["stage_radius"]
        if isinstance(d.get("listener"), dict):
            self.listener.from_dict(d["listener"])
        if "layout_preset" in d:
            self.layout_preset = str(d["layout_preset"])
        if isinstance(d.get("speakers"), list) and d["speakers"]:
            self.speakers = [SpeakerSpec.from_dict(s) for s in d["speakers"]]
        if isinstance(d.get("room_a"), dict):
            self.room_a = RoomSpec.from_dict(d["room_a"])
        if isinstance(d.get("room_b"), dict):
            self.room_b = RoomSpec.from_dict(d["room_b"])
        if isinstance(d.get("occluders"), list):
            from spatial_source import OccluderBox
            self.occluders = [OccluderBox.from_dict(o) for o in d["occluders"]]
        else:
            self.occluders = []
        self.sofa_path = str(d.get("sofa_path", ""))
        return self

    def _copy_from(self, other):
        self.spatial_version = other.spatial_version
        self.enabled = other.enabled
        self.listener = other.listener.clone()
        self.layout_preset = other.layout_preset
        self.speakers = [s.clone() for s in other.speakers]
        self.room_a = other.room_a.clone()
        self.room_b = other.room_b.clone()
        self.occluders = [o.clone() for o in getattr(other, 'occluders', ())]
        self.params = other.params.clone()
        self.master_rotation_deg = other.master_rotation_deg
        self.master_spin_rpm = other.master_spin_rpm
        self.room_size = other.room_size
        self.sofa_path = other.sofa_path
        self._hrtf_dataset = other._hrtf_dataset

    def clone(self):
        c = SpatialSceneV2()
        c._copy_from(self)
        return c


def migrate_v1_scene(v1_dict):
    """Migrate a version 1 `SpatialScene` dict (no `spatial_version` or `spatial_version == 1`)
    into a `SpatialSceneV2` without changing its sound.

    Key migration rules (Guide Phase 0):
      * Sets `params["panner"] = "legacy"` so old projects keep the exact v1 panning law.
      * Maps v1 `listening_mode` ("headphones" / "laptop" / "monitors") -> `params["output_mode"]`.
      * Preserves `enabled`, `master_rotation_deg`, `master_spin_rpm`, `room_wet` -> `params["wet"]`,
        `room_size`, and `stage_radius` -> `params["stage_radius_m"]`.
      * Leaves all new v3 settings at safe defaults (`doppler_enabled = False`,
        `roomA_comp_enabled = False`, `head_tracking = "off"`).
    """
    scene = SpatialSceneV2()
    scene.params["panner"] = "legacy"
    if not isinstance(v1_dict, dict):
        return scene

    scene.enabled = bool(v1_dict.get("enabled", True))
    if "listening_mode" in v1_dict:
        scene.listening_mode = v1_dict["listening_mode"]
    scene.master_rotation_deg = float(v1_dict.get("master_rotation_deg", 0.0))
    scene.master_spin_rpm = sm.clamp(float(v1_dict.get("master_spin_rpm", 0.0)), -30.0, 30.0)
    if "room_wet" in v1_dict:
        scene.room_wet = v1_dict["room_wet"]
    scene.room_size = sm.clamp(float(v1_dict.get("room_size", 0.55)), 0.1, 1.0)
    if "stage_radius" in v1_dict:
        scene.stage_radius = v1_dict["stage_radius"]
    return scene


def migrate_v1_track_spatial(v1_dict):
    """Normalize/migrate a per-track v1 `SpatialConfig` dict, preserving every
    existing field untouched while tagging `spatial_version = 2` and safe defaults."""
    out = dict(v1_dict) if isinstance(v1_dict, dict) else {}
    out.setdefault("spatial_version", SPATIAL_VERSION)
    out.setdefault("directivity_a", 1.0)
    out.setdefault("width_deg", 0.0)
    out.setdefault("facing_mode", "listener")
    return out
