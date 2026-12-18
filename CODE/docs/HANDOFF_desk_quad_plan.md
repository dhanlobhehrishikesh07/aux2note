# Handoff: Desk Quad plan (Altec VS4121 front + Casio CTK-2500 rear)

Date: 18 Dec 2026 (Rev 2). Based on: v057 (laptop XTC). Status: **Phases A, B and C built (see `HANDOFF_desk_quad_phaseA.md`, `_phaseB.md`, `_phaseC.md`); Phase D split into D1, D2, D3 (one session each, plan section 7); Phases E and F open.**
Rev 2 adds: Casio orientation as an open question and a changeable setting (plan section 12), and three level sliders CTK / Altec / Common (plan section 13).
Full plan: `DESK_QUAD_PLAN.md`. Your numbers: `DESK_QUAD_MEASUREMENTS.md` and `../presets/desk_quad_measurements.template.json`.

## Work board

| ID | Task | Needs your PC? | Status |
|---|---|---|---|
| D0 | Place the speakers using the calculated distances in plan section 11 (measuring is optional); **answer the open question: Casio keys toward you or back panel toward you** (it can be changed later, section 12) | yes | open |
| D0b | Windows: re-task blue to Rear speakers, Quadraphonic, test each speaker in `mmsys.cpl`, disable enhancements | yes | open |
| D0c | Casio: AC adapter, cancel auto power off | yes | open |
| A | Geometry + four presets + registry group incl. `casio_orientation` and the three level settings, `casio_column_map`, `quad_group_gains_db`, Layout tab orientation drop-down and sliders (`desk_quad.py`, `spatial_layout.py`, `spatial_params.py`, `tab_layout.py`, `tests/test_desk_quad.py`) | no | **DONE** 18 Dec 2026 (UI not yet seen on a real screen: QA M43) |
| B | Speaker test generator (`speaker_test.py`, `set_speaker_test`, registry group `Speaker Test`, `tools/speaker_test_cli.py`) | no | **DONE** 18 Dec 2026 (not yet heard on a real sound card: QA M44) |
| C | 4-channel stream (`out_channels` setting, ladder, callback columns 0 - 3, output router that applies `casio_orientation`) (`output_router.py`, `stream_config.py`, `settings_store.py`, `audio_settings_panel.py`, `audio_engine.py`, `tests/test_quad_stream.py`) | no (real driver check later) | **DONE** 18 Dec 2026 (Output channels drop-down not yet seen on a real screen: QA M45; 4 channels not yet opened on the real driver: QA M40) |
| D1 | Renderer core: `spatial_quad_live.py` `LiveSpeakerRenderer` (panner gains, per-speaker delay and trim, bass fold into FL/FR), offline reference `render_quad_bed` + `tests/reference_quad.py`, parity within 1e-5 before the limiter, renderer benchmark under 25 % of block time (`tests/test_quad_live_core.py`) | no | open |
| D2 | Engine integration: quad branch in `audio_engine.py` (`_mix_tracks_direct`, master FX per channel, linked limiter, non-3D tracks to front, rear ambience setting), whole-callback benchmark under 50 % at 100 tracks, legacy bit-exact (`tests/test_quad_engine.py`) | no (real driver later) | open (needs D1) |
| D3 | Level sliders live: smoothed CTK / Altec / Common gains, Mixer tab Quad levels strip mirrored in the Layout tab, optional Speaker test panel (`tests/test_quad_levels.py`) | no (UI seen on your PC: QA M42) | open (needs D2) |
| E | Calibration tool (`tools/speaker_probe.py`, phone recording) | yes (to record) | open |
| F | Docs, CHANGELOG v058, QA M34 - M42, version bump, full test run | no | open |

Order: D0 / D0b / D0c in parallel with A, then B, C, D1, D2, D3, E, F. Phase D was split because one session cannot hold the renderer, the engine edit, the limiter, the level gains and the Tk strip together, and because `render_surround_bed` has no quad mode, so the parity target had to be built first (D1).

## Start prompts (attach the latest project zip, paste one)

- **A:** `Start Desk Quad Phase A from CODE/docs/DESK_QUAD_PLAN.md: desk_quad.py geometry, four presets in spatial_layout.py, registry group in spatial_params.py, Layout tab fields, tests/test_desk_quad.py. My measurements are in DESK_QUAD_MEASUREMENTS.md. Add the Casio orientation setting (casio_orientation, casio_column_map) and the three level settings (quad_level_common_db, quad_level_altec_db, quad_level_ctk_db, quad_group_gains_db) from plan sections 12 and 13. Keep golden tests bit-exact.`
- **B:** `Start Desk Quad Phase B: speaker_test.py and MultiChannelTestSignal with set_speaker_test (T1 identify, T2 solo, T3 pairs, T4 level pink noise, T6 polarity, T7 circle). Tests: only the target column is non-zero.`
- **C:** `Start Desk Quad Phase C: out_channels (2 or 4) in stream_config.py, settings_store.py, Audio tab and audio_engine.py; fallback ladder 4 -> 2 with a log line; callback writes columns 0-3 (FL FR RL RR); output router applies casio_orientation (plan section 12). Existing 2-channel tests must stay green.`
- **D1:** `Start Desk Quad Phase D1 from CODE/docs/DESK_QUAD_PLAN.md section 7 (Phase D1) and HANDOFF_desk_quad_phaseC.md. Build spatial_quad_live.py LiveSpeakerRenderer: per block G (4 x K) @ sources from SpatialPannerEngine.compute_gain_matrix with smoothed gains, per-speaker fractional delay and trim, bass fold of the small rear speakers into FL and FR at -3 dB each (BassManagementProcessor sums into an LFE channel and there is none in a quad, so add a fold-into-front mode without changing 7.1.4). Also add render_quad_bed in spatial_export.py as the offline reference (do NOT edit render_surround_bed) and an independent tests/reference_quad.py. Output is logical columns FL FR RL RR, no swapping. Do not touch audio_engine.py, master FX, the limiter, group gains or any Tk code. Live must match render_quad_bed within 1e-5 before the limiter at blocks 64, 256, 1024; renderer alone under 25 percent of block time at block 256 with 100 sources; no allocation after __init__; mutation checks; golden bit-exact. End with HANDOFF_desk_quad_phaseD1.md and a PROJECT zip.`
- **D2:** `Start Desk Quad Phase D2 (attach the zip from D1; read HANDOFF_desk_quad_phaseD1.md and plan section 7 Phase D2). Wire LiveSpeakerRenderer into audio_engine.py: quad mode only when output_mode is multi_speakers, out_channels is 4, the stream opened with 4 channels and the layout is a desk quad, otherwise the stereo path is unchanged with one log line. Quad branch in _mix_tracks_direct (check the _lookahead path first and decide), non-3D tracks to FL/FR with optional rear ambience (new setting quad_rear_ambience_db, default off), XTC off, four master FX clones, one linked zero-latency limiter. The router stays after the renderer. Tests with a fake 4-channel stream: music reaches RL/RR, engine equals render_quad_bed within 1e-5 with limiter and FX off, legacy and 2-channel bit-exact, whole callback under 50 percent of block time at block 256 with 100 tracks, no allocation after warm-up, mode switch while playing does not click. End with HANDOFF_desk_quad_phaseD2.md and a PROJECT zip.`
- **D3:** `Start Desk Quad Phase D3 (attach the zip from D2; read HANDOFF_desk_quad_phaseD2.md and plan sections 7 and 13). Make the level sliders live: QuadGroupGains with a 30 ms ramp applied after the bass fold and before master FX and limiter, read once per block from quad_level_common_db / altec_db / ctk_db; Quad levels strip in the Mixer tab mirrored in the Layout tab with a Reset per slider and the readout Front | Rear | Front minus rear; inactive (stored only) on a 2-channel stream. Tests: Common shifts both pairs equally to 1e-12, clamping, ramp within 150 ms, rear bit-identical at Common 0 / CTK 0, both tabs write the same keys. If there is room, add the Speaker test panel in the Debug tab (QA M41). End with HANDOFF_desk_quad_phaseD3.md and a PROJECT zip.`
- **E:** `Start Desk Quad Phase E: tools/speaker_probe.py (click train per speaker, analyse a phone recording, write delay_ms trims into the layout JSON; pink-noise level mode). Test with synthetic recordings with injected delays.`
- **F:** `Finish Desk Quad: CHANGELOG v058, HANDOFF, README section, QA rows M34-M42, version.py bump, full unittest run.`

## Rules for every phase

One phase per session; each ends with a zip `PROJECT_v###`, passing tests and a short `HANDOFF_*.md`. Every number that affects sound is a registry setting with min, max, default and a one-line maths note. Every formula gets a unit test against an analytic answer. No allocation or locks in the audio callback. Old projects still load (`legacy` stays bit-exact, golden error 0.000e+00).

## Known facts and open items

- The live engine writes two channels only; the multi-speaker renderer is offline only (see plan section 1). The sliders and the orientation setting are stored but do nothing audible until Phases C and D (D3 for the sliders).
- Phase A is built: `desk_quad.py`, four presets, `Desk Quad` registry group, Layout tab controls, `tests/test_desk_quad.py` (38 tests).
- Phase B is built: `speaker_test.py` (T1 - T10), `AudioEngine.set_speaker_test`, registry group `Speaker Test`, `tools/speaker_test_cli.py` + `run_speaker_test.bat`, `tests/test_speaker_test.py` (62 tests).
- Phase C is built: `out_channels` (2 or 4), 4 -> 2 ladder with a log line, `output_router.py` is the one place that applies `casio_orientation`, columns 2 and above are cleared on every non-test block. `tests/test_quad_stream.py` (42 tests). There is still no Speaker test panel in the app: tests T1 - T10 are played with `run_speaker_test.bat` (it opens its own stream, so unmount the engine first).
- For Phase D (D1 - D3): the music still goes to FL and FR only; the rear pair is silent outside the speaker tests until `LiveSpeakerRenderer` exists (D1) and is wired in (D2). The router is already in the callback, so the renderer writes logical columns FL FR RL RR and does no swapping.
- Casio spacing, Altec cable length and the Casio frequency range are not measured.
- Channel order assumed: 0 FL, 1 FR, 2 RL, 3 RR (Windows quad). Confirm by ear with T1.
- **OPEN: Casio orientation.** Keys toward you or back panel toward you? Decides whether the Casio's left and right speakers are swapped. Default `back_panel_to_listener` until you answer; changeable any time (plan section 12).
- Level sliders start at Common 0, Altec -4.8, CTK 0 dB (estimates); settle real values with T4 and T10 and note them as M12.
- Nothing here has run on a real sound card.
