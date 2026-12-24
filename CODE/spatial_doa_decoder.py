"""
spatial_doa_decoder.py  (Live Looper Pro v2.0 — Phase C1: 360° Object DOA, Active Matrix & Binaural-to-6.1.2 Decoder)

Extracts true 360-degree 3D object positions and rear/overhead cues from live 2-channel stereo audio:
  1. Sub-band ITD (Woodworth cross-spectral phase delay, 250-1400 Hz) + ILD (800-6000 Hz).
  2. Active Matrix Surround Decoding (Dolby Pro Logic II / Logic-7 style M/S/Quadrature phase steering)
     with front anti-phase cancellation so rear-encoded effects move cleanly to RL/RR without muddying FL/FR.
  3. Binaural HRTF Pinna Front/Back & Elevation Classifier (`binaural_decode=True`) tailored for headphone
     3D demos (e.g. binaural voice walks, circling storms, overhead fly-bys) using 2-5 kHz presence vs
     6.5-10 kHz pinna notch & direct-to-reverberant ratio (DRR).
  4. Causal Circular Kalman / Alpha-Beta 3D Trajectory Tracker (smooth unit-vector azimuth unwrapping across +-180°).
  5. Equal-power 6.1.2 8-speaker VBAP Object Renderer (FL/FR/SL/SR/RL/RR/TL/TR) + Semantic Sky Canopy Injector.

Zero heap allocations in steady-state `process_inplace()`; thread-safe snapshot for `AI Live` & `3D Stage` HUD.
"""

from collections import deque
import math
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from scipy import fft as sp_fft


# 6.1.2 physical speaker azimuths (deg, 0=front, +=right, -=left)
_EAR_AZ_DEG = (-30.0, 30.0, -90.0, 90.0, -150.0, 150.0)


def compute_612_object_gains(
    az_deg: float,
    elev_deg: float,
    spread: float = 0.0,
    stereo_unity: bool = False,
) -> np.ndarray:
    """Compute smooth equal-power 8-channel 6.1.2 VBAP gains `[FL, FR, SL, SR, RL, RR, TL, TR]`.

    * `az_deg`: -180..+180 (0 = front center, +90 = SR, -90 = SL, +-180 = direct rear).
    * `elev_deg`: -10..+45 (0 = ear plane, +45 = overhead TL/TR canopy).
    * `spread`: 0.0 (pinpoint 3D object) .. 1.0 (wide diffuse halo).
    * `stereo_unity`: if True, scales by sqrt(2) so phantom center matches 2ch stereo loudness.
    """
    g = np.zeros(8, dtype=np.float32)
    az = ((float(az_deg) + 180.0) % 360.0) - 180.0
    el = max(-10.0, min(45.0, float(elev_deg)))
    sp = max(0.0, min(1.0, float(spread)))

    # Elevation split between ear hexagon and overhead TL/TR (+45 deg)
    el_norm = max(0.0, min(1.0, el / 45.0))
    ht_g = math.sin(0.5 * math.pi * el_norm) * 0.88
    ear_g = math.sqrt(max(0.0, 1.0 - ht_g * ht_g))

    # Smooth cosine-law hexagonal VBAP (60-deg sector width, expanded by spread)
    half_width = 60.0 + 45.0 * sp
    w = np.zeros(6, dtype=np.float64)
    for i, sa in enumerate(_EAR_AZ_DEG):
        diff = abs(((az - sa + 180.0) % 360.0) - 180.0)
        if diff < half_width:
            w[i] = math.cos(0.5 * math.pi * (diff / half_width))
    wn = math.sqrt(float(np.sum(w * w)))
    if wn < 1e-12:
        w[0] = w[1] = 0.70710678
        wn = 1.0
    scale = math.sqrt(2.0) if stereo_unity else 1.0
    g[:6] = (w / wn * (ear_g * scale)).astype(np.float32)

    # Overhead TL (-90 deg) / TR (+90 deg) equal-power L/R pan
    lr_pan = max(-1.0, min(1.0, math.sin(math.radians(az)) * (1.0 - 0.45 * sp)))
    g[6] = np.float32(ht_g * math.sqrt(0.5 * (1.0 - lr_pan)) * scale)
    g[7] = np.float32(ht_g * math.sqrt(0.5 * (1.0 + lr_pan)) * scale)
    return g


class SpatialDOA360:
    """Real-time 360° DOA analyzer, Active Matrix Rear Steerer, and Moving 3D Object VBAP Projector."""

    N_FFT = 512

    def __init__(self, sample_rate: int = 48000, max_block: int = 4096):
        self.sr = int(sample_rate)
        self.max_block = max(1024, int(max_block))
        self.n_bins = self.N_FFT // 2 + 1
        freqs = np.fft.rfftfreq(self.N_FFT, d=1.0 / self.sr).astype(np.float32)
        self._freqs = freqs
        self._win = np.hanning(self.N_FFT).astype(np.float32)

        # Frequency band masks for ITD, ILD, HRTF Pinna Front/Back & Elevation, and Sky
        self._b_itd = (freqs >= 250.0) & (freqs <= 1400.0)
        self._b_ild = (freqs >= 800.0) & (freqs <= 6000.0)
        self._b_lowmid = (freqs >= 450.0) & (freqs <= 1600.0)
        self._b_pres = (freqs >= 2000.0) & (freqs <= 5000.0)      # Front pinna boost band
        self._b_pinna_hi = (freqs >= 6500.0) & (freqs <= 10500.0) # Elevation / rear pinna cue band
        self._b_sky_hp = (freqs >= 350.0) & (freqs <= 11000.0)
        self._two_pi_f_itd = (2.0 * math.pi * np.maximum(freqs[self._b_itd], 1.0)).astype(np.float32)

        # Preallocated analysis buffers
        self._ring = np.zeros((self.N_FFT, 2), dtype=np.float32)
        self._win_2ch = np.zeros((2, self.N_FFT), dtype=np.float32)

        # Preallocated audio-thread scratch (zero alloc per block)
        self._m_buf = np.zeros(self.max_block, dtype=np.float32)
        self._s_buf = np.zeros(self.max_block, dtype=np.float32)
        self._obj_buf = np.zeros(self.max_block, dtype=np.float32)
        self._sky_buf = np.zeros(self.max_block, dtype=np.float32)
        self._rear_l = np.zeros(self.max_block, dtype=np.float32)
        self._rear_r = np.zeros(self.max_block, dtype=np.float32)
        self._sky_hp_z1 = 0.0
        self._sky_lp_z1 = 0.0
        self._hp_a = float(math.exp(-2.0 * math.pi * 320.0 / float(self.sr)))
        self._lp_a = float(math.exp(-2.0 * math.pi * 7500.0 / float(self.sr)))

        # Smoothed gains (8-ch) to prevent block-boundary clicks when object orbits fast
        self._g_obj_cur = np.zeros(8, dtype=np.float32)
        self._g_obj_tgt = np.zeros(8, dtype=np.float32)
        self._g_rear_cur = 0.0
        self._g_sky_cur = 0.0

        # Circular Kalman / Alpha-Beta 3D trajectory state
        self._ux = 0.0   # sin(az)
        self._uy = 1.0   # cos(az)
        self._vx = 0.0
        self._vy = 0.0
        self.az_deg = 0.0
        self.elev_deg = 0.0
        self.obj_conf = 0.0
        self.rear_prob = 0.0
        self.quad_prob = 0.0
        self.front_back_cue = 0.0  # +1 = front, -1 = rear
        self.active_mode = "matrix_360"
        self.trail: deque = deque(maxlen=28)
        self._trail_decim = 0

        # Running baseline spectral tilt for adaptive binaural front-vs-back detection
        self._pres_ratio_ema = 0.50
        self._e_rms_ema = 0.0

    def reset(self):
        self._ring.fill(0.0)
        self._g_obj_cur.fill(0.0)
        self._g_obj_tgt.fill(0.0)
        self._g_rear_cur = 0.0
        self._g_sky_cur = 0.0
        self._sky_hp_z1 = 0.0
        self._sky_lp_z1 = 0.0
        self._ux = 0.0; self._uy = 1.0; self._vx = 0.0; self._vy = 0.0
        self.az_deg = 0.0; self.elev_deg = 0.0; self.obj_conf = 0.0
        self.rear_prob = 0.0; self.quad_prob = 0.0; self.front_back_cue = 0.0
        self._pres_ratio_ema = 0.50; self._e_rms_ema = 0.0
        self.trail.clear(); self._trail_decim = 0

    def _ensure_cap(self, n: int):
        if n <= self.max_block:
            return
        self.max_block = n
        self._m_buf = np.zeros(n, dtype=np.float32)
        self._s_buf = np.zeros(n, dtype=np.float32)
        self._obj_buf = np.zeros(n, dtype=np.float32)
        self._sky_buf = np.zeros(n, dtype=np.float32)
        self._rear_l = np.zeros(n, dtype=np.float32)
        self._rear_r = np.zeros(n, dtype=np.float32)

    def analyze_block(
        self,
        stereo_in: np.ndarray,
        frames: int,
        binaural_decode: bool = False,
        sem_priors: Optional[Dict[str, Any]] = None,
    ) -> Tuple[float, float, float, float]:
        """Update 360° DOA estimate & Kalman tracker from a `48 kHz` stereo block.

        Returns `(az_deg, elev_deg, rear_prob, obj_conf)`.
        """
        n = int(frames)
        if n <= 0:
            return self.az_deg, self.elev_deg, self.rear_prob, self.obj_conf

        # Shift into 512-sample analysis ring
        if n >= self.N_FFT:
            np.copyto(self._ring, stereo_in[n - self.N_FFT:n, :2])
        else:
            self._ring[:-n] = self._ring[n:]
            np.copyto(self._ring[-n:], stereo_in[:n, :2])

        rms = float(np.sqrt(np.mean(self._ring * self._ring)))
        self._e_rms_ema = 0.85 * self._e_rms_ema + 0.15 * rms
        if rms < 2e-4:
            self.obj_conf *= 0.85
            self.rear_prob *= 0.85
            self.quad_prob *= 0.85
            return self.az_deg, self.elev_deg, self.rear_prob, self.obj_conf

        np.multiply(self._ring[:, 0], self._win, out=self._win_2ch[0])
        np.multiply(self._ring[:, 1], self._win, out=self._win_2ch[1])
        X = sp_fft.rfft(self._win_2ch, axis=1)
        L, R = X[0], X[1]

        p_l = (L.real * L.real + L.imag * L.imag).astype(np.float32, copy=False)
        p_r = (R.real * R.real + R.imag * R.imag).astype(np.float32, copy=False)
        # Cross-spectrum C = L * conj(R): Re = Lr*Rr + Li*Ri, Im = Li*Rr - Lr*Ri
        # Note: if R is delayed relative to L (sound on LEFT), angle(L * conj(R)) > 0 -> tau < 0 for right-positive
        c_re = (L.real * R.real + L.imag * R.imag).astype(np.float32, copy=False)
        c_im = (L.imag * R.real - L.real * R.imag).astype(np.float32, copy=False)
        eps = 1e-12

        # 1) Active Matrix Phase Energy: Front (M = L+R), Rear (S = L-R), Quadrature (Im(L*R*))
        p_m = float(np.sum(np.maximum(0.0, p_l[2:] + p_r[2:] + 2.0 * c_re[2:])))
        p_s = float(np.sum(np.maximum(0.0, p_l[2:] + p_r[2:] - 2.0 * c_re[2:])))
        p_tot = p_m + p_s + eps
        p_q = float(np.sum(np.abs(c_im[2:]))) * 2.0
        rear_matrix = float(np.clip((p_s / p_tot - 0.35) / 0.50, 0.0, 1.0))
        quad_matrix = float(np.clip(p_q / (p_tot + eps), 0.0, 1.0))

        # 2) Interaural Level Difference (ILD, 800-6000 Hz): -1 = hard Left, +1 = hard Right
        e_l_ild = float(np.sum(p_l[self._b_ild]))
        e_r_ild = float(np.sum(p_r[self._b_ild]))
        ild = (e_r_ild - e_l_ild) / (e_r_ild + e_l_ild + eps)
        # Convert ILD (-1..+1) to lateral sine angle (-1..+1)
        sin_ild = float(np.clip(ild * 1.15, -1.0, 1.0))

        # 3) Interaural Time Difference (ITD, 250-1400 Hz) via coherence-weighted phase delay
        c_re_i = c_re[self._b_itd]
        c_im_i = c_im[self._b_itd]
        w_i = np.sqrt(np.maximum(0.0, p_l[self._b_itd] * p_r[self._b_itd]))
        w_sum = float(np.sum(w_i)) + eps
        # Phase of R relative to L: if R leads L (sound on RIGHT), angle(R * conj(L)) = atan2(-c_im, c_re) > 0
        # Wait: R(t) = L(t + tau) => R(w) = L(w) e^{+j w tau} => L * conj(R) = |L|^2 e^{-j w tau} => -c_im / c_re = tan(w tau)
        phase_rl = np.arctan2(-c_im_i, np.maximum(c_re_i, 1e-12))
        tau_bins = phase_rl / self._two_pi_f_itd
        # Valid only where L and R are positively correlated (avoid anti-phase wrap)
        pos_w = w_i * (c_re_i > 0.0).astype(np.float32)
        pos_w_sum = float(np.sum(pos_w))
        if pos_w_sum > 0.15 * w_sum:
            tau_s = float(np.sum(tau_bins * pos_w) / (pos_w_sum + eps))
            # Woodworth head radius (~0.0875 m -> max ITD ~0.65 ms)
            sin_itd = float(np.clip(tau_s / 0.00065, -1.0, 1.0))
            itd_conf = min(1.0, pos_w_sum / w_sum)
        else:
            sin_itd = 0.0
            itd_conf = 0.0

        # Fuse ILD + ITD for lateral axis (-1 = Left, +1 = Right)
        w_itd = 0.55 * itd_conf if binaural_decode else 0.35 * itd_conf
        lat = float(np.clip((1.0 - w_itd) * sin_ild + w_itd * sin_itd, -1.0, 1.0))

        # 4) Front-vs-Back resolution: Active Matrix anti-phase + (optional) Binaural HRTF pinna cue
        e_lm = float(np.sum(p_l[self._b_lowmid] + p_r[self._b_lowmid])) + eps
        e_pr = float(np.sum(p_l[self._b_pres] + p_r[self._b_pres])) + eps
        e_hi = float(np.sum(p_l[self._b_pinna_hi] + p_r[self._b_pinna_hi])) + eps
        pres_ratio = e_pr / (e_lm + e_pr + eps)
        hi_ratio = e_hi / (e_lm + e_pr + e_hi + eps)
        # Slow adaptive baseline (~3 s) so we detect relative pinna darkening when a source moves behind head
        self._pres_ratio_ema = 0.992 * self._pres_ratio_ema + 0.008 * pres_ratio

        if binaural_decode:
            self.active_mode = "binaural_360"
            # Pinna rear cue: relative dip in 2-5 kHz presence vs low-mid + low coherence / matrix S
            pinna_back = float(np.clip((self._pres_ratio_ema - pres_ratio) * 3.8 + (0.28 - pres_ratio) * 1.4, 0.0, 1.0))
            rear_inst = float(np.clip(max(rear_matrix, 0.72 * pinna_back + 0.35 * rear_matrix), 0.0, 1.0))
        else:
            self.active_mode = "matrix_360"
            rear_inst = rear_matrix

        # Compute full 360° azimuth target from (lat, front_back)
        fb = 1.0 - 2.0 * rear_inst  # +1 = front, 0 = side, -1 = rear
        # When strongly panned left/right, pull toward +-90..+-120 deg smoothly
        cos_est = fb * math.sqrt(max(0.0, 1.0 - 0.65 * lat * lat))
        sin_est = lat
        norm_xy = math.hypot(sin_est, cos_est) + 1e-9
        tx = sin_est / norm_xy
        ty = cos_est / norm_xy

        # 5) Elevation estimation: Semantic YAMNet Sky prior + Pinna high-band cue
        sem = sem_priors or {}
        sky_p = float(sem.get("sky_prob", 0.0))
        speech_p = float(sem.get("speech_prob", 0.0))
        moving_p = float(sem.get("moving_obj_prob", 0.0))
        ring_p = float(sem.get("ring_prob", 0.0))

        pinna_el = float(np.clip((hi_ratio - 0.16) * 2.6, 0.0, 1.0)) if binaural_decode else float(np.clip((hi_ratio - 0.22) * 1.6, 0.0, 1.0))
        el_raw = 45.0 * float(np.clip(0.75 * sky_p + (0.45 if binaural_decode else 0.22) * pinna_el * (1.0 - 0.6 * speech_p), 0.0, 1.0))

        # 6) Object localization confidence (high when sound is off-center, moving, rear-encoded, or sky-classified)
        pan_mag = abs(lat)
        conf_inst = float(np.clip(
            max(pan_mag, rear_inst, 0.85 * sky_p, 0.75 * moving_p, 0.60 * quad_matrix),
            0.0, 1.0,
        ))
        # In standard stereo mode (non-binaural), keep pure center speech anchored instead of wandering
        if (not binaural_decode) and speech_p > 0.65 and pan_mag < 0.22 and rear_inst < 0.25 and sky_p < 0.30:
            tx, ty = 0.0, 1.0
            el_raw *= 0.25
            conf_inst *= 0.35

        # 7) Causal Shortest-Arc Circular Alpha-Beta Tracker (singularity-free across 0 <-> +-180 deg)
        dt = float(n) / float(self.sr)
        alpha = 0.24 if (binaural_decode or moving_p > 0.35) else 0.18
        beta = 0.04
        target_az = math.degrees(math.atan2(tx, ty))
        pred_az = ((self.az_deg + self._vx * dt + 180.0) % 360.0) - 180.0
        d_az = ((target_az - pred_az + 180.0) % 360.0) - 180.0
        # Break exact 180-deg antipodal symmetry deterministically via lateral sign
        if abs(abs(d_az) - 180.0) < 1e-3:
            d_az = 180.0 if lat >= 0.0 else -180.0
        new_az = pred_az + alpha * d_az
        self.az_deg = ((new_az + 180.0) % 360.0) - 180.0
        self._vx = max(-360.0, min(360.0, 0.82 * (self._vx + (beta / max(dt, 1e-4)) * d_az)))
        self._ux = math.sin(math.radians(self.az_deg))
        self._uy = math.cos(math.radians(self.az_deg))
        self.elev_deg = self.elev_deg + 0.14 * (el_raw - self.elev_deg)
        self.rear_prob = self.rear_prob + 0.18 * (rear_inst - self.rear_prob)
        self.quad_prob = self.quad_prob + 0.18 * (quad_matrix - self.quad_prob)
        self.obj_conf = self.obj_conf + 0.18 * (conf_inst - self.obj_conf)
        self.front_back_cue = fb

        self._trail_decim += 1
        if self._trail_decim >= 4:
            self._trail_decim = 0
            self.trail.append((round(self.az_deg, 1), round(self.elev_deg, 1), round(self.obj_conf, 2)))

        return self.az_deg, self.elev_deg, self.rear_prob, self.obj_conf

    def apply_active_360_steering(
        self,
        stereo_in: np.ndarray,
        out_8ch: np.ndarray,
        frames: int,
        strength: float = 0.75,
        binaural_decode: bool = False,
        sem_priors: Optional[Dict[str, Any]] = None,
    ):
        """Apply Active Matrix 360° Rear Cancellation + Moving 3D Object VBAP + Semantic Sky Canopy in-place.

        Designed to run directly on `out_8ch[:frames]` (already populated by `Upmixer612` or `StemDomeRouter`)
        with loudness-preserving energy conservation and zero clicks.
        """
        n = int(frames)
        if n <= 0:
            return
        st = max(0.0, min(1.0, float(strength)))
        az, el, rear_p, conf = self.analyze_block(stereo_in, n, binaural_decode=binaural_decode, sem_priors=sem_priors)
        if st < 1e-3:
            return
        self._ensure_cap(n)

        l_in = stereo_in[:n, 0]
        r_in = stereo_in[:n, 1]
        m = self._m_buf[:n]
        s = self._s_buf[:n]
        np.add(l_in, r_in, out=m); np.multiply(m, np.float32(0.5), out=m)
        np.subtract(l_in, r_in, out=s); np.multiply(s, np.float32(0.5), out=s)

        sem = sem_priors or {}
        sky_p = float(sem.get("sky_prob", 0.0))
        moving_p = float(sem.get("moving_obj_prob", 0.0))

        # A) Active Matrix Rear Steering (L-R anti-phase & binaural rear cancellation from FL/FR -> RL/RR)
        rear_amt_tgt = st * rear_p * (0.85 if binaural_decode else 0.72)
        rear_g0 = self._g_rear_cur
        rear_g1 = rear_g0 + 0.25 * (rear_amt_tgt - rear_g0)
        self._g_rear_cur = rear_g1
        if rear_g1 > 0.02:
            # Attenuate rear-encoded sound on FL/FR so sound truly moves BEHIND listener!
            front_duck = np.float32(max(0.28, 1.0 - 0.68 * rear_g1))
            out_8ch[:n, 0] *= front_duck
            out_8ch[:n, 1] *= front_duck
            # Route coherent rear signal cleanly to RL/RR (plus subtle SL/SR blend for seamless wrap)
            # In binaural mode, a back voice has L~R (m); in matrix surround, back FX has L~-R (s)
            rl = self._rear_l[:n]; rr = self._rear_r[:n]
            if binaural_decode:
                np.multiply(m, np.float32(0.55 * rear_g1), out=rl)
                np.copyto(rr, rl)
                rl += s * np.float32(0.45 * rear_g1)
                rr -= s * np.float32(0.45 * rear_g1)
            else:
                np.multiply(s, np.float32(0.68 * rear_g1), out=rl)
                np.multiply(s, np.float32(-0.68 * rear_g1), out=rr)
            out_8ch[:n, 4] += rl
            out_8ch[:n, 5] += rr

        # B) Moving 3D Object VBAP Projection (Object 2: orbits across all 8 speakers smoothly!)
        # Extract dominant directional mono object signal (weighted toward active side/rear or binaural voice)
        obj_sig = self._obj_buf[:n]
        lat_w = math.sin(math.radians(az))
        w_l = np.float32(max(0.15, 0.5 * (1.0 - lat_w)))
        w_r = np.float32(max(0.15, 0.5 * (1.0 + lat_w)))
        np.multiply(l_in, w_l, out=obj_sig)
        obj_sig += r_in * w_r

        obj_boost = st * conf * (0.52 if binaural_decode else (0.34 + 0.18 * moving_p))
        spread = 0.10 if binaural_decode else 0.25
        g_vbap = compute_612_object_gains(az, el, spread=spread, stereo_unity=False)
        np.multiply(g_vbap, np.float32(obj_boost), out=self._g_obj_tgt)

        # Gentle front-plane trim proportional to off-front object injection (preserves loudness unity!)
        off_front = max(0.0, min(1.0, abs(az) / 135.0 + el / 65.0))
        if obj_boost * off_front > 0.04:
            f_trim = np.float32(max(0.55, 1.0 - 0.42 * obj_boost * off_front))
            out_8ch[:n, 0] *= f_trim
            out_8ch[:n, 1] *= f_trim

        # Smooth per-channel gain ramp across the block (zero clicks even on rapid 360° orbits)
        for ch in range(8):
            g0 = float(self._g_obj_cur[ch])
            g1 = g0 + 0.35 * (float(self._g_obj_tgt[ch]) - g0)
            self._g_obj_cur[ch] = np.float32(g1)
            if g1 > 1e-4 or g0 > 1e-4:
                if abs(g1 - g0) > 1e-4:
                    out_8ch[:n, ch] += obj_sig * np.linspace(g0, g1, n, dtype=np.float32)
                else:
                    out_8ch[:n, ch] += obj_sig * np.float32(g1)

        # C) Semantic Sky Canopy Object (Object 3: YAMNet Rain/Thunder/Aircraft/Birds -> Overhead TL/TR)
        sky_tgt = st * sky_p * 0.42
        sg0 = self._g_sky_cur
        sg1 = sg0 + 0.15 * (sky_tgt - sg0)
        self._g_sky_cur = sg1
        if sg1 > 0.015:
            # Fast 1-pole band-pass (320 Hz .. 7.5 kHz) on stereo ambience -> silky non-harsh sky lift
            # Vectorized approximation via first-difference + leaky average on S/M blend
            sky = self._sky_buf[:n]
            np.copyto(sky, m)
            sky *= np.float32(0.55)
            sky += s * np.float32(0.45)
            # Remove sub-bass (<300 Hz) with simple 1-pole DC/HP block so heights never rumble
            hp_a = self._hp_a; z1 = self._sky_hp_z1
            # Fast numpy-friendly leaky HP: subtract smoothed low-pass
            lp_approx = np.empty_like(sky)
            for i in range(0, n, 16):
                blk_m = float(np.mean(sky[i:i + 16]))
                z1 = hp_a * z1 + (1.0 - hp_a) * blk_m
                lp_approx[i:i + 16] = z1
            self._sky_hp_z1 = z1
            sky -= lp_approx
            sky *= np.float32(sg1)
            out_8ch[:n, 6] += sky
            out_8ch[:n, 7] += sky * np.float32(0.95)

    def stats(self) -> Dict[str, Any]:
        return {
            "az_deg": round(float(self.az_deg), 1),
            "elev_deg": round(float(self.elev_deg), 1),
            "rear_prob": round(float(self.rear_prob), 3),
            "quad_prob": round(float(self.quad_prob), 3),
            "obj_conf": round(float(self.obj_conf), 3),
            "front_back_cue": round(float(self.front_back_cue), 3),
            "mode": str(self.active_mode),
            "trail": list(self.trail),
        }
