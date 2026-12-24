"""ai_conductor.py (Phase C2 / v091: 0 ms Multi-Model AI Scene Conductor + YAMNet 521-Class ONNX)"""
from collections import deque
import csv, math, os, threading, time
from typing import Any, Dict, List, Optional, Tuple
import numpy as np


# Keyword-based AudioSet 521-class -> 6.1.2 physical spatial zone ontology
_SKY_KEYWORDS = (
    "rain", "raindrop", "thunderstorm", "thunder", "aircraft", "airplane", "propeller",
    "helicopter", "jet engine", "bird", "chirp", "tweet", "crow", "owl", "wind",
    "fireworks", "choir", "bell", "chime", "wind chime", "singing bowl",
)
_SUB_KEYWORDS = (
    "explosion", "boom", "gunshot", "gunfire", "thunder", "rumble", "bass drum",
    "drum", "kick", "timpani", "engine", "earthquake", "artillery", "cannon",
    "sub-bass", "bass guitar", "double bass",
)
_RING_KEYWORDS = (
    "crowd", "applause", "cheering", "chatter", "babble", "traffic", "ocean", "waves",
    "surf", "stream", "waterfall", "water", "forest", "rustling leaves", "whoosh",
    "swoosh", "swish", "tornado", "wind noise", "reverb", "echo", "ambient", "outside",
    "wilderness", "concert", "stadium", "orchestra", "music",
)
_MOVING_KEYWORDS = (
    "aircraft", "airplane", "propeller", "helicopter", "jet", "vehicle", "car passing",
    "race car", "motorcycle", "train", "siren", "ambulance", "police car", "fire engine",
    "whoosh", "swoosh", "fly", "buzz", "insect", "bee", "mosquito", "bird flight", "wings",
)
_SPEECH_KEYWORDS = (
    "speech", "narration", "monologue", "conversation", "singing", "whispering",
    "laughter", "chuckle", "shout", "yell", "screaming",
)


def classify_yamnet_scores_612(
    scores_521: np.ndarray,
    class_names: List[str],
    zone_masks: Optional[Dict[str, np.ndarray]] = None,
) -> Dict[str, Any]:
    """Map a 521-class YAMNet probability vector into 6.1.2 spatial zone probabilities & top events."""
    sc = np.asarray(scores_521, dtype=np.float32).ravel()
    n = min(len(sc), len(class_names)) if class_names else len(sc)
    if n == 0:
        return {"sky": 0.0, "sub": 0.0, "ring": 0.0, "moving": 0.0, "speech": 0.0, "top_events": []}

    if zone_masks is not None:
        def _zone(k: str) -> float:
            m = zone_masks.get(k)
            if m is None or len(m) == 0:
                return 0.0
            vals = sc[m]
            if vals.size == 0:
                return 0.0
            # Combine strongest class + top-3 sum boost for confident scene detection
            mx = float(np.max(vals))
            s3 = float(np.sum(np.sort(vals)[-3:]))
            return float(np.clip(max(mx, 0.55 * s3), 0.0, 1.0))

        sky_p = _zone("sky")
        sub_p = _zone("sub")
        ring_p = _zone("ring")
        mov_p = _zone("moving")
        sp_p = _zone("speech")
    else:
        sky_p = sub_p = ring_p = mov_p = sp_p = 0.0

    # Top 3 meaningful events (skip generic "Silence" if something active exists)
    top_idx = np.argsort(sc[:n])[::-1][:6]
    top_events: List[Tuple[str, float]] = []
    for idx in top_idx:
        p = float(sc[idx])
        if p < 0.08:
            break
        nm = class_names[int(idx)] if int(idx) < len(class_names) else f"Class {int(idx)}"
        if nm.lower() == "silence" and len(top_events) > 0:
            continue
        top_events.append((nm, round(p, 3)))
        if len(top_events) >= 3:
            break
    return {
        "sky": sky_p, "sub": sub_p, "ring": ring_p, "moving": mov_p, "speech": sp_p,
        "top_events": top_events,
    }


def build_yamnet_zone_masks(class_names: List[str]) -> Dict[str, np.ndarray]:
    """Precompute fast integer index arrays for each 6.1.2 spatial zone."""
    zones = {"sky": [], "sub": [], "ring": [], "moving": [], "speech": []}
    for i, raw in enumerate(class_names):
        lo = raw.strip().lower()
        if any(k in lo for k in _SKY_KEYWORDS):
            zones["sky"].append(i)
        if any(k in lo for k in _SUB_KEYWORDS):
            zones["sub"].append(i)
        if any(k in lo for k in _RING_KEYWORDS):
            zones["ring"].append(i)
        if any(k in lo for k in _MOVING_KEYWORDS):
            zones["moving"].append(i)
        if any(k in lo for k in _SPEECH_KEYWORDS):
            zones["speech"].append(i)
    return {k: np.array(v, dtype=np.int32) for k, v in zones.items()}


def load_yamnet_class_map(csv_path: str) -> List[str]:
    names: List[str] = []
    if os.path.isfile(csv_path):
        try:
            with open(csv_path, "r", encoding="utf-8", errors="replace") as fh:
                reader = csv.reader(fh)
                header = next(reader, None)
                for row in reader:
                    if len(row) >= 3:
                        names.append(row[2].strip())
        except Exception:
            names = []
    if not names:
        # Canonical fallback indices if CSV was not copied (covers Speech, Music, Bird, Rain, Thunder, Aircraft, Explosion)
        names = [f"AudioSet_{i}" for i in range(521)]
        for idx, nm in (
            (0, "Speech"), (24, "Singing"), (106, "Bird"), (107, "Bird vocalization"),
            (132, "Music"), (156, "Drum"), (160, "Bass drum"), (277, "Wind"),
            (279, "Thunderstorm"), (280, "Thunder"), (282, "Rain"), (283, "Raindrop"),
            (288, "Ocean"), (300, "Vehicle"), (316, "Siren"), (328, "Aircraft"),
            (329, "Aircraft engine"), (330, "Jet engine"), (331, "Propeller"),
            (332, "Helicopter"), (333, "Fixed-wing aircraft"), (420, "Explosion"),
            (421, "Gunshot"), (425, "Fireworks"), (426, "Boom"), (480, "Whoosh"),
            (63, "Applause"), (64, "Cheering"), (65, "Crowd"),
        ):
            if idx < len(names):
                names[idx] = nm
    return names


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


class _YamnetOnnxWrapper:
    """Google YAMNet 521-Class AudioSet ONNX wrapper (supports fixed [15600] & dynamic [N] waveform graphs)."""

    WIN_SAMPLES = 15600  # 0.975 s @ 16 kHz

    def __init__(self, model_path: str, class_map_path: str = ""):
        import onnxruntime as ort  # type: ignore
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1; opts.inter_op_num_threads = 1
        opts.enable_mem_pattern = True; opts.log_severity_level = 3
        self.sess = ort.InferenceSession(model_path, sess_options=opts, providers=["CPUExecutionProvider"])
        inp0 = self.sess.get_inputs()[0]
        self._in_name = inp0.name
        self._in_shape = list(inp0.shape)
        self._needs_batch_dim = (len(self._in_shape) == 2)
        self.class_names = load_yamnet_class_map(class_map_path)
        self.zone_masks = build_yamnet_zone_masks(self.class_names)
        # Warm-up inference
        _ = self.infer(np.zeros(self.WIN_SAMPLES, dtype=np.float32))

    def infer(self, win_16k: np.ndarray) -> Dict[str, Any]:
        w = np.asarray(win_16k, dtype=np.float32).ravel()
        if w.size < self.WIN_SAMPLES:
            buf = np.zeros(self.WIN_SAMPLES, dtype=np.float32)
            buf[-w.size:] = w
            w = buf
        elif w.size > self.WIN_SAMPLES:
            w = w[-self.WIN_SAMPLES:]
        feed = w.reshape(1, -1) if self._needs_batch_dim else w
        outs = self.sess.run(None, {self._in_name: feed})
        scores = np.asarray(outs[0], dtype=np.float32)
        if scores.ndim >= 2:
            scores = np.mean(scores, axis=0)
        return classify_yamnet_scores_612(scores, self.class_names, self.zone_masks)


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
    FRAME_16K = 512; N_VIZ_BANDS = 32; YAMNET_WIN = 15600

    def __init__(self, sample_rate: int = 48000, models_dir: Optional[str] = None):
        self.sr = int(sample_rate); self.models_dir = models_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
        self.ring = _LockFreeMono16kRing(sample_rate=self.sr); self._lock = threading.Lock()
        self._vad_onnx = self._sem_onnx = self._yamnet_onnx = None
        self.vad_backend = "formant_dsp"; self.vad_error = ""; self.semantic_backend = "multiband_dsp"; self.semantic_error = ""
        self.reload_models()

        self._frame = np.zeros(self.FRAME_16K, dtype=np.float32); self._win = np.hanning(self.FRAME_16K).astype(np.float32)
        self._freqs = np.fft.rfftfreq(self.FRAME_16K, d=1.0 / 16000.0).astype(np.float32); self._prev_mag = np.zeros(self.FRAME_16K // 2 + 1, dtype=np.float32)
        self._b_sub = (self._freqs >= 30.0) & (self._freqs < 120.0); self._b_voc = (self._freqs >= 250.0) & (self._freqs < 3200.0); self._b_air = (self._freqs >= 3800.0) & (self._freqs < 7800.0)
        self._sem_buf = np.zeros(4096, dtype=np.float32); self._sem_hop_cnt = 0
        self._yam_buf = np.zeros(self.YAMNET_WIN, dtype=np.float32); self._yam_hop_cnt = 0
        self._yam_last: Dict[str, Any] = {"sky": 0.0, "sub": 0.0, "ring": 0.0, "moving": 0.0, "speech": 0.0, "top_events": []}
        self.yamnet_infer_ms = 0.0

        edges = np.geomspace(30.0, 7800.0, self.N_VIZ_BANDS + 1); self.band_centers_hz = np.sqrt(edges[:-1] * edges[1:]).astype(np.float32)
        self._band_slices: List[Tuple[int, int]] = []; n_bins = len(self._freqs)
        for i in range(self.N_VIZ_BANDS):
            lo = max(1, min(n_bins - 1, int(np.searchsorted(self._freqs, edges[i]))))
            hi = max(lo + 1, min(n_bins, int(np.searchsorted(self._freqs, edges[i + 1]))))
            self._band_slices.append((lo, hi))

        self.viz_enabled = False; self.band_levels = np.zeros(self.N_VIZ_BANDS, dtype=np.float32)
        self.band_zones = ["ring"] * self.N_VIZ_BANDS; self.history = deque(maxlen=120)
        self.speech_prob = self.sky_prob = self.sub_impact_prob = self.ring_prob = self.onset_density = 0.0
        self.moving_obj_prob = 0.0
        self.top_events: List[Tuple[str, float]] = []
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

            self._yamnet_onnx = None; self._sem_onnx = None
            self.semantic_backend = "multiband_dsp"; self.semantic_error = ""
            yam_p = os.path.join(self.models_dir, "yamnet.onnx")
            yam_csv = os.path.join(self.models_dir, "yamnet_class_map.csv")
            sem_p = os.path.join(self.models_dir, "semantic_scene.onnx")
            if os.path.isfile(yam_p):
                try:
                    self._yamnet_onnx = _YamnetOnnxWrapper(yam_p, yam_csv)
                    self.semantic_backend = "yamnet_521_onnx"
                except ImportError:
                    self.semantic_error = "onnxruntime not installed (click 'Install onnxruntime' in Setup tab)"
                except Exception as exc:
                    self.semantic_error = f"YAMNet ONNX load error: {exc}"
            elif os.path.isfile(sem_p):
                try: self._sem_onnx = _SemanticOnnxWrapper(sem_p); self.semantic_backend = "semantic_scene_onnx"
                except Exception as exc: self.semantic_error = f"Semantic ONNX load error: {exc}"
        return {"vad_backend": self.vad_backend, "vad_error": self.vad_error, "semantic_backend": self.semantic_backend, "semantic_error": self.semantic_error}

    def start(self):
        if self._running: return
        self._running = True
        self._thread = threading.Thread(target=self._worker_loop, name="AI-Conductor-0ms", daemon=True); self._thread.start()

    def stop(self):
        self._running = False; th = self._thread; self._thread = None
        if th is not None and th.is_alive(): th.join(timeout=0.3)

    def reset(self):
        self.ring.reset(); self._prev_mag.fill(0.0); self._sem_buf.fill(0.0); self._sem_hop_cnt = 0
        self._yam_buf.fill(0.0); self._yam_hop_cnt = 0
        self._yam_last = {"sky": 0.0, "sub": 0.0, "ring": 0.0, "moving": 0.0, "speech": 0.0, "top_events": []}
        with self._lock:
            if self._vad_onnx is not None: self._vad_onnx.reset()
        self.speech_prob = self.sky_prob = self.sub_impact_prob = self.ring_prob = self.onset_density = 0.0
        self.moving_obj_prob = 0.0; self.top_events = []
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
            self.onset_density = self._smooth_asym(self.onset_density, 0.0); self.moving_obj_prob = self._smooth_asym(self.moving_obj_prob, 0.0)
            self._update_deltas()
            if self.viz_enabled: self.band_levels *= np.float32(0.80); self.history.append((self.speech_prob, self.sky_prob, self.sub_impact_prob, self.ring_prob))
            self.frames_processed += 1; self.last_infer_ms = (time.perf_counter() - t0) * 1000.0; return

        spec = np.abs(np.fft.rfft(frame_512 * self._win)).astype(np.float32); pwr = spec * spec; tot_p = float(np.sum(pwr)) + 1e-12
        e_sub = float(np.sum(pwr[self._b_sub])) / tot_p; e_voc = float(np.sum(pwr[self._b_voc])) / tot_p; e_air = float(np.sum(pwr[self._b_air])) / tot_p
        flatness = float(np.clip(math.exp(float(np.mean(np.log(pwr[2:] + 1e-12)))) / (float(np.mean(pwr[2:])) + 1e-12), 0.0, 1.0))
        flux = float(np.mean(np.maximum(0.0, spec - self._prev_mag))) / (float(np.mean(spec)) + 1e-6); np.copyto(self._prev_mag, spec)

        with self._lock:
            vad_m = self._vad_onnx; sem_m = self._sem_onnx; yam_m = self._yamnet_onnx
        if vad_m is not None:
            try: sp_raw = vad_m.infer(frame_512)
            except Exception as exc:
                self.vad_error = f"VAD runtime error: {exc}"
                sp_raw = float(np.clip((e_voc - 0.35) * 1.9 * (1.0 - 0.75 * flatness) * (1.0 - 0.9 * e_sub), 0.0, 1.0))
        else:
            sp_raw = float(np.clip((e_voc - 0.35) * 1.9 * (1.0 - 0.75 * flatness) * (1.0 - 0.9 * e_sub), 0.0, 1.0))

        sky_raw = float(np.clip(e_air * 1.65 + flatness * 0.65 * (1.0 - sp_raw), 0.0, 1.0))
        sub_raw = float(np.clip((e_sub - 0.22) * 2.4 * min(1.0, rms * 6.0), 0.0, 1.0))
        ring_raw = float(np.clip((1.0 - sp_raw) * (0.45 + 0.55 * min(1.0, rms * 5.0)) * (1.0 - 0.5 * e_sub), 0.0, 1.0))
        mov_raw = float(np.clip(flux * 0.45 * (1.0 - 0.5 * sp_raw) + 0.35 * flatness, 0.0, 1.0))

        if yam_m is not None:
            self._yam_buf[:-512] = self._yam_buf[512:]
            self._yam_buf[-512:] = frame_512
            self._yam_hop_cnt += 1
            # Run YAMNet every 15 hops (~0.48 s) -> < 1.5% of 1 core!
            if self._yam_hop_cnt >= 15:
                self._yam_hop_cnt = 0
                try:
                    ty0 = time.perf_counter()
                    self._yam_last = yam_m.infer(self._yam_buf)
                    self.yamnet_infer_ms = (time.perf_counter() - ty0) * 1000.0
                    self.top_events = list(self._yam_last.get("top_events", []))
                except Exception as exc:
                    self.semantic_error = f"YAMNet runtime error: {exc}"
            yl = self._yam_last
            sky_raw = float(np.clip(0.75 * float(yl.get("sky", 0.0)) + 0.25 * sky_raw, 0.0, 1.0))
            sub_raw = float(np.clip(0.65 * float(yl.get("sub", 0.0)) + 0.35 * sub_raw, 0.0, 1.0))
            ring_raw = float(np.clip(0.65 * float(yl.get("ring", 0.0)) + 0.35 * ring_raw, 0.0, 1.0))
            mov_raw = float(np.clip(0.75 * float(yl.get("moving", 0.0)) + 0.25 * mov_raw, 0.0, 1.0))
        elif sem_m is not None:
            self._sem_buf[:-512] = self._sem_buf[512:]; self._sem_buf[-512:] = frame_512; self._sem_hop_cnt += 1
            if self._sem_hop_cnt >= 8:
                self._sem_hop_cnt = 0
                try:
                    sky_o, sub_o, ring_o = sem_m.infer(self._sem_buf)
                    sky_raw = 0.65 * sky_o + 0.35 * sky_raw; sub_raw = 0.65 * sub_o + 0.35 * sub_raw; ring_raw = 0.65 * ring_o + 0.35 * ring_raw
                except Exception as exc: self.semantic_error = f"Semantic runtime error: {exc}"
        else:
            # Friendly DSP acoustic scene label when YAMNet isn't downloaded yet
            dsp_ev = []
            if sky_raw > 0.35: dsp_ev.append(("Sky/Air", round(sky_raw, 2)))
            if sub_raw > 0.35: dsp_ev.append(("Sub Impact", round(sub_raw, 2)))
            if sp_raw > 0.45: dsp_ev.append(("Dialogue", round(sp_raw, 2)))
            if ring_raw > 0.35: dsp_ev.append(("360° Ring", round(ring_raw, 2)))
            dsp_ev.sort(key=lambda x: -x[1])
            self.top_events = dsp_ev[:2]

        self.speech_prob = self._smooth_asym(self.speech_prob, sp_raw); self.sky_prob = self._smooth_asym(self.sky_prob, sky_raw)
        self.sub_impact_prob = self._smooth_asym(self.sub_impact_prob, sub_raw); self.ring_prob = self._smooth_asym(self.ring_prob, ring_raw)
        self.onset_density = self._smooth_asym(self.onset_density, min(1.0, flux * 0.5))
        self.moving_obj_prob = self._smooth_asym(self.moving_obj_prob, mov_raw)
        self._update_deltas()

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
        ev_str = " · ".join(f"{nm} {int(round(p * 100))}%" for nm, p in self.top_events[:2]) if self.top_events else ""
        return {
            "vad_backend": self.vad_backend, "vad_error": self.vad_error,
            "semantic_backend": self.semantic_backend, "semantic_error": self.semantic_error,
            "speech_prob": round(float(self.speech_prob), 3), "sky_prob": round(float(self.sky_prob), 3),
            "sub_impact_prob": round(float(self.sub_impact_prob), 3), "ring_prob": round(float(self.ring_prob), 3),
            "moving_obj_prob": round(float(self.moving_obj_prob), 3),
            "onset_density": round(float(self.onset_density), 3),
            "top_events": list(self.top_events), "top_event_str": ev_str,
            "yamnet_infer_ms": round(float(self.yamnet_infer_ms), 2),
            "vocal_lock_delta": round(float(self.vocal_lock_delta), 3), "wrap_delta": round(float(self.wrap_delta), 3),
            "height_delta": round(float(self.height_delta), 3), "room_er_delta": round(float(self.room_er_delta), 3),
            "sub_boost_db": round(float(self.sub_boost_db), 2), "infer_ms": round(float(self.last_infer_ms), 3),
            "frames": int(self.frames_processed), "running": bool(self._running),
        }
