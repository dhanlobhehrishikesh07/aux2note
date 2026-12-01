"""
tools/golden_spatial.py  (Aux2Note Spatial Audio v3 — Phase 0)

Generate / check golden spatial audio output for legacy v1 regression testing.

    python tools/golden_spatial.py          # (re)write tests/golden/spatial_v1_legacy.npz
    python tools/golden_spatial.py --check  # compare and print max error per case
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np
from track import Track
import spatial_audio as sa
import spatial_export as sexp
from spatial_scene import SpatialSceneV2

SR = 48000
DUR = 0.5
N = int(SR * DUR)
OUT = os.path.join(ROOT, "tests", "golden", "spatial_v1_legacy.npz")
CASES = ("headphones", "laptop", "surround_51", "bed_714")


def build_legacy_v1_scene_and_tracks(use_migrated_v2=True):
    """Build a deterministic 4-track moving 3D scene representing a v1 project.

    When `use_migrated_v2=True`, loads the v1 scene dict through `SpatialSceneV2.from_dict()`
    so the migration path (`panner = "legacy"`) is exercised end-to-end.
    """
    t_axis = np.arange(N, dtype=np.float64) / SR
    tracks = []
    specs = [
        ("Lead_Orbit", 330.0, "orbit_cw", 0.0, 15.0, 2.2, 12.0, 0.0),
        ("Pad_Spiral", 220.0, "spiral", 90.0, 25.0, 3.0, 8.0, 30.0),
        ("Perc_Fig8",  520.0, "figure8", -60.0, -10.0, 2.5, 10.0, 45.0),
        ("Bass_Static", 140.0, "static", -30.0, 0.0, 1.8, 0.0, 0.0),
    ]
    for name, freq, mode, az, el, rad, rpm, ph in specs:
        tr = Track(name, SR)
        sig = (0.20 * np.sin(2.0 * np.pi * freq * t_axis)).astype(np.float32)
        tr.load_from_array(sig, 0)
        tr.spatial.enabled = True
        tr.spatial.mode = mode
        tr.spatial.azimuth_deg = az
        tr.spatial.elevation_deg = el
        tr.spatial.distance = rad
        tr.spatial.orbit_radius = rad
        tr.spatial.speed_rpm = rpm
        tr.spatial.phase_deg = ph
        tr.spatial.room_send = 0.25
        tracks.append(tr)

    v1_dict = {
        "enabled": True,
        "listening_mode": "headphones",
        "master_rotation_deg": 0.0,
        "master_spin_rpm": 0.0,
        "room_wet": 0.24,
        "room_size": 0.55,
        "stage_radius": 5.0,
    }
    if use_migrated_v2:
        scene = SpatialSceneV2().from_dict(v1_dict)
    else:
        scene = sa.SpatialScene()
        scene.from_dict(v1_dict)
    return tracks, scene


def render_case(case, use_migrated_v2=True):
    tracks, scene = build_legacy_v1_scene_and_tracks(use_migrated_v2=use_migrated_v2)
    if case == "headphones":
        return sexp.render_spatial_stereo(tracks, SR, scene=scene, listening_mode="headphones", extra_tail_sec=0.1)
    if case == "laptop":
        return sexp.render_spatial_stereo(tracks, SR, scene=scene, listening_mode="laptop", extra_tail_sec=0.1)
    if case == "surround_51":
        return sexp.render_surround_bed(tracks, SR, scene=scene, layout_name="5.1", extra_tail_sec=0.1)
    if case == "bed_714":
        return sexp.render_surround_bed(tracks, SR, scene=scene, layout_name="7.1.4", extra_tail_sec=0.1)
    raise ValueError(f"Unknown case: {case}")


def main():
    if "--check" in sys.argv:
        ref = np.load(OUT)
        for k in CASES:
            err = float(np.max(np.abs(render_case(k) - ref[k])))
            print(f"{k:14s} max error {err:.3e}")
        return
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    np.savez_compressed(OUT, **{k: render_case(k, use_migrated_v2=False).astype(np.float32) for k in CASES})
    print("wrote", OUT, f"({os.path.getsize(OUT) // 1024} KB)")


if __name__ == "__main__":
    main()
