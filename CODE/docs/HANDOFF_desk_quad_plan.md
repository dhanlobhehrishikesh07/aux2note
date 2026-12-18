# Handoff: Desk Quad plan (Altec VS4121 front + Casio CTK-2500 rear)

Date: 18 Dec 2026 (Rev 2). Based on: v057 (laptop XTC). Status: **Phases A and B built (see `HANDOFF_desk_quad_phaseA.md`, `HANDOFF_desk_quad_phaseB.md`); Phases C to F open.**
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
| C | 4-channel stream (`out_channels` setting, ladder, callback columns 0 - 3, output router that applies `casio_orientation`) | no (real driver check later) | open |
| D | Live quad renderer (`spatial_quad_live.py`, bass fold, per-speaker delay/gain, master FX per channel, smoothed CTK / Altec / Common level gains, Mixer tab Quad levels strip) | no (benchmark later) | open |
| E | Calibration tool (`tools/speaker_probe.py`, phone recording) | yes (to record) | open |
| F | Docs, CHANGELOG v058, QA M34 - M42, version bump, full test run | no | open |

Order: D0 / D0b / D0c in parallel with A, then B, C, D, E, F.

## Start prompts (attach the latest project zip, paste one)

- **A:** `Start Desk Quad Phase A from CODE/docs/DESK_QUAD_PLAN.md: desk_quad.py geometry, four presets in spatial_layout.py, registry group in spatial_params.py, Layout tab fields, tests/test_desk_quad.py. My measurements are in DESK_QUAD_MEASUREMENTS.md. Add the Casio orientation setting (casio_orientation, casio_column_map) and the three level settings (quad_level_common_db, quad_level_altec_db, quad_level_ctk_db, quad_group_gains_db) from plan sections 12 and 13. Keep golden tests bit-exact.`
- **B:** `Start Desk Quad Phase B: speaker_test.py and MultiChannelTestSignal with set_speaker_test (T1 identify, T2 solo, T3 pairs, T4 level pink noise, T6 polarity, T7 circle). Tests: only the target column is non-zero.`
- **C:** `Start Desk Quad Phase C: out_channels (2 or 4) in stream_config.py, settings_store.py, Audio tab and audio_engine.py; fallback ladder 4 -> 2 with a log line; callback writes columns 0-3 (FL FR RL RR); output router applies casio_orientation (plan section 12). Existing 2-channel tests must stay green.`
- **D:** `Start Desk Quad Phase D: spatial_quad_live.py LiveSpeakerRenderer fed by SpatialPannerEngine.compute_gain_matrix, per-speaker delay and gain, bass fold of the small rear speakers into FL/FR, master FX per channel, linked limiter, smoothed CTK / Altec / Common level gains with a Mixer tab Quad levels strip (plan section 13). Live must match render_surround_bed within 1e-5; benchmark under 50 percent of block time.`
- **E:** `Start Desk Quad Phase E: tools/speaker_probe.py (click train per speaker, analyse a phone recording, write delay_ms trims into the layout JSON; pink-noise level mode). Test with synthetic recordings with injected delays.`
- **F:** `Finish Desk Quad: CHANGELOG v058, HANDOFF, README section, QA rows M34-M42, version.py bump, full unittest run.`

## Rules for every phase

One phase per session; each ends with a zip `PROJECT_v###`, passing tests and a short `HANDOFF_*.md`. Every number that affects sound is a registry setting with min, max, default and a one-line maths note. Every formula gets a unit test against an analytic answer. No allocation or locks in the audio callback. Old projects still load (`legacy` stays bit-exact, golden error 0.000e+00).

## Known facts and open items

- The live engine writes two channels only; the multi-speaker renderer is offline only (see plan section 1). The sliders and the orientation setting are stored but do nothing audible until Phases C and D.
- Phase A is built: `desk_quad.py`, four presets, `Desk Quad` registry group, Layout tab controls, `tests/test_desk_quad.py` (38 tests).
- Phase B is built: `speaker_test.py` (T1 - T10), `AudioEngine.set_speaker_test`, registry group `Speaker Test`, `tools/speaker_test_cli.py` + `run_speaker_test.bat`, `tests/test_speaker_test.py` (62 tests). The speaker test applies the Casio column swap itself for now; in Phase C move that into the shared output router and keep one place.
- For Phase C: the engine callback writes only columns 0 and 1 today. With a 4-channel stream it must also zero columns 2 and above on every non-test block (PortAudio output buffers are not guaranteed to be zero).
- Casio spacing, Altec cable length and the Casio frequency range are not measured.
- Channel order assumed: 0 FL, 1 FR, 2 RL, 3 RR (Windows quad). Confirm by ear with T1.
- **OPEN: Casio orientation.** Keys toward you or back panel toward you? Decides whether the Casio's left and right speakers are swapped. Default `back_panel_to_listener` until you answer; changeable any time (plan section 12).
- Level sliders start at Common 0, Altec -4.8, CTK 0 dB (estimates); settle real values with T4 and T10 and note them as M12.
- Nothing here has run on a real sound card.
