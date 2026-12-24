"""
spatial_cinema_fx.py  (Live Looper Pro v2.0 — Phase D Master / v093:
Model 6 Psychoacoustic Cinema .1 Sub-Harmonic LFE + Model 7 Scene-Adaptive 8-Channel 6.1.2 FDN Room)
"""

import math
from typing import Any, Dict, Optional
import numpy as np
import spatial_native as _sn


class CinemaLFESubHarmonic:
    """Model 6: Phase-Locked Psychoacoustic Sub-Harmonic .1 LFE Synthesizer (28-65 Hz chest-punch)."""

    def __init__(self, sample_rate: int = 48000, max_block: int = 4096):
        self.sr = int(sample_rate)
        self.max_block = max(1024, int(max_block))
        self.use_native = bool(getattr(_sn, "HAS_PHASED_NATIVE", False))
        self._f_bp = float(min(0.6, 2.0 * math.sin(math.pi * 82.0 / float(self.sr))))
        self._q_bp = float(1.0 / 1.4)
        self._f_lp = float(min(0.85, 1.0 - math.exp(-2.0 * math.pi * 70.0 / float(self.sr))))
        self._atk = float(1.0 - math.exp(-1.0 / max(1.0, 0.008 * float(self.sr))))
        self._rel = float(1.0 - math.exp(-1.0 / max(1.0, 0.065 * float(self.sr))))
        self._params = np.zeros(7, dtype=np.float32)
        self._state = np.zeros(8, dtype=np.float32)
        self._state[6] = 1.0
        self._mono_buf = np.zeros(self.max_block, dtype=np.float32)
        self._drive_cur = 0.0
        self.active_drive = 0.0
        self.sub_harm_peak = 0.0

    def reset(self):
        self._state.fill(0.0); self._state[6] = 1.0
        self._drive_cur = 0.0; self.active_drive = 0.0; self.sub_harm_peak = 0.0

    def _ensure_cap(self, n: int):
        if n > self.max_block:
            self.max_block = n; self._mono_buf = np.zeros(n, dtype=np.float32)

    def _process_numpy(self, mono: np.ndarray, sub_out: np.ndarray, n: int):
        f_bp = float(self._params[0]); q_bp = float(self._params[1]); f_lp = float(self._params[2])
        atk = float(self._params[3]); rel = float(self._params[4])
        drv0 = float(self._params[5]); ddrv = (float(self._params[6]) - drv0) / float(n)
        bp_lp = float(self._state[0]); bp_bp = float(self._state[1])
        lp1 = float(self._state[2]); lp2 = float(self._state[3])
        env = float(self._state[4]); prev_x = float(self._state[5])
        sign = 1.0 if float(self._state[6]) >= 0.0 else -1.0
        drv = drv0
        for i in range(n):
            drv += ddrv
            x = float(mono[i])
            hp = x - bp_lp - q_bp * bp_bp
            bp_bp += f_bp * hp
            bp_lp += f_bp * bp_bp
            fund = bp_bp
            af = abs(fund)
            env += (atk if af > env else rel) * (af - env)
            if prev_x <= 0.0 and fund > 0.0:
                sign = -sign
            prev_x = fund
            raw_sub = sign * env * 1.45
            lp1 += f_lp * (raw_sub - lp1)
            lp2 += f_lp * (lp1 - lp2)
            sub_out[i] += np.float32(math.tanh(lp2 * drv * 1.35) * 0.78)
        self._state[0] = 0.0 if abs(bp_lp) < 1e-24 else bp_lp
        self._state[1] = 0.0 if abs(bp_bp) < 1e-24 else bp_bp
        self._state[2] = 0.0 if abs(lp1) < 1e-24 else lp1
        self._state[3] = 0.0 if abs(lp2) < 1e-24 else lp2
        self._state[4] = 0.0 if abs(env) < 1e-24 else env
        self._state[5] = 0.0 if abs(prev_x) < 1e-24 else prev_x
        self._state[6] = sign

    def process_add_sub(
        self,
        ear_8ch: np.ndarray,
        sub_out: np.ndarray,
        frames: int,
        amount: float = 0.45,
        sub_impact_prob: float = 0.0,
        speech_prob: float = 0.0,
    ):
        n = int(frames)
        amt = max(0.0, min(1.0, float(amount)))
        if n <= 0: return
        if amt < 1e-3 and self._drive_cur < 1e-4:
            self.active_drive = 0.0; self.sub_harm_peak = 0.0; return
        self._ensure_cap(n)
        speech_duck = max(0.25, 1.0 - 0.75 * max(0.0, min(1.0, float(speech_prob))))
        impact_boost = 0.45 + 1.15 * max(0.0, min(1.0, float(sub_impact_prob)))
        drv_tgt = amt * speech_duck * impact_boost
        drv1 = self._drive_cur + 0.25 * (drv_tgt - self._drive_cur)

        mono = self._mono_buf[:n]
        np.add(ear_8ch[:n, 0], ear_8ch[:n, 1], out=mono)
        np.multiply(mono, np.float32(0.5), out=mono)

        p = self._params
        p[0] = self._f_bp; p[1] = self._q_bp; p[2] = self._f_lp
        p[3] = self._atk;  p[4] = self._rel
        p[5] = self._drive_cur; p[6] = drv1

        if self.use_native and getattr(_sn, "HAS_PHASED_NATIVE", False) and sub_out.flags.c_contiguous and sub_out.dtype == np.float32:
            _sn.cinema_lfe_subharm(mono, sub_out, n, p, self._state)
        else:
            self._process_numpy(mono, sub_out, n)

        self._drive_cur = drv1
        self.active_drive = drv1
        self.sub_harm_peak = float(min(1.0, abs(float(self._state[3])) * drv1))

    def stats(self) -> Dict[str, Any]:
        return {
            "active_drive": round(float(self.active_drive), 3),
            "sub_harm_peak": round(float(self.sub_harm_peak), 3),
            "native_c99": bool(self.use_native and getattr(_sn, "HAS_PHASED_NATIVE", False)),
        }


_FDN8_PRIMES_48K = (1307, 1511, 1747, 1993, 2267, 2557, 2861, 3187)
_FDN8_CH_WEIGHTS = np.array([0.42, 0.42, 0.92, 0.92, 1.05, 1.05, 1.15, 1.15], dtype=np.float32)


class AdaptiveRoomFDN612:
    """Model 7: Scene-Adaptive 8-Channel 6.1.2 Virtual Cinema Room (Householder FDN)."""

    def __init__(self, sample_rate: int = 48000):
        self.sr = int(sample_rate)
        self.use_native = bool(getattr(_sn, "HAS_PHASED_NATIVE", False))
        scale = float(self.sr) / 48000.0
        self._delays = np.array([max(64, int(round(d * scale))) for d in _FDN8_PRIMES_48K], dtype=np.int32)
        self._stride = int(np.max(self._delays)) + 16
        self._ring = np.zeros((8, self._stride), dtype=np.float32)
        self._idx = np.zeros(8, dtype=np.int32)
        self._lp_z = np.zeros(8, dtype=np.float32)
        self._g_arr = np.full(8, 0.65, dtype=np.float32)
        self._b_arr = np.full(8, 0.35, dtype=np.float32)
        self._wet_cur = np.zeros(8, dtype=np.float32)
        self._wet_tgt = np.zeros(8, dtype=np.float32)
        self.scene_name = "CINEMA"; self.rt60_s = 0.55; self.wet_level = 0.0
        self._last_rt = -1.0; self._last_damp = -1.0
        self._update_decay(0.55, damp=0.35)

    def reset(self):
        self._ring.fill(0.0); self._idx.fill(0); self._lp_z.fill(0.0)
        self._wet_cur.fill(0.0); self._wet_tgt.fill(0.0)
        self.scene_name = "CINEMA"; self.rt60_s = 0.55; self.wet_level = 0.0

    def _update_decay(self, rt60_s: float, damp: float):
        rt = max(0.15, min(2.0, float(rt60_s)))
        b = max(0.05, min(0.85, float(damp)))
        if abs(rt - self._last_rt) < 0.004 and abs(b - self._last_damp) < 0.004:
            return
        self._last_rt = rt; self._last_damp = b
        for c in range(8):
            t_d = float(self._delays[c]) / float(self.sr)
            self._g_arr[c] = np.float32(min(0.96, 10.0 ** (-3.0 * t_d / rt)))
            self._b_arr[c] = np.float32(b)

    def _process_numpy(self, io_8ch: np.ndarray, n: int):
        stride = self._stride; ring = self._ring; delays = self._delays
        idx_a = self._idx; lp_z = self._lp_z; g_a = self._g_arr; b_a = self._b_arr
        inv_n = 1.0 / float(n)
        wet = self._wet_cur.astype(np.float64).copy()
        dwet = (self._wet_tgt.astype(np.float64) - wet) * inv_n
        y = np.zeros(8, dtype=np.float64); d = np.zeros(8, dtype=np.float64)
        for i in range(n):
            sum_d = 0.0
            for c in range(8):
                ic = int(idx_a[c]); yc = float(ring[c, ic]); y[c] = yc
                bc = float(b_a[c]); gc = float(g_a[c])
                dc = gc * (1.0 - bc) * yc + bc * float(lp_z[c])
                if abs(dc) < 1e-24: dc = 0.0
                lp_z[c] = np.float32(dc); d[c] = dc; sum_d += dc
            hh = 0.25 * sum_d
            for c in range(8):
                wet[c] += dwet[c]
                dry_in = float(io_8ch[i, c]); ic = int(idx_a[c])
                nv = d[c] - hh + dry_in * 0.35355339
                ring[c, ic] = np.float32(0.0 if abs(nv) < 1e-24 else nv)
                ni = ic + 1; idx_a[c] = ni if ni < int(delays[c]) else 0
                io_8ch[i, c] = np.float32(dry_in + wet[c] * y[c])

    def process_inplace(self, io_8ch: np.ndarray, frames: int, amount: float = 0.30, sem_priors: Optional[Dict[str, Any]] = None):
        n = int(frames); amt = max(0.0, min(1.0, float(amount)))
        if n <= 0: return
        if amt < 1e-3 and float(np.max(self._wet_cur)) < 1e-4:
            self.wet_level = 0.0; return
        sem = sem_priors or {}
        sp = max(0.0, min(1.0, float(sem.get("speech_prob", 0.0))))
        sky = max(0.0, min(1.0, float(sem.get("sky_prob", 0.0))))
        ring = max(0.0, min(1.0, float(sem.get("ring_prob", 0.0))))
        if sp >= 0.55 and sky < 0.45:
            self.scene_name = "STUDIO"; rt_tgt = 0.22; damp_tgt = 0.55; scene_wet = 0.45
        elif sky >= 0.45:
            self.scene_name = "SKY DOME"; rt_tgt = 1.10; damp_tgt = 0.28; scene_wet = 1.15
        elif ring >= 0.50:
            self.scene_name = "HALL"; rt_tgt = 0.92; damp_tgt = 0.34; scene_wet = 1.05
        else:
            self.scene_name = "CINEMA"; rt_tgt = 0.55; damp_tgt = 0.40; scene_wet = 0.85

        self.rt60_s = 0.94 * self.rt60_s + 0.06 * rt_tgt
        self._update_decay(self.rt60_s, damp=damp_tgt)
        base_wet = amt * scene_wet * 0.22 * (1.0 - 0.55 * sp)
        np.multiply(_FDN8_CH_WEIGHTS, np.float32(base_wet), out=self._wet_tgt)
        if self.scene_name == "SKY DOME":
            self._wet_tgt[6] *= np.float32(1.22); self._wet_tgt[7] *= np.float32(1.22)
        self._wet_tgt[:] = self._wet_cur + np.float32(0.25) * (self._wet_tgt - self._wet_cur)

        if self.use_native and getattr(_sn, "HAS_PHASED_NATIVE", False) and io_8ch.flags.c_contiguous and io_8ch.dtype == np.float32:
            _sn.adaptive_fdn8_612(
                io_8ch, n, self._ring, self._stride, self._delays, self._idx,
                self._lp_z, self._g_arr, self._b_arr, self._wet_cur, self._wet_tgt,
            )
        else:
            self._process_numpy(io_8ch, n)

        np.copyto(self._wet_cur, self._wet_tgt)
        self.wet_level = float(np.mean(self._wet_cur))

    def stats(self) -> Dict[str, Any]:
        return {
            "scene": str(self.scene_name),
            "rt60_s": round(float(self.rt60_s), 2),
            "wet_level": round(float(self.wet_level), 3),
            "native_c99": bool(self.use_native and getattr(_sn, "HAS_PHASED_NATIVE", False)),
        }
