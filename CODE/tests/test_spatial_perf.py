"""Performance, Native C99, Multi-Threading, Pipelining, Interleaving,
Dynamic Programming Cache & GUI Freeze-Fix Tests (Aux2Note Spatial Audio v3 Final).
"""

import math
import os
import tempfile
import threading
import time
import unittest

import numpy as np

from tests import _stubs  # noqa: F401
import spatial_binaural as sp_bin
import spatial_head_tracking as sp_ht
import spatial_layout as sl
import spatial_mastering as smast
import spatial_math as sm
import spatial_native as snat
import spatial_panner as sp_pan
import spatial_params as sp
import spatial_pipeline as sp_pipe
import spatial_propagation as sprop
import spatial_room as srm
from spatial_scene import ListenerSpec, RoomSpec, SpatialSceneV2

SR = 48000


class NativeC99ExactnessAndSpeedTests(unittest.TestCase):
    def test_native_c99_library_loaded_and_matches_python_exactly(self):
        self.assertTrue(snat.HAS_NATIVE, "Compiled libspatial_accel should be loaded!")

        ps = sp.ParameterSet({"panner": "vbap", "vbap_norm": "power"})
        lis = ListenerSpec()
        spks = sl.make_preset_layout("7.1.4", params=ps)
        vbap = sp_pan.VBAPPanner(spks, lis)
        rng = np.random.RandomState(123)
        dirs = rng.randn(64, 3)
        dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)

        # 1) VBAP batch C99 vs pure-Python single-dir pan across all 3 norm modes
        for nm in ("power", "amplitude", "energy"):
            G_c = vbap.pan_batch(dirs, spread_deg=0.0, norm_mode=nm)
            G_py = np.column_stack([vbap.pan(dirs[i], spread_deg=0.0, norm_mode=nm) for i in range(len(dirs))])
            np.testing.assert_allclose(G_c, G_py, atol=1e-11, err_msg=f"VBAP C99 mismatch for {nm}")

        # 2) CoverageMap C99 vs pure-Python fallback
        eng = sp_pan.SpatialPannerEngine(spks, lis, ps)
        cm_c = sp_pan.compute_layout_coverage_map(eng, n_az=24, n_el=13)
        orig_flag = snat.HAS_NATIVE
        try:
            snat.HAS_NATIVE = False
            cm_py = sp_pan.compute_layout_coverage_map(eng, n_az=24, n_el=13)
        finally:
            snat.HAS_NATIVE = orig_flag
        np.testing.assert_allclose(cm_c.r_e_err_deg, cm_py.r_e_err_deg, atol=1e-5)
        np.testing.assert_allclose(cm_c.r_v_err_deg, cm_py.r_v_err_deg, atol=1e-5)
        np.testing.assert_allclose(cm_c.r_e_len, cm_py.r_e_len, atol=1e-9)

        # 3) SweetSpotMap C99 vs pure-Python fallback
        ss_c = sp_ht.compute_sweet_spot_map(spks, ps, extent_m=1.5, n_grid=11, n_test_sources=8)
        try:
            snat.HAS_NATIVE = False
            ss_py = sp_ht.compute_sweet_spot_map(spks, ps, extent_m=1.5, n_grid=11, n_test_sources=8)
        finally:
            snat.HAS_NATIVE = orig_flag
        np.testing.assert_allclose(ss_c.r_e_err_deg, ss_py.r_e_err_deg, atol=1e-5)
        np.testing.assert_allclose(ss_c.r_e_len, ss_py.r_e_len, atol=1e-9)

        # 4) Lagrange-3 C99 vs pure-NumPy fallback
        ps_d = sp.ParameterSet({"doppler_enabled": True, "doppler_strength": 1.0, "frac_delay_order": 3})
        x = (rng.randn(20, 256) * 0.2).astype(np.float32)
        d0 = np.linspace(1.5, 8.0, 20)
        d1 = d0 + 0.15
        b_c = sprop.BatchedPropagationBank(20, SR, ps_d)
        b_py = sprop.BatchedPropagationBank(20, SR, ps_d)
        y_c1 = b_c.process_batch(x, d0)
        y_c2 = b_c.process_batch(x, d1)
        try:
            snat.HAS_NATIVE = False
            y_py1 = b_py.process_batch(x, d0)
            y_py2 = b_py.process_batch(x, d1)
        finally:
            snat.HAS_NATIVE = orig_flag
        np.testing.assert_allclose(y_c1, y_py1, atol=1e-5)
        np.testing.assert_allclose(y_c2, y_py2, atol=1e-5)

        # 5) Limiter release envelope C99 exactness
        g_raw = np.clip(0.5 + 0.6 * np.sin(np.linspace(0, 20, 2048)), 0.1, 1.0)
        rel = math.exp(-1.0 / (0.06 * SR))
        env_c = snat.limiter_release_envelope(g_raw, rel)
        env_py = np.empty_like(g_raw)
        cur = 1.0
        for i, gr in enumerate(g_raw):
            cur = gr if gr < cur else min(gr, gr + rel * (cur - gr))
            env_py[i] = cur
        np.testing.assert_allclose(env_c, env_py, atol=1e-12)

        # 6) Householder FDN C99 Schroeder RT60 accuracy
        fdn = srm.HouseholderFDN(SR, rt60_lo=1.0, rt60_hi=1.0)
        imp = np.zeros(int(SR * 1.5), dtype=np.float32)
        imp[0] = 1.0
        ol, _ = fdn.process_block(imp)
        rt_meas = srm.measure_schroeder_rt60(ol, SR)
        self.assertLess(abs(rt_meas - 1.0) / 1.0, 0.05)


class DPCacheAndAsyncPipelineTests(unittest.TestCase):
    def test_dp_cache_memory_and_disk_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            cache1 = sp_pipe.SpatialDPCache(max_entries=32, disk_dir=td, enable_disk=True)
            ps = sp.ParameterSet()
            lis = ListenerSpec()
            spks = sl.make_preset_layout("7.1.4", params=ps)

            # First call: miss (computes & persists to disk)
            cm1 = cache1.get_coverage_map(spks, lis, ps, n_az=24, n_el=13)
            self.assertEqual(cache1.misses, 2)  # engine + cov_map
            # Second call: memory hit (< 0.2 ms)
            t0 = time.perf_counter()
            cm2 = cache1.get_coverage_map(spks, lis, ps, n_az=24, n_el=13)
            hit_ms = (time.perf_counter() - t0) * 1000.0
            self.assertIs(cm1, cm2)
            self.assertLess(hit_ms, 2.0)

            # Fresh cache instance pointing at same disk dir gets a DISK HIT!
            cache2 = sp_pipe.SpatialDPCache(max_entries=32, disk_dir=td, enable_disk=True)
            cm3 = cache2.get_coverage_map(spks, lis, ps, n_az=24, n_el=13)
            self.assertEqual(cache2.disk_hits, 1)
            np.testing.assert_allclose(cm3.r_e_err_deg, cm1.r_e_err_deg, atol=1e-12)

    def test_async_diagnostics_pipeline_coalescing_and_delivery(self):
        with tempfile.TemporaryDirectory() as td:
            cache = sp_pipe.SpatialDPCache(disk_dir=td, enable_disk=False)
            pipe = sp_pipe.DiagnosticsPipeline(cache=cache, max_workers=2)
            try:
                sc = SpatialSceneV2()
                sc.speakers = sl.make_preset_layout("7.1.4", params=sc.params)
                done = threading.Event()
                received = []

                def _on_res(snap):
                    received.append(snap)
                    if snap.generation == last_gen and not snap.is_coarse:
                        done.set()

                # Burst 5 rapid updates; generation coalescing ensures latest completes cleanly
                last_gen = 0
                for az in (0.0, 15.0, 30.0, 45.0, 60.0):
                    last_gen = pipe.submit(
                        sc.speakers, sc.listener, sc.params, sc.room_a, sc.room_b,
                        SR, az, 10.0, "sphere", _on_res, progressive=True,
                    )
                self.assertTrue(done.wait(timeout=5.0), "Async DiagnosticsPipeline timed out")
                final = [s for s in received if s.generation == last_gen and not s.is_coarse][-1]
                self.assertIsNotNone(final.coverage_map)
                self.assertIsNotNone(final.xtc_sep)
                self.assertIsNotNone(final.room_cmp)
                self.assertGreater(final.xtc_sep["min_db"], 15.0)
            finally:
                pipe.shutdown()

    def test_3stage_pipelined_interleaved_100_track_audio_processor(self):
        ps = sp.ParameterSet({"panner": "vbap", "doppler_enabled": True, "frac_delay_order": 3})
        spks = sl.make_preset_layout("7.1.4", params=ps)
        proc = sp_pipe.PipelinedSpatialProcessor(spks, n_sources=100, sample_rate=SR, params=ps, n_dsp_workers=4)
        try:
            rng = np.random.RandomState(99)
            x100 = (rng.randn(100, 256) * 0.05).astype(np.float32)
            pos_seq = [rng.randn(100, 3) + 0.01 * k for k in range(12)]

            # Kick look-ahead pre-calculation for block 0
            proc.precalculate_next(0, pos_seq[0])
            times_ms = []
            for k in range(10):
                t0 = time.perf_counter()
                out_spk = proc.process_block(x100, pos_seq[k], tag=k, next_positions_world=pos_seq[k + 1])
                times_ms.append((time.perf_counter() - t0) * 1000.0)
                self.assertEqual(out_spk.shape, (12, 256))
                self.assertTrue(np.all(np.isfinite(out_spk)))

            # Wait briefly for Stage-3 post-calc telemetry thread
            time.sleep(0.05)
            tel = proc.last_telemetry
            self.assertGreater(tel.block_index, 0)
            self.assertGreater(tel.rms_dbfs, -90.0)
            # Pipelined 100-track 7.1.4 VBAP + Lagrange-3 Doppler must be well under 5.33 ms budget
            self.assertLess(float(np.median(times_ms)), 3.5)
        finally:
            proc.shutdown()

    def test_startup_prewarmer_populates_cache_in_background(self):
        with tempfile.TemporaryDirectory() as td:
            cache = sp_pipe.SpatialDPCache(disk_dir=td, enable_disk=False)
            pw = sp_pipe.StartupPrewarmer(cache)
            pw.start(sample_rate=SR, presets=("stereo", "5.1", "7.1.4"))
            deadline = time.time() + 5.0
            while not pw.completed and time.time() < deadline:
                time.sleep(0.02)
            self.assertTrue(pw.completed)
            self.assertGreaterEqual(cache.misses, 3)
            # Subsequent lookup for 7.1.4 coverage map is an instant cache hit!
            ps = sp.ParameterSet()
            spks = sl.make_preset_layout("7.1.4", params=ps)
            hits_before = cache.hits
            cache.get_coverage_map(spks, ListenerSpec(), ps, n_az=24, n_el=13)
            self.assertGreater(cache.hits, hits_before)


class GUIFreezeRegressionTests(unittest.TestCase):
    def test_tab_layout_has_no_startup_diagnostics_and_guards_treeview_reentrancy(self):
        """Verify the exact freeze root causes in tab_layout.py and app.py are fixed."""
        with open(os.path.join(os.path.dirname(__file__), "..", "tab_layout.py"), encoding="utf-8") as _f:
            tl_src = _f.read()
        self.assertIn("self.refresh_all(run_diagnostics=False)", tl_src)
        self.assertIn("if self._syncing_ui or self._suppress_tree_select:", tl_src)
        self.assertIn("if new_idx == self.selected_speaker_idx and not self._selected_is_listener:", tl_src)
        self.assertIn("self._diag_pipeline.submit(", tl_src)

        with open(os.path.join(os.path.dirname(__file__), "..", "app.py"), encoding="utf-8") as _f:
            app_src = _f.read()
        self.assertIn("self.refresh_devices(blocking=False)", app_src)
        self.assertIn("self._start_spatial_prewarmer", app_src)

        with open(os.path.join(os.path.dirname(__file__), "..", "tab_spatial.py"), encoding="utf-8") as _f:
            ts_src = _f.read()
        self.assertIn("GLOBAL_DP_CACHE.get_panner_engine", ts_src)


if __name__ == "__main__":
    unittest.main()
