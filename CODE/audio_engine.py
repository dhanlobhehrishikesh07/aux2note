"""
audio_engine.py
The real-time core: owns the sounddevice stream, the shared timeline playhead,
and mixes every independent Track together every callback. There is no single
"master loop" buffer - each track supplies its own samples for the current
playhead position, and the *engine* only optionally wraps the shared playhead
around a loop region if the user has switched the transport Loop checkbox on.
"""

import math
import threading
import time
import numpy as np
import sounddevice as sd

from dataclasses import replace

from effects import EffectsChain, InputCleanup, ParamSmoother, soft_limit
from stream_config import StreamConfig, build_ladder, check_same_hostapi, check_out_channels
from settings_store import default_device_ids
from telemetry import Telemetry, short_mode
import latency_core
from split_stream import SplitStream
from debug_log import TestSignal
from speaker_test import MultiChannelTestSignal, SingleSpeakerToneSignal, TEST_INFO as SPEAKER_TEST_INFO
from desk_quad import casio_column_map, ORIENT_BACK
from output_router import OutputRouter
from spatial_params import PARAM_BY_KEY
from dual_output import DualOutputBridge, EarAlignmentDelay, LR4SubTap, lr4_group_delay_ms
from live_pc_input import LivePCInputBridge, enumerate_live_pc_sources, find_live_pc_source
from upmix_612 import Upmixer612
from ai_conductor import AISceneConductor
from ai_worker import AIStemBridge
from ai_stem_router import StemDomeRouter, _StemSyncDelay
from spatial_doa_decoder import SpatialDOA360
from spatial_cinema_fx import CinemaLFESubHarmonic, AdaptiveRoomFDN612
from quad_mixer import (QuadMixer, active_speaker_set, quad_decision, quad_reason,
                        KIND_3D, KIND_L, KIND_R, AMBIENCE_KEY, LEVEL_KEYS)
from spatial_audio import SpatialPanner, SpatialRoomFX, DelayBankSpatialMixer
from spatial_scene import SpatialSceneV2 as SpatialScene
from spatial_propagation import PropagationProcessor
from spatial_source import SourcePhysicsProcessor
from spatial_room import VirtualRoomProcessor
from spatial_head_tracking import HeadTrackerSmoother, world_to_head_frame
from spatial_binaural import BatchedBinauralConvolver, CrosstalkCanceller, design_xtc_filters


class AudioEngine:
    def __init__(self, sample_rate=48000, block_size=256, log=None):
        self.sample_rate = sample_rate
        self.block_size = block_size
        self._log = log or (lambda *a, **k: None)

        self.stream = None
        self.is_active = False
        self._clock_warned = False
        self.active_config = None
        self.mode_name = "IDLE"

        # Phase 2: the audio callback NEVER takes a lock. It reads one
        # immutable tuple (_tracks_view). UI code builds a new tuple and swaps
        # the reference (a single atomic assignment in Python). `lock` only
        # serialises UI-side changes against each other (save, add, arm ...).
        self._tracks_view = ()
        self.lock = threading.RLock()

        # Latency compensation (samples). Phase 5 fills it from calibration;
        # Phase 4 adds a field to type it in.
        self.record_latency_samples = 0

        # Pre-allocated callback scratch arrays (re-made only if `frames` changes)
        self._scratch_frames = 0
        # Output-only mode (no input device): reused silent mono buffer.
        self._out_only_in = np.zeros((max(1, int(block_size)), 1), dtype=np.float32)
        self._mix_l = self._mix_r = self._in_buf = None
        self._room_l = self._room_r = None
        self.spatial_scene = SpatialScene()
        self._spatial_room = SpatialRoomFX(sample_rate)
        self._v3_room = VirtualRoomProcessor(sample_rate)
        self.head_tracker = HeadTrackerSmoother()
        self._spatial_bank = DelayBankSpatialMixer(sample_rate)
        self._sofa_conv = None
        self._xtc_proc = None
        self._xtc_sig = None
        self._batch_src = None
        self._batch_cap = (0, 0)
        # Multi-threaded DAW-style lookahead prefetcher for 12..200+ tracks
        self.lookahead_enabled = True
        self.lookahead_threshold = 12
        self._lookahead = _LookaheadMixer(self)

        # Transport state
        self.playhead = 0
        self.is_playing = False
        self.loop_enabled = False      # the bottom "Loop" checkbox
        self.loop_start = 0
        self.loop_end = 0              # 0 means "use full arrangement length"

        self.master_gain = 1.0
        # rc10 clean-audio helpers (all touched only by the audio thread, except
        # the on/off flag, which the UI may flip at any time)
        self.input_cleanup_enabled = True
        self.input_cleanup = InputCleanup(sample_rate)
        self._master_smooth = ParamSmoother(sample_rate, 8.0)
        self._play_smooth = ParamSmoother(sample_rate, 8.0)
        self._flush_counter = 0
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
        self.sub_peak = 0.0
        self.channel_peaks = None
        self.input_peak = 0.0

        # Phase 4a: plain-number counters, read by the GUI without a lock.
        self.telemetry = Telemetry()
        self._clock_warned = False

        # Phase 5: calibration. `_calib` is set only while a measurement runs
        # (the callback then plays the chirp train instead of the looper mix).
        # `calibration` = {"rtt_ms", "rtt_samples", "key"} of the last good run.
        self._calib = None
        self.calibration = None

        # Phase 6: F12 test signal (None, or a TestSignal played INSTEAD of the mix)
        self._test = None
        self.test_signal_name = None
        # Desk Quad Phase B: speaker test (None, or a MultiChannelTestSignal played
        # INSTEAD of the mix, after calibration and the F12 signal in priority).
        self._speaker_test = None
        self.speaker_test_name = None
        # Desk Quad Phase C: the one place that maps logical speakers FL FR RL RR to output
        # columns (applies `casio_orientation`). Everything writes logical columns.
        self.router = OutputRouter()
        # Desk Quad Phase D2a: live 4-speaker renderer. `_quad` is built on the UI thread
        # (`quad_sync`: at mount, then from `housekeeping`) and only read by the callback.
        self._quad = None           # QuadMixer, or None
        self._quad_want = False     # quad mode wanted right now (also gates the look-ahead worker)
        self._quad_state = None     # last state that was logged
        # Desk Quad Phase D2b: four master FX chains (FL FR RL RR), built on the UI thread by
        # `_quad_fx_sync` (in `quad_sync`, and after every Master FX rack edit); the callback only
        # reads the list.  Same parameters as master_fx_l, separate filter / delay / reverb state.
        self._quad_fx = None
        self._quad_fx_dict = None
        self._quad_fx_flush = 0
        # Mode-switch declick (D2b): the quad mixer of the previous block, the last logical
        # output sample of every block on a 4-channel stream, and whether it is meaningful.
        self._quad_prev = None
        self._last_out = np.zeros(8, dtype=np.float32)
        self._last_out_valid = False
        self.debug_rt = None        # optional DebugLog: callback only counts events

        # Phase 10 (T020): raw capture tap. None, or a CaptureRecorder fed by
        # the callback wrapper. Set and cleared only from the UI thread.
        self.capture = None
        # v072 (6.1.2): Optional secondary 2ch USB output bridge (AB17X USB Audio -> Altec VS4121)
        self.dual_bridge = None
        self._usb_cfg = {"enabled": False, "device_name": "", "hostapi": "", "ratio_cache": {}}
        self.usb_reconnect_needed = False
        self._sub_tap = LR4SubTap(fc_hz=80.0, sample_rate=float(sample_rate), max_block=max(2048, int(block_size)))
        self._ear_delay = EarAlignmentDelay(sample_rate=float(sample_rate), max_ms=200.0, n_channels=6, max_block=max(2048, int(block_size)))
        self._ht_sub_delay = EarAlignmentDelay(sample_rate=float(sample_rate), max_ms=30.0, n_channels=2, max_block=max(2048, int(block_size)))
        self._height_smooth = ParamSmoother(sample_rate, 10.0); self._height_smooth.reset(1.0)
        self._q612_buf = np.zeros((max(2048, int(block_size)), 8), dtype=np.float32)
        self._usb_buf = np.zeros((max(2048, int(block_size)), 2), dtype=np.float32)
        self._usb_zero = np.zeros((max(2048, int(block_size)), 2), dtype=np.float32)
        self._spktest_8ch = np.zeros((max(2048, int(block_size)), 8), dtype=np.float32)
        self._usb_pushed_this_block = False; self._cb_perf_start = 0.0; self._cb_dac_minus_cur = float("nan"); self._cb_status_flag = 0
        self.live_pc_bridge = None
        self._live_pc_cfg = {"enabled": False, "device_name": "", "backend": "auto", "gain_db": 0.0, "ratio_cache": {}}
        self.live_pc_reconnect_needed = False
        self.live_pc_monitor_enabled = True
        self.live_pc_record_enabled = True
        self._upmixer = Upmixer612(sample_rate=float(sample_rate), max_block=max(2048, int(block_size)))
        self._upmix_was_on = False
        self._ai_conductor = AISceneConductor(sample_rate=int(sample_rate))
        self._ai_bridge = AIStemBridge(sample_rate=int(sample_rate), max_block=max(2048, int(block_size)))
        self._ai_router = StemDomeRouter(max_block=max(2048, int(block_size)))
        self._doa_360 = SpatialDOA360(sample_rate=int(sample_rate), max_block=max(2048, int(block_size)))
        self._cinema_lfe = CinemaLFESubHarmonic(sample_rate=int(sample_rate), max_block=max(2048, int(block_size)))
        self._room_fdn = AdaptiveRoomFDN612(sample_rate=int(sample_rate))
        self._doa_pdc = _StemSyncDelay(n_ch=2, max_delay=1024, max_block=max(2048, int(block_size)))
        self._doa_in_buf = np.zeros((max(2048, int(block_size)), 2), dtype=np.float32)
        self._doa_aligned_buf = np.zeros((max(2048, int(block_size)), 2), dtype=np.float32)
        self._idle_silent_blocks = 0
        self._ai_stems_buf = np.zeros((max(2048, int(block_size)), 8), dtype=np.float32)
        self._ai_cfg = {"model_id": "builtin_causal_2stem", "worker_threads": None}
        self._usb_grace_until = 0.0
        self._dome_peaks_8ch = np.zeros(8, dtype=np.float32)
        self._live_pc_buf = np.zeros((max(2048, int(block_size)), 2), dtype=np.float32)
        self._upmix_in_buf = np.zeros((max(2048, int(block_size)), 2), dtype=np.float32)
        self._upmix_out_8ch = np.zeros((max(2048, int(block_size)), 8), dtype=np.float32)
        self._plain_mix_l = np.zeros(max(2048, int(block_size)), dtype=np.float32)
        self._plain_mix_r = np.zeros(max(2048, int(block_size)), dtype=np.float32)
        self._has_plain_upmix = False
        self._live_pc_has_audio = False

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
            default_in, default_out = default_device_ids(hostapis, sd.default.device)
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
                "is_default_in": idx in default_in,
                "is_default_out": idx in default_out,
            })
        return rows, None

    # ---- Stream opening (Phase 1: exclusive mode + fallback ladder) ---- #
    def _build_stream_kwargs(self, cfg):
        """The ONE place that decides the sounddevice.Stream arguments.
        Exclusive mode = WasapiSettings(exclusive=True) on input AND output,
        latency="low", float32, mono in / stereo out."""
        kwargs = dict(
            device=(cfg.in_device, cfg.out_device),
            samplerate=cfg.sample_rate,
            blocksize=cfg.block_size,
            channels=(cfg.channels_in, cfg.channels_out),
            dtype="float32",
            callback=self._callback,
        )
        if cfg.exclusive:
            kwargs["latency"] = cfg.latency
            kwargs["extra_settings"] = (sd.WasapiSettings(exclusive=True),
                                        sd.WasapiSettings(exclusive=True))
        return kwargs

    def _build_output_stream_kwargs(self, cfg):
        """Arguments for `sounddevice.OutputStream` when mounted output-only (no input)."""
        kwargs = dict(
            device=cfg.out_device,
            samplerate=cfg.sample_rate,
            blocksize=cfg.block_size,
            channels=cfg.channels_out,
            dtype="float32",
            callback=self._out_only_callback,
        )
        if cfg.exclusive:
            kwargs["latency"] = cfg.latency
            kwargs["extra_settings"] = sd.WasapiSettings(exclusive=True)
        return kwargs

    def _out_only_callback(self, outdata, frames, time_info, status):
        """Adapter for `sd.OutputStream`: supplies a reused zero input buffer."""
        buf = self._out_only_in
        if buf.shape[0] != frames:
            buf = self._out_only_in = np.zeros((frames, 1), dtype=np.float32)
        self._callback(buf, outdata, frames, time_info, status)

    def _apply_sample_rate(self, rate):
        """Change the engine rate, resampling any existing tracks so speed & pitch stay exact."""
        rate = int(round(float(rate)))
        old_rate = int(round(float(self.sample_rate)))
        if rate <= 0 or rate == old_rate:
            return
        self._log(f"[AUDIO] Engine sample rate {old_rate} -> {rate} Hz", "SYS")
        ratio = float(rate) / float(old_rate) if old_rate > 0 else 1.0
        resampled_count = 0
        with self.lock:
            for t in self._tracks_view:
                if hasattr(t, "resample_to") and t.resample_to(rate):
                    resampled_count += 1
            if resampled_count:
                self.playhead = int(round(self.playhead * ratio))
                self.loop_start = int(round(self.loop_start * ratio))
                self.loop_end = int(round(self.loop_end * ratio))
                if self.loop_end == 0:
                    self._recompute_loop_end()
        if resampled_count:
            self._log(
                f"[AUDIO] Resampled {resampled_count} track(s) {old_rate} -> {rate} Hz "
                "to prevent speed/pitch drift.", "SYS"
            )
        old = self.master_fx_l.to_dict()
        self.sample_rate = rate
        self.master_fx_l = EffectsChain(rate)
        self.master_fx_r = EffectsChain(rate)
        self.master_fx_l.from_dict(old)
        self.master_fx_r.from_dict(old)
        self._quad_fx = None            # rebuilt by quad_sync at the new rate
        self._quad_fx_dict = None
        self._spatial_room = SpatialRoomFX(rate)
        self._v3_room = VirtualRoomProcessor(rate)
        self.head_tracker = HeadTrackerSmoother()
        self._spatial_bank = DelayBankSpatialMixer(rate)
        self._sofa_conv = None
        self._xtc_proc = None
        self._xtc_sig = None
        self._lookahead.invalidate()

        self._sub_tap = LR4SubTap(fc_hz=self._sub_tap.fc_hz, sample_rate=float(rate), max_block=max(2048, int(self.block_size)))
        self._ear_delay = EarAlignmentDelay(sample_rate=float(rate), max_ms=200.0, n_channels=6, max_block=max(2048, int(self.block_size)))
        self._ht_sub_delay = EarAlignmentDelay(sample_rate=float(rate), max_ms=30.0, n_channels=2, max_block=max(2048, int(self.block_size)))
        self._height_smooth = ParamSmoother(rate, 10.0)
        self._upmixer = Upmixer612(sample_rate=float(rate), max_block=max(2048, int(self.block_size)))
        self._upmix_was_on = False
        self._ai_conductor.stop()
        self._ai_conductor = AISceneConductor(sample_rate=int(rate))
        self._ai_bridge.stop()
        self._ai_bridge = AIStemBridge(sample_rate=int(rate), max_block=max(2048, int(self.block_size)))
        self._doa_360.stop()
        self._doa_360 = SpatialDOA360(sample_rate=int(rate), max_block=max(2048, int(self.block_size)))
        self._cinema_lfe = CinemaLFESubHarmonic(sample_rate=int(rate), max_block=max(2048, int(self.block_size)))
        self._room_fdn = AdaptiveRoomFDN612(sample_rate=int(rate))

    def open_stream(self, in_device, out_device, cfg=None):
        """Open the audio stream, walking the fallback ladder.
        Raises RuntimeError (clear message) if every step fails.
        On success sets self.active_config and self.mode_name."""
        self.close_stream()
        if cfg is None:
            cfg = StreamConfig(sample_rate=self.sample_rate, block_size=self.block_size)
        output_only = (in_device is None) or (int(cfg.channels_in) <= 0)
        if output_only:
            cfg = replace(cfg, in_device=None, out_device=out_device, channels_in=0, split=False)
        else:
            cfg = replace(cfg, in_device=in_device, out_device=out_device)

        with self.lock:
            tracks_exist = len(self.tracks) > 0
        ladder = build_ladder(cfg, tracks_exist, self.sample_rate)
        if cfg.exclusive and tracks_exist:
            self._log("[AUDIO] Tracks exist, so the sample rate stays at "
                      f"{self.sample_rate} Hz (start a new project to change it).", "WARN")

        # Exclusive needs both devices on WASAPI: check once, up front.
        exclusive_blocked = None
        if cfg.exclusive:
            try:
                exclusive_blocked = check_same_hostapi(
                    cfg, sd.query_devices(), sd.query_hostapis())
            except Exception as e:
                exclusive_blocked = None  # let PortAudio decide
                self._log(f"[AUDIO] Host API check skipped ({e})", "WARN")

        # Desk Quad: a device with fewer output channels than asked for skips the 4-channel steps.
        try:
            all_devices = sd.query_devices()
        except Exception:
            all_devices = None

        orig_rate = self.sample_rate
        last_error = "no attempt was made"
        quad_error = None            # why the multi-channel steps did not work (for the step-down log)
        for step in ladder:
            label = step.short_label()
            if step.exclusive and exclusive_blocked:
                self._log(f"[AUDIO] Skipping {label}: {exclusive_blocked}", "WARN")
                last_error = exclusive_blocked
                if step.channels_out > 2:
                    quad_error = quad_error or exclusive_blocked
                continue
            if step.channels_out > 2 and all_devices is not None:
                too_few = check_out_channels(step, all_devices)
                if too_few:
                    self._log(f"[AUDIO] Skipping {label}: {too_few}", "WARN")
                    last_error = quad_error = too_few
                    continue

            self._log(f"[AUDIO] Trying {label} ...", "SYS")
            stream = None
            try:
                if step.sample_rate != self.sample_rate:
                    self._apply_sample_rate(step.sample_rate)
                if step.output_only:
                    if self._out_only_in.shape[0] != step.block_size:
                        self._out_only_in = np.zeros((step.block_size, 1), dtype=np.float32)
                    stream = sd.OutputStream(**self._build_output_stream_kwargs(step))
                elif step.exclusive and step.split:
                    stream = SplitStream(step.in_device, step.out_device, step.sample_rate,
                                         step.block_size, step.channels_out, self._callback,
                                         latency=step.latency, exclusive=True)
                else:
                    stream = sd.Stream(**self._build_stream_kwargs(step))
                stream.start()
            except Exception as e:
                last_error = f"{type(e).__name__}: {e}"
                if step.channels_out > 2:
                    quad_error = quad_error or last_error
                self._log(f"[AUDIO] Trying {label} ... FAILED ({last_error})", "WARN")
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
                continue

            actual_sr_raw = getattr(stream, "samplerate", None)
            actual_sr = None
            if isinstance(actual_sr_raw, (tuple, list)) and actual_sr_raw:
                actual_sr_raw = actual_sr_raw[0]
            if isinstance(actual_sr_raw, (int, float)) and not isinstance(actual_sr_raw, bool):
                if actual_sr_raw == actual_sr_raw and actual_sr_raw > 0:
                    actual_sr = int(round(float(actual_sr_raw)))
            if actual_sr is not None and abs(actual_sr - int(step.sample_rate)) > 1:
                self._log(
                    f"[AUDIO] Driver opened at {actual_sr} Hz instead of requested {step.sample_rate} Hz; "
                    "syncing engine & tracks to prevent speed/pitch drift.", "WARN"
                )
                self._apply_sample_rate(actual_sr)
                step = replace(step, sample_rate=actual_sr)

            self.stream = stream
            self.sample_rate = step.sample_rate
            self.block_size = step.block_size
            self.active_config = step
            self.mode_name = step.mode_label()
            self.is_active = True
            self.telemetry.reset()
            self._clock_warned = False
            self._log(f"[AUDIO] Trying {label} ... OK", "SUCCESS")
            self._log(f"[AUDIO] Running: {self.mode_name}", "SUCCESS")
            if step.channels_out < cfg.channels_out:
                extra_msg = ("The side and rear speakers stay silent."
                             if cfg.channels_out >= 6 else "The rear speakers stay silent.")
                self._log(f"[AUDIO] {cfg.channels_out}-channel output was not possible "
                          f"({quad_error or 'no reason given'}); running {step.channels_out} channels. "
                          + extra_msg, "WARN")
            elif step.channels_out >= 6:
                self._log(f"[AUDIO] {step.channels_out}-channel output: FL FR SL SR RL RR on columns 0 - 5.", "SUCCESS")
            elif step.channels_out > 2:
                self._log(f"[AUDIO] {step.channels_out}-channel output: FL FR RL RR on columns 0 - 3.", "SUCCESS")
            if step.output_only:
                self._log("[AUDIO] Output-only mode (no input device): playback works; "
                          "recording and latency calibration are disabled.", "SYS")
            if not step.output_only and step.in_device is not None and step.out_device is not None:
                try:
                    devs = sd.query_devices()
                    in_nm = str(devs[step.in_device].get("name", "")).lower(); out_nm = str(devs[step.out_device].get("name", "")).lower()
                    in_tok = "realtek" if "realtek" in in_nm else in_nm.split("(")[-1].split(")")[0]
                    out_tok = "realtek" if "realtek" in out_nm else out_nm.split("(")[-1].split(")")[0]
                    if in_tok and out_tok and in_tok != out_tok and self._usb_cfg.get("enabled"):
                        self._log(f"[6.1.2] Warning (C19): input '{devs[step.in_device]['name']}' differs from primary output '{devs[step.out_device]['name']}'; a third audio clock has no input drift correction.", "WARN")
                except Exception: pass
            if step.channels_out >= 6 and self._usb_cfg.get("enabled") and self._usb_cfg.get("device_name"):
                self._open_configured_usb(step)
            if self._live_pc_cfg.get("enabled") and self._live_pc_cfg.get("device_name"):
                self._open_configured_live_pc(step)
            self._ear_delay.reset()
            self._ht_sub_delay.reset()
            self._upmixer.reset()
            self._ai_conductor.reset()
            self._ai_conductor.start()
            self._ai_router.reset()
            self._doa_360.reset()
            self._doa_360.start()
            self._cinema_lfe.reset()
            self._room_fdn.reset()
            self._doa_pdc.reset()
            self._idle_silent_blocks = 0
            # v091: Auto-start Model 3 worker if scene is already in Hybrid 2S/4S mode on mount
            try:
                _aim0 = str(self.spatial_scene.params["ai_mode"]) if "ai_mode" in self.spatial_scene.params else "off"
                if _aim0 in ("hybrid_2stem", "hybrid_4stem") and not self._ai_bridge.is_running:
                    _ws0 = 4 if _aim0 == "hybrid_4stem" else 2
                    self.start_ai_worker(model_id="builtin_causal_4stem" if _ws0 == 4 else "builtin_causal_2stem", stems_hint=_ws0, async_spawn=True)
            except Exception: pass
            if step.channels_out >= 6:
                sc_p = getattr(self.spatial_scene, "params", None)
                lp_n = str(getattr(self.spatial_scene, "layout_preset", "")).strip().lower()
                if sc_p is not None and "output_mode" in sc_p and str(sc_p["output_mode"]) == "headphones" and (lp_n.startswith("desk_hex") or self._usb_cfg.get("enabled")):
                    sc_p["output_mode"] = "multi_speakers"
            self._quad_state = None
            self.quad_sync(log_reason=step.channels_out >= cfg.channels_out)
            if not step.exclusive:
                self._log("[AUDIO] Shared mode: expect higher latency (about 37 ms round trip).", "WARN")
            # NOTE: mounting only starts the audio *stream* (I/O and
            # monitoring). It deliberately does NOT start the transport,
            # otherwise the first press of PLAY would stop it instead.
            try:
                import spatial_native as _sn_chk
                _sw = getattr(_sn_chk, "ACCEL_STALE_WARN", "")
                if _sw: self._log(f"[C99] {_sw}", "WARN")
            except Exception: pass
            self.is_playing = False
            self._lookahead.start()
            return step

        if self.sample_rate != orig_rate:
            self._apply_sample_rate(orig_rate)
        self.active_config = None
        self.mode_name = "NONE"
        hint = ("Close other programs that use the sound card (browsers, Teams, "
                "music players), check that the selected output (and input, if used) "
                "belong to WASAPI, then try again.")
        raise RuntimeError(f"No audio mode could be opened. Last error: {last_error}. {hint}")

    def close_stream(self):
        self._save_locked_usb_ratio()
        self._save_locked_live_pc_ratio()
        if getattr(self, "_ai_conductor", None) is not None:
            self._ai_conductor.stop()
        if getattr(self, "_ai_bridge", None) is not None:
            self._ai_bridge.stop()
        if getattr(self, "_doa_360", None) is not None:
            self._doa_360.stop()
        if getattr(self, "live_pc_bridge", None) is not None:
            try: self.live_pc_bridge.stop()
            except Exception: pass
            self.live_pc_bridge = None; self.telemetry.record_live_pc_stats(None)
            self._log("[LIVE-PC] Live PC audio capture stopped.", "SYS")
        if getattr(self, "dual_bridge", None) is not None:
            try: self.dual_bridge.stop()
            except Exception: pass
            self.dual_bridge = None; self.telemetry.record_usb_stats(None)
            self._log("[6.1.2] Secondary USB output stopped.", "SYS")
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            summ = getattr(self.stream, "summary", "")
            if summ:
                self._log("[AUDIO] " + summ + (" | trace: %s" % self.stream.trace_path
                          if getattr(self.stream, "trace_path", None) else ""), "SYS")
            self.stream = None
        self._lookahead.stop()
        self.is_active = False
        self._quad = None
        self._quad_want = False
        self._quad_prev = None
        self._last_out.fill(0.0)
        self._last_out_valid = False
        self._test = None
        self.test_signal_name = None
        self.is_playing = False
        self.mode_name = "IDLE"

    def split_stats(self):
        """SplitStream counters (dict) when the running stream is a split stream, else None."""
        f = getattr(self.stream, "stats", None)
        if f is None:
            return None
        try:
            return f()
        except Exception:
            return None

    def latency_ms(self):
        if self.stream is None:
            return 0.0
        try:
            lat = self.stream.latency
            if isinstance(lat, (tuple, list)):
                return (lat[0] + lat[1]) * 1000.0
            return float(lat) * 1000.0
        except Exception:
            return 0.0

    def output_latency_ms(self):
        """Strictly the primary output stream latency (ms), excluding input latency (F6)."""
        if self.stream is None:
            return 0.0
        try:
            lat = self.stream.latency
            if isinstance(lat, (tuple, list)):
                return float(lat[1] if len(lat) > 1 else lat[0]) * 1000.0
            return float(lat) * 1000.0
        except Exception:
            return 0.0

    # ---- Phase 5: measured latency ---- #
    def measured_rtt_ms(self):
        """Measured round trip (ms) if a calibration exists for the mode that
        is running now, else None."""
        c = self.calibration
        if c is not None and self.active_config is not None and c.get("key") == short_mode(self):
            return c["rtt_ms"]
        return None

    def set_calibration(self, rtt_ms, key=None):
        """Remember a result (also used to restore one from settings.json)
        and use it for record compensation."""
        key = key or short_mode(self)
        self.calibration = {"rtt_ms": float(rtt_ms), "key": key,
                            "rtt_samples": int(round(rtt_ms * self.sample_rate / 1000.0))}
        self.record_latency_samples = self.calibration["rtt_samples"]

    def run_calibration(self, level=latency_core.DEFAULT_LEVEL,
                        bursts=latency_core.DEFAULT_BURSTS):
        """Play a chirp train and record it back (cable Line Out -> Line In).
        BLOCKS for about 6 seconds: call it from a worker thread, never the
        Tk thread. Returns latency_core.summarize() dict. On status OK the
        result is stored via set_calibration()."""
        if not self.is_active or self.stream is None:
            raise RuntimeError("Mount the audio engine before calibrating.")
        if self.active_config is not None and self.active_config.output_only:
            raise RuntimeError("Latency calibration needs an input device (currently mounted output-only).")
        if any(t.recording for t in self._tracks_view):
            raise RuntimeError("Stop recording before calibrating.")
        cal = latency_core.Calibrator(self.sample_rate, bursts, level)
        was_playing = self.is_playing
        self.is_playing = False
        self._log("[CALIB] Playing test chirps ...", "SYS")
        self._calib = cal                       # callback picks it up
        deadline = time.time() + cal.total / float(self.sample_rate) + 4.0
        try:
            while not cal.done and time.time() < deadline and self.is_active:
                time.sleep(0.02)
        finally:
            self._calib = None
            self.is_playing = was_playing
        if not cal.done:
            raise RuntimeError("Calibration did not finish (audio stream stalled).")
        res = cal.result()
        if res["status"] == latency_core.STATUS_OK:
            self.set_calibration(res["rtt_ms"])
            self._log(f"[CALIB] RTT {res['rtt_ms']:.2f} ms, jitter {res['jitter_ms']:.2f} ms, "
                      f"level {res['level_dbfs']:.1f} dBFS ({self.calibration['key']})", "SUCCESS")
        else:
            self._log(f"[CALIB] {res['status']}: {latency_core.ADVICE[res['status']]}", "WARN")
        return res

    def set_test_signal(self, kind, level=0.1):
        """kind 'sine' / 'noise' starts a test tone on the output (no cable
        needed); None stops it. Safe to call from the GUI thread."""
        if kind is None:
            self._test = None
            self.test_signal_name = None
            self._log("[TEST] Test signal off.", "SYS")
            return
        if kind not in ("sine", "noise"):
            raise ValueError("kind must be 'sine' or 'noise'")
        self._speaker_test = None              # one test signal at a time
        self.speaker_test_name = None
        self._test = TestSignal(kind, self.sample_rate, level)
        self.test_signal_name = f"{kind} @ {self._test.level:.2f}"
        self._log(f"[TEST] Test signal {self.test_signal_name} on the output.", "SYS")

    def _casio_orientation(self):
        """Current `casio_orientation` (the registry setting of the open scene)."""
        params = getattr(self.spatial_scene, "params", None)
        try:
            return params["casio_orientation"] if params is not None else ORIENT_BACK
        except Exception:
            return ORIENT_BACK

    def set_casio_orientation(self, orientation):
        """Set the registry setting `casio_orientation` (validated). Applies from the next block."""
        params = getattr(self.spatial_scene, "params", None)
        if params is not None:
            params.set("casio_orientation", orientation, strict=False)

    def _hex_column_map(self):
        """Current `dh_column_map` (the registry setting of the open scene)."""
        params = getattr(self.spatial_scene, "params", None)
        return params["dh_column_map"] if params is not None else PARAM_BY_KEY["dh_column_map"].default

    def set_hex_column_map(self, col_map):
        """Set the registry setting `dh_column_map` (validated). Applies from the next block."""
        params = getattr(self.spatial_scene, "params", None)
        if params is not None:
            params.set("dh_column_map", col_map, strict=True)

    def set_speaker_test(self, test_id, casio_orientation=None, level_dbfs=None, **options):
        """Desk Quad speaker test (T1 .. T10, see speaker_test.py). None stops it.

        The test plays INSTEAD of the looper mix. The signal writes logical columns FL, FR,
        RL, RR = 0..3 and the output router maps them to the real columns with the project's
        `casio_orientation`. Passing `casio_orientation` sets that setting first (so T1 can
        decide it); None leaves it alone. A 2-channel stream can only play FL and FR; this
        is logged. Safe to call from the GUI thread."""
        cur = self._speaker_test
        if test_id is None:
            if cur is not None:
                if self.is_active:
                    cur.stop()                 # the callback fades it out, then drops it
                else:
                    self._speaker_test = None
                    self.speaker_test_name = None
                self._log("[SPKTEST] Speaker test off.", "SYS")
            return None
        if casio_orientation is not None:
            casio_column_map(casio_orientation)          # raises ValueError for a bad value
            self.set_casio_orientation(casio_orientation)
        from speaker_sets import HEX612_SET, HEX_SET, QUAD_SET
        n_out = self._stream_channels_out() if self.is_active else 2
        if "speaker_set" not in options and "n_channels" not in options:
            if n_out >= 8: options["speaker_set"] = HEX612_SET
            elif n_out >= 6: options["speaker_set"] = HEX_SET
        sig = MultiChannelTestSignal(test_id, self.sample_rate, level_dbfs=level_dbfs, **options)
        self._test = None; self.test_signal_name = None
        self.speaker_test_name = f"{test_id} {sig.title} @ {sig.effective_level_dbfs:.1f} dBFS"; self._speaker_test = sig
        sset = sig.speaker_set
        if sset.n_channels >= 6:
            c6 = self.router.column_map(self._hex_column_map(), n_channels=6)
            cmap = c6 + (6, 7) if sset.n_channels == 8 else c6
        else:
            cmap = self.router.column_map(self._casio_orientation(), n_channels=4)
        col_of = sset.column_of
        lost = [s for s in sig.active_speakers if cmap[col_of[s]] >= n_out]
        self._log(f"[SPKTEST] {self.speaker_test_name} on {', '.join(sig.active_speakers)}.", "SYS")
        if lost:
            self._log(f"[SPKTEST] The output stream has {n_out} channel(s): {', '.join(lost)} cannot "
                      f"be heard. Set Output channels to {sset.n_channels} in the Audio panel and mount again.", "WARN")
        return sig

    def set_speaker_test_orientation(self, orientation):
        casio_column_map(orientation); self.set_casio_orientation(orientation)

    def start_single_speaker_test(self, code, freq_hz=None, duration_s=None, amp=None):
        sig = SingleSpeakerToneSignal(code, sample_rate=self.sample_rate, freq_hz=freq_hz, duration_s=duration_s, amp=amp)
        self._test = None; self.test_signal_name = None; self.speaker_test_name = f"{sig.code} tone"; self._speaker_test = sig
        self._log(f"[SPKTEST] Playing single-speaker tone: {sig.code}", "SYS")
        return sig

    # ---- Phase 10 (T020): raw capture tap (UI thread only) ------------- #
    def start_capture(self, max_seconds=120, capture_output=False,
                      channels_in=None, channels_out=None, capture_usb=None):
        """Start recording the exact sound card input plus per-block timing.
        All buffers are allocated here, off the audio thread. Returns the
        CaptureRecorder (also kept in `self.capture`)."""
        from capture_recorder import CaptureRecorder
        cfg = self.active_config
        if channels_in is None:
            channels_in = getattr(cfg, "channels_in", 1) if cfg is not None else 1
        if channels_out is None:
            channels_out = getattr(cfg, "channels_out", 2) if cfg is not None else 2
        if capture_usb is None: capture_usb = bool(capture_output and getattr(self, 'dual_bridge', None) is not None and self.dual_bridge.is_active)
        rec = CaptureRecorder(self.sample_rate, self.block_size, channels_in, channels_out, max_seconds=max_seconds, capture_output=capture_output, capture_usb=capture_usb)
        self.capture = rec            # one atomic assignment: the callback sees it next block
        self._log(f"[CAPTURE] Raw capture started ({max_seconds} s max).", "SYS")
        return rec

    def stop_capture(self):
        """Detach and return the recorder (None if none was running). Its data
        stays valid; write it with recorder.to_files(folder)."""
        rec = self.capture
        self.capture = None
        if rec is not None:
            rec.stop()
            self._log(f"[CAPTURE] Raw capture stopped: {rec.seconds:.1f} s, "
                      f"{rec.n_blocks} blocks{' (buffer full)' if rec.full else ''}.", "SYS")
        return rec

    def cpu_load(self):
        """Our own measure: average callback time / block time (0..1+)."""
        return self.telemetry.cpu_load()

    def pa_cpu_load(self):
        """PortAudio's own CPU load figure (0..1), or None if unavailable."""
        try:
            return float(self.stream.cpu_load) if self.stream is not None else None
        except Exception:
            return None

    # ------------------------------------------------------------------ #
    # Track management
    # ------------------------------------------------------------------ #
    @property
    def tracks(self):
        """A plain list COPY of the current tracks (safe to iterate anywhere).
        To change the set of tracks use add_track / remove_track, or assign
        a whole new list (`engine.tracks = [...]`), which swaps the snapshot."""
        return list(self._tracks_view)

    @tracks.setter
    def tracks(self, new_tracks):
        self._tracks_view = tuple(new_tracks)
        self._lookahead.invalidate()

    def add_track(self, track):
        with self.lock:
            self._tracks_view = self._tracks_view + (track,)
            self._recompute_loop_end()
            self._lookahead.invalidate()

    def remove_track(self, track):
        with self.lock:
            self._tracks_view = tuple(t for t in self._tracks_view if t is not track)
            self._recompute_loop_end()
            self._lookahead.invalidate()

    def clear_all_tracks(self):
        """Used by 'NEW PROJECT'. Atomically drops every track and resets
        the transport, so the realtime callback never sees a half-emptied
        track list."""
        with self.lock:
            self._tracks_view = ()
            self.playhead = 0
            self.loop_start = 0
            self.loop_end = 0
            self.is_playing = False
            self._lookahead.invalidate()

    def snapshot_tracks(self):
        """A stable, point-in-time copy of the track list for use by
        background threads (export, save) that must not race against the
        realtime callback adding/removing tracks mid-iteration."""
        return list(self._tracks_view)

    def arrangement_length(self):
        return max((t.end_offset for t in self._tracks_view), default=0)

    def _recompute_loop_end(self):
        if self.loop_end == 0 or self.loop_end < self.arrangement_length():
            self.loop_end = self.arrangement_length()

    # ------------------------------------------------------------------ #
    # Transport controls
    # ------------------------------------------------------------------ #
    def play(self):
        self._lookahead.invalidate()
        self.is_playing = True
        self._lookahead.wake()

    def stop(self):
        self.is_playing = False
        self._lookahead.invalidate()

    def rewind(self):
        with self.lock:
            self.playhead = self.loop_start
            self._lookahead.invalidate()

    def set_playhead_seconds(self, seconds):
        with self.lock:
            self.playhead = max(0, int(seconds * self.sample_rate))
            self._lookahead.invalidate()

    def sync_master_fx(self):
        """The master bus keeps two independent EffectsChain instances (one
        per channel) so their filter/delay/reverb state never crosses
        between L and R. The Master FX rack edits master_fx_l directly;
        call this after any parameter change so master_fx_r picks up the
        same settings (state stays independent, parameters stay identical)."""
        with self.lock:
            self.master_fx_r.from_dict(self.master_fx_l.to_dict())
        if self._quad_fx is not None:
            self._quad_fx_sync(len(self._quad_fx))

    def set_loop_enabled(self, enabled):
        self.loop_enabled = enabled
        if enabled:
            self._recompute_loop_end()

    def arm_track(self, track, armed=True):
        """Arm (or unarm) a track. If another track was mid-recording when
        this is called, its take is properly committed via stop_recording()
        rather than silently discarded - arming a different track (or
        unarming one) while it was recording used to wipe the captured
        audio with no way to recover it."""
        with self.lock:
            if armed:
                for t in self._tracks_view:
                    if t is not track:
                        t.armed = False
                        if t.recording:
                            t.stop_recording()
            track.armed = armed
            if not armed and track.recording:
                track.stop_recording()
            self._recompute_loop_end()

    def start_recording_armed(self):
        """Arming + recording also makes sure the transport is rolling, so
        any already-recorded tracks play back while the new take is
        captured (classic overdub behaviour). Previously you could hit
        RECORD without ever pressing PLAY first: the take would still be
        captured, but the playhead never advanced, so it silently recorded
        in isolation with no way to hear or record over what was already on
        the timeline."""
        with self.lock:
            self.is_playing = True
            lat = max(0, int(self.record_latency_samples)) + self.active_ear_delay_samples()
            pos = self.playhead
            started = False
            for t in self._tracks_view:
                if t.armed:
                    t.start_recording(pos, lat)
                    started = True
            if started and lat > 0:
                self._log("[LOOPER] Record offset compensated by "
                          f"{lat * 1000.0 / self.sample_rate:.1f} ms", "LOOPER")

    def stop_recording_armed(self):
        with self.lock:
            for t in self._tracks_view:
                if t.recording:
                    t.stop_recording()
            self._recompute_loop_end()

    def housekeeping(self):
        """Call from the UI thread every ~100 ms: lets long recordings grow
        their buffers off the audio thread."""
        for t in self._tracks_view:
            if t.recording:
                t.ensure_capacity()
        if self.is_active:
            bridge = getattr(self, "dual_bridge", None)
            if bridge is not None:
                in_grace = (time.perf_counter() < getattr(self, "_usb_grace_until", 0.0))
                if (not in_grace) and bridge.is_stalled(timeout_s=4.0):
                    self._log("[6.1.2] USB dongle stalled > 4 s; attempting soft auto-reconnect...", "WARN")
                    re_ok = False
                    try:
                        if self.active_config is not None: re_ok = self._open_configured_usb(self.active_config)
                    except Exception: re_ok = False
                    if not re_ok:
                        self._log("[6.1.2] USB dongle lost or unplugged; falling back to 6.0 hex (ear speakers uninterrupted).", "WARN")
                        try: bridge.stop()
                        except Exception: pass
                        self.dual_bridge = None; self.usb_reconnect_needed = True
                        self.telemetry.record_usb_stats({"state": "LOST", "lost": True})
                else:
                    st = bridge.stats(); self.telemetry.record_usb_stats(st)
                    if st.get("state") == "LOCKED": self._save_locked_usb_ratio()
            lpc = getattr(self, "live_pc_bridge", None)
            if lpc is not None:
                if lpc.is_stalled(timeout_s=2.5):
                    self._log("[LIVE-PC] Live PC capture source stalled > 2.5 s; attempting soft auto-reconnect...", "WARN")
                    lpc_ok = False
                    try:
                        if self.active_config is not None: lpc_ok = self._open_configured_live_pc(self.active_config)
                    except Exception: lpc_ok = False
                    if not lpc_ok:
                        self._log("[LIVE-PC] Live PC capture source lost; ear speakers uninterrupted.", "WARN")
                        try: lpc.stop()
                        except Exception: pass
                        self.live_pc_bridge = None; self.live_pc_reconnect_needed = True
                        self.telemetry.record_live_pc_stats({"state": "LOST", "lost": True})
                else:
                    lst = lpc.stats(); self.telemetry.record_live_pc_stats(lst)
                    if lst.get("state") == "LOCKED": self._save_locked_live_pc_ratio()
            # v089: AI Worker health & loading watchdog (prevents silent infinite hang)
            ab = getattr(self, "_ai_bridge", None)
            if ab is not None and ab.is_running:
                wst = ab.stats()
                wstate = wst.get("state", "IDLE")
                if wstate == "ERROR" or (wstate == "LOADING" and float(wst.get("priming_age_s", 0.0)) > 8.0):
                    reason = wst.get("error") or f"stuck in {wstate} > 8 s"
                    self._log(f"[AI-WORKER] Worker failed ({reason}); reverting safely to AI Conductor (0 ms).", "ERROR")
                    self.stop_ai_worker()
                    ps_w = getattr(self.spatial_scene, "params", None)
                    if ps_w is not None and "ai_mode" in ps_w and str(ps_w["ai_mode"]) in ("hybrid_2stem", "hybrid_4stem"):
                        ps_w.set("ai_mode", "conductor_0ms", strict=False)
            self.quad_sync()
            if not self._clock_warned:
                cd = self.telemetry.clock_drift_info(self.sample_rate)
                if (cd["measured_sr"] is not None
                        and cd["elapsed_s"] >= 5.0
                        and abs(cd["drift_pct"]) >= 1.5):
                    self._clock_warned = True
                    self._log(
                        f"[CLOCK] Audio stream clock drift detected: nominal {self.sample_rate} Hz "
                        f"vs measured {cd['measured_sr']} Hz ({cd['clock_ratio']}x, {cd['drift_pct']:+.2f}%). "
                        "Playback speed will drift vs real time; switch driver/mode (e.g., Windows WASAPI Shared).",
                        "WARN",
                    )

    # ------------------------------------------------------------------ #
    # The real-time callback
    # ------------------------------------------------------------------ #
    def _ensure_scratch(self, frames):
        if frames != self._scratch_frames:
            self._mix_l = np.zeros(frames, dtype=np.float32)
            self._mix_r = np.zeros(frames, dtype=np.float32)
            self._room_l = np.zeros(frames, dtype=np.float32)
            self._room_r = np.zeros(frames, dtype=np.float32)
            self._in_buf = np.zeros(frames, dtype=np.float32)
            self._scratch_frames = frames

    def _push_usb_block(self, stereo_2ch, frames):
        bridge = getattr(self, "dual_bridge", None)
        if bridge is not None and bridge.is_active and frames > 0:
            bridge.push(stereo_2ch, frames=frames, perf_t=self._cb_perf_start,
                        dac_minus_cur=self._cb_dac_minus_cur, status_flag=self._cb_status_flag)
            self._usb_pushed_this_block = True

    def _push_usb_silence(self, frames):
        bridge = getattr(self, "dual_bridge", None)
        if bridge is not None and bridge.is_active and frames > 0 and not self._usb_pushed_this_block:
            if self._usb_zero.shape[0] < frames: self._usb_zero = np.zeros((frames, 2), dtype=np.float32)
            self._push_usb_block(self._usb_zero[:frames], frames)

    def _callback(self, indata, outdata, frames, time_info, status):
        t_start = time.perf_counter()
        self._cb_perf_start = t_start; self._cb_status_flag = 1 if status else 0; self._usb_pushed_this_block = False
        dmc = float("nan")
        if time_info is not None:
            try:
                dac_t = float(time_info.outputBufferDacTime); cur_t = float(time_info.currentTime)
                if dac_t > 0.0 and cur_t > 0.0: dmc = dac_t - cur_t
            except Exception: pass
        self._cb_dac_minus_cur = dmc
        self._callback_body(indata, outdata, frames, time_info, status)
        self._push_usb_silence(frames)
        n_cols = outdata.shape[1]
        if n_cols >= 6: self.router.route(outdata, frames, self._hex_column_map(), n_channels=6, clear_unused=True)
        elif n_cols > 3: self.router.route(outdata, frames, self._casio_orientation(), n_channels=4)
        cap = self.capture
        if cap is not None:
            if getattr(cap, 'capture_usb', False):
                usb_tap = self._usb_buf[:frames, :2] if self._usb_pushed_this_block else self._usb_zero[:frames, :2]
                cap.feed(indata, outdata, frames, time_info, status, t_start, time.perf_counter(), usb_outdata=usb_tap)
            else:
                cap.feed(indata, outdata, frames, time_info, status, t_start, time.perf_counter())

    def _callback_body(self, indata, outdata, frames, time_info, status):
        t_start = time.perf_counter()
        cal = self._calib
        if cal is not None:          # calibration run: chirps only, no mix
            cal.process(indata, outdata, frames)
            self.telemetry.record(t_start, time.perf_counter(), frames,
                                  self.sample_rate, status)
            return
        ts = self._test
        if ts is not None:           # F12 test signal: tone/noise only, no mix
            pk = ts.process(outdata, frames)
            self.peak_l = self.peak_r = pk
            self.input_peak = float(np.max(np.abs(indata[:, 0]))) if indata.shape[1] > 0 and frames else 0.0
            self.telemetry.record(t_start, time.perf_counter(), frames,
                                  self.sample_rate, status)
            return
        st = self._speaker_test
        if st is not None:
            if getattr(st, "n_channels", 4) == 8:
                if self._spktest_8ch.shape[0] < frames: self._spktest_8ch = np.zeros((frames, 8), dtype=np.float32)
                buf8 = self._spktest_8ch[:frames]; pk = st.process(buf8, frames)
                n_real = min(6, outdata.shape[1]); np.copyto(outdata[:frames, :n_real], buf8[:, :n_real])
                if outdata.shape[1] > n_real: outdata[:frames, n_real:] = 0.0
                if self._usb_buf.shape[0] < frames: self._usb_buf = np.zeros((frames, 2), dtype=np.float32)
                np.copyto(self._usb_buf[:frames, :2], buf8[:, 6:8]); self._push_usb_block(self._usb_buf[:frames, :2], frames)
            else:
                pk = st.process(outdata, frames)
            self.peak_l = self.peak_r = pk
            self.input_peak = float(np.max(np.abs(indata[:, 0]))) if indata.shape[1] > 0 and frames else 0.0
            if st.finished:          # faded out after set_speaker_test(None)
                self._speaker_test = None
                self.speaker_test_name = None
            self.telemetry.record(t_start, time.perf_counter(), frames,
                                  self.sample_rate, status)
            return
        self._ensure_scratch(frames)
        input_signal = self._in_buf
        if indata.shape[1] > 0:
            np.copyto(input_signal, indata[:, 0])
        else:
            input_signal.fill(0.0)
        self.input_peak = float(np.max(np.abs(input_signal))) if frames else 0.0
        if self.input_cleanup_enabled and frames:
            np.copyto(input_signal, self.input_cleanup.process(input_signal))

        mix_l = self._mix_l
        mix_r = self._mix_r
        room_l = self._room_l
        room_r = self._room_r
        mix_l.fill(0.0)
        mix_r.fill(0.0)
        room_l.fill(0.0)
        room_r.fill(0.0)

        # One atomic read of an immutable tuple. No lock in the audio thread.
        tracks = self._tracks_view
        pos = self.playhead
        any_solo = False
        for t in tracks:
            if t.solo:
                any_solo = True
                break
        armed_recording = [t for t in tracks if t.armed and t.recording]

        # Transport gate (rc10 fix): a STOPPED transport used to keep mixing the
        # same frozen block over and over (a buzz). Now playback fades out over
        # ~8 ms on STOP and fades in on PLAY; tracks are skipped while stopped.
        pg = self._play_smooth.step(1.0 if self.is_playing else 0.0, frames)
        stopped = _scalar_float(pg) and pg == 0.0

        self._live_pc_has_audio = False
        lpc = getattr(self, "live_pc_bridge", None)
        if lpc is not None and lpc.is_active and frames:
            _ps_al = self.spatial_scene.params
            if "ai_auto_lufs" in _ps_al:
                _want_al = bool(_ps_al["ai_auto_lufs"])
                if lpc.auto_lufs != _want_al:
                    lpc.set_auto_lufs(_want_al)
            if self._live_pc_buf.shape[0] < frames:
                self._live_pc_buf = np.zeros((frames, 2), dtype=np.float32)
            self._live_pc_has_audio = lpc.pull(
                self._live_pc_buf, frames, perf_t=self._cb_perf_start, status_flag=self._cb_status_flag
            )
            if self._live_pc_has_audio:
                lpc_pk = max(lpc.peak_l, lpc.peak_r)
                if lpc_pk > self.input_peak:
                    self.input_peak = lpc_pk
                if self.live_pc_record_enabled and self.active_config is not None and self.active_config.output_only:
                    np.add(self._live_pc_buf[:frames, 0], self._live_pc_buf[:frames, 1], out=input_signal)
                    np.multiply(input_signal, np.float32(0.5), out=input_signal)

        # 1) Mix every already-existing, non-recording track first, so the
        #    "outline" loopback below can capture what's already playing.
        quad = self._quad_for_block(frames)
        use_lookahead = (
            self.is_active
            and self.lookahead_enabled
            and not stopped
            and self.is_playing
            and len(tracks) >= self.lookahead_threshold
        )
        if quad is not None:
            # Desk Quad: the look-ahead path renders stereo, so quad mode mixes directly.
            self._mix_tracks_quad(quad, tracks, armed_recording, any_solo, pos, frames, pg, stopped)
        elif use_lookahead and self._lookahead.read_block(pos, frames, mix_l, mix_r):
            if not (_scalar_float(pg) and pg == 1.0):
                mix_l *= pg
                mix_r *= pg
        else:
            self._mix_tracks_direct(
                tracks, armed_recording, any_solo, pos, frames, pg, stopped,
                mix_l, mix_r, room_l, room_r,
            )

        # 2) "Outline" loopback: what's already playing gets folded into
        #    the material captured by any armed/recording track.
        if not self.record_with_output_enabled:
            existing_mono = None
        elif quad is None:
            existing_mono = (mix_l + mix_r) * 0.5
        else:
            qo = quad.out[:frames]
            if quad.n_channels == 4:
                existing_mono = (qo[:, 0] + qo[:, 1] + qo[:, 2] + qo[:, 3]) * 0.5
            else:
                existing_mono = np.sum(qo[:, :quad.n_channels], axis=1, dtype=np.float32) * np.float32(1.0 / math.sqrt(float(quad.n_channels)))

        for t in armed_recording:
            capture = input_signal
            if existing_mono is not None:
                capture = np.clip(capture + existing_mono, -1.0, 1.0)
            t.feed_recording(capture)
            monitored = t.effects.process(capture.copy())
            active = (not t.mute) and (not any_solo or t.solo)
            lg, rg = _track_gains(t, active, frames, self.sample_rate, 1.0)
            if not (_scalar_float(lg) and lg == 0.0 and _scalar_float(rg) and rg == 0.0):
                t.peak = _abs_peak(monitored) * t.gain
                mix_l += monitored * lg
                mix_r += monitored * rg
            else:
                t.peak = 0.0

        # 3) "Inline" loopback: always let the raw live input through to
        #    the output, independent of arming/recording.
        if self.input_monitor_enabled:
            mono_in = input_signal * self.monitor_gain
            mix_l += mono_in
            mix_r += mono_in
        if self._live_pc_has_audio and self.live_pc_monitor_enabled and quad is None:
            mix_l += self._live_pc_buf[:frames, 0]
            mix_r += self._live_pc_buf[:frames, 1]

        # Master bus: full FX chain, then a soft safety limiter.
        mg = self._master_smooth.step(self.master_gain, frames)
        if quad is None:
            out_l = soft_limit(self.master_fx_l.process(mix_l) * mg)
            out_r = soft_limit(self.master_fx_r.process(mix_r) * mg)
            self._flush_counter += 1
            if self._flush_counter >= 16:                # every ~40 ms, 1/8 of the sweep each time
                self._flush_counter = 0
                self.master_fx_l.flush_denormals()
                self.master_fx_r.flush_denormals()

            self.peak_l = float(np.max(np.abs(out_l))) if frames else 0.0
            self.peak_r = float(np.max(np.abs(out_r))) if frames else 0.0
        else:
            # Desk Quad (D2a): master gain + per-channel soft limit; master FX come in D2b.
            self._quad_output(quad, outdata, frames, mix_l, mix_r, mg)

        if self.is_playing:
            pos += frames
            if self.loop_enabled:
                region_len = max(1, self.loop_end - self.loop_start)
                pos = self.loop_start + ((pos - self.loop_start) % region_len)
            self.playhead = pos

        if quad is None:
            outdata[:, 0] = out_l
            if outdata.shape[1] > 1:
                outdata[:, 1] = out_r
            if outdata.shape[1] > 2:
                # Desk Quad: PortAudio output buffers are not guaranteed to be zero, so the
                # columns the stereo mix does not use (RL, RR, ...) are cleared on every block.
                outdata[:, 2:] = 0.0

        # Desk Quad / Hex: a switch between the stereo path and the live N-speaker path
        # (or a replaced renderer) must not click. Only >= 4-channel streams get here.
        if outdata.shape[1] >= 4 and frames:
            n_dc = min(outdata.shape[1], len(self._last_out))
            prev = self._quad_prev
            if quad is not prev:
                if self._last_out_valid:
                    self._declick(outdata, frames)
                if quad is None or prev is None:
                    self._lookahead.invalidate()        # the ring holds stereo of the other path
                self._quad_prev = quad
            np.copyto(self._last_out[:n_dc], outdata[frames - 1, :n_dc])
            self._last_out_valid = True

        # Only counts numbers here; the GUI thread turns them into log lines.
        self.telemetry.record(t_start, time.perf_counter(), frames,
                              self.sample_rate, status)
        if status and self.debug_rt is not None:
            self.debug_rt.log_rt("PortAudio status flag")


    # ------------------------------------------------------------------ #
    # Desk Quad Phase D2a: live 4-speaker mode
    # ------------------------------------------------------------------ #
    def _usb_pair_key(self):
        cfg = self.active_config; b = getattr(self, "dual_bridge", None)
        if b is None: return None
        out_name = ""
        if cfg is not None and cfg.out_device is not None:
            try: out_name = str(sd.query_devices()[cfg.out_device].get("name", ""))
            except Exception: out_name = str(cfg.out_device)
        return f"{out_name}||{b.device_name or b.device_id}"

    def _save_locked_usb_ratio(self):
        b = getattr(self, "dual_bridge", None)
        if b is None or not b.is_active: return
        st = b.stats()
        if st.get("state") == "LOCKED":
            key = self._usb_pair_key(); ratio = float(st.get("ratio", 1.0))
            if key and 0.995 <= ratio <= 1.005: self._usb_cfg.setdefault("ratio_cache", {})[key] = ratio

    def configure_secondary_output(self, enabled=False, device_name="", hostapi="", ratio_cache=None):
        self._usb_cfg["enabled"] = bool(enabled); self._usb_cfg["device_name"] = str(device_name or ""); self._usb_cfg["hostapi"] = str(hostapi or "")
        if isinstance(ratio_cache, dict): self._usb_cfg["ratio_cache"] = dict(ratio_cache)

    def _open_configured_usb(self, step):
        from settings_store import find_usb_device_id
        try: devs = sd.query_devices(); apis = sd.query_hostapis()
        except Exception as e: self._log(f"[6.1.2] Could not query devices for USB dongle: {e}", "WARN"); return False
        want_api = self._usb_cfg.get("hostapi") or getattr(step, "api", "")
        uid = find_usb_device_id(devs, apis, self._usb_cfg.get("device_name", ""), want_api, exclude_id=step.out_device)
        if uid is None:
            self._log(f"[6.1.2] Configured USB dongle '{self._usb_cfg.get('device_name', '')}' not found; running 6.0 hex.", "WARN")
            self.usb_reconnect_needed = True; return False
        try:
            return self.set_secondary_output(uid, device_name=str(devs[uid].get("name", "")), hostapi_name=want_api, exclusive=bool(getattr(step, "exclusive", False)))
        except Exception as e:
            self._log(f"[6.1.2] USB dongle open failed ({e}); running 6.0 hex.", "WARN"); self.usb_reconnect_needed = True; return False

    def reconnect_secondary_output(self):
        if not self.is_active or self.active_config is None or self.active_config.channels_out < 6: return False
        ok = self._open_configured_usb(self.active_config)
        if ok: self.usb_reconnect_needed = False; self.quad_sync()
        return ok

    def set_secondary_output(self, device_id, device_name="", hostapi_name="", latency="low", exclusive=False):
        self._save_locked_usb_ratio()
        if getattr(self, "dual_bridge", None) is not None:
            self.dual_bridge.stop(); self.dual_bridge = None; self.telemetry.record_usb_stats(None)
        if device_id is None:
            self.usb_reconnect_needed = False; self._log("[6.1.2] Secondary USB output detached (running 6.0 / stereo).", "SYS"); return False
        init_ratio = 1.0
        if not device_name:
            try: device_name = str(sd.query_devices()[int(device_id)].get("name", ""))
            except Exception: device_name = ""
        cache = self._usb_cfg.get("ratio_cache", {})
        if cache and device_name:
            for k, v in cache.items():
                if k.endswith("||" + device_name) and 0.995 <= float(v) <= 1.005: init_ratio = float(v); break
        bridge = DualOutputBridge(int(device_id), sample_rate=self.sample_rate, block_size=self.block_size, latency=latency,
                                  exclusive=bool(exclusive), device_name=device_name, hostapi_name=hostapi_name, initial_ratio=init_ratio)
        bridge.start(sd); self.dual_bridge = bridge; self.usb_reconnect_needed = False; self._height_smooth.reset(0.0)
        self._log(f"[6.1.2] Secondary USB output active: [{device_id}] {device_name or 'USB'} @ {bridge.actual_samplerate:.0f} Hz, latency={bridge.actual_latency_ms:.1f} ms (DLL+PI drift sync ON, init_ratio={init_ratio:.6f}).", "SUCCESS")
        return True

    def active_sub_align_delay_ms(self):
        """LR4 crossover group delay (ms) added for sub-to-dome alignment when active (F3)."""
        if self._stream_channels_out() < 8: return 0.0
        ps = getattr(self.spatial_scene, "params", None)
        if ps is None: return 0.0
        if str(ps["dh_sub_align_mode"]) != "auto": return 0.0
        if float(ps["dh_sub_tap_db"]) <= -60.0: return 0.0
        return lr4_group_delay_ms(float(ps["dh_sub_xover_hz"]))

    def active_ear_delay_samples(self):
        if self._stream_channels_out() < 8: return 0
        ps = getattr(self.spatial_scene, "params", None)
        if ps is None or str(ps["dh612_latency_mode"]) != "aligned": return 0
        d_ms = float(ps["dh612_align_delay_ms"]) + self.active_sub_align_delay_ms()
        return int(round(d_ms * float(self.sample_rate) / 1000.0)) if d_ms > 0.0 else 0

    @property
    def heard_playhead(self): return max(0, int(self.playhead) - self.active_ear_delay_samples())

    def dual_stats(self):
        b = getattr(self, "dual_bridge", None)
        return b.stats() if b is not None else None

    def _primary_output_name(self):
        cfg = self.active_config
        if cfg is not None and cfg.out_device is not None:
            try: return str(sd.query_devices()[cfg.out_device].get("name", ""))
            except Exception: return str(cfg.out_device)
        return ""

    def _usb_output_name(self):
        b = getattr(self, "dual_bridge", None)
        return str(b.device_name) if (b is not None and b.device_name) else str(self._usb_cfg.get("device_name", ""))

    def _live_pc_pair_key(self):
        lpc = getattr(self, "live_pc_bridge", None)
        if lpc is None: return None
        return f"{self._primary_output_name()}||{lpc.device_name or lpc.device_id}"

    def _save_locked_live_pc_ratio(self):
        lpc = getattr(self, "live_pc_bridge", None)
        if lpc is None or not lpc.is_active: return
        st = lpc.stats()
        if st.get("state") == "LOCKED":
            key = self._live_pc_pair_key(); ratio = float(st.get("ratio", 1.0))
            if key and 0.995 <= ratio <= 1.005:
                self._live_pc_cfg.setdefault("ratio_cache", {})[key] = ratio

    def configure_live_pc_input(self, enabled=False, device_name="", backend="auto", gain_db=0.0, ratio_cache=None):
        self._live_pc_cfg["enabled"] = bool(enabled)
        self._live_pc_cfg["device_name"] = str(device_name or "")
        self._live_pc_cfg["backend"] = str(backend or "auto")
        self._live_pc_cfg["gain_db"] = float(max(-24.0, min(12.0, float(gain_db))))
        if isinstance(ratio_cache, dict):
            self._live_pc_cfg["ratio_cache"] = dict(ratio_cache)
        if getattr(self, "live_pc_bridge", None) is not None:
            self.live_pc_bridge.set_gain_db(self._live_pc_cfg["gain_db"])

    def list_live_pc_sources(self, pawp_module=None):
        return enumerate_live_pc_sources(
            sd_module=sd, pawp_module=pawp_module,
            primary_out_name=self._primary_output_name(),
            usb_out_name=self._usb_output_name(),
            target_sr=int(self.sample_rate),
        )

    def _open_configured_live_pc(self, step=None, pawp_module=None):
        sources = self.list_live_pc_sources(pawp_module=pawp_module)
        hit = find_live_pc_source(sources, self._live_pc_cfg.get("device_name", ""), self._live_pc_cfg.get("backend", "auto"))
        if hit is None:
            self._log(f"[LIVE-PC] Configured source '{self._live_pc_cfg.get('device_name', '')}' not found; Live PC input idle.", "WARN")
            self.live_pc_reconnect_needed = True
            return False
        try:
            return self.set_live_pc_input(
                hit["id"], device_name=hit["name"], backend=hit["backend"],
                hostapi_name=hit.get("hostapi", ""), channels=hit.get("channels", 2),
                gain_db=self._live_pc_cfg.get("gain_db", 0.0), pawp_module=pawp_module,
            )
        except Exception as e:
            self._log(f"[LIVE-PC] Could not start Live PC capture ({e}).", "WARN")
            self.live_pc_reconnect_needed = True
            return False

    def set_live_pc_input(self, device_id, device_name="", backend="sounddevice", hostapi_name="",
                          channels=2, gain_db=None, pawp_module=None):
        self._save_locked_live_pc_ratio()
        if getattr(self, "live_pc_bridge", None) is not None:
            self.live_pc_bridge.stop(); self.live_pc_bridge = None
            self.telemetry.record_live_pc_stats(None)
        if device_id is None and backend != "synthetic":
            self.live_pc_reconnect_needed = False
            self._log("[LIVE-PC] Live PC audio input stopped.", "SYS")
            return False
        init_ratio = 1.0
        cache = self._live_pc_cfg.get("ratio_cache", {})
        if cache and device_name:
            for k, v in cache.items():
                if k.endswith("||" + device_name) and 0.995 <= float(v) <= 1.005:
                    init_ratio = float(v); break
        gdb = float(self._live_pc_cfg.get("gain_db", 0.0) if gain_db is None else gain_db)
        bridge = LivePCInputBridge(
            device_id=device_id, sample_rate=self.sample_rate, block_size=self.block_size,
            device_name=device_name, backend=backend, hostapi_name=hostapi_name,
            channels=channels, initial_ratio=init_ratio, gain_db=gdb,
        )
        bridge.start(
            sd_module=sd, pawp_module=pawp_module,
            primary_out_name=self._primary_output_name(),
            usb_out_name=self._usb_output_name(),
        )
        self.live_pc_bridge = bridge
        self.live_pc_reconnect_needed = False
        self._upmixer.reset()
        self._log(
            f"[LIVE-PC] Active: {device_name or ('ID ' + str(device_id))} [{backend}] "
            f"@ {bridge.actual_samplerate:.0f} Hz (3rd-clock DLL+PI sync ON, init_ratio={init_ratio:.6f}).",
            "SUCCESS",
        )
        return True

    def stop_live_pc_input(self):
        return self.set_live_pc_input(None)

    def reconnect_live_pc_input(self, pawp_module=None):
        if not self.is_active:
            return False
        ok = self._open_configured_live_pc(self.active_config, pawp_module=pawp_module)
        if ok:
            self.live_pc_reconnect_needed = False
        return ok

    def live_pc_stats(self):
        b = getattr(self, "live_pc_bridge", None)
        return b.stats() if b is not None else None

    def upmix_stats(self):
        u = getattr(self, "_upmixer", None)
        return u.status_dict() if u is not None else {"preset": "off"}

    def ai_conductor_stats(self):
        c = getattr(self, "_ai_conductor", None)
        return c.status_dict() if c is not None else {"running": False}

    def start_ai_worker(self, model_id=None, stems_hint=2, worker_threads=None, async_spawn=True, force_process=False):
        mid = str(model_id or self._ai_cfg.get("model_id", "builtin_causal_2stem"))
        wt = worker_threads if worker_threads is not None else self._ai_cfg.get("worker_threads")
        self._ai_cfg["model_id"] = mid; self._ai_cfg["worker_threads"] = wt
        self._ai_router.reset()
        self._ai_bridge.start(model_id=mid, stems_hint=stems_hint, worker_threads=wt, async_spawn=bool(async_spawn), force_process=bool(force_process))
        mode_tag = "NORMAL DSP worker thread (zero-spawn, zero-click)" if self._ai_bridge.backend_mode == "thread" else "BELOW_NORMAL child process"
        if self._ai_bridge.backend_mode == "process":
            self._usb_grace_until = time.perf_counter() + 6.0
        self._log(f"[AI-WORKER] Starting {mode_tag}: {self._ai_bridge.model_spec.get('name', mid)}", "SUCCESS")
        return True

    def stop_ai_worker(self):
        if getattr(self, "_ai_bridge", None) is not None:
            self._ai_bridge.stop(); self._ai_router.reset(); self._log("[AI-WORKER] Stopped isolated AI worker.", "SYS")

    def reload_ai_models(self):
        c = getattr(self, "_ai_conductor", None)
        if c is not None:
            info = c.reload_models()
            self._log(f"[AI-MODELS] Reloaded: VAD={info.get('vad_backend')} Semantic={info.get('semantic_backend')}", "SYS")
            return info
        return {}

    def reload_native_c99(self):
        import spatial_native as sn
        ok = sn.reload_native()
        if getattr(self, "_upmixer", None) is not None: self._upmixer.use_native = bool(ok)
        if getattr(self, "_doa_360", None) is not None:
            self._doa_360.use_native = bool(getattr(sn, "HAS_PRECISION_NATIVE", False))
            if hasattr(self._doa_360, "gcc_phat"):
                self._doa_360.gcc_phat.use_native = bool(getattr(sn, "HAS_V95_NATIVE", False))
        if getattr(self, "_cinema_lfe", None) is not None: self._cinema_lfe.use_native = bool(getattr(sn, "HAS_PHASED_NATIVE", False))
        if getattr(self, "_room_fdn", None) is not None: self._room_fdn.use_native = bool(getattr(sn, "HAS_PHASED_NATIVE", False))
        warn = getattr(sn, "ACCEL_STALE_WARN", "")
        if ok:
            self._log(f"[C99] Native acceleration v{getattr(sn, 'ACCEL_VERSION', 0)} ACTIVE", "SUCCESS")
        elif warn:
            self._log(f"[C99] {warn} Using exact v090 NumPy fallback.", "WARN")
        else:
            self._log("[C99] Native acceleration FALLBACK (NumPy)", "WARN")
        return bool(ok)

    def ai_worker_stats(self):
        b = getattr(self, "_ai_bridge", None)
        st = b.stats() if b is not None else {"running": False, "state": "IDLE"}
        st["vocal_peak"] = round(max(float(st.get("vocal_peak", 0.0)), float(getattr(self._ai_router, "vocal_peak", 0.0))), 3)
        st["music_peak"] = round(max(float(st.get("music_peak", 0.0)), float(getattr(self._ai_router, "music_peak", 0.0))), 3)
        st["drum_peak"] = round(max(float(st.get("drum_peak", 0.0)), float(getattr(self._ai_router, "drum_peak", 0.0))), 3)
        st["bass_peak"] = round(max(float(st.get("bass_peak", 0.0)), float(getattr(self._ai_router, "bass_peak", 0.0))), 3)
        return st

    def dome_peaks_8ch(self): return self._dome_peaks_8ch.copy()

    def spatial_doa_stats(self):
        d = getattr(self, "_doa_360", None)
        return d.stats() if d is not None else {"az_deg": 0.0, "elev_deg": 0.0, "rear_prob": 0.0, "obj_conf": 0.0, "mode": "idle", "trail": []}

    def cinema_fx_stats(self):
        lfe = getattr(self, "_cinema_lfe", None)
        fdn = getattr(self, "_room_fdn", None)
        return {
            "lfe": lfe.stats() if lfe is not None else {"active_drive": 0.0, "sub_harm_peak": 0.0, "native_c99": False},
            "fdn": fdn.stats() if fdn is not None else {"scene": "OFF", "rt60_s": 0.0, "wet_level": 0.0, "native_c99": False},
        }

    def multicore_telemetry(self):
        c0 = float(self.telemetry.summary().get("cpu_avg_pct", 0.0))
        ws = self.ai_worker_stats()
        c1 = min(100.0, float(ws.get("rtf", 0.0)) * 100.0) if ws.get("running") else 0.0
        cs = self.ai_conductor_stats()
        ds = self.spatial_doa_stats()
        c2_vad = (float(cs.get("infer_ms", 0.0)) / 32.0) * 100.0 if cs.get("running") else 0.0
        c2_yam = (float(cs.get("yamnet_infer_ms", 0.0)) / 480.0) * 100.0 if cs.get("semantic_backend") == "yamnet_521_onnx" else 0.0
        c2_m5 = (float(ds.get("infer_ms", 0.0)) / 16.0) * 100.0 if ds.get("running") else 0.0
        c2 = min(100.0, c2_vad + c2_yam + c2_m5)
        total_4core = min(100.0, (c0 + c1 + c2) / 4.0)
        return {
            "c0_rt_pct": round(c0, 1),
            "c1_stems_pct": round(c1, 1),
            "c2_ai_pct": round(c2, 1),
            "total_4core_pct": round(total_4core, 1),
        }

    def _stream_channels_out(self):
        cfg = self.active_config
        base = int(getattr(cfg, "channels_out", 2)) if cfg is not None else 2
        if base >= 6 and getattr(self, "dual_bridge", None) is not None and self.dual_bridge.is_active:
            return 8
        return base

    def quad_sync(self, log_reason=True):
        """UI thread (mount, then `housekeeping`): decide whether Desk Quad (4 ch) or Desk Hex
        (6 ch) live mode is wanted, (re)build the renderer when needed, and log state changes."""
        sset, reason = active_speaker_set(self.spatial_scene, self._stream_channels_out())
        sig, _ = quad_decision(self.spatial_scene, self._stream_channels_out())
        if sig is None or sset is None:
            self._quad_want = False
            self._quad = None
            if log_reason and self._quad_state != reason:
                preset = str(getattr(self.spatial_scene, "layout_preset", "")).strip().lower()
                intent = (self._stream_channels_out() >= 4
                          or preset.startswith("desk_quad_")
                          or preset == "desk_hex")
                if intent:
                    tag = "[HEX] 6-speaker" if (preset == "desk_hex" or self._stream_channels_out() >= 6) else "[QUAD] 4-speaker"
                    self._log(tag + " mode is off: " + str(reason) + ". The stereo mix runs on FL and FR.",
                              "WARN")
            self._quad_state = reason
            return False
        n_ch = sset.n_channels
        self._quad_fx_sync(n_ch)
        cur = self._quad
        if cur is not None and cur.sig == sig and cur.block_size == int(self.block_size) \
                and cur.renderer.sample_rate == float(self.sample_rate):
            self._quad_want = True
            return True
        try:
            mixer = QuadMixer.build(self.spatial_scene, sig, self.sample_rate, self.block_size)
        except Exception as e:
            self._quad_want = False
            self._quad = None
            msg = "could not build the renderer (%s: %s)" % (type(e).__name__, e)
            if self._quad_state != msg:
                tag = "[HEX] 6-speaker" if n_ch == 6 else "[QUAD] 4-speaker"
                self._log(tag + " mode is off: " + msg + ". The stereo mix runs on FL and FR.", "ERROR")
            self._quad_state = msg
            return False
        self._quad = mixer
        self._quad_want = True
        on_state = "on_" + sset.name
        if self._quad_state != on_state:
            if n_ch == 8:
                self._log("[6.1.2] 8-speaker dome mode on: FL FR SL SR RL RR (Realtek 6ch, unfiltered) + "
                          "TL TR + LR4 Sub (AB17X USB Altec VS4121). PI drift sync active.", "SUCCESS")
            elif n_ch == 6:
                self._log("[HEX] 6-speaker mode on: live renderer for FL FR SL SR RL RR "
                          "(whole-sample delay, no filter). Look-ahead mixing is off in this mode; "
                          "master FX run on all six channels and one linked limiter protects them.",
                          "SUCCESS")
            else:
                self._log("[QUAD] 4-speaker mode on: live renderer for FL FR RL RR (crossover %.0f Hz). "
                          "Look-ahead mixing is off in this mode; master FX run on all four channels and one linked limiter protects them."
                          % mixer.renderer.xover_hz, "SUCCESS")
        self._quad_state = on_state
        return True

    def _quad_fx_sync(self, n_channels=4):
        """UI thread: keep N independent master FX chains (4 for quad, 6 for hex) in step
        with `master_fx_l` without resetting filter/reverb state on parameter edits."""
        n_ch = int(n_channels)
        d = self.master_fx_l.to_dict()
        fx = self._quad_fx
        if fx is None or len(fx) != n_ch or fx[0].sample_rate != self.sample_rate:
            new = [EffectsChain(self.sample_rate) for _ in range(n_ch)]
            for c in new:
                c.from_dict(d)
            self._quad_fx = new
        elif d != self._quad_fx_dict:
            for c in fx:
                c.from_dict(d)
        self._quad_fx_dict = d

    def _declick(self, outdata, frames):
        """Mode switch (stereo <-> quad/hex, or a replaced renderer): decay any discontinuity
        linearly over ~5 ms across all active output columns."""
        n = min(int(frames), max(16, int(0.005 * self.sample_rate)))
        n_dc = min(outdata.shape[1], len(self._last_out))
        off = self._last_out[:n_dc] - outdata[0, :n_dc]
        ramp = 1.0 - np.arange(n, dtype=np.float32) / np.float32(n)
        seg = outdata[:n, :n_dc]
        seg += off[None, :] * ramp[:, None]
        np.clip(seg, -1.0, 1.0, out=seg)

    def _quad_for_block(self, frames):
        """Audio thread: the `QuadMixer` to use for this block, or None (stereo path)."""
        q = self._quad
        if q is None or frames > q.max_block or not self.is_active:
            return None
        sset, reason = active_speaker_set(self.spatial_scene, self._stream_channels_out())
        if reason is not None or sset is not q.speaker_set:
            return None
        return q

    def _quad_output(self, quad, outdata, frames, mix_l, mix_r, mg):
        n_ch = quad.n_channels; q = quad.out[:frames]; ps = self.spatial_scene.params
        is_612 = (n_ch == 8); lat_mode = str(ps["dh612_latency_mode"]) if is_612 else "live"
        aligned_mode = is_612 and (lat_mode == "aligned")
        if not aligned_mode: q[:, 0] += mix_l; q[:, 1] += mix_r
        quad.set_levels_from_params(ps); quad.apply_levels(q, frames)
        fx = self._quad_fx
        if fx is not None and len(fx) == n_ch:
            buf = quad.fxbuf
            for ch in range(n_ch):
                chain = fx[ch]
                if not chain.is_bypassed():
                    b = buf[ch, :frames]; np.copyto(b, q[:, ch]); q[:, ch] = chain.process(b)
            self._quad_fx_flush += 1
            if self._quad_fx_flush >= 16:
                self._quad_fx_flush = 0
                for chain in fx: chain.flush_denormals()
        if _scalar_float(mg):
            if mg != 1.0: np.multiply(q, mg, out=q)
        else:
            np.multiply(q, mg[:frames, None], out=q)
        bridge = getattr(self, "dual_bridge", None); has_usb = (is_612 and bridge is not None and bridge.is_active)
        if is_612 and frames:
            sub_db = float(ps["dh_sub_tap_db"])
            live_mute_heights = (lat_mode == "live" and str(ps["dh612_live_heights"]) == "mute")
            sub_align_auto = (str(ps["dh_sub_align_mode"]) == "auto") if "dh_sub_align_mode" in ps else False
            sub_gd_ms = 0.0
            ai_m_sub = str(ps["ai_mode"]) if "ai_mode" in ps else "off"
            if ai_m_sub != "off" and "ai_semantic_sub" in ps and sub_db > -60.0:
                sub_db = min(6.0, sub_db + float(ps["ai_semantic_sub"]) * float(self._ai_conductor.sub_boost_db))
            if sub_db > -60.0:
                fc_sub = float(ps["dh_sub_xover_hz"])
                self._sub_tap.set_cutoff(fc_sub)
                self._sub_tap.set_sum_mode(str(ps["dh_sub_sum_mode"]))
                user_pol = -1 if str(ps["dh_sub_polarity"]).strip().lower() in ("invert", "inverted", "-1") else 1
                eff_pol = -user_pol if sub_align_auto else user_pol
                self._sub_tap.set_polarity(eff_pol)
                if sub_align_auto:
                    sub_gd_ms = lr4_group_delay_ms(fc_sub)
                    self._ht_sub_delay.set_delay_ms(sub_gd_ms)
                    self._ht_sub_delay.process_inplace(q[:, 6:8], frames)
                else:
                    self._ht_sub_delay.set_delay_ms(0.0)
                    self._ht_sub_delay.process_inplace(q[:, 6:8], frames)
                sub = self._sub_tap.process_ear_level(q, frames)
                sub_f32 = np.ascontiguousarray(sub * np.float32(10.0 ** (sub_db / 20.0)), dtype=np.float32)
                lfe_amt = float(ps["ai_lfe_subharm"]) if (ai_m_sub != "off" and "ai_lfe_subharm" in ps) else 0.0
                if lfe_amt > 1e-3:
                    self._cinema_lfe.process_add_sub(
                        q, sub_f32, frames, amount=lfe_amt,
                        sub_impact_prob=float(self._ai_conductor.sub_impact_prob),
                        speech_prob=float(self._ai_conductor.speech_prob),
                    )
                self.sub_peak = 0.0 if live_mute_heights else (float(np.max(np.abs(sub_f32))) if frames else 0.0)
                q[:, 6] += sub_f32; q[:, 7] += sub_f32
            else:
                self.sub_peak = 0.0
                self._ht_sub_delay.set_delay_ms(0.0)
                self._ht_sub_delay.process_inplace(q[:, 6:8], frames)
            usb_trim = float(ps["dh_usb_trim_db"])
            if usb_trim != 0.0:
                ug = np.float32(10.0 ** (usb_trim / 20.0)); q[:, 6] *= ug; q[:, 7] *= ug
            hg = self._height_smooth.step(0.0 if live_mute_heights else 1.0, frames)
            if _scalar_float(hg):
                if hg == 0.0: q[:, 6] = 0.0; q[:, 7] = 0.0
                elif hg != 1.0: q[:, 6] *= np.float32(hg); q[:, 7] *= np.float32(hg)
            else:
                q[:, 6] *= hg; q[:, 7] *= hg
            ear_d_ms = (float(ps["dh612_align_delay_ms"]) + sub_gd_ms) if aligned_mode else 0.0
            self._ear_delay.set_delay_ms(ear_d_ms)
            self._ear_delay.process_inplace(q, frames)
        else:
            self.sub_peak = 0.0
            if aligned_mode:
                fg = np.float32(10.0 ** (float(quad.front_db) / 20.0))
                if _scalar_float(mg):
                    mon_g = np.float32(float(mg) * float(fg)); q[:, 0] += mix_l * mon_g; q[:, 1] += mix_r * mon_g
                else:
                    mon_g = mg[:frames] * fg; q[:, 0] += mix_l * mon_g; q[:, 1] += mix_r * mon_g
        lim = quad.limiter; lim.apply(q)
        if frames and (self._ai_conductor.viz_enabled or (str(ps["ai_mode"]) != "off" if "ai_mode" in ps else False)):
            if not getattr(self, "_conductor_fed_this_block", False):
                self._ai_conductor.push_48k_stereo(q[:, :2], frames)
        if frames and getattr(self._ai_conductor, "viz_enabled", False):
            for ch in range(min(8, n_ch)):
                col = q[:, ch]; hi = float(col.max()); lo = float(col.min())
                self._dome_peaks_8ch[ch] = hi if hi > -lo else -lo
        if is_612:
            n_real = min(6, outdata.shape[1]); np.copyto(outdata[:frames, :n_real], q[:, :n_real])
            if outdata.shape[1] > 6: np.copyto(outdata[:frames, 6:min(8, outdata.shape[1])], q[:, 6:min(8, outdata.shape[1])])
            if has_usb and frames:
                if self._usb_buf.shape[0] < frames: self._usb_buf = np.zeros((frames, 2), dtype=np.float32)
                np.copyto(self._usb_buf[:frames, :2], q[:, 6:8]); self._push_usb_block(self._usb_buf[:frames, :2], frames)
        else:
            np.copyto(outdata[:frames, :n_ch], q)
            if outdata.shape[1] > n_ch: outdata[:, n_ch:] = 0.0
        if frames:
            pk = lim.column_peaks(q); self.peak_l = float(np.max(pk[0::2])); self.peak_r = float(np.max(pk[1::2])); self.channel_peaks = pk.copy()
        else:
            self.peak_l = self.peak_r = 0.0

    def _run_upmix_pre_cal(self, quad, frames, want_lpc, want_plain):
        self._conductor_fed_this_block = False
        ps = self.spatial_scene.params
        upmix_preset = str(ps["upmix_preset"]) if "upmix_preset" in ps else "off"
        ai_mode = str(ps["ai_mode"]) if "ai_mode" in ps else "off"
        upmix_on = (upmix_preset != "off") and (quad.n_channels >= 6)
        ai_stem_on = (ai_mode in ("hybrid_2stem", "hybrid_4stem")) and self._ai_bridge.is_running and (quad.n_channels >= 6)
        if (upmix_on or ai_stem_on) and (want_lpc or want_plain):
            if not self._upmix_was_on:
                self._upmixer.reset(); self._ai_router.reset(); self._doa_pdc.reset(); self._upmix_was_on = True
            self._upmixer.update_from_params(ps)
            if self._upmix_in_buf.shape[0] < frames:
                self._upmix_in_buf = np.zeros((frames, 2), dtype=np.float32); self._upmix_out_8ch = np.zeros((frames, 8), dtype=np.float32)
            uin = self._upmix_in_buf[:frames]
            if want_lpc: np.copyto(uin, self._live_pc_buf[:frames, :2])
            else: uin.fill(0.0)
            if want_plain: uin[:, 0] += self._plain_mix_l[:frames]; uin[:, 1] += self._plain_mix_r[:frames]
            if ai_mode != "off" or self._ai_conductor.viz_enabled:
                self._ai_conductor.push_48k_stereo(uin, frames); self._conductor_fed_this_block = True
                if ai_mode != "off" and upmix_on: self._ai_conductor.apply_to_upmixer(self._upmixer, ps)
            uout = self._upmix_out_8ch[:frames]
            imm_360 = float(ps["ai_immersive_360"]) if (ai_mode != "off" and "ai_immersive_360" in ps) else 0.0
            bin_dec = bool(ps["ai_binaural_decode"]) if (ai_mode != "off" and "ai_binaural_decode" in ps) else False
            rear_f = float(ps["ai_rear_focus"]) if "ai_rear_focus" in ps else 0.70
            ht_f = float(ps["ai_height_focus"]) if "ai_height_focus" in ps else 0.75
            sem_priors = {
                "sky_prob": float(self._ai_conductor.sky_prob),
                "speech_prob": float(self._ai_conductor.speech_prob),
                "ring_prob": float(self._ai_conductor.ring_prob),
                "moving_obj_prob": float(getattr(self._ai_conductor, "moving_obj_prob", 0.0)),
            } if ai_mode != "off" else None
            # Silence short-circuit: after 48 consecutive silent blocks, zero output cleanly to save Core 0 CPU!
            in_pk = float(np.max(np.abs(uin))) if frames else 0.0
            if in_pk < 1e-6:
                self._idle_silent_blocks += 1
            else:
                self._idle_silent_blocks = 0
            if self._doa_in_buf.shape[0] < frames:
                self._doa_in_buf = np.zeros((frames, 2), dtype=np.float32)
                self._doa_aligned_buf = np.zeros((frames, 2), dtype=np.float32)
            upmix_lat = self._upmixer.algorithmic_latency_samples if upmix_on else 0
            if ai_stem_on:
                if self._ai_stems_buf.shape[0] < frames: self._ai_stems_buf = np.zeros((frames, 8), dtype=np.float32)
                derev = float(ps["ai_dialogue_dereverb"]) if "ai_dialogue_dereverb" in ps else 0.0
                is_4s = (ai_mode == "hybrid_4stem")
                self._ai_bridge.process_block(uin, self._ai_stems_buf, frames, dereverb=derev)
                # v094 Wiring Fix A: In normal stereo (Binaural OFF), protect front vocal bus by deferring it AFTER 360° steering!
                defer_v = (imm_360 > 1e-3) and (not bin_dec)
                self._ai_router.route_into(self._ai_stems_buf, self._upmixer, ps, uout, frames, is_4stem=is_4s, preserve_upmixer_params=True, defer_vocal=defer_v)
                room_fdn_amt = float(ps["ai_room_fdn"]) if (ai_mode != "off" and "ai_room_fdn" in ps) else 0.0
                if imm_360 > 1e-3:
                    doa_in = self._doa_in_buf[:frames]
                    if bin_dec:
                        # Reconstruct PDC-locked full-band stereo at bridge_lat (eliminates 37.3 ms Haas hijack!)
                        np.add(self._ai_stems_buf[:frames, 0:2], self._ai_stems_buf[:frames, 2:4], out=doa_in)
                        if is_4s:
                            doa_in += self._ai_stems_buf[:frames, 4:6]
                            doa_in += self._ai_stems_buf[:frames, 6:8]
                    else:
                        np.copyto(doa_in, self._ai_stems_buf[:frames, 2:4])
                    doa_al = self._doa_aligned_buf[:frames]
                    self._doa_pdc.process(doa_in, doa_al, frames, upmix_lat)
                    self._doa_360.apply_active_360_steering(doa_al, uout, frames, strength=imm_360, binaural_decode=bin_dec, sem_priors=sem_priors, rear_focus=rear_f, height_focus=ht_f)
                if defer_v:
                    self._ai_router.apply_deferred_vocal(uout, frames)
                if room_fdn_amt > 1e-3 and self._idle_silent_blocks < 96:
                    self._room_fdn.process_inplace(uout, frames, amount=room_fdn_amt, sem_priors=sem_priors)
                return uout, upmix_lat + self._ai_bridge.total_latency_samples
            if self._idle_silent_blocks >= 96:
                uout.fill(0.0)
                return uout, upmix_lat
            self._upmixer.process_block(uin, uout, frames)
            room_fdn_amt = float(ps["ai_room_fdn"]) if (ai_mode != "off" and "ai_room_fdn" in ps) else 0.0
            if imm_360 > 1e-3:
                # Delay uin by exact upmix_lat (512 samples) so steering aligns +-0 samples with Upmixer612!
                doa_al = self._doa_aligned_buf[:frames]
                self._doa_pdc.process(uin, doa_al, frames, upmix_lat)
                self._doa_360.apply_active_360_steering(doa_al, uout, frames, strength=imm_360, binaural_decode=bin_dec, sem_priors=sem_priors, rear_focus=rear_f, height_focus=ht_f)
            if room_fdn_amt > 1e-3:
                self._room_fdn.process_inplace(uout, frames, amount=room_fdn_amt, sem_priors=sem_priors)
            return uout, upmix_lat
        if self._upmix_was_on:
            self._upmixer.reset()
            self._upmix_was_on = False
        if want_lpc:
            if self._upmix_out_8ch.shape[0] < frames:
                self._upmix_out_8ch = np.zeros((frames, 8), dtype=np.float32)
            uout = self._upmix_out_8ch[:frames]
            uout.fill(0.0)
            np.copyto(uout[:, 0], self._live_pc_buf[:frames, 0])
            np.copyto(uout[:, 1], self._live_pc_buf[:frames, 1])
            return uout, 0
        return None, 0

    def _mix_tracks_quad(self, quad, tracks, armed_recording, any_solo, pos, frames, pg, stopped):
        """Quad twin of `_mix_tracks_direct` with F1 (pre-calibration upmix) + F2 (512-sample PDC + outline)."""
        self._has_plain_upmix = False
        want_lpc = bool(self._live_pc_has_audio and self.live_pc_monitor_enabled)
        if stopped:
            for t in tracks:
                if t in armed_recording:
                    continue
                t.peak = 0.0
                if t.tail_samples_left > 0:
                    t.tail_samples_left = 0
                    t.effects.reset_state()
                    if hasattr(t, "effects_r"): t.effects_r.reset_state()
            if want_lpc:
                quad.resume()
                quad.begin_block(frames, ())
                pre_add, _ = self._run_upmix_pre_cal(quad, frames, True, False)
                quad.render(frames, pre_cal_add=pre_add, pdc_3d_samples=0)
            else:
                if self._upmix_was_on:
                    self._upmixer.reset(); self._upmix_was_on = False
                quad.silence(frames)
            return
        quad.resume()
        scene = self.spatial_scene
        quad.set_ambience(scene.params[quad.speaker_set.ambience_key])
        scene_on = bool(scene.enabled)
        sr = float(self.sample_rate)
        t_mid = (pos + 0.5 * frames) / sr
        mrot = scene.effective_rotation_deg(t_mid) if scene_on else 0.0
        quad.begin_block(frames, tracks)
        ps = getattr(scene, "params", None)
        _ai_m_q = str(ps["ai_mode"]) if (ps is not None and "ai_mode" in ps) else "off"
        _ai_s_q = (_ai_m_q in ("hybrid_2stem", "hybrid_4stem")) and self._ai_bridge.is_running
        use_plain_upmix = (
            quad.n_channels >= 6
            and ps is not None
            and bool(ps["upmix_apply_to_tracks"])
            and ((("upmix_preset" in ps) and str(ps["upmix_preset"]) != "off") or _ai_s_q)
        )
        if use_plain_upmix:
            if len(self._plain_mix_l) < frames:
                self._plain_mix_l = np.zeros(frames, dtype=np.float32)
                self._plain_mix_r = np.zeros(frames, dtype=np.float32)
            self._plain_mix_l[:frames].fill(0.0)
            self._plain_mix_r[:frames].fill(0.0)

        for t in tracks:
            if t in armed_recording:
                continue
            active = (not t.mute) and (not any_solo or t.solo)
            sp = getattr(t, "spatial", None)
            is_3d = scene_on and sp is not None and sp.enabled

            if is_3d:
                mg_t = _track_mono_gain(t, active, frames, self.sample_rate, pg)
                if _scalar_float(mg_t) and mg_t == 0.0:
                    t.peak = 0.0
                    continue
                slot = quad.slot_for(t, KIND_3D)
                if slot < 0:
                    t.peak = 0.0
                    continue
                row = quad.row(slot)
                has_audio = t.read_into(pos, row)
                fx_bypassed = t.effects.is_bypassed()
                if has_audio:
                    if not fx_bypassed:
                        t.tail_samples_left = _tail_samples(t.effects, self.sample_rate)
                        row[:] = t.effects.process(row)
                elif t.tail_samples_left > 0 and not fx_bypassed:
                    t.tail_samples_left -= frames
                    row[:] = t.effects.process(row)
                    if t.tail_samples_left <= 0:
                        row *= _fade_out(frames)
                        t.effects.reset_state()
                    has_audio = True
                if not has_audio:
                    t.peak = 0.0
                    continue
                t.peak = _abs_peak(row) * t.gain
                row *= mg_t
                tx, ty, tz = sp.evaluate(t_mid, master_rot_deg=mrot)[:3]
                quad.add_3d(slot, tx, ty, tz, sp.spread)
            else:
                lg, rg = _track_gains(t, active, frames, self.sample_rate, pg)
                if _scalar_float(lg) and lg == 0.0 and _scalar_float(rg) and rg == 0.0:
                    t.peak = 0.0
                    continue
                if getattr(t, "has_stereo", False):
                    s_l, s_r = t.get_stereo_samples(pos, frames)
                    fx_bypassed = t.effects.is_bypassed()
                    if np.any(s_l) or np.any(s_r):
                        if not fx_bypassed:
                            t.tail_samples_left = _tail_samples(t.effects, self.sample_rate)
                            t.sync_stereo_fx()
                            s_l = t.effects.process(s_l)
                            s_r = t.effects_r.process(s_r)
                    elif t.tail_samples_left > 0 and not fx_bypassed:
                        t.tail_samples_left -= frames
                        t.sync_stereo_fx()
                        s_l = t.effects.process(s_l)
                        s_r = t.effects_r.process(s_r)
                        if t.tail_samples_left <= 0:
                            fo = _fade_out(frames)
                            s_l = s_l * fo; s_r = s_r * fo
                            t.effects.reset_state(); t.effects_r.reset_state()
                    else:
                        t.peak = 0.0
                        continue
                    t.peak = max(_abs_peak(s_l), _abs_peak(s_r)) * t.gain
                else:
                    samples = t.get_samples(pos, frames)
                    fx_bypassed = t.effects.is_bypassed()
                    if np.any(samples):
                        if not fx_bypassed:
                            t.tail_samples_left = _tail_samples(t.effects, self.sample_rate)
                            samples = t.effects.process(samples)
                    elif t.tail_samples_left > 0 and not fx_bypassed:
                        t.tail_samples_left -= frames
                        samples = t.effects.process(samples)
                        if t.tail_samples_left <= 0:
                            samples = samples * _fade_out(frames)
                            t.effects.reset_state()
                    else:
                        t.peak = 0.0
                        continue
                    t.peak = _abs_peak(samples) * t.gain
                    s_l = s_r = samples
                if use_plain_upmix:
                    self._plain_mix_l[:frames] += s_l * lg
                    self._plain_mix_r[:frames] += s_r * rg
                    self._has_plain_upmix = True
                else:
                    sl = quad.slot_for(t, KIND_L)
                    sr_ = quad.slot_for(t, KIND_R)
                    if sl < 0 or sr_ < 0:
                        continue
                    np.multiply(s_l, lg, out=quad.row(sl))
                    np.multiply(s_r, rg, out=quad.row(sr_))

        # Note: Keep Upmixer612 draining its 512-sample STFT FIFO whenever plain upmix is active on the timeline
        # so an impulse or clip tail flushes cleanly instead of getting stuck when a trailing block is silent!
        want_plain_drain = bool(self._has_plain_upmix or (use_plain_upmix and self._upmix_was_on))
        pre_add, pdc_s = self._run_upmix_pre_cal(quad, frames, want_lpc, want_plain_drain)
        quad.render(frames, pre_cal_add=pre_add, pdc_3d_samples=pdc_s if (pre_add is not None and pdc_s > 0) else 0)

    def invalidate_lookahead(self):
        """Force the background lookahead prefetcher to re-render from the current state."""
        self._lookahead.invalidate()

    def lookahead_cpu_load(self):
        """Background lookahead worker CPU load (0..1+), or 0.0 when inactive."""
        return self._lookahead.worker_cpu_load()

    @property
    def lookahead_active(self):
        return bool(
            self.is_active
            and self.lookahead_enabled
            and not self._quad_want
            and len(self._tracks_view) >= self.lookahead_threshold
        )

    def _ensure_batch_src(self, k, frames):
        cap_k, cap_f = self._batch_cap
        if k > cap_k or frames != cap_f or self._batch_src is None:
            new_k = max(k, cap_k, 16)
            self._batch_src = np.zeros((new_k, frames), dtype=np.float32)
            self._batch_cap = (new_k, frames)
        return self._batch_src

    def _mix_tracks_direct(self, tracks, armed_recording, any_solo, pos, frames, pg, stopped,
                           mix_l, mix_r, room_l, room_r,
                           spatial_bank=None, spatial_room=None, batch_src=None):
        """High-speed track mixer using zero-allocation reads + batched BLAS
        DelayBankSpatialMixer for all 3D tracks."""
        if stopped:
            for t in tracks:
                if t in armed_recording:
                    continue
                t.peak = 0.0                         # T014: mixer meter reads this
                if t.tail_samples_left > 0:
                    t.tail_samples_left = 0
                    t.effects.reset_state()
                prop_p = getattr(t, '_prop_proc', None)
                if prop_p is not None:
                    prop_p.reset()
                src_p = getattr(t, '_src_phys', None)
                if src_p is not None:
                    src_p.reset()
            (spatial_bank or self._spatial_bank).reset()
            (spatial_room or self._spatial_room).reset()
            if self._v3_room is not None:
                self._v3_room.reset()
            if self._xtc_proc is not None:
                self._xtc_proc.reset()
            if self._sofa_conv is not None:
                self._sofa_conv.reset()
            return

        scene = self.spatial_scene
        scene_on = bool(scene.enabled)
        sr = float(self.sample_rate)
        t_mid = (pos + 0.5 * frames) / sr
        mrot = scene.effective_rotation_deg(t_mid) if scene_on else 0.0
        ht_active = (
            scene_on
            and hasattr(scene, "params")
            and scene.params["panner"] != "legacy"
            and scene.params["head_tracking"] != "off"
        )
        if ht_active:
            if scene.params["head_tracking"] == "manual" and hasattr(scene, "listener"):
                self.head_tracker.set_target_quat(scene.listener.orientation)
                self.head_tracker.set_target_pos(scene.listener.position)
            q_head_cur, pos_head_cur = self.head_tracker.step(frames / sr, scene.params)
        else:
            q_head_cur, pos_head_cur = None, None
        lmode = scene.listening_mode
        bank = spatial_bank or self._spatial_bank
        room_fx = spatial_room or self._spatial_room

        n_total = len(tracks)
        if scene_on and n_total:
            if batch_src is not None and batch_src.shape[0] >= n_total and batch_src.shape[1] == frames:
                src_mat = batch_src
            else:
                src_mat = self._ensure_batch_src(n_total, frames)
        else:
            src_mat = None

        k3d = 0
        az_list = []
        el_list = []
        dist_list = []
        gain_list = []
        rm_list = []
        sp_list = []

        for t in tracks:
            if t in armed_recording:
                continue
            active = (not t.mute) and (not any_solo or t.solo)
            sp = getattr(t, "spatial", None)
            is_3d = scene_on and sp is not None and sp.enabled

            if is_3d:
                mg_t = _track_mono_gain(t, active, frames, self.sample_rate, pg)
                if _scalar_float(mg_t) and mg_t == 0.0:
                    t.peak = 0.0
                    continue
                row = src_mat[k3d]
                has_audio = t.read_into(pos, row)
                fx_bypassed = t.effects.is_bypassed()
                if has_audio:
                    if not fx_bypassed:
                        t.tail_samples_left = _tail_samples(t.effects, self.sample_rate)
                        row[:] = t.effects.process(row)
                elif t.tail_samples_left > 0 and not fx_bypassed:
                    t.tail_samples_left -= frames
                    row[:] = t.effects.process(row)
                    if t.tail_samples_left <= 0:
                        row *= _fade_out(frames)
                        t.effects.reset_state()
                    has_audio = True
                if not has_audio:
                    t.peak = 0.0
                    continue
                t.peak = _abs_peak(row) * t.gain
                if _scalar_float(mg_t):
                    g_scalar = mg_t
                else:
                    row *= mg_t
                    g_scalar = 1.0
                tx, ty, tz, az, el, dist = sp.evaluate(t_mid, master_rot_deg=mrot)
                if ht_active and q_head_cur is not None:
                    ph = world_to_head_frame((tx, ty, tz), pos_head_cur, q_head_cur)
                    az, el, dist = sm_cart_to_sph(ph[0], ph[1], ph[2])
                if hasattr(scene, "params") and scene.params["doppler_enabled"]:
                    prop_p = getattr(t, "_prop_proc", None)
                    if prop_p is None or prop_p.sample_rate != sr:
                        prop_p = t._prop_proc = PropagationProcessor(self.sample_rate, scene.params)
                    lis_pos = scene.listener.position if hasattr(scene, "listener") else (0.0, 0.0, 0.0)
                    t_end = (pos + frames) / sr
                    pos_fn = (lambda tt, _sp=sp, _mr=mrot: _sp.evaluate(tt, master_rot_deg=_mr)[:3]) if scene.params["retarded_time_enabled"] else None
                    row[:], _ = prop_p.process_block(
                        row, (tx, ty, tz), listener_pos=lis_pos, params=scene.params,
                        apply_distance_gain=False, apply_air_absorption=True,
                        pos_fn=pos_fn, t_end_sec=t_end,
                    )
                rm_send_eff = float(sp.room_send)
                if hasattr(scene, "params") and scene.params["panner"] != "legacy":
                    ps = scene.params
                    dir_ov = getattr(sp, "directivity_a_override", None)
                    need_phys = (
                        (dir_ov is not None and dir_ov < 0.999)
                        or ps["directivity_a"] < 0.999
                        or (ps["near_field_enabled"] and dist < ps["near_field_radius_m"])
                        or ps["occlusion_enabled"]
                        or ps["velocity_mod_enabled"]
                    )
                    if need_phys:
                        src_p = getattr(t, "_src_phys", None)
                        if src_p is None or src_p.sample_rate != sr:
                            src_p = t._src_phys = SourcePhysicsProcessor(self.sample_rate)
                        lis_pos = scene.listener.position if hasattr(scene, "listener") else (0.0, 0.0, 0.0)
                        kin = sp.evaluate_kinematics(t_mid, master_rot_deg=mrot, listener_pos=lis_pos)
                        row[:], pinfo = src_p.process_block(
                            row, kin, listener_pos=lis_pos, params=ps,
                            occluders=getattr(scene, "occluders", ()),
                            directivity_a_override=dir_ov,
                        )
                        rm_send_eff = min(1.0, rm_send_eff + pinfo["velocity_delta_wet"])
                az_list.append(az)
                el_list.append(el)
                dist_list.append(dist)
                gain_list.append(g_scalar)
                rm_list.append(rm_send_eff)
                sp_list.append(sp.spread)
                k3d += 1
            else:
                lg, rg = _track_gains(t, active, frames, self.sample_rate, pg)
                if _scalar_float(lg) and lg == 0.0 and _scalar_float(rg) and rg == 0.0:
                    t.peak = 0.0
                    continue
                if getattr(t, "has_stereo", False):
                    s_l, s_r = t.get_stereo_samples(pos, frames)
                    fx_bypassed = t.effects.is_bypassed()
                    if np.any(s_l) or np.any(s_r):
                        if not fx_bypassed:
                            t.tail_samples_left = _tail_samples(t.effects, self.sample_rate)
                            t.sync_stereo_fx()
                            s_l = t.effects.process(s_l)
                            s_r = t.effects_r.process(s_r)
                    elif t.tail_samples_left > 0 and not fx_bypassed:
                        t.tail_samples_left -= frames
                        t.sync_stereo_fx()
                        s_l = t.effects.process(s_l)
                        s_r = t.effects_r.process(s_r)
                        if t.tail_samples_left <= 0:
                            fo = _fade_out(frames)
                            s_l = s_l * fo; s_r = s_r * fo
                            t.effects.reset_state(); t.effects_r.reset_state()
                    else:
                        t.peak = 0.0
                        continue
                    t.peak = max(_abs_peak(s_l), _abs_peak(s_r)) * t.gain
                    mix_l += s_l * lg
                    mix_r += s_r * rg
                else:
                    samples = t.get_samples(pos, frames)
                    fx_bypassed = t.effects.is_bypassed()
                    if np.any(samples):
                        if not fx_bypassed:
                            t.tail_samples_left = _tail_samples(t.effects, self.sample_rate)
                            samples = t.effects.process(samples)
                    elif t.tail_samples_left > 0 and not fx_bypassed:
                        t.tail_samples_left -= frames
                        samples = t.effects.process(samples)
                        if t.tail_samples_left <= 0:
                            samples = samples * _fade_out(frames)
                            t.effects.reset_state()
                    else:
                        t.peak = 0.0
                        continue
                    t.peak = _abs_peak(samples) * t.gain
                    mix_l += samples * lg
                    mix_r += samples * rg

        if k3d > 0:
            has_v3_params = hasattr(scene, "params")
            use_true_xtc = (
                has_v3_params
                and lmode == "laptop"
                and scene.params["panner"] != "legacy"
                and bool(scene.params["xtc_enabled"])
            )
            sofa_ds = getattr(scene, "_hrtf_dataset", None)
            use_sofa = (
                has_v3_params
                and scene.params["hrtf_source"] == "sofa"
                and sofa_ds is not None
                and lmode in ("headphones", "laptop")
            )
            if use_sofa:
                if (self._sofa_conv is None
                        or self._sofa_conv.n_sources < k3d
                        or self._sofa_conv.block_size != frames
                        or self._sofa_conv.n_taps != sofa_ds.n_taps):
                    self._sofa_conv = BatchedBinauralConvolver(max(k3d, 16), frames, sofa_ds.n_taps)
                itd_sc = float(scene.params["itd_scale"])
                for idx_s in range(k3d):
                    p_dir = sm_sph_to_cart(az_list[idx_s], el_list[idx_s])
                    hl, hr, _ = sofa_ds.interpolate(p_dir, itd_scale=itd_sc)
                    g_s = float(gain_list[idx_s]) / (1.0 + 0.34 * max(0.0, float(dist_list[idx_s]) - 0.9))
                    self._sofa_conv.set_hrir(idx_s, hl * g_s, hr * g_s)
                tl, tr = self._sofa_conv.process_batch(src_mat[:k3d])
                rl = np.zeros(frames, dtype=np.float32)
                rr = np.zeros(frames, dtype=np.float32)
            else:
                eff_lmode = "headphones" if use_true_xtc else lmode
                tl, tr, rl, rr = bank.process_batch(
                    src_mat[:k3d],
                    np.asarray(az_list, dtype=np.float32),
                    np.asarray(el_list, dtype=np.float32),
                    np.asarray(dist_list, dtype=np.float32),
                    np.asarray(gain_list, dtype=np.float32),
                    np.asarray(rm_list, dtype=np.float32),
                    np.asarray(sp_list, dtype=np.float32),
                    listening_mode=eff_lmode,
                )
            if scene.room_wet > 1e-4 and np.any(rl):
                if has_v3_params and scene.params["panner"] != "legacy" and hasattr(scene, "room_b"):
                    wl, wr = self._v3_room.process_bus(rl, rr, scene.room_b, scene.params)
                else:
                    wl, wr = room_fx.process(rl, rr, wet=scene.room_wet, room_size=scene.room_size)
                tl = (tl + wl).astype(np.float32)
                tr = (tr + wr).astype(np.float32)
            if use_true_xtc:
                xtc_sig = (
                    int(self.sample_rate), frames,
                    float(scene.params["xtc_beta"]),
                    float(scene.params["xtc_head_shadow"]),
                    int(scene.params["xtc_fir_taps"]),
                    float(scene.params["speaker_span_deg"]),
                    float(scene.params["temperature_c"]),
                    scene.params["xtc_mode"],
                    float(scene.params["xtc_speaker_spacing_cm"]),
                    float(scene.params["xtc_listen_distance_cm"]),
                    tuple((s.id, round(s.x, 3), round(s.y, 3), round(s.z, 3), s.enabled)
                          for s in getattr(scene, "speakers", ())),
                    (round(scene.listener.x, 3), round(scene.listener.y, 3), round(scene.listener.z, 3))
                    if hasattr(scene, "listener") else (0.0, 0.0, 0.0),
                )
                if self._xtc_proc is None or self._xtc_sig != xtc_sig:
                    xtc_bank = design_xtc_filters(
                        sample_rate=self.sample_rate,
                        params=scene.params,
                        speakers=getattr(scene, "speakers", None),
                        listener=getattr(scene, "listener", None),
                    )
                    self._xtc_proc = CrosstalkCanceller(xtc_bank, block_size=frames)
                    self._xtc_sig = xtc_sig
                tl, tr = self._xtc_proc.process_block(tl, tr)
            mix_l += tl
            mix_r += tr
        elif (hasattr(scene, "params") and scene.params["panner"] != "legacy"
              and hasattr(scene, "room_b") and scene.room_wet > 1e-4
              and any(getattr(t, "spatial", None) and t.spatial.enabled for t in tracks)):
            z0 = np.zeros(frames, dtype=np.float32)
            wl, wr = self._v3_room.process_bus(z0, z0, scene.room_b, scene.params)
            mix_l += wl
            mix_r += wr

def _tail_samples(chain, sample_rate):
    """How long (in samples) delay / reverb keep ringing after the input
    goes silent. Cheap arithmetic only, safe to call from the audio thread."""
    tail = int(0.25 * sample_rate)       # EQ / compressor / distortion ring-out
    d = chain.delay
    if d.enabled:
        fb = min(max(d.feedback, 0.0), 0.95)
        repeats = 1 if fb <= 0.0 else min(30, math.ceil(math.log(0.001) / math.log(fb)))
        tail = max(tail, int(d.time_sec * sample_rate * (repeats + 1)))
    r = chain.reverb
    if r.enabled:
        fb = 0.6 + r.room_size * 0.38
        repeats = min(200, math.ceil(math.log(0.001) / math.log(min(fb, 0.99))))
        tail = max(tail, int(repeats * 0.04 * sample_rate))   # longest comb ~40 ms
        tail = min(tail, int(8 * sample_rate))
    return tail


def _scalar_float(v):
    return isinstance(v, float)


def _abs_peak(x):
    """Largest absolute sample of a block as a float. max() and min() return scalars, so unlike
    np.abs(x).max() nothing is allocated (safe in the audio callback)."""
    if len(x) == 0:
        return 0.0
    hi = x.max()
    lo = x.min()
    return float(hi if hi > -lo else -lo)


_FADES = {}


def _fade_out(n):
    f = _FADES.get(n)
    if f is None:
        f = (1.0 - np.arange(1, n + 1, dtype=np.float32) / n)
        if len(_FADES) < 64:
            _FADES[n] = f
    return f


def _track_gains(t, active, frames, sample_rate, pg):
    """Smoothed (click-free) left/right gain for one track: volume, pan, mute,
    solo and the transport fade all glide over ~8 ms instead of stepping."""
    sm = getattr(t, "_gain_smooth", None)
    if sm is None:
        sm = t._gain_smooth = (ParamSmoother(sample_rate, 8.0), ParamSmoother(sample_rate, 8.0))
    lt, rt = _pan_gains(t.gain, t.pan)
    if not active:
        lt = rt = 0.0
    lg = sm[0].step(lt, frames)
    rg = sm[1].step(rt, frames)
    if not (_scalar_float(pg) and pg == 1.0):
        lg = lg * pg
        rg = rg * pg
    return lg, rg


def _pan_gains(gain, pan):
    pan = max(-1.0, min(1.0, pan))
    l_gain = gain * (1.0 - max(pan, 0.0))
    r_gain = gain * (1.0 + min(pan, 0.0))
    return l_gain, r_gain


def _track_mono_gain(t, active, frames, sample_rate, pg):
    """Smoothed mono track gain (volume + mute/solo + transport gate) for 3D tracks."""
    sm = getattr(t, "_mono_smooth", None)
    if sm is None:
        sm = t._mono_smooth = ParamSmoother(sample_rate, 8.0)
    target = float(t.gain) if active else 0.0
    g = sm.step(target, frames)
    if not (_scalar_float(pg) and pg == 1.0):
        g = g * pg
    return g


class _LookaheadMixer:
    """DAW-style Anticipative Background Prefetch Mixer.

    Renders large 1024-sample stereo chunks of all non-recording playback tracks
    on a dedicated background thread (using OpenBLAS GIL-free matrix ops inside
    DelayBankSpatialMixer) and feeds a lock-free ring buffer.

    The real-time PortAudio callback simply slices `frames` samples out of the
    ring buffer in <0.05 ms (<1% callback CPU), eliminating audio dropouts and
    UI freezes even with 122+ active 3D instruments.
    """

    CHUNK = 1024
    RING_CAP = 8192      # ~170 ms max buffer at 48 kHz
    TARGET_FILL = 2048   # ~42 ms cushion (snappy edits + dropout-proof)

    def __init__(self, engine):
        self.engine = engine
        self._ring_l = np.zeros(self.RING_CAP, dtype=np.float32)
        self._ring_r = np.zeros(self.RING_CAP, dtype=np.float32)
        self._tmp_l = np.zeros(self.CHUNK, dtype=np.float32)
        self._tmp_r = np.zeros(self.CHUNK, dtype=np.float32)
        self._tmp_rl = np.zeros(self.CHUNK, dtype=np.float32)
        self._tmp_rr = np.zeros(self.CHUNK, dtype=np.float32)
        self._batch_src = np.zeros((32, self.CHUNK), dtype=np.float32)
        self._w = 0
        self._r = 0
        self._render_pos = 0
        self._ring_start_pos = 0
        self._gen = 0
        self._seen_gen = -1
        self._running = False
        self._wake = threading.Event()
        self._thread = None
        self._avg_load = 0.0
        self._bank = DelayBankSpatialMixer(engine.sample_rate)
        self._room = SpatialRoomFX(engine.sample_rate)

    def start(self):
        if self._running:
            return
        self._bank = DelayBankSpatialMixer(self.engine.sample_rate)
        self._room = SpatialRoomFX(self.engine.sample_rate)
        self._running = True
        self.invalidate()
        self._thread = threading.Thread(target=self._loop, name="LL-LookaheadMixer", daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        self._wake.set()
        th = self._thread
        self._thread = None
        if th is not None and th.is_alive():
            th.join(timeout=0.5)
        self._avg_load = 0.0

    def invalidate(self):
        self._gen += 1
        self._wake.set()

    def wake(self):
        self._wake.set()

    def worker_cpu_load(self):
        return float(self._avg_load) if self._running else 0.0

    def read_block(self, expected_pos, frames, dst_l, dst_r):
        """Called from the audio callback (lock-free, zero allocation).
        Copies `frames` pre-rendered samples if aligned & available; returns True on hit."""
        if self._seen_gen != self._gen:
            self._wake.set()
            return False
        avail = self._w - self._r
        if avail < frames:
            self._wake.set()
            return False
        r = self._r
        # Guard against timeline position slip (seeks, loop wraps, driver jumps)
        if not self.engine.loop_enabled:
            if (self._ring_start_pos + r) != int(expected_pos):
                self.invalidate()
                return False
        else:
            region = max(1, int(self.engine.loop_end) - int(self.engine.loop_start))
            ls = int(self.engine.loop_start)
            want = ls + (((self._ring_start_pos + r) - ls) % region)
            if want != int(expected_pos):
                self.invalidate()
                return False
        cap = self.RING_CAP
        pos_mod = r % cap
        first = min(frames, cap - pos_mod)
        dst_l[:first] = self._ring_l[pos_mod:pos_mod + first]
        dst_r[:first] = self._ring_r[pos_mod:pos_mod + first]
        if first < frames:
            rem = frames - first
            dst_l[first:frames] = self._ring_l[:rem]
            dst_r[first:frames] = self._ring_r[:rem]
        self._r = r + frames
        if (self._w - self._r) < self.TARGET_FILL:
            self._wake.set()
        return True

    def _loop(self):
        eng = self.engine
        cap = self.RING_CAP
        chunk = self.CHUNK
        while self._running:
            if not (eng.is_active and eng.lookahead_enabled and eng.is_playing
                    and not eng._quad_want and not eng.loop_enabled
                    and len(eng._tracks_view) >= eng.lookahead_threshold):
                self._avg_load = 0.0
                self._wake.wait(timeout=0.05)
                self._wake.clear()
                continue

            cur_gen = self._gen
            if self._seen_gen != cur_gen:
                self._r = 0
                self._w = 0
                self._render_pos = int(eng.playhead)
                self._ring_start_pos = self._render_pos
                self._bank.reset()
                self._room.reset()
                self._seen_gen = cur_gen

            fill = self._w - self._r
            if fill >= self.TARGET_FILL or (fill + chunk) > cap:
                self._wake.wait(timeout=0.006)
                self._wake.clear()
                continue

            tracks = eng._tracks_view
            if len(tracks) > self._batch_src.shape[0]:
                self._batch_src = np.zeros((max(len(tracks), 32), chunk), dtype=np.float32)
            any_solo = any(t.solo for t in tracks)
            armed_rec = [t for t in tracks if t.armed and t.recording]
            t0 = time.perf_counter()
            self._tmp_l.fill(0.0)
            self._tmp_r.fill(0.0)
            self._tmp_rl.fill(0.0)
            self._tmp_rr.fill(0.0)
            try:
                eng._mix_tracks_direct(
                    tracks, armed_rec, any_solo,
                    self._render_pos, chunk, 1.0, False,
                    self._tmp_l, self._tmp_r, self._tmp_rl, self._tmp_rr,
                    spatial_bank=self._bank, spatial_room=self._room,
                    batch_src=self._batch_src,
                )
            except Exception:
                time.sleep(0.01)
                continue
            dt = time.perf_counter() - t0
            budget = chunk / float(eng.sample_rate)
            load = dt / budget if budget > 0 else 0.0
            self._avg_load = self._avg_load * 0.85 + load * 0.15

            if self._gen != cur_gen:
                continue

            w = self._w
            pos_mod = w % cap
            first = min(chunk, cap - pos_mod)
            self._ring_l[pos_mod:pos_mod + first] = self._tmp_l[:first]
            self._ring_r[pos_mod:pos_mod + first] = self._tmp_r[:first]
            if first < chunk:
                rem = chunk - first
                self._ring_l[:rem] = self._tmp_l[first:chunk]
                self._ring_r[:rem] = self._tmp_r[first:chunk]
            self._w = w + chunk

            nxt = self._render_pos + chunk
            if eng.loop_enabled:
                region = max(1, eng.loop_end - eng.loop_start)
                nxt = eng.loop_start + ((nxt - eng.loop_start) % region)
            self._render_pos = nxt


def sm_sph_to_cart(az_deg, el_deg):
    import math as _m
    az = _m.radians(float(az_deg))
    el = _m.radians(max(-89.9, min(89.9, float(el_deg))))
    ce = _m.cos(el)
    return (ce * _m.sin(az), ce * _m.cos(az), _m.sin(el))


def sm_cart_to_sph(x, y, z):
    import math as _m
    d = _m.sqrt(x * x + y * y + z * z)
    if d < 1e-9:
        return (0.0, 0.0, 0.0)
    az = _m.degrees(_m.atan2(x, y))
    el = _m.degrees(_m.asin(max(-1.0, min(1.0, z / d))))
    return (az, el, d)
