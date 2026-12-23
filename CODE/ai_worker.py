"""
ai_worker.py  (Live Looper Pro v2.0 — Phase B2: Process-Isolated Streaming Causal AI Worker)

Runs live 2-stem (Vocals / Music) or 4-stem (Vocals / Drums / Bass / Other) causal separation
in a dedicated child OS process connected via lock-free `multiprocessing.shared_memory` SPSC
rings so the real-time PortAudio callbacks (Realtek 6ch + AB17X USB + Live PC) NEVER contend
on the Python GIL or block on AI inference.

Key Guarantees:
  * Windows `BELOW_NORMAL_PRIORITY_CLASS` + CPU core affinity pinning (Cores 2-3 on 4-core i3).
  * Lock-free SharedMemory SPSC stereo-in (2ch) and multi-stem-out (8ch = 4 stereo stems) rings.
  * Adaptive Quality Governor & 10 ms Click-Free Deadline Fallback: if the worker ever stalls
    or misses a deadline, the audio thread smoothly crossfades (10 ms) back to Layer 1 bypass
    and automatically re-locks after 3 consecutive clean frames.
  * Supports both pluggable causal ONNX models (`onnxruntime` AVX2/INT8) and zero-dependency
    built-in causal STFT separators (`CausalDspSeparator`) with identical offline parity.
"""

import ctypes
import math
import multiprocessing as mp
from multiprocessing import shared_memory
import os
import platform
import time
from typing import Any, Dict, Optional, Tuple

import numpy as np
from scipy import fft as sp_fft

import ai_model_registry as reg

# SharedMemory Header layout (int64[16] = 128 bytes):
# [0] in_w, [1] in_r, [2] out_w, [3] out_r,
# [4] stop_flag, [5] ready_flag, [6] frames_done, [7] infer_us,
# [8] rtf_x1000, [9] worker_pid, [10] stems_active, [11] dereverb_x1000,
# [12] reset_req, [13] reset_ack, [14] error_code, [15] algo_latency_samples
_HDR_LEN = 16
_HDR_BYTES = _HDR_LEN * 8
_RING_CAP = 16384  # ~341 ms @ 48 kHz (power of 2)


def _apply_worker_os_limits(affinity_cores, low_priority: bool = True):
    """Set BELOW_NORMAL process priority & CPU affinity inside the child worker process."""
    sys_name = platform.system().lower()
    if sys_name == "windows":
        try:
            k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            h = k32.GetCurrentProcess()
            if low_priority:
                k32.SetPriorityClass(h, 0x00004000)  # BELOW_NORMAL_PRIORITY_CLASS
            if affinity_cores:
                mask = 0
                for c in affinity_cores:
                    if 0 <= int(c) < 64:
                        mask |= (1 << int(c))
                if mask:
                    k32.SetProcessAffinityMask(h, ctypes.c_size_t(mask))
        except Exception:
            pass
    else:
        try:
            if low_priority:
                os.nice(10)
        except Exception:
            pass
        try:
            if affinity_cores and hasattr(os, "sched_setaffinity"):
                avail = os.sched_getaffinity(0)
                valid = {int(c) for c in affinity_cores if int(c) in avail}
                if valid:
                    os.sched_setaffinity(0, valid)
        except Exception:
            pass


class CausalDspSeparator:
    """Zero-dependency strictly causal STFT 2-Stem / 4-Stem separator (512-pt, HOP=128).

    Provides clean, click-free separation right out of the box (and serves as the reference
    engine when no external `.onnx` weights are installed):
      * Vocals : In-phase center harmonic-formant Wiener mask (180 Hz .. 5.5 kHz, high coherence)
      * Bass   : Phase-coherent sub/low-bass (< 145 Hz)
      * Drums  : Broadband fast-transient flux mask (sharp attacks)
      * Other  : Residual stereo harmonic accompaniment (exact sum conservation: sum(stems) == input!)
    """

    N_FFT = 512
    HOP = 128
    N_BINS = N_FFT // 2 + 1

    def __init__(self, sample_rate: int = 48000, stems: int = 2):
        self.sr = int(sample_rate)
        self.stems = 4 if int(stems) >= 4 else 2
        n_idx = np.arange(self.N_FFT, dtype=np.float32)
        self._win = (np.sin(np.pi * n_idx / float(self.N_FFT)) ** 2 / math.sqrt(1.5)).astype(np.float32)
        freqs = np.fft.rfftfreq(self.N_FFT, d=1.0 / self.sr).astype(np.float32)
        # Smooth frequency weights
        lo_v = np.clip((freqs - 150.0) / 140.0, 0.0, 1.0)
        hi_v = np.clip((5800.0 - freqs) / 2200.0, 0.0, 1.0)
        self._w_voc = (lo_v * hi_v).astype(np.float32)
        self._w_bass = np.clip((165.0 - freqs) / 55.0, 0.0, 1.0).astype(np.float32)
        self._w_drum = np.clip((freqs - 90.0) / 120.0, 0.0, 1.0).astype(np.float32)

        self._frame_in = np.zeros((self.N_FFT, 2), dtype=np.float32)
        self._win_in = np.zeros((2, self.N_FFT), dtype=np.float32)
        self._ola = np.zeros((self.N_FFT, 8), dtype=np.float32)
        self._p_ll = np.zeros(self.N_BINS, dtype=np.float32)
        self._p_rr = np.zeros(self.N_BINS, dtype=np.float32)
        self._p_lr = np.zeros(self.N_BINS, dtype=np.float32)
        self._e_fast = np.zeros(self.N_BINS, dtype=np.float32)
        self._e_slow = np.zeros(self.N_BINS, dtype=np.float32)
        self._Y = np.zeros((8, self.N_BINS), dtype=np.complex64)
        self._in_fifo = np.zeros((4096, 2), dtype=np.float32)
        self._out_fifo = np.zeros((4096, 8), dtype=np.float32)
        self._in_len = 0
        self._out_len = self.HOP

    @property
    def algo_latency_samples(self) -> int:
        return self.N_FFT

    def reset(self):
        self._frame_in.fill(0.0); self._ola.fill(0.0)
        self._p_ll.fill(0.0); self._p_rr.fill(0.0); self._p_lr.fill(0.0)
        self._e_fast.fill(0.0); self._e_slow.fill(0.0)
        self._in_fifo.fill(0.0); self._out_fifo.fill(0.0)
        self._in_len = 0; self._out_len = self.HOP

    def _process_hop(self, dereverb: float = 0.0):
        np.multiply(self._frame_in[:, 0], self._win, out=self._win_in[0])
        np.multiply(self._frame_in[:, 1], self._win, out=self._win_in[1])
        X = sp_fft.rfft(self._win_in, axis=1)
        L, R = X[0], X[1]

        ll = (L.real * L.real + L.imag * L.imag).astype(np.float32, copy=False)
        rr = (R.real * R.real + R.imag * R.imag).astype(np.float32, copy=False)
        lr = (L.real * R.real + L.imag * R.imag).astype(np.float32, copy=False)

        a = np.float32(0.18); oma = np.float32(1.0) - a
        self._p_ll = oma * self._p_ll + a * ll
        self._p_rr = oma * self._p_rr + a * rr
        self._p_lr = oma * self._p_lr + a * lr

        eps = np.float32(1e-12)
        den = np.sqrt(np.maximum(self._p_ll * self._p_rr, np.float32(0.0))) + eps
        phi_pos = np.clip(self._p_lr / den, np.float32(0.0), np.float32(1.0))
        abs_psi = np.abs((self._p_rr - self._p_ll) / (self._p_ll + self._p_rr + eps))

        # Fast vs slow envelope for transient/drum separation
        mag = np.sqrt(np.float32(0.5) * (self._p_ll + self._p_rr) + eps)
        self._e_fast = np.float32(0.60) * self._e_fast + np.float32(0.40) * mag
        self._e_slow = np.float32(0.95) * self._e_slow + np.float32(0.05) * mag
        trans = np.clip(((self._e_fast - self._e_slow) / (self._e_fast + np.float32(1e-7))) * np.float32(2.2), np.float32(0.0), np.float32(1.0))

        # Vocal mask: tight in-phase center energy in vocal formant band, excluding sharp drum hits
        m_voc = np.clip(
            phi_pos * phi_pos * np.power(np.maximum(np.float32(0.0), np.float32(1.0) - abs_psi), np.float32(1.8))
            * self._w_voc * (np.float32(1.0) - np.float32(0.65) * trans),
            np.float32(0.0), np.float32(1.0),
        )
        # Optional Model 4 lightweight spectral gate / dereverb on vocal stem
        if dereverb > 1e-3:
            dv = np.float32(max(0.0, min(1.0, dereverb)))
            m_voc = np.power(m_voc, np.float32(1.0) + np.float32(0.8) * dv)

        M = np.float32(0.5) * (L + R)
        V = m_voc * M
        rem_l = L - V
        rem_r = R - V

        Y = self._Y
        # Slots: [0,1]=Vocals(L,R), [2,3]=Music/Other(L,R), [4,5]=Drums(L,R), [6,7]=Bass(L,R)
        Y[0] = V; Y[1] = V
        if self.stems == 2:
            Y[2] = rem_l; Y[3] = rem_r
            Y[4].fill(0.0); Y[5].fill(0.0); Y[6].fill(0.0); Y[7].fill(0.0)
        else:
            m_bass = self._w_bass
            b_l = m_bass * rem_l; b_r = m_bass * rem_r
            rem2_l = rem_l - b_l; rem2_r = rem_r - b_r
            m_drum = trans * self._w_drum
            d_l = m_drum * rem2_l; d_r = m_drum * rem2_r
            Y[2] = rem2_l - d_l; Y[3] = rem2_r - d_r  # Other
            Y[4] = d_l; Y[5] = d_r                    # Drums
            Y[6] = b_l; Y[7] = b_r                    # Bass

        yt = sp_fft.irfft(Y, n=self.N_FFT, axis=1)
        yt *= self._win[None, :]
        self._ola += yt.T

    def process_block(self, stereo_in: np.ndarray, out_8ch: np.ndarray, n: int, dereverb: float = 0.0):
        """Process `n` stereo frames -> `out_8ch[:n]` = [VocL, VocR, MusL, MusR, DrmL, DrmR, BasL, BasR]."""
        if n <= 0:
            return
        if self._in_len + n > self._in_fifo.shape[0]:
            cap = max(self._in_len + n + 1024, self._in_fifo.shape[0] * 2)
            ni = np.zeros((cap, 2), dtype=np.float32); ni[:self._in_len] = self._in_fifo[:self._in_len]; self._in_fifo = ni
            no = np.zeros((cap, 8), dtype=np.float32); no[:self._out_len] = self._out_fifo[:self._out_len]; self._out_fifo = no
        np.copyto(self._in_fifo[self._in_len:self._in_len + n], stereo_in[:n, :2])
        self._in_len += n
        hop = self.HOP; in_pos = 0; out_len = self._out_len
        while (self._in_len - in_pos) >= hop:
            np.copyto(self._frame_in[:-hop], self._frame_in[hop:])
            np.copyto(self._frame_in[-hop:], self._in_fifo[in_pos:in_pos + hop])
            in_pos += hop
            self._process_hop(dereverb=dereverb)
            np.copyto(self._out_fifo[out_len:out_len + hop], self._ola[:hop])
            self._ola[:-hop] = self._ola[hop:]; self._ola[-hop:] = 0.0
            out_len += hop
        rem_in = self._in_len - in_pos
        if in_pos > 0 and rem_in > 0:
            self._in_fifo[:rem_in] = self._in_fifo[in_pos:self._in_len]
        self._in_len = rem_in
        if out_len >= n:
            np.copyto(out_8ch[:n], self._out_fifo[:n])
            rem_out = out_len - n
            if rem_out > 0:
                self._out_fifo[:rem_out] = self._out_fifo[n:out_len]
            self._out_len = rem_out
        else:
            if out_len > 0:
                np.copyto(out_8ch[:out_len], self._out_fifo[:out_len])
            out_8ch[out_len:n] = 0.0
            self._out_len = 0


def _onnx_or_dsp_factory(model_spec: Dict[str, Any], sample_rate: int, worker_threads: int):
    """Instantiate either an ONNX Runtime causal separator or the built-in CausalDspSeparator."""
    if model_spec.get("backend") == "onnx" and model_spec.get("onnx_path") and os.path.isfile(model_spec["onnx_path"]):
        try:
            import onnxruntime as ort  # type: ignore
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = max(1, int(worker_threads))
            opts.inter_op_num_threads = 1
            opts.enable_mem_pattern = True
            opts.enable_cpu_mem_arena = False  # Prevents RSS bloat on 8 GB shared-RAM laptops
            opts.log_severity_level = 3
            sess = ort.InferenceSession(model_spec["onnx_path"], sess_options=opts, providers=["CPUExecutionProvider"])
            return _OnnxCausalSeparator(sess, model_spec, sample_rate)
        except Exception:
            pass
    return CausalDspSeparator(sample_rate=sample_rate, stems=int(model_spec.get("stems", 2)))


class _OnnxCausalSeparator:
    """Generic causal streaming ONNX wrapper (supports waveform `[1, 2, T]` -> `[1, S, 2, T]`)."""

    def __init__(self, sess, spec: Dict[str, Any], sample_rate: int):
        self.sess = sess
        self.spec = spec
        self.sr = int(sample_rate)
        self.stems = int(spec.get("stems", 2))
        self.hop = int(spec.get("hop_samples", 512))
        self._algo_lat = int(spec.get("algo_latency_samples", self.hop))
        self._in_name = sess.get_inputs()[0].name
        self._states: Dict[str, np.ndarray] = {}
        for inp in sess.get_inputs()[1:]:
            shp = [1 if (d is None or isinstance(d, str)) else int(d) for d in inp.shape]
            self._states[inp.name] = np.zeros(shp, dtype=np.float32)
        self._out_names = [o.name for o in sess.get_outputs()]

    @property
    def algo_latency_samples(self) -> int:
        return self._algo_lat

    def reset(self):
        for arr in self._states.values():
            arr.fill(0.0)

    def process_block(self, stereo_in: np.ndarray, out_8ch: np.ndarray, n: int, dereverb: float = 0.0):
        x = np.ascontiguousarray(stereo_in[:n, :2].T[None, :, :], dtype=np.float32)
        feeds = {self._in_name: x}
        feeds.update(self._states)
        outs = self.sess.run(None, feeds)
        y = np.asarray(outs[0], dtype=np.float32)
        for idx, k in enumerate(self._states.keys()):
            if idx + 1 < len(outs):
                self._states[k] = np.asarray(outs[idx + 1], dtype=np.float32)
        out_8ch[:n].fill(0.0)
        if y.ndim == 4:  # [1, S, 2, T]
            s_cnt = min(4, y.shape[1])
            for s in range(s_cnt):
                out_8ch[:n, s * 2] = y[0, s, 0, :n]
                out_8ch[:n, s * 2 + 1] = y[0, s, 1, :n]
        elif y.ndim == 3 and y.shape[1] >= 4:  # [1, 2*S, T]
            ch_cnt = min(8, y.shape[1])
            out_8ch[:n, :ch_cnt] = y[0, :ch_cnt, :n].T


def _worker_process_main(shm_name: str, model_spec: Dict[str, Any], sample_rate: int, hop_samples: int, hw_cfg: Dict[str, Any]):
    """Entry point for the isolated child AI process (BELOW_NORMAL priority, zero GIL impact)."""
    _apply_worker_os_limits(hw_cfg.get("affinity_cores"), low_priority=True)
    shm = shared_memory.SharedMemory(name=shm_name)
    try:
        hdr = np.ndarray((_HDR_LEN,), dtype=np.int64, buffer=shm.buf, offset=0)
        in_ring = np.ndarray((_RING_CAP, 2), dtype=np.float32, buffer=shm.buf, offset=_HDR_BYTES)
        out_off = _HDR_BYTES + _RING_CAP * 2 * 4
        out_ring = np.ndarray((_RING_CAP, 8), dtype=np.float32, buffer=shm.buf, offset=out_off)

        sep = _onnx_or_dsp_factory(model_spec, sample_rate, int(hw_cfg.get("worker_threads", 2)))
        hop = max(128, int(hop_samples))
        in_blk = np.zeros((hop, 2), dtype=np.float32)
        out_blk = np.zeros((hop, 8), dtype=np.float32)
        hop_us = (hop / float(sample_rate)) * 1e6

        hdr[9] = int(os.getpid())
        hdr[10] = int(getattr(sep, "stems", 2))
        hdr[15] = int(sep.algo_latency_samples)
        hdr[5] = 1  # ready_flag = 1

        while int(hdr[4]) == 0:  # stop_flag == 0
            if int(hdr[12]) != int(hdr[13]):
                sep.reset()
                hdr[1] = hdr[0]
                hdr[3] = hdr[2]
                hdr[13] = hdr[12]
                continue

            in_w = int(hdr[0])
            in_r = int(hdr[1])
            avail = in_w - in_r
            if avail < hop:
                time.sleep(0.0005)
                continue
            # If worker fell way behind, jump to latest hop
            if avail > _RING_CAP - hop:
                in_r = in_w - hop

            pos = in_r % _RING_CAP
            f1 = min(hop, _RING_CAP - pos)
            np.copyto(in_blk[:f1], in_ring[pos:pos + f1])
            if f1 < hop:
                np.copyto(in_blk[f1:hop], in_ring[:hop - f1])
            hdr[1] = in_r + hop

            t0 = time.perf_counter()
            rtf_prev = float(hdr[8]) / 1000.0
            # Adaptive Quality Governor: shed Model 4 dereverb if RTF > 0.80
            derev = 0.0 if rtf_prev > 0.80 else (float(hdr[11]) / 1000.0)
            sep.process_block(in_blk, out_blk, hop, dereverb=derev)
            dt_us = (time.perf_counter() - t0) * 1e6

            out_w = int(hdr[2])
            opos = out_w % _RING_CAP
            of1 = min(hop, _RING_CAP - opos)
            np.copyto(out_ring[opos:opos + of1], out_blk[:of1])
            if of1 < hop:
                np.copyto(out_ring[:hop - of1], out_blk[of1:hop])
            hdr[2] = out_w + hop
            hdr[6] = int(hdr[6]) + 1
            hdr[7] = int(dt_us)
            hdr[8] = int((dt_us / max(1.0, hop_us)) * 1000.0)
    except Exception:
        try:
            hdr = np.ndarray((_HDR_LEN,), dtype=np.int64, buffer=shm.buf, offset=0)
            hdr[14] = 1
        except Exception:
            pass
    finally:
        shm.close()


class AIStemBridge:
    """Main-process lock-free SharedMemory SPSC bridge with 10 ms click-free deadline fallback."""

    def __init__(self, sample_rate: int = 48000, max_block: int = 2048):
        self.sr = int(sample_rate)
        self.max_block = max(1024, int(max_block))
        self.hw_cfg = reg.detect_hardware_profile()
        self.model_spec: Dict[str, Any] = reg.find_model("builtin_causal_2stem")
        self.hop_samples = int(self.hw_cfg["recommended_hop"])

        self._shm: Optional[shared_memory.SharedMemory] = None
        self._hdr: Optional[np.ndarray] = None
        self._in_ring: Optional[np.ndarray] = None
        self._out_ring: Optional[np.ndarray] = None
        self._proc: Optional[mp.Process] = None
        self.is_running = False

        # Click-free 10 ms deadline fallback crossfader (0.0 = Layer 1 bypass, 1.0 = AI stems)
        self._xfade_samples = max(64, int(round(0.010 * self.sr)))
        self._wet_cur = 0.0
        self._clean_streak = 0
        self.fallback_count = 0
        self.in_fallback = True
        self._bypass_ring = np.zeros((max(4096, self.max_block * 4), 2), dtype=np.float32)
        self._bypass_w = 0
        self._tmp_bypass = np.zeros((self.max_block, 2), dtype=np.float32)
        self._tmp_stems = np.zeros((self.max_block, 8), dtype=np.float32)

    @property
    def total_latency_samples(self) -> int:
        if not self.is_running or self._hdr is None:
            return 0
        algo = int(self._hdr[15]) if int(self._hdr[5]) == 1 else int(self.model_spec.get("algo_latency_samples", 512))
        return algo + self.hop_samples

    def start(self, model_id: str = "builtin_causal_2stem", stems_hint: int = 2,
              worker_threads: Optional[int] = None, models_dir: Optional[str] = None):
        self.stop()
        self.model_spec = reg.find_model(model_id, models_dir=models_dir, stems_hint=stems_hint)
        self.hop_samples = int(self.model_spec.get("hop_samples", self.hw_cfg["recommended_hop"]))
        hw = dict(self.hw_cfg)
        if worker_threads is not None:
            hw["worker_threads"] = max(1, int(worker_threads))

        total_bytes = _HDR_BYTES + _RING_CAP * 2 * 4 + _RING_CAP * 8 * 4
        shm = shared_memory.SharedMemory(create=True, size=total_bytes)
        hdr = np.ndarray((_HDR_LEN,), dtype=np.int64, buffer=shm.buf, offset=0)
        hdr.fill(0)
        in_ring = np.ndarray((_RING_CAP, 2), dtype=np.float32, buffer=shm.buf, offset=_HDR_BYTES)
        in_ring.fill(0.0)
        out_off = _HDR_BYTES + _RING_CAP * 2 * 4
        out_ring = np.ndarray((_RING_CAP, 8), dtype=np.float32, buffer=shm.buf, offset=out_off)
        out_ring.fill(0.0)

        ctx = mp.get_context("spawn")
        proc = ctx.Process(
            target=_worker_process_main,
            args=(shm.name, self.model_spec, self.sr, self.hop_samples, hw),
            name="Aux2Note-AI-Worker",
            daemon=True,
        )
        proc.start()

        self._shm = shm
        self._hdr = hdr
        self._in_ring = in_ring
        self._out_ring = out_ring
        self._proc = proc
        self._wet_cur = 0.0
        self._clean_streak = 0
        self.in_fallback = True
        self._bypass_ring.fill(0.0)
        self._bypass_w = 0
        self.is_running = True

    def wait_ready(self, timeout_s: float = 5.0) -> bool:
        t0 = time.perf_counter()
        while (time.perf_counter() - t0) < timeout_s:
            if self._hdr is not None and int(self._hdr[5]) == 1:
                return True
            time.sleep(0.01)
        return False

    def reset(self):
        self._wet_cur = 0.0
        self._clean_streak = 0
        self.in_fallback = True
        self._bypass_ring.fill(0.0)
        self._bypass_w = 0
        if self._hdr is not None:
            self._hdr[12] = int(self._hdr[12]) + 1

    def stop(self):
        self.is_running = False
        if self._hdr is not None:
            try:
                self._hdr[4] = 1
            except Exception:
                pass
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                proc.join(timeout=0.5)
                if proc.is_alive():
                    proc.terminate()
                    proc.join(timeout=0.3)
            except Exception:
                pass
        shm = self._shm
        self._shm = None
        self._hdr = None
        self._in_ring = None
        self._out_ring = None
        if shm is not None:
            try:
                shm.close()
                shm.unlink()
            except Exception:
                pass

    def process_block(self, stereo_in: np.ndarray, out_8ch: np.ndarray, frames: int, dereverb: float = 0.0) -> bool:
        """Audio-thread safe, zero-blocking, click-free stem fetch.

        Writes separated stems into `out_8ch[:frames]` = [VocL, VocR, MusL, MusR, DrmL, DrmR, BasL, BasR].
        Returns True if live AI stems are active, False if currently in click-free Layer 1 bypass.
        """
        n = int(frames)
        if n <= 0:
            return False
        if n > self._tmp_bypass.shape[0]:
            self._tmp_bypass = np.zeros((n, 2), dtype=np.float32)
            self._tmp_stems = np.zeros((n, 8), dtype=np.float32)

        # Keep time-aligned bypass copy of stereo_in for click-free fallback crossfades
        bcap = self._bypass_ring.shape[0]
        bw = self._bypass_w
        bpos = bw % bcap
        bf1 = min(n, bcap - bpos)
        self._bypass_ring[bpos:bpos + bf1] = stereo_in[:bf1, :2]
        if bf1 < n:
            self._bypass_ring[:n - bf1] = stereo_in[bf1:n, :2]
        self._bypass_w = bw + n

        # Default bypass = full stereo into Music [2,3], other stems 0
        lat = min(bcap - n - 1, max(0, self.total_latency_samples))
        rstart = (self._bypass_w - n - lat) % bcap
        rf1 = min(n, bcap - rstart)
        bp = self._tmp_bypass[:n]
        np.copyto(bp[:rf1], self._bypass_ring[rstart:rstart + rf1])
        if rf1 < n:
            np.copyto(bp[rf1:n], self._bypass_ring[:n - rf1])

        hdr = self._hdr
        if not self.is_running or hdr is None or int(hdr[5]) == 0 or int(hdr[14]) != 0:
            out_8ch[:n].fill(0.0)
            np.copyto(out_8ch[:n, 2:4], bp)
            self.in_fallback = True
            return False

        # Push stereo_in into SharedMemory input ring
        hdr[11] = int(max(0.0, min(1.0, float(dereverb))) * 1000.0)
        in_w = int(hdr[0])
        ipos = in_w % _RING_CAP
        if1 = min(n, _RING_CAP - ipos)
        self._in_ring[ipos:ipos + if1] = stereo_in[:if1, :2]
        if if1 < n:
            self._in_ring[:n - if1] = stereo_in[if1:n, :2]
        hdr[0] = in_w + n

        # Pop separated stems from SharedMemory output ring (non-blocking!)
        out_w = int(hdr[2])
        out_r = int(hdr[3])
        avail = out_w - out_r
        if avail >= n:
            # Keep ring tightly bounded to prevent latency creep
            if avail > self.hop_samples * 3 + n:
                out_r = out_w - (self.hop_samples + n)
            opos = out_r % _RING_CAP
            of1 = min(n, _RING_CAP - opos)
            st = self._tmp_stems[:n]
            np.copyto(st[:of1], self._out_ring[opos:opos + of1])
            if of1 < n:
                np.copyto(st[of1:n], self._out_ring[:n - of1])
            hdr[3] = out_r + n
            self._clean_streak += 1
            want_wet = 1.0 if self._clean_streak >= 3 else 0.0
            if want_wet == 1.0:
                self.in_fallback = False
        else:
            if not self.in_fallback:
                self.fallback_count += 1
            self.in_fallback = True
            self._clean_streak = 0
            want_wet = 0.0
            st = self._tmp_stems[:n]
            st.fill(0.0)
            np.copyto(st[:, 2:4], bp)

        # Smooth 10 ms click-free crossfade between bypass and AI stems
        w0 = self._wet_cur
        if w0 == want_wet:
            if want_wet >= 1.0:
                np.copyto(out_8ch[:n], st)
            else:
                out_8ch[:n].fill(0.0)
                np.copyto(out_8ch[:n, 2:4], bp)
        else:
            step = n / float(self._xfade_samples)
            w1 = min(1.0, w0 + step) if want_wet > w0 else max(0.0, w0 - step)
            ramp = np.linspace(w0, w1, n, dtype=np.float32)[:, None]
            np.multiply(st, ramp, out=out_8ch[:n])
            out_8ch[:n, 2:4] += bp * (np.float32(1.0) - ramp)
            self._wet_cur = w1

        return not self.in_fallback

    def stats(self) -> Dict[str, Any]:
        hdr = self._hdr
        if not self.is_running or hdr is None:
            return {
                "running": False, "state": "IDLE", "model": self.model_spec.get("name", ""),
                "stems": int(self.model_spec.get("stems", 2)), "infer_ms": 0.0, "rtf": 0.0,
                "latency_ms": 0.0, "fallbacks": int(self.fallback_count),
                "profile": self.hw_cfg.get("profile", "eco_4core"),
            }
        ready = int(hdr[5]) == 1
        err = int(hdr[14]) != 0
        st = "ERROR" if err else ("FALLBACK" if self.in_fallback else ("LOCKED" if ready else "LOADING"))
        return {
            "running": True,
            "state": st,
            "model": self.model_spec.get("name", ""),
            "stems": int(hdr[10]) or int(self.model_spec.get("stems", 2)),
            "infer_ms": round(float(hdr[7]) / 1000.0, 2),
            "rtf": round(float(hdr[8]) / 1000.0, 3),
            "latency_ms": round(self.total_latency_samples * 1000.0 / float(self.sr), 1),
            "frames": int(hdr[6]),
            "fallbacks": int(self.fallback_count),
            "worker_pid": int(hdr[9]),
            "profile": self.hw_cfg.get("profile", "eco_4core"),
        }
