"""
audio_engine.py
The real-time core: owns the sounddevice stream, the shared timeline playhead,
and mixes every independent Track together every callback. There is no single
"master loop" buffer - each track supplies its own samples for the current
playhead position, and the *engine* only optionally wraps the shared playhead
around a loop region if the user has switched the transport Loop checkbox on.
"""

import threading
import numpy as np
import sounddevice as sd

from effects import EffectsChain


class AudioEngine:
    def __init__(self, sample_rate=48000, block_size=256, log=None):
        self.sample_rate = sample_rate
        self.block_size = block_size
        self._log = log or (lambda *a, **k: None)

        self.stream = None
        self.is_active = False

        self.tracks = []
        self.lock = threading.RLock()

        # Transport state
        self.playhead = 0
        self.is_playing = False
        self.loop_enabled = False      # the bottom "Loop" checkbox
        self.loop_start = 0
        self.loop_end = 0              # 0 means "use full arrangement length"

        self.master_gain = 1.0
        self.master_fx_l = EffectsChain(sample_rate)
        self.master_fx_r = EffectsChain(sample_rate)
        self.master_fx_l.eq.enabled = True
        self.master_fx_r.eq.enabled = True

        # Loopback checkboxes:
        #  - input_monitor_enabled ("inline" loopback): always hear the raw
        #    live input through the output, even when nothing is armed.
        #  - record_with_output_enabled ("outline" loopback): while
        #    recording, blend the current master output back into what gets
        #    captured, so the new take includes everything already playing.
        self.input_monitor_enabled = False
        self.record_with_output_enabled = False
        self.monitor_gain = 1.0

        self.peak_l = 0.0
        self.peak_r = 0.0
        self.input_peak = 0.0

    # ------------------------------------------------------------------ #
    # Device / stream lifecycle
    # ------------------------------------------------------------------ #
    def list_devices(self):
        devices = sd.query_devices()
        inputs, outputs = [], []
        for idx, dev in enumerate(devices):
            api_name = sd.query_hostapis(dev["hostapi"])["name"]
            label = f"ID {idx}: {dev['name']}  [{api_name}]"
            if dev["max_input_channels"] > 0:
                inputs.append((idx, label))
            if dev["max_output_channels"] > 0:
                outputs.append((idx, label))
        return inputs, outputs

    def probe_all_devices(self):
        """Full inventory of every audio driver/device the OS exposes, for
        the startup diagnostic log - not filtered to any one host API."""
        rows = []
        try:
            devices = sd.query_devices()
            hostapis = sd.query_hostapis()
            default_in, default_out = sd.default.device
        except Exception as e:
            return rows, str(e)

        for idx, dev in enumerate(devices):
            api_name = hostapis[dev["hostapi"]]["name"] if dev["hostapi"] < len(hostapis) else "?"
            rows.append({
                "id": idx,
                "name": dev["name"],
                "driver": api_name,
                "max_in": dev["max_input_channels"],
                "max_out": dev["max_output_channels"],
                "default_sr": dev.get("default_samplerate", 0.0),
                "is_default_in": idx == default_in,
                "is_default_out": idx == default_out,
            })
        return rows, None

    def open_stream(self, in_device, out_device):
        self.close_stream()
        self.stream = sd.Stream(
            device=(in_device, out_device),
            samplerate=self.sample_rate,
            blocksize=self.block_size,
            channels=(1, 2),
            dtype="float32",
            callback=self._callback,
        )
        self.stream.start()
        self.is_active = True
        self.is_playing = True

    def close_stream(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        self.is_active = False
        self.is_playing = False

    def latency_ms(self):
        if self.stream is None:
            return 0.0
        try:
            return (self.stream.latency[0] + self.stream.latency[1]) * 1000.0
        except Exception:
            return 0.0

    # ------------------------------------------------------------------ #
    # Track management
    # ------------------------------------------------------------------ #
    def add_track(self, track):
        with self.lock:
            self.tracks.append(track)
            self._recompute_loop_end()

    def remove_track(self, track):
        with self.lock:
            if track in self.tracks:
                self.tracks.remove(track)
            self._recompute_loop_end()

    def arrangement_length(self):
        with self.lock:
            if not self.tracks:
                return 0
            return max((t.end_offset for t in self.tracks), default=0)

    def _recompute_loop_end(self):
        if self.loop_end == 0 or self.loop_end < self.arrangement_length():
            self.loop_end = self.arrangement_length()

    # ------------------------------------------------------------------ #
    # Transport controls
    # ------------------------------------------------------------------ #
    def play(self):
        self.is_playing = True

    def stop(self):
        self.is_playing = False

    def rewind(self):
        with self.lock:
            self.playhead = self.loop_start

    def set_playhead_seconds(self, seconds):
        with self.lock:
            self.playhead = max(0, int(seconds * self.sample_rate))

    def set_loop_enabled(self, enabled):
        self.loop_enabled = enabled
        if enabled:
            self._recompute_loop_end()

    def arm_track(self, track, armed=True):
        with self.lock:
            if armed:
                for t in self.tracks:
                    if t is not track:
                        t.armed = False
                        t.recording = False
            track.armed = armed
            if not armed:
                track.recording = False

    def start_recording_armed(self):
        with self.lock:
            for t in self.tracks:
                if t.armed:
                    t.start_recording(self.playhead)

    def stop_recording_armed(self):
        with self.lock:
            for t in self.tracks:
                if t.recording:
                    t.stop_recording()
            self._recompute_loop_end()

    # ------------------------------------------------------------------ #
    # The real-time callback
    # ------------------------------------------------------------------ #
    def _callback(self, indata, outdata, frames, time_info, status):
        if status:
            self._log(f"Stream status: {status}", "WARN")

        input_signal = indata[:, 0].astype(np.float32) if indata.shape[1] > 0 else np.zeros(frames, dtype=np.float32)
        self.input_peak = float(np.max(np.abs(input_signal))) if frames else 0.0

        mix_l = np.zeros(frames, dtype=np.float32)
        mix_r = np.zeros(frames, dtype=np.float32)

        with self.lock:
            pos = self.playhead
            any_solo = any(t.solo for t in self.tracks)
            armed_recording = [t for t in self.tracks if t.armed and t.recording]

            # 1) Mix every already-existing, non-recording track first, so the
            #    "outline" loopback below can capture what's already playing.
            for t in self.tracks:
                if t in armed_recording:
                    continue
                samples = t.get_samples(pos, frames)
                if np.any(samples):
                    samples = t.effects.process(samples)
                active = (not t.mute) and (not any_solo or t.solo)
                if active:
                    l_gain, r_gain = _pan_gains(t.gain, t.pan)
                    mix_l += samples * l_gain
                    mix_r += samples * r_gain

            # 2) "Outline" loopback: what's already playing gets folded into
            #    the material captured by any armed/recording track.
            existing_mono = (mix_l + mix_r) * 0.5 if self.record_with_output_enabled else None

            for t in armed_recording:
                capture = input_signal
                if existing_mono is not None:
                    capture = np.clip(capture + existing_mono, -1.0, 1.0)
                t.feed_recording(capture)
                monitored = t.effects.process(capture.copy())
                active = (not t.mute) and (not any_solo or t.solo)
                if active:
                    l_gain, r_gain = _pan_gains(t.gain, t.pan)
                    mix_l += monitored * l_gain
                    mix_r += monitored * r_gain

            # 3) "Inline" loopback: always let the raw live input through to
            #    the output, independent of arming/recording.
            if self.input_monitor_enabled:
                mono_in = input_signal * self.monitor_gain
                mix_l += mono_in
                mix_r += mono_in

            # Master bus: EQ + soft limiter
            mix_l = self.master_fx_l.eq.process(mix_l) * self.master_gain
            mix_r = self.master_fx_r.eq.process(mix_r) * self.master_gain
            mix_l = np.tanh(mix_l)
            mix_r = np.tanh(mix_r)

            self.peak_l = float(np.max(np.abs(mix_l))) if frames else 0.0
            self.peak_r = float(np.max(np.abs(mix_r))) if frames else 0.0

            if self.is_playing:
                pos += frames
                if self.loop_enabled:
                    region_len = max(1, self.loop_end - self.loop_start)
                    pos = self.loop_start + ((pos - self.loop_start) % region_len)
                self.playhead = pos

        outdata[:, 0] = mix_l
        if outdata.shape[1] > 1:
            outdata[:, 1] = mix_r


def _pan_gains(gain, pan):
    pan = max(-1.0, min(1.0, pan))
    l_gain = gain * (1.0 - max(pan, 0.0))
    r_gain = gain * (1.0 + min(pan, 0.0))
    return l_gain, r_gain
