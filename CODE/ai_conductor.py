"""ai_conductor.py (Phase B1: 0 ms Multi-Model AI Scene Conductor)"""
import math, os, threading, time
from typing import Dict, Optional
import numpy as np


class _LockFreeMono16kRing:
    def __init__(self, sample_rate: int = 48000, capacity_16k: int = 16384):
        self.sr = int(sample_rate)
        self.decim = max(1, int(round(self.sr / 16000.0)))
        self.cap = int(capacity_16k)
        self._buf = np.zeros(self.cap, dtype=np.float32)
        self._w = 0; self._r = 0; self._phase = 0

    def reset(self):
        self._w = 0; self._r = 0; self._phase = 0; self._buf.fill(0.0)

    def push_48k_stereo(self, stereo_2ch: np.ndarray, frames: int):
        n = int(frames)
        if n <= 0: return
        d = self.decim; start = self._phase
        if start >= n: self._phase = start - n; return
        l_sub = stereo_2ch[start:n:d, 0]; r_sub = stereo_2ch[start:n:d, 1]
        m = len(l_sub); self._phase = (start + m * d) - n
        if m <= 0: return
        cap = self.cap; w = self._w; pos = w % cap; first = min(m, cap - pos)
        np.add(l_sub[:first], r_sub[:first], out=self._buf[pos:pos + first])
        self._buf[pos:pos + first] *= np.float32(0.5)
        if first < m:
            rem = m - first
            np.add(l_sub[first:m], r_sub[first:m], out=self._buf[:rem])
            self._buf[:rem] *= np.float32(0.5)
        self._w = w + m

    def pop_into(self, dst: np.ndarray) -> bool:
        n = len(dst); avail = self._w - self._r
        if avail < n: return False
        if avail > self.cap - n: self._r = self._w - n
        cap = self.cap; pos = self._r % cap; first = min(n, cap - pos)
        np.copyto(dst[:first], self._buf[pos:pos + first])
        if first < n: np.copyto(dst[first:n], self._buf[:n - first])
        self._r += n
        return True


class _SileroVadWrapper:
    def __init__(self, model_path: str):
        import onnxruntime as ort  # type: ignore
        opts = ort.SessionOptions(); opts.intra_op_num_threads = 1; opts.inter_op_num_threads = 1; opts.log_severity_level = 3
        self.sess = ort.InferenceSession(model_path, sess_options=opts, providers=["CPUExecutionProvider"])
        self._state = np.zeros((2, 1, 128), dtype=np.float32); self._sr = np.array(16000, dtype=np.int64)

    def reset(self): self._state.fill(0.0)

    def infer(self, frame_512: np.ndarray) -> float:
        out, st = self.sess.run(None, {"input": frame_512.reshape(1, 512).astype(np.float32, copy=False), "state": self._state, "sr": self._sr})
        self._state = st
        return float(np.clip(out.ravel()[0], 0.0, 1.0))


class AISceneConductor:
    FRAME_16K = 512

    def __init__(self, sample_rate: int = 48000, models_dir: Optional[str] = None):
        self.sr = int(sample_rate)
        self.models_dir = models_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
        self.ring = _LockFreeMono16kRing(sample_rate=self.sr)
        self._vad_onnx: Optional[_SileroVadWrapper] = None
        self.vad_backend = "formant_dsp"; self.semantic_backend = "multiband_dsp"
        self._try_load_models()
        self._frame = np.zeros(self.FRAME_16K, dtype=np.float32)
        self._win = np.hanning(self.FRAME_16K).astype(np.float32)
        self._freqs = np.fft.rfftfreq(self.FRAME_16K, d=1.0 / 16000.0).astype(np.float32)
        self._prev_mag = np.zeros(self.FRAME_16K // 2 + 1, dtype=np.float32)
        self._b_sub = (self._freqs >= 30.0) & (self._freqs < 120.0)
        self._b_voc = (self._freqs >= 250.0) & (self._freqs < 3200.0)
        self._b_air = (self._freqs >= 3800.0) & (self._freqs < 7800.0)
        self.speech_prob = self.sky_prob = self.sub_impact_prob = self.ring_prob = self.onset_density = 0.0
        self.vocal_lock_delta = self.wrap_delta = self.height_delta = self.room_er_delta = self.sub_boost_db = 0.0
        self.last_infer_ms = 0.0; self.frames_processed = 0; self._running = False; self._thread = None

    def _try_load_models(self):
        vad_p = os.path.join(self.models_dir, "silero_vad_v5.onnx")
        if os.path.isfile(vad_p):
            try: self._vad_onnx = _SileroVadWrapper(vad_p); self.vad_backend = "silero_vad_v5_onnx"
            except Exception: self._vad_onnx = None; self.vad_backend = "formant_dsp"

    def start(self):
        if self._running: return
        self._running = True
        self._thread = threading.Thread(target=self._worker_loop, name="AI-Conductor-0ms", daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False; th = self._thread; self._thread = None
        if th is not None and th.is_alive(): th.join(timeout=0.3)

    def reset(self):
        self.ring.reset(); self._prev_mag.fill(0.0)
        if self._vad_onnx is not None: self._vad_onnx.reset()
        self.speech_prob = self.sky_prob = self.sub_impact_prob = self.ring_prob = self.onset_density = 0.0
        self.vocal_lock_delta = self.wrap_delta = self.height_delta = self.room_er_delta = self.sub_boost_db = 0.0

    def push_48k_stereo(self, stereo_2ch: np.ndarray, frames: int):
        self.ring.push_48k_stereo(stereo_2ch, frames)

    def _smooth_asym(self, cur: float, target: float, dt_s: float = 0.032, atk_s: float = 0.060, rel_s: float = 0.450) -> float:
        tau = atk_s if target > cur else rel_s
        return cur + (1.0 - math.exp(-dt_s / max(1e-3, tau))) * (target - cur)

    def process_frame_16k(self, frame_512: np.ndarray):
        t0 = time.perf_counter()
        rms = float(np.sqrt(np.mean(frame_512 * frame_512)))
        if rms < 1e-4:
            self.speech_prob = self._smooth_asym(self.speech_prob, 0.0)
            self.sky_prob = self._smooth_asym(self.sky_prob, 0.0)
            self.sub_impact_prob = self._smooth_asym(self.sub_impact_prob, 0.0)
            self.ring_prob = self._smooth_asym(self.ring_prob, 0.0)
            self._update_deltas(); self.frames_processed += 1; self.last_infer_ms = (time.perf_counter() - t0) * 1000.0; return
        spec = np.abs(np.fft.rfft(frame_512 * self._win)).astype(np.float32)
        pwr = spec * spec; tot_p = float(np.sum(pwr)) + 1e-12
        e_sub = float(np.sum(pwr[self._b_sub])) / tot_p
        e_voc = float(np.sum(pwr[self._b_voc])) / tot_p
        e_air = float(np.sum(pwr[self._b_air])) / tot_p
        flatness = float(np.clip(math.exp(float(np.mean(np.log(pwr[2:] + 1e-12)))) / (float(np.mean(pwr[2:])) + 1e-12), 0.0, 1.0))
        flux = float(np.mean(np.maximum(0.0, spec - self._prev_mag))) / (float(np.mean(spec)) + 1e-6)
        np.copyto(self._prev_mag, spec)
        sp_raw = self._vad_onnx.infer(frame_512) if self._vad_onnx is not None else float(np.clip((e_voc - 0.35) * 1.9 * (1.0 - 0.75 * flatness) * (1.0 - 0.9 * e_sub), 0.0, 1.0))
        sky_raw = float(np.clip(e_air * 2.2 + flatness * 0.85 * (1.0 - sp_raw), 0.0, 1.0))
        sub_raw = float(np.clip((e_sub - 0.22) * 2.4 * min(1.0, rms * 6.0), 0.0, 1.0))
        ring_raw = float(np.clip((1.0 - sp_raw) * (0.45 + 0.55 * min(1.0, rms * 5.0)) * (1.0 - 0.5 * e_sub), 0.0, 1.0))
        self.speech_prob = self._smooth_asym(self.speech_prob, sp_raw)
        self.sky_prob = self._smooth_asym(self.sky_prob, sky_raw)
        self.sub_impact_prob = self._smooth_asym(self.sub_impact_prob, sub_raw)
        self.ring_prob = self._smooth_asym(self.ring_prob, ring_raw)
        self.onset_density = self._smooth_asym(self.onset_density, min(1.0, flux * 0.5))
        self._update_deltas(); self.frames_processed += 1; self.last_infer_ms = (time.perf_counter() - t0) * 1000.0

    def _update_deltas(self):
        self.vocal_lock_delta = 0.18 * self.speech_prob - 0.08 * self.ring_prob
        self.wrap_delta = 0.16 * self.ring_prob - 0.10 * self.speech_prob
        self.height_delta = 0.28 * self.sky_prob - 0.18 * self.speech_prob
        self.room_er_delta = 0.24 * max(self.sky_prob, self.ring_prob) - 0.22 * self.speech_prob
        self.sub_boost_db = 3.0 * self.sub_impact_prob

    def _worker_loop(self):
        while self._running:
            worked = False
            while self.ring.pop_into(self._frame):
                self.process_frame_16k(self._frame); worked = True
            if not worked: time.sleep(0.008)

    def apply_to_upmixer(self, upmixer, params):
        if params is None: return
        mode = str(params["ai_mode"]) if "ai_mode" in params else "off"
        if mode == "off": return
        strength = float(params["ai_conductor_strength"]) if "ai_conductor_strength" in params else 0.7
        sky_w = float(params["ai_semantic_height"]) if "ai_semantic_height" in params else 0.65
        if strength <= 1e-4: return
        upmixer.vocal_lock = max(0.0, min(1.0, upmixer.vocal_lock + strength * self.vocal_lock_delta))
        upmixer.surround_wrap = max(0.0, min(1.0, upmixer.surround_wrap + strength * self.wrap_delta))
        upmixer.height_lift = max(0.0, min(1.0, upmixer.height_lift + strength * sky_w * self.height_delta))
        upmixer.room_er = max(0.0, min(1.0, upmixer.room_er + strength * self.room_er_delta))

    def status_dict(self) -> Dict[str, object]:
        return {
            "vad_backend": self.vad_backend, "semantic_backend": self.semantic_backend,
            "speech_prob": round(float(self.speech_prob), 3), "sky_prob": round(float(self.sky_prob), 3),
            "sub_impact_prob": round(float(self.sub_impact_prob), 3), "ring_prob": round(float(self.ring_prob), 3),
            "infer_ms": round(float(self.last_infer_ms), 3), "frames": int(self.frames_processed),
            "running": bool(self._running),
        }
