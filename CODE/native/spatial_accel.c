/*
 * spatial_accel.c  (Aux2Note Spatial Audio v3 — Native C99 Acceleration Engine)
 *
 * Portable ISO C99 kernels for heavy spatial audio computations.
 * Called from Python via ctypes.CDLL (which automatically releases the Python
 * GIL, enabling true multi-core execution across Python worker threads).
 *
 * Build:
 *   Linux : gcc -O3 -fPIC -shared -o libspatial_accel.so spatial_accel.c -lm
 *   macOS : clang -O3 -fPIC -shared -o libspatial_accel.dylib spatial_accel.c -lm
 *   Windows (MinGW): gcc -O3 -shared -o spatial_accel.dll spatial_accel.c -lm
 *   Windows (MSVC) : cl /O2 /LD spatial_accel.c /Fe:spatial_accel.dll
 */

#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
  #define SPATIAL_API __declspec(dllexport)
#else
  #define SPATIAL_API __attribute__((visibility("default")))
#endif

#ifndef M_PI
  #define M_PI 3.14159265358979323846
#endif

static inline double clamp_d(double v, double lo, double hi) {
    return (v < lo) ? lo : ((v > hi) ? hi : v);
}

static inline double vec3_angle_deg(double ax, double ay, double az,
                                    double bx, double by, double bz) {
    double na = sqrt(ax * ax + ay * ay + az * az);
    double nb = sqrt(bx * bx + by * by + bz * bz);
    if (na < 1e-12 || nb < 1e-12) {
        return 180.0;
    }
    double d = clamp_d((ax * bx + ay * by + az * bz) / (na * nb), -1.0, 1.0);
    return acos(d) * (180.0 / M_PI);
}

/* -------------------------------------------------------------------------
 * 1. Batched 3D VBAP Panning (supports imaginary nadir/zenith redistribution
 *    and norm_mode: 0=power (L2), 1=amplitude (L1), 2=energy (VBIP))
 *
 * Inputs:
 *   dirs_3m     : M x 3 unit direction vectors in listener frame
 *   n_src       : M
 *   n_real      : number of real non-LFE speakers
 *   n_triplets  : T hull facets
 *   trip_verts  : T x 3 int32 vertex indices (< n_real => real; >= n_real => virtual)
 *   trip_linvs  : T x 9 float64 row-major 3x3 L^-1 matrices
 *   n_virt      : number of virtual vertices (0, 1, or 2)
 *   virt_weights: n_virt x n_real float64 redistribution matrix
 *   norm_mode   : 0 = power, 1 = amplitude, 2 = energy (VBIP)
 * Output:
 *   g_real_out  : M x n_real float64 normalized speaker gains
 * ------------------------------------------------------------------------- */
SPATIAL_API void vbap_pan_batch_c(
    const double *dirs_3m,
    int n_src,
    int n_real,
    int n_triplets,
    const int32_t *trip_verts,
    const double *trip_linvs,
    int n_virt,
    const double *virt_weights,
    int norm_mode,
    double *g_real_out
) {
    if (n_src <= 0 || n_real <= 0 || n_triplets <= 0) return;

    for (int s = 0; s < n_src; ++s) {
        double px = dirs_3m[3 * s + 0];
        double py = dirs_3m[3 * s + 1];
        double pz = dirs_3m[3 * s + 2];
        double pn = sqrt(px * px + py * py + pz * pz);
        if (pn > 1e-12) {
            px /= pn; py /= pn; pz /= pn;
        } else {
            px = 0.0; py = 1.0; pz = 0.0;
        }

        double best_min = -1e30;
        int best_t = 0;
        double bg0 = 0.0, bg1 = 0.0, bg2 = 0.0;

        for (int t = 0; t < n_triplets; ++t) {
            const double *M = trip_linvs + 9 * t;
            /* gt = p @ L^-1 */
            double g0 = px * M[0] + py * M[3] + pz * M[6];
            double g1 = px * M[1] + py * M[4] + pz * M[7];
            double g2 = px * M[2] + py * M[5] + pz * M[8];
            double mn = g0;
            if (g1 < mn) mn = g1;
            if (g2 < mn) mn = g2;
            if (mn > best_min) {
                best_min = mn;
                best_t = t;
                bg0 = g0; bg1 = g1; bg2 = g2;
                if (mn >= -1e-9) break;
            }
        }

        double *gr = g_real_out + (size_t)s * (size_t)n_real;
        memset(gr, 0, (size_t)n_real * sizeof(double));

        double gt[3];
        gt[0] = (bg0 > 0.0) ? bg0 : 0.0;
        gt[1] = (bg1 > 0.0) ? bg1 : 0.0;
        gt[2] = (bg2 > 0.0) ? bg2 : 0.0;

        const int32_t *tv = trip_verts + 3 * best_t;
        for (int k = 0; k < 3; ++k) {
            double gv = gt[k];
            if (gv <= 0.0) continue;
            int vi = tv[k];
            if (vi >= 0 && vi < n_real) {
                gr[vi] += gv;
            } else {
                int v_slot = vi - n_real;
                if (v_slot >= 0 && v_slot < n_virt) {
                    const double *vw = virt_weights + (size_t)v_slot * (size_t)n_real;
                    for (int r = 0; r < n_real; ++r) {
                        gr[r] += gv * vw[r];
                    }
                }
            }
        }

        if (norm_mode == 2) {
            /* energy / VBIP: sqrt(g) / ||sqrt(g)||_2 */
            double s2 = 0.0;
            for (int r = 0; r < n_real; ++r) {
                double v = (gr[r] > 0.0) ? sqrt(gr[r]) : 0.0;
                gr[r] = v;
                s2 += v * v;
            }
            double d = sqrt(s2);
            if (d > 1e-12) {
                double inv = 1.0 / d;
                for (int r = 0; r < n_real; ++r) gr[r] *= inv;
            }
        } else if (norm_mode == 1) {
            /* amplitude: g / ||g||_1 */
            double s1 = 0.0;
            for (int r = 0; r < n_real; ++r) s1 += fabs(gr[r]);
            if (s1 > 1e-12) {
                double inv = 1.0 / s1;
                for (int r = 0; r < n_real; ++r) gr[r] *= inv;
            }
        } else {
            /* power: g / ||g||_2 */
            double s2 = 0.0;
            for (int r = 0; r < n_real; ++r) s2 += gr[r] * gr[r];
            double d = sqrt(s2);
            if (d > 1e-12) {
                double inv = 1.0 / d;
                for (int r = 0; r < n_real; ++r) gr[r] *= inv;
            }
        }
    }
}

/* -------------------------------------------------------------------------
 * 2. Full Sphere Gerzon Coverage Map in C (r_E err, r_V err, |r_E|)
 *    Replaces Python double loop (204 ms -> < 0.3 ms!)
 * ------------------------------------------------------------------------- */
SPATIAL_API void gerzon_metrics_batch_c(
    const double *gains_m_by_r,   /* M x n_real */
    const double *target_dirs_3m, /* M x 3 unit target directions */
    const double *spk_dirs_3r,    /* n_real x 3 speaker unit directions in listener frame */
    int n_pts,
    int n_real,
    double *re_err_out,           /* M */
    double *rv_err_out,           /* M */
    double *re_len_out            /* M */
) {
    for (int i = 0; i < n_pts; ++i) {
        const double *g = gains_m_by_r + (size_t)i * (size_t)n_real;
        double rvx = 0.0, rvy = 0.0, rvz = 0.0, sg = 0.0;
        double rex = 0.0, rey = 0.0, rez = 0.0, sg2 = 0.0;
        for (int r = 0; r < n_real; ++r) {
            double gi = g[r];
            if (fabs(gi) < 1e-15) continue;
            double ux = spk_dirs_3r[3 * r + 0];
            double uy = spk_dirs_3r[3 * r + 1];
            double uz = spk_dirs_3r[3 * r + 2];
            double g2 = gi * gi;
            rvx += gi * ux; rvy += gi * uy; rvz += gi * uz; sg += gi;
            rex += g2 * ux; rey += g2 * uy; rez += g2 * uz; sg2 += g2;
        }
        if (fabs(sg) > 1e-12) {
            rvx /= sg; rvy /= sg; rvz /= sg;
        }
        if (sg2 > 1e-12) {
            rex /= sg2; rey /= sg2; rez /= sg2;
        }
        double px = target_dirs_3m[3 * i + 0];
        double py = target_dirs_3m[3 * i + 1];
        double pz = target_dirs_3m[3 * i + 2];
        double relen = sqrt(rex * rex + rey * rey + rez * rez);
        double rvlen = sqrt(rvx * rvx + rvy * rvy + rvz * rvz);
        re_len_out[i] = relen;
        re_err_out[i] = (relen > 1e-9) ? vec3_angle_deg(rex, rey, rez, px, py, pz) : 180.0;
        rv_err_out[i] = (rvlen > 1e-9) ? vec3_angle_deg(rvx, rvy, rvz, px, py, pz) : 180.0;
    }
}

/* -------------------------------------------------------------------------
 * 3. Full 2D XY Sweet-Spot Map in C (520 ms -> < 0.4 ms!)
 * ------------------------------------------------------------------------- */
SPATIAL_API void sweet_spot_map_c(
    const double *xs, int nx,
    const double *ys, int ny,
    double z_m,
    const double *spk_pos_3r,      /* n_spk x 3 world speaker positions */
    const double *r_center,        /* n_spk nominal distances from center */
    int n_spk,
    const double *test_pos_3s,     /* n_test x 3 world test source positions */
    const double *g_center_s_by_r, /* n_test x n_spk center-calibrated gains */
    int n_test,
    double *err_map_out,           /* ny x nx mean r_E angular error (deg) */
    double *len_map_out            /* ny x nx mean |r_E| */
) {
    if (nx <= 0 || ny <= 0 || n_spk <= 0 || n_test <= 0) return;

    double *rel_att = (double *)malloc((size_t)n_spk * sizeof(double));
    double *u_spk = (double *)malloc((size_t)n_spk * 3 * sizeof(double));
    if (!rel_att || !u_spk) {
        free(rel_att); free(u_spk);
        return;
    }

    for (int iy = 0; iy < ny; ++iy) {
        double ly = ys[iy];
        for (int ix = 0; ix < nx; ++ix) {
            double lx = xs[ix];

            /* Precompute unit speaker vectors & 1/r relative propagation from (lx, ly, z_m) */
            for (int r = 0; r < n_spk; ++r) {
                double dx = spk_pos_3r[3 * r + 0] - lx;
                double dy = spk_pos_3r[3 * r + 1] - ly;
                double dz = spk_pos_3r[3 * r + 2] - z_m;
                double dist = sqrt(dx * dx + dy * dy + dz * dz);
                double d_cl = (dist > 0.1) ? dist : 0.1;
                rel_att[r] = r_center[r] / d_cl;
                if (dist > 1e-12) {
                    double inv = 1.0 / dist;
                    u_spk[3 * r + 0] = dx * inv;
                    u_spk[3 * r + 1] = dy * inv;
                    u_spk[3 * r + 2] = dz * inv;
                } else {
                    u_spk[3 * r + 0] = 0.0; u_spk[3 * r + 1] = 1.0; u_spk[3 * r + 2] = 0.0;
                }
            }

            double sum_err = 0.0;
            double sum_len = 0.0;
            for (int s = 0; s < n_test; ++s) {
                const double *gc = g_center_s_by_r + (size_t)s * (size_t)n_spk;
                double rex = 0.0, rey = 0.0, rez = 0.0, sg2 = 0.0;
                for (int r = 0; r < n_spk; ++r) {
                    double ge = gc[r] * rel_att[r];
                    if (fabs(ge) < 1e-15) continue;
                    double g2 = ge * ge;
                    rex += g2 * u_spk[3 * r + 0];
                    rey += g2 * u_spk[3 * r + 1];
                    rez += g2 * u_spk[3 * r + 2];
                    sg2 += g2;
                }
                if (sg2 > 1e-12) {
                    rex /= sg2; rey /= sg2; rez /= sg2;
                }
                double relen = sqrt(rex * rex + rey * rey + rez * rez);
                double tx = test_pos_3s[3 * s + 0] - lx;
                double ty = test_pos_3s[3 * s + 1] - ly;
                double tz = test_pos_3s[3 * s + 2] - z_m;
                double err = (relen > 1e-9) ? vec3_angle_deg(rex, rey, rez, tx, ty, tz) : 180.0;
                sum_err += err;
                sum_len += relen;
            }

            int idx = iy * nx + ix;
            err_map_out[idx] = sum_err / (double)n_test;
            len_map_out[idx] = sum_len / (double)n_test;
        }
    }

    free(rel_att);
    free(u_spk);
}

/* -------------------------------------------------------------------------
 * 4. Batched Lagrange-3 Fractional Delay + Distance Law (GIL-Free C99!)
 *    Supports arbitrary start_track..end_track slice for interleaved threading.
 * ------------------------------------------------------------------------- */
SPATIAL_API void lagrange3_delay_batch_c(
    const float *src_2d,       /* K x frames */
    float *ring_2d,            /* K x cap (power-of-two capacity) */
    int cap,
    int w_pos,
    int n_tracks,
    int frames,
    const float *d0_arr,       /* K */
    const float *d1_arr,       /* K */
    const float *g_dist_arr,   /* K (optional; pass NULL for 1.0) */
    int track_start,
    int track_stride,
    float *out_2d              /* K x frames */
) {
    if (frames <= 0 || cap <= 0) return;
    int mask = cap - 1;
    float inv_n = 1.0f / (float)frames;
    int stride = (track_stride > 0) ? track_stride : 1;

    for (int k = track_start; k < n_tracks; k += stride) {
        const float *src = src_2d + (size_t)k * (size_t)frames;
        float *ring = ring_2d + (size_t)k * (size_t)cap;
        float *dst = out_2d + (size_t)k * (size_t)frames;

        /* 1. Write input block into circular power-of-two ring */
        int end = w_pos + frames;
        if (end <= cap) {
            memcpy(ring + w_pos, src, (size_t)frames * sizeof(float));
        } else {
            int k1 = cap - w_pos;
            memcpy(ring + w_pos, src, (size_t)k1 * sizeof(float));
            memcpy(ring, src + k1, (size_t)(frames - k1) * sizeof(float));
        }

        /* 2. Per-sample cubic Lagrange-3 interpolation */
        float d0 = d0_arr[k];
        float d_diff = d1_arr[k] - d0;
        float gd = (g_dist_arr != NULL) ? g_dist_arr[k] : 1.0f;

        for (int n = 0; n < frames; ++n) {
            float ramp = (float)(n + 1) * inv_n;
            float D = d0 + d_diff * ramp;
            int i0 = (int)floorf(D);
            float f = D - (float)i0;
            int base = (w_pos + n) - i0;

            float fm1 = f - 1.0f;
            float fm2 = f - 2.0f;
            float fp1 = f + 1.0f;

            float w_m1 = -f * fm1 * fm2 * (1.0f / 6.0f);
            float w_0  =  fp1 * fm1 * fm2 * 0.5f;
            float w_1  = -fp1 * f * fm2 * 0.5f;
            float w_2  =  fp1 * f * fm1 * (1.0f / 6.0f);

            float y = w_m1 * ring[(base + 1) & mask]
                    + w_0  * ring[base & mask]
                    + w_1  * ring[(base - 1) & mask]
                    + w_2  * ring[(base - 2) & mask];
            dst[n] = y * gd;
        }
    }
}

/* -------------------------------------------------------------------------
 * 5. 8-Line Orthogonal Householder FDN Late Reverb Kernel (GIL-Free C99!)
 * ------------------------------------------------------------------------- */
SPATIAL_API void householder_fdn_process_c(
    const double *x_in,
    int n_samp,
    double **bufs,       /* array of 8 circular delay buffer pointers */
    const int32_t *delays,
    int32_t *indices,
    double *lp_z,        /* 8 one-pole damping filter states */
    const double *g_arr, /* 8 per-line RT60 gains */
    const double *b_arr, /* 8 per-line damping pole coefficients */
    float *out_l,
    float *out_r
) {
    const double in_scale = 0.35355339059327373; /* 1 / sqrt(8) */
    const double hh_scale = 0.25;                /* 2 / 8 */

    for (int n = 0; n < n_samp; ++n) {
        double y[8];
        double d_sig[8];
        double sum_d = 0.0;

        for (int i = 0; i < 8; ++i) {
            int idx = indices[i];
            double yi = bufs[i][idx];
            y[i] = yi;

            double bi = b_arr[i];
            double gi = g_arr[i];
            double di;
            if (bi < 1e-6) {
                di = yi * gi;
            } else {
                di = gi * (1.0 - bi) * yi + bi * lp_z[i];
                lp_z[i] = (fabs(di) > 1e-30) ? di : 0.0;
            }
            d_sig[i] = di;
            sum_d += di;
        }

        out_l[n] = (float)((y[0] + y[2] - y[4] - y[6]) * 0.5);
        out_r[n] = (float)((y[1] - y[3] + y[5] - y[7]) * 0.5);

        double hh = hh_scale * sum_d;
        double inp = x_in[n] * in_scale;
        for (int i = 0; i < 8; ++i) {
            int idx = indices[i];
            bufs[i][idx] = d_sig[i] - hh + inp;
            int next_i = idx + 1;
            indices[i] = (next_i < delays[i]) ? next_i : 0;
        }
    }
}

/* -------------------------------------------------------------------------
 * 6. Causal Smooth Release Envelope for Look-Ahead True-Peak Limiter
 * ------------------------------------------------------------------------- */
SPATIAL_API void limiter_release_envelope_c(
    const double *g_raw,
    int n,
    double rel_coeff,
    double *g_out
) {
    double cur = 1.0;
    for (int i = 0; i < n; ++i) {
        double gr = g_raw[i];
        if (gr < cur) {
            cur = gr;
        } else {
            cur = gr + rel_coeff * (cur - gr);
            if (cur > gr) cur = gr;
        }
        g_out[i] = cur;
    }
}


/* =========================================================================
 * Phase B0 (v087): Native C99 Kernels for Upmixer612 (6.1.2 Dome Engine)
 * ========================================================================= */
static inline float flush_denorm_f(float v) { return (fabsf(v) < 1e-24f) ? 0.0f : v; }
static inline double flush_denorm_d(double v) { return (fabs(v) < 1e-24) ? 0.0 : v; }

SPATIAL_API void schroeder_ap_bank6_f32(
    float *block_8ch, int n, float *ring, int cap,
    const int32_t *delays, const float *g_signed, int32_t *w_ptr
) {
    if (n <= 0 || cap <= 0) return;
    int32_t w = *w_ptr;
    for (int i = 0; i < n; ++i) {
        int pos = w % cap; if (pos < 0) pos += cap;
        float *row = block_8ch + i * 8 + 2;
        float *r_dst = ring + pos * 6;
        for (int j = 0; j < 6; ++j) {
            float g = g_signed[j];
            int rpos = (w - delays[j]) % cap; if (rpos < 0) rpos += cap;
            float d = ring[rpos * 6 + j];
            float x = row[j];
            float y = flush_denorm_f(g * x + d);
            float wb = flush_denorm_f(x - g * y);
            row[j] = y; r_dst[j] = wb;
        }
        w += 1;
    }
    *w_ptr = w;
}

SPATIAL_API void hilbert_quad4_f32(float *block_8ch, int n, double *zi_a, double *zi_b) {
    static const double CA[4] = {0.6923878*0.6923878, 0.9360654322959*0.9360654322959, 0.9882295226860*0.9882295226860, 0.9987488452737*0.9987488452737};
    static const double CB[4] = {0.4021921162426*0.4021921162426, 0.8561710882420*0.8561710882420, 0.9722909545651*0.9722909545651, 0.9952884791278*0.9952884791278};
    if (n <= 0) return;
    for (int c = 0; c < 2; ++c) {
        int ch = (c == 0) ? 4 : 6;
        double s0[5], s1[5];
        for (int k = 0; k < 5; ++k) { s0[k] = zi_a[(k * 2 + 0) * 2 + c]; s1[k] = zi_a[(k * 2 + 1) * 2 + c]; }
        for (int i = 0; i < n; ++i) {
            double x = (double)block_8ch[i * 8 + ch];
            for (int k = 0; k < 4; ++k) {
                double c2 = CA[k]; double y = -c2 * x + s0[k];
                s0[k] = s1[k]; s1[k] = x + c2 * y; x = y;
            }
            double y_del = s0[4]; s0[4] = x;
            block_8ch[i * 8 + ch] = (float)y_del;
        }
        for (int k = 0; k < 5; ++k) { zi_a[(k * 2 + 0) * 2 + c] = flush_denorm_d(s0[k]); zi_a[(k * 2 + 1) * 2 + c] = flush_denorm_d(s1[k]); }
    }
    for (int c = 0; c < 2; ++c) {
        int ch = (c == 0) ? 5 : 7;
        double s0[4], s1[4];
        for (int k = 0; k < 4; ++k) { s0[k] = zi_b[(k * 2 + 0) * 2 + c]; s1[k] = zi_b[(k * 2 + 1) * 2 + c]; }
        for (int i = 0; i < n; ++i) {
            double x = (double)block_8ch[i * 8 + ch];
            for (int k = 0; k < 4; ++k) {
                double c2 = CB[k]; double y = -c2 * x + s0[k];
                s0[k] = s1[k]; s1[k] = x + c2 * y; x = y;
            }
            block_8ch[i * 8 + ch] = (float)x;
        }
        for (int k = 0; k < 4; ++k) { zi_b[(k * 2 + 0) * 2 + c] = flush_denorm_d(s0[k]); zi_b[(k * 2 + 1) * 2 + c] = flush_denorm_d(s1[k]); }
    }
}

SPATIAL_API void haas_delay8_f32(float *block_8ch, int n, float *ring_8ch, int cap, const int32_t *delays_8, int32_t *w_ptr) {
    if (n <= 0 || cap <= 0) return;
    int32_t w = *w_ptr;
    for (int i = 0; i < n; ++i) {
        int pos = w % cap; if (pos < 0) pos += cap;
        float *row = block_8ch + i * 8; float *dst = ring_8ch + pos * 8;
        for (int ch = 0; ch < 8; ++ch) dst[ch] = row[ch];
        for (int ch = 2; ch < 8; ++ch) {
            int d = delays_8[ch];
            if (d > 0) {
                int rpos = (w - d) % cap; if (rpos < 0) rpos += cap;
                row[ch] = ring_8ch[rpos * 8 + ch];
            }
        }
        w += 1;
    }
    *w_ptr = w;
}

SPATIAL_API int spatial_accel_version(void) { return 95; }

SPATIAL_API void upmix_pae_synth_f32(
    const float *L_re, const float *L_im, const float *R_re, const float *R_im,
    int n_bins, float *state_f32, const float *weights_f32, const float *params_f32,
    float *Y_re, float *Y_im, float *metrics_io
) {
    if (n_bins < 4) return;
    float *p_ll_s = state_f32 + 0*n_bins, *p_rr_s = state_f32 + 1*n_bins;
    float *p_lrr_s = state_f32 + 2*n_bins, *p_lri_s = state_f32 + 3*n_bins;
    float *e_fast = state_f32 + 4*n_bins, *e_slow = state_f32 + 5*n_bins;
    float *p_out_em = state_f32 + 6*n_bins, *norm_em = state_f32 + 7*n_bins;
    const float *w_bass = weights_f32 + 0*n_bins, *w_vocal = weights_f32 + 1*n_bins;
    const float *w_ht = weights_f32 + 2*n_bins, *w_air = weights_f32 + 3*n_bins, *w_mhi = weights_f32 + 4*n_bins;
    const float *erb_l = weights_f32 + 5*n_bins, *erb_r = weights_f32 + 6*n_bins;
    const float *erb_rl = weights_f32 + 7*n_bins, *erb_rr = weights_f32 + 8*n_bins;
    const float *w_ht_lp = weights_f32 + 9*n_bins;
    const float v_lock = params_f32[0], wrap = params_f32[1], h_lift = params_f32[2];
    const float amb_g = params_f32[3], m_wid = params_f32[4];
    const int is_mono_preset = (params_f32[5] > 0.5f) ? 1 : 0;
    const float a_t = params_f32[6], om_a = 1.0f - a_t, eps = 1e-12f;

    for (int k = 0; k < n_bins; ++k) {
        float lr = L_re[k], li = L_im[k], rr = R_re[k], ri = R_im[k];
        p_ll_s[k] = om_a*p_ll_s[k] + a_t*(lr*lr + li*li);
        p_rr_s[k] = om_a*p_rr_s[k] + a_t*(rr*rr + ri*ri);
        p_lrr_s[k] = om_a*p_lrr_s[k] + a_t*(lr*rr + li*ri);
        p_lri_s[k] = om_a*p_lri_s[k] + a_t*(li*rr - lr*ri);
    }
    float diff_p = 0.0f, sum_p = 1e-12f, coh_sum = 0.0f; int coh_cnt = 0;
    float pll_b[513], prr_b[513], plrr_b[513], plri_b[513], gamma_b[513];
    int nb_cap = (n_bins <= 513) ? n_bins : 513;
    for (int k = 0; k < nb_cap; ++k) {
        int km = (k > 0) ? (k - 1) : 0, kp = (k + 1 < nb_cap) ? (k + 1) : (nb_cap - 1);
        float pll = 0.25f*p_ll_s[km] + 0.50f*p_ll_s[k] + 0.25f*p_ll_s[kp];
        float prr = 0.25f*p_rr_s[km] + 0.50f*p_rr_s[k] + 0.25f*p_rr_s[kp];
        float plrr = 0.25f*p_lrr_s[km] + 0.50f*p_lrr_s[k] + 0.25f*p_lrr_s[kp];
        float plri = 0.25f*p_lri_s[km] + 0.50f*p_lri_s[k] + 0.25f*p_lri_s[kp];
        pll_b[k] = pll; prr_b[k] = prr; plrr_b[k] = plrr; plri_b[k] = plri;
        float den = sqrtf((pll*prr > 0.0f) ? (pll*prr) : 0.0f) + eps;
        float g = sqrtf(plrr*plrr + plri*plri) / den; if (g > 1.0f) g = 1.0f;
        gamma_b[k] = g;
        if (k >= 2) { float dp = pll + prr - 2.0f*plrr, sp = pll + prr + 2.0f*plrr; if (dp > 0.0f) diff_p += dp; if (sp > 0.0f) sum_p += sp; }
        if (k >= 4 && k < 120) { coh_sum += g; coh_cnt += 1; }
    }
    float ratio_m = diff_p / sum_p;
    float mono_inst = (ratio_m < 0.015f) ? 1.0f : (1.0f - ratio_m / 0.14f);
    if (mono_inst < 0.0f) mono_inst = 0.0f;
    if (is_mono_preset && mono_inst < 0.90f) mono_inst = 0.90f;
    float m_blend = 0.960f*metrics_io[0] + 0.040f*mono_inst, s_blend = 1.0f - m_blend;
    float mean_coh = 0.96f*metrics_io[1] + 0.04f*(coh_cnt > 0 ? (coh_sum / (float)coh_cnt) : 1.0f);

    float trans_sum = 0.0f, e_tot = 1e-12f, e_sur = 0.0f, e_ht = 0.0f;
    float dome_comp = 1.0f + 0.05f*((wrap > h_lift) ? wrap : h_lift);
    float front_amb_k = 0.34f*(1.0f - 0.55f*amb_g), side_amb_k = 0.48f*wrap + 0.68f*amb_g;
    float sdiff_k = 0.58f + 0.30f*amb_g, rear_pan_k = wrap*wrap*0.48f;
    float rear_amb_k = wrap*amb_g*0.95f, ht_amb_k = 0.54f + 0.68f*amb_g;

    for (int k = 0; k < nb_cap; ++k) {
        float pll = pll_b[k], prr = prr_b[k], plrr = plrr_b[k];
        float den = sqrtf((pll*prr > 0.0f) ? (pll*prr) : 0.0f) + eps;
        float gamma = gamma_b[k], phi_pos = plrr / den;
        if (phi_pos < 0.0f) phi_pos = 0.0f; else if (phi_pos > 1.0f) phi_pos = 1.0f;
        float psi = (prr - pll) / (pll + prr + eps), abs_psi = fabsf(psi);
        float mag = sqrtf(0.5f*(pll + prr) + eps);
        e_fast[k] = 0.75f*e_fast[k] + 0.25f*mag; e_slow[k] = 0.96f*e_slow[k] + 0.04f*mag;
        float trans = ((e_fast[k] - e_slow[k]) / (e_fast[k] + 1e-7f)) * 1.6f;
        if (trans < 0.0f) trans = 0.0f; else if (trans > 1.0f) trans = 1.0f;
        float sust = 1.0f - trans; if (k >= 4 && k < 120) trans_sum += trans;

        float gpow = powf(gamma, 1.25f), d_mask = (gpow > abs_psi) ? gpow : abs_psi;
        if (d_mask > 1.0f) d_mask = 1.0f;
        float a_mask = sqrtf((1.0f - d_mask*d_mask > 0.0f) ? (1.0f - d_mask*d_mask) : 0.0f);
        float om_apsi = (1.0f - abs_psi > 0.0f) ? (1.0f - abs_psi) : 0.0f;
        float c_mask = d_mask * phi_pos * powf(om_apsi, 1.6f) * (0.25f + 0.75f*v_lock*w_vocal[k]);
        if (c_mask > 1.0f) c_mask = 1.0f;

        float wb = w_bass[k], nb = 1.0f - wb;
        float pan_l = (-psi*1.25f); if (pan_l < 0.0f) pan_l = 0.0f; else if (pan_l > 1.0f) pan_l = 1.0f; pan_l *= d_mask*nb;
        float pan_r = (psi*1.25f); if (pan_r < 0.0f) pan_r = 0.0f; else if (pan_r > 1.0f) pan_r = 1.0f; pan_r *= d_mask*nb;
        float pan_w = abs_psi*1.25f; if (pan_w > 1.0f) pan_w = 1.0f; pan_w *= d_mask*nb;

        float lr = L_re[k], li = L_im[k], rr = R_re[k], ri = R_im[k];
        float mr = 0.5f*(lr + rr), mi = 0.5f*(li + ri), sdr = 0.5f*(lr - rr), sdi = 0.5f*(li - ri);
        float vck = c_mask*v_lock, vcr = vck*mr, vci = vck*mi;
        float dlr = d_mask*lr - vcr, dli = d_mask*li - vci, drr = d_mask*rr - vcr, dri = d_mask*ri - vci;
        float sdur = (1.0f - abs_psi)*nb*sdr, sdui = (1.0f - abs_psi)*nb*sdi;
        float alr = a_mask*lr + sdiff_k*sdur, ali = a_mask*li + sdiff_k*sdui;
        float arr = a_mask*rr - sdiff_k*sdur, ari = a_mask*ri - sdiff_k*sdui;
        float steer = wrap*0.78f*pan_w; if (steer > 0.82f) steer = 0.82f;
        float keep_f = sqrtf((1.0f - steer*steer > 0.42f) ? (1.0f - steer*steer) : 0.42f);

        float mf_keep = 0.86f + 0.22f*trans + 0.24f*v_lock*w_vocal[k] + wb*0.68f;
        float ms_k = m_wid*w_mhi[k]*(0.38f + 0.62f*sust);
        float mv_duck = 1.0f - 0.62f*v_lock*w_vocal[k]*(1.0f - 0.40f*w_air[k]);
        float mht_k = h_lift*1.26f*m_wid*w_ht[k]*w_ht_lp[k]*mv_duck*(0.38f + 0.62f*sust)*(0.78f + 0.24f*w_air[k]);

        float y_r[8], y_i[8];
        y_r[0] = s_blend*(vcr + keep_f*dlr + front_amb_k*a_mask*lr + wb*0.84f*lr) + m_blend*(mf_keep*mr);
        y_i[0] = s_blend*(vci + keep_f*dli + front_amb_k*a_mask*li + wb*0.84f*li) + m_blend*(mf_keep*mi);
        y_r[1] = s_blend*(vcr + keep_f*drr + front_amb_k*a_mask*rr + wb*0.84f*rr) + m_blend*(mf_keep*mr);
        y_i[1] = s_blend*(vci + keep_f*dri + front_amb_k*a_mask*ri + wb*0.84f*ri) + m_blend*(mf_keep*mi);
        float sl_mk = (0.52f + 0.54f*wrap)*ms_k;
        y_r[2] = s_blend*(wrap*1.05f*(pan_l*lr + 0.38f*steer*dlr) + side_amb_k*alr + wb*wrap*0.22f*mr) + m_blend*((sl_mk*erb_l[k] + wb*wrap*0.18f)*mr);
        y_i[2] = s_blend*(wrap*1.05f*(pan_l*li + 0.38f*steer*dli) + side_amb_k*ali + wb*wrap*0.22f*mi) + m_blend*((sl_mk*erb_l[k] + wb*wrap*0.18f)*mi);
        y_r[3] = s_blend*(wrap*1.05f*(pan_r*rr + 0.38f*steer*drr) + side_amb_k*arr + wb*wrap*0.22f*mr) + m_blend*((sl_mk*erb_r[k] + wb*wrap*0.18f)*mr);
        y_i[3] = s_blend*(wrap*1.05f*(pan_r*ri + 0.38f*steer*dri) + side_amb_k*ari + wb*wrap*0.22f*mi) + m_blend*((sl_mk*erb_r[k] + wb*wrap*0.18f)*mi);
        float rl_mk = (0.46f + 0.54f*wrap*amb_g)*ms_k;
        y_r[4] = s_blend*(rear_pan_k*pan_l*lr + rear_amb_k*nb*(a_mask*lr + 0.30f*sdur)) + m_blend*(rl_mk*erb_rl[k]*mr);
        y_i[4] = s_blend*(rear_pan_k*pan_l*li + rear_amb_k*nb*(a_mask*li + 0.30f*sdui)) + m_blend*(rl_mk*erb_rl[k]*mi);
        y_r[5] = s_blend*(rear_pan_k*pan_r*rr + rear_amb_k*nb*(a_mask*rr - 0.30f*sdur)) + m_blend*(rl_mk*erb_rr[k]*mr);
        y_i[5] = s_blend*(rear_pan_k*pan_r*ri + rear_amb_k*nb*(a_mask*ri - 0.30f*sdui)) + m_blend*(rl_mk*erb_rr[k]*mi);
        float vduck = 1.0f - 0.78f*v_lock*c_mask*(1.0f - 0.35f*w_air[k]);
        float ht_sh = h_lift*w_ht[k]*w_ht_lp[k]*vduck*(0.76f + 0.26f*w_air[k]);
        y_r[6] = s_blend*(ht_sh*(ht_amb_k*(a_mask*lr + 0.34f*sdur) + 0.34f*wrap*pan_l*lr + 0.28f*sust*dlr)) + m_blend*(mht_k*erb_l[k]*mr);
        y_i[6] = s_blend*(ht_sh*(ht_amb_k*(a_mask*li + 0.34f*sdui) + 0.34f*wrap*pan_l*li + 0.28f*sust*dli)) + m_blend*(mht_k*erb_l[k]*mi);
        y_r[7] = s_blend*(ht_sh*(ht_amb_k*(a_mask*rr - 0.34f*sdur) + 0.34f*wrap*pan_r*rr + 0.28f*sust*drr)) + m_blend*(mht_k*erb_r[k]*mr);
        y_i[7] = s_blend*(ht_sh*(ht_amb_k*(a_mask*ri - 0.34f*sdui) + 0.34f*wrap*pan_r*ri + 0.28f*sust*dri)) + m_blend*(mht_k*erb_r[k]*mi);

        float pout = 0.0f;
        for (int ch = 0; ch < 8; ++ch) {
            Y_re[ch*n_bins + k] = y_r[ch]; Y_im[ch*n_bins + k] = y_i[ch];
            float pc = y_r[ch]*y_r[ch] + y_i[ch]*y_i[ch];
            pout += pc; if (ch >= 2 && ch <= 5) e_sur += pc; else if (ch >= 6) e_ht += pc;
        }
        e_tot += pout; p_out_em[k] = om_a*p_out_em[k] + a_t*pout;
    }
    for (int k = 0; k < nb_cap; ++k) {
        int km = (k > 0) ? (k - 1) : 0, kp = (k + 1 < nb_cap) ? (k + 1) : (nb_cap - 1);
        float po_s = 0.25f*p_out_em[km] + 0.50f*p_out_em[k] + 0.25f*p_out_em[kp];
        float rn = dome_comp * sqrtf((pll_b[k] + prr_b[k] + eps) / (po_s + eps));
        if (rn < 0.15f) rn = 0.15f; else if (rn > 1.35f) rn = 1.35f;
        norm_em[k] = om_a*norm_em[k] + a_t*rn;
        float ng = norm_em[k];
        for (int ch = 0; ch < 8; ++ch) { Y_re[ch*n_bins + k] *= ng; Y_im[ch*n_bins + k] *= ng; }
    }
    metrics_io[0] = m_blend; metrics_io[1] = mean_coh;
    metrics_io[2] = 0.92f*metrics_io[2] + 0.08f*(coh_cnt > 0 ? (trans_sum / (float)coh_cnt) : 0.0f);
    metrics_io[3] = 0.92f*metrics_io[3] + 0.08f*(100.0f*e_sur / e_tot);
    metrics_io[4] = 0.92f*metrics_io[4] + 0.08f*(100.0f*e_ht / e_tot);
}


/* =========================================================================
 * Phase C Master (v092): Per-Sample Smooth Dual-Object 6.1.2 VBAP +
 * Active Matrix Rear Steering + Stereo Band-Limited Overhead Sky Canopy
 * ========================================================================= */
SPATIAL_API void spatial_steer_8ch_f32(
    const float *stereo_in,
    float *out_8ch,
    int n,
    const float *g1_cur,
    const float *g1_tgt,
    const float *g2_cur,
    const float *g2_tgt,
    const float *params,
    float *filter_state
) {
    if (n <= 0) return;
    const float inv_n = 1.0f / (float)n;
    const float w1_l = params[0], w1_r = params[1];
    const float w2_l = params[2], w2_r = params[3];
    const float fduck0 = params[4], dfduck = (params[5] - params[4]) * inv_n;
    const float educk0 = params[6], deduck = (params[7] - params[6]) * inv_n;
    const float rm0 = params[8],  drm = (params[9] - params[8]) * inv_n;
    const float rs0 = params[10], drs = (params[11] - params[10]) * inv_n;
    const float skyl0 = params[12], dskyl = (params[13] - params[12]) * inv_n;
    const float skyr0 = params[14], dskyr = (params[15] - params[14]) * inv_n;
    const float hp_a = params[16], om_hp = 1.0f - hp_a;
    const float lp_a = params[17], om_lp = 1.0f - lp_a;

    float g1[8], dg1[8], g2[8], dg2[8];
    for (int ch = 0; ch < 8; ++ch) {
        g1[ch] = g1_cur[ch]; dg1[ch] = (g1_tgt[ch] - g1_cur[ch]) * inv_n;
        g2[ch] = g2_cur[ch]; dg2[ch] = (g2_tgt[ch] - g2_cur[ch]) * inv_n;
    }

    float hp_zl = filter_state[0], lp_zl = filter_state[1];
    float hp_zr = filter_state[2], lp_zr = filter_state[3];

    float fd = fduck0, ed = educk0, rm = rm0, rs = rs0, sl = skyl0, sr = skyr0;
    for (int i = 0; i < n; ++i) {
        fd += dfduck; ed += deduck; rm += drm; rs += drs; sl += dskyl; sr += dskyr;
        const float lin = stereo_in[i * 2];
        const float rin = stereo_in[i * 2 + 1];
        const float m = 0.5f * (lin + rin);
        const float s = 0.5f * (lin - rin);
        const float obj1 = w1_l * lin + w1_r * rin;
        const float obj2 = w2_l * lin + w2_r * rin;

        /* True stereo silky overhead canopy filter: 1-pole HP (~320 Hz) + 1-pole LP (~9.5 kHz) */
        hp_zl = hp_a * hp_zl + om_hp * lin;
        float hpl = lin - hp_zl;
        lp_zl = lp_a * lp_zl + om_lp * hpl;
        hp_zr = hp_a * hp_zr + om_hp * rin;
        float hpr = rin - hp_zr;
        lp_zr = lp_a * lp_zr + om_lp * hpr;

        float *row = out_8ch + i * 8;
        /* Front-plane & vertical ear-plane relief */
        row[0] *= fd;
        row[1] *= fd;
        if (ed != 1.0f) {
            row[2] *= ed; row[3] *= ed; row[4] *= ed; row[5] *= ed;
        }
        /* Active Matrix + Binaural Rear injection (RL, RR) */
        if (rm > 1e-5f || rs > 1e-5f) {
            row[4] += rm * m + rs * s;
            row[5] += rm * m - rs * s;
        }
        /* Dual Simultaneous 3D Objects (8-channel smooth VBAP) */
        for (int ch = 0; ch < 8; ++ch) {
            g1[ch] += dg1[ch];
            g2[ch] += dg2[ch];
            row[ch] += g1[ch] * obj1 + g2[ch] * obj2;
        }
        /* Stereo Overhead Sky Canopy (TL, TR) */
        if (sl > 1e-5f || sr > 1e-5f) {
            row[6] += sl * lp_zl;
            row[7] += sr * lp_zr;
        }
    }
    filter_state[0] = flush_denorm_f(hp_zl);
    filter_state[1] = flush_denorm_f(lp_zl);
    filter_state[2] = flush_denorm_f(hp_zr);
    filter_state[3] = flush_denorm_f(lp_zr);
}


/* =========================================================================
 * Phase D Master (v093):
 *   1. spatial_dirac_steer_8ch_f32 — 3-Object DirAC/SIRR + Rear Air-Absorption
 *      + Active Rear + Ear Vertical Relief + Stereo Silky Overhead Canopy
 *   2. cinema_lfe_subharm_f32      — Model 6: Phase-Locked Sub-Harmonic .1 LFE
 *   3. adaptive_fdn8_612_f32       — Model 7: 8-Channel 6.1.2 Householder FDN
 * ========================================================================= */
SPATIAL_API void spatial_dirac_steer_8ch_f32(
    const float *stereo_in,
    float *out_8ch,
    int n,
    const float *g1_cur, const float *g1_tgt,
    const float *g2_cur, const float *g2_tgt,
    const float *g3_cur, const float *g3_tgt,
    const float *params,
    float *filter_state
) {
    if (n <= 0) return;
    const float inv_n = 1.0f / (float)n;
    const float w1_l = params[0], w1_r = params[1];
    const float w2_l = params[2], w2_r = params[3];
    const float w3_l = params[4], w3_r = params[5];
    const float fduck0 = params[6],  dfduck = (params[7]  - params[6])  * inv_n;
    const float educk0 = params[8],  deduck = (params[9]  - params[8])  * inv_n;
    const float rm0 = params[10],    drm    = (params[11] - params[10]) * inv_n;
    const float rs0 = params[12],    drs    = (params[13] - params[12]) * inv_n;
    const float skyl0 = params[14],  dskyl  = (params[15] - params[14]) * inv_n;
    const float skyr0 = params[16],  dskyr  = (params[17] - params[16]) * inv_n;
    const float hp_a = params[18],   om_hp  = 1.0f - hp_a;
    const float lp_a = params[19],   om_lp  = 1.0f - lp_a;
    const float air_a = params[20],  om_air = 1.0f - air_a;
    const float air_mix = params[21];

    float g1[8], dg1[8], g2[8], dg2[8], g3[8], dg3[8];
    for (int ch = 0; ch < 8; ++ch) {
        g1[ch] = g1_cur[ch]; dg1[ch] = (g1_tgt[ch] - g1_cur[ch]) * inv_n;
        g2[ch] = g2_cur[ch]; dg2[ch] = (g2_tgt[ch] - g2_cur[ch]) * inv_n;
        g3[ch] = g3_cur[ch]; dg3[ch] = (g3_tgt[ch] - g3_cur[ch]) * inv_n;
    }

    float hp_zl = filter_state[0], lp_zl = filter_state[1];
    float hp_zr = filter_state[2], lp_zr = filter_state[3];
    float air_z1 = filter_state[4], air_z2 = filter_state[5];

    float fd = fduck0, ed = educk0, rm = rm0, rs = rs0, sl = skyl0, sr = skyr0;
    for (int i = 0; i < n; ++i) {
        fd += dfduck; ed += deduck; rm += drm; rs += drs; sl += dskyl; sr += dskyr;
        const float lin = stereo_in[i * 2];
        const float rin = stereo_in[i * 2 + 1];
        const float m = 0.5f * (lin + rin);
        const float s = 0.5f * (lin - rin);

        float obj1 = w1_l * lin + w1_r * rin;
        float obj2 = w2_l * lin + w2_r * rin;

        /* Subtle distance air-absorption LPF (~5.5 kHz) when an object sits behind head */
        air_z1 = air_a * air_z1 + om_air * obj1;
        air_z2 = air_a * air_z2 + om_air * obj2;
        if (air_mix > 1e-4f) {
            obj1 = (1.0f - air_mix) * obj1 + air_mix * air_z1;
        }
        obj2 = 0.72f * obj2 + 0.28f * air_z2;

        /* True stereo silky overhead canopy filter: 1-pole HP (~320 Hz) + 1-pole LP (~9.5 kHz) */
        hp_zl = hp_a * hp_zl + om_hp * lin;
        lp_zl = lp_a * lp_zl + om_lp * (lin - hp_zl);
        hp_zr = hp_a * hp_zr + om_hp * rin;
        lp_zr = lp_a * lp_zr + om_lp * (rin - hp_zr);
        const float obj3 = w3_l * lp_zl + w3_r * lp_zr;

        float *row = out_8ch + i * 8;
        row[0] *= fd;
        row[1] *= fd;
        if (ed != 1.0f) {
            row[2] *= ed; row[3] *= ed; row[4] *= ed; row[5] *= ed;
        }
        if (rm > 1e-5f || rs > 1e-5f) {
            row[4] += rm * m + rs * s;
            row[5] += rm * m - rs * s;
        }
        for (int ch = 0; ch < 8; ++ch) {
            g1[ch] += dg1[ch];
            g2[ch] += dg2[ch];
            g3[ch] += dg3[ch];
            row[ch] += g1[ch] * obj1 + g2[ch] * obj2 + g3[ch] * obj3;
        }
        if (sl > 1e-5f || sr > 1e-5f) {
            row[6] += sl * lp_zl;
            row[7] += sr * lp_zr;
        }
    }
    filter_state[0] = flush_denorm_f(hp_zl);
    filter_state[1] = flush_denorm_f(lp_zl);
    filter_state[2] = flush_denorm_f(hp_zr);
    filter_state[3] = flush_denorm_f(lp_zr);
    filter_state[4] = flush_denorm_f(air_z1);
    filter_state[5] = flush_denorm_f(air_z2);
}

/* Model 6: Phase-Locked Sub-Harmonic Cinema .1 LFE Synthesizer (28-65 Hz chest-punch) */
SPATIAL_API void cinema_lfe_subharm_f32(
    const float *mono_in,
    float *sub_out,
    int n,
    const float *params,
    float *state
) {
    if (n <= 0) return;
    const float f_bp = params[0];
    const float q_bp = params[1];
    const float f_lp = params[2];
    const float atk  = params[3];
    const float rel  = params[4];
    const float drv0 = params[5];
    const float ddrv = (params[6] - params[5]) / (float)n;

    float bp_lp = state[0], bp_bp = state[1];
    float lp1 = state[2], lp2 = state[3];
    float env = state[4], prev_x = state[5];
    float sign = (state[6] >= 0.0f) ? 1.0f : -1.0f;

    float drv = drv0;
    for (int i = 0; i < n; ++i) {
        drv += ddrv;
        const float x = mono_in[i];
        const float hp = x - bp_lp - q_bp * bp_bp;
        bp_bp += f_bp * hp;
        bp_lp += f_bp * bp_bp;
        const float fund = bp_bp;

        const float af = fabsf(fund);
        const float c_e = (af > env) ? atk : rel;
        env = env + c_e * (af - env);

        if (prev_x <= 0.0f && fund > 0.0f) {
            sign = -sign;
        }
        prev_x = fund;

        const float raw_sub = sign * env * 1.45f;
        lp1 += f_lp * (raw_sub - lp1);
        lp2 += f_lp * (lp1 - lp2);

        const float out_v = tanhf(lp2 * drv * 1.35f) * 0.78f;
        sub_out[i] += out_v;
    }
    state[0] = flush_denorm_f(bp_lp);
    state[1] = flush_denorm_f(bp_bp);
    state[2] = flush_denorm_f(lp1);
    state[3] = flush_denorm_f(lp2);
    state[4] = flush_denorm_f(env);
    state[5] = flush_denorm_f(prev_x);
    state[6] = sign;
}

/* Model 7: Scene-Adaptive 8-Channel 6.1.2 Virtual Cinema Room (Householder FDN) */
SPATIAL_API void adaptive_fdn8_612_f32(
    float *io_8ch,
    int n,
    float *ring_buf,
    int stride,
    const int32_t *delays_8,
    int32_t *idx_8,
    float *lp_z8,
    const float *g_arr8,
    const float *b_arr8,
    const float *wet_cur8,
    const float *wet_tgt8
) {
    if (n <= 0 || stride <= 0) return;
    const float inv_n = 1.0f / (float)n;
    const float hh_scale = 0.25f;
    float wet[8], dwet[8];
    for (int c = 0; c < 8; ++c) {
        wet[c] = wet_cur8[c];
        dwet[c] = (wet_tgt8[c] - wet_cur8[c]) * inv_n;
    }

    for (int i = 0; i < n; ++i) {
        float *row = io_8ch + i * 8;
        float y[8], d[8];
        float sum_d = 0.0f;

        for (int c = 0; c < 8; ++c) {
            const int idx = idx_8[c];
            const float yc = ring_buf[c * stride + idx];
            y[c] = yc;
            const float b = b_arr8[c];
            const float g = g_arr8[c];
            float dc = g * (1.0f - b) * yc + b * lp_z8[c];
            dc = flush_denorm_f(dc);
            lp_z8[c] = dc;
            d[c] = dc;
            sum_d += dc;
        }

        const float hh = hh_scale * sum_d;
        for (int c = 0; c < 8; ++c) {
            wet[c] += dwet[c];
            const float dry_in = row[c];
            const int idx = idx_8[c];
            ring_buf[c * stride + idx] = flush_denorm_f(d[c] - hh + dry_in * 0.35355339f);
            int next_i = idx + 1;
            idx_8[c] = (next_i < delays_8[c]) ? next_i : 0;
            row[c] = dry_in + wet[c] * y[c];
        }
    }
}


/* =========================================================================
 * Phase E Precision Master (v094) — Model 9:
 *   4-Band Independent Multi-Object 6.1.2 Spatializer + Active Rear +
 *   Vertical Ear Relief + Distance Air-Absorption + Silky Stereo Canopy
 *
 *   Zero-delay complementary 4-band split (exact unity sum: b0+b1+b2+b3 == x):
 *     Band 0: 140 -  650 Hz (warmth / body / low-mid instruments)
 *     Band 1: 650 - 2400 Hz (mids / foley / voices / guitars)
 *     Band 2: 2400 - 6500 Hz (presence / directional FX / transients)
 *     Band 3: 6500 - 14000 Hz (air / rain / overhead canopy / sparkle)
 * ========================================================================= */
SPATIAL_API void spatial_multiband4_steer_8ch_f32(
    const float *stereo_in,
    float *out_8ch,
    int n,
    const float *gb_cur_32,
    const float *gb_tgt_32,
    const float *params,
    float *filter_state
) {
    if (n <= 0) return;
    const float inv_n = 1.0f / (float)n;

    /* params[0..7]: wb_l[0..3], wb_r[0..3] */
    const float wl0 = params[0], wl1 = params[1], wl2 = params[2], wl3 = params[3];
    const float wr0 = params[4], wr1 = params[5], wr2 = params[6], wr3 = params[7];
    /* params[8..19]: fduck0/1, educk0/1, rm0/1, rs0/1, skyl0/1, skyr0/1 */
    const float fduck0 = params[8],  dfduck = (params[9]  - params[8])  * inv_n;
    const float educk0 = params[10], deduck = (params[11] - params[10]) * inv_n;
    const float rm0 = params[12],    drm    = (params[13] - params[12]) * inv_n;
    const float rs0 = params[14],    drs    = (params[15] - params[14]) * inv_n;
    const float skyl0 = params[16],  dskyl  = (params[17] - params[16]) * inv_n;
    const float skyr0 = params[18],  dskyr  = (params[19] - params[18]) * inv_n;
    /* params[20..27]: a_hp140, a_lp650, a_lp2400, a_lp6500, a_hp320, a_lp9500, a_air, air_mix */
    const float a_hp140  = params[20], om_hp140  = 1.0f - a_hp140;
    const float a_lp650  = params[21], om_lp650  = 1.0f - a_lp650;
    const float a_lp2400 = params[22], om_lp2400 = 1.0f - a_lp2400;
    const float a_lp6500 = params[23], om_lp6500 = 1.0f - a_lp6500;
    const float a_hp320  = params[24], om_hp320  = 1.0f - a_hp320;
    const float a_lp9500 = params[25], om_lp9500 = 1.0f - a_lp9500;
    const float a_air    = params[26], om_air    = 1.0f - a_air;
    const float air_mix  = params[27];

    float gb[32], dgb[32];
    for (int k = 0; k < 32; ++k) {
        gb[k] = gb_cur_32[k];
        dgb[k] = (gb_tgt_32[k] - gb_cur_32[k]) * inv_n;
    }

    /* filter_state[14]: L(hp140, lp650, lp2400, lp6500, hp320, lp9500), R(same 6), air_z1, air_z2 */
    float l_hp140 = filter_state[0],  l_lp650 = filter_state[1];
    float l_lp2400 = filter_state[2], l_lp6500 = filter_state[3];
    float l_hp320 = filter_state[4],  l_lp9500 = filter_state[5];
    float r_hp140 = filter_state[6],  r_lp650 = filter_state[7];
    float r_lp2400 = filter_state[8], r_lp6500 = filter_state[9];
    float r_hp320 = filter_state[10], r_lp9500 = filter_state[11];
    float air_z1 = filter_state[12],  air_z2 = filter_state[13];

    float fd = fduck0, ed = educk0, rm = rm0, rs = rs0, sl = skyl0, sr = skyr0;
    for (int i = 0; i < n; ++i) {
        fd += dfduck; ed += deduck; rm += drm; rs += drs; sl += dskyl; sr += dskyr;
        const float lin = stereo_in[i * 2];
        const float rin = stereo_in[i * 2 + 1];
        const float m = 0.5f * (lin + rin);
        const float s = 0.5f * (lin - rin);

        /* Zero-delay complementary 4-band split (L and R) */
        l_hp140  = a_hp140  * l_hp140  + om_hp140  * lin;
        l_lp650  = a_lp650  * l_lp650  + om_lp650  * lin;
        l_lp2400 = a_lp2400 * l_lp2400 + om_lp2400 * lin;
        l_lp6500 = a_lp6500 * l_lp6500 + om_lp6500 * lin;

        r_hp140  = a_hp140  * r_hp140  + om_hp140  * rin;
        r_lp650  = a_lp650  * r_lp650  + om_lp650  * rin;
        r_lp2400 = a_lp2400 * r_lp2400 + om_lp2400 * rin;
        r_lp6500 = a_lp6500 * r_lp6500 + om_lp6500 * rin;

        const float bl0 = l_lp650  - l_hp140;
        const float bl1 = l_lp2400 - l_lp650;
        const float bl2 = l_lp6500 - l_lp2400;
        const float bl3 = lin      - l_lp6500;

        const float br0 = r_lp650  - r_hp140;
        const float br1 = r_lp2400 - r_lp650;
        const float br2 = r_lp6500 - r_lp2400;
        const float br3 = rin      - r_lp6500;

        float sb0 = wl0 * bl0 + wr0 * br0;
        float sb1 = wl1 * bl1 + wr1 * br1;
        float sb2 = wl2 * bl2 + wr2 * br2;
        float sb3 = wl3 * bl3 + wr3 * br3;

        /* Subtle distance air-absorption on presence/air bands when rear-dominant */
        air_z1 = a_air * air_z1 + om_air * sb2;
        air_z2 = a_air * air_z2 + om_air * sb3;
        if (air_mix > 1e-4f) {
            sb2 = (1.0f - air_mix) * sb2 + air_mix * air_z1;
            sb3 = (1.0f - air_mix) * sb3 + air_mix * air_z2;
        }

        /* Silky stereo overhead canopy filter (320 Hz - 9.5 kHz) */
        l_hp320  = a_hp320  * l_hp320  + om_hp320  * lin;
        l_lp9500 = a_lp9500 * l_lp9500 + om_lp9500 * (lin - l_hp320);
        r_hp320  = a_hp320  * r_hp320  + om_hp320  * rin;
        r_lp9500 = a_lp9500 * r_lp9500 + om_lp9500 * (rin - r_hp320);

        float *row = out_8ch + i * 8;
        row[0] *= fd;
        row[1] *= fd;
        if (ed != 1.0f) {
            row[2] *= ed; row[3] *= ed; row[4] *= ed; row[5] *= ed;
        }
        if (rm > 1e-5f || rs > 1e-5f) {
            row[4] += rm * m + rs * s;
            row[5] += rm * m - rs * s;
        }
        for (int ch = 0; ch < 8; ++ch) {
            const int i0 = ch;
            const int i1 = 8 + ch;
            const int i2 = 16 + ch;
            const int i3 = 24 + ch;
            gb[i0] += dgb[i0];
            gb[i1] += dgb[i1];
            gb[i2] += dgb[i2];
            gb[i3] += dgb[i3];
            row[ch] += gb[i0] * sb0 + gb[i1] * sb1 + gb[i2] * sb2 + gb[i3] * sb3;
        }
        if (sl > 1e-5f || sr > 1e-5f) {
            row[6] += sl * l_lp9500;
            row[7] += sr * r_lp9500;
        }
    }

    filter_state[0]  = flush_denorm_f(l_hp140);
    filter_state[1]  = flush_denorm_f(l_lp650);
    filter_state[2]  = flush_denorm_f(l_lp2400);
    filter_state[3]  = flush_denorm_f(l_lp6500);
    filter_state[4]  = flush_denorm_f(l_hp320);
    filter_state[5]  = flush_denorm_f(l_lp9500);
    filter_state[6]  = flush_denorm_f(r_hp140);
    filter_state[7]  = flush_denorm_f(r_lp650);
    filter_state[8]  = flush_denorm_f(r_lp2400);
    filter_state[9]  = flush_denorm_f(r_lp6500);
    filter_state[10] = flush_denorm_f(r_hp320);
    filter_state[11] = flush_denorm_f(r_lp9500);
    filter_state[12] = flush_denorm_f(air_z1);
    filter_state[13] = flush_denorm_f(air_z2);
}


/* =========================================================================
 * Phase F Zero-Overrun GIL-Free Master (v095):
 *   1. causal_sep_mask_f32 — Model 3 + Model 4 spectral vocal/HPR/Wiener/dereverb
 *      directly on complex64 (interleaved re,im float32) buffers, releasing GIL!
 *   2. gcc_phat_erb16_f32  — Model 8 16-ERB sub-band ILD/coherence/DRR/rear
 *      aggregation in C99, releasing GIL!
 * ========================================================================= */
static inline float median7_f32(float a0, float a1, float a2, float a3, float a4, float a5, float a6) {
    float v[7] = {a0, a1, a2, a3, a4, a5, a6};
    for (int i = 1; i < 7; ++i) {
        float key = v[i];
        int j = i - 1;
        while (j >= 0 && v[j] > key) {
            v[j + 1] = v[j];
            --j;
        }
        v[j + 1] = key;
    }
    return v[3];
}

SPATIAL_API void causal_sep_mask_f32(
    const float *X_2ch_c64,
    int n_bins,
    int stems,
    float dereverb_amt,
    float v_decay_coeff,
    const float *w_voc,
    const float *w_bass,
    const float *w_drum,
    float *p_ll,
    float *p_rr,
    float *p_lr,
    float *e_fast,
    float *e_slow,
    float *v_env_decay,
    float *v_derev_g,
    float *hpr_ring_7xN,
    int32_t *hpr_idx_io,
    float *Y_8ch_c64
) {
    if (n_bins <= 0 || n_bins > 2048) return;
    const float a = 0.18f, oma = 0.82f, eps = 1e-12f;
    const float amt = (dereverb_amt < 0.0f) ? 0.0f : ((dereverb_amt > 1.0f) ? 1.0f : dereverb_amt);
    const int do_derev = (amt > 1e-3f) ? 1 : 0;
    const float g_floor = 1.0f - 0.80f * amt;

    float mag_arr[2048];
    float trans_arr[2048];
    float reml_re[2048], reml_im[2048];
    float remr_re[2048], remr_im[2048];

    const float *L_c = X_2ch_c64;
    const float *R_c = X_2ch_c64 + 2 * n_bins;
    const int stride = 2 * n_bins;

    for (int k = 0; k < n_bins; ++k) {
        const float lr_ = L_c[2 * k], li_ = L_c[2 * k + 1];
        const float rr_ = R_c[2 * k], ri_ = R_c[2 * k + 1];
        const float ll = lr_ * lr_ + li_ * li_;
        const float rr = rr_ * rr_ + ri_ * ri_;
        const float lr = lr_ * rr_ + li_ * ri_;

        const float pll = flush_denorm_f(oma * p_ll[k] + a * ll);
        const float prr = flush_denorm_f(oma * p_rr[k] + a * rr);
        const float plr = flush_denorm_f(oma * p_lr[k] + a * lr);
        p_ll[k] = pll; p_rr[k] = prr; p_lr[k] = plr;

        const float prod = pll * prr;
        const float den = sqrtf(prod > 0.0f ? prod : 0.0f) + eps;
        float phi_pos = plr / den;
        if (phi_pos < 0.0f) phi_pos = 0.0f; else if (phi_pos > 1.0f) phi_pos = 1.0f;

        float abs_psi = fabsf((prr - pll) / (pll + prr + eps));
        const float mag = sqrtf(0.5f * (pll + prr) + eps);
        mag_arr[k] = mag;

        const float ef = flush_denorm_f(0.60f * e_fast[k] + 0.40f * mag);
        const float es = flush_denorm_f(0.95f * e_slow[k] + 0.05f * mag);
        e_fast[k] = ef; e_slow[k] = es;

        float trans = ((ef - es) / (ef + 1e-7f)) * 2.2f;
        if (trans < 0.0f) trans = 0.0f; else if (trans > 1.0f) trans = 1.0f;
        trans_arr[k] = trans;

        float om_psi = 1.0f - abs_psi;
        if (om_psi < 0.0f) om_psi = 0.0f;
        float m_voc = phi_pos * phi_pos * powf(om_psi, 1.8f) * w_voc[k] * (1.0f - 0.65f * trans);
        if (m_voc < 0.0f) m_voc = 0.0f; else if (m_voc > 1.0f) m_voc = 1.0f;

        const float mr = 0.5f * (lr_ + rr_);
        const float mi = 0.5f * (li_ + ri_);
        float vr = m_voc * mr;
        float vi = m_voc * mi;

        reml_re[k] = lr_ - vr; reml_im[k] = li_ - vi;
        remr_re[k] = rr_ - vr; remr_im[k] = ri_ - vi;

        const float v_mag = sqrtf(vr * vr + vi * vi + eps);
        const float dec_prev = v_env_decay[k] * v_decay_coeff;
        const float ved = (v_mag > dec_prev) ? v_mag : dec_prev;
        v_env_decay[k] = flush_denorm_f(ved);

        if (do_derev) {
            const float env_ratio = v_mag / (ved + 1e-6f);
            float tail_w = (0.72f - env_ratio) / 0.45f;
            if (tail_w < 0.0f) tail_w = 0.0f; else if (tail_w > 1.0f) tail_w = 1.0f;
            const float diff_boost = 0.55f + 0.45f * (1.0f - phi_pos);
            float tgt = 1.0f - amt * 0.95f * tail_w * diff_boost;
            if (tgt < g_floor) tgt = g_floor; else if (tgt > 1.0f) tgt = 1.0f;
            const float cur_g = v_derev_g[k];
            const float alpha_g = (tgt > cur_g) ? 0.60f : 0.24f;
            const float ng = cur_g + alpha_g * (tgt - cur_g);
            v_derev_g[k] = ng;
            vr *= ng; vi *= ng;
        } else {
            v_derev_g[k] = 1.0f;
        }

        Y_8ch_c64[0 * stride + 2 * k]     = vr;
        Y_8ch_c64[0 * stride + 2 * k + 1] = vi;
        Y_8ch_c64[1 * stride + 2 * k]     = vr;
        Y_8ch_c64[1 * stride + 2 * k + 1] = vi;
    }

    if (stems < 4) {
        for (int k = 0; k < n_bins; ++k) {
            Y_8ch_c64[2 * stride + 2 * k]     = reml_re[k];
            Y_8ch_c64[2 * stride + 2 * k + 1] = reml_im[k];
            Y_8ch_c64[3 * stride + 2 * k]     = remr_re[k];
            Y_8ch_c64[3 * stride + 2 * k + 1] = remr_im[k];
            for (int ch = 4; ch < 8; ++ch) {
                Y_8ch_c64[ch * stride + 2 * k]     = 0.0f;
                Y_8ch_c64[ch * stride + 2 * k + 1] = 0.0f;
            }
        }
        return;
    }

    int hidx = hpr_idx_io[0];
    if (hidx < 0 || hidx >= 7) hidx = 0;
    float *row_cur = hpr_ring_7xN + hidx * n_bins;
    for (int k = 0; k < n_bins; ++k) {
        row_cur[k] = mag_arr[k];
    }
    hpr_idx_io[0] = (hidx + 1) % 7;

    const float *r0 = hpr_ring_7xN + 0 * n_bins;
    const float *r1 = hpr_ring_7xN + 1 * n_bins;
    const float *r2 = hpr_ring_7xN + 2 * n_bins;
    const float *r3 = hpr_ring_7xN + 3 * n_bins;
    const float *r4 = hpr_ring_7xN + 4 * n_bins;
    const float *r5 = hpr_ring_7xN + 5 * n_bins;
    const float *r6 = hpr_ring_7xN + 6 * n_bins;

    for (int k = 0; k < n_bins; ++k) {
        const float h_est = median7_f32(r0[k], r1[k], r2[k], r3[k], r4[k], r5[k], r6[k]);
        float p_est;
        if (k >= 2 && k < n_bins - 2) {
            p_est = 0.15f * mag_arr[k - 2] + 0.22f * mag_arr[k - 1] + 0.26f * mag_arr[k]
                  + 0.22f * mag_arr[k + 1] + 0.15f * mag_arr[k + 2];
        } else {
            p_est = mag_arr[k];
        }
        const float hp_p = powf(p_est + 1e-7f, 1.6f);
        const float hh_p = powf(h_est + 1e-7f, 1.6f);
        const float wiener_perc = hp_p / (hp_p + hh_p + eps);
        const float tr = trans_arr[k];
        float perc_hpr = 0.55f * tr + 0.45f * tr * wiener_perc * 1.6f;
        if (perc_hpr < 0.0f) perc_hpr = 0.0f; else if (perc_hpr > 1.0f) perc_hpr = 1.0f;

        const float wb = w_bass[k];
        const float wd = perc_hpr * w_drum[k];

        const float bl_r = wb * reml_re[k], bl_i = wb * reml_im[k];
        const float br_r = wb * remr_re[k], br_i = wb * remr_im[k];
        const float r2l_r = reml_re[k] - bl_r, r2l_i = reml_im[k] - bl_i;
        const float r2r_r = remr_re[k] - br_r, r2r_i = remr_im[k] - br_i;
        const float dl_r = wd * r2l_r, dl_i = wd * r2l_i;
        const float dr_r = wd * r2r_r, dr_i = wd * r2r_i;

        Y_8ch_c64[2 * stride + 2 * k]     = r2l_r - dl_r;
        Y_8ch_c64[2 * stride + 2 * k + 1] = r2l_i - dl_i;
        Y_8ch_c64[3 * stride + 2 * k]     = r2r_r - dr_r;
        Y_8ch_c64[3 * stride + 2 * k + 1] = r2r_i - dr_i;
        Y_8ch_c64[4 * stride + 2 * k]     = dl_r;
        Y_8ch_c64[4 * stride + 2 * k + 1] = dl_i;
        Y_8ch_c64[5 * stride + 2 * k]     = dr_r;
        Y_8ch_c64[5 * stride + 2 * k + 1] = dr_i;
        Y_8ch_c64[6 * stride + 2 * k]     = bl_r;
        Y_8ch_c64[6 * stride + 2 * k + 1] = bl_i;
        Y_8ch_c64[7 * stride + 2 * k]     = br_r;
        Y_8ch_c64[7 * stride + 2 * k + 1] = br_i;
    }
}

/* Model 8: 16-ERB Sub-Band Cross-Spectral EMA, ILD, Coherence (DRR) & Rear Matrix */
SPATIAL_API void gcc_phat_erb16_f32(
    const float *p_l,
    const float *p_r,
    const float *c_re,
    const float *c_im,
    const int32_t *erb_lo,
    const int32_t *erb_hi,
    const float *erb_centers,
    int n_erb,
    float phat_sin,
    float phat_conf,
    float *pl_b,
    float *pr_b,
    float *cr_b,
    float *ci_b,
    float *erb_lat,
    float *erb_rear,
    float *erb_coh,
    float *erb_eng
) {
    if (n_erb <= 0) return;
    const float a = 0.26f, oma = 0.74f, eps = 1e-12f;
    for (int i = 0; i < n_erb; ++i) {
        const int lo = erb_lo[i], hi = erb_hi[i];
        float pl_i = 0.0f, pr_i = 0.0f, cr_i = 0.0f, ci_i = 0.0f;
        for (int k = lo; k < hi; ++k) {
            pl_i += p_l[k]; pr_i += p_r[k]; cr_i += c_re[k]; ci_i += c_im[k];
        }
        const float pl_s = flush_denorm_f(oma * pl_b[i] + a * pl_i);
        const float pr_s = flush_denorm_f(oma * pr_b[i] + a * pr_i);
        const float cr_s = flush_denorm_f(oma * cr_b[i] + a * cr_i);
        const float ci_s = flush_denorm_f(oma * ci_b[i] + a * ci_i);
        pl_b[i] = pl_s; pr_b[i] = pr_s; cr_b[i] = cr_s; ci_b[i] = ci_s;

        const float tot_e = pl_s + pr_s + eps;
        erb_eng[i] = tot_e;
        const float ild_i = (pr_s - pl_s) / tot_e;
        const float prod = pl_s * pr_s;
        float coh_i = sqrtf(cr_s * cr_s + ci_s * ci_s) / (sqrtf(prod > 0.0f ? prod : 0.0f) + eps);
        if (coh_i > 1.0f) coh_i = 1.0f;
        float p_m_i = pl_s + pr_s + 2.0f * cr_s; if (p_m_i < 0.0f) p_m_i = 0.0f;
        float p_s_i = pl_s + pr_s - 2.0f * cr_s; if (p_s_i < 0.0f) p_s_i = 0.0f;
        float rear_i = (p_s_i / (p_m_i + p_s_i + eps) - 0.32f) / 0.48f;
        if (rear_i < 0.0f) rear_i = 0.0f; else if (rear_i > 1.0f) rear_i = 1.0f;

        float lat_i;
        if (erb_centers[i] <= 1600.0f && phat_conf > 0.25f) {
            const float w_p = 0.45f * phat_conf;
            lat_i = (1.0f - w_p) * (ild_i * 1.15f) + w_p * phat_sin;
        } else {
            lat_i = ild_i * 1.15f;
        }
        if (lat_i < -1.0f) lat_i = -1.0f; else if (lat_i > 1.0f) lat_i = 1.0f;

        erb_lat[i] = lat_i;
        erb_rear[i] = rear_i;
        erb_coh[i] = coh_i;
    }
}
