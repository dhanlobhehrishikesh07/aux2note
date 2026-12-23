"""
track.py
A single, fully independent audio track/strip.

There is no forced "master loop" here: every track owns its own audio clip,
its own position (offset) on the shared timeline, and its own loop on/off
switch. You can freely drag a track along the timeline to line it up with
any other track, exactly like clips in a normal audio editor.
"""

from fractions import Fraction
import math
import os
import shutil
import subprocess
import uuid
import numpy as np

from effects import EffectsChain
from spatial_audio import SpatialConfig

TRACK_COLORS = ["#00FF66", "#00CFFF", "#FF9900", "#FF3388", "#B266FF", "#FFEE33", "#33FFDD"]
COMPRESSED_EXTS = (".mp3", ".m4a", ".aac", ".ogg", ".opus", ".webm", ".wma", ".flac")


def _probe_duration_sec(filepath):
    """Best-effort container duration in seconds via ffprobe or soundfile.info, else None."""
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            r = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", filepath],
                capture_output=True, text=True, timeout=10,
            )
            if r.returncode == 0 and r.stdout.strip():
                val = float(r.stdout.strip())
                if math.isfinite(val) and val > 0.0:
                    return val
        except Exception:
            pass
    try:
        import soundfile as sf
        info = sf.info(filepath)
        if getattr(info, "duration", 0.0) > 0.0:
            return float(info.duration)
    except Exception:
        pass
    return None


def _probe_channels(filepath):
    """Best-effort source channel count via ffprobe or soundfile.info (default 2)."""
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            r = subprocess.run(
                [ffprobe, "-v", "error", "-select_streams", "a:0",
                 "-show_entries", "stream=channels",
                 "-of", "default=noprint_wrappers=1:nokey=1", filepath],
                capture_output=True, text=True, timeout=10,
            )
            if r.returncode == 0 and r.stdout.strip():
                ch = int(r.stdout.strip().splitlines()[0])
                if ch >= 1:
                    return ch
        except Exception:
            pass
    try:
        import soundfile as sf
        info = sf.info(filepath)
        ch = int(getattr(info, "channels", 0) or 0)
        if ch >= 1:
            return ch
    except Exception:
        pass
    return 2


def _decode_with_ffmpeg(filepath, target_sr, channels=1):
    """Decode any audio/video file to mono or stereo float32 directly at `target_sr` via ffmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    ac = 2 if int(channels) >= 2 else 1
    cmd = [
        ffmpeg, "-v", "error", "-i", filepath,
        "-vn", "-ac", str(ac), "-ar", str(int(target_sr)),
        "-f", "f32le", "-acodec", "pcm_f32le", "pipe:1",
    ]
    r = subprocess.run(cmd, capture_output=True, timeout=120)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg decode failed: {err or 'exit ' + str(r.returncode)}")
    raw = r.stdout
    stride = 4 * ac
    n_bytes = (len(raw) // stride) * stride
    if n_bytes == 0:
        return np.zeros((0, 2), dtype=np.float32) if ac == 2 else np.zeros(0, dtype=np.float32)
    arr = np.frombuffer(raw[:n_bytes], dtype="<f4").copy()
    return arr.reshape(-1, 2) if ac == 2 else arr


def decode_audio_file(filepath, target_sr, keep_stereo=False):
    """Decode `filepath` to float32 at `target_sr` (mono by default, or stereo `(N, 2)` when
    `keep_stereo=True` and the source has >= 2 channels)."""
    target_sr = int(round(float(target_sr)))
    ext = os.path.splitext(str(filepath))[1].lower()
    warnings = []
    expected_dur = _probe_duration_sec(filepath)
    want_ch = 2 if (keep_stereo and _probe_channels(filepath) >= 2) else 1

    data = None
    src_sr = None
    decoder = "soundfile"
    resampled = False

    if ext in COMPRESSED_EXTS and shutil.which("ffmpeg"):
        try:
            data = _decode_with_ffmpeg(filepath, target_sr, channels=want_ch)
            src_sr = target_sr
            decoder = "ffmpeg"
        except Exception as exc:
            warnings.append(f"ffmpeg failed ({exc}); fell back to soundfile")
            data = None

    if data is None:
        import soundfile as sf
        raw, sr = sf.read(filepath, dtype="float32", always_2d=False)
        src_sr = int(round(float(sr)))
        if raw.ndim > 1 and keep_stereo and raw.shape[1] >= 2:
            left = np.asarray(raw[:, 0], dtype=np.float32)
            right = np.asarray(raw[:, 1], dtype=np.float32)
            if src_sr != target_sr and len(left) > 0:
                left = resample_buffer(left, src_sr, target_sr)
                right = resample_buffer(right, src_sr, target_sr)
                resampled = True
            data = np.column_stack((left, right)).astype(np.float32)
        else:
            if raw.ndim > 1:
                raw = raw.mean(axis=1)
            if src_sr != target_sr and len(raw) > 0:
                data = resample_buffer(raw, src_sr, target_sr)
                resampled = True
            else:
                data = np.asarray(raw, dtype=np.float32)
        decoder = "soundfile"

    if data.dtype != np.float32:
        data = data.astype(np.float32)

    ch_out = 2 if (data.ndim == 2 and data.shape[1] >= 2) else 1
    dur = len(data) / float(target_sr) if target_sr > 0 else 0.0
    if expected_dur is not None and expected_dur > 0.0 and dur > 0.0:
        diff = abs(dur - expected_dur)
        if diff > max(1.0, 0.01 * expected_dur):
            warnings.append(
                f"decoded duration {dur:.2f}s differs from container duration {expected_dur:.2f}s "
                f"(possible VBR MP3 header issue; convert to 48 kHz WAV or install ffmpeg)"
            )

    info = {
        "decoder": decoder,
        "source_sr": src_sr,
        "target_sr": target_sr,
        "channels": ch_out,
        "duration_sec": dur,
        "expected_duration_sec": expected_dur,
        "resampled": resampled,
        "warnings": warnings,
    }
    return data, info


class Track:
    _color_cycle = 0
    REC_INITIAL_SECONDS = 300      # 5 minutes allocated when recording starts

    def __init__(self, name, sample_rate):
        self.id = uuid.uuid4().hex[:8]
        self.name = name
        self.sample_rate = sample_rate

        self.buffer = np.zeros(0, dtype=np.float32)   # mono mixdown (waveforms, 3D objects, legacy)
        self.stereo_buffer = None                      # optional (N, 2) float32 stereo for imported songs -> STEREO-PAE 6.1.2
        self.offset = 0                                # start position on the shared timeline (samples)

        self.loop_enabled = False   # per-track "loop this clip" checkbox
        self.gain = 1.0             # linear volume/intensity, 0..2
        self.pan = 0.0              # -1 (L) .. +1 (R)
        self.mute = False
        self.solo = False
        self.armed = False          # armed to receive the next recording
        self.recording = False

        self.color = TRACK_COLORS[Track._color_cycle % len(TRACK_COLORS)]
        Track._color_cycle += 1

        self.effects = EffectsChain(sample_rate)
        self.effects_r = EffectsChain(sample_rate)
        self._fx_r_sig = None
        self.spatial = SpatialConfig()
        self.send_to_heights = False
        self._spatial_panner = None

        self._rec_buf = np.zeros(0, dtype=np.float32)   # pre-allocated take buffer
        self._rec_pos = 0
        self._rec_skip = 0          # head samples to drop (latency compensation before time 0)
        self.tail_samples_left = 0  # delay/reverb tail still ringing (audio thread)
        self.peaks_cache = None     # (num_px, min, max) cache for waveform drawing
        self.peak = 0.0             # post-fader level of the last block; the engine writes it (T014, T028)
        self.last_import_info = None

    # ------------------------------------------------------------------ #
    # Basic properties
    # ------------------------------------------------------------------ #
    @property
    def length(self):
        return len(self.buffer)

    @property
    def has_stereo(self):
        sb = self.stereo_buffer
        return sb is not None and sb.ndim == 2 and sb.shape[1] >= 2 and len(sb) == len(self.buffer) and len(sb) > 0

    def sync_stereo_fx(self):
        d = self.effects.to_dict()
        if d != self._fx_r_sig:
            self.effects_r.from_dict(d)
            self._fx_r_sig = d

    @property
    def end_offset(self):
        return self.offset + self.length

    def duration_sec(self):
        return self.length / float(self.sample_rate)

    # ------------------------------------------------------------------ #
    # Sample-rate conversion (prevents speed/pitch drift on rate change)
    # ------------------------------------------------------------------ #
    def resample_to(self, new_sample_rate):
        """Convert this track's audio buffer, offset, and FX chain to `new_sample_rate`."""
        old_sr = int(round(float(self.sample_rate)))
        new_sr = int(round(float(new_sample_rate)))
        if old_sr <= 0 or new_sr <= 0 or old_sr == new_sr:
            return False
        if self.has_stereo:
            l = resample_buffer(self.stereo_buffer[:, 0], old_sr, new_sr)
            r = resample_buffer(self.stereo_buffer[:, 1], old_sr, new_sr)
            self.stereo_buffer = np.column_stack((l, r)).astype(np.float32)
            self.buffer = (0.5 * (l + r)).astype(np.float32)
        elif self.length > 0:
            self.buffer = resample_buffer(self.buffer, old_sr, new_sr)
            self.stereo_buffer = None
        if self.offset != 0:
            self.offset = int(round(self.offset * (float(new_sr) / float(old_sr))))
        fx_state = self.effects.to_dict()
        self.effects = EffectsChain(new_sr)
        self.effects.from_dict(fx_state)
        self.effects_r = EffectsChain(new_sr)
        self.effects_r.from_dict(fx_state)
        self._fx_r_sig = fx_state
        self.sample_rate = new_sr
        self.peaks_cache = None
        if hasattr(self, "_gain_smooth"):
            self._gain_smooth = None
        if hasattr(self, "_mono_smooth"):
            self._mono_smooth = None
        return True

    # ------------------------------------------------------------------ #
    # Recording
    # ------------------------------------------------------------------ #
    def start_recording(self, at_sample, latency_samples=0):
        """Begin a brand new recording for this track."""
        latency_samples = max(0, int(latency_samples))
        offset = int(at_sample) - latency_samples
        self._rec_skip = 0
        if offset < 0:
            self._rec_skip = -offset
            offset = 0
        self.buffer = np.zeros(0, dtype=np.float32)
        self.stereo_buffer = None
        self.offset = offset
        self._rec_buf = np.zeros(int(self.sample_rate * self.REC_INITIAL_SECONDS), dtype=np.float32)
        self._rec_pos = 0
        self.peaks_cache = None
        self.recording = True      # set last: the callback may see it at once

    def feed_recording(self, block):
        """Called from the audio thread. Copies into the pre-allocated buffer."""
        if self._rec_skip:
            k = min(self._rec_skip, len(block))
            self._rec_skip -= k
            block = block[k:]
        n = len(block)
        if n == 0:
            return
        buf = self._rec_buf
        pos = self._rec_pos
        end = pos + n
        if end > len(buf):                       # last-resort emergency growth
            self._grow(max(end, len(buf) * 2))
            buf = self._rec_buf
        buf[pos:end] = block
        self._rec_pos = end

    def _grow(self, new_len):
        old = self._rec_buf
        new = np.zeros(int(new_len), dtype=np.float32)
        pos0 = self._rec_pos
        new[:pos0] = old[:pos0]
        self._rec_buf = new
        pos1 = self._rec_pos
        if pos1 > pos0:
            new[pos0:pos1] = old[pos0:pos1]

    def ensure_capacity(self, seconds_ahead=60.0):
        """UI-thread housekeeping: keep at least `seconds_ahead` of free space."""
        if not self.recording:
            return False
        free = len(self._rec_buf) - self._rec_pos
        if free < self.sample_rate * seconds_ahead:
            self._grow(len(self._rec_buf) * 2)
            return True
        return False

    def stop_recording(self):
        """Commit the take: trim the pre-allocated buffer, no concatenate."""
        self.recording = False
        pos = self._rec_pos
        if pos > 0:
            if pos * 2 >= len(self._rec_buf):
                self.buffer = self._rec_buf[:pos]
            else:
                self.buffer = self._rec_buf[:pos].copy()
        self._rec_buf = np.zeros(0, dtype=np.float32)
        self._rec_pos = 0
        self.peaks_cache = None

    # ------------------------------------------------------------------ #
    # Import
    # ------------------------------------------------------------------ #
    def import_audio(self, filepath, at_sample=0):
        data, info = decode_audio_file(filepath, self.sample_rate, keep_stereo=True)
        if data.ndim == 2 and data.shape[1] >= 2:
            self.stereo_buffer = np.ascontiguousarray(data[:, :2], dtype=np.float32)
            self.buffer = (0.5 * (self.stereo_buffer[:, 0] + self.stereo_buffer[:, 1])).astype(np.float32)
        else:
            self.stereo_buffer = None
            self.buffer = np.asarray(data, dtype=np.float32)
        self.offset = int(at_sample)
        self.peaks_cache = None
        self.last_import_info = info
        return info

    def load_from_array(self, array, offset):
        arr = np.asarray(array, dtype=np.float32)
        if arr.ndim == 2 and arr.shape[1] >= 2:
            self.stereo_buffer = np.ascontiguousarray(arr[:, :2], dtype=np.float32)
            self.buffer = (0.5 * (self.stereo_buffer[:, 0] + self.stereo_buffer[:, 1])).astype(np.float32)
        else:
            self.stereo_buffer = None
            self.buffer = arr
        self.offset = offset
        self.peaks_cache = None

    # ------------------------------------------------------------------ #
    # Playback: gather `count` samples of this track's contribution
    # starting at absolute timeline sample `timeline_pos`.
    # ------------------------------------------------------------------ #
    def get_stereo_samples(self, timeline_pos, count):
        """Return `(left, right)` float32 arrays of length `count` (true stereo if present, else mono pair)."""
        if not self.has_stereo:
            m = self.get_samples(timeline_pos, count)
            return m, m
        sb = self.stereo_buffer
        blen = len(sb)
        if self.loop_enabled:
            rel_start = (timeline_pos - self.offset) % blen
            idx = (rel_start + np.arange(count)) % blen
            return sb[idx, 0], sb[idx, 1]
        start = timeline_pos - self.offset
        end = start + count
        out_l = np.zeros(count, dtype=np.float32)
        out_r = np.zeros(count, dtype=np.float32)
        src_start = max(start, 0)
        src_end = min(end, blen)
        if src_start < src_end:
            dst_start = src_start - start
            dst_end = dst_start + (src_end - src_start)
            out_l[dst_start:dst_end] = sb[src_start:src_end, 0]
            out_r[dst_start:dst_end] = sb[src_start:src_end, 1]
        return out_l, out_r

    def get_samples(self, timeline_pos, count):
        if self.length == 0:
            return np.zeros(count, dtype=np.float32)

        if self.loop_enabled:
            rel_start = (timeline_pos - self.offset) % self.length
            idx = (rel_start + np.arange(count)) % self.length
            return self.buffer[idx]

        start = timeline_pos - self.offset
        end = start + count
        out = np.zeros(count, dtype=np.float32)
        src_start = max(start, 0)
        src_end = min(end, self.length)
        if src_start < src_end:
            dst_start = src_start - start
            dst_end = dst_start + (src_end - src_start)
            out[dst_start:dst_end] = self.buffer[src_start:src_end]
        return out

    def read_into(self, timeline_pos, dst):
        """Zero-allocation gather into pre-allocated 1D float32 `dst`."""
        n = len(dst)
        blen = len(self.buffer)
        if blen == 0 or n == 0:
            dst.fill(0.0)
            return False
        if self.loop_enabled:
            rel = (timeline_pos - self.offset) % blen
            if rel + n <= blen:
                dst[:] = self.buffer[rel:rel + n]
            else:
                idx = (rel + np.arange(n)) % blen
                dst[:] = self.buffer[idx]
            return True
        start = timeline_pos - self.offset
        end = start + n
        if end <= 0 or start >= blen:
            dst.fill(0.0)
            return False
        if start >= 0 and end <= blen:
            dst[:] = self.buffer[start:end]
            return True
        dst.fill(0.0)
        src_start = max(start, 0)
        src_end = min(end, blen)
        dst_start = src_start - start
        dst[dst_start:dst_start + (src_end - src_start)] = self.buffer[src_start:src_end]
        return True

    # ------------------------------------------------------------------ #
    # Waveform peaks for drawing (min/max per pixel column)
    # ------------------------------------------------------------------ #
    def compute_peaks(self, num_px):
        if self.length == 0 or num_px <= 0:
            return np.zeros(0), np.zeros(0)
        if self.peaks_cache is not None and self.peaks_cache[0] == num_px:
            return self.peaks_cache[1], self.peaks_cache[2]

        chunk = max(1, self.length // num_px)
        trimmed = self.buffer[: chunk * (self.length // chunk)] if chunk > 1 else self.buffer
        if len(trimmed) == 0:
            trimmed = self.buffer
        try:
            reshaped = trimmed[: chunk * (len(trimmed) // chunk)].reshape(-1, chunk)
            mins = reshaped.min(axis=1)
            maxs = reshaped.max(axis=1)
        except ValueError:
            mins = np.array([self.buffer.min()])
            maxs = np.array([self.buffer.max()])

        self.peaks_cache = (num_px, mins, maxs)
        return mins, maxs

    # ------------------------------------------------------------------ #
    # Serialization helpers (audio bytes handled separately by project_io)
    # ------------------------------------------------------------------ #
    def to_meta_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "offset": self.offset,
            "gain": self.gain,
            "pan": self.pan,
            "mute": self.mute,
            "solo": self.solo,
            "loop_enabled": self.loop_enabled,
            "color": self.color,
            "effects": self.effects.to_dict(),
            "spatial": self.spatial.to_dict(),
            "send_to_heights": bool(self.send_to_heights),
        }

    def load_meta_dict(self, d):
        self.send_to_heights = bool(d.get("send_to_heights", False))
        self.id = d.get("id", self.id)
        self.name = d.get("name", self.name)
        self.offset = d.get("offset", 0)
        self.gain = d.get("gain", 1.0)
        self.pan = d.get("pan", 0.0)
        self.mute = d.get("mute", False)
        self.solo = d.get("solo", False)
        self.loop_enabled = d.get("loop_enabled", False)
        self.color = d.get("color", self.color)
        if "effects" in d:
            self.effects.from_dict(d["effects"])
        if "spatial" in d:
            self.spatial.from_dict(d["spatial"])


def resample_buffer(data, src_sr, dst_sr):
    """High-quality anti-aliased polyphase resampler (`scipy.signal.resample_poly`).

    Uses exact reduced integer ratios (e.g., 160/147 for 44.1 -> 48 kHz) so duration
    and pitch remain exact with zero drift. Falls back to exact-ratio linear interpolation
    if SciPy is unavailable.
    """
    arr = np.asarray(data, dtype=np.float32)
    src_sr = int(round(float(src_sr)))
    dst_sr = int(round(float(dst_sr)))
    if src_sr <= 0 or dst_sr <= 0 or src_sr == dst_sr or arr.size == 0:
        return arr.copy() if arr.dtype != np.float32 else arr

    dst_len = max(1, int(round(arr.size * (float(dst_sr) / float(src_sr)))))
    try:
        from scipy.signal import resample_poly
        g = math.gcd(dst_sr, src_sr)
        up, down = dst_sr // g, src_sr // g
        if up > 2000 or down > 2000:
            frac = Fraction(dst_sr, src_sr).limit_denominator(1000)
            up, down = frac.numerator, frac.denominator
        y = resample_poly(arr.astype(np.float64), up, down, padtype="line").astype(np.float32)
        if len(y) > dst_len:
            y = y[:dst_len]
        elif len(y) < dst_len:
            y = np.pad(y, (0, dst_len - len(y)), mode="constant")
        return y
    except Exception:
        return _resample_linear(arr, src_sr, dst_sr)


def _resample_linear(data, src_sr, dst_sr):
    """Exact-ratio linear-interpolation resampler fallback (no endpoint skew)."""
    arr = np.asarray(data, dtype=np.float32)
    src_sr = float(src_sr)
    dst_sr = float(dst_sr)
    if src_sr <= 0 or dst_sr <= 0 or src_sr == dst_sr or len(arr) == 0:
        return arr
    dst_len = max(1, int(round(len(arr) * (dst_sr / src_sr))))
    src_idx = np.arange(dst_len, dtype=np.float64) * (src_sr / dst_sr)
    src_idx = np.minimum(src_idx, float(len(arr) - 1))
    return np.interp(src_idx, np.arange(len(arr), dtype=np.float64), arr).astype(np.float32)
