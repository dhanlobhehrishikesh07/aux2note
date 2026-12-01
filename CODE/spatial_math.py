"""
spatial_math.py  (Aux2Note Spatial Audio v3 — Phase 0)

Pure-NumPy/math 3D geometry, coordinate conversions, unit quaternions,
4x4 homogeneous transforms, specular reflection, and acoustic constants.

Coordinate Frame (World Frame, right-handed, metres, seconds):
    Listener default at origin (0, 0, 0) facing +Y:
        +X = Right
        +Y = Front
        +Z = Up

Spherical Coordinates (azimuth_deg, elevation_deg, distance):
    azimuth_deg   : 0 = Front (+Y), +90 = Right (+X), -90 = Left (-X), +/-180 = Back (-Y)
    elevation_deg : 0 = Horizontal plane, +90 = Directly overhead (+Z), -90 = Below (-Z)
    distance      : Euclidean radius r >= 0 (metres)
    Formulas:
        x = d * cos(el) * sin(az)
        y = d * cos(el) * cos(az)
        z = d * sin(el)

Cylindrical Coordinates (rho, phi_deg, z):
    rho     : horizontal radius sqrt(x^2 + y^2) >= 0 (metres)
    phi_deg : horizontal angle matching azimuth (0 = +Y, +90 = +X)
    z       : height (metres)

Unit Quaternions:
    Stored as float64 4-vectors q = (w, x, y, z) with ||q|| = 1, where w is the
    scalar part and (x, y, z) is the vector part.
"""

import math
import numpy as np

EPS = 1e-12
DEFAULT_HEAD_RADIUS_M = 0.0875


# --------------------------------------------------------------------------- #
# Acoustic constants & analytic perception formulas
# --------------------------------------------------------------------------- #
def speed_of_sound(temperature_c=20.0):
    """Speed of sound in dry air (m/s) as a linear function of temperature.

    Formula:
        c(T) = 331.3 + 0.606 * T   [m/s],  T in degrees Celsius.
    At T = 20 C, c = 343.42 m/s.
    """
    return 331.3 + 0.606 * float(temperature_c)


def woodworth_itd(azimuth_deg, elevation_deg=0.0, head_radius_m=DEFAULT_HEAD_RADIUS_M,
                  temperature_c=20.0, itd_scale=1.0):
    """Signed Woodworth spherical-head interaural time difference (seconds).

    Coordinate frame: World / Listener frame (+X right, +Y front, +Z up).
    Positive ITD means the sound arrives at the RIGHT ear earlier (source on +X side).

    Formula:
        lat   = sin(az) * cos(el)             in [-1, +1]
        theta = arcsin(|lat|)                 in [0, pi/2]  (radians)
        ITD   = sign(lat) * itd_scale * (a / c) * (sin(theta) + theta)   [s]
    where a = head_radius_m (default 0.0875 m) and c = speed_of_sound(temperature_c).
    At az = +90 deg, el = 0 deg, T = 20 C: ITD ≈ +0.000654 s (~0.65-0.66 ms).
    """
    az = math.radians(wrap_deg(azimuth_deg))
    el = math.radians(clamp(float(elevation_deg), -90.0, 90.0))
    lat = math.sin(az) * math.cos(el)
    theta = math.asin(clamp(abs(lat), 0.0, 1.0))
    c = speed_of_sound(temperature_c)
    mag = float(itd_scale) * (float(head_radius_m) / c) * (math.sin(theta) + theta)
    return mag if lat >= 0.0 else -mag


# --------------------------------------------------------------------------- #
# Scalar & 3-vector helpers
# --------------------------------------------------------------------------- #
def clamp(value, lo, hi):
    """Clamp scalar `value` to [lo, hi]."""
    return lo if value < lo else (hi if value > hi else value)


def wrap_deg(angle_deg):
    """Wrap an angle in degrees to (-180.0, +180.0].

    Formula: ((angle + 180) mod 360) - 180, mapping -180 -> +180.
    """
    d = (float(angle_deg) + 180.0) % 360.0 - 180.0
    return 180.0 if d == -180.0 else d


def vec3(x, y=None, z=None):
    """Construct a float64 3-vector [x, y, z] in metres (or dimensionless direction).

    Accepts either three scalars `vec3(x, y, z)` or a 3-element iterable `vec3(v)`.
    """
    if y is None and z is None:
        arr = np.asarray(x, dtype=np.float64).reshape(3)
        return arr.copy()
    return np.array([float(x), float(y), float(z)], dtype=np.float64)


def norm(v):
    """Euclidean length ||v||_2 = sqrt(sum(v_i^2)) (same units as v)."""
    a = np.asarray(v, dtype=np.float64)
    return float(np.linalg.norm(a))


def normalize(v, fallback=(0.0, 1.0, 0.0)):
    """Unit vector v / ||v||_2; returns `fallback` if ||v||_2 <= EPS."""
    a = np.asarray(v, dtype=np.float64)
    n = float(np.linalg.norm(a))
    if n <= EPS:
        return np.asarray(fallback, dtype=np.float64).copy()
    return a / n


def dot(a, b):
    """Inner product a . b = sum(a_i * b_i)."""
    return float(np.dot(np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)))


def cross(a, b):
    """Right-handed 3D cross product a x b."""
    return np.cross(np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)).astype(np.float64)


def distance(a, b):
    """Euclidean distance ||a - b||_2 in metres."""
    return float(np.linalg.norm(np.asarray(a, dtype=np.float64) - np.asarray(b, dtype=np.float64)))


def angle_between(a, b):
    """Unsigned angle between 3D vectors `a` and `b` in radians, in [0, pi].

    Formula: arccos(clamp((a . b) / (||a|| ||b||), -1, 1)).
    """
    na = norm(a)
    nb = norm(b)
    if na <= EPS or nb <= EPS:
        return 0.0
    c = clamp(dot(a, b) / (na * nb), -1.0, 1.0)
    return math.acos(c)


# --------------------------------------------------------------------------- #
# Coordinate conversions (World frame: +X right, +Y front, +Z up)
# --------------------------------------------------------------------------- #
def spherical_to_cartesian(azimuth_deg, elevation_deg, distance_m):
    """Convert spherical (azimuth_deg, elevation_deg, distance_m) to Cartesian (x, y, z) [m].

    Formulas:
        x = d * cos(el) * sin(az)
        y = d * cos(el) * cos(az)
        z = d * sin(el)
    where az = 0 is +Y (front), +90 is +X (right), el = +90 is +Z (up).
    """
    az = math.radians(float(azimuth_deg))
    el = math.radians(clamp(float(elevation_deg), -90.0, 90.0))
    d = max(0.0, float(distance_m))
    h = d * math.cos(el)
    return (h * math.sin(az), h * math.cos(az), d * math.sin(el))


def cartesian_to_spherical(x, y, z):
    """Convert Cartesian (x, y, z) [m] to spherical (azimuth_deg, elevation_deg, distance_m).

    Formulas:
        d  = sqrt(x^2 + y^2 + z^2)
        az = atan2(x, y)            in (-180, +180] deg
        el = arcsin(clamp(z/d,-1,1)) in [-90, +90] deg
    At the origin (d <= EPS) returns (0.0, 0.0, 0.0).
    """
    x, y, z = float(x), float(y), float(z)
    d = math.sqrt(x * x + y * y + z * z)
    if d <= EPS:
        return (0.0, 0.0, 0.0)
    el = math.degrees(math.asin(clamp(z / d, -1.0, 1.0)))
    horiz = math.hypot(x, y)
    az = 0.0 if horiz <= EPS else wrap_deg(math.degrees(math.atan2(x, y)))
    return (az, el, d)


def cylindrical_to_cartesian(rho, phi_deg, z):
    """Convert cylindrical (rho [m], phi_deg [deg], z [m]) to Cartesian (x, y, z) [m].

    Formulas (matching azimuth convention: phi = 0 is +Y front, +90 is +X right):
        x = rho * sin(phi)
        y = rho * cos(phi)
        z = z
    """
    r = max(0.0, float(rho))
    phi = math.radians(float(phi_deg))
    return (r * math.sin(phi), r * math.cos(phi), float(z))


def cartesian_to_cylindrical(x, y, z):
    """Convert Cartesian (x, y, z) [m] to cylindrical (rho [m], phi_deg [deg], z [m]).

    Formulas:
        rho = sqrt(x^2 + y^2)
        phi = atan2(x, y) in (-180, +180] deg (0 if rho <= EPS)
        z   = z
    """
    x, y, z = float(x), float(y), float(z)
    rho = math.hypot(x, y)
    phi = 0.0 if rho <= EPS else wrap_deg(math.degrees(math.atan2(x, y)))
    return (rho, phi, z)


# --------------------------------------------------------------------------- #
# Unit Quaternions q = (w, x, y, z)
# --------------------------------------------------------------------------- #
def quat_identity():
    """Identity unit quaternion (1, 0, 0, 0) representing zero rotation."""
    return np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64)


def quat_normalize(q):
    """Normalize quaternion q = (w, x, y, z) to unit length ||q|| = 1.

    Falls back to identity (1, 0, 0, 0) if ||q|| <= EPS.
    """
    a = np.asarray(q, dtype=np.float64).reshape(4)
    n = float(np.linalg.norm(a))
    if n <= EPS:
        return quat_identity()
    return a / n


def quat_conjugate(q):
    """Quaternion conjugate q* = (w, -x, -y, -z). Equal to inverse for unit q."""
    w, x, y, z = np.asarray(q, dtype=np.float64).reshape(4)
    return np.array([w, -x, -y, -z], dtype=np.float64)


def quat_inverse(q):
    """Quaternion inverse q^-1 = q* / ||q||^2."""
    a = np.asarray(q, dtype=np.float64).reshape(4)
    n2 = float(np.dot(a, a))
    if n2 <= EPS:
        return quat_identity()
    return np.array([a[0], -a[1], -a[2], -a[3]], dtype=np.float64) / n2


def quat_multiply(q1, q2):
    """Hamilton product q = q1 * q2 (applies rotation q2 first, then q1).

    Formula:
        w = w1*w2 - x1*x2 - y1*y2 - z1*z2
        x = w1*x2 + x1*w2 + y1*z2 - z1*y2
        y = w1*y2 - x1*z2 + y1*w2 + z1*x2
        z = w1*z2 + x1*y2 - y1*x2 + z1*w2
    """
    w1, x1, y1, z1 = np.asarray(q1, dtype=np.float64).reshape(4)
    w2, x2, y2, z2 = np.asarray(q2, dtype=np.float64).reshape(4)
    return np.array([
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    ], dtype=np.float64)


def quat_from_axis_angle(axis, angle_rad):
    """Unit quaternion rotating right-handedly by `angle_rad` around `axis`.

    Formula: q = (cos(theta/2), u_x sin(theta/2), u_y sin(theta/2), u_z sin(theta/2))
    where u = axis / ||axis||.
    """
    u = normalize(axis, fallback=(0.0, 0.0, 1.0))
    half = 0.5 * float(angle_rad)
    s = math.sin(half)
    return np.array([math.cos(half), u[0] * s, u[1] * s, u[2] * s], dtype=np.float64)


def quat_from_ypr(yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0):
    """Listener/object orientation quaternion from audio yaw, pitch, roll (degrees).

    Convention (World frame: +X right, +Y front, +Z up):
      * yaw_deg   : turn right (clockwise from above, i.e., rotation by -yaw about +Z)
                    so yaw = +90 deg turns +Y (front) to +X (right).
      * pitch_deg : tilt nose up (+X right-hand rotation by +pitch).
      * roll_deg  : tilt right ear down (+Y right-hand rotation by +roll).
    Intrinsic application order: Yaw -> Pitch -> Roll: q = q_yaw * q_pitch * q_roll.
    """
    q_yaw = quat_from_axis_angle((0.0, 0.0, 1.0), -math.radians(float(yaw_deg)))
    q_pitch = quat_from_axis_angle((1.0, 0.0, 0.0), math.radians(float(pitch_deg)))
    q_roll = quat_from_axis_angle((0.0, 1.0, 0.0), math.radians(float(roll_deg)))
    return quat_normalize(quat_multiply(quat_multiply(q_yaw, q_pitch), q_roll))


def quat_to_matrix3(q):
    """Convert unit quaternion q = (w, x, y, z) to its 3x3 orthogonal rotation matrix R.

    Satisfies R @ v == quat_rotate_vec(q, v) for all 3-vectors v.
    """
    w, x, y, z = quat_normalize(q)
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return np.array([
        [1.0 - 2.0 * (yy + zz), 2.0 * (xy - wz),       2.0 * (xz + wy)],
        [2.0 * (xy + wz),       1.0 - 2.0 * (xx + zz), 2.0 * (yz - wx)],
        [2.0 * (xz - wy),       2.0 * (yz + wx),       1.0 - 2.0 * (xx + yy)],
    ], dtype=np.float64)


def matrix3_to_quat(R):
    """Convert a proper 3x3 rotation matrix R (R^T R = I, det R = +1) to unit quaternion (w, x, y, z).

    Uses Shepperd's numerically stable trace/branch method.
    """
    M = np.asarray(R, dtype=np.float64).reshape(3, 3)
    tr = M[0, 0] + M[1, 1] + M[2, 2]
    if tr > 0.0:
        s = 2.0 * math.sqrt(tr + 1.0)
        w = 0.25 * s
        x = (M[2, 1] - M[1, 2]) / s
        y = (M[0, 2] - M[2, 0]) / s
        z = (M[1, 0] - M[0, 1]) / s
    elif M[0, 0] > M[1, 1] and M[0, 0] > M[2, 2]:
        s = 2.0 * math.sqrt(1.0 + M[0, 0] - M[1, 1] - M[2, 2])
        w = (M[2, 1] - M[1, 2]) / s
        x = 0.25 * s
        y = (M[0, 1] + M[1, 0]) / s
        z = (M[0, 2] + M[2, 0]) / s
    elif M[1, 1] > M[2, 2]:
        s = 2.0 * math.sqrt(1.0 + M[1, 1] - M[0, 0] - M[2, 2])
        w = (M[0, 2] - M[2, 0]) / s
        x = (M[0, 1] + M[1, 0]) / s
        y = 0.25 * s
        z = (M[1, 2] + M[2, 1]) / s
    else:
        s = 2.0 * math.sqrt(1.0 + M[2, 2] - M[0, 0] - M[1, 1])
        w = (M[1, 0] - M[0, 1]) / s
        x = (M[0, 2] + M[2, 0]) / s
        y = (M[1, 2] + M[2, 1]) / s
        z = 0.25 * s
    q = quat_normalize((w, x, y, z))
    return -q if q[0] < 0.0 else q


def quat_rotate_vec(q, v):
    """Rotate 3-vector `v` by unit quaternion `q` using v' = q * (0, v) * q^-1.

    Uses the fast vector form:
        t  = 2 * (q_vec x v)
        v' = v + w * t + (q_vec x t)
    """
    qn = quat_normalize(q)
    w = qn[0]
    qv = qn[1:]
    vv = np.asarray(v, dtype=np.float64).reshape(3)
    t = 2.0 * np.cross(qv, vv)
    return vv + w * t + np.cross(qv, t)


def quat_slerp(q0, q1, t):
    """Shortest-arc spherical linear interpolation between unit quaternions `q0` and `q1`.

    Formula (for t in [0, 1], dot = q0 . q1 >= 0, Omega = arccos(dot)):
        q(t) = (sin((1 - t) Omega) / sin(Omega)) q0 + (sin(t Omega) / sin(Omega)) q1
    Falls back smoothly to normalized linear interpolation when Omega < 1e-6 rad.
    """
    a = quat_normalize(q0)
    b = quat_normalize(q1)
    u = clamp(float(t), 0.0, 1.0)
    d = float(np.dot(a, b))
    if d < 0.0:
        b = -b
        d = -d
    d = clamp(d, -1.0, 1.0)
    if d > 1.0 - 1e-6:
        return quat_normalize((1.0 - u) * a + u * b)
    omega = math.acos(d)
    sin_o = math.sin(omega)
    w0 = math.sin((1.0 - u) * omega) / sin_o
    w1 = math.sin(u * omega) / sin_o
    return quat_normalize(w0 * a + w1 * b)


# --------------------------------------------------------------------------- #
# 4x4 Homogeneous Transforms M = [R t; 0 1]
# --------------------------------------------------------------------------- #
def make_transform(position=(0.0, 0.0, 0.0), quat=(1.0, 0.0, 0.0, 0.0)):
    """Build 4x4 rigid-body homogeneous transform M = [R t; 0 1] (local -> world).

    `position` is translation t = (x, y, z) [m]; `quat` is unit orientation quaternion.
    """
    M = np.eye(4, dtype=np.float64)
    M[:3, :3] = quat_to_matrix3(quat)
    M[:3, 3] = np.asarray(position, dtype=np.float64).reshape(3)
    return M


def invert_transform(M):
    """Exact inverse of rigid-body transform M = [R t; 0 1].

    Formula:
        M^-1 = [R^T  -R^T t]
               [0     1    ]
    """
    A = np.asarray(M, dtype=np.float64).reshape(4, 4)
    R = A[:3, :3]
    t = A[:3, 3]
    Rt = R.T
    inv = np.eye(4, dtype=np.float64)
    inv[:3, :3] = Rt
    inv[:3, 3] = -(Rt @ t)
    return inv


def transform_point(M, p):
    """Apply 4x4 homogeneous transform M to a 3D point p [m]: p' = R p + t."""
    A = np.asarray(M, dtype=np.float64).reshape(4, 4)
    pt = np.asarray(p, dtype=np.float64).reshape(3)
    return A[:3, :3] @ pt + A[:3, 3]


def transform_points(M, pts):
    """Batch-apply 4x4 homogeneous transform M to `(N, 3)` array of 3D points [m].

    Formula: P' = P @ R^T + t.
    """
    A = np.asarray(M, dtype=np.float64).reshape(4, 4)
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 3)
    return P @ A[:3, :3].T + A[:3, 3]


def transform_direction(M, d):
    """Apply only the rotation part R of transform M to a 3D direction vector d: d' = R d."""
    A = np.asarray(M, dtype=np.float64).reshape(4, 4)
    dv = np.asarray(d, dtype=np.float64).reshape(3)
    return A[:3, :3] @ dv


def world_to_listener(p_world, listener_pos=(0.0, 0.0, 0.0), listener_quat=(1.0, 0.0, 0.0, 0.0)):
    """Transform a world point p_world [m] into the listener's local frame.

    Formula: p_listener = M_listener^-1 * p_world = R^T (p_world - L).
    """
    M = make_transform(listener_pos, listener_quat)
    return transform_point(invert_transform(M), p_world)


def listener_to_world(p_listener, listener_pos=(0.0, 0.0, 0.0), listener_quat=(1.0, 0.0, 0.0, 0.0)):
    """Transform a listener-local point p_listener [m] into the world frame.

    Formula: p_world = M_listener * p_listener = R * p_listener + L.
    """
    M = make_transform(listener_pos, listener_quat)
    return transform_point(M, p_listener)


# --------------------------------------------------------------------------- #
# Ray reflection
# --------------------------------------------------------------------------- #
def reflect(direction, normal):
    """Specular reflection of ray `direction` across surface `normal`.

    Formula:
        d' = d - 2 * (d . n_hat) * n_hat
    where n_hat = normal / ||normal||. Preserves ||d'|| == ||d||.
    """
    d = np.asarray(direction, dtype=np.float64).reshape(3)
    n = normalize(normal, fallback=(0.0, 0.0, 1.0))
    return d - 2.0 * float(np.dot(d, n)) * n
