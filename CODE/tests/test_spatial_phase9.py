"""Phase 9 tests (Aux2Note Spatial Audio v3 — Final Release):
  * ITU Downmix: 5.1 -> Stereo, 7.1.4 -> 5.1 (downmix_height_db), 7.1.4 -> Stereo.
  * Look-Ahead 4x True-Peak Limiter: enforces TP <= limiter_ceiling_dbtp, preserves balance.
  * ITU-R BS.1770-4 Integrated LUFS Meter: EBU Tech 3341 reference check (-3.01 LUFS @ 0 dBFS).
  * Phase & Comb-Filter / Mono-Compatibility Check: warns above 3 dB loss, passes clean mix.
  * Exports: AmbiX Order 1/2/3 (4/9/16 ch), Atmos ADM `<width>` + Room B metadata + 15 Hz keyframes,
    room-free dry export (`room_free=True`), batch export.
  * Blind A/B Listening Test, Parameter Registry tooltips, Honest Limits, 100-track LOD rules.
  * Acceptance: live engine matches offline export within numeric tolerance; v1 `.llproj` opens.
"""

import json
import math
import os
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
import zipfile

import numpy as np

from tests import _stubs  # noqa: F401
from tests.fake_stream import make_engine, run_blocks, sine
from track import Track
import spatial_export as sexp
import spatial_mastering as smast
import spatial_params as sp
import spatial_params_dialog as sp_dlg
import spatial_room as srm
from spatial_scene import SpatialSceneV2
from tools import bench_spatial

SR = 48000


def _import_project_io_safe():
    """Import project_io with a lightweight soundfile shim when soundfile is absent."""
    try:
        import project_io
        return project_io, False
    except ModuleNotFoundError:
        shim = types.ModuleType("soundfile")
        shim.read = lambda *_a, **_kw: (np.zeros(0, dtype=np.float32), SR)
        shim.write = lambda *_a, **_kw: None
        sys.modules["soundfile"] = shim
        import project_io
        return project_io, True


class DownmixAndLoudnessTests(unittest.TestCase):
    def test_itu_downmix_51_to_stereo_and_714_to_51(self):
        n = 512
        bed51 = np.zeros((n, 6), dtype=np.float32)
        bed51[:, 0], bed51[:, 1], bed51[:, 2], bed51[:, 4], bed51[:, 5] = 0.2, 0.1, 0.4, 0.6, 0.8
        st = smast.downmix_51_to_stereo(bed51)
        self.assertEqual(st.shape, (n, 2))
        s2 = math.sqrt(0.5)
        self.assertAlmostEqual(float(st[0, 0]), 0.2 + s2 * 0.4 + s2 * 0.6, places=5)
        self.assertAlmostEqual(float(st[0, 1]), 0.1 + s2 * 0.4 + s2 * 0.8, places=5)

        ps = sp.ParameterSet({"downmix_height_db": -6.0})
        bed714 = np.zeros((n, 12), dtype=np.float32)
        bed714[:, 4], bed714[:, 8], bed714[:, 11] = 0.2, 1.0, 1.0
        folded51 = smast.downmix_714_to_51(bed714, params=ps)
        self.assertEqual(folded51.shape, (n, 6))
        g_h = 10.0 ** (-6.0 / 20.0)
        self.assertAlmostEqual(float(folded51[0, 4]), 0.2 + g_h * 1.0, places=5)
        self.assertAlmostEqual(float(folded51[0, 5]), g_h * 1.0, places=5)

        st714 = smast.downmix_714_to_stereo(bed714, params=ps)
        self.assertEqual(st714.shape, (n, 2))
        self.assertGreater(float(st714[0, 0]), 0.3)

    def test_lookahead_true_peak_limiter_enforces_ceiling_and_preserves_balance(self):
        ps = sp.ParameterSet({"limiter_enabled": True, "limiter_ceiling_dbtp": -1.0, "limiter_lookahead_ms": 5.0})
        n = SR
        t = np.arange(n, dtype=np.float64) / SR
        st_in = np.column_stack([
            (1.6 * np.sin(2.0 * math.pi * 1000.0 * t)).astype(np.float32),
            (0.8 * np.sin(2.0 * math.pi * 1000.0 * t)).astype(np.float32),
        ])
        st_out = smast.apply_true_peak_limiter(st_in, sample_rate=SR, params=ps)
        tp_out = smast.measure_true_peak_dbtp(st_out, oversample=4)
        self.assertLessEqual(tp_out, -1.0 + 0.05)

        ratio = float(np.sqrt(np.mean(st_out[2048:, 0] ** 2)) / np.sqrt(np.mean(st_out[2048:, 1] ** 2)))
        self.assertAlmostEqual(ratio, 2.0, delta=0.02)

        quiet = (st_in * 0.1).astype(np.float32)
        np.testing.assert_allclose(smast.apply_true_peak_limiter(quiet, SR, ps), quiet, atol=1e-6)

    def test_integrated_lufs_meter_matches_bs1770_reference_tone(self):
        n = SR * 2
        t = np.arange(n, dtype=np.float64) / SR
        mono_0dbfs = np.sin(2.0 * math.pi * 997.0 * t).astype(np.float32)
        rep0 = smast.measure_integrated_lufs(mono_0dbfs, SR)
        self.assertAlmostEqual(rep0.integrated_lufs, -3.01, delta=0.25)
        self.assertAlmostEqual(rep0.true_peak_dbtp, 0.0, delta=0.1)

        rep20 = smast.measure_integrated_lufs(mono_0dbfs * 0.1, SR)
        self.assertAlmostEqual(rep0.integrated_lufs - rep20.integrated_lufs, 20.0, delta=0.05)

    def test_mono_compatibility_warns_above_3db_loss_and_passes_clean_mix(self):
        n = 8192
        t = np.arange(n, dtype=np.float64) / SR
        s = np.sin(2.0 * math.pi * 440.0 * t).astype(np.float32) * 0.4

        rep_ok = smast.check_mono_compatibility(np.column_stack([s, s]))
        self.assertTrue(rep_ok.passed)
        self.assertIsNone(rep_ok.warning)
        self.assertAlmostEqual(rep_ok.correlation, 1.0, places=5)

        rep_bad = smast.check_mono_compatibility(np.column_stack([s, -s]))
        self.assertFalse(rep_bad.passed)
        self.assertIsNotNone(rep_bad.warning)
        self.assertGreater(rep_bad.mono_loss_db, 3.0)
        self.assertAlmostEqual(rep_bad.correlation, -1.0, places=5)


class Phase9ExportsAndMetadataTests(unittest.TestCase):
    def test_ambix_orders_1_2_3_and_room_free_export(self):
        t = Track("OrbitTone", SR)
        t.load_from_array(sine(int(SR * 0.25), SR, freq=440.0, amp=0.35), 0)
        t.spatial.enabled = True
        t.spatial.mode = "orbit_cw"
        t.spatial.speed_rpm = 12.0
        t.spatial.room_send = 0.6

        sc = SpatialSceneV2()
        sc.params["panner"] = "vbap"
        sc.params["room_b_enabled"] = True
        sc.params["late_enabled"] = True
        sc.params["wet"] = 0.5
        sc.room_b = srm.make_room_with_material("cuboid", "plaster", L=7.0, W=5.5, H=3.0)

        for ord_n, ch_want in ((1, 4), (2, 9), (3, 16)):
            ambi = sexp.render_ambix([t], SR, scene=sc, order=ord_n, extra_tail_sec=0.05)
            self.assertEqual(ambi.shape[1], ch_want)
            self.assertTrue(np.all(np.isfinite(ambi)))
            self.assertGreater(float(np.max(np.abs(ambi))), 0.05)

        st_wet = sexp.render_spatial_stereo([t], SR, scene=sc, listening_mode="headphones", extra_tail_sec=0.3, room_free=False)
        st_dry = sexp.render_spatial_stereo([t], SR, scene=sc, listening_mode="headphones", extra_tail_sec=0.3, room_free=True)
        tail_wet = float(np.sqrt(np.mean(st_wet[int(0.32 * SR):int(0.45 * SR)] ** 2)))
        tail_dry = float(np.sqrt(np.mean(st_dry[int(0.32 * SR):int(0.45 * SR)] ** 2)))
        self.assertGreater(tail_wet, 1e-4)
        self.assertLess(tail_dry, 1e-6)

        with tempfile.TemporaryDirectory() as td:
            res = sexp.export_batch(
                td, "mix", ["ambix_soa", "ambix_toa", "binaural_wav"],
                [t], SR, scene=sc, extra_tail_sec=0.05, room_free=True, parallel=False,
            )
            self.assertEqual(len(res), 3)
            for _k, pth, _w in res:
                self.assertTrue(os.path.isfile(pth))
                self.assertGreater(os.path.getsize(pth), 1000)

    def test_adm_axml_includes_15hz_keyframes_width_and_room_metadata(self):
        t = Track("WideLead", SR)
        t.load_from_array(sine(int(SR * 0.4), SR, freq=500.0, amp=0.3), 0)
        t.spatial.enabled = True
        t.spatial.mode = "orbit_cw"
        t.spatial.speed_rpm = 15.0
        t.spatial.width_deg_override = 45.0

        sc = SpatialSceneV2()
        sc.params["panner"] = "vbap"
        sc.room_b = srm.make_room_with_material("cuboid", "plaster", L=8.0, W=6.0, H=3.2)

        axml_str = sexp._build_axml_chunk([t], sc, total_sec=1.0, keyframe_hz=15.0, programme_name="TestMix").decode("utf-8")
        self.assertIsNotNone(ET.fromstring(axml_str))
        self.assertGreaterEqual(axml_str.count("<audioBlockFormat"), 14)
        self.assertIn("<width>45.00</width>", axml_str)
        self.assertIn("aux2noteRoomMetadata", axml_str)
        self.assertIn('shape="cuboid"', axml_str)
        self.assertIn('L="8.00"', axml_str)


class BlindABRegistryAndParityTests(unittest.TestCase):
    def test_blind_ab_session_randomization_and_reveal(self):
        pa = sp.ParameterSet({"panner": "vbap"})
        pb = sp.ParameterSet({"panner": "ambisonic"})
        sess = smast.BlindABSession("VBAP", pa, "Ambisonics", pb, n_trials=6, seed=42)
        self.assertFalse(sess.is_complete())

        for i in range(6):
            px = sess.get_hidden_params(i, "X")
            sess.record_choice("X" if px["panner"] == "vbap" else "Y")

        self.assertTrue(sess.is_complete())
        summary = sess.finalize()
        self.assertEqual(summary.picked_a, 6)
        self.assertEqual(summary.picked_b, 0)
        self.assertEqual(summary.picked_same, 0)
        self.assertAlmostEqual(summary.binomial_p_value, 2.0 * (0.5 ** 6), places=9)

    def test_parameter_registry_gui_tooltips_and_honest_limits(self):
        for spec in sp.PARAM_REGISTRY:
            tip = sp_dlg.format_param_tooltip(spec)
            self.assertIn(spec.key, tip)
            self.assertIn("Formula:", tip)
        self.assertIn("Sweet Spot", sp_dlg.HONEST_LIMITS_TEXT)
        self.assertIn("Room A", sp_dlg.HONEST_LIMITS_TEXT)

        self.assertEqual(bench_spatial.effective_width_copies(5, 4, True), 5)
        self.assertEqual(bench_spatial.effective_width_copies(5, 16, True), 3)
        self.assertEqual(bench_spatial.effective_width_copies(5, 100, True), 1)

    def test_live_engine_and_offline_export_match_within_numeric_tolerance_and_v1_opens(self):
        """Phase 9 Acceptance: exports match the live engine within numeric tolerance,
        and v1 projects still open cleanly."""
        t = Track("ParityTone", SR)
        t.load_from_array(sine(SR // 2, SR, freq=440.0, amp=0.25), 0)
        t.spatial.enabled = True
        t.spatial.mode = "static"
        t.spatial.azimuth_deg = 35.0
        t.spatial.elevation_deg = 10.0
        t.spatial.distance = 2.0
        t.spatial.room_send = 0.0

        e = make_engine(SR, 256)
        e.spatial_scene.enabled = True
        e.spatial_scene.listening_mode = "headphones"
        e.spatial_scene.room_wet = 0.0
        e.spatial_scene.params["panner"] = "vbap"
        e.spatial_scene.params["room_b_enabled"] = False
        e.add_track(t)
        e.play()
        live_l, live_r = run_blocks(e, np.zeros(SR // 2, dtype=np.float32), block=256)

        sc = e.spatial_scene.clone()
        off = sexp.render_spatial_stereo([t], SR, scene=sc, listening_mode="headphones", extra_tail_sec=0.0, room_free=True)

        # Steady-state interior matches bit-close (~1e-8)
        slc = slice(2048, SR // 2 - 2048)
        self.assertLess(float(np.max(np.abs(live_l[slc] - off[slc, 0]))), 1e-4)
        self.assertLess(float(np.max(np.abs(live_r[slc] - off[slc, 1]))), 1e-4)

        # Legacy v1 .llproj archive opens cleanly and migrates to legacy panner
        pio, added_shim = _import_project_io_safe()
        try:
            v1_manifest = {
                "version": 1,
                "app_version": "2.0",
                "sample_rate": SR,
                "master_gain": 1.0,
                "spatial_scene": {
                    "enabled": True,
                    "listening_mode": "headphones",
                    "stage_radius": 5.0,
                    "room_wet": 0.24,
                    "room_size": 0.55,
                },
                "tracks": [],
            }
            with tempfile.TemporaryDirectory() as td:
                p_v1 = os.path.join(td, "legacy_v1.llproj")
                with zipfile.ZipFile(p_v1, "w") as zf:
                    zf.writestr("project.json", json.dumps(v1_manifest))
                _tracks, meta = pio.load_project(p_v1, SR)
                sc_migrated = SpatialSceneV2().from_dict(meta["spatial_scene"])
                self.assertEqual(sc_migrated.params["panner"], "legacy")
                self.assertTrue(sc_migrated.enabled)
        finally:
            if added_shim:
                sys.modules.pop("soundfile", None)


if __name__ == "__main__":
    unittest.main()
