import math
"""
live_pc_input.py  (Live Looper Pro v2.0 — Phase A1: Live PC Audio & 3-Clock Drift Sync)

Captures live Windows system audio (YouTube, Spotify, movies, games) from an
isolated capture source (VB-Audio Virtual Cable, VoiceMeeter virtual output,
or an unused hardware endpoint via PyAudioWPatch WASAPI loopback) and feeds it
into `AudioEngine` through a lock-free SPSC `DriftCompensatedRing` + `DriftEstimator`.
"""

import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from drift_sync import STATE_LOST
from dual_output import DriftCompensatedRing

DEFAULT_IN_TARGET_MS = 36.0
DEFAULT_IN_CAPACITY_MS = 320.0

VIRTUAL_HINTS = (
    "cable output", "vb-audio", "voicemeeter", "virtual cable", "virtual audio",
    "blackhole", "loopback", "monitor", "hdmi", "displayport", "nvidia high definition",
    "amd high definition", "intel(r) display",
)


def _norm(text: Any) -> str:
    return str(text or "").strip().lower()


def _base_device_token(name: str) -> str:
    s = _norm(name)
    for tok in ("[loopback]", "(loopback)", "loopback"):
        s = s.replace(tok, "")
    return " ".join(s.split())


def is_virtual_or_isolated_name(name: str) -> bool:
    s = _norm(name)
    return any(h in s for h in VIRTUAL_HINTS)


def validate_live_pc_source(
    capture_name: str,
    primary_out_name: str = "",
    usb_out_name: str = "",
    backend: str = "sounddevice",
) -> Tuple[bool, str]:
    cap = _norm(capture_name)
    if not cap:
        return False, "No live PC capture source selected."
    cap_base = _base_device_token(cap)
    if "stereo mix" in cap:
        if primary_out_name and ("realtek" in _norm(primary_out_name) or "speakers" in _norm(primary_out_name)):
            return (
                False,
                "Feedback risk: 'Stereo Mix' captures the same Realtek output bus. "
                "Use VB-Cable (CABLE Output) or an unused muted HDMI monitor loopback for zero feedback.",
            )
    for role, out_nm in (("primary output", primary_out_name), ("USB output", usb_out_name)):
        out_base = _base_device_token(out_nm)
        if not out_base:
            continue
        if out_base == cap_base or (len(out_base) >= 6 and (out_base in cap_base or cap_base in out_base)):
            if "cable output" in cap and "cable input" in out_base:
                continue
            return (
                False,
                f"Feedback blocked: '{capture_name}' shares the active {role} '{out_nm}'. "
                "Route Windows/browser audio to VB-Cable (CABLE Input) or an unused HDMI/DP "
                "monitor output and capture that isolated device instead.",
            )
    if "ab17x" in cap and "loopback" in cap:
        return False, "Feedback blocked: AB17X USB Loopback shares your 6.1.2 height/sub output dongle."
    return True, "isolated"


def enumerate_live_pc_sources(
    sd_module: Any = None,
    pawp_module: Any = None,
    primary_out_name: str = "",
    usb_out_name: str = "",
    target_sr: int = 48000,
) -> List[Dict[str, Any]]:
    sources: List[Dict[str, Any]] = []

    if pawp_module is None:
        try:
            import pyaudiowpatch as pawp_module  # type: ignore
        except Exception:
            pawp_module = None
    if pawp_module is not None:
        pa = None
        try:
            pa = pawp_module.PyAudio()
            for dev in pa.get_loopback_device_info_generator():
                name = str(dev.get("name", ""))
                ok, reason = validate_live_pc_source(
                    name, primary_out_name=primary_out_name, usb_out_name=usb_out_name,
                    backend="wasapi_loopback",
                )
                sources.append({
                    "id": int(dev.get("index", -1)),
                    "name": name,
                    "backend": "wasapi_loopback",
                    "hostapi": "WASAPI Loopback",
                    "channels": int(dev.get("maxInputChannels", 2)),
                    "default_sr": int(round(float(dev.get("defaultSampleRate", 48000.0)))),
                    "sr_match": abs(int(round(float(dev.get("defaultSampleRate", 48000.0)))) - int(target_sr)) <= 1,
                    "safe": bool(ok),
                    "reason": reason,
                    "recommended": bool(ok and is_virtual_or_isolated_name(name) and abs(int(round(float(dev.get("defaultSampleRate", 48000.0)))) - int(target_sr)) <= 1),
                })
        except Exception:
            pass
        finally:
            if pa is not None:
                try:
                    pa.terminate()
                except Exception:
                    pass

    if sd_module is None:
        try:
            import sounddevice as sd_module  # type: ignore
        except Exception:
            sd_module = None
    if sd_module is not None:
        try:
            devs = list(sd_module.query_devices())
            apis = list(sd_module.query_hostapis())
            for idx, dev in enumerate(devs):
                max_in = int(dev.get("max_input_channels", 0))
                if max_in <= 0:
                    continue
                name = str(dev.get("name", ""))
                ha_idx = int(dev.get("hostapi", -1))
                ha_name = str(apis[ha_idx].get("name", "")) if 0 <= ha_idx < len(apis) else ""
                ok, reason = validate_live_pc_source(
                    name, primary_out_name=primary_out_name, usb_out_name=usb_out_name,
                    backend="sounddevice",
                )
                is_wasapi = "wasapi" in ha_name.lower()
                sources.append({
                    "id": int(idx),
                    "name": name,
                    "backend": "sounddevice",
                    "hostapi": ha_name or "sounddevice",
                    "channels": max_in,
                    "default_sr": int(round(float(dev.get("default_samplerate", 48000.0)))),
                    "sr_match": abs(int(round(float(dev.get("default_samplerate", 48000.0)))) - int(target_sr)) <= 1,
                    "safe": bool(ok),
                    "reason": reason,
                    "recommended": bool(ok and is_virtual_or_isolated_name(name) and (is_wasapi or not ha_name) and abs(int(round(float(dev.get("default_samplerate", 48000.0)))) - int(target_sr)) <= 1),
                })
        except Exception:
            pass

    def _rank(s: Dict[str, Any]):
        nm = s["name"].lower()
        is_16ch = ("16ch" in nm) or (int(s["channels"]) > 2)
        is_direct_cable_out = ("cable output" in nm) and (not is_16ch) and (s["backend"] == "sounddevice")
        is_loopback = (s["backend"] == "wasapi_loopback") or ("loopback" in nm)
        return (
            0 if s["safe"] else 1,
            0 if s.get("sr_match", True) else 1,
            0 if s["recommended"] else 1,
            0 if is_direct_cable_out else (1 if (not is_16ch and not is_loopback) else (2 if not is_16ch else 3)),
            0 if ("wasapi" in s["hostapi"].lower() or s["backend"] == "wasapi_loopback") else 1,
            0 if int(s["channels"]) == 2 else (1 if int(s["channels"]) > 2 else 2),
            nm,
        )

    sources.sort(key=_rank)
    return sources


def find_live_pc_source(
    sources: Sequence[Dict[str, Any]],
    device_name: str,
    backend: str = "auto",
) -> Optional[Dict[str, Any]]:
    want = _norm(device_name)
    want_be = _norm(backend)
    if not want:
        return None
    best = None
    for s in sources:
        nm = _norm(s.get("name", ""))
        be = _norm(s.get("backend", ""))
        be_ok = (want_be in ("", "auto")) or (be == want_be)
        if nm == want:
            if be_ok:
                return dict(s)
            if best is None:
                best = dict(s)
        elif want in nm and be_ok and best is None:
            best = dict(s)
    return best


class LivePCInputBridge:
    """3rd-clock drift-compensated live stereo capture bridge feeding `AudioEngine`."""

    def __init__(
        self,
        device_id: Optional[int] = None,
        sample_rate: int = 48000,
        block_size: int = 256,
        device_name: str = "",
        backend: str = "sounddevice",
        hostapi_name: str = "",
        channels: int = 2,
        target_ms: float = DEFAULT_IN_TARGET_MS,
        initial_ratio: float = 1.0,
        gain_db: float = 0.0,
        on_lost=None,
    ):
        self.device_id = None if device_id is None else int(device_id)
        self.device_name = str(device_name or "")
        self.backend = str(backend or "sounddevice")
        self.hostapi_name = str(hostapi_name or "")
        self.sample_rate = int(sample_rate)
        self.block_size = int(block_size)
        self.channels = max(1, int(channels))
        self.ring = DriftCompensatedRing(
            sample_rate=float(sample_rate),
            target_ms=float(target_ms),
            capacity_ms=DEFAULT_IN_CAPACITY_MS,
            max_block=max(4096, int(block_size) * 4),
            initial_ratio=float(initial_ratio),
        )
        self._stream = None
        self._pa = None
        self.is_active = False
        self.lost = False
        self._on_lost = on_lost
        self._last_cb_perf = 0.0
        self._started_perf = 0.0
        self.actual_samplerate = float(sample_rate)
        self.actual_latency_ms = 0.0
        self.gain_db = float(max(-24.0, min(12.0, float(gain_db))))
        self.gain_lin = float(10.0 ** (self.gain_db / 20.0))
        self.auto_lufs = False
        self.auto_lufs_target_db = -16.0
        self._lufs_rms_ema = 0.16
        self._lufs_seeded = False
        self.auto_gain_db = 0.0
        self._auto_gain_lin = 1.0
        self.peak_l = 0.0
        self.peak_r = 0.0
        self._cap_scratch = np.zeros((max(4096, int(block_size) * 8), 2), dtype=np.float32)

    def set_gain_db(self, db: float):
        v = float(max(-24.0, min(12.0, float(db))))
        self.gain_db = v
        self.gain_lin = float(10.0 ** (v / 20.0))

    def set_auto_lufs(self, enabled: bool, target_db: float = -16.0):
        self.auto_lufs = bool(enabled)
        self.auto_lufs_target_db = float(max(-24.0, min(-8.0, float(target_db))))
        self._lufs_seeded = False
        if not self.auto_lufs:
            self.auto_gain_db = 0.0
            self._auto_gain_lin = 1.0

    def start(self, sd_module: Any = None, pawp_module: Any = None,
              primary_out_name: str = "", usb_out_name: str = ""):
        self.stop()
        ok, reason = validate_live_pc_source(
            self.device_name or f"ID {self.device_id}",
            primary_out_name=primary_out_name,
            usb_out_name=usb_out_name,
            backend=self.backend,
        )
        if not ok:
            raise RuntimeError(reason)

        self.ring.reset(initial_ratio=self.ring.estimator.initial_ratio)
        self.ring.prime_silence()
        self.lost = False
        self._last_cb_perf = 0.0
        self.peak_l = self.peak_r = 0.0

        if self.backend == "wasapi_loopback":
            if pawp_module is None:
                import pyaudiowpatch as pawp_module  # type: ignore
            self._start_pawp(pawp_module)
        elif self.backend == "synthetic":
            self.actual_samplerate = float(self.sample_rate)
            self.actual_latency_ms = 0.0
            self._started_perf = time.perf_counter()
            self.is_active = True
        else:
            if sd_module is None:
                import sounddevice as sd_module  # type: ignore
            self._start_sd(sd_module)

    def _start_sd(self, sd_module: Any):
        if self.device_id is None:
            raise RuntimeError("No sounddevice input ID specified for Live PC capture.")
        ch = min(2, max(1, int(self.channels)))
        kw = dict(
            device=self.device_id,
            samplerate=self.sample_rate,
            blocksize=self.block_size,
            channels=ch,
            dtype="float32",
            latency="low",
            callback=self._sd_callback,
            finished_callback=self._on_stream_finished,
        )
        try:
            st = sd_module.InputStream(**kw)
        except TypeError:
            kw.pop("finished_callback", None)
            st = sd_module.InputStream(**kw)
        actual_sr = float(getattr(st, "samplerate", self.sample_rate) or self.sample_rate)
        if abs(actual_sr - float(self.sample_rate)) > 1.0:
            try:
                st.close()
            except Exception:
                pass
            raise RuntimeError(
                f"Live PC input opened at {actual_sr:.0f} Hz instead of engine rate {self.sample_rate} Hz. "
                f"Set the capture device format to {self.sample_rate} Hz in Windows Sound Settings."
            )
        self.actual_samplerate = actual_sr
        try:
            self.actual_latency_ms = float(getattr(st, "latency", 0.0) or 0.0) * 1000.0
        except Exception:
            self.actual_latency_ms = 0.0
        st.start()
        self._stream = st
        self._started_perf = time.perf_counter()
        self.is_active = True

    def _start_pawp(self, pawp_module: Any):
        if self.device_id is None:
            raise RuntimeError("No PyAudioWPatch loopback index specified for Live PC capture.")
        pa = pawp_module.PyAudio()
        try:
            dev_info = pa.get_device_info_by_index(self.device_id)
            ch = max(1, int(dev_info.get("maxInputChannels", 2)))
            dev_sr = int(round(float(dev_info.get("defaultSampleRate", self.sample_rate))))
            if abs(dev_sr - self.sample_rate) > 1:
                raise RuntimeError(
                    f"WASAPI Loopback '{self.device_name}' runs at {dev_sr} Hz (engine is {self.sample_rate} Hz). "
                    f"Set that Windows output device to {self.sample_rate} Hz."
                )
            self._pawp_ch = ch
            st = pa.open(
                format=pawp_module.paFloat32,
                channels=ch,
                rate=dev_sr,
                frames_per_buffer=self.block_size,
                input=True,
                input_device_index=self.device_id,
                stream_callback=self._pawp_callback,
            )
            st.start_stream()
            self._pa = pa
            self._stream = st
            self.actual_samplerate = float(dev_sr)
            self.actual_latency_ms = (self.block_size / float(dev_sr)) * 1000.0
            self._started_perf = time.perf_counter()
            self.is_active = True
        except Exception:
            try:
                pa.terminate()
            except Exception:
                pass
            raise

    def _on_stream_finished(self):
        if self.is_active:
            self.lost = True
            self.is_active = False
            self.ring.estimator.notify_lost()
            if self._on_lost is not None:
                try:
                    self._on_lost()
                except Exception:
                    pass

    def _push_stereo_zero_alloc(self, raw_2d: np.ndarray, frames: int, perf_t: float, status_flag: int = 0):
        n = int(frames)
        if n <= 0:
            return
        if n > self._cap_scratch.shape[0]:
            self._cap_scratch = np.zeros((n, 2), dtype=np.float32)
        dst = self._cap_scratch[:n]
        ch = raw_2d.shape[1] if raw_2d.ndim >= 2 else 1
        if ch >= 2:
            np.copyto(dst[:, 0], raw_2d[:n, 0])
            np.copyto(dst[:, 1], raw_2d[:n, 1])
        else:
            src = raw_2d[:n, 0] if raw_2d.ndim >= 2 else raw_2d[:n]
            np.copyto(dst[:, 0], src)
            np.copyto(dst[:, 1], src)
        self.ring.push(dst, frames=n, perf_t=perf_t, status_flag=status_flag)

    def _sd_callback(self, indata, frames, time_info, status):
        now = time.perf_counter()
        self._last_cb_perf = now
        self._push_stereo_zero_alloc(indata, frames, now, status_flag=1 if status else 0)

    def _pawp_callback(self, in_data, frame_count, time_info, status_flags):
        now = time.perf_counter()
        self._last_cb_perf = now
        if not self.is_active:
            return (None, 1)
        arr = np.frombuffer(in_data, dtype=np.float32)
        ch = getattr(self, "_pawp_ch", 2)
        if ch > 0 and arr.size >= frame_count * ch:
            mat = arr[:frame_count * ch].reshape(frame_count, ch)
            self._push_stereo_zero_alloc(mat, frame_count, now, status_flag=1 if status_flags else 0)
        return (None, 0)

    def inject_block(self, stereo_or_mono: np.ndarray, perf_t: Optional[float] = None, status_flag: int = 0):
        now = time.perf_counter() if perf_t is None else float(perf_t)
        self._last_cb_perf = now
        arr = np.asarray(stereo_or_mono, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr[:, None]
        self._push_stereo_zero_alloc(arr, arr.shape[0], now, status_flag=status_flag)

    def pull(self, out_2ch: np.ndarray, frames: int, perf_t: Optional[float] = None, status_flag: int = 0) -> bool:
        n = int(frames)
        if not self.is_active or n <= 0:
            if n > 0:
                out_2ch[:n].fill(0.0)
            self.peak_l = self.peak_r = 0.0
            return False
        self.ring.pull(out_2ch, n, perf_t=perf_t, status_flag=status_flag)
        g = self.gain_lin
        if self.auto_lufs:
            # Silence-gated (-50 dBFS) fast-seeding EBU R128-style RMS auto-leveller
            rms_in = float(np.sqrt(np.mean(out_2ch[:n] * out_2ch[:n])))
            if rms_in > 0.00316:  # > -50 dBFS active program gate
                dt_s = float(n) / max(1.0, float(self.sample_rate))
                if not self._lufs_seeded:
                    self._lufs_rms_ema = rms_in
                    self._lufs_seeded = True
                else:
                    a_rms = 1.0 - math.exp(-dt_s / (0.18 if rms_in > self._lufs_rms_ema else 0.45))
                    self._lufs_rms_ema = self._lufs_rms_ema + a_rms * (rms_in - self._lufs_rms_ema)
                cur_db = 20.0 * math.log10(max(self._lufs_rms_ema, 1e-6))
                tgt_trim = max(-6.0, min(14.0, self.auto_lufs_target_db - cur_db))
                a_g = 1.0 - math.exp(-dt_s / (0.15 if tgt_trim < self.auto_gain_db else 0.40))
                self.auto_gain_db = self.auto_gain_db + a_g * (tgt_trim - self.auto_gain_db)
                self._auto_gain_lin = float(10.0 ** (self.auto_gain_db / 20.0))
            g = g * self._auto_gain_lin
            pk_raw = float(np.max(np.abs(out_2ch[:n])))
            if pk_raw * g > 0.92:
                g = 0.92 / max(pk_raw, 1e-6)
        if g != 1.0:
            np.multiply(out_2ch[:n], np.float32(g), out=out_2ch[:n])
        l_col = out_2ch[:n, 0]
        r_col = out_2ch[:n, 1]
        hi_l, lo_l = float(l_col.max()), float(l_col.min())
        hi_r, lo_r = float(r_col.max()), float(r_col.min())
        self.peak_l = hi_l if hi_l > -lo_l else -lo_l
        self.peak_r = hi_r if hi_r > -lo_r else -lo_r
        return True

    def is_stalled(self, timeout_s: float = 1.5, now_perf: Optional[float] = None) -> bool:
        if self.lost:
            return True
        if not self.is_active or self.backend == "synthetic":
            return False
        now = time.perf_counter() if now_perf is None else float(now_perf)
        ref = self._last_cb_perf if self._last_cb_perf > 0.0 else self._started_perf
        if ref > 0.0 and (now - ref) > float(timeout_s):
            self.lost = True
            self.ring.estimator.notify_lost()
            return True
        return False

    def stop(self):
        self.is_active = False
        st = self._stream
        self._stream = None
        if st is not None:
            for fn_name in ("stop_stream", "stop", "close"):
                fn = getattr(st, fn_name, None)
                if fn is not None:
                    try:
                        fn()
                    except Exception:
                        pass
        pa = self._pa
        self._pa = None
        if pa is not None:
            try:
                pa.terminate()
            except Exception:
                pass
        self.peak_l = self.peak_r = 0.0

    def stats(self) -> Dict[str, Any]:
        s = self.ring.stats()
        s["ppm"] = float(-s.get("ppm", 0.0))
        s["ms_per_min"] = float(-s.get("ms_per_min", 0.0))
        s.update(
            device_id=self.device_id,
            device_name=self.device_name,
            backend=self.backend,
            hostapi=self.hostapi_name,
            active=bool(self.is_active),
            lost=bool(self.lost),
            actual_samplerate=float(self.actual_samplerate),
            actual_latency_ms=float(self.actual_latency_ms),
            gain_db=float(self.gain_db),
            auto_lufs=bool(self.auto_lufs),
            auto_gain_db=round(float(self.auto_gain_db), 1),
            peak_l=float(self.peak_l),
            peak_r=float(self.peak_r),
        )
        if self.lost:
            s["state"] = STATE_LOST
        return s
