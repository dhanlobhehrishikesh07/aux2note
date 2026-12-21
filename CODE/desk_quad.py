"""
desk_quad.py  (Aux2Note / Live Looper Pro, Desk Quad Phase A)

Pure-Python geometry, presets, channel mapping and level maths for the four
speaker desk setup: Altec Lansing VS4121 (front pair, FL / FR) and the built-in
speakers of a Casio CTK-2500 (rear pair, RL / RR).  No audio, no GUI.

Plan: docs/DESK_QUAD_PLAN.md (sections 3, 4, 11, 12, 13).

Coordinate frame (same as the rest of the project): origin = midpoint between
the ears, +X to the listener's right, +Y ahead (toward the screen), +Z up.
Metres in code, centimetres in the registry and on the tape measure.

Formulas
--------
    rear azimuth   = 180 - atan( (S_c / 2) / d_r )  [deg, magnitude]
    front azimuth  = atan( (S_f / 2) / d_f )         [deg, magnitude]
    S_f            = 2 * d_f * tan(theta_f)          [m]
    front_db       = common + altec                  [dB]
    rear_db        = common + ctk                    [dB]
    gain           = 10 ** (dB / 20)                 [linear]

The layout never swaps channels.  The Casio left / right swap lives in exactly
one place, the output router (Phase C), driven by `casio_column_map`.
"""

from dataclasses import dataclass
import json
import math
from typing import Dict, List, Optional, Tuple

from spatial_params import ParameterSet, PARAM_BY_KEY
from spatial_scene import ListenerSpec, SpeakerSpec
from speaker_sets import QUAD_SET

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #
PRESET_RECT = "desk_quad_rect"
PRESET_WIDE = "desk_quad_wide"
PRESET_CLOSE = "desk_quad_close"
PRESET_CUSTOM = "desk_quad_custom"
DESK_QUAD_PRESETS = (PRESET_RECT, PRESET_WIDE, PRESET_CLOSE, PRESET_CUSTOM)

WIDE_FRONT_HALF_ANGLE_DEG = 30.0     # Wide Front preset: Altec at +-30 degrees
CLOSE_REAR_DISTANCE_M = 0.40         # Close Rear preset: Casio grilles 40 cm behind the head

MIN_REAR_DISTANCE_M = 0.30           # layout checker threshold (same as MIN_SPEAKER_SEP_M)
MAX_FRONT_HALF_ANGLE_DEG = 45.0      # warn above this front half-angle
MAX_FRONT_REAR_HEIGHT_DIFF_M = 0.30  # warn if front and rear grille heights differ more than this

ORIENT_BACK = "back_panel_to_listener"
ORIENT_KEYS = "keys_to_listener"
CASIO_ORIENTATIONS = (ORIENT_BACK, ORIENT_KEYS)

SPEAKER_IDS = QUAD_SET.speaker_ids       # Windows quad order: columns 0, 1, 2, 3

# Registry keys that define the geometry (changing one rebuilds a desk quad preset)
GEOMETRY_KEYS = (
    "dq_front_spacing_cm", "dq_front_distance_cm", "dq_front_height_cm",
    "dq_rear_spacing_cm", "dq_rear_distance_cm", "dq_rear_height_cm",
    "dq_ear_height_cm",
)
LEVEL_KEYS = ("quad_level_common_db", "quad_level_altec_db", "quad_level_ctk_db")
ALL_KEYS = GEOMETRY_KEYS + (
    "dq_altec_cable_cm", "casio_orientation", "casio_spacing_measured",
) + LEVEL_KEYS


# --------------------------------------------------------------------------- #
# Casio orientation -> output column map
# --------------------------------------------------------------------------- #
def casio_column_map(orientation: str) -> Tuple[int, int, int, int]:
    """Output column order for the four speakers (index = layout speaker FL, FR, RL, RR).

    The Casio's own left speaker is the player's left.  Keys toward the listener
    puts it on the listener's right, so columns 2 and 3 are swapped.

        back_panel_to_listener -> (0, 1, 2, 3)
        keys_to_listener       -> (0, 1, 3, 2)
    """
    if orientation == ORIENT_BACK:
        return (0, 1, 2, 3)
    if orientation == ORIENT_KEYS:
        return (0, 1, 3, 2)
    raise ValueError(f"unknown casio_orientation: {orientation!r}")


# --------------------------------------------------------------------------- #
# Three level sliders: CTK (rear), Altec (front), Common (both)
# --------------------------------------------------------------------------- #
def _clamp_level(key: str, value) -> float:
    spec = PARAM_BY_KEY[key]
    return float(spec.validate(value, strict=False))


def quad_group_gains_db(common_db, altec_db, ctk_db) -> Tuple[float, float]:
    """Effective (front_db, rear_db) from the three sliders.

        front_db = common + altec        rear_db = common + ctk

    Each input is clamped to its registry range first.  Common shifts both
    outputs by the same number of dB, so front minus rear never changes when
    only Common moves.
    """
    c = _clamp_level("quad_level_common_db", common_db)
    a = _clamp_level("quad_level_altec_db", altec_db)
    k = _clamp_level("quad_level_ctk_db", ctk_db)
    return (c + a, c + k)


def db_to_gain(db: float) -> float:
    """Linear amplitude gain for a level in dB: 10 ** (dB / 20)."""
    return 10.0 ** (float(db) / 20.0)


# The three sliders as the Mixer tab strip and the Layout tab show them: (registry key, label),
# CTK first (rear), then Altec (front), then Common (both). Both tabs read this table, so they
# are bound to the same three settings (Phase D3, plan section 13).
LEVEL_SLIDERS = (
    ("quad_level_ctk_db", "CTK (rear)"),
    ("quad_level_altec_db", "Altec (front)"),
    ("quad_level_common_db", "Common (both)"),
)


def levels_readout(params: ParameterSet) -> str:
    """'Front -4.8 dB | Rear +0.0 dB | Front minus rear -4.8 dB' from the three settings."""
    f_db, r_db = quad_group_gains_db(
        params["quad_level_common_db"], params["quad_level_altec_db"], params["quad_level_ctk_db"])
    return f"Front {f_db:+.1f} dB | Rear {r_db:+.1f} dB | Front minus rear {f_db - r_db:+.1f} dB"


def quad_level_gains(params: ParameterSet) -> Tuple[float, float]:
    """Linear (front_gain, rear_gain) from a ParameterSet."""
    f_db, r_db = quad_group_gains_db(
        params["quad_level_common_db"], params["quad_level_altec_db"], params["quad_level_ctk_db"]
    )
    return (db_to_gain(f_db), db_to_gain(r_db))


# --------------------------------------------------------------------------- #
# Geometry
# --------------------------------------------------------------------------- #
@dataclass
class DeskQuadGeometry:
    """All lengths in metres.  Front pair = Altec satellites, rear pair = Casio grilles."""
    front_spacing_m: float = 0.66
    front_distance_m: float = 0.70
    front_height_m: float = 1.05
    rear_spacing_m: float = 0.66
    rear_distance_m: float = 0.70
    rear_height_m: float = 0.90
    ear_height_m: float = 1.15
    casio_spacing_measured: bool = False
    altec_cable_m: float = 0.0          # 0 = unknown (no cable warning)

    @classmethod
    def from_params(cls, params: ParameterSet) -> "DeskQuadGeometry":
        g = lambda k: float(params[k]) / 100.0
        return cls(
            front_spacing_m=g("dq_front_spacing_cm"),
            front_distance_m=g("dq_front_distance_cm"),
            front_height_m=g("dq_front_height_cm"),
            rear_spacing_m=g("dq_rear_spacing_cm"),
            rear_distance_m=g("dq_rear_distance_cm"),
            rear_height_m=g("dq_rear_height_cm"),
            ear_height_m=g("dq_ear_height_cm"),
            casio_spacing_measured=bool(params["casio_spacing_measured"]),
            altec_cable_m=g("dq_altec_cable_cm"),
        )

    def for_preset(self, preset: str) -> "DeskQuadGeometry":
        """Apply the preset rule to a copy of this geometry.

        rect   : front spacing = rear spacing, front distance = rear distance
        wide   : front distance = rear distance, front half-angle = 30 deg
                 (S_f = 2 d_f tan 30)
        close  : as rect, then the Casio grilles move to 0.40 m behind the head
        custom : every value used as entered
        """
        out = DeskQuadGeometry(**self.__dict__)
        if preset == PRESET_RECT:
            out.front_spacing_m = out.rear_spacing_m
            out.front_distance_m = out.rear_distance_m
        elif preset == PRESET_WIDE:
            out.front_distance_m = out.rear_distance_m
            out.front_spacing_m = front_spacing_for_angle(out.front_distance_m, WIDE_FRONT_HALF_ANGLE_DEG)
        elif preset == PRESET_CLOSE:
            out.front_spacing_m = out.rear_spacing_m
            out.front_distance_m = out.rear_distance_m
            out.rear_distance_m = CLOSE_REAR_DISTANCE_M
        elif preset == PRESET_CUSTOM:
            pass
        else:
            raise ValueError(f"not a desk quad preset: {preset!r}")
        return out


def rear_azimuth_deg(spacing_m: float, distance_m: float) -> float:
    """Magnitude of the rear azimuth: 180 - atan((S_c / 2) / d_r) in degrees."""
    return 180.0 - math.degrees(math.atan2(0.5 * float(spacing_m), float(distance_m)))


def front_azimuth_deg(spacing_m: float, distance_m: float) -> float:
    """Magnitude of the front azimuth: atan((S_f / 2) / d_f) in degrees."""
    return math.degrees(math.atan2(0.5 * float(spacing_m), float(distance_m)))


def front_spacing_for_angle(distance_m: float, half_angle_deg: float) -> float:
    """S_f = 2 * d_f * tan(theta_f)  [m]."""
    return 2.0 * float(distance_m) * math.tan(math.radians(float(half_angle_deg)))


def build_desk_quad_layout(
    geometry: DeskQuadGeometry,
    params: Optional[ParameterSet] = None,
    listener_pos=(0.0, 0.0, 0.0),
    auto_align: bool = True,
) -> List[SpeakerSpec]:
    """Four `SpeakerSpec` in the order FL, FR, RL, RR with real positions.

    Speaker i sits at  listener + (side * S/2, +-d, height - ear_height)  with
    d positive in front and negative behind.  The Casio pair has `small = True`
    so bass management sends its low end to the front pair.  When `auto_align`
    is true the project's own `apply_auto_alignment` sets delay and level trims
    (delay = (r_max - r_i)/c, level = (r_i/r_ref)^exp).
    """
    lx, ly, lz = float(listener_pos[0]), float(listener_pos[1]), float(listener_pos[2])
    dz_front = geometry.front_height_m - geometry.ear_height_m
    dz_rear = geometry.rear_height_m - geometry.ear_height_m
    hf, hr = 0.5 * geometry.front_spacing_m, 0.5 * geometry.rear_spacing_m
    spec = (
        ("FL", -hf, +geometry.front_distance_m, dz_front, False),
        ("FR", +hf, +geometry.front_distance_m, dz_front, False),
        ("RL", -hr, -geometry.rear_distance_m, dz_rear, True),
        ("RR", +hr, -geometry.rear_distance_m, dz_rear, True),
    )
    spks = []
    for sid, dx, dy, dz, small in spec:
        sp = SpeakerSpec(sid, lx + dx, ly + dy, lz + dz, small=small)
        sp.aim_at((lx, ly, lz))
        spks.append(sp)
    if auto_align:
        import spatial_layout as sl   # local import: spatial_layout imports this module lazily too
        lis = ListenerSpec()
        lis.position = (lx, ly, lz)
        sl.apply_auto_alignment(spks, lis, params if isinstance(params, ParameterSet) else ParameterSet(),
                                aim_to_listener=True)
    return spks


def make_desk_quad_preset(preset: str, params: Optional[ParameterSet] = None,
                          listener_pos=(0.0, 0.0, 0.0)) -> List[SpeakerSpec]:
    """Layout for one of the four desk quad presets, from registry values.
    Delay and level trims are left at 0: the Layout tab applies auto-alignment
    after every preset, like for the other presets."""
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    geo = DeskQuadGeometry.from_params(ps).for_preset(preset)
    return build_desk_quad_layout(geo, ps, listener_pos, auto_align=False)


def speaker_azimuths_deg(geometry: DeskQuadGeometry) -> Dict[str, float]:
    """Signed azimuths (deg, + = right) of FL, FR, RL, RR for a geometry."""
    f = front_azimuth_deg(geometry.front_spacing_m, geometry.front_distance_m)
    r = rear_azimuth_deg(geometry.rear_spacing_m, geometry.rear_distance_m)
    return {"FL": -f, "FR": +f, "RL": -r, "RR": +r}


# --------------------------------------------------------------------------- #
# Warnings
# --------------------------------------------------------------------------- #
def desk_quad_warnings(geometry: DeskQuadGeometry):
    """Plan section 7 Phase A warnings as `spatial_layout.LayoutWarning` objects."""
    from spatial_layout import LayoutWarning
    out = []
    if not geometry.casio_spacing_measured:
        out.append(LayoutWarning(
            "casio_spacing_unmeasured", "info",
            "Casio speaker spacing is an estimate (MEASURE grille centre to grille centre, then tick 'measured').",
            ("RL", "RR")))
    if geometry.rear_distance_m < MIN_REAR_DISTANCE_M:
        out.append(LayoutWarning(
            "rear_too_close", "warning",
            f"Casio is only {geometry.rear_distance_m * 100:.0f} cm behind the head (under "
            f"{MIN_REAR_DISTANCE_M * 100:.0f} cm is uncomfortable).", ("RL", "RR")))
    half = front_azimuth_deg(geometry.front_spacing_m, geometry.front_distance_m)
    if half > MAX_FRONT_HALF_ANGLE_DEG:
        out.append(LayoutWarning(
            "front_angle_wide", "warning",
            f"Front half-angle {half:.1f} deg is above {MAX_FRONT_HALF_ANGLE_DEG:.0f} deg; the centre image will be weak.",
            ("FL", "FR")))
    if abs(geometry.front_height_m - geometry.rear_height_m) > MAX_FRONT_REAR_HEIGHT_DIFF_M:
        out.append(LayoutWarning(
            "height_mismatch", "warning",
            f"Front and rear speaker heights differ by "
            f"{abs(geometry.front_height_m - geometry.rear_height_m) * 100:.0f} cm "
            f"(over {MAX_FRONT_REAR_HEIGHT_DIFF_M * 100:.0f} cm); tilt or move them closer in height.",
            ("FL", "FR", "RL", "RR")))
    if geometry.altec_cable_m > 0.0 and geometry.front_spacing_m > geometry.altec_cable_m + 1e-9:
        out.append(LayoutWarning(
            "altec_cable_reach", "warning",
            f"Altec spacing {geometry.front_spacing_m * 100:.0f} cm is longer than the "
            f"{geometry.altec_cable_m * 100:.0f} cm cable.", ("FL", "FR")))
    return out


# --------------------------------------------------------------------------- #
# Measurements JSON (presets/desk_quad_measurements.template.json)
# --------------------------------------------------------------------------- #
def measurements_to_params(data: dict) -> Dict[str, object]:
    """Convert the measurement sheet (centimetres, null = not measured) into
    registry updates.  Missing / null entries are skipped, so a half-filled
    sheet only overrides what was measured."""
    if not isinstance(data, dict):
        raise ValueError("measurements must be a JSON object")
    out: Dict[str, object] = {}

    def num(v):
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    v = num(data.get("ear_height_cm"))
    if v is not None:
        out["dq_ear_height_cm"] = v
    left, right = data.get("altec_left") or {}, data.get("altec_right") or {}
    xl, xr = num(left.get("sideways_cm")), num(right.get("sideways_cm"))
    if xl is not None and xr is not None:
        out["dq_front_spacing_cm"] = abs(xr - xl)
    fl_y, fr_y = num(left.get("forward_cm")), num(right.get("forward_cm"))
    fwd = [x for x in (fl_y, fr_y) if x is not None]
    if fwd:
        out["dq_front_distance_cm"] = sum(fwd) / len(fwd)
    hts = [x for x in (num(left.get("height_cm")), num(right.get("height_cm"))) if x is not None]
    if hts:
        out["dq_front_height_cm"] = sum(hts) / len(hts)
    for src, dst in (("altec_cable_length_cm", "dq_altec_cable_cm"),
                     ("casio_spacing_cm", "dq_rear_spacing_cm"),
                     ("casio_distance_behind_cm", "dq_rear_distance_cm"),
                     ("casio_grille_height_cm", "dq_rear_height_cm"),
                     ("temperature_c", "temperature_c")):
        v = num(data.get(src))
        if v is not None:
            out[dst] = v
    if data.get("casio_spacing_measured") is True:
        out["casio_spacing_measured"] = True
    if data.get("casio_orientation") in CASIO_ORIENTATIONS:
        out["casio_orientation"] = data["casio_orientation"]
    lv = data.get("levels_db")
    if isinstance(lv, dict):
        for src, dst in (("common", "quad_level_common_db"), ("altec", "quad_level_altec_db"),
                         ("ctk", "quad_level_ctk_db")):
            v = num(lv.get(src))
            if v is not None:
                out[dst] = v
    return out


def load_measurements_file(path: str) -> Dict[str, object]:
    """Read a measurement sheet JSON file and return registry updates."""
    with open(path, "r", encoding="utf-8") as fh:
        return measurements_to_params(json.load(fh))
