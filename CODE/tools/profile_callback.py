"""
Find out WHERE the audio callback time goes (Live Looper Pro 2.0).
Save this file in the tools\\ folder, then run from the project folder:

    python tools\\profile_callback.py --block 128 --minutes 2
    python tools\\profile_callback.py --block 128 --minutes 2 --nogc
    python tools\\profile_callback.py --quad --block 256 --minutes 1
    python tools\\profile_callback.py --quad --quad-tracks 100 --quad-fx --block 256

--quad (Desk Quad Phase D2b) runs the 4-speaker callback instead: output_mode multi_speakers,
desk_quad_rect layout, a 4-channel stream, --quad-tracks synthetic tracks (default 100, one in
twenty orbiting), optional --quad-fx (compressor + reverb + EQ on the master rack). It prints the
cost as a share of the block time (the plan wants the median under 50 %), also in the 10 s windows,
and the cProfile table.

It needs no sound card and no cable. It runs the same scenario as soak_test
(4 takes, all effects, master bus) as fast as the PC can, and prints:
  1. cost per 10-second window  -> does the load CREEP UP over time?
  2. spikes (callbacks over 2x the median) and how far apart they are
  3. the functions that use the most time (cProfile)
Paste the whole output back.
"""
import argparse
import cProfile
import gc
import io
import os
import pstats
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402
from tools.soak_test import make_engine, Schedule  # noqa: E402


def setup_quad(eng, rate, block, n_tracks, fx):
    """Desk quad scene on a 4-channel fake stream with `n_tracks` playing 3D tracks."""
    import desk_quad as dq
    from stream_config import StreamConfig
    from track import Track
    sc = eng.spatial_scene
    sc.params["output_mode"] = "multi_speakers"
    sc.params["panner"] = "vbap"
    sc.layout_preset = "desk_quad_rect"
    sc.speakers = dq.make_desk_quad_preset("desk_quad_rect", sc.params)
    eng.active_config = StreamConfig(sample_rate=rate, block_size=block, channels_out=4)
    eng.is_active = True
    eng.lookahead_enabled = False
    n = rate * 30
    t_ax = np.arange(n) / float(rate)
    for i in range(n_tracks):
        t = Track(f"Quad {i + 1}", rate)
        t.load_from_array((0.004 * np.sin(2 * np.pi * (150.0 + 11 * i) * t_ax)).astype(np.float32), 0)
        t.spatial.enabled = True
        if i % 20 == 0:
            t.spatial.mode = "orbit_cw"
            t.spatial.speed_rpm = 30.0 + i
            t.spatial.orbit_radius = 1.5
        else:
            t.spatial.mode = "static"
            t.spatial.azimuth_deg, t.spatial.distance = -170.0 + 3.5 * (i % 100), 1.0 + 0.02 * (i % 20)
        eng.add_track(t)
    if fx:
        for name in ("compressor", "reverb"):
            getattr(eng.master_fx_l, name).enabled = True
        for band in eng.master_fx_l.eq.bands:
            band.gain_db = 2.0
        eng.sync_master_fx()
    eng.quad_sync()
    eng.is_playing = True


def setup_hex(eng, rate, block, n_tracks, fx):
    """Desk hex scene on a 6-channel fake stream with `n_tracks` playing 3D tracks."""
    import speaker_sets as ssets
    from stream_config import StreamConfig
    from track import Track
    sc = eng.spatial_scene
    sc.params["output_mode"] = "multi_speakers"
    sc.params["panner"] = "vbap"
    sc.layout_preset = "desk_hex"
    sc.speakers = ssets.make_desk_hex_preset(sc.params)
    eng.active_config = StreamConfig(sample_rate=rate, block_size=block, channels_out=6)
    eng.is_active = True
    eng.lookahead_enabled = False
    n = rate * 30
    t_ax = np.arange(n) / float(rate)
    for i in range(n_tracks):
        t = Track(f"Hex {i + 1}", rate)
        t.load_from_array((0.004 * np.sin(2 * np.pi * (150.0 + 11 * i) * t_ax)).astype(np.float32), 0)
        t.spatial.enabled = True
        t.spatial.height_amp = 0.0
        if i % 20 == 0:
            t.spatial.mode = "orbit_cw"
            t.spatial.speed_rpm = 30.0 + i
            t.spatial.orbit_radius = 1.5
        else:
            t.spatial.mode = "static"
            t.spatial.azimuth_deg, t.spatial.distance = -170.0 + 3.5 * (i % 100), 1.0 + 0.02 * (i % 20)
        eng.add_track(t)
    if fx:
        for name in ("compressor", "reverb"):
            getattr(eng.master_fx_l, name).enabled = True
        for band in eng.master_fx_l.eq.bands:
            band.gain_db = 2.0
        eng.sync_master_fx()
    eng.quad_sync()
    eng.is_playing = True


def setup_hex612(eng, rate, block, n_tracks, fx, latency_mode="aligned", delay_ms=25.0):
    import types, speaker_sets as ssets, audio_engine as _ae
    from stream_config import StreamConfig
    from track import Track
    sc = eng.spatial_scene
    sc.params["output_mode"] = "multi_speakers"; sc.params["panner"] = "vbap"
    sc.params["dh612_latency_mode"] = str(latency_mode); sc.params["dh612_align_delay_ms"] = float(delay_ms)
    sc.layout_preset = "desk_hex_612"; sc.speakers = ssets.make_desk_hex_612_preset(sc.params)
    eng.active_config = StreamConfig(sample_rate=rate, block_size=block, channels_out=6)
    eng.is_active = True; eng.lookahead_enabled = False
    class _FakeOut:
        def __init__(self, **kw): self.samplerate = float(kw.get("samplerate", rate)); self.latency = 0.012
        def start(self): pass
        def stop(self): pass
        def close(self): pass
    orig_sd = _ae.sd
    _ae.sd = types.SimpleNamespace(OutputStream=_FakeOut, query_devices=lambda: [{"name": "Fake USB", "hostapi": 0, "max_output_channels": 2}], query_hostapis=lambda: [{"name": "Windows WASAPI"}])
    try: eng.set_secondary_output(0, device_name="Fake USB")
    finally: _ae.sd = orig_sd
    n = rate * 30; t_ax = np.arange(n) / float(rate)
    for i in range(n_tracks):
        t = Track(f"Hex612 {i + 1}", rate); t.load_from_array((0.004 * np.sin(2 * np.pi * (150.0 + 11 * i) * t_ax)).astype(np.float32), 0)
        t.spatial.enabled = True; t.spatial.elevation_deg = 25.0 * ((i % 3) - 1)
        if i % 20 == 0: t.spatial.mode = "orbit_cw"; t.spatial.speed_rpm = 30.0 + i; t.spatial.orbit_radius = 1.5
        else: t.spatial.mode = "static"; t.spatial.azimuth_deg, t.spatial.distance = -170.0 + 3.5 * (i % 100), 1.0 + 0.02 * (i % 20)
        eng.add_track(t)
    if fx:
        for name in ("compressor", "reverb"): getattr(eng.master_fx_l, name).enabled = True
        for band in eng.master_fx_l.eq.bands: band.gain_db = 2.0
        eng.sync_master_fx()
    eng.quad_sync(); eng.is_playing = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--block", type=int, default=128)
    ap.add_argument("--rate", type=int, default=48000)
    ap.add_argument("--minutes", type=float, default=2.0)
    ap.add_argument("--nogc", action="store_true", help="switch Python garbage collection off")
    ap.add_argument("--quad", action="store_true", help="profile the 4-speaker (desk quad) callback")
    ap.add_argument("--hex612", action="store_true", help="profile 8-speaker 6.1.2")
    ap.add_argument("--latency-mode", default="aligned", choices=("aligned", "live"))
    ap.add_argument("--hex", action="store_true", help="profile the 6-speaker (desk hex) callback")
    ap.add_argument("--quad-tracks", type=int, default=100, help="tracks in --quad / --hex mode (default 100)")
    ap.add_argument("--quad-fx", action="store_true", help="--quad / --hex: master compressor, reverb and EQ on")
    a = ap.parse_args()
    if a.nogc:
        gc.disable()
    block, rate = a.block, a.rate
    bt = block / float(rate)
    eng, tracks = make_engine(rate, block, offline=True)
    channels = 2
    if a.hex:
        channels = 6
        setup_hex(eng, rate, block, a.quad_tracks, a.quad_fx)
        sched = None
    elif a.quad:
        channels = 4
        setup_quad(eng, rate, block, a.quad_tracks, a.quad_fx)
        sched = None
    else:
        sched = Schedule(eng, tracks)
    n = int(a.minutes * 60 * rate / block)
    rng = np.random.RandomState(1)
    ax = np.arange(block) / float(rate)
    out = np.zeros((block, channels), dtype=np.float32)
    times = np.zeros(n)
    print(f"block {block} = {bt * 1000:.2f} ms, {n} blocks, gc {'OFF' if a.nogc else 'on'}")
    tick = max(1, int(0.1 * rate / block))
    for b in range(n):
        if b % tick == 0:
            if sched is not None:
                sched.tick(b * bt)
            eng.housekeeping()
        sig = (0.3 * np.sin(2 * np.pi * 220 * (ax + b * bt)) + 0.05 * rng.randn(block)).astype(np.float32)
        t0 = time.perf_counter()
        eng._callback(sig.reshape(-1, 1), out, block, None, None)
        times[b] = time.perf_counter() - t0

    if a.quad or a.hex or a.hex612:
        mode_lbl = "hex612" if a.hex612 else ("hex" if a.hex else "quad")
        print(f"{mode_lbl} mode: {'ON' if eng._quad is not None else 'OFF (' + str(eng._quad_state) + ')'}, "
              f"{len(eng._tracks_view)} tracks, master FX {'busy' if a.quad_fx else 'flat'}")
        print(f"median {100 * np.median(times) / bt:.1f} %  mean {100 * times.mean() / bt:.1f} %  "
              f"p99 {100 * np.percentile(times, 99) / bt:.1f} %  max {100 * times.max() / bt:.1f} % of the block time "
              f"(plan: median under 50 %)")
    print("\n1) COST PER 10 s OF AUDIO (does it creep up?)")
    per = int(10 / bt)
    for i in range(0, n, per):
        w = times[i:i + per]
        print(f"  {i * bt:6.0f} s  avg {1000 * w.mean():5.2f} ms  median {1000 * np.median(w):5.2f}  "
              f"max {1000 * w.max():6.2f}  late {int((w > bt).sum()):5d}")

    med = float(np.median(times))
    sp = np.where(times > 2 * med)[0]
    print(f"\n2) SPIKES (> 2x median {1000 * med:.2f} ms): {len(sp)} of {n}")
    if len(sp) > 3:
        gaps = np.diff(sp) * bt * 1000
        print(f"  gap between spikes: median {np.median(gaps):.0f} ms, "
              f"min {gaps.min():.0f} ms, max {gaps.max():.0f} ms")
        print("  first spike times (s):", ", ".join(f"{x * bt:.2f}" for x in sp[:10]))

    print("\n3) WHERE THE TIME GOES (20 s of audio, cProfile)")
    pr = cProfile.Profile()
    m = int(20 / bt)
    pr.enable()
    for b in range(m):
        eng._callback(sig.reshape(-1, 1), out, block, None, None)
    pr.disable()
    s = io.StringIO()
    pstats.Stats(pr, stream=s).sort_stats("tottime").print_stats(12)
    print("\n".join(l for l in s.getvalue().splitlines() if l.strip())[:3500])


if __name__ == "__main__":
    main()
