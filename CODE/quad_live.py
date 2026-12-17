"""Quad 4.0 Phase 2: live 3D panning onto the 4 speakers FL, FR, RL, RR.

Used only by the direct mixer, only when the stream has 4 output channels and
the layout is the multi_speakers quad layout. Pure numpy, no sound card.

Channel order of the bus is FL, FR, RL, RR (device channels 0..3). Speakers are
found by their layout ID, never by list order. Each source keeps its own gain
vector between blocks and ramps linearly across the block (no zipper noise).
"""
import numpy as np

from spatial_panner import SpatialPannerEngine, GainVectorSmoother
from stream_config import QUAD_IDS


def _unit_dir(az_deg, el_deg):
    az = np.radians(az_deg)
    el = np.radians(min(89.9, max(-89.9, el_deg)))
    ce = np.cos(el)
    return ce * np.sin(az), ce * np.cos(az), np.sin(el)


class QuadRouter:
    def __init__(self):
        self._key = None
        self._engine = None
        self._idx = None          # panner output index for FL, FR, RL, RR
        self._smoothers = {}      # id(track) -> GainVectorSmoother(4)
        self._ok = False

    def reset(self):
        for s in self._smoothers.values():
            s.reset()

    @staticmethod
    def _make_key(scene):
        p = scene.params
        return (
            tuple((str(s.id), s.x, s.y, s.z, bool(s.enabled)) for s in scene.speakers),
            (scene.listener.x, scene.listener.y, scene.listener.z),
            str(p["output_mode"]), str(p["panner"]), str(p["vbap_norm"]),
            float(p["vbap_spread_deg"]), float(p["ref_distance_m"]),
            float(p["min_distance_m"]), float(p["distance_law_exp"]),
        )

    def sync(self, scene):
        """True when the scene is a valid quad layout. Rebuilds the panner only
        when the layout or panning settings changed (cheap tuple compare)."""
        try:
            key = self._make_key(scene)
        except Exception:
            self._ok = False
            return False
        if key == self._key:
            return self._ok
        self._key = key
        self._smoothers.clear()
        self._ok = False
        self._engine = None
        try:
            if key[2] != "multi_speakers":
                return False
            enabled = [str(s.id) for s in scene.speakers if s.enabled]
            if sorted(enabled) != sorted(QUAD_IDS):
                return False
            eng = SpatialPannerEngine(scene.speakers, scene.listener, scene.params)
            names = [str(s.id) for s in eng.speakers]
            self._idx = [names.index(n) for n in QUAD_IDS]
            self._engine = eng
            self._ok = True
        except Exception:
            self._ok = False
        return self._ok

    def gains(self, az, el, dist, track_gain):
        """(4,) FL, FR, RL, RR gain vector for one source (no smoothing)."""
        eng = self._engine
        p = eng.params
        d = _unit_dir(az, el)
        g = eng.pan_direction(np.asarray(d, dtype=np.float64))
        r_ref = max(1e-6, float(p["ref_distance_m"]))
        r_min = max(1e-6, float(p["min_distance_m"]))
        gd = (r_ref / max(float(dist), r_min)) ** float(p["distance_law_exp"])
        return np.asarray([g[i] for i in self._idx], dtype=np.float32) * np.float32(gd * track_gain)

    def render(self, keys, src_mat, az, el, dist, gain, bus):
        """Add every source in src_mat[:len(keys)] into bus (frames, 4)."""
        for j, key in enumerate(keys):
            sm = self._smoothers.get(key)
            if sm is None:
                sm = self._smoothers[key] = GainVectorSmoother(4)
            sm.apply_add(src_mat[j], self.gains(az[j], el[j], dist[j], gain[j]), bus)
