"""
spatial_head_tracking.py  (Aux2Note Spatial Audio v3 — Phase 8)

Head tracking, listener translation smoothing, sweet-spot error mapping,
third-order Ambisonic (16-ch HOA3) internal rotation bus, and experimental
2.5D Wave Field Synthesis (WFS).

Coordinate frame (World frame, right-handed, metres, seconds):
    +X = Right, +Y = Front, +Z = Up.
    Source in head frame:
        p_h = q_head^-1 * (p_world - L)
    where `q_head` is the listener's unit orientation quaternion `(w, x, y, z)`
    and `L` is the listener's position `(x, y, z)` [m].

All settings are driven by `spatial_params.ParameterSet`.
"""

from dataclasses import dataclass
import math
import socket
import struct
import threading
from typing import Callable, Optional, Tuple

import numpy as np

import spatial_layout as sl
import spatial_math as sm
import spatial_native as snat
import spatial_panner as sp_pan
import spatial_propagation as sprop
from spatial_params import ParameterSet
from spatial_scene import ListenerSpec, SpeakerSpec


# --------------------------------------------------------------------------- #
# 1. Head-Frame Transform & Quaternion SLERP / One-Euro Smoother
# --------------------------------------------------------------------------- #
def world_to_head_frame(p_world, listener_pos=(0.0, 0.0, 0.0), q_head=(1.0, 0.0, 0.0, 0.0)):
    """Transform a world-frame point `p_world` [m] into the listener's head frame.

    Formula (Guide Phase 8):
        p_h = q_head^-1 * (p_world - L)

    When the head rotates by +90 deg yaw (turns right toward +X), a world source
    fixed at Front (+Y) moves to Left (-X) in head coordinates so its perceived
    world position stays fixed within < 1e-9 deg.
    """
    rel = sm.vec3(p_world) - sm.vec3(listener_pos)
    q_inv = sm.quat_inverse(sm.quat_normalize(q_head))
    return sm.quat_rotate_vec(q_inv, rel)


def head_to_world_frame(p_head, listener_pos=(0.0, 0.0, 0.0), q_head=(1.0, 0.0, 0.0, 0.0)):
    """Inverse of `world_to_head_frame`: `p_world = q_head * p_head + L`."""
    rot = sm.quat_rotate_vec(sm.quat_normalize(q_head), sm.vec3(p_head))
    return rot + sm.vec3(listener_pos)


class HeadTrackerSmoother:
    """Real-time-safe head-orientation & listener-position smoother.

    Supports two registry-selectable smoothing filters (`head_smooth_mode`):
      * `"one_pole"`: fixed cutoff `f_c = head_smooth_hz`:
            alpha = 1 - exp(-2 * pi * f_c * dt)
            q_cur = SLERP(q_cur, q_target, alpha)
      * `"one_euro"`: velocity-adaptive cutoff (Casiez et al. 2012 adapted to SO(3)):
            omega = 2 * arccos(|q_target . q_prev_target|) / dt   [rad/s]
            f_c   = head_smooth_hz + head_one_euro_beta * omega_smooth
            alpha = 1 - exp(-2 * pi * f_c * dt)
            q_cur = SLERP(q_cur, q_target, alpha)
        Smooths jitter aggressively while stationary and reduces lag during fast turns.

    Thread-safe lock-free updates: UI/OSC/camera threads replace immutable target
    tuples; the audio thread steps `q_cur` and `pos_cur` without locks.
    """

    def __init__(self, initial_pos=(0.0, 0.0, 0.0), initial_quat=(1.0, 0.0, 0.0, 0.0)):
        self._target_pos = tuple(float(v) for v in sm.vec3(initial_pos))
        self._target_quat = tuple(float(v) for v in sm.quat_normalize(initial_quat))
        self._cur_pos = np.asarray(self._target_pos, dtype=np.float64)
        self._cur_quat = np.asarray(self._target_quat, dtype=np.float64)
        self._prev_raw_quat = self._cur_quat.copy()
        self._omega_smooth = 0.0

    @property
    def current_quat(self):
        return self._cur_quat.copy()

    @property
    def current_pos(self):
        return self._cur_pos.copy()

    @property
    def target_quat(self):
        return np.asarray(self._target_quat, dtype=np.float64)

    @property
    def target_pos(self):
        return np.asarray(self._target_pos, dtype=np.float64)

    def reset(self, pos=(0.0, 0.0, 0.0), quat=(1.0, 0.0, 0.0, 0.0)):
        p = sm.vec3(pos)
        q = sm.quat_normalize(quat)
        self._target_pos = (float(p[0]), float(p[1]), float(p[2]))
        self._target_quat = (float(q[0]), float(q[1]), float(q[2]), float(q[3]))
        self._cur_pos = p.copy()
        self._cur_quat = q.copy()
        self._prev_raw_quat = q.copy()
        self._omega_smooth = 0.0

    def set_target_quat(self, quat):
        q = sm.quat_normalize(quat)
        self._target_quat = (float(q[0]), float(q[1]), float(q[2]), float(q[3]))

    def set_target_ypr(self, yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0):
        """Set target head orientation from yaw, pitch, roll in degrees."""
        self.set_target_quat(sm.quat_from_ypr(yaw_deg, pitch_deg, roll_deg))

    def set_target_pos(self, pos):
        p = sm.vec3(pos)
        self._target_pos = (float(p[0]), float(p[1]), float(p[2]))

    def step(self, dt_sec, params=None):
        """Advance smoothed `(q_cur, pos_cur)` by `dt_sec` seconds.
        Returns `(q_cur_ndarray4, pos_cur_ndarray3)`."""
        ps = params if isinstance(params, ParameterSet) else ParameterSet()
        dt = max(1e-5, float(dt_sec))
        fc_min = max(0.1, float(ps["head_smooth_hz"]))
        mode = str(ps["head_smooth_mode"])

        q_tgt = np.asarray(self._target_quat, dtype=np.float64)
        p_tgt = np.asarray(self._target_pos, dtype=np.float64)

        if mode == "one_euro":
            # Angular speed of target orientation in rad/s
            dot_raw = sm.clamp(abs(float(np.dot(q_tgt, self._prev_raw_quat))), 0.0, 1.0)
            omega_raw = (2.0 * math.acos(dot_raw)) / dt
            # Derivative low-pass at 1.0 Hz
            a_d = 1.0 - math.exp(-2.0 * math.pi * 1.0 * dt)
            self._omega_smooth = self._omega_smooth + a_d * (omega_raw - self._omega_smooth)
            self._prev_raw_quat = q_tgt.copy()
            beta = float(ps["head_one_euro_beta"])
            # Convert angular velocity to deg/s scale for intuitive beta in [0..0.5]
            fc = fc_min + beta * math.degrees(self._omega_smooth)
        else:
            self._prev_raw_quat = q_tgt.copy()
            fc = fc_min

        alpha = sm.clamp(1.0 - math.exp(-2.0 * math.pi * fc * dt), 0.0, 1.0)
        self._cur_quat = sm.quat_slerp(self._cur_quat, q_tgt, alpha)
        self._cur_pos = self._cur_pos + alpha * (p_tgt - self._cur_pos)
        return self._cur_quat.copy(), self._cur_pos.copy()


# --------------------------------------------------------------------------- #
# 2. Pure-Python OSC 1.0 UDP Head-Tracker Receiver (+ Camera Pose Hook)
# --------------------------------------------------------------------------- #
def _osc_pad4(b):
    rem = len(b) % 4
    return b + (b"\x00" * (4 - rem) if rem else b"")


def encode_osc_message(address, *values):
    """Encode a standard OSC 1.0 UDP packet with float32 arguments (big-endian)."""
    addr_b = _osc_pad4(str(address).encode("ascii") + b"\x00")
    tags = "," + ("f" * len(values))
    tag_b = _osc_pad4(tags.encode("ascii") + b"\x00")
    arg_b = b"".join(struct.pack(">f", float(v)) for v in values)
    return addr_b + tag_b + arg_b


def parse_osc_packet(data):
    """Parse a single OSC 1.0 message packet -> `(address: str, values: tuple[float, ...])`
    or `None` if malformed. Supports float32 (`f`), float64 (`d`), and int32 (`i`) args."""
    if not data or len(data) < 8:
        return None
    try:
        nul = data.index(b"\x00")
    except ValueError:
        return None
    addr = data[:nul].decode("ascii", "ignore")
    if not addr.startswith("/"):
        return None
    idx = (nul + 4) & ~3
    if idx >= len(data) or data[idx:idx + 1] != b",":
        return None
    try:
        nul2 = data.index(b"\x00", idx)
    except ValueError:
        return None
    tags = data[idx + 1:nul2].decode("ascii", "ignore")
    pos = (nul2 + 4) & ~3

    vals = []
    for t in tags:
        if t == "f":
            if pos + 4 > len(data):
                return None
            vals.append(float(struct.unpack(">f", data[pos:pos + 4])[0]))
            pos += 4
        elif t == "d":
            if pos + 8 > len(data):
                return None
            vals.append(float(struct.unpack(">d", data[pos:pos + 8])[0]))
            pos += 8
        elif t == "i":
            if pos + 4 > len(data):
                return None
            vals.append(float(struct.unpack(">i", data[pos:pos + 4])[0]))
            pos += 4
        else:
            return None
    return addr, tuple(vals)


class OSCHeadTracker:
    """Optional background UDP listener receiving OSC head-tracking packets into
    a `HeadTrackerSmoother`.

    Supported OSC addresses:
      * `/head/ypr`  (yaw_deg, pitch_deg, roll_deg)
      * `/head/quat` (w, x, y, z)
      * `/head/pos`  (x_m, y_m, z_m)
      * `/head/pose` (x, y, z, yaw, pitch, roll)  or  (x, y, z, w, qx, qy, qz)
    Also exposes `feed_camera_pose(yaw, pitch, roll, pos=None)` for optional camera trackers.
    """

    def __init__(self, smoother, host="127.0.0.1", port=9000):
        self.smoother = smoother
        self.host = str(host)
        self.port = int(port)
        self._sock = None
        self._running = False
        self._thread = None
        self.packets_received = 0
        self.last_address = ""

    def handle_packet(self, data):
        """Parse and apply one raw OSC UDP packet. Returns True if applied."""
        parsed = parse_osc_packet(data)
        if parsed is None:
            return False
        addr, vals = parsed
        self.last_address = addr
        if addr == "/head/ypr" and len(vals) >= 3:
            self.smoother.set_target_ypr(vals[0], vals[1], vals[2])
            self.packets_received += 1
            return True
        if addr == "/head/quat" and len(vals) >= 4:
            self.smoother.set_target_quat(vals[:4])
            self.packets_received += 1
            return True
        if addr == "/head/pos" and len(vals) >= 3:
            self.smoother.set_target_pos(vals[:3])
            self.packets_received += 1
            return True
        if addr == "/head/pose":
            if len(vals) >= 7:
                self.smoother.set_target_pos(vals[:3])
                self.smoother.set_target_quat(vals[3:7])
                self.packets_received += 1
                return True
            if len(vals) >= 6:
                self.smoother.set_target_pos(vals[:3])
                self.smoother.set_target_ypr(vals[3], vals[4], vals[5])
                self.packets_received += 1
                return True
        return False

    def feed_camera_pose(self, yaw_deg, pitch_deg, roll_deg, pos=None):
        """Feed orientation (and optional position) from an external camera tracker."""
        self.smoother.set_target_ypr(yaw_deg, pitch_deg, roll_deg)
        if pos is not None:
            self.smoother.set_target_pos(pos)

    def start(self):
        if self._running:
            return self.port
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.settimeout(0.05)
        self.port = sock.getsockname()[1]
        self._sock = sock
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="LL-OSCHeadTracker", daemon=True)
        self._thread.start()
        return self.port

    def stop(self):
        self._running = False
        th = self._thread
        self._thread = None
        if th is not None and th.is_alive():
            th.join(timeout=0.4)
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def _loop(self):
        while self._running and self._sock is not None:
            try:
                data, _ = self._sock.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                break
            self.handle_packet(data)


# --------------------------------------------------------------------------- #
# 3. Listener-Translation Control-Rate Recalculator (Click-Free Rendering)
# --------------------------------------------------------------------------- #
class ListenerMotionController:
    """Recomputes per-speaker time-alignment delays, 1/r level gains, and VBAP
    matrices at control rate (`listener_control_hz`, default 100 Hz) whenever
    the listener translates or rotates, smoothing both gains and fractional
    speaker delays across audio blocks so listener motion produces zero clicks."""

    def __init__(self, speakers, sample_rate=48000, params=None, initial_listener=None):
        self.speakers = [s.clone() for s in speakers]
        self.sample_rate = float(sample_rate)
        self.params = params.clone() if isinstance(params, ParameterSet) else ParameterSet()
        self.listener = initial_listener.clone() if isinstance(initial_listener, ListenerSpec) else ListenerSpec()
        self.n_ch = len(self.speakers)

        self.panner_engine = sp_pan.SpatialPannerEngine(self.speakers, self.listener, self.params)
        self._gain_smoother = sp_pan.GainVectorSmoother(self.n_ch)
        self._spk_delays = [
            sprop.FractionalDelayLine(sample_rate=self.sample_rate, max_delay_ms=80.0, order=3)
            for _ in range(self.n_ch)
        ]
        self._ctrl_accum_s = 0.0
        self._last_lis_key = None
        self.recompute_count = 0
        self._spk_align_delay_s = np.zeros(self.n_ch, dtype=np.float64)
        self._spk_align_gain = np.ones(self.n_ch, dtype=np.float64)
        self._recompute_now()

    def reset(self):
        self._gain_smoother.reset()
        for dl in self._spk_delays:
            dl.reset()
        self._ctrl_accum_s = 0.0

    def _recompute_now(self):
        metrics = sl.compute_speaker_metrics(self.speakers, self.listener, self.params)
        for i, m in enumerate(metrics):
            self._spk_align_delay_s[i] = m.auto_delay_ms * 1e-3
            self._spk_align_gain[i] = m.auto_gain_lin
        self.panner_engine = sp_pan.SpatialPannerEngine(self.speakers, self.listener, self.params)
        self._last_lis_key = (
            round(self.listener.x, 4), round(self.listener.y, 4), round(self.listener.z, 4),
            tuple(round(v, 4) for v in self.listener.orientation),
        )
        self.recompute_count += 1

    def update_listener(self, new_pos, new_quat=None, dt_sec=None, force=False):
        """Update listener pose; recomputes speaker delays, gains, and VBAP matrices
        at control rate `listener_control_hz` (~100 Hz) if pose changed."""
        self.listener.position = new_pos
        if new_quat is not None:
            self.listener.set_orientation(new_quat)
        if dt_sec is not None:
            self._ctrl_accum_s += max(0.0, float(dt_sec))

        ctrl_period = 1.0 / max(1.0, float(self.params["listener_control_hz"]))
        cur_key = (
            round(self.listener.x, 4), round(self.listener.y, 4), round(self.listener.z, 4),
            tuple(round(v, 4) for v in self.listener.orientation),
        )
        if force or (cur_key != self._last_lis_key and (dt_sec is None or self._ctrl_accum_s >= ctrl_period)):
            self._ctrl_accum_s = 0.0
            self._recompute_now()
            return True
        return False

    def render_source_block(self, mono_in, source_pos_world):
        """Render one mono source block to `(frames, n_ch)` float32 speaker feeds
        with smoothly ramped VBAP+alignment gains and smoothly glided fractional
        speaker delays (zero clicks as listener moves)."""
        x = np.asarray(mono_in, dtype=np.float32).reshape(-1)
        n = len(x)
        if n == 0:
            return np.zeros((0, self.n_ch), dtype=np.float32)

        g_pan = self.panner_engine.compute_gains(source_pos_world, include_distance=True)
        g_tot = g_pan * self._spk_align_gain
        out = np.zeros((n, self.n_ch), dtype=np.float32)
        self._gain_smoother.apply_add(x, g_tot, out)

        for ch in range(self.n_ch):
            if not self.speakers[ch].enabled:
                out[:, ch] = 0.0
                continue
            y_ch, _ = self._spk_delays[ch].process_block(out[:, ch], float(self._spk_align_delay_s[ch]))
            out[:, ch] = y_ch
        return out


# --------------------------------------------------------------------------- #
# 4. Sweet-Spot Map: r_E Error vs. Listener Position (Guide Phase 8)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class SweetSpotMap:
    """2D horizontal heat map of mean Gerzon `r_E` directional error across
    listener positions `(x, y)` for a speaker layout."""
    x_grid_m: np.ndarray           # shape (nx,)
    y_grid_m: np.ndarray           # shape (ny,)
    r_e_err_deg: np.ndarray        # shape (ny, nx) mean r_E angular error (deg)
    r_e_len: np.ndarray            # shape (ny, nx) mean |r_E|
    best_xy_m: Tuple[float, float]
    min_err_deg: float
    center_err_deg: float
    pct_under_5_deg: float
    pct_under_10_deg: float


def compute_sweet_spot_map(
    speakers,
    params=None,
    extent_m=1.5,
    n_grid=15,
    z_m=0.0,
    n_test_sources=12,
    source_dist_m=3.0,
):
    """Evaluate a 2D heat map of mean `r_E` localization error versus listener
    position `(x, y)` in `[-extent_m, +extent_m]^2` for `speakers`.

    At each candidate listener position `L = (x, y, z_m)`, simulates keeping the
    *center-calibrated* speaker gains (`pan` computed at origin `(0, 0, z_m)`)
    while measuring the resulting acoustic `r_E` vector seen from off-center `L`
    (with physical `1 / r_i` speaker propagation attenuation to `L`!).
    This reveals the true physical sweet spot where stereo/surround imaging holds.
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    n_g = max(3, int(n_grid))
    ext = max(0.25, float(extent_m))
    xs = np.linspace(-ext, +ext, n_g)
    ys = np.linspace(-ext, +ext, n_g)

    # Precompute center-calibrated speaker gains for a ring of test virtual sources
    lis_center = ListenerSpec(0.0, 0.0, float(z_m))
    center_eng = sp_pan.SpatialPannerEngine(speakers, lis_center, ps)
    # Test directions within stereo span if 2 speakers, else full 360 deg horizontal ring
    enabled_spks = [s for s in speakers if s.enabled and str(s.id).strip().upper() != "LFE"]
    if len(enabled_spks) == 2:
        span = float(ps["speaker_span_deg"])
        test_az = np.linspace(-0.5 * span, +0.5 * span, max(5, int(n_test_sources)))
    else:
        test_az = np.linspace(-180.0, 180.0, max(6, int(n_test_sources)), endpoint=False)

    test_sources = []
    for az in test_az:
        p_w = np.asarray(sm.spherical_to_cartesian(az, 0.0, source_dist_m), dtype=np.float64)
        p_w[2] += float(z_m)
        g_center = center_eng.pan_direction(lis_center.world_to_listener(p_w))
        test_sources.append((p_w, g_center))

    # Nominal speaker distances from center (for 1/r relative propagation weighting)
    r_center = np.array([max(sm.distance(s.position, lis_center.position), 0.1) for s in speakers], dtype=np.float64)
    spk_pos = np.array([s.position for s in speakers], dtype=np.float64)

    if snat.HAS_NATIVE and len(speakers) > 0 and len(test_sources) > 0:
        test_pos_arr = np.asarray([ts[0] for ts in test_sources], dtype=np.float64)
        g_center_arr = np.asarray([ts[1] for ts in test_sources], dtype=np.float64)
        err_map, len_map = snat.sweet_spot_map(
            xs, ys, float(z_m), spk_pos, r_center, test_pos_arr, g_center_arr
        )
    else:
        err_map = np.zeros((n_g, n_g), dtype=np.float64)
        len_map = np.zeros((n_g, n_g), dtype=np.float64)
        for iy, y in enumerate(ys):
            for ix, x in enumerate(xs):
                L = np.array([x, y, float(z_m)], dtype=np.float64)
                lis_xy = ListenerSpec(x, y, float(z_m))
                r_xy = np.maximum(np.linalg.norm(spk_pos - L[None, :], axis=1), 0.1)
                rel_att = r_center / r_xy
                errs, lens = [], []
                for p_w, g_c in test_sources:
                    gm = sp_pan.compute_gerzon_vectors(g_c * rel_att, speakers, lis_xy, lis_xy.world_to_listener(p_w))
                    errs.append(gm.r_e_err_deg)
                    lens.append(gm.r_e_len)
                err_map[iy, ix] = float(np.mean(errs))
                len_map[iy, ix] = float(np.mean(lens))

    best_flat = int(np.argmin(err_map))
    by, bx = divmod(best_flat, n_g)
    mid = n_g // 2

    return SweetSpotMap(
        x_grid_m=xs,
        y_grid_m=ys,
        r_e_err_deg=err_map,
        r_e_len=len_map,
        best_xy_m=(float(xs[bx]), float(ys[by])),
        min_err_deg=float(err_map[by, bx]),
        center_err_deg=float(err_map[mid, mid]),
        pct_under_5_deg=float(100.0 * np.mean(err_map < 5.0)),
        pct_under_10_deg=float(100.0 * np.mean(err_map < 10.0)),
    )


# --------------------------------------------------------------------------- #
# 5. Third-Order Ambisonics (16-Channel HOA3) Internal Rotation Bus
# --------------------------------------------------------------------------- #
class HOA3RotationBus:
    """Third-Order Ambisonics (order 3, 16 channels, AmbiX ACN / SN3D) internal
    soundfield bus for single-matrix head rotation and flexible decoding.

    Pipeline (Guide Phase 8):
      1. Encode M mono sources `(M, frames)` at world directions into 16-ch HOA3:
             B = Y_3^T @ X                  (shape 16 x frames)
      2. Rotate entire 16-ch soundfield by listener head orientation `q_head^-1`:
             B' = R_SH3(R_head^T) @ B       (one 16x16 matrix multiply!)
      3. Decode `B'` to any speaker layout via 3rd-order max-rE decoder matrix `D`:
             Y_spk = D @ B'                 (shape N_spk x frames)
    """

    ORDER = 3
    N_CHANNELS = 16

    def __init__(self, speakers=None, listener=None, use_max_re=True):
        self.use_max_re = bool(use_max_re)
        self.speakers = list(speakers) if speakers else []
        self.listener = listener.clone() if isinstance(listener, ListenerSpec) else ListenerSpec()
        self._panner = None
        if self.speakers:
            self.set_layout(self.speakers, self.listener)

    def set_layout(self, speakers, listener=None):
        self.speakers = [s.clone() for s in speakers]
        self.listener = listener.clone() if isinstance(listener, ListenerSpec) else ListenerSpec()
        self._panner = sp_pan.AmbisonicPanner(
            self.speakers, self.listener, order=self.ORDER, use_max_re=self.use_max_re
        )

    def encode_sources(self, src_2d, directions_world, gains=None):
        """Encode `(M, frames)` float32 mono tracks at `directions_world` `(M, 3)`
        into 16-channel HOA3 block `B` of shape `(16, frames)` float32."""
        X = np.asarray(src_2d, dtype=np.float32)
        if X.ndim == 1:
            X = X[None, :]
        m_src, n_frames = X.shape
        if m_src == 0 or n_frames == 0:
            return np.zeros((self.N_CHANNELS, n_frames), dtype=np.float32)
        Y3 = sp_pan.sh_encode_sn3d(self.ORDER, directions_world)  # (M, 16)
        if Y3.ndim == 1:
            Y3 = Y3[None, :]
        if gains is not None:
            g = np.asarray(gains, dtype=np.float64).reshape(-1, 1)
            Y3 = Y3 * g
        B = (Y3.T.astype(np.float32)) @ X  # (16, frames)
        return B.astype(np.float32)

    def rotation_matrix_for_head(self, q_head):
        """16x16 SH rotation matrix `R_SH3(R_head^T)` mapping World HOA3 -> Head-frame HOA3."""
        R_head_inv = sm.quat_to_matrix3(sm.quat_inverse(sm.quat_normalize(q_head)))
        return sp_pan.sh_rotation_matrix(self.ORDER, R_head_inv)

    def rotate_bus(self, B_16, q_head):
        """Rotate 16-channel HOA3 block `B_16` `(16, frames)` into head frame via one 16x16 matmul."""
        R_sh = self.rotation_matrix_for_head(q_head).astype(np.float32)
        return (R_sh @ np.asarray(B_16, dtype=np.float32)).astype(np.float32)

    def decode_to_speakers(self, B_16):
        """Decode 16-channel HOA3 block `(16, frames)` -> `(frames, N_speakers)` float32."""
        if self._panner is None or self._panner.n_real == 0:
            return np.zeros((B_16.shape[1], len(self.speakers)), dtype=np.float32)
        D = self._panner.decoder_matrix.astype(np.float32)  # (n_real, 16)
        Y_real = D @ np.asarray(B_16, dtype=np.float32)     # (n_real, frames)
        out = np.zeros((B_16.shape[1], len(self.speakers)), dtype=np.float32)
        for k, ch in enumerate(self._panner.real_indices):
            out[:, ch] = Y_real[k]
        return out


# --------------------------------------------------------------------------- #
# 6. Experimental 2.5D Wave Field Synthesis (WFS) for Large Uniform Arrays
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class WFSDrivingParameters:
    """Per-speaker 2.5D WFS driving delays, weights, active mask & spatial aliasing limit."""
    active_mask: np.ndarray        # bool (N_spk,)
    delays_sec: np.ndarray         # float64 (N_spk,)
    weights: np.ndarray            # float64 (N_spk,)
    spacing_m: float
    aliasing_freq_hz: float        # f_alias = c / (2 * dx)
    note: str = "Experimental 2.5D WFS mode — accurate below spatial aliasing frequency f_alias."


class WFSRenderer:
    """[EXPERIMENTAL] 2.5D Wave Field Synthesis (WFS) renderer for large uniform
    linear or circular loudspeaker arrays (Ahrens / Spors / Berkhout).

    Driving function for virtual point source `p_s` and secondary speaker `x_0`
    with inward unit normal `n_0`:
      * Secondary source visibility criterion: `active` iff `(x_0 - p_s) . n_0 > 0`
        (source behind array radiating through `x_0` into listening area).
      * Propagation delay: `tau_i = ||x_0 - p_s|| / c`
      * 2.5D amplitude weight:
            w_i = sqrt(d_ref / (d_ref + r_i)) * cos(phi_i) / sqrt(max(r_i, 0.1)) * dx
      * Pre-equalisation filter: `+3 dB/oct` (`sqrt(j*w/c)`) FIR up to `f_alias = c / (2*dx)`.
    """

    def __init__(self, speakers, sample_rate=48000, params=None):
        self.speakers = [s.clone() for s in speakers if s.enabled and str(s.id).strip().upper() != "LFE"]
        self.sample_rate = float(sample_rate)
        self.params = params.clone() if isinstance(params, ParameterSet) else ParameterSet()
        self.n_spk = len(self.speakers)
        self.spacing_m = self._estimate_spacing()
        self.aliasing_freq_hz = self._compute_aliasing_hz()
        self.prefilter_ir = self._design_prefilter_fir(64)

    def _estimate_spacing(self):
        if self.n_spk < 2:
            return 1.0
        pts = np.array([s.position for s in self.speakers], dtype=np.float64)
        nn = []
        for i in range(self.n_spk):
            dists = np.linalg.norm(pts - pts[i], axis=1)
            dists[i] = 1e9
            nn.append(float(np.min(dists)))
        return max(0.02, float(np.median(nn)))

    def _compute_aliasing_hz(self):
        c = sm.speed_of_sound(self.params["temperature_c"])
        return float(c / (2.0 * self.spacing_m))

    def _design_prefilter_fir(self, n_taps=64):
        """Causal +3 dB/oct (`sqrt(f)`) WFS pre-filter flat above `f_alias`."""
        nfft = max(256, n_taps * 4)
        freqs = np.fft.rfftfreq(nfft, d=1.0 / self.sample_rate)
        f_al = min(self.aliasing_freq_hz, 0.45 * self.sample_rate)
        f_ref = max(100.0, min(1000.0, f_al))
        mag = np.sqrt(np.clip(freqs, 20.0, f_al) / f_ref)
        mag[0] = 0.0
        ir = np.fft.irfft(mag, n=nfft)
        half = n_taps // 2
        return (np.roll(ir, half)[:n_taps] * np.hanning(n_taps)).astype(np.float32)

    def compute_driving_parameters(self, source_pos_world):
        """Compute WFS active mask, delays [s], and 2.5D amplitude weights for `source_pos_world`."""
        p_s = sm.vec3(source_pos_world)
        c = sm.speed_of_sound(self.params["temperature_c"])
        d_ref = float(self.params["wfs_ref_line_m"])
        dx = self.spacing_m

        active = np.zeros(self.n_spk, dtype=bool)
        delays = np.zeros(self.n_spk, dtype=np.float64)
        weights = np.zeros(self.n_spk, dtype=np.float64)

        for i, sp in enumerate(self.speakers):
            x0 = sp.position
            n0 = sm.normalize(sp.aim_vector, fallback=(0.0, -1.0, 0.0))
            v = x0 - p_s  # vector from virtual source to speaker
            r = sm.norm(v)
            if r < 1e-4:
                continue
            cos_phi = float(np.dot(v / r, n0))
            if cos_phi > 0.0:
                active[i] = True
                delays[i] = r / c
                weights[i] = math.sqrt(d_ref / (d_ref + r)) * (cos_phi / math.sqrt(max(r, 0.1))) * dx

        # Normalize peak weight gently so output stays bounded
        w_norm = float(np.linalg.norm(weights))
        if w_norm > sm.EPS:
            weights /= w_norm

        return WFSDrivingParameters(
            active_mask=active,
            delays_sec=delays,
            weights=weights,
            spacing_m=dx,
            aliasing_freq_hz=self.aliasing_freq_hz,
        )
