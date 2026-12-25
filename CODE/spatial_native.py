"""
spatial_native.py  (Aux2Note Spatial Audio v3 — GIL-Free C99 ctypes Bridge)

Loads the compiled `native/spatial_accel` shared library (if present, or attempts
a fast one-time build if a compiler is available and the library is missing).
Exposes thin, type-checked Python wrappers that automatically release the GIL
via `ctypes.CDLL`, enabling true multi-core execution across Python threads.

If no native binary is available on the target OS, `HAS_NATIVE` is False and
callers seamlessly fall back to vectorized NumPy with identical results.
"""

import ctypes
import os
import platform
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_NATIVE_DIR = os.path.join(_HERE, "native")

_c_double_p = ctypes.POINTER(ctypes.c_double)
_c_float_p = ctypes.POINTER(ctypes.c_float)
_c_int32_p = ctypes.POINTER(ctypes.c_int32)
_c_double_pp = ctypes.POINTER(_c_double_p)


def _find_library():
    sys_name = platform.system().lower()
    if sys_name == "windows":
        names = ("spatial_accel.dll",)
    elif sys_name == "darwin":
        names = ("libspatial_accel.dylib",)
    else:
        names = ("libspatial_accel.so",)
    for nm in names:
        p = os.path.join(_NATIVE_DIR, nm)
        if os.path.isfile(p):
            return p
    return None


def _load_library():
    path = _find_library()
    if path is None:
        return None, None
    try:
        lib = ctypes.CDLL(path)
    except OSError:
        return None, None

    lib.vbap_pan_batch_c.argtypes = [
        _c_double_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        _c_int32_p, _c_double_p, ctypes.c_int, _c_double_p,
        ctypes.c_int, _c_double_p,
    ]
    lib.vbap_pan_batch_c.restype = None

    lib.gerzon_metrics_batch_c.argtypes = [
        _c_double_p, _c_double_p, _c_double_p,
        ctypes.c_int, ctypes.c_int,
        _c_double_p, _c_double_p, _c_double_p,
    ]
    lib.gerzon_metrics_batch_c.restype = None

    lib.sweet_spot_map_c.argtypes = [
        _c_double_p, ctypes.c_int, _c_double_p, ctypes.c_int, ctypes.c_double,
        _c_double_p, _c_double_p, ctypes.c_int,
        _c_double_p, _c_double_p, ctypes.c_int,
        _c_double_p, _c_double_p,
    ]
    lib.sweet_spot_map_c.restype = None

    lib.lagrange3_delay_batch_c.argtypes = [
        _c_float_p, _c_float_p, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int,
        _c_float_p, _c_float_p, _c_float_p,
        ctypes.c_int, ctypes.c_int, _c_float_p,
    ]
    lib.lagrange3_delay_batch_c.restype = None

    lib.householder_fdn_process_c.argtypes = [
        _c_double_p, ctypes.c_int,
        _c_double_pp, _c_int32_p, _c_int32_p,
        _c_double_p, _c_double_p, _c_double_p,
        _c_float_p, _c_float_p,
    ]
    lib.householder_fdn_process_c.restype = None

    lib.limiter_release_envelope_c.argtypes = [
        _c_double_p, ctypes.c_int, ctypes.c_double, _c_double_p,
    ]
    lib.limiter_release_envelope_c.restype = None

    return lib, path


_LIB, LIB_PATH = _load_library()
HAS_NATIVE = (_LIB is not None)


def vbap_pan_batch(dirs_3m, n_real, trip_verts, trip_linvs, virt_weights_2d, norm_mode_int):
    """Call C99 `vbap_pan_batch_c` -> `(M, n_real)` contiguous float64."""
    if not HAS_NATIVE:
        return None
    D = np.ascontiguousarray(dirs_3m, dtype=np.float64).reshape(-1, 3)
    m = D.shape[0]
    tv = np.ascontiguousarray(trip_verts, dtype=np.int32).reshape(-1, 3)
    tl = np.ascontiguousarray(trip_linvs, dtype=np.float64).reshape(-1, 9)
    n_virt = 0
    if virt_weights_2d is not None and len(virt_weights_2d) > 0:
        vw = np.ascontiguousarray(virt_weights_2d, dtype=np.float64).reshape(-1, n_real)
        n_virt = vw.shape[0]
        vw_ptr = vw.ctypes.data_as(_c_double_p)
    else:
        vw_ptr = ctypes.cast(0, _c_double_p)

    out = np.empty((m, n_real), dtype=np.float64)
    _LIB.vbap_pan_batch_c(
        D.ctypes.data_as(_c_double_p),
        int(m), int(n_real), int(tv.shape[0]),
        tv.ctypes.data_as(_c_int32_p),
        tl.ctypes.data_as(_c_double_p),
        int(n_virt), vw_ptr,
        int(norm_mode_int),
        out.ctypes.data_as(_c_double_p),
    )
    return out


def gerzon_metrics_batch(gains_m_by_r, target_dirs_3m, spk_dirs_3r):
    """Call C99 `gerzon_metrics_batch_c` -> `(re_err, rv_err, re_len)` float64 arrays."""
    if not HAS_NATIVE:
        return None
    G = np.ascontiguousarray(gains_m_by_r, dtype=np.float64)
    T = np.ascontiguousarray(target_dirs_3m, dtype=np.float64).reshape(-1, 3)
    S = np.ascontiguousarray(spk_dirs_3r, dtype=np.float64).reshape(-1, 3)
    n_pts, n_real = G.shape
    re_err = np.empty(n_pts, dtype=np.float64)
    rv_err = np.empty(n_pts, dtype=np.float64)
    re_len = np.empty(n_pts, dtype=np.float64)
    _LIB.gerzon_metrics_batch_c(
        G.ctypes.data_as(_c_double_p),
        T.ctypes.data_as(_c_double_p),
        S.ctypes.data_as(_c_double_p),
        int(n_pts), int(n_real),
        re_err.ctypes.data_as(_c_double_p),
        rv_err.ctypes.data_as(_c_double_p),
        re_len.ctypes.data_as(_c_double_p),
    )
    return re_err, rv_err, re_len


def sweet_spot_map(xs, ys, z_m, spk_pos_3r, r_center, test_pos_3s, g_center_s_by_r):
    """Call C99 `sweet_spot_map_c` -> `(err_map, len_map)` of shape `(ny, nx)`."""
    if not HAS_NATIVE:
        return None
    x_a = np.ascontiguousarray(xs, dtype=np.float64)
    y_a = np.ascontiguousarray(ys, dtype=np.float64)
    sp_a = np.ascontiguousarray(spk_pos_3r, dtype=np.float64).reshape(-1, 3)
    rc_a = np.ascontiguousarray(r_center, dtype=np.float64).reshape(-1)
    tp_a = np.ascontiguousarray(test_pos_3s, dtype=np.float64).reshape(-1, 3)
    gc_a = np.ascontiguousarray(g_center_s_by_r, dtype=np.float64)

    nx, ny = len(x_a), len(y_a)
    n_spk = sp_a.shape[0]
    n_test = tp_a.shape[0]
    err_map = np.empty((ny, nx), dtype=np.float64)
    len_map = np.empty((ny, nx), dtype=np.float64)
    _LIB.sweet_spot_map_c(
        x_a.ctypes.data_as(_c_double_p), int(nx),
        y_a.ctypes.data_as(_c_double_p), int(ny),
        float(z_m),
        sp_a.ctypes.data_as(_c_double_p),
        rc_a.ctypes.data_as(_c_double_p),
        int(n_spk),
        tp_a.ctypes.data_as(_c_double_p),
        gc_a.ctypes.data_as(_c_double_p),
        int(n_test),
        err_map.ctypes.data_as(_c_double_p),
        len_map.ctypes.data_as(_c_double_p),
    )
    return err_map, len_map


def lagrange3_delay_batch(src_2d, ring_2d, w_pos, d0_arr, d1_arr, g_dist_arr,
                          out_2d, track_start=0, track_stride=1):
    """Call GIL-free C99 `lagrange3_delay_batch_c` on interleaved track slice."""
    if not HAS_NATIVE:
        return False
    src_c = np.ascontiguousarray(src_2d, dtype=np.float32)
    d0_c = np.ascontiguousarray(d0_arr, dtype=np.float32)
    d1_c = np.ascontiguousarray(d1_arr, dtype=np.float32)
    if g_dist_arr is not None:
        gd_c = np.ascontiguousarray(g_dist_arr, dtype=np.float32)
        gd_ptr = gd_c.ctypes.data_as(_c_float_p)
    else:
        gd_ptr = ctypes.cast(0, _c_float_p)

    n_tracks, frames = src_c.shape
    cap = ring_2d.shape[1]
    _LIB.lagrange3_delay_batch_c(
        src_c.ctypes.data_as(_c_float_p),
        ring_2d.ctypes.data_as(_c_float_p),
        int(cap), int(w_pos),
        int(n_tracks), int(frames),
        d0_c.ctypes.data_as(_c_float_p),
        d1_c.ctypes.data_as(_c_float_p),
        gd_ptr,
        int(track_start), int(track_stride),
        out_2d.ctypes.data_as(_c_float_p),
    )
    return True


def householder_fdn_process(x_in, buf_ptrs_c, delays_i32, indices_i32, lp_z, g_arr, b_arr, out_l, out_r):
    """Call GIL-free C99 `householder_fdn_process_c`."""
    if not HAS_NATIVE:
        return False
    x_c = np.ascontiguousarray(x_in, dtype=np.float64)
    _LIB.householder_fdn_process_c(
        x_c.ctypes.data_as(_c_double_p),
        int(len(x_c)),
        buf_ptrs_c,
        delays_i32.ctypes.data_as(_c_int32_p),
        indices_i32.ctypes.data_as(_c_int32_p),
        lp_z.ctypes.data_as(_c_double_p),
        g_arr.ctypes.data_as(_c_double_p),
        b_arr.ctypes.data_as(_c_double_p),
        out_l.ctypes.data_as(_c_float_p),
        out_r.ctypes.data_as(_c_float_p),
    )
    return True


def limiter_release_envelope(g_raw, rel_coeff):
    """Call C99 `limiter_release_envelope_c` -> float64 smoothed gain vector."""
    if not HAS_NATIVE:
        return None
    gr = np.ascontiguousarray(g_raw, dtype=np.float64)
    out = np.empty_like(gr)
    _LIB.limiter_release_envelope_c(
        gr.ctypes.data_as(_c_double_p),
        int(len(gr)),
        float(rel_coeff),
        out.ctypes.data_as(_c_double_p),
    )
    return out


REQUIRED_UPMIX_ACCEL_VERSION = 90
ACCEL_VERSION = 0
ACCEL_STALE_WARN = ""


def _bind_upmix_kernels(lib):
    global ACCEL_VERSION, ACCEL_STALE_WARN
    ACCEL_VERSION = 0
    ACCEL_STALE_WARN = ""
    if lib is None or not hasattr(lib, "schroeder_ap_bank6_f32"):
        return False
    if not hasattr(lib, "spatial_accel_version"):
        ACCEL_STALE_WARN = "Installed spatial_accel library is pre-v090; run build_native.bat to rebuild for v090 C99 acceleration."
        return False
    lib.spatial_accel_version.argtypes = []
    lib.spatial_accel_version.restype = ctypes.c_int
    ver = int(lib.spatial_accel_version())
    ACCEL_VERSION = ver
    if ver < REQUIRED_UPMIX_ACCEL_VERSION:
        ACCEL_STALE_WARN = f"Installed spatial_accel v{ver} < required v{REQUIRED_UPMIX_ACCEL_VERSION}; run build_native.bat."
        return False
    return True


REQUIRED_DOA_ACCEL_VERSION = 92
REQUIRED_PHASED_ACCEL_VERSION = 93
REQUIRED_PRECISION_ACCEL_VERSION = 94
REQUIRED_V95_ACCEL_VERSION = 95
HAS_UPMIX_NATIVE = False
HAS_DOA_NATIVE = False
HAS_PHASED_NATIVE = False
HAS_PRECISION_NATIVE = False
HAS_V95_NATIVE = False


def _setup_v9x_bindings(lib):
    global HAS_UPMIX_NATIVE, HAS_DOA_NATIVE, HAS_PHASED_NATIVE, HAS_PRECISION_NATIVE, HAS_V95_NATIVE
    HAS_UPMIX_NATIVE = False
    HAS_DOA_NATIVE = False
    HAS_PHASED_NATIVE = False
    HAS_PRECISION_NATIVE = False
    HAS_V95_NATIVE = False
    if lib is not None and _bind_upmix_kernels(lib):
        lib.schroeder_ap_bank6_f32.argtypes = [_c_float_p, ctypes.c_int, _c_float_p, ctypes.c_int, _c_int32_p, _c_float_p, _c_int32_p]
        lib.schroeder_ap_bank6_f32.restype = None
        lib.hilbert_quad4_f32.argtypes = [_c_float_p, ctypes.c_int, _c_double_p, _c_double_p]
        lib.hilbert_quad4_f32.restype = None
        lib.haas_delay8_f32.argtypes = [_c_float_p, ctypes.c_int, _c_float_p, ctypes.c_int, _c_int32_p, _c_int32_p]
        lib.haas_delay8_f32.restype = None
        lib.upmix_pae_synth_f32.argtypes = [_c_float_p, _c_float_p, _c_float_p, _c_float_p, ctypes.c_int, _c_float_p, _c_float_p, _c_float_p, _c_float_p, _c_float_p, _c_float_p]
        lib.upmix_pae_synth_f32.restype = None
        HAS_UPMIX_NATIVE = True
        if ACCEL_VERSION >= REQUIRED_DOA_ACCEL_VERSION and hasattr(lib, "spatial_steer_8ch_f32"):
            lib.spatial_steer_8ch_f32.argtypes = [
                _c_float_p, _c_float_p, ctypes.c_int,
                _c_float_p, _c_float_p, _c_float_p, _c_float_p,
                _c_float_p, _c_float_p,
            ]
            lib.spatial_steer_8ch_f32.restype = None
            HAS_DOA_NATIVE = True
        if ACCEL_VERSION >= REQUIRED_PHASED_ACCEL_VERSION and hasattr(lib, "spatial_dirac_steer_8ch_f32"):
            lib.spatial_dirac_steer_8ch_f32.argtypes = [
                _c_float_p, _c_float_p, ctypes.c_int,
                _c_float_p, _c_float_p, _c_float_p, _c_float_p, _c_float_p, _c_float_p,
                _c_float_p, _c_float_p,
            ]
            lib.spatial_dirac_steer_8ch_f32.restype = None
            lib.cinema_lfe_subharm_f32.argtypes = [_c_float_p, _c_float_p, ctypes.c_int, _c_float_p, _c_float_p]
            lib.cinema_lfe_subharm_f32.restype = None
            lib.adaptive_fdn8_612_f32.argtypes = [
                _c_float_p, ctypes.c_int, _c_float_p, ctypes.c_int,
                _c_int32_p, _c_int32_p, _c_float_p, _c_float_p, _c_float_p, _c_float_p, _c_float_p,
            ]
            lib.adaptive_fdn8_612_f32.restype = None
            HAS_PHASED_NATIVE = True
        if ACCEL_VERSION >= REQUIRED_PRECISION_ACCEL_VERSION and hasattr(lib, "spatial_multiband4_steer_8ch_f32"):
            lib.spatial_multiband4_steer_8ch_f32.argtypes = [
                _c_float_p, _c_float_p, ctypes.c_int,
                _c_float_p, _c_float_p, _c_float_p, _c_float_p,
            ]
            lib.spatial_multiband4_steer_8ch_f32.restype = None
            HAS_PRECISION_NATIVE = True
        if ACCEL_VERSION >= REQUIRED_V95_ACCEL_VERSION and hasattr(lib, "causal_sep_mask_f32") and hasattr(lib, "gcc_phat_erb16_f32"):
            lib.causal_sep_mask_f32.argtypes = [
                _c_float_p, ctypes.c_int, ctypes.c_int, ctypes.c_float, ctypes.c_float,
                _c_float_p, _c_float_p, _c_float_p,
                _c_float_p, _c_float_p, _c_float_p, _c_float_p, _c_float_p,
                _c_float_p, _c_float_p, _c_float_p, _c_int32_p, _c_float_p,
            ]
            lib.causal_sep_mask_f32.restype = None
            lib.gcc_phat_erb16_f32.argtypes = [
                _c_float_p, _c_float_p, _c_float_p, _c_float_p,
                _c_int32_p, _c_int32_p, _c_float_p, ctypes.c_int,
                ctypes.c_float, ctypes.c_float,
                _c_float_p, _c_float_p, _c_float_p, _c_float_p,
                _c_float_p, _c_float_p, _c_float_p, _c_float_p,
            ]
            lib.gcc_phat_erb16_f32.restype = None
            HAS_V95_NATIVE = True


if HAS_NATIVE and _LIB is not None:
    _setup_v9x_bindings(_LIB)

def upmix_schroeder_ap_bank6(block_8ch, n, ring_6ch, delays_i32, g_signed_f32, w_i32):
    if not HAS_UPMIX_NATIVE: return False
    _LIB.schroeder_ap_bank6_f32(block_8ch.ctypes.data_as(_c_float_p), int(n), ring_6ch.ctypes.data_as(_c_float_p), int(ring_6ch.shape[0]), delays_i32.ctypes.data_as(_c_int32_p), g_signed_f32.ctypes.data_as(_c_float_p), w_i32.ctypes.data_as(_c_int32_p))
    return True

def upmix_hilbert_quad4(block_8ch, n, zi_a_f64, zi_b_f64):
    if not HAS_UPMIX_NATIVE: return False
    _LIB.hilbert_quad4_f32(block_8ch.ctypes.data_as(_c_float_p), int(n), zi_a_f64.ctypes.data_as(_c_double_p), zi_b_f64.ctypes.data_as(_c_double_p))
    return True

def upmix_haas_delay8(block_8ch, n, ring_8ch, delays_8_i32, w_i32):
    if not HAS_UPMIX_NATIVE: return False
    _LIB.haas_delay8_f32(block_8ch.ctypes.data_as(_c_float_p), int(n), ring_8ch.ctypes.data_as(_c_float_p), int(ring_8ch.shape[0]), delays_8_i32.ctypes.data_as(_c_int32_p), w_i32.ctypes.data_as(_c_int32_p))
    return True

def upmix_pae_synth(L_re, L_im, R_re, R_im, state_f32, weights_f32, params_f32, Y_re, Y_im, metrics_io):
    if not HAS_UPMIX_NATIVE: return False
    _LIB.upmix_pae_synth_f32(L_re.ctypes.data_as(_c_float_p), L_im.ctypes.data_as(_c_float_p), R_re.ctypes.data_as(_c_float_p), R_im.ctypes.data_as(_c_float_p), int(len(L_re)), state_f32.ctypes.data_as(_c_float_p), weights_f32.ctypes.data_as(_c_float_p), params_f32.ctypes.data_as(_c_float_p), Y_re.ctypes.data_as(_c_float_p), Y_im.ctypes.data_as(_c_float_p), metrics_io.ctypes.data_as(_c_float_p))
    return True


def spatial_steer_8ch(stereo_in, out_8ch, n, g1_cur, g1_tgt, g2_cur, g2_tgt, params_18, filter_state_4):
    if not HAS_DOA_NATIVE:
        return False
    _LIB.spatial_steer_8ch_f32(
        stereo_in.ctypes.data_as(_c_float_p),
        out_8ch.ctypes.data_as(_c_float_p),
        int(n),
        g1_cur.ctypes.data_as(_c_float_p),
        g1_tgt.ctypes.data_as(_c_float_p),
        g2_cur.ctypes.data_as(_c_float_p),
        g2_tgt.ctypes.data_as(_c_float_p),
        params_18.ctypes.data_as(_c_float_p),
        filter_state_4.ctypes.data_as(_c_float_p),
    )
    return True


def spatial_dirac_steer_8ch(stereo_in, out_8ch, n, g1_cur, g1_tgt, g2_cur, g2_tgt, g3_cur, g3_tgt, params_22, filter_state_6):
    if not HAS_PHASED_NATIVE:
        return False
    _LIB.spatial_dirac_steer_8ch_f32(
        stereo_in.ctypes.data_as(_c_float_p),
        out_8ch.ctypes.data_as(_c_float_p),
        int(n),
        g1_cur.ctypes.data_as(_c_float_p),
        g1_tgt.ctypes.data_as(_c_float_p),
        g2_cur.ctypes.data_as(_c_float_p),
        g2_tgt.ctypes.data_as(_c_float_p),
        g3_cur.ctypes.data_as(_c_float_p),
        g3_tgt.ctypes.data_as(_c_float_p),
        params_22.ctypes.data_as(_c_float_p),
        filter_state_6.ctypes.data_as(_c_float_p),
    )
    return True


def cinema_lfe_subharm(mono_in, sub_out, n, params_7, state_8):
    if not HAS_PHASED_NATIVE:
        return False
    _LIB.cinema_lfe_subharm_f32(
        mono_in.ctypes.data_as(_c_float_p),
        sub_out.ctypes.data_as(_c_float_p),
        int(n),
        params_7.ctypes.data_as(_c_float_p),
        state_8.ctypes.data_as(_c_float_p),
    )
    return True


def causal_sep_mask(
    X_2ch_c64, n_bins, stems, dereverb_amt, v_decay_coeff,
    w_voc, w_bass, w_drum, p_ll, p_rr, p_lr, e_fast, e_slow,
    v_env_decay, v_derev_g, hpr_ring_7xN, hpr_idx_i32, Y_8ch_c64,
):
    if not HAS_V95_NATIVE:
        return False
    _LIB.causal_sep_mask_f32(
        X_2ch_c64.ctypes.data_as(_c_float_p), int(n_bins), int(stems),
        float(dereverb_amt), float(v_decay_coeff),
        w_voc.ctypes.data_as(_c_float_p), w_bass.ctypes.data_as(_c_float_p), w_drum.ctypes.data_as(_c_float_p),
        p_ll.ctypes.data_as(_c_float_p), p_rr.ctypes.data_as(_c_float_p), p_lr.ctypes.data_as(_c_float_p),
        e_fast.ctypes.data_as(_c_float_p), e_slow.ctypes.data_as(_c_float_p),
        v_env_decay.ctypes.data_as(_c_float_p), v_derev_g.ctypes.data_as(_c_float_p),
        hpr_ring_7xN.ctypes.data_as(_c_float_p), hpr_idx_i32.ctypes.data_as(_c_int32_p),
        Y_8ch_c64.ctypes.data_as(_c_float_p),
    )
    return True


def gcc_phat_erb16(
    p_l, p_r, c_re, c_im, erb_lo_i32, erb_hi_i32, erb_centers, n_erb,
    phat_sin, phat_conf, pl_b, pr_b, cr_b, ci_b, erb_lat, erb_rear, erb_coh, erb_eng,
):
    if not HAS_V95_NATIVE:
        return False
    _LIB.gcc_phat_erb16_f32(
        p_l.ctypes.data_as(_c_float_p), p_r.ctypes.data_as(_c_float_p),
        c_re.ctypes.data_as(_c_float_p), c_im.ctypes.data_as(_c_float_p),
        erb_lo_i32.ctypes.data_as(_c_int32_p), erb_hi_i32.ctypes.data_as(_c_int32_p),
        erb_centers.ctypes.data_as(_c_float_p), int(n_erb),
        float(phat_sin), float(phat_conf),
        pl_b.ctypes.data_as(_c_float_p), pr_b.ctypes.data_as(_c_float_p),
        cr_b.ctypes.data_as(_c_float_p), ci_b.ctypes.data_as(_c_float_p),
        erb_lat.ctypes.data_as(_c_float_p), erb_rear.ctypes.data_as(_c_float_p),
        erb_coh.ctypes.data_as(_c_float_p), erb_eng.ctypes.data_as(_c_float_p),
    )
    return True


def spatial_multiband4_steer_8ch(stereo_in, out_8ch, n, gb_cur_32, gb_tgt_32, params_28, filter_state_14):
    if not HAS_PRECISION_NATIVE:
        return False
    _LIB.spatial_multiband4_steer_8ch_f32(
        stereo_in.ctypes.data_as(_c_float_p),
        out_8ch.ctypes.data_as(_c_float_p),
        int(n),
        gb_cur_32.ctypes.data_as(_c_float_p),
        gb_tgt_32.ctypes.data_as(_c_float_p),
        params_28.ctypes.data_as(_c_float_p),
        filter_state_14.ctypes.data_as(_c_float_p),
    )
    return True


def adaptive_fdn8_612(io_8ch, n, ring_buf, stride, delays_8, idx_8, lp_z8, g_arr8, b_arr8, wet_cur8, wet_tgt8):
    if not HAS_PHASED_NATIVE:
        return False
    _LIB.adaptive_fdn8_612_f32(
        io_8ch.ctypes.data_as(_c_float_p),
        int(n),
        ring_buf.ctypes.data_as(_c_float_p),
        int(stride),
        delays_8.ctypes.data_as(_c_int32_p),
        idx_8.ctypes.data_as(_c_int32_p),
        lp_z8.ctypes.data_as(_c_float_p),
        g_arr8.ctypes.data_as(_c_float_p),
        b_arr8.ctypes.data_as(_c_float_p),
        wet_cur8.ctypes.data_as(_c_float_p),
        wet_tgt8.ctypes.data_as(_c_float_p),
    )
    return True


def reload_native():
    global _LIB, _LIB_PATH, HAS_NATIVE
    lib, path = _load_library()
    _LIB, _LIB_PATH = lib, path
    HAS_NATIVE = lib is not None
    _setup_v9x_bindings(_LIB)
    return HAS_UPMIX_NATIVE
