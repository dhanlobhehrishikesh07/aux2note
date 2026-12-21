"""Desk Hex Phase H5: LiveSpeakerRenderer for 6 speakers (whole-sample delay, fold off,
matches render_hex_bed within 1e-5, zero allocation, 100-source benchmark)."""
import time
import tracemalloc
import unittest

import numpy as np

import spatial_export as se
import spatial_layout as sl
from spatial_quad_live import LiveSpeakerRenderer
from spatial_scene import SpatialSceneV2
from track import Track

SR = 48000


def make_scene():
    sc = SpatialSceneV2()
    sc.layout_preset = "desk_hex"
    sc.params["output_mode"] = "multi_speakers"
    sc.params["panner"] = "vbap"
    sc.params["vbap_spread_deg"] = 0.0
    sc.speakers = sl.make_preset_layout("desk_hex", params=sc.params)
    delays = [0.0, 0.5, 1.25, 2.0, 0.75, 1.5]
    gains = [0.0, -1.5, -3.0, -2.0, -0.5, -2.5]
    pols = [1, 1, -1, 1, 1, -1]
    for sp, d, g, p in zip(sc.speakers, delays, gains, pols):
        sp.delay_ms = d
        sp.gain_db = g
        sp.polarity = p
    return sc


class HexLiveRendererH5Tests(unittest.TestCase):
    def test_hex_auto_disables_fold_and_enables_whole_sample_delay(self):
        sc = make_scene()
        sc.params["bass_mgmt_enabled"] = True
        sc.speakers[2].small = True
        r = LiveSpeakerRenderer(sc.speakers, SR, params=sc.params, max_block=1024)
        self.assertEqual(r.n_speakers, 6)
        self.assertTrue(r.whole_sample_delay)
        self.assertFalse(r._fold_active)
        self.assertIsNone(r._fold)

    def test_live_equals_offline_render_hex_bed_within_1e5_for_all_block_sizes(self):
        sc = make_scene()
        n = 4096
        t_ax = np.arange(n) / float(SR)
        s1 = (0.35 * np.sin(2.0 * np.pi * 260.0 * t_ax)).astype(np.float32)
        s2 = (0.25 * np.sin(2.0 * np.pi * 440.0 * t_ax)).astype(np.float32)
        s2[1024:2048] = 0.0

        t1 = Track("T1", SR)
        t1.load_from_array(s1, 0)
        t1.spatial.enabled = True
        t1.spatial.mode = "static"
        t1.spatial.azimuth_deg = -45.0
        t1.spatial.distance = 1.2
        t1.spatial.height_amp = 0.0

        t2 = Track("T2", SR)
        t2.load_from_array(s2, 0)
        t2.spatial.enabled = True
        t2.spatial.mode = "orbit_cw"
        t2.spatial.orbit_radius = 1.0
        t2.spatial.speed_rpm = 45.0
        t2.spatial.height_amp = 0.0

        for blk in (64, 256, 1024, 333):
            off = se.render_hex_bed([t1, t2], SR, scene=sc, extra_tail_sec=0.0, block_size=blk, master_gain=0.9)
            rend = LiveSpeakerRenderer(sc.speakers, SR, params=sc.params, max_block=blk, max_sources=8, master_gain=0.9)
            live = np.zeros((n, 6), dtype=np.float32)
            out_buf = np.zeros((blk, 6), dtype=np.float32)
            pos = 0
            while pos < n:
                m = min(blk, n - pos)
                t_mid = (pos + 0.5 * m) / float(SR)
                srcs = np.stack([s1[pos:pos + m], s2[pos:pos + m]], axis=0)
                pts = np.array([t1.spatial.evaluate(t_mid)[:3], t2.spatial.evaluate(t_mid)[:3]], dtype=np.float64)
                rend.process(srcs, pts, out_buf)
                live[pos:pos + m] = out_buf[:m]
                pos += m
            err = float(np.max(np.abs(live.astype(np.float64) - off.astype(np.float64))))
            self.assertLess(err, 1e-5, f"blk={blk} max err={err}")

    def test_zero_allocation_in_process_with_gains(self):
        sc = make_scene()
        blk = 256
        k = 16
        rend = LiveSpeakerRenderer(sc.speakers, SR, params=sc.params, max_block=blk, max_sources=32)
        srcs = np.random.default_rng(7).standard_normal((k, blk)).astype(np.float32) * 0.1
        pts = np.array([[np.sin(i), np.cos(i), 0.0] for i in range(k)], dtype=np.float64)
        gains = rend.compute_gains(pts)
        out = np.zeros((blk, 6), dtype=np.float32)
        for _ in range(10):
            rend.process_with_gains(srcs, gains, out)
        tracemalloc.start()
        try:
            base, _ = tracemalloc.get_traced_memory()
            tracemalloc.reset_peak()
            for _ in range(500):
                rend.process_with_gains(srcs, gains, out)
            cur, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertLess(cur - base, 1024, f"memory grew by {cur - base} bytes")
        self.assertLess(peak - base, 8192, f"transient allocation of {peak - base} bytes")

    def test_100_sources_benchmark(self):
        sc = make_scene()
        blk = 256
        k = 100
        rend = LiveSpeakerRenderer(sc.speakers, SR, params=sc.params, max_block=blk, max_sources=128)
        srcs = np.random.default_rng(3).standard_normal((k, blk)).astype(np.float32) * 0.01
        pts = np.array([[np.sin(i * 0.1), np.cos(i * 0.1), 0.0] for i in range(k)], dtype=np.float64)
        gains = rend.compute_gains(pts)
        out = np.zeros((blk, 6), dtype=np.float32)
        for _ in range(5):
            rend.process_with_gains(srcs, gains, out)
        times = []
        for _ in range(40):
            t0 = time.perf_counter()
            rend.process_with_gains(srcs, gains, out)
            times.append(time.perf_counter() - t0)
        bt = blk / float(SR)
        share = float(np.median(times)) / bt
        print(f"  [H5 bench] 6-speaker live core 100 sources blk=256: {100 * share:.1f}% of block time")
        self.assertLess(share, 0.25, f"median {100 * share:.1f}% of block time (limit 25%)")


if __name__ == "__main__":
    unittest.main()
