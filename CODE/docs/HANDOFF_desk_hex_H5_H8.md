# Handoff: Desk Hex Phases H5 to H8

Date: 21 Dec 2026. Base: `PROJECT_v068_hex_H1_H4.zip`. Next: Phase H9 (phone calibration) & Phase H10 (release) (`HEX_PLAN.md`).

## Summary of Changes

### Phase H5 — Live renderer
* Generalized `CODE/spatial_quad_live.py` (`LiveSpeakerRenderer`) from hardcoded 4 speakers to supported speaker sets (`4` quad, `6` hex; rejects unsupported counts like 3 with `ValueError`).
* For `HEX_SET` (`FL, FR, SL, SR, RL, RR`): `whole_sample_delay=True` (exact integer sample shift, zero filtering) and `fold=False` (no LR4 crossover/bass fold even if `bass_mgmt_enabled` is true).
* Quad path (`QUAD_SET`) retains exact Lagrange-3 fractional delays and LR4 bass fold (quad golden tests remain bit-exact).
* Replaced `np.sum` / `np.any` wrapper calls in the hot path with direct C ufunc calls (`np.add.reduce` / `np.logical_or.reduce`) to reduce Python wrapper overhead.
* Generalized `QuadGroupGains` to accept arbitrary `group_cols` (2 pairs for Quad with `.front`/`.rear` preserved; 3 pairs for Hex).
* Added `CODE/tests/test_hex_live.py` (4 tests): live vs offline `render_hex_bed` within `1e-5` at blocks 64, 256, 1024, and 333; zero heap growth in `process_with_gains`; 100-source block-256 live core benchmark well under 25% of block time.

### Phase H6 — Engine and mixer
* Generalized `CODE/quad_mixer.py` (`active_speaker_set`, `quad_reason`, `quad_decision`, `levels_active`, `hex_levels_active`, `quad_levels_active`, `LinkedLimiter(n_channels)`, `QuadMixer`) to support both `QUAD_SET` (4 ch) and `HEX_SET` (6 ch).
* Mode activates for Desk Hex when `output_mode == "multi_speakers"`, real stream has `>= 6` output channels, and preset is `desk_hex` (or `custom` with exact IDs `FL, FR, SL, SR, RL, RR`).
* 3D tracks render through the 6-speaker live renderer with panner gain reuse for unmoved tracks; plain tracks and monitors route to FL / FR (and side/rear ambience to SL/RL and SR/RR via `dh_rear_ambience_db`).
* All live keys (`dh_level_*`, `dh_rear_ambience_db`, `dh_column_map`) are read per block without rebuilding the renderer.

### Phase H7 — Output stage and performance
* Generalized `CODE/audio_engine.py`: `_last_out` widened to 8 floats; `_quad_fx_sync(n_channels)` maintains 6 independent `EffectsChain` instances for hex (4 for quad); `_quad_output` applies group level gains, N independent master FX chains, master gain, ONE N-channel `LinkedLimiter` preserving channel ratios, left/right peak meters, and unused-column clearing; `_declick` smooths mode switches across all active columns (`4` or `6`).
* Added `--hex` profiling mode (`setup_hex`) to `CODE/tools/profile_callback.py`.
* Completed literal-`4` audit across all multi-channel engine/mixer/renderer/router/UI files (remaining `range(4)` / `("FL", "FR", "RL", "RR")` hits are exclusively Lagrange-3 4-tap math, quad descriptor/legacy constants, and `setup_quad`).
* Added `CODE/tests/test_hex_engine.py` (8 tests): engine vs `render_hex_bed` within `1e-5`, gain reuse, plain tracks + monitor + side/rear ambience, linked limiter ratio preservation across 6 channels, 6 independent master FX chains, hex level sliders moving only their pair, click-free mode switch, and `--hex` profiler smoke check.

### Phase H8 — Screens
* Updated `CODE/tab_layout.py`: `Desk Hex (6.0)` preset in preset selector (draws all 6 speakers in the 2D/3D layout viewport), `dh_radius_m` (rebuilds 6 speakers on change), `dh_column_map`, and `dh_rear_ambience_db` in the inspector, plus a `HEX LEVELS (DESK HEX)` section with Front / Side / Rear / Common sliders, per-slider Reset, Reset hex levels, effective dB readout, and `"active: all six speakers"` / `"stored only"` status.
* Updated `CODE/tab_mixer.py`: added `HexLevelsStrip` (Front / Side / Rear / Common sliders, per-slider Reset, Reset all, readout, `"stored only"` status) mirrored two-way with `tab_layout`, switching automatically when Desk Hex or a 6-channel stream is active while keeping `QuadLevelsStrip` intact for quad/stereo.
* Added `CODE/tests/test_hex_ui.py` (2 Tk UI tests verified under `xvfb-run`).

## Tests Run
* All 8 Desk Hex test suites (`test_desk_hex`, `test_hex_stream`, `test_hex_speaker_test`, `test_hex_reference`, `test_hex_live`, `test_hex_engine`, `test_hex_ui`, `test_hex_layout` via `xvfb-run`): **51 / 51 passed** (0 failures, 0 errors).
* Core regression suites (`test_desk_quad`, `test_quad_stream`, `test_speaker_test`, `test_quad_reference`, `test_spatial_phase0`, `test_spatial_phase1`, `test_engine`, `test_stream_ladder`, `test_split_stream`, `test_golden`, `test_quad_levels`): **all non-skipped tests passed** (0 failures, 0 errors; 6 headless skips in `TabLevelsTests`).
* `test_quad_live_core.py`: **31 / 32 passed** (`test_no_allocation_after_init_over_1000_blocks` net growth passed `< 1024 B`; transient `peak - base = 9405 B` vs `8192 B` on Python 3.10/NumPy 1.24 sandbox; re-verify on target Python 3.12 desktop).
* `tools/profile_callback.py --hex --block 256 --minutes 0.1`: ran cleanly on 100 tracks.

## Not Tested Here
* Real Windows 5.1 hardware playback and listening checks (`H0`, `H3`, `H8` PC check: verifying each slider moves only its physical speaker pair and 6 speakers render in the live app window).
* Target desktop PC callback benchmark (`tools/profile_callback.py --hex --block 256 --minutes 1`) and full Python 3.12 + `soundfile` test run.
* `H9` (phone calibration `tools/speaker_probe.py`) and `H10` (release / 40-minute PC soak).
