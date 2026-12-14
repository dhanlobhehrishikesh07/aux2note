"""
Minimal, TESTED example: build a Live Looper Pro .llproj from scratch with your own project_io code.
Run:  python minimal_llproj_example.py  /path/to/aux2note/CODE  out.llproj
It writes 3 mono tracks and uses every feature the big orchestral build used:
per-track EQ + compressor, colour, 3D seat + keyframed motion path, a virtual hall (Room B), master EQ/compressor, loop region.
"""
import sys, os, numpy as np
CODE = sys.argv[1] if len(sys.argv) > 1 else "aux2note/CODE"
OUT  = sys.argv[2] if len(sys.argv) > 2 else "example.llproj"
sys.path.insert(0, CODE)
import project_io, spatial_audio as sa
from tests.fake_stream import make_engine          # headless engine used by your own tests (no audio device needed)
from track import Track
from spatial_scene import RoomSpec, SurfaceSpec

SR = 48000                                           # project sample rate. Audio is stored as MONO 32-bit float WAV per track.
t = np.arange(int(4 * SR)) / SR
def tone(f, amp=.5):                                 # a plucked-ish test tone
    return (amp * np.sin(2*np.pi*f*t) * np.exp(-t*1.2)).astype(np.float32)

e = make_engine(SR, 64)                              # 1) engine (holds tracks, master chain, spatial scene, loop, master gain)

def add(name, audio, offset_sec, az, el, dist, colour, eq, comp=None):
    tk = Track(name, SR)
    tk.load_from_array(audio, int(offset_sec * SR))  # 2) audio (mono float32) + start offset in SAMPLES
    tk.gain = 1.0; tk.pan = 0.0; tk.color = colour   # 3) mixer fields
    fx = tk.effects.to_dict()                        # 4) per-track effects: edit the dict, load it back with from_dict()
    for band, g in zip(fx["eq"]["bands"], eq): band["gain_db"] = float(g)   # bands: 60 Hz lowshelf, 250, 1k, 4k peaks, 12k highshelf
    fx["eq"]["enabled"] = True
    if comp: fx["compressor"].update(enabled=True, threshold_db=comp[0], ratio=comp[1], attack_ms=comp[2], release_ms=comp[3], makeup_db=comp[4])
    tk.effects.from_dict(fx)
    sp = tk.spatial                                  # 5) 3D: static seat + a keyframed path (time_sec, x, y, z). +Y = in front, az<0 = left
    sp.enabled = True; sp.azimuth_deg = az; sp.elevation_deg = el; sp.distance = dist; sp.room_send = .3; sp.spread = .2
    sp.mode = "recorded"; sp.path_loop = False
    pts = []
    for k in np.arange(0, 6.0, .25):                 # gentle sway: +-2 degrees, 4 s period (keyframes every 0.25 s)
        x, y, z = sa.spherical_to_cartesian(az + 2*np.sin(2*np.pi*k/4), el, dist)
        pts.append((float(k), float(x), float(y), float(z)))
    sp.recorded_path = pts
    e.add_track(tk)

add("Violins",  tone(440),   0.0, -30, 6, 4.5, "#ff3388", (-9,-1.5,0,1,1.5))
add("Flute",    tone(660),   0.5, -12, 10, 7.0, "#2ca02c", (-9,-1,0,1,1))
add("Trumpet",  tone(523.25),1.0,  12, 16, 10., "#ff9900", (-6,-1.5,0,-.5,0), comp=(-12,2.0,20,200,.5))

sc = e.spatial_scene                                 # 6) the virtual hall + scene parameters
sc.enabled = True; sc.listening_mode = "headphones"
sc.room_b = RoomSpec(shape="cuboid", L=44.0, W=30.0, H=16.0, surfaces=[SurfaceSpec("left","plaster"), SurfaceSpec("right","plaster"),
            SurfaceSpec("front","plaster"), SurfaceSpec("back","curtain"), SurfaceSpec("floor","wood_floor"), SurfaceSpec("ceiling","plaster")])
for k, v in (("room_b_enabled", True), ("wet", .24), ("ref_distance_m", 5.0), ("distance_law_exp", .5), ("er_order", 2),
             ("limiter_enabled", True), ("limiter_ceiling_dbtp", -1.0), ("doppler_enabled", False)): sc.params[k] = v

master = e.master_fx_l.to_dict()                     # 7) master chain (NOTE: save_project writes master_fx_l only)
master["eq"]["enabled"] = True; master["eq"]["bands"][4].update(freq=6000, gain_db=2.0)
master["compressor"].update(enabled=True, threshold_db=-6.0, ratio=1.5, attack_ms=30.0, release_ms=300.0, makeup_db=.5)
e.master_fx_l.from_dict(master); e.master_fx_r.from_dict(master)
e.loop_enabled = False; e.loop_start = 0; e.loop_end = int(5 * SR)    # 8) transport
e.master_gain = 0.5

project_io.save_project(OUT, e)                      # 9) write. -> zip: project.json + track_NN_<id>.wav (float32 mono)

tracks, transport = project_io.load_project(OUT, SR) # 10) ALWAYS reload with YOUR loader and check
assert len(tracks) == 3 and transport["master_gain"] == 0.5
assert all(tr.spatial.enabled and tr.spatial.mode == "recorded" and len(tr.spatial.recorded_path) == 24 for tr in tracks)
assert tracks[2].effects.compressor.enabled and tracks[0].effects.eq.to_dict()["bands"][0]["gain_db"] == -9.0
print("OK: wrote and re-loaded", OUT, "(%.1f MB)" % (os.path.getsize(OUT)/1e6), "| tracks:", [tr.name for tr in tracks])
