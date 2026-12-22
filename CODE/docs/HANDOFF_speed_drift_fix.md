# Speed & Drift Fixes (v071)

Date: 22 Dec 2026. Base: `PROJECT_v070_output_only.zip`.

## Fixes Included
1. **MP3 / compressed import (`CODE/track.py`, `CODE/app.py`):** Decodes via `ffmpeg` first when installed (eliminates VBR MP3 frame skips in `libsndfile`), falls back to `soundfile`, checks decoded vs container duration and logs `[IMPORT]` warnings if they differ by >1% or >1s. Expanded file dialog to `*.m4a *.aac *.opus *.webm *.wma`.
2. **Exact polyphase resampling (`CODE/track.py`):** Replaced endpoint-skewed `np.linspace` linear interp with `scipy.signal.resample_poly` using exact reduced ratios (e.g., `160/147` for 44.1 -> 48 kHz), with exact-ratio linear fallback.
3. **Sample-rate change protection (`CODE/track.py`, `CODE/audio_engine.py`):** Added `Track.resample_to()` and wired `_apply_sample_rate()` to resample existing tracks, rebuild track FX chains at the new rate, and scale `playhead`, `loop_start`, and `loop_end` (preserving explicit non-zero loop lengths).
4. **Actual driver sample-rate check (`CODE/audio_engine.py`, `CODE/split_stream.py`):** `open_stream()` reads `stream.samplerate` after `stream.start()` and re-syncs engine & tracks if the driver opened at a different rate than requested.
5. **Project load rate protection (`CODE/project_io.py`, `CODE/app.py`):** `load_project()` now checks each WAV's `file_sr` and accepts `target_sample_rate`, auto-resampling mismatched tracks and scaling offsets/loops.
6. **Real-time clock-drift monitor (`CODE/telemetry.py`, `CODE/debug_log.py`, `CODE/audio_engine.py`):** Zero-allocation wall-clock rate check exposes `measured_sr`, `clock_ratio`, and `clock_drift_pct` in the Debug Report (`measured clock`) and logs a single `[CLOCK]` WARN if drift >= 1.5% over >= 5 s.
7. **Lookahead position guard (`CODE/audio_engine.py`):** `_LookaheadMixer.read_block()` verifies `expected_pos` against the ring buffer offset (invalidating on any mismatch) and pauses lookahead while `loop_enabled` is on.

## Tests Run
- 12 core + speed/drift + output-only + hex/quad/golden suites via `xvfb-run python -m unittest`: all passed (0 failures, 0 errors).
- 4 additional hex suites (`test_desk_hex`, `test_hex_speaker_test`, `test_hex_reference`, `test_hex_live`): all passed.
- Mocked `project_io.load_project` 44.1 -> 48 kHz resampling test and `debug_log.engine_snapshot` clock line test: passed.

## Not Tested Here
- Real `soundfile` and `ffmpeg` binary decoding (neither is installed in the sandbox).
- `test_phase9_debug_tab.py` GUI tests (import `app -> project_io -> soundfile`).
- Live Windows WASAPI / ASIO hardware playback and real-PC clock ratio readout.
