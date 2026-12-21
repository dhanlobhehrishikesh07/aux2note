"""Speaker set descriptors (HEX_PLAN H1): ids, angles, column count, level groups, preset prefix.

Output column = index in `ids` before `dh_column_map` is applied. The desk quad code still uses
its own constants; later phases make the shared code read these descriptors.
"""
from dataclasses import dataclass
from typing import Tuple

import hex_layout as hx
import spatial_math as sm
from spatial_scene import SpeakerSpec


@dataclass(frozen=True)
class SpeakerSet:
    name: str
    ids: Tuple[str, ...]
    azimuths_deg: Tuple[float, ...]                        # + = right
    level_groups: Tuple[Tuple[str, Tuple[str, ...]], ...]  # (group name, speaker ids)
    preset_prefix: str

    @property
    def n_columns(self) -> int:
        return len(self.ids)


QUAD = SpeakerSet(
    "quad", ("FL", "FR", "RL", "RR"), (-45.0, 45.0, -135.0, 135.0),   # nominal; real angles from geometry
    (("front", ("FL", "FR")), ("rear", ("RL", "RR"))), "desk_quad")

HEX = SpeakerSet(
    "hex", hx.NAMES, tuple(float(hx.AZIMUTH[n]) for n in hx.NAMES),
    (("front", ("FL", "FR")), ("side", ("SL", "SR")), ("rear", ("RL", "RR"))), "desk_hex")


def make_hex_layout(params, listener_pos=(0.0, 0.0, 0.0)):
    """Six full-range speakers on a circle of radius `dh_radius_m`, level with the ears."""
    r = float(params["dh_radius_m"])
    out = []
    for sid, az in zip(HEX.ids, HEX.azimuths_deg):
        d = sm.spherical_to_cartesian(az, 0.0, r)
        s = SpeakerSpec(sid, *(float(p) + float(q) for p, q in zip(listener_pos, d)))
        s.small = False
        s.aim_at(tuple(listener_pos))
        out.append(s)
    return out
