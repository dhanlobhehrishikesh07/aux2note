# Handoff: Desk Quad Phase D3 (level sliders live, Quad levels strip)

Date: 18 Dec 2026. Based on: Phase D2b (`HANDOFF_desk_quad_phaseD2b.md`). Next: Phase E (calibration tool), then F.
Plan: `DESK_QUAD_PLAN.md` (sections 7 and 13). Work board: `HANDOFF_desk_quad_plan.md`.

## What was built

| File | Change |
|---|---|
| `spatial_quad_live.py` | `QuadGroupGains` (front FL FR and rear RL RR gain) and `_GainRamp`: each gain glides to a new value in `GROUP_RAMP_SEC` = 30 ms (straight line, step per sample = (target - current) / 1440 at 48 kHz), preallocated buffers. A gain of exactly 1.0 that is not moving leaves its columns untouched. |
| `quad_mixer.py` | `QuadMixer.groups`, `set_levels(common, altec, ctk)` (one tuple compare per block, clamps through `desk_quad.quad_group_gains_db`), `apply_levels(q, frames)`, `levels_active(scene, channels_out, stream_active)`. The three level keys are now left out of the renderer signature (`LIVE_KEYS`, with `quad_rear_ambience_db`). |
| `audio_engine.py` | `_quad_output`: after the monitors are added, before the master FX loop: `quad.set_levels(...)` from the three registry keys, then `quad.apply_levels(q, frames)`. Nothing else in the engine changed. |
| `desk_quad.py` | `LEVEL_SLIDERS` (key + label, shared by both tabs), `levels_readout(params)`. |
| `tab_mixer.py` | `QuadLevelsStrip` under the faders (one compact row: CTK / Altec / Common sliders, Reset per slider, double-click on a slider also resets, readout, status text). `Tab.sync_levels()` and `mirror_levels_to_layout()`; rebuilt on a UI scale change. |
| `tab_layout.py` | Reset button per slider, the readout now reads `Front -4.8 dB | Rear +0.0 dB | Front minus rear -4.8 dB` (same function as the Mixer strip), `sync_levels()`, and every change calls the Mixer strip's `sync_levels()`. |
| `tests/test_quad_levels.py` (new) | 32 tests (26 need no Tk; 6 build the app and need a display). |
| `tests/test_quad_engine.py` | `make_quad_engine` sets `quad_level_altec_db` = 0 (see below). |
| `docs/QA_RESULTS.md`, `CHANGELOG.md`, `README.md`, plan and work board | D3 recorded; new QA row M48. |

## Decisions (please veto what you do not like)

- **Where the levels act.** After the bass fold (so the folded bass follows the Altec slider) and after the input / record monitors are added, before the master FX and the linked limiter. The plan names "after the bass fold, before master FX"; the monitors are added by the engine after the renderer, so they are scaled too. Result: Common is a real volume control for everything heard on the speakers, and the Altec trim also lowers the live input monitor on FL / FR. If you want the monitors left alone, the levels would have to be applied to the renderer output before the monitors are added (a two-line change in `_quad_output`).
- **Linear ramp, 30 ms.** The gain moves in a straight line in linear amplitude (not in dB). A new target in the middle of a move starts a new straight line from the current value, so a drag never jumps. The first value after a renderer (re)build is set at once, no fade-in.
- **Tests changed on purpose.** Because the Altec default is -4.8 dB, the D2a / D2b engine tests (engine equals `render_quad_bed`, the golden `engine_quad_D2a.npz`) would no longer compare with the unscaled offline render. `make_quad_engine` now sets `quad_level_altec_db` = 0. The golden file is unchanged and still passes with `array_equal`. No test was loosened.
- **Optional Speaker test panel: not built.** The plan marked it optional; this session did the required part only. It stays open (QA M41 relates to it); `run_speaker_test.bat` still plays T1 - T10.
- **No new setting.** The three keys already existed (Phase A); `quad_group_gains_db` already existed and is now what the engine uses.

## Results

- **`tests/test_quad_levels.py`:** 32 tests, all pass (about 1.5 s). They cover: `quad_group_gains_db(0, -4.8, 0) = (-4.8, 0)`; Common adds x dB to both pairs and the front minus rear difference stays the same to 1e-12; clamping at both ends of each range (and never above 0 dB); the ramp reaches the target in about 30 ms (limit 150 ms), no step larger than the ramp slope, same curve for any block split, no jump when the target changes mid-ramp, no allocation after warm-up (under 1 KB over 300 blocks); engine FL / FR / RL / RR scaled by the right gain within 1e-6 of the unscaled output (3D tracks, plain tracks, folded bass); rear bit-identical at Common 0 / CTK 0 (`array_equal`); moving a slider mid-play keeps the same renderer (no rebuild) and gives the new level after the ramp; no click step; 2-channel stream and headphone mode ignore the sliders (`array_equal`); the Mixer strip and the Layout tab write the same three keys and follow each other; Reset per slider in both tabs; the strip does not make the Mixer tab scroll at 1366x768.
- **Mutation checks (each makes a test fail as it should):** levels not applied; Common missing from the rear gain.
- **Existing tests:** `test_quad_engine` (95) and `test_desk_quad` (38) unchanged and green; the golden tests (stereo, legacy, D1b modes, D2a quad) pass bit-exact; `test_phase9_mixer_tab` (21, including "strips and master fully visible at 1366x768") green.
- **Full run in this sandbox (tkinter, Xvfb, h5py and soundfile installed this time, so more tests run than in earlier handoffs):** 994 tests, 1 failure: `test_phase9_audio_tab ... test_panel_public_names_still_exist` (the audio panel now also returns `out_channels`; Phase C added that and the test was not updated). The same test fails the same way on the unchanged D2b zip, so it is not from D3. Not fixed here (outside D3).
- **Benchmark:** `tools/profile_callback.py --quad` (100+ tracks): median 31.8 % of the block time under cProfile (D2b: 29 %), limit 50 %. The level stage adds two small in-place multiplies per block, and none when the gains are 1.0. Sandbox timing is noisy; the real PC needs the QA run.

## Known gaps (open)

- **The strip and the Layout controls were run only under Xvfb here, not seen on a real screen or with a sound card.** New QA row M48 (sliders with pink noise on all four speakers, mirror, Reset, "stored only" text); M46 and M47 are still open.
- Defaults (Common 0, Altec -4.8, CTK 0) are still estimates; settle them with T4 / T10 and write them into `DESK_QUAD_MEASUREMENTS.md` (M12).
- The offline export (`render_quad_bed`) does not apply the level sliders (not in the D3 scope).
- Optional Speaker test panel: not built (above).
- Everything from D2b's list still holds (no Doppler / air absorption / room bus / head tracking / XTC / SOFA in the quad bed; "Record with output" hears `0.5 * (FL + FR + RL + RR)` before master FX and gain).

## Start prompt for the next session (attach the latest project zip)

Use the E prompt in `HANDOFF_desk_quad_plan.md`.
