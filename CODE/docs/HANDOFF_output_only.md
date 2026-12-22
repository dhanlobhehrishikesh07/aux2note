# Output-Only Mode (v070)

Date: 22 Dec 2026. Base: `PROJECT_v069_hex_H8.zip`.

Allows mounting `Windows WASAPI` (Shared or Exclusive) on 2, 4, or 6 channels with `Input Device = None (output only)` so playback and 6-speaker Desk Hex work even when all 3 rear analog jacks are used for 5.1 outputs and zero WASAPI inputs exist.

## Changes
- `settings_store.py`: `NO_INPUT_LABEL = "None (output only)"`; `build_config` sets `channels_in=0, split=False` when `in_id is None`.
- `stream_config.py`: `StreamConfig.output_only`, `"out-only"` label suffix, `build_ladder` forces `split=False`, `check_same_hostapi` validates output only.
- `audio_engine.py`: opens `sd.OutputStream` via `_out_only_callback` (reused silent buffer), handles float `stream.latency`, guards `run_calibration()`.
- `audio_settings_panel.py`: puts `None (output only)` at top of Input Device dropdown (auto-selected when 0 inputs exist), parses `in_id` and `out_id` separately, disables `Split in/out` when output-only, keeps `CALIBRATE LATENCY` disabled when mounted output-only.
- `app.py`: `_mount` only requires an output device, disables Record while output-only, guards `toggle_record` / `calibrate_latency`.
- `tests/test_output_only.py`: unit + Tk UI tests covering config, ladder, host API check, `OutputStream` opening (Shared & Exclusive 6ch), Desk Hex playback, float latency, dropdown auto-selection, and round-trip.

## Tests Run
10 suites via `xvfb-run python -m unittest`: all passed (0 failures, 0 errors).
