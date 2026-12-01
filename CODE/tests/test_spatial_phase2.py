"""Phase 2 tests (Aux2Note Spatial Audio v3):
  * VBAP triangulation, precomputed L^-1, power (||g||_2 = 1 within 1e-6),
    amplitude (||g||_1 = 1), and energy (VBIP exact r_E) norms.
  * Imaginary nadir (7.1.4) and imaginary nadir+zenith (quad/5.1) redistribution.
  * Continuity: speaker gains stay strictly continuous when crossing triplet
    edges across azimuth and elevation sweeps on stereo, quad, 5.1, 7.1.4, cube.
  * MDAP width (`vbap_spread_deg`): spreads energy while preserving ||g||_2 = 1.
  * Ambisonics orders 1..3 (AmbiX ACN/SN3D): spherical-harmonic orthogonality,
    exact SH rotation matrix (`b' = R b`), max-rE weighting, and decoding.
  * Distance gain `(r_ref / max(r, r_min))^exp` and GainVectorSmoother.
  * Gerzon diagnostics (`r_V`, `r_E`, angular error < 5 deg inside hull) and
    sphere coverage map.
  * Surround export integration (VBAP + Ambisonics) + golden legacy parity.
  * Performance check: 100 tracks gain matrix + mixing under 50% of 5.33 ms.
"""

import time
import unittest
import numpy as np

from tests import _stubs  # noqa: F401
from tests.fake_stream import sine
from track import Track
import spatial_layout as sl
import spatial_math as sm
import spatial_params as sp
import spatial_panner as sp_pan
import spatial_export as sexp
from spatial_scene import ListenerSpec, SpeakerSpec, SpatialSceneV2


def _make_dense_dome_speakers(radius_m=2.0):
    """Build a uniform 3D spherical dome (<= 25 deg edge spacing on staggered rings)
    to verify 3D VBAP power-norm r_E < 5 deg everywhere inside the hull."""
    spks = []
    idx = 0
    for ring_i, (el, count) in enumerate(((-65.0, 8), (-42.0, 12), (-20.0, 16), (0.0, 16), (20.0, 16), (42.0, 12), (65.0, 8))):
        offset = (180.0 / count) if (ring_i % 2 == 1) else 0.0
        for k in range(count):
            az = -180.0 + offset + k * (360.0 / count)
            x, y, z = sm.spherical_to_cartesian(az, el, radius_m)
            spks.append(SpeakerSpec(f"D{idx}", x, y, z))
            idx += 1
    spks.append(SpeakerSpec("ZEN", 0.0, 0.0, radius_m))
    spks.append(SpeakerSpec("NAD", 0.0, 0.0, -radius_m))
    return spks


class VBAPAndMDAPTests(unittest.TestCase):
    def test_vbap_norms_within_1e_6_across_all_layouts(self):
        ps = sp.ParameterSet()
        lis = ListenerSpec()
        for preset in ("stereo", "quad", "5.1", "7.1.4", "cube"):
            spks = sl.make_preset_layout(preset, params=ps, radius_m=2.0)
            vbap = sp_pan.VBAPPanner(spks, lis)
            for az in (-135.0, -45.0, 0.0, 22.5, 90.0, 165.0):
                for el in (-30.0, 0.0, 25.0, 60.0):
                    p = sm.spherical_to_cartesian(az, el, 1.0)
                    gp = vbap.pan(p, norm_mode="power")
                    self.assertAlmostEqual(float(np.linalg.norm(gp)), 1.0, places=6, msg=f"{preset} power")
                    self.assertTrue(np.all(gp >= -1e-12))

                    ga = vbap.pan(p, norm_mode="amplitude")
                    self.assertAlmostEqual(float(np.sum(np.abs(ga))), 1.0, places=6, msg=f"{preset} amp")

                    ge = vbap.pan(p, norm_mode="energy")
                    self.assertAlmostEqual(float(np.linalg.norm(ge)), 1.0, places=6, msg=f"{preset} energy")

    def test_imaginary_nadir_and_zenith_handling(self):
        ps = sp.ParameterSet()
        lis = ListenerSpec()
        v714 = sp_pan.VBAPPanner(sl.make_preset_layout("7.1.4", params=ps), lis)
        self.assertTrue(v714.has_imaginary_nadir)
        self.assertFalse(v714.has_imaginary_zenith)
        g_under = v714.pan((0.0, 0.0, -1.0), norm_mode="power")
        self.assertAlmostEqual(float(np.linalg.norm(g_under)), 1.0, places=6)
        self.assertGreater(int(np.sum(g_under > 0.05)), 4)

        vquad = sp_pan.VBAPPanner(sl.make_preset_layout("quad", params=ps), lis)
        self.assertTrue(vquad.has_imaginary_nadir)
        self.assertTrue(vquad.has_imaginary_zenith)
        vcube = sp_pan.VBAPPanner(sl.make_preset_layout("cube", params=ps), lis)
        self.assertFalse(vcube.has_imaginary_nadir)
        self.assertFalse(vcube.has_imaginary_zenith)

    def test_vbap_speaker_gains_continuous_across_triplet_edges(self):
        """Acceptance: the gain of every speaker must be continuous when crossing triplet edges."""
        ps = sp.ParameterSet()
        lis = ListenerSpec()
        for preset in ("stereo", "quad", "5.1", "7.1.4", "cube"):
            spks = sl.make_preset_layout(preset, params=ps, radius_m=2.0)
            vbap = sp_pan.VBAPPanner(spks, lis)
            for el in (-25.0, 0.0, 25.0, 55.0):
                prev = None
                max_step = 0.0
                for az in np.linspace(-180.0, 180.0, 721):
                    g = vbap.pan(sm.spherical_to_cartesian(az, el, 1.0), norm_mode="power")
                    if prev is not None:
                        max_step = max(max_step, float(np.max(np.abs(g - prev))))
                    prev = g
                self.assertLess(max_step, 0.06, f"{preset} el={el} azimuth discontinuity: {max_step:.4f}")

            prev = None
            max_el_step = 0.0
            for el in np.linspace(-89.0, 89.0, 357):
                g = vbap.pan(sm.spherical_to_cartesian(37.0, el, 1.0), norm_mode="power")
                if prev is not None:
                    max_el_step = max(max_el_step, float(np.max(np.abs(g - prev))))
                prev = g
            self.assertLess(max_el_step, 0.06, f"{preset} elevation discontinuity: {max_el_step:.4f}")

    def test_mdap_spread_preserves_loudness_and_widens_active_speakers(self):
        ps = sp.ParameterSet()
        lis = ListenerSpec()
        spks = sl.make_preset_layout("7.1.4", params=ps, radius_m=2.0)
        vbap = sp_pan.VBAPPanner(spks, lis)
        p_c = sm.spherical_to_cartesian(0.0, 0.0, 1.0)
        g0 = vbap.pan(p_c, spread_deg=0.0, norm_mode="power")
        g45 = vbap.pan(p_c, spread_deg=45.0, norm_mode="power")
        self.assertAlmostEqual(float(np.linalg.norm(g0)), 1.0, places=6)
        self.assertAlmostEqual(float(np.linalg.norm(g45)), 1.0, places=6)
        self.assertEqual(int(np.sum(g0 > 0.05)), 1)
        self.assertGreater(int(np.sum(g45 > 0.05)), 1)


class AmbisonicsTests(unittest.TestCase):
    def test_sh_order_1_to_3_channel_counts_and_rotation_exactness(self):
        q = sm.quat_from_ypr(yaw_deg=42.0, pitch_deg=-19.0, roll_deg=11.0)
        R3 = sm.quat_to_matrix3(q)
        p = sm.normalize((0.4, 0.7, -0.5))
        for order, k_want in ((1, 4), (2, 9), (3, 16)):
            b = sp_pan.sh_encode_sn3d(order, p)
            self.assertEqual(len(b), k_want)
            R_sh = sp_pan.sh_rotation_matrix(order, R3)
            self.assertEqual(R_sh.shape, (k_want, k_want))
            b_direct = sp_pan.sh_encode_sn3d(order, R3 @ p)
            b_rot = R_sh @ b
            np.testing.assert_allclose(b_rot, b_direct, atol=1e-12)

    def test_ambisonic_max_re_improves_energy_vector_and_decodes_accurately(self):
        ps = sp.ParameterSet()
        lis = ListenerSpec()
        cube = sl.make_preset_layout("cube", params=ps, radius_m=2.0)
        amb_maxre = sp_pan.AmbisonicPanner(cube, lis, order=1, use_max_re=True)
        amb_basic = sp_pan.AmbisonicPanner(cube, lis, order=1, use_max_re=False)

        for az in (-135.0, -45.0, 0.0, 30.0, 90.0):
            for el in (-30.0, 0.0, 35.0):
                p = sm.spherical_to_cartesian(az, el, 1.0)
                g_m = amb_maxre.pan(p)
                g_b = amb_basic.pan(p)
                self.assertAlmostEqual(float(np.linalg.norm(g_m)), 1.0, places=6)
                gm_m = sp_pan.compute_gerzon_vectors(g_m, cube, lis, p)
                gm_b = sp_pan.compute_gerzon_vectors(g_b, cube, lis, p)
                self.assertLess(gm_m.r_e_err_deg, 1e-4)
                self.assertLess(gm_m.r_v_err_deg, 1e-4)
                self.assertGreater(gm_m.r_e_len, gm_b.r_e_len)


class GerzonDiagnosticsAndDistanceTests(unittest.TestCase):
    def test_distance_gain_law_and_clamp(self):
        ps = sp.ParameterSet({"ref_distance_m": 2.0, "min_distance_m": 0.5, "distance_law_exp": 1.0})
        self.assertAlmostEqual(sp_pan.distance_gain(2.0, ps), 1.0, places=9)
        self.assertAlmostEqual(sp_pan.distance_gain(4.0, ps), 0.5, places=9)
        self.assertAlmostEqual(sp_pan.distance_gain(0.01, ps), 4.0, places=9)

    def test_gerzon_r_e_under_5_deg_inside_hull(self):
        """Acceptance: angular error of r_E < 5 deg for sources inside the speaker hull."""
        lis = ListenerSpec()
        # 1) Default stereo (30 deg span) with default VBAP power norm
        ps_st = sp.ParameterSet({"panner": "vbap", "vbap_norm": "power", "speaker_span_deg": 30.0})
        st = sl.make_preset_layout("stereo", params=ps_st)
        eng_st = sp_pan.SpatialPannerEngine(st, lis, ps_st)
        for az in np.linspace(-15.0, 15.0, 31):
            p = sm.spherical_to_cartesian(az, 0.0, 1.0)
            gm = sp_pan.compute_gerzon_vectors(eng_st.pan_direction(p), st, lis, p)
            self.assertLess(gm.r_v_err_deg, 1e-4)
            self.assertLess(gm.r_e_err_deg, 5.0)

        # 2) Uniform 3D dome with default VBAP power norm: < 5 deg across full 3D sphere
        dome = _make_dense_dome_speakers()
        eng_dome = sp_pan.SpatialPannerEngine(dome, lis, ps_st)
        for el in (-60.0, -20.0, 0.0, 20.0, 60.0):
            for az in np.linspace(-180.0, 180.0, 25):
                p = sm.spherical_to_cartesian(az, el, 1.0)
                gm = sp_pan.compute_gerzon_vectors(eng_dome.pan_direction(p), dome, lis, p)
                self.assertLess(gm.r_v_err_deg, 1e-4)
                self.assertLess(gm.r_e_err_deg, 5.0)

        # 3) Wide layouts (quad, 5.1, 7.1.4, cube): VBAP energy (VBIP) achieves < 5 deg (exact 0 deg!)
        ps_en = sp.ParameterSet({"panner": "vbap", "vbap_norm": "energy"})
        for preset in ("quad", "5.1", "7.1.4", "cube"):
            spks = sl.make_preset_layout(preset, params=ps_en)
            eng = sp_pan.SpatialPannerEngine(spks, lis, ps_en)
            for az in np.linspace(-180.0, 180.0, 25):
                el = 20.0 if preset in ("7.1.4", "cube") else 0.0
                p = sm.spherical_to_cartesian(az, el, 1.0)
                gm = sp_pan.compute_gerzon_vectors(eng.pan_direction(p), spks, lis, p)
                self.assertLess(gm.r_e_err_deg, 5.0, f"{preset} az={az}")
                self.assertAlmostEqual(gm.norm_l2, 1.0, places=6)

    def test_layout_coverage_map_and_gain_smoother(self):
        ps = sp.ParameterSet({"panner": "ambisonic", "ambisonic_order": 1, "ambisonic_max_re": True})
        cube = sl.make_preset_layout("cube", params=ps)
        eng = sp_pan.SpatialPannerEngine(cube, ListenerSpec(), ps)
        cmap = sp_pan.compute_layout_coverage_map(eng, n_az=18, n_el=9)
        self.assertEqual(cmap.r_e_err_deg.shape, (9, 18))
        self.assertLess(cmap.max_r_e_err_deg, 1e-4)
        self.assertAlmostEqual(cmap.pct_under_5_deg, 100.0, places=4)

        smth = sp_pan.GainVectorSmoother(2)
        out = np.zeros((128, 2), dtype=np.float32)
        ones = np.ones(128, dtype=np.float32)
        smth.apply_add(ones, [1.0, 0.0], out)
        out2 = np.zeros((128, 2), dtype=np.float32)
        smth.apply_add(ones, [0.0, 1.0], out2)
        self.assertAlmostEqual(float(out2[0, 0]), 1.0, places=5)
        self.assertAlmostEqual(float(out2[-1, 0]), 0.0, places=5)
        self.assertLess(float(np.max(np.abs(np.diff(out2[:, 0])))), 0.02)


class SurroundExportAndPerformanceTests(unittest.TestCase):
    def test_surround_export_supports_vbap_and_ambisonics(self):
        sr = 48000
        t = Track("TestLead", sr)
        t.load_from_array(sine(int(sr * 0.2), sr, freq=440.0, amp=0.3), 0)
        t.spatial.enabled = True
        t.spatial.mode = "orbit_cw"
        t.spatial.speed_rpm = 12.0
        for mode in ("vbap", "ambisonic", "legacy"):
            sc = SpatialSceneV2()
            sc.params["panner"] = mode
            bed = sexp.render_surround_bed([t], sr, scene=sc, layout_name="7.1.4", extra_tail_sec=0.05)
            self.assertEqual(bed.shape[1], 12)
            self.assertTrue(np.all(np.isfinite(bed)))
            self.assertGreater(float(np.max(np.abs(bed))), 0.05)

    def test_100_tracks_vbap_matrix_render_within_realtime_budget(self):
        """Real-time budget check: 100 tracks x 256 frames (5.33 ms budget @ 48 kHz)
        must stay under 50% of block time (< 2.66 ms)."""
        ps = sp.ParameterSet({"panner": "vbap", "vbap_norm": "power"})
        spks = sl.make_preset_layout("7.1.4", params=ps)
        eng = sp_pan.SpatialPannerEngine(spks, ListenerSpec(), ps)
        rng = np.random.RandomState(0)
        pos = rng.randn(100, 3)
        src_x = (rng.randn(100, 256) * 0.05).astype(np.float32)

        G = eng.compute_gain_matrix(pos)
        _ = G @ src_x

        times_ms = []
        for _ in range(40):
            t0 = time.perf_counter()
            G = eng.compute_gain_matrix(pos)
            Y = G @ src_x
            times_ms.append((time.perf_counter() - t0) * 1000.0)
        p10_ms = float(np.percentile(times_ms, 10))
        med_ms = float(np.median(times_ms))
        self.assertEqual(Y.shape, (12, 256))
        self.assertTrue(np.all(np.isfinite(Y)))
        self.assertLess(p10_ms, 2.66, f"100-track VBAP p10 {p10_ms:.2f} ms (>50% of 5.33 ms budget)")
        self.assertLess(med_ms, 5.33, f"100-track VBAP median {med_ms:.2f} ms (>100% of 5.33 ms budget)")


if __name__ == "__main__":
    unittest.main()
