"""
speaker_sets.py  (Aux2Note / Live Looper Pro, Desk Hex Phase H1)

Single descriptor table for N-speaker desk layouts: Quad (4), Hex (6), later 8.
Quad and hex share the same stream, router, speaker test, export, live renderer
and mixer code by reading a `SpeakerSet` descriptor instead of duplicating files.

Plan: docs/HEX_PLAN.md (sections 2, 3, 4, 5 H1).

Coordinate frame (same as the rest of the project): origin = midpoint between
the ears, +X right, +Y ahead, +Z up. Azimuth 0 = ahead, + = clockwise (right).
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import spatial_math as sm
from spatial_params import PARAM_BY_KEY, ParameterSet
from spatial_scene import ListenerSpec, SpeakerSpec


PRESET_HEX = "desk_hex"
HEX_LEVEL_KEYS = (
    "dh_level_common_db",
    "dh_level_front_db",
    "dh_level_side_db",
    "dh_level_rear_db",
)
HEX_ALL_KEYS = (
    "dh_radius_m",
    "dh_level_common_db",
    "dh_level_front_db",
    "dh_level_side_db",
    "dh_level_rear_db",
    "dh_rear_ambience_db",
    "dh_column_map",
)

HEX_LEVEL_SLIDERS = (
    ("dh_level_front_db", "Front (FL/FR)"),
    ("dh_level_side_db", "Side (SL/SR)"),
    ("dh_level_rear_db", "Rear (RL/RR)"),
    ("dh_level_common_db", "Common (all 6)"),
)


@dataclass(frozen=True)
class SpeakerSet:
    """Immutable descriptor of a multi-speaker desk set (4, 6, later 8)."""
    name: str
    n_channels: int
    speaker_ids: Tuple[str, ...]
    ring: Tuple[str, ...]
    default_azimuths: Tuple[Tuple[str, float], ...]
    preset_prefix: str
    full_range: bool
    whole_sample_delay: bool
    common_level_key: str
    level_groups: Tuple[Tuple[str, str, str, Tuple[int, ...]], ...]
    level_sliders: Tuple[Tuple[str, str], ...]
    ambience_key: str
    ambience_left_cols: Tuple[int, ...]
    ambience_right_cols: Tuple[int, ...]
    column_map_key: str
    beep_order: Tuple[str, ...]
    pairs: Tuple[Tuple[str, str], ...]
    windows_names: Tuple[str, ...]

    @property
    def column_of(self) -> Dict[str, int]:
        return {sid: i for i, sid in enumerate(self.speaker_ids)}

    @property
    def azimuths_dict(self) -> Dict[str, float]:
        return dict(self.default_azimuths)

    @property
    def level_keys(self) -> Tuple[str, ...]:
        return (self.common_level_key,) + tuple(g[1] for g in self.level_groups)

    @property
    def identity_map(self) -> Tuple[int, ...]:
        return tuple(range(self.n_channels))

    def matches_preset(self, preset: str) -> bool:
        p = str(preset or "").strip().lower()
        if self.preset_prefix.endswith("_"):
            return p.startswith(self.preset_prefix)
        return p == self.preset_prefix or p.startswith(self.preset_prefix + "_")

    def matches_speakers(self, speakers: Sequence) -> bool:
        return len(speakers) == self.n_channels and tuple(s.id for s in speakers) == self.speaker_ids


QUAD_SET = SpeakerSet(
    name="quad",
    n_channels=4,
    speaker_ids=("FL", "FR", "RL", "RR"),
    ring=("FL", "FR", "RR", "RL"),
    default_azimuths=(("FL", -45.0), ("FR", 45.0), ("RL", -135.0), ("RR", 135.0)),
    preset_prefix="desk_quad_",
    full_range=False,
    whole_sample_delay=False,
    common_level_key="quad_level_common_db",
    level_groups=(
        ("front", "quad_level_altec_db", "Altec (front)", (0, 1)),
        ("rear", "quad_level_ctk_db", "CTK (rear)", (2, 3)),
    ),
    level_sliders=(
        ("quad_level_ctk_db", "CTK (rear)"),
        ("quad_level_altec_db", "Altec (front)"),
        ("quad_level_common_db", "Common (both)"),
    ),
    ambience_key="quad_rear_ambience_db",
    ambience_left_cols=(2,),
    ambience_right_cols=(3,),
    column_map_key="casio_orientation",
    beep_order=("FL", "FR", "RR", "RL"),
    pairs=(("FL", "FR"), ("RL", "RR"), ("FL", "RL"), ("FR", "RR")),
    windows_names=("Front L", "Front R", "Rear L", "Rear R"),
)

HEX_SET = SpeakerSet(
    name="hex",
    n_channels=6,
    speaker_ids=("FL", "FR", "SL", "SR", "RL", "RR"),
    ring=("FL", "FR", "SR", "RR", "RL", "SL"),
    default_azimuths=(
        ("FL", -30.0),
        ("FR", 30.0),
        ("SL", -90.0),
        ("SR", 90.0),
        ("RL", -150.0),
        ("RR", 150.0),
    ),
    preset_prefix="desk_hex",
    full_range=True,
    whole_sample_delay=True,
    common_level_key="dh_level_common_db",
    level_groups=(
        ("front", "dh_level_front_db", "Front (FL/FR)", (0, 1)),
        ("side", "dh_level_side_db", "Side (SL/SR)", (2, 3)),
        ("rear", "dh_level_rear_db", "Rear (RL/RR)", (4, 5)),
    ),
    level_sliders=HEX_LEVEL_SLIDERS,
    ambience_key="dh_rear_ambience_db",
    ambience_left_cols=(2, 4),
    ambience_right_cols=(3, 5),
    column_map_key="dh_column_map",
    beep_order=("FL", "FR", "SL", "SR", "RL", "RR"),
    pairs=(
        ("FL", "FR"),
        ("SL", "SR"),
        ("RL", "RR"),
        ("FL", "SL"),
        ("FR", "SR"),
        ("SL", "RL"),
        ("SR", "RR"),
    ),
    windows_names=("Front L", "Front R", "Center", "LFE", "Rear L", "Rear R"),
)

PRESET_HEX_612 = "desk_hex_612"
HEX612_LEVEL_KEYS = (
    "dh_level_common_db",
    "dh_level_front_db",
    "dh_level_side_db",
    "dh_level_rear_db",
    "dh_level_height_db",
)
HEX612_LEVEL_SLIDERS = (
    ("dh_level_front_db", "Front (FL/FR, Pink)"),
    ("dh_level_side_db", "Side (SL/SR, Green)"),
    ("dh_level_rear_db", "Rear (RL/RR, Blue)"),
    ("dh_level_height_db", "Heights (TL/TR, USB)"),
    ("dh_sub_tap_db", "Sub Tap -> Altec USB"),
    ("dh_level_common_db", "Common (all 8)"),
)

HEX612_SET = SpeakerSet(
    name="hex612",
    n_channels=8,
    speaker_ids=("FL", "FR", "SL", "SR", "RL", "RR", "TL", "TR"),
    ring=("FL", "FR", "SR", "RR", "RL", "SL"),
    default_azimuths=(
        ("FL", -30.0),
        ("FR", 30.0),
        ("SL", -90.0),
        ("SR", 90.0),
        ("RL", -150.0),
        ("RR", 150.0),
        ("TL", -90.0),
        ("TR", 90.0),
    ),
    preset_prefix="desk_hex_612",
    full_range=True,
    whole_sample_delay=True,
    common_level_key="dh_level_common_db",
    level_groups=(
        ("front", "dh_level_front_db", "Front (FL/FR)", (0, 1)),
        ("side", "dh_level_side_db", "Side (SL/SR)", (2, 3)),
        ("rear", "dh_level_rear_db", "Rear (RL/RR)", (4, 5)),
        ("height", "dh_level_height_db", "Heights (TL/TR, USB)", (6, 7)),
    ),
    level_sliders=HEX612_LEVEL_SLIDERS,
    ambience_key="dh_rear_ambience_db",
    ambience_left_cols=(2, 4),
    ambience_right_cols=(3, 5),
    column_map_key="dh_column_map",
    beep_order=("FL", "FR", "SL", "SR", "RL", "RR", "TL", "TR"),
    pairs=(
        ("FL", "FR"),
        ("SL", "SR"),
        ("RL", "RR"),
        ("TL", "TR"),
        ("FL", "SL"),
        ("FR", "SR"),
        ("SL", "RL"),
        ("SR", "RR"),
    ),
    windows_names=("Front L", "Front R", "Center", "LFE", "Rear L", "Rear R", "Top L (USB)", "Top R (USB)"),
)

SPEAKER_SETS: Dict[str, SpeakerSet] = {
    QUAD_SET.name: QUAD_SET,
    HEX_SET.name: HEX_SET,
    HEX612_SET.name: HEX612_SET,
}
SPEAKER_SET_BY_CHANNELS: Dict[int, SpeakerSet] = {
    4: QUAD_SET,
    6: HEX_SET,
    8: HEX612_SET,
}


def speaker_set_for_channels(n_channels: int) -> SpeakerSet:
    """Return the `SpeakerSet` for `n_channels` (4 or 6); raises ValueError otherwise."""
    ss = SPEAKER_SET_BY_CHANNELS.get(int(n_channels))
    if ss is None:
        raise ValueError(f"unsupported speaker count {n_channels!r}; expected one of {tuple(SPEAKER_SET_BY_CHANNELS)}")
    return ss


def speaker_set_for_preset(preset: str) -> Optional[SpeakerSet]:
    """Return the `SpeakerSet` matching `preset`, or None."""
    for ss in SPEAKER_SETS.values():
        if ss.matches_preset(preset):
            return ss
    return None


def speaker_set_for_speakers(speakers: Sequence) -> Optional[SpeakerSet]:
    """Return the `SpeakerSet` whose exact ordered speaker IDs match `speakers`, or None."""
    for ss in SPEAKER_SETS.values():
        if ss.matches_speakers(speakers):
            return ss
    return None


def speaker_set_for_scene(scene) -> Optional[SpeakerSet]:
    """Return the `SpeakerSet` for `scene` when its preset (or 'custom') and exact speaker IDs match."""
    preset = str(getattr(scene, "layout_preset", "")).strip().lower()
    spks = getattr(scene, "speakers", None) or ()
    for ss in SPEAKER_SETS.values():
        if (ss.matches_preset(preset) or preset == "custom") and ss.matches_speakers(spks):
            return ss
    return None


def identity_map(n_channels: int) -> Tuple[int, ...]:
    return tuple(range(int(n_channels)))


def parse_column_map(spec, n_channels: int) -> Tuple[int, ...]:
    """Validate and return a permutation of `0..n_channels-1` as a tuple of ints."""
    n = int(n_channels)
    if n < 1:
        raise ValueError("n_channels must be >= 1")
    if spec is None:
        return identity_map(n)
    if isinstance(spec, str):
        s = spec.strip()
        if n == 4:
            if s == "back_panel_to_listener":
                return (0, 1, 2, 3)
            if s == "keys_to_listener":
                return (0, 1, 3, 2)
        parts = [p.strip() for p in s.replace(" ", ",").split(",") if p.strip()]
        try:
            vals = tuple(int(p) for p in parts)
        except ValueError as exc:
            raise ValueError(f"invalid column map {spec!r}") from exc
    elif isinstance(spec, (tuple, list)):
        vals_list = []
        for item in spec:
            if isinstance(item, bool) or not isinstance(item, int):
                raise ValueError(f"column map entries must be ints, got {item!r}")
            vals_list.append(item)
        vals = tuple(vals_list)
    else:
        raise ValueError(f"unsupported column map type: {type(spec).__name__}")
    if len(vals) != n or sorted(vals) != list(range(n)):
        raise ValueError(f"column map must be a permutation of 0..{n - 1}, got {vals!r}")
    return vals


def format_column_map(cmap: Sequence[int]) -> str:
    """Format an integer column map tuple as canonical comma-separated text."""
    return ",".join(str(int(c)) for c in cmap)


def _clamp_param(key: str, value) -> float:
    return float(PARAM_BY_KEY[key].validate(value, strict=False))


def hex_group_gains_db(common_db, front_db, side_db, rear_db) -> Tuple[float, float, float]:
    """Effective `(front_db, side_db, rear_db)` from the four Desk Hex sliders."""
    c = _clamp_param("dh_level_common_db", common_db)
    f = _clamp_param("dh_level_front_db", front_db)
    s = _clamp_param("dh_level_side_db", side_db)
    r = _clamp_param("dh_level_rear_db", rear_db)
    return (c + f, c + s, c + r)


def hex_level_gains(params: ParameterSet) -> Tuple[float, float, float]:
    """Linear `(front_gain, side_gain, rear_gain)` from a ParameterSet."""
    f_db, s_db, r_db = hex_group_gains_db(
        params["dh_level_common_db"],
        params["dh_level_front_db"],
        params["dh_level_side_db"],
        params["dh_level_rear_db"],
    )
    return (10.0 ** (f_db / 20.0), 10.0 ** (s_db / 20.0), 10.0 ** (r_db / 20.0))


def hex_levels_readout(params: ParameterSet) -> str:
    """Human-readable readout of effective Front / Side / Rear levels in dB."""
    f_db, s_db, r_db = hex_group_gains_db(
        params["dh_level_common_db"],
        params["dh_level_front_db"],
        params["dh_level_side_db"],
        params["dh_level_rear_db"],
    )
    return f"Front {f_db:+.1f} dB | Side {s_db:+.1f} dB | Rear {r_db:+.1f} dB"


def build_desk_hex_layout(
    radius_m: float = 1.0,
    listener_pos=(0.0, 0.0, 0.0),
    params: Optional[ParameterSet] = None,
    auto_align: bool = False,
) -> List[SpeakerSpec]:
    """Six full-range `SpeakerSpec` in order FL, FR, SL, SR, RL, RR at equal radius."""
    r = float(PARAM_BY_KEY["dh_radius_m"].validate(radius_m, strict=False))
    lx, ly, lz = float(listener_pos[0]), float(listener_pos[1]), float(listener_pos[2])
    spks: List[SpeakerSpec] = []
    for sid, az_deg in HEX_SET.default_azimuths:
        dx, dy, dz = sm.spherical_to_cartesian(az_deg, 0.0, r)
        sp = SpeakerSpec(sid, lx + dx, ly + dy, lz + dz, small=False)
        sp.aim_at((lx, ly, lz))
        spks.append(sp)
    if auto_align:
        import spatial_layout as sl
        lis = ListenerSpec()
        lis.position = (lx, ly, lz)
        sl.apply_auto_alignment(
            spks, lis, params if isinstance(params, ParameterSet) else ParameterSet(),
            aim_to_listener=True,
        )
    return spks


def make_desk_hex_preset(
    params: Optional[ParameterSet] = None,
    listener_pos=(0.0, 0.0, 0.0),
) -> List[SpeakerSpec]:
    """Build the `desk_hex` preset using `dh_radius_m` from the registry."""
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    return build_desk_hex_layout(ps["dh_radius_m"], listener_pos=listener_pos, params=ps, auto_align=False)


def hex612_group_gains_db(common_db, front_db, side_db, rear_db, height_db) -> Tuple[float, float, float, float]:
    """Effective `(front_db, side_db, rear_db, height_db)` from the Desk Hex 6.1.2 sliders."""
    c = _clamp_param("dh_level_common_db", common_db)
    f = _clamp_param("dh_level_front_db", front_db)
    s = _clamp_param("dh_level_side_db", side_db)
    r = _clamp_param("dh_level_rear_db", rear_db)
    h = _clamp_param("dh_level_height_db", height_db)
    return (c + f, c + s, c + r, c + h)


def build_desk_hex_612_layout(
    radius_m: float = 1.0,
    height_elev_deg: float = 45.0,
    listener_pos=(0.0, 0.0, 0.0),
    params: Optional[ParameterSet] = None,
    auto_align: bool = False,
    height_az_deg: Optional[float] = None,
) -> List[SpeakerSpec]:
    """Eight `SpeakerSpec` for 6.1.2 dome: FL, FR, SL, SR, RL, RR at 0 deg + TL, TR at ±height_az_deg, +height_elev_deg."""
    r = float(PARAM_BY_KEY["dh_radius_m"].validate(radius_m, strict=False))
    el = float(PARAM_BY_KEY["dh_height_elev_deg"].validate(height_elev_deg, strict=False))
    az_src = (params["dh_height_az_deg"] if (height_az_deg is None and isinstance(params, ParameterSet) and "dh_height_az_deg" in params) else (90.0 if height_az_deg is None else height_az_deg))
    haz = float(PARAM_BY_KEY["dh_height_az_deg"].validate(az_src, strict=False))
    lx, ly, lz = float(listener_pos[0]), float(listener_pos[1]), float(listener_pos[2])
    spks: List[SpeakerSpec] = []
    for sid, az_deg in HEX612_SET.default_azimuths:
        if sid == "TL": sp_az, sp_el = -haz, el
        elif sid == "TR": sp_az, sp_el = +haz, el
        else: sp_az, sp_el = az_deg, 0.0
        dx, dy, dz = sm.spherical_to_cartesian(sp_az, sp_el, r)
        sp = SpeakerSpec(sid, lx + dx, ly + dy, lz + dz, small=False)
        sp.aim_at((lx, ly, lz))
        spks.append(sp)
    if auto_align:
        import spatial_layout as sl
        lis = ListenerSpec()
        lis.position = (lx, ly, lz)
        sl.apply_auto_alignment(
            spks, lis, params if isinstance(params, ParameterSet) else ParameterSet(),
            aim_to_listener=True,
        )
    return spks


def hex612_levels_readout(params) -> str:
    c, f, s, r, h = (params["dh_level_common_db"], params["dh_level_front_db"], params["dh_level_side_db"], params["dh_level_rear_db"], params["dh_level_height_db"])
    sub = float(params["dh_sub_tap_db"])
    sub_txt = "OFF" if sub <= -60.0 else f"{sub:+.0f} dB"
    ef, es, er, eh = hex612_group_gains_db(c, f, s, r, h)
    return f"F {ef:+.1f} | S {es:+.1f} | R {er:+.1f} | H {eh:+.1f} dB | Sub {sub_txt}"


def make_desk_hex_612_preset(
    params: Optional[ParameterSet] = None,
    listener_pos=(0.0, 0.0, 0.0),
) -> List[SpeakerSpec]:
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    return build_desk_hex_612_layout(
        ps["dh_radius_m"], ps["dh_height_elev_deg"],
        listener_pos=listener_pos, params=ps, auto_align=False,
        height_az_deg=ps["dh_height_az_deg"],
    )
