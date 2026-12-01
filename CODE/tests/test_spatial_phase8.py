"""Phase 8 tests (Aux2Note Spatial Audio v3):
  * Acceptance 1: a source fixed in the world stays within 1 degree of its world
    direction when the head rotates by 90 degrees (tested with transform maths,
    SLERP convergence, and 3rd-order Ambisonic 16-ch rotation).
  * Acceptance 2: no clicks when the listener moves (ListenerMotionController
    control-rate ~100 Hz recalculation of delays/gains/VBAP with block smoothing
    keeps sample-to-sample derivative strictly bounded on a moving 440 Hz tone).
  * Head tracking smoothers: One-Pole SLERP and adaptive One-Euro SLERP
    (One-Euro tracks fast head turns with lower lag than One-Pole).
  * Pure-Python OSC 1.0 UDP receiver (`/head/ypr`, `/head/quat`, `/head/pos`,
    `/head/pose`) over live localhost UDP socket + camera pose feed.
  * Sweet-spot error map (`compute_sweet_spot_map`): center error strictly lower
    than far off-center listener positions.
  * Third-Order Ambisonics (16-ch HOA3) internal rotation bus: exact single-matrix
    rotation `B' = R_SH3 B` matches direct head-frame encoding to < 1e-5, plus
    real-time 100-track benchmark.
  * Experimental 2.5D Wave Field Synthesis (`WFSRenderer`): active mask, delays,
    2.5D weights, and spatial aliasing frequency `f_alias = c / (2 * dx)`.
  * Live engine integration with manual/OSC head tracking enabled.
"""

import math
import socket
import time
import unittest

import numpy as np

from tests import _stubs  # noqa: F401
from tests.fake_stream import make_engine, run_blocks, sine
from track import Track
import spatial_head_tracking as sht
import spatial_layout as sl
import spatial_math as sm
import spatial_panner as sp_pan
import spatial_params as sp
from spatial_scene import ListenerSpec, SpeakerSpec

SR = 48000


class HeadOrientationAndSmootherTests(unittest.TestCase):
    def test_world_source_stays_within_1_degree_when_head_rotates_90_deg(self):
        """Phase 8 Acceptance: a source fixed in the world stays within 1 degree
        of its world direction when the head rotates by 90 degrees."""
        lis_pos = (0.2, -0.3, 0.0)
        p_world = (0.2, 2.7, 0.4)   # fixed world source directly in front (+Y) & slightly up
        world_dir_true = sm.normalize(sm.vec3(p_world) - sm.vec3(lis_pos))

        # Rotate head by +90 deg yaw (turning right toward +X)
        q_90 = sm.quat_from_ypr(yaw_deg=90.0, pitch_deg=0.0, roll_deg=0.0)
        p_head = sht.world_to_head_frame(p_world, lis_pos, q_90)
        az_h, el_h, _ = sm.cartesian_to_spherical(*p_head)
        # World front (+Y) seen by a head turned +90 deg right must appear at -90 deg (left ear)!
        self.assertAlmostEqual(az_h, -90.0, places=6)

        # Transforming head-frame direction back into world space stays within << 1 deg!
        p_back = sht.head_to_world_frame(p_head, lis_pos, q_90)
        world_dir_back = sm.normalize(p_back - sm.vec3(lis_pos))
        err_deg = math.degrees(sm.angle_between(world_dir_back, world_dir_true))
        self.assertLess(err_deg, 1.0)
        self.assertLess(err_deg, 1e-6)

        # Also test full arbitrary 3D rotation (yaw=90, pitch=20, roll=-15) through SLERP smoother
        ps = sp.ParameterSet({"head_smooth_hz": 12.0, "head_smooth_mode": "one_pole"})
        smth = sht.HeadTrackerSmoother(initial_pos=lis_pos)
        q_arb = sm.quat_from_ypr(yaw_deg=90.0, pitch_deg=20.0, roll_deg=-15.0)
        smth.set_target_quat(q_arb)
        for _ in range(150):  # 0.8 s at 256-sample blocks -> fully settled
            q_cur, pos_cur = smth.step(256.0 / SR, ps)
        ph_s = sht.world_to_head_frame(p_world, pos_cur, q_cur)
        pw_s = sht.head_to_world_frame(ph_s, pos_cur, q_cur)
        err_s = math.degrees(sm.angle_between(sm.normalize(pw_s - pos_cur), world_dir_true))
        self.assertLess(err_s, 1.0)
        # And smoothed quaternion converged within < 0.05 deg of target q_arb
        dot_q = sm.clamp(abs(float(np.dot(q_cur, q_arb))), 0.0, 1.0)
        self.assertLess(math.degrees(2.0 * math.acos(dot_q)), 0.05)

    def test_one_euro_smoother_reduces_lag_on_fast_head_turn(self):
        ps_pole = sp.ParameterSet({"head_smooth_hz": 2.0, "head_smooth_mode": "one_pole"})
        ps_euro = sp.ParameterSet({"head_smooth_hz": 2.0, "head_smooth_mode": "one_euro", "head_one_euro_beta": 0.2})
        s_pole = sht.HeadTrackerSmoother()
        s_euro = sht.HeadTrackerSmoother()

        dt = 0.01  # 100 Hz
        # Fast ramp from 0 deg to 90 deg yaw over 0.3 s (300 deg/s)
        for step_i in range(1, 31):
            yaw = 3.0 * step_i
            s_pole.set_target_ypr(yaw, 0.0, 0.0)
            s_euro.set_target_ypr(yaw, 0.0, 0.0)
            qp, _ = s_pole.step(dt, ps_pole)
            qe, _ = s_euro.step(dt, ps_euro)
        q_final = sm.quat_from_ypr(90.0, 0.0, 0.0)
        lag_pole = math.degrees(2.0 * math.acos(sm.clamp(abs(float(np.dot(qp, q_final))), 0.0, 1.0)))
        lag_euro = math.degrees(2.0 * math.acos(sm.clamp(abs(float(np.dot(qe, q_final))), 0.0, 1.0)))
        self.assertLess(lag_euro, lag_pole)

    def test_osc_udp_head_tracker_and_camera_feed(self):
        smth = sht.HeadTrackerSmoother()
        rx = sht.OSCHeadTracker(smth, host="127.0.0.1", port=0)  # ephemeral free port
        port = rx.start()
        try:
            tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            tx.sendto(sht.encode_osc_message("/head/ypr", 90.0, 10.0, -5.0), ("127.0.0.1", port))
            tx.sendto(sht.encode_osc_message("/head/pos", 0.5, -0.2, 1.2), ("127.0.0.1", port))
            tx.close()
            deadline = time.time() + 1.0
            while rx.packets_received < 2 and time.time() < deadline:
                time.sleep(0.01)
            self.assertGreaterEqual(rx.packets_received, 2)
            q_want = sm.quat_from_ypr(90.0, 10.0, -5.0)
            self.assertGreater(abs(float(np.dot(smth.target_quat, q_want))), 0.9999)
            np.testing.assert_allclose(smth.target_pos, (0.5, -0.2, 1.2), atol=1e-4)

            # Camera pose hook
            rx.feed_camera_pose(-45.0, 0.0, 0.0, pos=(0.1, 0.2, 0.0))
            q_cam = sm.quat_from_ypr(-45.0, 0.0, 0.0)
            self.assertGreater(abs(float(np.dot(smth.target_quat, q_cam))), 0.9999)
        finally:
            rx.stop()


class ListenerTranslationClickFreeTests(unittest.TestCase):
    def test_moving_listener_recomputes_at_control_rate_with_zero_clicks(self):
        """Phase 8 Acceptance: no clicks when the listener moves."""
        ps = sp.ParameterSet({"panner": "vbap", "vbap_norm": "power", "listener_control_hz": 100.0})
        spks = sl.make_preset_layout("5.1", params=ps, radius_m=2.5)
        ctrl = sht.ListenerMotionController(spks, sample_rate=SR, params=ps)

        # Render 0.4 s of pure 440 Hz tone while smoothly translating listener 0.8 m laterally!
        n_blocks = 75
        blk = 256
        n_tot = n_blocks * blk
        t = np.arange(n_tot, dtype=np.float64) / SR
        tone = (0.3 * np.sin(2.0 * math.pi * 440.0 * t)).astype(np.float32)

        out = np.zeros((n_tot, len(spks)), dtype=np.float32)
        src_world = (0.0, 2.5, 0.0)
        for bi in range(n_blocks):
            x_lis = -0.4 + 0.8 * (bi / float(n_blocks - 1))
            ctrl.update_listener((x_lis, 0.0, 0.0), dt_sec=blk / float(SR))
            out[bi * blk:(bi + 1) * blk] = ctrl.render_source_block(tone[bi * blk:(bi + 1) * blk], src_world)

        # Control rate 100 Hz over 0.4 s should trigger ~25..45 recomputations (not every sample, not zero)
        self.assertGreaterEqual(ctrl.recompute_count, 20)
        self.assertTrue(np.all(np.isfinite(out)))

        # Click test on steady-state [blk*4 :]: max sample-to-sample step on a 0.3-amp 440 Hz tone
        # is 0.3 * 2*pi*440/48000 ~= 0.0173; any audio click would create a step >> 0.08!
        steady = out[blk * 4:]
        max_diff = float(np.max(np.abs(np.diff(steady, axis=0))))
        self.assertLess(max_diff, 0.05, f"Click detected while moving listener: max |dy| = {max_diff:.4f}")


class SweetSpotAndHOA3Tests(unittest.TestCase):
    def test_sweet_spot_map_best_at_center_and_degrades_off_center(self):
        ps = sp.ParameterSet({"panner": "vbap", "vbap_norm": "energy"})
        spks = sl.make_preset_layout("quad", params=ps, radius_m=2.0)
        smap = sht.compute_sweet_spot_map(spks, params=ps, extent_m=1.2, n_grid=11, n_test_sources=8)
        self.assertEqual(smap.r_e_err_deg.shape, (11, 11))
        # Center of symmetric quad array has ~0 deg r_E error; corners at (+1.2, +1.2) have much larger error!
        self.assertLess(smap.center_err_deg, 1.0)
        corner_err = float(smap.r_e_err_deg[0, 0])
        self.assertGreater(corner_err, smap.center_err_deg + 10.0)
        self.assertAlmostEqual(smap.best_xy_m[0], 0.0, places=5)
        self.assertAlmostEqual(smap.best_xy_m[1], 0.0, places=5)

    def test_hoa3_16ch_rotation_matches_head_frame_encoding_and_stays_under_budget(self):
        """Verify 3rd-order (16-ch) Ambisonic rotation B' = R_SH3 B matches direct
        head-frame encoding to float32 precision AND preserves world direction within < 1 deg."""
        ps = sp.ParameterSet({"panner": "ambisonic", "ambisonic_order": 3, "ambisonic_max_re": True})
        # Dense 3D 16+ speaker layout for order-3 decoding
        spks = []
        for el, cnt in ((-45.0, 6), (0.0, 8), (+45.0, 6)):
            for k in range(cnt):
                az = -180.0 + k * (360.0 / cnt)
                spks.append(SpeakerSpec(f"S{len(spks)}", *sm.spherical_to_cartesian(az, el, 2.0)))

        bus = sht.HOA3RotationBus(spks, ListenerSpec(), use_max_re=True)
        self.assertEqual(bus.N_CHANNELS, 16)

        rng = np.random.RandomState(8)
        src_x = (rng.randn(4, 256) * 0.2).astype(np.float32)
        dirs_w = np.array([
            sm.spherical_to_cartesian(0.0, 0.0, 1.0),
            sm.spherical_to_cartesian(45.0, 20.0, 1.0),
            sm.spherical_to_cartesian(-110.0, -15.0, 1.0),
            sm.spherical_to_cartesian(160.0, 35.0, 1.0),
        ])
        q_90 = sm.quat_from_ypr(yaw_deg=90.0, pitch_deg=15.0, roll_deg=-10.0)

        # Path A: encode in world frame -> rotate 16-ch bus by R_SH3(q_head^-1)
        B_world = bus.encode_sources(src_x, dirs_w)
        self.assertEqual(B_world.shape, (16, 256))
        B_rot = bus.rotate_bus(B_world, q_90)

        # Path B: transform each world direction into head frame -> encode directly
        dirs_h = np.array([sht.world_to_head_frame(d, (0.0, 0.0, 0.0), q_90) for d in dirs_w])
        B_direct = bus.encode_sources(src_x, dirs_h)
        np.testing.assert_allclose(B_rot, B_direct, atol=1e-5)

        # Decode rotated bus to 20 speakers
        Y_spk = bus.decode_to_speakers(B_rot)
        self.assertEqual(Y_spk.shape, (256, len(spks)))
        self.assertTrue(np.all(np.isfinite(Y_spk)))

        # Real-time 100-track HOA3 encode + 16x16 rotate + decode budget check (< 50% of 5.33 ms)
        x100 = (rng.randn(100, 256) * 0.05).astype(np.float32)
        d100 = rng.randn(100, 3)
        bus.decode_to_speakers(bus.rotate_bus(bus.encode_sources(x100, d100), q_90))
        ts = []
        for _ in range(40):
            t0 = time.perf_counter()
            b16 = bus.encode_sources(x100, d100)
            b16r = bus.rotate_bus(b16, q_90)
            bus.decode_to_speakers(b16r)
            ts.append((time.perf_counter() - t0) * 1000.0)
        self.assertLess(float(np.median(ts)), 2.66)


class ExperimentalWFSAndLiveEngineTests(unittest.TestCase):
    def test_experimental_wfs_uniform_array_aliasing_and_driving_params(self):
        # 16-speaker linear WFS array at y = +2.0 m, spacing dx = 0.20 m, aiming toward -Y (listener)
        spks = [
            SpeakerSpec(f"W{i}", x=-1.5 + i * 0.20, y=2.0, z=0.0, aim_vector=(0.0, -1.0, 0.0))
            for i in range(16)
        ]
        ps = sp.ParameterSet({"temperature_c": 20.0, "wfs_enabled": True, "wfs_ref_line_m": 2.0})
        wfs = sht.WFSRenderer(spks, sample_rate=SR, params=ps)
        c = sm.speed_of_sound(20.0)
        self.assertAlmostEqual(wfs.spacing_m, 0.20, places=5)
        self.assertAlmostEqual(wfs.aliasing_freq_hz, c / (2.0 * 0.20), places=2)

        # Virtual source behind the array at (0, 4.0, 0) -> all 16 speakers active; center speaker has shortest delay!
        drv = wfs.compute_driving_parameters((0.0, 4.0, 0.0))
        self.assertTrue(np.all(drv.active_mask))
        self.assertAlmostEqual(float(np.linalg.norm(drv.weights)), 1.0, places=6)
        self.assertLess(drv.delays_sec[7], drv.delays_sec[0])
        self.assertLess(drv.delays_sec[8], drv.delays_sec[15])
        self.assertIn("Experimental", drv.note)

    def test_live_audio_engine_with_head_tracking_moves_image_when_head_turns_90_deg(self):
        e = make_engine(SR, 256)
        e.spatial_scene.enabled = True
        e.spatial_scene.params["panner"] = "vbap"
        e.spatial_scene.params["head_tracking"] = "manual"
        e.spatial_scene.params["head_smooth_hz"] = 20.0  # fast settle

        # Static world source directly in FRONT (+Y)
        t = Track("FrontBeacon", SR)
        t.load_from_array(sine(SR, SR, freq=500.0, amp=0.3), 0)
        t.spatial.enabled = True
        t.spatial.mode = "static"
        t.spatial.azimuth_deg = 0.0
        t.spatial.distance = 2.0
        e.add_track(t)
        e.play()

        # 1) Head facing front (yaw = 0 deg): L and R ear energy should be equal!
        e.spatial_scene.listener.set_ypr(0.0, 0.0, 0.0)
        e.head_tracker.reset((0.0, 0.0, 0.0), e.spatial_scene.listener.orientation)
        l0, r0 = run_blocks(e, np.zeros(256 * 12, dtype=np.float32), block=256)
        rms_l0 = float(np.sqrt(np.mean(l0[512:] ** 2)))
        rms_r0 = float(np.sqrt(np.mean(r0[512:] ** 2)))
        self.assertAlmostEqual(rms_l0, rms_r0, delta=0.02)

        # 2) Rotate head +90 deg RIGHT -> world-front source must move to LEFT ear (L > R)!
        e.spatial_scene.listener.set_ypr(90.0, 0.0, 0.0)
        l90, r90 = run_blocks(e, np.zeros(256 * 24, dtype=np.float32), block=256)
        rms_l90 = float(np.sqrt(np.mean(l90[2048:] ** 2)))
        rms_r90 = float(np.sqrt(np.mean(r90[2048:] ** 2)))
        self.assertGreater(rms_l90, rms_r90 * 1.4, f"Expected left ear > right ear after +90° turn (L={rms_l90:.3f}, R={rms_r90:.3f})")


if __name__ == "__main__":
    unittest.main()
