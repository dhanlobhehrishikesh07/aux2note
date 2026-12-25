"""ai_worker.py (Phase B Pro / v090: Zero-Click Threaded DSP + True Per-Bin Dereverb + ONNX Worker)"""
import ctypes, math, multiprocessing as mp
from multiprocessing import shared_memory
import os, platform, threading, time
from typing import Any, Dict, Optional
import numpy as np
from scipy import fft as sp_fft
import ai_model_registry as reg
import spatial_native as _sn

_HDR_LEN = 20; _HDR_BYTES = _HDR_LEN * 8; _ERR_BYTES = 256; _DATA_OFFSET = _HDR_BYTES + _ERR_BYTES; _RING_CAP = 16384


def _set_pid_below_normal_windows(pid: int):
    if platform.system().lower() != "windows" or not pid: return
    try:
        k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        h = k32.OpenProcess(0x0200, False, int(pid))
        if h:
            try: k32.SetPriorityClass(h, 0x00004000)
            finally: k32.CloseHandle(h)
    except Exception: pass


def _set_current_thread_normal_windows():
    if platform.system().lower() != "windows": return
    try:
        k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        h = k32.GetCurrentThread()
        k32.SetThreadPriority(h, 0)  # THREAD_PRIORITY_NORMAL (prevents UI redraw starvation -> fb=0)
    except Exception: pass


def _apply_worker_os_limits(affinity_cores, low_priority: bool = True):
    sys_name = platform.system().lower()
    if sys_name == "windows":
        try:
            k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            h = k32.GetCurrentProcess()
            if low_priority: k32.SetPriorityClass(h, 0x00004000)
            if affinity_cores:
                mask = 0
                for c in affinity_cores:
                    if 0 <= int(c) < 64: mask |= (1 << int(c))
                if mask: k32.SetProcessAffinityMask(h, ctypes.c_size_t(mask))
        except Exception: pass
    else:
        try:
            if low_priority: os.nice(10)
        except Exception: pass
        try:
            if affinity_cores and hasattr(os, "sched_setaffinity"):
                avail = os.sched_getaffinity(0)
                valid = {int(c) for c in affinity_cores if int(c) in avail}
                if valid: os.sched_setaffinity(0, valid)
        except Exception: pass


def _win_timer_period(enable: bool):
    if platform.system().lower() != "windows": return
    try:
        winmm = ctypes.windll.winmm  # type: ignore[attr-defined]
        if enable: winmm.timeBeginPeriod(1)
        else: winmm.timeEndPeriod(1)
    except Exception: pass


class _SpectralVocalDereverb:
    """v090 fallback broadband tail gate for external ONNX separators (gentle, preserves dry onset)."""
    def __init__(self, sample_rate: int = 48000):
        self.sr = int(sample_rate); self._env_fast = 0.0; self._env_peak = 0.0; self._gain_s = 1.0

    def reset(self): self._env_fast = 0.0; self._env_peak = 0.0; self._gain_s = 1.0

    def process_inplace(self, voc_2ch: np.ndarray, n: int, amount: float):
        amt = max(0.0, min(1.0, float(amount)))
        if n <= 0 or amt < 1e-3: return
        rms = float(np.sqrt(np.mean(voc_2ch[:n] * voc_2ch[:n])))
        self._env_fast = 0.55 * self._env_fast + 0.45 * rms
        self._env_peak = max(self._env_fast, 0.985 * self._env_peak)
        ratio = self._env_fast / (self._env_peak + 1e-6)
        # Only attenuate decaying tails well below peak envelope (never dims dry vocal)
        if ratio >= 0.72:
            tgt_g = 1.0
        else:
            tgt_g = max(1.0 - 0.75 * amt, (ratio / 0.72) ** (1.0 + amt))
        g0 = self._gain_s; g1 = g0 + (0.45 if tgt_g > g0 else 0.22) * (tgt_g - g0); self._gain_s = g1
        if abs(g1 - 1.0) > 1e-4 or abs(g0 - 1.0) > 1e-4:
            voc_2ch[:n] *= np.linspace(g0, g1, n, dtype=np.float32)[:, None]


class CausalDspSeparator:
    """v090 Zero-Coloration Causal STFT 2-Stem/4-Stem Separator + Per-Bin Late-Reverb Dereverb (Model 4)."""
    N_FFT = 512; HOP = 128; N_BINS = N_FFT // 2 + 1

    def __init__(self, sample_rate: int = 48000, stems: int = 2):
        self.sr = int(sample_rate); self.stems = 4 if int(stems) >= 4 else 2
        n_idx = np.arange(self.N_FFT, dtype=np.float32)
        self._win = (np.sin(np.pi * n_idx / float(self.N_FFT)) ** 2 / math.sqrt(1.5)).astype(np.float32)
        freqs = np.fft.rfftfreq(self.N_FFT, d=1.0 / self.sr).astype(np.float32)
        self._w_voc = (np.clip((freqs - 150.0) / 140.0, 0.0, 1.0) * np.clip((5800.0 - freqs) / 2200.0, 0.0, 1.0)).astype(np.float32)
        self._w_bass = np.clip((165.0 - freqs) / 55.0, 0.0, 1.0).astype(np.float32)
        self._w_drum = np.clip((freqs - 90.0) / 120.0, 0.0, 1.0).astype(np.float32)
        self._frame_in = np.zeros((self.N_FFT, 2), dtype=np.float32); self._win_in = np.zeros((2, self.N_FFT), dtype=np.float32)
        self._ola = np.zeros((self.N_FFT, 8), dtype=np.float32)
        self._p_ll = np.zeros(self.N_BINS, dtype=np.float32); self._p_rr = np.zeros(self.N_BINS, dtype=np.float32); self._p_lr = np.zeros(self.N_BINS, dtype=np.float32)
        self._e_fast = np.zeros(self.N_BINS, dtype=np.float32); self._e_slow = np.zeros(self.N_BINS, dtype=np.float32)
        self._hpr_ring = np.zeros((7, self.N_BINS), dtype=np.float32)
        self._hpr_idx_arr = np.zeros(1, dtype=np.int32)
        self.use_native = bool(getattr(_sn, "HAS_V95_NATIVE", False))
        # v090 Model 4 per-bin causal late-reverb suppressor state (tau ~ 160 ms @ 48k/128)
        self._v_env_decay = np.zeros(self.N_BINS, dtype=np.float32)
        self._v_derev_g = np.ones(self.N_BINS, dtype=np.float32)
        self._v_decay_coeff = np.float32(math.exp(-float(self.HOP) / (0.160 * float(self.sr))))
        self._Y = np.zeros((8, self.N_BINS), dtype=np.complex64)
        self._in_fifo = np.zeros((4096, 2), dtype=np.float32); self._out_fifo = np.zeros((4096, 8), dtype=np.float32)
        self._in_len = 0; self._out_len = self.HOP

    @property
    def algo_latency_samples(self) -> int: return self.N_FFT

    def reset(self):
        self._frame_in.fill(0.0); self._ola.fill(0.0); self._p_ll.fill(0.0); self._p_rr.fill(0.0); self._p_lr.fill(0.0)
        self._e_fast.fill(0.0); self._e_slow.fill(0.0); self._hpr_ring.fill(0.0); self._hpr_idx_arr[0] = 0; self._in_fifo.fill(0.0); self._out_fifo.fill(0.0)
        self._v_env_decay.fill(0.0); self._v_derev_g.fill(1.0)
        self._in_len = 0; self._out_len = self.HOP

    def _process_hop(self, dereverb: float = 0.0):
        np.multiply(self._frame_in[:, 0], self._win, out=self._win_in[0]); np.multiply(self._frame_in[:, 1], self._win, out=self._win_in[1])
        X = sp_fft.rfft(self._win_in, axis=1)
        Y = self._Y
        if self.use_native and getattr(_sn, "HAS_V95_NATIVE", False):
            Xc = X if (X.dtype == np.complex64 and X.flags.c_contiguous) else np.ascontiguousarray(X, dtype=np.complex64)
            _sn.causal_sep_mask(
                Xc, self.N_BINS, self.stems, float(dereverb), float(self._v_decay_coeff),
                self._w_voc, self._w_bass, self._w_drum,
                self._p_ll, self._p_rr, self._p_lr, self._e_fast, self._e_slow,
                self._v_env_decay, self._v_derev_g, self._hpr_ring, self._hpr_idx_arr, Y,
            )
        else:
            L, R = X[0], X[1]
            ll = (L.real * L.real + L.imag * L.imag).astype(np.float32, copy=False)
            rr = (R.real * R.real + R.imag * R.imag).astype(np.float32, copy=False)
            lr = (L.real * R.real + L.imag * R.imag).astype(np.float32, copy=False)
            a = np.float32(0.18); oma = np.float32(1.0) - a
            self._p_ll = oma * self._p_ll + a * ll; self._p_rr = oma * self._p_rr + a * rr; self._p_lr = oma * self._p_lr + a * lr
            eps = np.float32(1e-12); den = np.sqrt(np.maximum(self._p_ll * self._p_rr, np.float32(0.0))) + eps
            phi_pos = np.clip(self._p_lr / den, np.float32(0.0), np.float32(1.0))
            abs_psi = np.abs((self._p_rr - self._p_ll) / (self._p_ll + self._p_rr + eps))
            mag = np.sqrt(np.float32(0.5) * (self._p_ll + self._p_rr) + eps)
            self._e_fast = np.float32(0.60) * self._e_fast + np.float32(0.40) * mag; self._e_slow = np.float32(0.95) * self._e_slow + np.float32(0.05) * mag
            trans = np.clip(((self._e_fast - self._e_slow) / (self._e_fast + np.float32(1e-7))) * np.float32(2.2), np.float32(0.0), np.float32(1.0))
            m_voc = np.clip(phi_pos * phi_pos * np.power(np.maximum(np.float32(0.0), np.float32(1.0) - abs_psi), np.float32(1.8)) * self._w_voc * (np.float32(1.0) - np.float32(0.65) * trans), np.float32(0.0), np.float32(1.0))
            M = np.float32(0.5) * (L + R); V = m_voc * M; rem_l = L - V; rem_r = R - V

            amt = float(max(0.0, min(1.0, dereverb)))
            v_mag = np.sqrt((V.real * V.real + V.imag * V.imag) + eps).astype(np.float32, copy=False)
            self._v_env_decay = np.maximum(v_mag, self._v_env_decay * self._v_decay_coeff)
            if amt > 1e-3:
                env_ratio = v_mag / (self._v_env_decay + np.float32(1e-6))
                tail_w = np.clip((np.float32(0.72) - env_ratio) / np.float32(0.45), np.float32(0.0), np.float32(1.0))
                diff_boost = np.float32(0.55) + np.float32(0.45) * (np.float32(1.0) - phi_pos)
                g_floor = np.float32(1.0 - 0.80 * amt)
                tgt = np.clip(np.float32(1.0) - np.float32(amt) * np.float32(0.95) * tail_w * diff_boost, g_floor, np.float32(1.0))
                alpha_g = np.where(tgt > self._v_derev_g, np.float32(0.60), np.float32(0.24)).astype(np.float32, copy=False)
                self._v_derev_g = self._v_derev_g + alpha_g * (tgt - self._v_derev_g)
                V = V * self._v_derev_g
            else:
                self._v_derev_g.fill(1.0)

            Y[0] = V; Y[1] = V
            if self.stems == 2:
                Y[2] = rem_l; Y[3] = rem_r; Y[4].fill(0.0); Y[5].fill(0.0); Y[6].fill(0.0); Y[7].fill(0.0)
            else:
                hidx = int(self._hpr_idx_arr[0]) % 7
                self._hpr_ring[hidx] = mag
                self._hpr_idx_arr[0] = (hidx + 1) % 7
                h_est = np.median(self._hpr_ring, axis=0).astype(np.float32, copy=False)
                p_est = np.empty_like(mag)
                p_est[0] = mag[0]; p_est[1] = mag[1]; p_est[-2] = mag[-2]; p_est[-1] = mag[-1]
                p_est[2:-2] = (
                    np.float32(0.15) * mag[:-4] + np.float32(0.22) * mag[1:-3] + np.float32(0.26) * mag[2:-2]
                    + np.float32(0.22) * mag[3:-1] + np.float32(0.15) * mag[4:]
                )
                hp_p = np.power(p_est + np.float32(1e-7), np.float32(1.6))
                hh_p = np.power(h_est + np.float32(1e-7), np.float32(1.6))
                wiener_perc = hp_p / (hp_p + hh_p + np.float32(1e-12))
                perc_hpr = np.clip(np.float32(0.55) * trans + np.float32(0.45) * trans * wiener_perc * np.float32(1.6), np.float32(0.0), np.float32(1.0))
                b_l = self._w_bass * rem_l; b_r = self._w_bass * rem_r; rem2_l = rem_l - b_l; rem2_r = rem_r - b_r
                d_l = perc_hpr * self._w_drum * rem2_l; d_r = perc_hpr * self._w_drum * rem2_r
                Y[2] = rem2_l - d_l; Y[3] = rem2_r - d_r; Y[4] = d_l; Y[5] = d_r; Y[6] = b_l; Y[7] = b_r
        yt = sp_fft.irfft(Y, n=self.N_FFT, axis=1); yt *= self._win[None, :]; self._ola += yt.T

    def process_block(self, stereo_in: np.ndarray, out_8ch: np.ndarray, n: int, dereverb: float = 0.0):
        if n <= 0: return
        if self._in_len + n > self._in_fifo.shape[0]:
            cap = max(self._in_len + n + 1024, self._in_fifo.shape[0] * 2)
            ni = np.zeros((cap, 2), dtype=np.float32); ni[:self._in_len] = self._in_fifo[:self._in_len]; self._in_fifo = ni
            no = np.zeros((cap, 8), dtype=np.float32); no[:self._out_len] = self._out_fifo[:self._out_len]; self._out_fifo = no
        np.copyto(self._in_fifo[self._in_len:self._in_len + n], stereo_in[:n, :2]); self._in_len += n
        hop = self.HOP; in_pos = 0; out_len = self._out_len
        while (self._in_len - in_pos) >= hop:
            np.copyto(self._frame_in[:-hop], self._frame_in[hop:]); np.copyto(self._frame_in[-hop:], self._in_fifo[in_pos:in_pos + hop]); in_pos += hop
            self._process_hop(dereverb=dereverb); np.copyto(self._out_fifo[out_len:out_len + hop], self._ola[:hop])
            self._ola[:-hop] = self._ola[hop:]; self._ola[-hop:] = 0.0; out_len += hop
        rem_in = self._in_len - in_pos
        if in_pos > 0 and rem_in > 0: self._in_fifo[:rem_in] = self._in_fifo[in_pos:self._in_len]
        self._in_len = rem_in
        if out_len >= n:
            np.copyto(out_8ch[:n], self._out_fifo[:n]); rem_out = out_len - n
            if rem_out > 0: self._out_fifo[:rem_out] = self._out_fifo[n:out_len]
            self._out_len = rem_out
        else:
            if out_len > 0: np.copyto(out_8ch[:out_len], self._out_fifo[:out_len])
            out_8ch[out_len:n] = 0.0; self._out_len = 0


class _OnnxCausalSeparator:
    def __init__(self, sess, spec: Dict[str, Any], sample_rate: int):
        self.sess = sess; self.spec = spec; self.sr = int(sample_rate)
        self.stems = int(spec.get("stems", 2)); self.hop = int(spec.get("hop_samples", 512))
        self._algo_lat = int(spec.get("algo_latency_samples", self.hop)); self._in_name = sess.get_inputs()[0].name
        self._states: Dict[str, np.ndarray] = {}
        for inp in sess.get_inputs()[1:]:
            self._states[inp.name] = np.zeros([1 if (d is None or isinstance(d, str)) else int(d) for d in inp.shape], dtype=np.float32)
        self._derev = _SpectralVocalDereverb(sample_rate=self.sr)

    @property
    def algo_latency_samples(self) -> int: return self._algo_lat

    def reset(self):
        for arr in self._states.values(): arr.fill(0.0)
        self._derev.reset()

    def process_block(self, stereo_in: np.ndarray, out_8ch: np.ndarray, n: int, dereverb: float = 0.0):
        feeds = {self._in_name: np.ascontiguousarray(stereo_in[:n, :2].T[None, :, :], dtype=np.float32)}; feeds.update(self._states)
        outs = self.sess.run(None, feeds); y = np.asarray(outs[0], dtype=np.float32)
        for idx, k in enumerate(self._states.keys()):
            if idx + 1 < len(outs): self._states[k] = np.asarray(outs[idx + 1], dtype=np.float32)
        out_8ch[:n].fill(0.0)
        if y.ndim == 4:
            for s in range(min(4, y.shape[1])): out_8ch[:n, s * 2] = y[0, s, 0, :n]; out_8ch[:n, s * 2 + 1] = y[0, s, 1, :n]
        elif y.ndim == 3 and y.shape[1] >= 4:
            ch_cnt = min(8, y.shape[1]); out_8ch[:n, :ch_cnt] = y[0, :ch_cnt, :n].T
        if dereverb > 1e-3: self._derev.process_inplace(out_8ch[:, 0:2], n, dereverb)


def _onnx_or_dsp_factory(model_spec: Dict[str, Any], sample_rate: int, worker_threads: int):
    if model_spec.get("backend") == "onnx" and model_spec.get("onnx_path") and os.path.isfile(model_spec["onnx_path"]):
        try:
            import onnxruntime as ort  # type: ignore
            opts = ort.SessionOptions(); opts.intra_op_num_threads = max(1, int(worker_threads)); opts.inter_op_num_threads = 1
            opts.enable_mem_pattern = True; opts.enable_cpu_mem_arena = False; opts.log_severity_level = 3
            return _OnnxCausalSeparator(ort.InferenceSession(model_spec["onnx_path"], sess_options=opts, providers=["CPUExecutionProvider"]), model_spec, sample_rate)
        except Exception: pass
    return CausalDspSeparator(sample_rate=sample_rate, stems=int(model_spec.get("stems", 2)))


def _write_err(hdr: np.ndarray, err_arr: np.ndarray, msg_text: str):
    try:
        msg = str(msg_text).encode("utf-8", errors="replace")[:_ERR_BYTES - 1]
        err_arr.fill(0)
        if msg:
            err_arr[:len(msg)] = np.frombuffer(msg, dtype=np.uint8)
        hdr[14] = 1
    except Exception:
        pass


def _run_worker_loop(hdr: np.ndarray, err_arr: np.ndarray, in_ring: np.ndarray, out_ring: np.ndarray,
                     model_spec: Dict[str, Any], sample_rate: int, hop_samples: int, worker_threads: int,
                     wake_event: Optional[threading.Event] = None):
    sep = _onnx_or_dsp_factory(model_spec, sample_rate, worker_threads)
    hop = max(128, int(hop_samples))
    in_blk = np.zeros((hop, 2), dtype=np.float32)
    out_blk = np.zeros((hop, 8), dtype=np.float32)
    hop_us = (hop / float(sample_rate)) * 1e6
    rtf_ema = 0.0
    hdr[9] = int(os.getpid())
    hdr[10] = int(getattr(sep, "stems", 2))
    hdr[15] = int(sep.algo_latency_samples)
    hdr[5] = 1
    while int(hdr[4]) == 0:
        if int(hdr[12]) != int(hdr[13]):
            sep.reset(); hdr[1] = hdr[0]; hdr[3] = hdr[2]; hdr[13] = hdr[12]; rtf_ema = 0.0
            continue
        in_w = int(hdr[0]); in_r = int(hdr[1]); avail = in_w - in_r
        if avail < hop:
            if wake_event is not None:
                wake_event.wait(timeout=0.0015)
                wake_event.clear()
            else:
                time.sleep(0.001)
            continue
        if avail > _RING_CAP - hop:
            in_r = in_w - hop
        pos = in_r % _RING_CAP; f1 = min(hop, _RING_CAP - pos)
        np.copyto(in_blk[:f1], in_ring[pos:pos + f1])
        if f1 < hop: np.copyto(in_blk[f1:hop], in_ring[:hop - f1])
        hdr[1] = in_r + hop
        t0 = time.perf_counter()
        derev = 0.0 if rtf_ema > 0.80 else (float(hdr[11]) / 1000.0)
        sep.process_block(in_blk, out_blk, hop, dereverb=derev)
        dt_us = (time.perf_counter() - t0) * 1e6
        rtf_now = dt_us / max(1.0, hop_us)
        rtf_ema = rtf_now if int(hdr[6]) == 0 else (0.85 * rtf_ema + 0.15 * rtf_now)
        out_w = int(hdr[2]); opos = out_w % _RING_CAP; of1 = min(hop, _RING_CAP - opos)
        np.copyto(out_ring[opos:opos + of1], out_blk[:of1])
        if of1 < hop: np.copyto(out_ring[:hop - of1], out_blk[of1:hop])
        hdr[2] = out_w + hop
        hdr[6] = int(hdr[6]) + 1
        hdr[7] = int(dt_us)
        hdr[8] = int(rtf_ema * 1000.0)
        hdr[16] = int(min(1.0, float(np.max(np.abs(out_blk[:, 0:2])))) * 10000.0)
        hdr[17] = int(min(1.0, float(np.max(np.abs(out_blk[:, 2:4])))) * 10000.0)
        hdr[18] = int(min(1.0, float(np.max(np.abs(out_blk[:, 4:6])))) * 10000.0)
        hdr[19] = int(min(1.0, float(np.max(np.abs(out_blk[:, 6:8])))) * 10000.0)


def _worker_thread_main(hdr: np.ndarray, err_arr: np.ndarray, in_ring: np.ndarray, out_ring: np.ndarray,
                        model_spec: Dict[str, Any], sample_rate: int, hop_samples: int, hw_cfg: Dict[str, Any],
                        wake_event: threading.Event):
    _set_current_thread_normal_windows()
    try:
        _run_worker_loop(
            hdr, err_arr, in_ring, out_ring, model_spec, sample_rate, hop_samples,
            int(hw_cfg.get("worker_threads", 2)), wake_event=wake_event,
        )
    except Exception as exc:
        _write_err(hdr, err_arr, f"worker thread error: {exc}")


def _worker_process_main(shm_name: str, model_spec: Dict[str, Any], sample_rate: int, hop_samples: int, hw_cfg: Dict[str, Any]):
    for env_k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"): os.environ[env_k] = "1"
    _apply_worker_os_limits(hw_cfg.get("affinity_cores"), low_priority=True); _win_timer_period(True)
    shm = shared_memory.SharedMemory(name=shm_name)
    try:
        hdr = np.ndarray((_HDR_LEN,), dtype=np.int64, buffer=shm.buf, offset=0)
        err_arr = np.ndarray((_ERR_BYTES,), dtype=np.uint8, buffer=shm.buf, offset=_HDR_BYTES)
        in_ring = np.ndarray((_RING_CAP, 2), dtype=np.float32, buffer=shm.buf, offset=_DATA_OFFSET)
        out_ring = np.ndarray((_RING_CAP, 8), dtype=np.float32, buffer=shm.buf, offset=_DATA_OFFSET + _RING_CAP * 2 * 4)
        _run_worker_loop(
            hdr, err_arr, in_ring, out_ring, model_spec, sample_rate, hop_samples,
            int(hw_cfg.get("worker_threads", 2)), wake_event=None,
        )
    except Exception as exc:
        try:
            hdr = np.ndarray((_HDR_LEN,), dtype=np.int64, buffer=shm.buf, offset=0)
            err_arr = np.ndarray((_ERR_BYTES,), dtype=np.uint8, buffer=shm.buf, offset=_HDR_BYTES)
            _write_err(hdr, err_arr, str(exc))
        except Exception: pass
    finally: _win_timer_period(False); shm.close()


class AIStemBridge:
    PREBUF_HOPS = 3  # v090: 3-hop cushion (32 ms @ hop=512) stops jitter fallbacks

    def __init__(self, sample_rate: int = 48000, max_block: int = 2048):
        self.sr = int(sample_rate); self.max_block = max(1024, int(max_block))
        self.hw_cfg = reg.detect_hardware_profile()
        self.model_spec: Dict[str, Any] = reg.find_model("builtin_causal_2stem")
        self.hop_samples = int(self.hw_cfg["recommended_hop"])
        self._shm = self._hdr = self._err_buf = self._in_ring = self._out_ring = self._proc = self._thread = None
        self._wake_event: Optional[threading.Event] = None
        self._backend_mode = "idle"
        self._spawn_lock = threading.Lock(); self._start_gen = 0; self.is_running = False
        self._started_at = 0.0; self._priming_since = 0.0
        self._xfade_samples = max(128, int(round(0.012 * self.sr)))
        self._wet_cur = 0.0; self._primed = False; self._clean_streak = 0
        self.fallback_count = 0; self.in_fallback = False
        self._bypass_ring = np.zeros((max(12288, self.max_block * 8), 2), dtype=np.float32); self._bypass_w = 0
        self._tmp_bypass = np.zeros((self.max_block, 2), dtype=np.float32); self._tmp_stems = np.zeros((self.max_block, 8), dtype=np.float32)

    @property
    def backend_mode(self) -> str:
        return self._backend_mode

    @property
    def total_latency_samples(self) -> int:
        if not self.is_running or self._hdr is None: return 0
        algo = int(self._hdr[15]) if int(self._hdr[5]) == 1 else int(self.model_spec.get("algo_latency_samples", 512))
        return algo + self.hop_samples * self.PREBUF_HOPS

    def _spawn_proc(self, gen: int, shm_name: str, model_spec: Dict[str, Any], hop: int, hw: Dict[str, Any]):
        saved_env = {}
        for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
            saved_env[k] = os.environ.get(k); os.environ[k] = "1"
        try:
            ctx = mp.get_context("spawn")
            proc = ctx.Process(target=_worker_process_main, args=(shm_name, model_spec, self.sr, hop, hw), name="Aux2Note-AI-Worker", daemon=True)
            proc.start(); _set_pid_below_normal_windows(proc.pid)
            with self._spawn_lock:
                if gen != self._start_gen or not self.is_running:
                    try: proc.terminate(); proc.join(timeout=0.3)
                    except Exception: pass
                else: self._proc = proc
        except Exception as exc:
            with self._spawn_lock:
                if gen == self._start_gen and self._hdr is not None and self._err_buf is not None:
                    _write_err(self._hdr, self._err_buf, f"spawn failed: {exc}")
        finally:
            for k, old_v in saved_env.items():
                if old_v is None: os.environ.pop(k, None)
                else: os.environ[k] = old_v

    def start(self, model_id: str = "builtin_causal_2stem", stems_hint: int = 2, worker_threads: Optional[int] = None,
              models_dir: Optional[str] = None, async_spawn: bool = False, force_process: bool = False):
        self.stop()
        self.model_spec = reg.find_model(model_id, models_dir=models_dir, stems_hint=stems_hint)
        is_causal_dsp = (self.model_spec.get("backend") == "causal_dsp")
        spec_hop = int(self.model_spec.get("hop_samples", self.hw_cfg["recommended_hop"]))
        self.hop_samples = max(spec_hop, int(self.hw_cfg["recommended_hop"])) if is_causal_dsp else spec_hop
        hw = dict(self.hw_cfg)
        if worker_threads is not None: hw["worker_threads"] = max(1, int(worker_threads))

        use_thread = is_causal_dsp and (not force_process)
        now = time.perf_counter()
        if use_thread:
            hdr = np.zeros((_HDR_LEN,), dtype=np.int64)
            err_buf = np.zeros((_ERR_BYTES,), dtype=np.uint8)
            in_ring = np.zeros((_RING_CAP, 2), dtype=np.float32)
            out_ring = np.zeros((_RING_CAP, 8), dtype=np.float32)
            wake_ev = threading.Event()
            with self._spawn_lock:
                self._start_gen += 1
                self._shm = None; self._hdr = hdr; self._err_buf = err_buf; self._in_ring = in_ring; self._out_ring = out_ring
                self._wake_event = wake_ev; self._backend_mode = "thread"
                self._wet_cur = 0.0; self._primed = False; self._clean_streak = 0; self.in_fallback = False
                self._bypass_ring.fill(0.0); self._bypass_w = 0; self.is_running = True
                self._started_at = now; self._priming_since = now
            th = threading.Thread(
                target=_worker_thread_main,
                args=(hdr, err_buf, in_ring, out_ring, dict(self.model_spec), self.sr, self.hop_samples, hw, wake_ev),
                name="Aux2Note-AI-DSP-Worker",
                daemon=True,
            )
            with self._spawn_lock:
                self._thread = th
            th.start()
            return

        shm = shared_memory.SharedMemory(create=True, size=_DATA_OFFSET + _RING_CAP * 2 * 4 + _RING_CAP * 8 * 4)
        hdr = np.ndarray((_HDR_LEN,), dtype=np.int64, buffer=shm.buf, offset=0); hdr.fill(0)
        err_buf = np.ndarray((_ERR_BYTES,), dtype=np.uint8, buffer=shm.buf, offset=_HDR_BYTES); err_buf.fill(0)
        in_ring = np.ndarray((_RING_CAP, 2), dtype=np.float32, buffer=shm.buf, offset=_DATA_OFFSET); in_ring.fill(0.0)
        out_ring = np.ndarray((_RING_CAP, 8), dtype=np.float32, buffer=shm.buf, offset=_DATA_OFFSET + _RING_CAP * 2 * 4); out_ring.fill(0.0)
        with self._spawn_lock:
            self._start_gen += 1; gen = self._start_gen
            self._shm = shm; self._hdr = hdr; self._err_buf = err_buf; self._in_ring = in_ring; self._out_ring = out_ring
            self._wake_event = None; self._backend_mode = "process"
            self._wet_cur = 0.0; self._primed = False; self._clean_streak = 0; self.in_fallback = False
            self._bypass_ring.fill(0.0); self._bypass_w = 0; self.is_running = True
            self._started_at = now; self._priming_since = now
        if async_spawn:
            threading.Thread(target=self._spawn_proc, args=(gen, shm.name, dict(self.model_spec), self.hop_samples, hw), name="AI-Worker-Launcher", daemon=True).start()
        else: self._spawn_proc(gen, shm.name, dict(self.model_spec), self.hop_samples, hw)

    def wait_ready(self, timeout_s: float = 5.0) -> bool:
        t0 = time.perf_counter()
        while (time.perf_counter() - t0) < timeout_s:
            if self._hdr is not None:
                if int(self._hdr[14]) != 0:
                    return False
                if int(self._hdr[5]) == 1:
                    return True
            time.sleep(0.005)
        return False

    def reset(self):
        self._wet_cur = 0.0; self._primed = False; self._clean_streak = 0; self.in_fallback = False
        self._bypass_ring.fill(0.0); self._bypass_w = 0
        self._priming_since = time.perf_counter()
        if self._hdr is not None:
            self._hdr[12] = int(self._hdr[12]) + 1
            if self._wake_event is not None:
                self._wake_event.set()

    def stop(self):
        with self._spawn_lock:
            self._start_gen += 1; self.is_running = False
            hdr = self._hdr; proc = self._proc; th = self._thread; shm = self._shm; wake_ev = self._wake_event
            self._proc = self._thread = self._shm = self._hdr = self._err_buf = self._in_ring = self._out_ring = self._wake_event = None
            self._backend_mode = "idle"
        if hdr is not None:
            try: hdr[4] = 1
            except Exception: pass
        if wake_ev is not None:
            try: wake_ev.set()
            except Exception: pass
        if th is not None:
            try: th.join(timeout=0.5)
            except Exception: pass
        if proc is not None:
            try:
                proc.join(timeout=0.5)
                if proc.is_alive(): proc.terminate(); proc.join(timeout=0.3)
            except Exception: pass
        if shm is not None:
            try: shm.close(); shm.unlink()
            except Exception: pass

    def _apply_sticky_xfade(self, out_8ch: np.ndarray, st: np.ndarray, bp: np.ndarray, n: int, want_wet: float):
        """v090: Sticky equal-power cosine/sine crossfade — NEVER hard-snaps _wet_cur mid-ramp!"""
        w0 = self._wet_cur
        if w0 == want_wet:
            if want_wet >= 1.0:
                np.copyto(out_8ch[:n], st)
            else:
                out_8ch[:n].fill(0.0)
                np.copyto(out_8ch[:n, 2:4], bp)
            return
        step = n / float(self._xfade_samples)
        w1 = min(1.0, w0 + step) if want_wet > w0 else max(0.0, w0 - step)
        ramp = np.linspace(w0, w1, n, dtype=np.float32)
        g_wet = np.sin(ramp * np.float32(0.5 * math.pi))[:, None]
        g_dry = np.cos(ramp * np.float32(0.5 * math.pi))[:, None]
        np.multiply(st, g_wet, out=out_8ch[:n])
        out_8ch[:n, 2:4] += bp * g_dry
        self._wet_cur = w1

    def process_block(self, stereo_in: np.ndarray, out_8ch: np.ndarray, frames: int, dereverb: float = 0.0) -> bool:
        n = int(frames)
        if n <= 0: return False
        if n > self._tmp_bypass.shape[0]:
            self._tmp_bypass = np.zeros((n, 2), dtype=np.float32); self._tmp_stems = np.zeros((n, 8), dtype=np.float32)
        bcap = self._bypass_ring.shape[0]; bw = self._bypass_w; bpos = bw % bcap; bf1 = min(n, bcap - bpos)
        self._bypass_ring[bpos:bpos + bf1] = stereo_in[:bf1, :2]
        if bf1 < n: self._bypass_ring[:n - bf1] = stereo_in[bf1:n, :2]
        self._bypass_w = bw + n
        lat = min(bcap - n - 1, max(0, self.total_latency_samples))
        rstart = (self._bypass_w - n - lat) % bcap; rf1 = min(n, bcap - rstart); bp = self._tmp_bypass[:n]
        np.copyto(bp[:rf1], self._bypass_ring[rstart:rstart + rf1])
        if rf1 < n: np.copyto(bp[rf1:n], self._bypass_ring[:n - rf1])

        hdr = self._hdr
        if not self.is_running or hdr is None or int(hdr[5]) == 0 or int(hdr[14]) != 0:
            st_dry = self._tmp_stems[:n]; st_dry.fill(0.0); np.copyto(st_dry[:, 2:4], bp)
            self._apply_sticky_xfade(out_8ch, st_dry, bp, n, 0.0)
            self._primed = False
            if not self.is_running or (hdr is not None and int(hdr[14]) != 0): self.in_fallback = True
            return False

        hdr[11] = int(max(0.0, min(1.0, float(dereverb))) * 1000.0)
        in_w = int(hdr[0]); ipos = in_w % _RING_CAP; if1 = min(n, _RING_CAP - ipos)
        self._in_ring[ipos:ipos + if1] = stereo_in[:if1, :2]
        if if1 < n: self._in_ring[:n - if1] = stereo_in[if1:n, :2]
        hdr[0] = in_w + n
        if self._wake_event is not None and (int(hdr[0]) - int(hdr[1])) >= self.hop_samples:
            self._wake_event.set()

        out_w = int(hdr[2]); out_r = int(hdr[3]); avail = out_w - out_r
        prebuf_need = max(n, self.hop_samples * self.PREBUF_HOPS)
        if not self._primed:
            if avail >= prebuf_need:
                out_r = out_w - prebuf_need; hdr[3] = out_r; avail = prebuf_need; self._primed = True
            else:
                # v090: Finish any downward crossfade smoothly without popping back to wet!
                st_dry = self._tmp_stems[:n]; st_dry.fill(0.0); np.copyto(st_dry[:, 2:4], bp)
                self._apply_sticky_xfade(out_8ch, st_dry, bp, n, 0.0)
                return False

        if avail >= n:
            if avail > self.hop_samples * (self.PREBUF_HOPS + 2) + n:
                out_r = out_w - prebuf_need
            opos = out_r % _RING_CAP; of1 = min(n, _RING_CAP - opos); st = self._tmp_stems[:n]
            np.copyto(st[:of1], self._out_ring[opos:opos + of1])
            if of1 < n: np.copyto(st[of1:n], self._out_ring[:n - of1])
            hdr[3] = out_r + n; self._clean_streak += 1
            want_wet = 1.0 if self._clean_streak >= 2 else 0.0
            if want_wet == 1.0: self.in_fallback = False
        else:
            if not self.in_fallback: self.fallback_count += 1
            self.in_fallback = True; self._primed = False; self._clean_streak = 0
            self._priming_since = time.perf_counter()
            want_wet = 0.0; st = self._tmp_stems[:n]; st.fill(0.0); np.copyto(st[:, 2:4], bp)

        self._apply_sticky_xfade(out_8ch, st, bp, n, want_wet)
        return self._primed and (not self.in_fallback)

    def _read_error(self) -> str:
        eb = self._err_buf
        if eb is None: return ""
        try: return bytes(eb).split(b"\x00", 1)[0].decode("utf-8", errors="replace")
        except Exception: return ""

    def _worker_alive(self) -> bool:
        if self._backend_mode == "thread":
            return bool(self._thread is not None and self._thread.is_alive())
        if self._backend_mode == "process":
            if self._proc is None:
                return (time.perf_counter() - self._started_at) < 5.0
            return bool(self._proc.is_alive())
        return False

    def stats(self) -> Dict[str, Any]:
        hdr = self._hdr
        if not self.is_running or hdr is None:
            return {"running": False, "state": "IDLE", "model": self.model_spec.get("name", ""), "stems": int(self.model_spec.get("stems", 2)),
                    "infer_ms": 0.0, "rtf": 0.0, "latency_ms": 0.0, "fallbacks": int(self.fallback_count), "error": "",
                    "vocal_peak": 0.0, "music_peak": 0.0, "drum_peak": 0.0, "bass_peak": 0.0,
                    "profile": self.hw_cfg.get("profile", "eco_4core"), "hop_samples": int(self.hop_samples), "dereverb_shed": False,
                    "backend_mode": "idle", "priming_age_s": 0.0, "worker_alive": False}
        ready = int(hdr[5]) == 1; err = int(hdr[14]) != 0
        alive = self._worker_alive()
        err_msg = self._read_error() if err else ""
        if (not err) and (not alive) and (time.perf_counter() - self._started_at) > 0.5:
            err = True
            err_msg = err_msg or "AI worker exited unexpectedly"
        st = "ERROR" if err else ("LOADING" if not ready else ("FALLBACK" if self.in_fallback else ("PRIMING" if not self._primed else "LOCKED")))
        priming_age = 0.0 if st == "LOCKED" else max(0.0, time.perf_counter() - (self._priming_since or self._started_at))
        return {
            "running": True, "state": st, "model": self.model_spec.get("name", ""), "stems": int(hdr[10]) or int(self.model_spec.get("stems", 2)),
            "infer_ms": round(float(hdr[7]) / 1000.0, 2), "rtf": round(float(hdr[8]) / 1000.0, 3),
            "latency_ms": round(self.total_latency_samples * 1000.0 / float(self.sr), 1),
            "frames": int(hdr[6]), "fallbacks": int(self.fallback_count), "worker_pid": int(hdr[9]),
            "error": err_msg,
            "vocal_peak": round(float(hdr[16]) / 10000.0, 3), "music_peak": round(float(hdr[17]) / 10000.0, 3),
            "drum_peak": round(float(hdr[18]) / 10000.0, 3), "bass_peak": round(float(hdr[19]) / 10000.0, 3),
            "profile": self.hw_cfg.get("profile", "eco_4core"), "hop_samples": int(self.hop_samples),
            "dereverb_shed": bool((float(hdr[8]) / 1000.0) > 0.80),
            "backend_mode": self._backend_mode, "priming_age_s": round(priming_age, 2), "worker_alive": bool(alive),
        }
