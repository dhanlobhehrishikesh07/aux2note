# Handoff: Desk Hex Phases H1 to H4

Date: 21 Dec 2026. Base: `PROJECT_v067_hex_plan.zip`. Next: Phases H5 to H8 (`HEX_PLAN.md`).

## Summary of Changes

### Phase H1 — Speaker set, preset, settings
* Added `CODE/speaker_sets.py`: shared `SpeakerSet` descriptor (`QUAD_SET` for 4 ch, `HEX_SET` for 6 ch), lookup helpers, column-map parse/format, Desk Hex level-group math (`hex_group_gains_db`, `hex_level_gains`, `hex_levels_readout`), and `build_desk_hex_layout` / `make_desk_hex_preset`.
* Updated `CODE/desk_quad.py` to read `SPEAKER_IDS` from `speaker_sets.QUAD_SET`.
* Updated `CODE/spatial_params.py`: added `kind="str"` with permutation validation for `*_column_map` keys, plus the `Desk Hex` registry group (`dh_radius_m`, `dh_level_common_db`, `dh_level_front_db`, `dh_level_side_db`, `dh_level_rear_db`, `dh_rear_ambience_db`, `dh_column_map`).
* Updated `CODE/spatial_layout.py`: added `desk_hex` ("Desk Hex (6.0)") preset and serialized/deserialized all Desk Hex keys in layout JSON files.
* Added `CODE/tests/test_desk_hex.py` (7 tests, including `hex_layout.pan_gains` vs `VBAPPanner(spread=0)` verified to `< 1e-12`).

### Phase H2 — 6-channel stream and routing
* Updated `CODE/stream_config.py`: `SUPPORTED_OUT_CHANNELS = (2, 4, 6)` with `6 -> 2` fallback ladder (never 4) and 5.1 channel-check hint.
* Updated `CODE/settings_store.py` and `CODE/audio_settings_panel.py`: added `6 (hex / 5.1)` dropdown entry while keeping old settings files loading as stereo.
* Generalized `CODE/output_router.py` to permute `N` columns via `dh_column_map` (and Casio orientation for 4 ch), optional `clear_unused=True`, zero allocations in steady state.
* Updated `CODE/audio_engine.py`: 6-channel open/fallback log lines (single WARN on fallback) and 6-channel `dh_column_map` routing in `_callback`.
* Added `CODE/tests/test_hex_stream.py` (12 tests).

### Phase H3 — Speaker tests
* Generalized `CODE/speaker_test.py` (`build_loop`, `circle_gains`, `MultiChannelTestSignal`) to accept any `SpeakerSet` (defaulting to `QUAD_SET` so all quad callers stay bit-exact). Supports T1–T10 for 6 speakers (1–6 beeps in T1, clockwise ring order in T7).
* Updated `CODE/tools/speaker_test_cli.py`: added `--hex` / `--channels 6` and `--column-map`.
* Converted `CODE/tools/hex_test.py` into a thin wrapper over `speaker_test` + `speaker_sets`.
* Updated `AudioEngine.set_speaker_test` to automatically pick `HEX_SET` on 6-channel streams.
* Added `CODE/tests/test_hex_speaker_test.py` (8 tests).

### Phase H4 — Offline reference
* Refactored `CODE/spatial_export.py` with shared `_render_speaker_bed` + `StaticWholeSampleDelay`, keeping `render_quad_bed` bit-exact and adding `render_hex_bed` (6 ch, panner gains smoothed per block, whole-sample delay, trim, no filter / no bass fold).
* Added independent `CODE/tests/reference_hex.py` (imports only `numpy`) and `CODE/tests/test_hex_reference.py` (5 tests: agrees within `1e-5` across blocks 64, 256, 333; on-speaker isolation; 360-degree constant power; zero filtering).

## Tests Run
* `python -m unittest` on 12 suites (`test_desk_hex`, `test_hex_stream`, `test_hex_speaker_test`, `test_hex_reference`, `test_hex_layout`, `test_desk_quad`, `test_quad_stream`, `test_speaker_test`, `test_quad_reference`, `test_spatial_phase0`, `test_spatial_phase1`, `test_golden`): **239 / 239 passed**.

## Not Tested Here
* Real Windows 5.1 PC hardware playback (`H0` hardware check and `H3` real-PC listening check on T1, T4, T6).
* Live 6-channel engine playback and UI screens (scheduled for Phases H5–H8).
