#!/usr/bin/env python3
"""
tools/render_3d.py
Standalone offline 3D Spatial / Surround / Dolby Atmos ADM BWF batch renderer
for Live Looper Pro (.llproj) projects — designed for heavy 100+ instrument
arrangements so you can render offline at full CPU speed without opening the GUI.

Examples:
    python tools/render_3d.py my_song.llproj --out exports/
    python tools/render_3d.py my_song.llproj --out exports/ --preset carousel
    python tools/render_3d.py my_song.llproj --out exports/ --formats all
    python tools/render_3d.py my_song.llproj --out exports/ --preset counter_rings --master-spin-rpm 2.0
"""

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from effects import EffectsChain
import spatial_audio as sa
import spatial_export as sexp


def parse_args(argv=None):
    all_keys = [k for k, _, _ in sexp.EXPORT_FORMATS]
    preset_keys = [k for k, _ in sa.BULK_PRESETS]
    ap = argparse.ArgumentParser(
        description="Offline 3D Spatial / Surround / Dolby Atmos renderer for .llproj files.",
    )
    ap.add_argument("project", help="Path to a .llproj project file")
    ap.add_argument("-o", "--out", default=None, help="Output folder (default: <project_dir>/exports_3d)")
    ap.add_argument("--name", default=None, help="Base filename (default: project filename)")
    ap.add_argument(
        "--formats",
        default="binaural_mp3,binaural_wav,laptop_mp3,atmos_adm",
        help="Comma-separated formats from: " + ", ".join(all_keys) + " (or 'all')",
    )
    ap.add_argument(
        "--preset",
        choices=preset_keys,
        default=None,
        help="Optional bulk 3D choreography preset applied to all tracks before rendering",
    )
    ap.add_argument("--master-rot-deg", type=float, default=None, help="Override master stage rotation angle (deg)")
    ap.add_argument("--master-spin-rpm", type=float, default=None, help="Override continuous stage spin (RPM)")
    ap.add_argument("--room-wet", type=float, default=None, help="Override 3D room reflection wet level (0..1)")
    ap.add_argument("--loops", type=int, default=1, help="Number of arrangement loops to render (default 1)")
    ap.add_argument("--tail", type=float, default=1.5, help="Extra tail seconds after arrangement end (default 1.5)")
    ap.add_argument("--bitrate", type=int, default=320, help="MP3 bitrate kbps (default 320)")
    ap.add_argument("--adm-hz", type=float, default=15.0, help="Dolby Atmos ADM keyframe rate Hz (default 15)")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    proj_path = os.path.abspath(args.project)
    if not os.path.isfile(proj_path):
        print(f"ERROR: Project file not found: {proj_path}", file=sys.stderr)
        return 2

    all_keys = [k for k, _, _ in sexp.EXPORT_FORMATS]
    if args.formats.strip().lower() == "all":
        fmts = all_keys
    else:
        fmts = [x.strip() for x in args.formats.split(",") if x.strip()]
        bad = [k for k in fmts if k not in all_keys]
        if bad:
            print(f"ERROR: Unknown format(s): {', '.join(bad)}. Valid: {', '.join(all_keys)}", file=sys.stderr)
            return 2

    import project_io
    print(f"Loading project: {proj_path}")
    tracks, transport = project_io.load_project(proj_path)
    sr = int(transport.get("sample_rate", 48000))
    master_gain = float(transport.get("master_gain", 1.0))
    master_fx = EffectsChain(sr)
    if transport.get("master_fx"):
        master_fx.from_dict(transport["master_fx"])

    scene = sa.SpatialScene()
    if transport.get("spatial_scene"):
        scene.from_dict(transport["spatial_scene"])

    if args.preset:
        print(f"Applying 3D bulk preset '{args.preset}' to {len(tracks)} track(s)...")
        sa.apply_bulk_preset(tracks, args.preset)
    if args.master_rot_deg is not None:
        scene.master_rotation_deg = args.master_rot_deg
    if args.master_spin_rpm is not None:
        scene.master_spin_rpm = args.master_spin_rpm
    if args.room_wet is not None:
        scene.room_wet = sa.clamp(args.room_wet, 0.0, 1.0)

    out_dir = args.out or os.path.join(os.path.dirname(proj_path), "exports_3d")
    base_name = args.name or os.path.splitext(os.path.basename(proj_path))[0]

    n_3d = sum(1 for t in tracks if t.spatial.enabled)
    arr_sec = max((t.end_offset for t in tracks), default=0) / float(sr)
    print(f"Tracks: {len(tracks)} ({n_3d} in 3D) | Length: {arr_sec:.2f} s @ {sr} Hz")
    print(f"Formats: {', '.join(fmts)}")
    print(f"Output folder: {os.path.abspath(out_dir)}")

    t0 = time.perf_counter()
    last_msg = [""]

    def on_prog(frac, msg):
        pct = int(round(frac * 100))
        line = f"  [{pct:3d}%] {msg}"
        if line != last_msg[0]:
            print(line)
            last_msg[0] = line

    results = sexp.export_batch(
        out_dir, base_name, fmts, tracks, sr,
        scene=scene, loop_count=args.loops, master_gain=master_gain,
        master_fx=master_fx, extra_tail_sec=args.tail,
        mp3_bitrate=args.bitrate, adm_keyframe_hz=args.adm_hz,
        progress_cb=on_prog,
    )
    dt = time.perf_counter() - t0
    print(f"\nFinished {len(results)} file(s) in {dt:.1f} s:")
    for key, out_path, warn in results:
        size_mb = os.path.getsize(out_path) / (1024.0 * 1024.0)
        note = f"  [WARN: {warn}]" if warn else ""
        print(f"  - {key:<14s} -> {out_path} ({size_mb:.2f} MB){note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
