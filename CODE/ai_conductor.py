"""ai_conductor.py (Phase B Pro / v088: 0 ms Multi-Model AI Scene Conductor)"""
from collections import deque
import math, os, threading, time
from typing import Dict, List, Optional, Tuple
import numpy as np


class _LockFreeMono16kRing:
    def __init__(self, sample_rate: int = 48000, capacity_16k: int = 16384):
        self.sr = int(sample_rate); self.decim = max(1, int(round(self.sr / 16000.0))); self.cap = int(capacity_16k)
        self._buf = np.zeros(self.cap, dtype=np.float32); self._w = 0; self._r = 0; self._phase = 0

    def reset(self): self._w = 0; self._r = 0; self._phase = 0; self._buf.fill(0.0)

    def push_48k_stereo(self, stereo_2ch: np.ndarray, frames: int):
        n = int(frames)
        if n <= 0: return
        d = self.decim; start = self._phase
        if start >= n: self._phase = start - n; return
        l_sub = stereo_2ch[start:n:d, 0]; r_sub = stereo_2ch[start:n:d, 1]
        m = len(l_sub); self._phase = (start + m * d) - n
        if m <= 0: return
        cap = self.cap; w = self._w; pos = w % cap; first = min(m, cap - pos)
        np.add(l_sub[:first], r_sub[:first], out=self._buf[pos:pos + first]); self._buf[pos:pos + first] *= np.float32(0.5)
        if first < m:
            rem = m - first
            np.add(l_sub[first:m], r_sub[first:m], out=self._buf[:rem]); self._buf[:rem] *= np.float32(0.5)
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
        self._in_names = [i.name for i in self.sess.get_inputs()]
        self._is_v5 = ("state" in self._in_names); self._sr = np.array(16000, dtype=np.int64)
        self._ctx = np.zeros(64, dtype=np.float32); self._use_ctx = self._is_v5
        if self._is_v5: self._state = np.zeros((2, 1, 128), dtype=np.float32)
        else: self._h = np.zeros((2, 1, 64), dtype=np.float32); self._c = np.zeros((2, 1, 64), dtype=np.float32)
        _ = self.infer(np.zeros(512, dtype=np.float32)); self.reset()

    def reset(self):
        self._ctx.fill(0.0)
        if self._is_v5: self._state.fill(0.0)
        else: self._h.fill(0.0); self._c.fill(0.0)

    def infer(self, frame_512: np.ndarray) -> float:
        f = np.asarray(frame_512, dtype=np.float32).ravel()[:512]
        if self._is_v5:
            x = (np.concatenate((self._ctx, f)).reshape(1, 576) if self._use_ctx else f.reshape(1, 512))
            if self._use_ctx: self._ctx[:] = f[-64:]
            try: out, st = self.sess.run(None, {"input": x, "state": self._state, "sr": self._sr})
            except Exception:
                if self._use_ctx:
                    self._use_ctx = False; out, st = self.sess.run(None, {"input": f.reshape(1, 512), "state": self._state, "sr": self._sr})
                else: raise
            self._state = st; return float(np.clip(out.ravel()[0], 0.0, 1.0))
        out, h, c = self.sess.run(None, {"input": f.reshape(1, 512), "sr": self._sr, "h": self._h, "c": self._c})
        self._h, self._c = h, c; return float(np.clip(out.ravel()[0], 0.0, 1.0))


class _SemanticOnnxWrapper:
    def __init__(self, model_path: str):
        import onnxruntime as ort  # type: ignore
        opts = ort.SessionOptions(); opts.intra_op_num_threads = 1; opts.inter_op_num_threads = 1; opts.log_severity_level = 3
        self.sess = ort.InferenceSession(model_path, sess_options=opts, providers=["CPUExecutionProvider"])
        self._in_name = self.sess.get_inputs()[0].name
        _ = self.infer(np.zeros(4096, dtype=np.float32))

    def infer(self, win_16k: np.ndarray) -> Tuple[float, float, float]:
        out = np.asarray(self.sess.run(None, {self._in_name: np.asarray(win_16k, dtype=np.float32).reshape(1, -1)})[0], dtype=np.float32).ravel()
        return (float(np.clip(out[1], 0.0, 1.0)), float(np.clip(out[2], 0.0, 1.0)), float(np.clip(out[3], 0.0, 1.0))) if out.size >= 4 else (0.0, 0.0, 0.0)


class AISceneConductor:
    FRAME_16K = 512; N_VIZ_BANDS = 32

    def __init__(self, sample_rate: int = 48000, models_dir: Optional[str] = None):
        self.sr = int(sample_rate); self.models_dir = models_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
        self.ring = _LockFreeMono16kRing(sample_rate=self.sr); self._lock = threading.Lock()
        self._vad_onnx = self._sem_onnx = None
        self.vad_backend = "formant_dsp"; self.vad_error = ""; self.semantic_backend = "multiband_dsp"; self.semantic_error = ""
        self.reload_models()

        self._frame = np.zeros(self.FRAME_16K, dtype=np.float32); self._win = np.hanning(self.FRAME_16K).astype(np.float32)
        self._freqs = np.fft.rfftfreq(self.FRAME_16K, d=1.0 / 16000.0).astype(np.float32); self._prev_mag = np.zeros(self.FRAME_16K // 2 + 1, dtype=np.float32)
        self._b_sub = (self._freqs >= 30.0) & (self._freqs < 120.0); self._b_voc = (self._freqs >= 250.0) & (self._freqs < 3200.0); self._b_air = (self._freqs >= 3800.0) & (self._freqs < 7800.0)
        self._sem_buf = np.zeros(4096, dtype=np.float32); self._sem_hop_cnt = 0

        edges = np.geomspace(30.0, 7800.0, self.N_VIZ_BANDS + 1); self.band_centers_hz = np.sqrt(edges[:-1] * edges[1:]).astype(np.float32)
        self._band_slices: List[Tuple[int, int]] = []; n_bins = len(self._freqs)
        for i in range(self.N_VIZ_BANDS):
            lo = max(1, min(n_bins - 1, int(np.searchsorted(self._freqs, edges[i]))))
            hi = max(lo + 1, min(n_bins, int(np.searchsorted(self._freqs, edges[i + 1]))))
            self._band_slices.append((lo, hi))

        self.viz_enabled = False; self.band_levels = np.zeros(self.N_VIZ_BANDS, dtype=np.float32)
        self.band_zones = ["ring"] * self.N_VIZ_BANDS; self.history = deque(maxlen=120)
        self.speech_prob = self.sky_prob = self.sub_impact_prob = self.ring_prob = self.onset_density = 0.0
        self.vocal_lock_delta = self.wrap_delta = self.height_delta = self.room_er_delta = self.sub_boost_db = 0.0
        self.last_infer_ms = 0.0; self.frames_processed = 0; self._running = False; self._thread = None

    def reload_models(self) -> Dict[str, str]:
        with self._lock:
            vad_p = os.path.join(self.models_dir, "silero_vad_v5.onnx")
            self._vad_onnx = None; self.vad_backend = "formant_dsp"; self.vad_error = ""
            if os.path.isfile(vad_p):
                try: self._vad_onnx = _SileroVadWrapper(vad_p); self.vad_backend = "silero_vad_v5_onnx"
                except ImportError: self.vad_error = "onnxruntime not installed (click 'Install onnxruntime' in Setup tab)"
                except Exception as exc: self.vad_error = f"Silero VAD load error: {exc}"
            else: self.vad_error = "silero_vad_v5.onnx not found (click 'Download Models' in Setup tab)"
            sem_p = os.path.join(self.models_dir, "semantic_scene.onnx")
            self._sem_onnx = None; self.semantic_backend = "multiband_dsp"; self.semantic_error = ""
            if os.path.isfile(sem_p):
                try: self._sem_onnx = _SemanticOnnxWrapper(sem_p); self.semantic_backend = "semantic_scene_onnx"
                except Exception as exc: self.semantic_error = f"Semantic ONNX load error: {exc}"
        return {"vad_backend": self.vad_backend, "vad_error": self.vad_error, "semantic_backend": self.semantic_backend}

    def start(self):
        if self._running: return
        self._running = True
        self._thread = threading.Thread(target=self._worker_loop, name="AI-Conductor-0ms", daemon=True); self._thread.start()

    def stop(self):
        self._running = False; th = self._thread; self._thread = None
        if th is not None and th.is_alive(): th.join(timeout=0.3)

    def reset(self):
        self.ring.reset(); self._prev_mag.fill(0.0); self._sem_buf.fill(0.0); self._sem_hop_cnt = 0
        with self._lock:
            if self._vad_onnx is not None: self._vad_onnx.reset()
        self.speech_prob = self.sky_prob = self.sub_impact_prob = self.ring_prob = self.onset_density = 0.0
        self.vocal_lock_delta = self.wrap_delta = self.height_delta = self.room_er_delta = self.sub_boost_db = 0.0
        self.band_levels.fill(0.0); self.history.clear()

    def push_48k_stereo(self, stereo_2ch: np.ndarray, frames: int): self.ring.push_48k_stereo(stereo_2ch, frames)

    def _smooth_asym(self, cur: float, target: float, dt_s: float = 0.032, atk_s: float = 0.060, rel_s: float = 0.450) -> float:
        return cur + (1.0 - math.exp(-dt_s / max(1e-3, atk_s if target > cur else rel_s))) * (target - cur)

    def process_frame_16k(self, frame_512: np.ndarray):
        t0 = time.perf_counter(); rms = float(np.sqrt(np.mean(frame_512 * frame_512)))
        if rms < 1e-4:
            self.speech_prob = self._smooth_asym(self.speech_prob, 0.0); self.sky_prob = self._smooth_asym(self.sky_prob, 0.0)
            self.sub_impact_prob = self._smooth_asym(self.sub_impact_prob, 0.0); self.ring_prob = self._smooth_asym(self.ring_prob, 0.0)
            self.onset_density = self._smooth_asym(self.onset_density, 0.0); self._update_deltas()
            if self.viz_enabled: self.band_levels *= np.float32(0.80); self.history.append((self.speech_prob, self.sky_prob, self.sub_impact_prob, self.ring_prob))
            self.frames_processed += 1; self.last_infer_ms = (time.perf_counter() - t0) * 1000.0; return

        spec = np.abs(np.fft.rfft(frame_512 * self._win)).astype(np.float32); pwr = spec * spec; tot_p = float(np.sum(pwr)) + 1e-12
        e_sub = float(np.sum(pwr[self._b_sub])) / tot_p; e_voc = float(np.sum(pwr[self._b_voc])) / tot_p; e_air = float(np.sum(pwr[self._b_air])) / tot_p
        flatness = float(np.clip(math.exp(float(np.mean(np.log(pwr[2:] + 1e-12)))) / (float(np.mean(pwr[2:])) + 1e-12), 0.0, 1.0))
        flux = float(np.mean(np.maximum(0.0, spec - self._prev_mag))) / (float(np.mean(spec)) + 1e-6); np.copyto(self._prev_mag, spec)

        with self._lock: vad_m = self._vad_onnx; sem_m = self._sem_onnx
        if vad_m is not None:
            try: sp_raw = vad_m.infer(frame_512)
            except Exception as exc:
                self.vad_error = f"VAD runtime error: {exc}"
                sp_raw = float(np.clip((e_voc - 0.35) * 1.9 * (1.0 - 0.75 * flatness) * (1.0 - 0.9 * e_sub), 0.0, 1.0))
        else: sp_raw = float(np.clip((e_voc - 0.35) * 1.9 * (1.0 - 0.75 * flatness) * (1.0 - 0.9 * e_sub), 0.0, 1.0))

        sky_raw = float(np.clip(e_air * 1.65 + flatness * 0.65 * (1.0 - sp_raw), 0.0, 1.0))
        sub_raw = float(np.clip((e_sub - 0.22) * 2.4 * min(1.0, rms * 6.0), 0.0, 1.0))
        ring_raw = float(np.clip((1.0 - sp_raw) * (0.45 + 0.55 * min(1.0, rms * 5.0)) * (1.0 - 0.5 * e_sub), 0.0, 1.0))
        if sem_m is not None:
            self._sem_buf[:-512] = self._sem_buf[512:]; self._sem_buf[-512:] = frame_512; self._sem_hop_cnt += 1
            if self._sem_hop_cnt >= 8:
                self._sem_hop_cnt = 0
                try:
                    sky_o, sub_o, ring_o = sem_m.infer(self._sem_buf)
                    sky_raw = 0.65 * sky_o + 0.35 * sky_raw; sub_raw = 0.65 * sub_o + 0.35 * sub_raw; ring_raw = 0.65 * ring_o + 0.35 * ring_raw
                except Exception as exc: self.semantic_error = f"Semantic runtime error: {exc}"

        self.speech_prob = self._smooth_asym(self.speech_prob, sp_raw); self.sky_prob = self._smooth_asym(self.sky_prob, sky_raw)
        self.sub_impact_prob = self._smooth_asym(self.sub_impact_prob, sub_raw); self.ring_prob = self._smooth_asym(self.ring_prob, ring_raw)
        self.onset_density = self._smooth_asym(self.onset_density, min(1.0, flux * 0.5)); self._update_deltas()

        if self.viz_enabled:
            zones = []
            for i, (lo, hi) in enumerate(self._band_slices):
                lvl = max(0.0, min(1.0, (20.0 * math.log10(float(np.mean(spec[lo:hi])) / 12.0 + 1e-6) + 54.0) / 54.0))
                cur = float(self.band_levels[i]); self.band_levels[i] = cur + (0.55 if lvl > cur else 0.18) * (lvl - cur)
                fc = float(self.band_centers_hz[i])
                if fc < 105.0: zones.append("sub")
                elif fc >= 3000.0 and self.sky_prob >= 0.32: zones.append("sky")
                elif 240.0 <= fc <= 3200.0 and self.speech_prob >= 0.42: zones.append("vocal")
                elif self.onset_density >= 0.48 and 110.0 <= fc <= 4000.0: zones.append("drum")
                else: zones.append("ring")
            self.band_zones = zones; self.history.append((self.speech_prob, self.sky_prob, self.sub_impact_prob, self.ring_prob))
        self.frames_processed += 1; self.last_infer_ms = (time.perf_counter() - t0) * 1000.0

    def _update_deltas(self):
        self.vocal_lock_delta = 0.18 * self.speech_prob - 0.06 * self.ring_prob
        self.wrap_delta = 0.14 * self.ring_prob - 0.10 * self.speech_prob
        self.height_delta = 0.20 * self.sky_prob - 0.16 * self.speech_prob
        self.room_er_delta = 0.18 * max(self.sky_prob, self.ring_prob) - 0.20 * self.speech_prob
        self.sub_boost_db = 2.5 * self.sub_impact_prob

    def _worker_loop(self):
        while self._running:
            worked = False
            while self.ring.pop_into(self._frame): self.process_frame_16k(self._frame); worked = True
            if not worked: time.sleep(0.008)

    def apply_to_upmixer(self, upmixer, params):
        if params is None: return
        if (str(params["ai_mode"]) if "ai_mode" in params else "off") == "off": return
        strength = float(params["ai_conductor_strength"]) if "ai_conductor_strength" in params else 0.7
        sky_w = float(params["ai_semantic_height"]) if "ai_semantic_height" in params else 0.65
        if strength <= 1e-4: return
        upmixer.vocal_lock = max(0.0, min(1.0, upmixer.vocal_lock + strength * self.vocal_lock_delta))
        upmixer.surround_wrap = max(0.0, min(1.0, upmixer.surround_wrap + strength * self.wrap_delta))
        upmixer.height_lift = max(0.0, min(1.0, upmixer.height_lift + strength * sky_w * self.height_delta))
        upmixer.room_er = max(0.0, min(1.0, upmixer.room_er + strength * self.room_er_delta))

    def viz_snapshot(self) -> Dict[str, object]:
        return {"band_levels": self.band_levels.copy(), "band_zones": list(self.band_zones), "band_centers_hz": self.band_centers_hz, "history": list(self.history)}

    def status_dict(self) -> Dict[str, object]:
        return {
            "vad_backend": self.vad_backend, "vad_error": self.vad_error, "semantic_backend": self.semantic_backend, "semantic_error": self.semantic_error,
            "speech_prob": round(float(self.speech_prob), 3), "sky_prob": round(float(self.sky_prob), 3),
            "sub_impact_prob": round(float(self.sub_impact_prob), 3), "ring_prob": round(float(self.ring_prob), 3),
            "onset_density": round(float(self.onset_density), 3),
            "vocal_lock_delta": round(float(self.vocal_lock_delta), 3), "wrap_delta": round(float(self.wrap_delta), 3),
            "height_delta": round(float(self.height_delta), 3), "room_er_delta": round(float(self.room_er_delta), 3),
            "sub_boost_db": round(float(self.sub_boost_db), 2), "infer_ms": round(float(self.last_infer_ms), 3),
            "frames": int(self.frames_processed), "running": bool(self._running),
        }
