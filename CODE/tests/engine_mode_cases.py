"""Deterministic engine runs for the modes that must NOT change in Desk Quad Phase D2a.

`tests/golden/engine_modes_D1b.npz` was written with the Phase D1b `audio_engine.py` (before the
quad branch existed) by `python -m tests.engine_mode_cases write`.  `tests/test_quad_engine.py`
runs the same cases on the current engine and requires `array_equal` (error 0.000e+00).
Imports only the fake stream, tracks and scene: usable against any engine version.
"""
import os
import sys

import numpy as np

from tests import _stubs  # noqa: F401
from tests.fake_stream import make_engine, sine
from track import Track
from stream_config import StreamConfig

SR = 48000
BLK = 128
NBLOCKS = 48
GOLDEN = os.path.join(os.path.dirname(__file__), "golden", "engine_modes_D1b.npz")


def _tracks():
    n = SR
    a = Track("orbit", SR)
    a.load_from_array(sine(n, SR, freq=440.0, amp=0.25), 0)
    a.spatial.enabled = True
    a.spatial.mode = "orbit_cw"
    a.spatial.speed_rpm = 60.0
    a.spatial.orbit_radius = 2.0
    b = Track("plain", SR)
    b.load_from_array(sine(n, SR, freq=220.0, amp=0.2), 0)
    b.pan = -0.4
    c = Track("static", SR)
    c.load_from_array(sine(n, SR, freq=1100.0, amp=0.15), 0)
    c.spatial.enabled = True
    c.spatial.mode = "static"
    c.spatial.azimuth_deg, c.spatial.distance = 40.0, 1.5
    return [a, b, c]


# name -> (channels in the stream, output_mode, panner or None)
CASES = {
    "stereo_headphones": (2, "headphones", None),
    "four_ch_headphones": (4, "headphones", None),
    "stereo_multi_legacy": (2, "multi_speakers", "legacy"),
    "four_ch_multi_stereo_layout": (4, "multi_speakers", "vbap"),
    "stereo_speakers_xtc": (2, "stereo_speakers", None),
}


def run_case(name):
    channels, mode, panner = CASES[name]
    e = make_engine(SR, BLK)
    e.lookahead_enabled = False
    e.spatial_scene.params["output_mode"] = mode
    if panner is not None:
        e.spatial_scene.params["panner"] = panner
    e.active_config = StreamConfig(sample_rate=SR, block_size=BLK, channels_out=channels)
    e.is_active = True
    for t in _tracks():
        e.add_track(t)
    if hasattr(e, "quad_sync"):
        e.quad_sync()
    e.is_playing = True
    out = np.zeros((NBLOCKS * BLK, channels), dtype=np.float32)
    ind = np.zeros((BLK, 1), dtype=np.float32)
    for b in range(NBLOCKS):
        buf = np.ones((BLK, channels), dtype=np.float32)
        e._callback(ind, buf, BLK, None, None)
        out[b * BLK:(b + 1) * BLK] = buf
    return out


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "write":
    os.makedirs(os.path.dirname(GOLDEN), exist_ok=True)
    np.savez_compressed(GOLDEN, **{n: run_case(n) for n in CASES})
    print("wrote", GOLDEN)
