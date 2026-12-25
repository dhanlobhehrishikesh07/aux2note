"""
drift_sync.py  (PLAN_612 Phase P03a + v089 Self-Healing Anti-Windup DLL/PI)

Two-clock drift estimator and synchronization controller (Realtek 6ch master +
USB dongle 2ch slave, and 3rd-clock Live PC capture). No audio I/O, zero heap
allocation in callbacks, no locks.
"""

import math
from typing import Dict, Optional

STATE_ACQUIRE = "ACQUIRE"
STATE_LOCKED = "LOCKED"
STATE_HOLD = "HOLD"
STATE_LOST = "LOST"

MAX_RATIO_DELTA = 0.0020          # +-2000 ppm hard ratio clamp
DEFAULT_MAX_SLEW_PER_S = 2.5e-4   # 250 ppm/s in LOCKED (< 0.45 cent/s)
ACQUIRE_MAX_SLEW_PER_S = 2.0e-3   # 2000 ppm/s during fast ACQUIRE


class ClockDLL:
    """Critically damped 2nd-order DLL estimating true sample rate (Hz) anchored to perf_counter."""

    def __init__(self, nominal_sr: float = 48000.0, bw_acquire_hz: float = 0.40, bw_track_hz: float = 0.06):
        self.nominal_sr = float(nominal_sr)
        self.bw_acquire_hz = float(bw_acquire_hz)
        self.bw_track_hz = float(bw_track_hz)
        self.reset()

    def reset(self):
        self.initialized = False
        self.t_est = self.t_last_raw = self.dac_offset_s = self.ppm = self._elapsed_s = 0.0
        self.period_est = 1.0 / self.nominal_sr
        self.sample_count = self.cb_count = self.last_frames = 0
        self.dac_offset_valid = False
        self.rate_hz = self.nominal_sr
        self.overrun_skips = 0

    def reanchor(self, perf_t: float):
        """Snap phase estimate to wall-clock without disturbing learned period/rate."""
        if self.initialized and math.isfinite(perf_t) and perf_t > 0.0:
            self.t_est = float(perf_t)
            self.t_last_raw = float(perf_t)

    def update(self, perf_t: float, frames: int, dac_minus_cur: float = float("nan")) -> float:
        n = int(frames)
        if n <= 0 or not math.isfinite(perf_t):
            return self.rate_hz
        if math.isfinite(dac_minus_cur) and 0.0 < dac_minus_cur < 0.5:
            if not self.dac_offset_valid:
                self.dac_offset_s = float(dac_minus_cur); self.dac_offset_valid = True
            else:
                self.dac_offset_s += 0.05 * (float(dac_minus_cur) - self.dac_offset_s)
        if not self.initialized:
            self.initialized = True; self.t_est = self.t_last_raw = float(perf_t)
            self.period_est = 1.0 / self.nominal_sr; self.sample_count = n; self.cb_count = 1; self.last_frames = n
            self.rate_hz = self.nominal_sr; self.ppm = self._elapsed_s = 0.0
            return self.rate_hz
        dt_raw = float(perf_t) - self.t_last_raw; self.t_last_raw = float(perf_t); dt_nom = float(n) / self.nominal_sr
        # v095 Overrun-Immune Gate: reject callback overrun spikes (> max(11 ms, 1.9x dt_nom))
        # from corrupting `period_est` / `rate_hz`
        stall_gap = max(0.050, 8.0 * dt_nom)
        overrun_gap = max(0.011, 1.90 * dt_nom)
        if dt_raw <= 0.0 or dt_raw > stall_gap or (self.cb_count >= 12 and (dt_raw > overrun_gap or dt_raw < 0.25 * dt_nom)):
            self.t_est = float(perf_t); self.sample_count += n; self.cb_count += 1; self.last_frames = n
            self.overrun_skips = getattr(self, "overrun_skips", 0) + 1
            return self.rate_hz
        self._elapsed_s += dt_nom
        t_pred = self.t_est + float(self.last_frames) * self.period_est
        err = float(perf_t) - t_pred
        reanchor_cap = max(0.025, 4.5 * dt_nom)
        if abs(err) > reanchor_cap:
            self.t_est = float(perf_t); self.sample_count += n; self.cb_count += 1; self.last_frames = n
            return self.rate_hz
        err_cap = max(0.012, 2.5 * dt_nom)
        if err > err_cap: err = err_cap
        elif err < -err_cap: err = -err_cap
        p_err_cap = max(0.004, 0.85 * dt_nom)
        p_err = p_err_cap if err > p_err_cap else (-p_err_cap if err < -p_err_cap else err)
        bw = self.bw_acquire_hz if self._elapsed_s < 4.0 else self.bw_track_hz
        w = 2.0 * math.pi * bw * dt_nom
        b = min(0.85, 1.41421356237 * w); c = min(0.40, w * w)
        self.t_est = t_pred + b * err
        self.period_est += (c / float(max(1, self.last_frames))) * p_err
        p_nom = 1.0 / self.nominal_sr
        self.period_est = max(p_nom * (1.0 - 0.0025), min(p_nom * (1.0 + 0.0025), self.period_est))
        self.rate_hz = 1.0 / self.period_est
        self.ppm = (self.rate_hz - self.nominal_sr) / self.nominal_sr * 1e6
        self.sample_count += n; self.cb_count += 1; self.last_frames = n
        return self.rate_hz


class DriftEstimator:
    """Two-clock DLL + critically damped presentation-time PI synchronization controller."""

    def __init__(self, nominal_sr=48000.0, target_ms=20.0, initial_ratio=1.0, lock_err_ms=0.5, lock_hold_s=0.75, stall_timeout_s=3.5):
        self.nominal_sr = float(nominal_sr); self.target_ms = float(target_ms)
        self.target_frames = float(target_ms) * self.nominal_sr / 1000.0
        self.initial_ratio = float(initial_ratio); self.lock_err_ms = float(lock_err_ms)
        self.lock_hold_s = float(lock_hold_s); self.stall_timeout_s = float(stall_timeout_s)
        self.master_dll = ClockDLL(nominal_sr=nominal_sr); self.usb_dll = ClockDLL(nominal_sr=nominal_sr)
        self.reset(initial_ratio=initial_ratio)

    def reset(self, initial_ratio: Optional[float] = None):
        if initial_ratio is not None and math.isfinite(initial_ratio):
            self.initial_ratio = max(1.0 - MAX_RATIO_DELTA, min(1.0 + MAX_RATIO_DELTA, float(initial_ratio)))
        self.master_dll.reset(); self.usb_dll.reset()
        self.state = STATE_ACQUIRE
        self.ratio = self.ratio_ff = self.ratio_ema = float(self.initial_ratio)
        self.align_err_ms = self._err_filt_ms = self._pi_int = 0.0
        self._lock_timer_s = self._hold_timer_s = self._last_master_perf = self._last_usb_perf = self._usb_r = 0.0
        self._master_w = self.xruns = self.sat_recoveries = 0; self._sat_timer_s = 0.0; self.enabled = True

    def _recover_after_xrun(self, usb_perf_t: Optional[float] = None):
        """v089: Re-anchor DLLs & clear PI windup after ring recenter so +89 ms phantom error cannot stick."""
        if self._last_master_perf > 0.0:
            self.master_dll.reanchor(self._last_master_perf)
        u_t = usb_perf_t if (usb_perf_t is not None and math.isfinite(usb_perf_t) and usb_perf_t > 0.0) else self._last_usb_perf
        if u_t > 0.0:
            self.usb_dll.reanchor(u_t)
        self._err_filt_ms = 0.0
        self.align_err_ms = 0.0
        self._pi_int *= 0.25
        ff = max(1.0 - MAX_RATIO_DELTA, min(1.0 + MAX_RATIO_DELTA, self.ratio_ff))
        self.ratio = ff + self._pi_int
        self.ratio_ema = 0.5 * self.ratio_ema + 0.5 * self.ratio

    def on_master_callback(self, perf_t, frames, write_index, dac_minus_cur=float("nan"), status_flag=0):
        self._last_master_perf = float(perf_t); self._master_w = int(write_index)
        if status_flag: self.xruns += 1
        self.master_dll.update(perf_t, frames, dac_minus_cur=dac_minus_cur)

    def on_usb_callback(self, perf_t, frames, write_index, read_pos, dac_minus_cur=float("nan"), status_flag=0, xrun_event=False):
        t = float(perf_t); n = int(frames); dt = float(n) / self.nominal_sr if n > 0 else 0.005333
        self._last_usb_perf = t; self._usb_r = float(read_pos)
        if not self.enabled:
            self.ratio = self.ratio_ema = 1.0; return 1.0
        if status_flag or xrun_event:
            self.xruns += 1; self.state = STATE_ACQUIRE; self._lock_timer_s = self._hold_timer_s = 0.0
            if xrun_event:
                self._recover_after_xrun(usb_perf_t=t)
        self.usb_dll.update(t, n, dac_minus_cur=dac_minus_cur)
        if self._last_master_perf > 0.0 and (t - self._last_master_perf) > self.stall_timeout_s:
            self.state = STATE_LOST; self._lock_timer_s = 0.0; return self.ratio

        raw_fill = float(write_index) - float(read_pos)
        if self._last_master_perf > 0.0 and self.master_dll.initialized:
            dt_raw_pair = t - self._last_master_perf
            if dt_raw_pair < -0.15 or dt_raw_pair > 0.30:
                self.state = STATE_HOLD; self._hold_timer_s += dt; self._lock_timer_s = 0.0; return self.ratio
            dt_dll = self.usb_dll.t_est - self.master_dll.t_est
            if abs(dt_dll - dt_raw_pair) > 0.025:
                self.usb_dll.reanchor(t)
                self.master_dll.reanchor(self._last_master_perf)
                dt_dll = dt_raw_pair
            dt_est = max(-0.04, min(0.04, dt_dll))
            pred_fill = raw_fill + dt_est * self.master_dll.rate_hz
        else:
            pred_fill = raw_fill

        err_ms = ((pred_fill - self.target_frames) / self.nominal_sr) * 1000.0
        tau_s = 0.04 if self.state == STATE_ACQUIRE else 0.12
        self._err_filt_ms += min(1.0, dt / max(tau_s, dt)) * (err_ms - self._err_filt_ms)
        self.align_err_ms = self._err_filt_ms

        if self.master_dll.cb_count >= 12 and self.usb_dll.cb_count >= 12:
            ff = self.master_dll.rate_hz / max(1.0, self.usb_dll.rate_hz)
            ff = max(1.0 - MAX_RATIO_DELTA, min(1.0 + MAX_RATIO_DELTA, ff))
            blend = 0.06 if self.state == STATE_ACQUIRE else 0.015
            old_ff = self.ratio_ff; new_ff = old_ff + blend * (ff - old_ff)
            self.ratio_ff = new_ff; self._pi_int -= (new_ff - old_ff)

        err_s = self._err_filt_ms * 1e-3
        omega = 0.90 if self.state == STATE_ACQUIRE else 0.30
        max_slew = (ACQUIRE_MAX_SLEW_PER_S if self.state == STATE_ACQUIRE else DEFAULT_MAX_SLEW_PER_S) * dt
        p_term = 2.0 * omega * err_s
        unclamped = self.ratio_ff + p_term + self._pi_int
        lo_r, hi_r = 1.0 - MAX_RATIO_DELTA, 1.0 + MAX_RATIO_DELTA
        di = (omega * omega) * err_s * dt
        if not ((unclamped >= hi_r and di > 0.0) or (unclamped <= lo_r and di < 0.0)):
            self._pi_int = max(-MAX_RATIO_DELTA, min(MAX_RATIO_DELTA, self._pi_int + di))
        target_ratio = max(lo_r, min(hi_r, self.ratio_ff + p_term + self._pi_int))
        dr = max(-max_slew, min(max_slew, target_ratio - self.ratio))
        self.ratio += dr; self.ratio_ema += 0.03 * (self.ratio - self.ratio_ema)

        # v095 Saturation Auto-Recovery Watchdog: never stay permanently pinned at +-2000 ppm!
        if abs(self.ratio - 1.0) >= 0.96 * MAX_RATIO_DELTA:
            self._sat_timer_s += dt
            if self._sat_timer_s >= 2.5:
                self._sat_timer_s = 0.0
                self.sat_recoveries += 1
                self.master_dll.reanchor(self._last_master_perf)
                self.usb_dll.reanchor(t)
                self.master_dll.period_est = 1.0 / self.nominal_sr
                self.master_dll.rate_hz = self.nominal_sr
                self.master_dll.ppm = 0.0
                self.ratio_ff = 0.5 * (self.ratio_ff + 1.0)
                self._pi_int *= 0.20
                self.ratio = max(lo_r, min(hi_r, self.ratio_ff + self._pi_int))
                self.ratio_ema = self.ratio
                self._err_filt_ms *= 0.25
        else:
            self._sat_timer_s = max(0.0, self._sat_timer_s - 2.0 * dt)

        if self.state in (STATE_HOLD, STATE_LOST):
            self._hold_timer_s = self._lock_timer_s = 0.0; self.state = STATE_ACQUIRE
        if abs(self.align_err_ms) <= self.lock_err_ms:
            self._lock_timer_s += dt
            if self.state == STATE_ACQUIRE and self._lock_timer_s >= self.lock_hold_s:
                self.state = STATE_LOCKED
        else:
            if self.state == STATE_LOCKED and abs(self.align_err_ms) > max(2.0, self.lock_err_ms * 4.0):
                self.state = STATE_ACQUIRE; self._lock_timer_s = 0.0
            elif self.state == STATE_ACQUIRE:
                self._lock_timer_s = 0.0
        return self.ratio

    def notify_xrun(self, perf_t: Optional[float] = None):
        self.xruns += 1; self.state = STATE_ACQUIRE; self._lock_timer_s = 0.0
        self._recover_after_xrun(usb_perf_t=perf_t)

    def notify_lost(self):
        self.state = STATE_LOST; self._lock_timer_s = 0.0

    def check_watchdog(self, now_perf: float) -> str:
        if self._last_usb_perf > 0.0 and (now_perf - self._last_usb_perf) > self.stall_timeout_s:
            self.state = STATE_LOST
        return self.state

    def stats(self) -> Dict[str, object]:
        r = max(0.5, float(self.ratio_ema)); usb_rel_ppm = (1.0 / r - 1.0) * 1e6
        return {
            "state": str(self.state), "ratio": float(r), "ratio_ff": float(self.ratio_ff),
            "ppm": float(usb_rel_ppm), "ms_per_min": float(usb_rel_ppm * 0.06),
            "align_err_ms": float(self.align_err_ms), "master_ppm": float(self.master_dll.ppm),
            "usb_ppm": float(self.usb_dll.ppm), "xruns": int(self.xruns),
        }


def simulate_two_clocks(
    duration_s=60.0, usb_ppm=150.0, master_ppm=0.0, sr=48000.0, block_master=256, block_usb=256,
    target_ms=20.0, jitter_ms=0.5, wander_ppm=0.0, wander_period_s=120.0, burst_at_s=None,
    burst_delay_ms=8.0, zero_dac_timestamps=False, drop_usb_blocks=(), initial_ratio=1.0,
    enable_correction=True, seed=42, master_stall_at_s=None, master_stall_ms=0.0,
):
    import numpy as np
    rng = np.random.default_rng(seed)
    est = DriftEstimator(nominal_sr=sr, target_ms=target_ms, initial_ratio=initial_ratio)
    est.enabled = bool(enable_correction)
    target_frames = target_ms * sr / 1000.0
    w = int(round(target_frames)); r = 0.0; t_m = t_m_last = 0.0; t_u = 0.001; usb_cb = 0
    drop_set = set(drop_usb_blocks)
    lock_time_s = None; sq_err_sum = max_err_after_10s = 0.0; sq_err_cnt = underruns = overruns = 0
    cap_frames = max(target_frames * 6.0, 4096.0); f_m_true = sr * (1.0 + master_ppm * 1e-6)
    stall_done = False
    while min(t_m, t_u) < duration_s:
        if t_m <= t_u:
            if (not stall_done) and master_stall_at_s is not None and master_stall_ms > 0.0 and t_m >= master_stall_at_s:
                stall_done = True
                t_m += master_stall_ms * 1e-3
                continue
            t_now = t_m; jit = float(rng.uniform(-jitter_ms, jitter_ms)) * 1e-3 if jitter_ms > 0 else 0.0
            w += block_master; t_m_last = t_now
            est.on_master_callback(max(0.0, t_now + jit), block_master, w, dac_minus_cur=0.0 if zero_dac_timestamps else 0.010)
            t_m += block_master / f_m_true
        else:
            t_now = t_u; jit = float(rng.uniform(-jitter_ms, jitter_ms)) * 1e-3 if jitter_ms > 0 else 0.0
            if burst_at_s is not None and abs(t_now - burst_at_s) < (block_usb / sr): jit += burst_delay_ms * 1e-3
            if usb_cb in drop_set:
                usb_cb += 1; t_u += block_usb / (sr * (1.0 + usb_ppm * 1e-6)); continue
            avail = float(w) - r; xrun = False
            if avail < block_usb * 1.05:
                underruns += 1; r = float(w) - target_frames; xrun = True
            elif avail > cap_frames - block_usb:
                overruns += 1; r = float(w) - target_frames; xrun = True
            ratio = est.on_usb_callback(max(0.0, t_now + jit), block_usb, w, r, dac_minus_cur=0.0 if zero_dac_timestamps else 0.018, xrun_event=xrun)
            true_fill = float(w) - r + (t_now - t_m_last) * f_m_true
            if not xrun: r += block_usb * ratio
            true_err_ms = (true_fill - target_frames) / sr * 1000.0
            if lock_time_s is None and est.state == STATE_LOCKED: lock_time_s = t_now
            if t_now >= 10.0:
                ae = abs(true_err_ms)
                if ae > max_err_after_10s: max_err_after_10s = ae
                sq_err_sum += true_err_ms * true_err_ms; sq_err_cnt += 1
            usb_cb += 1
            ppm_now = usb_ppm + (wander_ppm * math.sin(2.0 * math.pi * t_now / max(1.0, wander_period_s)) if wander_ppm != 0.0 else 0.0)
            t_u += block_usb / (sr * (1.0 + ppm_now * 1e-6))
    return {
        "lock_time_s": lock_time_s, "final_state": est.state, "max_err_after_10s_ms": float(max_err_after_10s),
        "rms_err_after_10s_ms": float(math.sqrt(sq_err_sum / max(1, sq_err_cnt))),
        "underruns": underruns, "overruns": overruns, "xruns": underruns + overruns, "stats": est.stats(),
    }
