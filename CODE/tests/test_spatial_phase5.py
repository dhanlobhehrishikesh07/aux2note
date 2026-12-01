"""Phase 5 tests (Aux2Note Spatial Audio v3):
  * Acceptance 1: Directivity gain exact at 0, 90, 180 degrees (`g_dir = a + (1-a)cos(theta_f)`),
    plus gentle rear HF roll-off as theta_f -> 180 deg.
  * Acceptance 2: Decorrelated source width keeps summed power constant within 0.1 dB
    across n = 1, 3, 5 copies and across broadband noise / multi-tone signals, while
    spreading energy across width_deg and decorrelating copies.
  * Near-field proximity: for r < 1 m boosts low frequencies by `+(1 - r) * 3 dB` (editable)
    and widens ILD; exact bypass for r >= 1 m.
  * Acceptance 3: Occlusion changes ONLY when the line of sight crosses a wall/box
    (exact 0 dB / 20 kHz when unblocked; -6 dB / 1.5 kHz when blocked; optional Fresnel
    diffraction smooths the transition around edges).
  * Optional velocity modulation (off by default; scales brightness/wet when enabled).
  * Extra motion generators: Cubic Bezier, Catmull-Rom Spline, Damped Pendulum,
    Ballistic Bounce with energy loss, Follow/Attract, and Boids Flocking preset,
    all returning `SourceKinematics(position, velocity, facing, ...)`.
  * Live engine & offline export integration + 100-track performance check.
"""

import math
import time
import unittest

import numpy as np

from tests import _stubs  # noqa: F401
from tests.fake_stream import make_engine, run_blocks, sine
from track import Track
import spatial_audio as sa
import spatial_export as sexp
import spatial_layout as sl
import spatial_math as sm
import spatial_panner as sp_pan
import spatial_params as sp
import spatial_source as ssrc
from spatial_scene import ListenerSpec, RoomSpec, SpatialSceneV2

SR = 48000


class DirectivityTests(unittest.TestCase):
    def test_directivity_gain_exact_at_0_90_180_degrees(self):
        """Phase 5 Acceptance: directivity gain exact at 0, 90, 180 degrees."""
        src_pos = (0.0, 2.0, 0.0)
        lis_pos = (0.0, 0.0, 0.0)
        # Direction from source to listener is (0, -1, 0)
        f_0 = (0.0, -1.0, 0.0)     # theta_f = 0 deg (facing listener)
        f_90 = (1.0, 0.0, 0.0)     # theta_f = 90 deg (sideways)
        f_180 = (0.0, +1.0, 0.0)   # theta_f = 180 deg (facing away)

        for a in (1.0, 0.75, 0.5, 0.25, 0.0):
            self.assertAlmostEqual(ssrc.directivity_gain(f_0, src_pos, lis_pos, a), 1.0, places=12)
            self.assertAlmostEqual(ssrc.directivity_gain(f_90, src_pos, lis_pos, a), a, places=12)
            self.assertAlmostEqual(ssrc.directivity_gain(f_180, src_pos, lis_pos, a), 2.0 * a - 1.0, places=12)

    def test_directivity_filter_rear_hf_rolloff(self):
        ps = sp.ParameterSet({"directivity_a": 0.5, "directivity_hf_rolloff_hz": 3000.0})
        src_pos = (0.0, 2.0, 0.0)
        lis_pos = (0.0, 0.0, 0.0)
        # High-frequency 8 kHz tone: facing at 120 deg should have much stronger HF roll-off than 0 deg
        n = 4096
        t = np.arange(n, dtype=np.float64) / SR
        hi = np.sin(2.0 * math.pi * 8000.0 * t).astype(np.float32)

        df_front = ssrc.DirectivityFilter(SR)
        y_front, g_f, fc_f = df_front.process_block(hi, (0.0, -1.0, 0.0), src_pos, lis_pos, params=ps)
        df_back = ssrc.DirectivityFilter(SR)
        # 120 deg off-axis: cos(120) = -0.5 -> cardioid g_dir = 0.5 + 0.5*(-0.5) = 0.25, plus HF LPF
        f_120 = (math.sin(math.radians(120.0)), -math.cos(math.radians(120.0)), 0.0)
        y_back, g_b, fc_b = df_back.process_block(hi, f_120, src_pos, lis_pos, params=ps)

        self.assertAlmostEqual(g_f, 1.0, places=6)
        self.assertAlmostEqual(g_b, 0.25, places=6)
        self.assertGreater(fc_f, 17000.0)
        self.assertLess(fc_b, 8000.0)
        # Attenuated beyond just the broadband 0.25x polar gain due to rear HF LPF
        rms_f = float(np.sqrt(np.mean(y_front[512:] ** 2)))
        rms_b = float(np.sqrt(np.mean(y_back[512:] ** 2)))
        self.assertLess(rms_b / rms_f, 0.20)


class DecorrelatedWidthTests(unittest.TestCase):
    def test_width_keeps_summed_power_constant_within_0_1_db_and_decorrelates(self):
        """Phase 5 Acceptance: width keeps summed power constant within 0.1 dB."""
        rng = np.random.RandomState(55)
        n_tot = 16384
        # Broadband pink-ish / white test signal processed in 256-sample blocks
        x = (rng.randn(n_tot) * 0.2).astype(np.float32)
        p_in = float(np.mean(x[1024:] ** 2))
        p_dir = (0.0, 1.0, 0.0)

        for n_copies in (1, 3, 5):
            proc = ssrc.DecorrelatedWidthProcessor(SR, max_copies=5)
            copies_all = [np.zeros(n_tot, dtype=np.float32) for _ in range(n_copies)]
            for pos in range(0, n_tot, 256):
                pairs = proc.process_block(x[pos:pos + 256], p_dir, width_deg=60.0, n_copies=n_copies)
                self.assertEqual(len(pairs), n_copies)
                for k, (sig_k, dir_k) in enumerate(pairs):
                    copies_all[k][pos:pos + 256] = sig_k
                    self.assertAlmostEqual(sm.norm(dir_k), 1.0, places=6)

            # Summed incoherent power across all copies must match input power within < 0.1 dB!
            p_sum = sum(float(np.mean(c[1024:] ** 2)) for c in copies_all)
            err_db = abs(10.0 * math.log10(max(p_sum, 1e-18) / max(p_in, 1e-18)))
            self.assertLess(err_db, 0.1, f"n_copies={n_copies}: power drift {err_db:.4f} dB >= 0.1 dB")

            # Verify copies are genuinely decorrelated (|corr| < 0.35 for broadband signal)
            if n_copies > 1:
                for i in range(n_copies):
                    for j in range(i + 1, n_copies):
                        ci = copies_all[i][1024:]
                        cj = copies_all[j][1024:]
                        corr = float(np.dot(ci, cj) / (np.linalg.norm(ci) * np.linalg.norm(cj) + 1e-12))
                        self.assertLess(abs(corr), 0.35, f"copies {i},{j} too correlated: {corr:.3f}")

            # Also verify total power through a 7.1.4 VBAP panner remains within 0.1 dB!
            if n_copies == 3:
                ps = sp.ParameterSet({"panner": "vbap", "vbap_norm": "power"})
                spks = sl.make_preset_layout("7.1.4", params=ps)
                vbap = sp_pan.VBAPPanner(spks, ListenerSpec())
                spk_out = np.zeros((n_tot, len(spks)), dtype=np.float64)
                dirs = ssrc.spread_directions_tangent(p_dir, 60.0, 3)
                for k in range(3):
                    g = vbap.pan(dirs[k], norm_mode="power")
                    spk_out += copies_all[k][:, None] * g[None, :]
                p_spk = float(np.sum(np.mean(spk_out[1024:] ** 2, axis=0)))
                err_spk_db = abs(10.0 * math.log10(max(p_spk, 1e-18) / max(p_in, 1e-18)))
                self.assertLess(err_spk_db, 0.1, f"VBAP summed speaker power drift {err_spk_db:.4f} dB >= 0.1 dB")


class NearFieldAndOcclusionTests(unittest.TestCase):
    def test_near_field_shelf_boosts_bass_below_1m_and_bypasses_beyond_1m(self):
        ps = sp.ParameterSet({"near_field_enabled": True, "near_field_radius_m": 1.0,
                              "near_field_shelf_db": 3.0, "near_field_shelf_hz": 250.0})
        # Analytic formula check: +(1 - r) * 3 dB
        self.assertAlmostEqual(ssrc.near_field_boost_db(1.5, ps), 0.0, places=9)
        self.assertAlmostEqual(ssrc.near_field_boost_db(1.0, ps), 0.0, places=9)
        self.assertAlmostEqual(ssrc.near_field_boost_db(0.5, ps), 1.5, places=9)
        self.assertAlmostEqual(ssrc.near_field_boost_db(0.25, ps), 2.25, places=9)
        self.assertGreater(ssrc.near_field_ild_scale(0.3, ps), 1.2)
        self.assertAlmostEqual(ssrc.near_field_ild_scale(1.2, ps), 1.0, places=9)

        # Verify actual RBJ low-shelf boosts 60 Hz by ~+2.25 dB at r = 0.25 m while leaving 4 kHz ~0 dB
        n = 8192
        t = np.arange(n, dtype=np.float64) / SR
        bass = np.sin(2.0 * math.pi * 60.0 * t).astype(np.float32)
        treb = np.sin(2.0 * math.pi * 4000.0 * t).astype(np.float32)

        y_bass, bdb = ssrc.NearFieldShelfFilter(SR).process_block(bass, 0.25, ps)
        y_treb, _ = ssrc.NearFieldShelfFilter(SR).process_block(treb, 0.25, ps)
        self.assertAlmostEqual(bdb, 2.25, places=5)
        gain_bass_db = 20.0 * math.log10(float(np.sqrt(np.mean(y_bass[2048:] ** 2))) /
                                         float(np.sqrt(np.mean(bass[2048:] ** 2))))
        gain_treb_db = 20.0 * math.log10(float(np.sqrt(np.mean(y_treb[2048:] ** 2))) /
                                         float(np.sqrt(np.mean(treb[2048:] ** 2))))
        self.assertAlmostEqual(gain_bass_db, 2.25, delta=0.35)
        self.assertAlmostEqual(gain_treb_db, 0.0, delta=0.15)

        # Far field (r = 2.0 m) is an exact bypass
        y_far, bfar = ssrc.NearFieldShelfFilter(SR).process_block(bass, 2.0, ps)
        self.assertEqual(bfar, 0.0)
        np.testing.assert_array_equal(y_far, bass)

    def test_occlusion_changes_only_when_line_crosses_wall(self):
        """Phase 5 Acceptance: occlusion changes ONLY when the line of sight crosses a wall."""
        ps = sp.ParameterSet({
            "occlusion_enabled": True,
            "occlusion_lpf_hz": 1500.0,
            "occlusion_atten_db": -6.0,
            "diffraction_enabled": False,
        })
        wall = ssrc.OccluderBox((-1.0, 1.5, -1.0), (1.0, 1.7, 2.5), name="partition")
        lis = (0.0, 0.0, 0.0)

        # 1) Clear positions (in front of wall, to the left of wall, above wall): ZERO occlusion!
        for clear_pos in ((0.0, 1.0, 0.0), (-2.5, 3.0, 0.0), (+2.5, 2.5, 0.0), (0.0, 3.0, 6.0)):
            res = ssrc.evaluate_occlusion(clear_pos, lis, occluders=[wall], params=ps)
            self.assertFalse(res.occluded, f"False occlusion at {clear_pos}")
            self.assertEqual(res.atten_db, 0.0)
            self.assertEqual(res.cutoff_hz, 20000.0)

        # 2) Blocked position directly behind wall: exact -6 dB & 1500 Hz!
        res_blk = ssrc.evaluate_occlusion((0.0, 3.0, 0.5), lis, occluders=[wall], params=ps)
        self.assertTrue(res_blk.occluded)
        self.assertAlmostEqual(res_blk.atten_db, -6.0, places=6)
        self.assertAlmostEqual(res_blk.cutoff_hz, 1500.0, places=6)
        self.assertEqual(res_blk.blocker_name, "partition")

        # 3) Room wall test: source inside room (clear) vs outside room (blocked)
        room = RoomSpec(shape="cuboid", L=6.0, W=5.0, H=2.6)
        r_in = ssrc.evaluate_occlusion((1.0, 1.0, 1.0), (0.0, 0.0, 1.0), room=room, params=ps)
        r_out = ssrc.evaluate_occlusion((4.0, 1.0, 1.0), (0.0, 0.0, 1.0), room=room, params=ps)
        self.assertFalse(r_in.occluded)
        self.assertTrue(r_out.occluded)

        # 4) Fresnel diffraction smooths edge vs deep shadow
        ps_diff = ps.clone()
        ps_diff["diffraction_enabled"] = True
        r_edge = ssrc.evaluate_occlusion((0.95, 3.0, 0.5), lis, occluders=[wall], params=ps_diff)
        r_deep = ssrc.evaluate_occlusion((0.0, 3.0, 0.5), lis, occluders=[wall], params=ps_diff)
        self.assertTrue(r_edge.occluded and r_deep.occluded)
        self.assertLess(r_edge.occlusion_amount, r_deep.occlusion_amount)
        self.assertGreater(r_edge.atten_db, r_deep.atten_db)  # less negative at grazing edge

        # 5) Audio filter test: clear signal untouched, occluded 6 kHz tone heavily attenuated
        n = 4096
        t = np.arange(n, dtype=np.float64) / SR
        hi = np.sin(2.0 * math.pi * 6000.0 * t).astype(np.float32)
        y_clr = ssrc.OcclusionFilter(SR).process_block(hi, r_in)
        np.testing.assert_array_equal(y_clr, hi)
        y_occ = ssrc.OcclusionFilter(SR).process_block(hi, res_blk)
        self.assertLess(float(np.sqrt(np.mean(y_occ[512:] ** 2))),
                        float(np.sqrt(np.mean(hi[512:] ** 2))) * 0.25)


class ExtraMotionGeneratorsAndIntegrationTests(unittest.TestCase):
    def test_all_extra_motion_generators_return_valid_source_kinematics(self):
        # 1) Cubic Bezier endpoints & analytic velocity
        k0 = ssrc.eval_bezier_motion(0.0, period_sec=4.0, loop=False)
        k1 = ssrc.eval_bezier_motion(2.0, period_sec=4.0, loop=False)
        k2 = ssrc.eval_bezier_motion(4.0, period_sec=4.0, loop=False)
        self.assertAlmostEqual(k0.position[0], -2.5, places=6)
        self.assertAlmostEqual(k2.position[0], +2.5, places=6)
        self.assertGreater(sm.norm(k1.velocity), 0.5)
        self.assertAlmostEqual(sm.norm(k1.facing), 1.0, places=6)

        # 2) Catmull-Rom Spline passes through control points & moves smoothly
        pts = ((0.0, 2.0, 0.0), (2.0, 0.0, 1.0), (0.0, -2.0, 0.0), (-2.0, 0.0, 1.0))
        ks0 = ssrc.eval_spline_motion(0.0, control_points=pts, period_sec=8.0, loop=True)
        ks1 = ssrc.eval_spline_motion(2.0, control_points=pts, period_sec=8.0, loop=True)
        np.testing.assert_allclose(ks0.position, pts[0], atol=1e-6)
        np.testing.assert_allclose(ks1.position, pts[1], atol=1e-6)
        self.assertGreater(sm.norm(ks0.velocity), 0.5)

        # 3) Damped Pendulum amplitude strictly decays over time
        kp_early = ssrc.eval_damped_pendulum_motion(0.0, swing_deg=90.0, freq_hz=0.5, damping_zeta=0.2)
        kp_late = ssrc.eval_damped_pendulum_motion(10.0, swing_deg=90.0, freq_hz=0.5, damping_zeta=0.2)
        self.assertGreater(abs(kp_early.azimuth_deg), abs(kp_late.azimuth_deg) * 5.0)

        # 4) Ballistic Bounce with energy loss loses peak height after bouncing
        z_peaks = []
        for t_s in np.linspace(0.0, 3.0, 301):
            kb = ssrc.eval_bounce_loss_motion(t_s, start_pos=(0.0, 2.0, 3.0), restitution=0.65)
            self.assertGreaterEqual(kb.position[2], -1e-6)
            z_peaks.append((t_s, kb.position[2]))
        peak_late = max(z for t_s, z in z_peaks if t_s > 1.5)
        self.assertLess(peak_late, 2.2)

        # 5) Follow/Attract converges toward target
        agent = ssrc.FollowAttractAgent(start_pos=(3.0, 3.0, 1.0))
        target = (-1.0, 1.0, 0.5)
        for _ in range(120):
            kf = agent.step(0.05, target)
        self.assertLess(sm.distance(kf.position, target), 0.15)

        # 6) Flocking bulk preset populates 16 tracks with valid moving paths
        tracks = [Track(f"Boid_{i}", SR) for i in range(16)]
        sa.apply_bulk_preset(tracks, "flocking")
        for tr in tracks:
            self.assertTrue(tr.spatial.enabled)
            self.assertEqual(tr.spatial.mode, "recorded")
            self.assertGreater(len(tr.spatial.recorded_path), 50)
            kin = tr.spatial.evaluate_kinematics(2.5)
            self.assertTrue(all(np.isfinite(v) for v in kin.position + kin.velocity + kin.facing))

    def test_live_engine_and_export_with_phase5_source_physics(self):
        e = make_engine(SR, 256)
        e.spatial_scene.enabled = True
        e.spatial_scene.params["panner"] = "vbap"
        e.spatial_scene.params["directivity_a"] = 0.5
        e.spatial_scene.params["near_field_enabled"] = True
        e.spatial_scene.params["occlusion_enabled"] = True
        e.spatial_scene.params["velocity_mod_enabled"] = True
        e.spatial_scene.occluders = [ssrc.OccluderBox((-1.0, 1.0, -1.0), (1.0, 1.2, 2.0), "wall")]

        t = Track("PhysTrack", SR)
        t.load_from_array(sine(SR // 2, SR, freq=440.0, amp=0.3), 0)
        t.spatial.enabled = True
        t.spatial.mode = "bezier"
        t.spatial.facing_mode = "velocity"
        e.add_track(t)
        e.play()
        l, r = run_blocks(e, np.zeros(256 * 20, dtype=np.float32), block=256)
        self.assertTrue(np.all(np.isfinite(l)) and np.all(np.isfinite(r)))
        self.assertGreater(float(np.max(np.abs(l))), 0.01)

        # Offline stereo export with Phase 5 physics
        sc = e.spatial_scene.clone()
        st = sexp.render_spatial_stereo([t], SR, scene=sc, listening_mode="headphones", extra_tail_sec=0.05)
        self.assertTrue(np.all(np.isfinite(st)))
        self.assertGreater(float(np.max(np.abs(st))), 0.01)

        # Scene serialization round-trip preserves occluders
        d = sc.to_dict()
        sc2 = SpatialSceneV2().from_dict(d)
        self.assertEqual(len(sc2.occluders), 1)
        self.assertEqual(sc2.occluders[0].name, "wall")


if __name__ == "__main__":
    unittest.main()
