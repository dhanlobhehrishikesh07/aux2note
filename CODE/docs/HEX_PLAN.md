# Desk Hex plan: 6 speakers on PC 5.1 jacks (later 8 channels)

Date: 21 Dec 2026. Base: v065 (Desk Quad, phases A to E) + hex test tool. This file is the plan AND the work board.

## 0. One-line prompts (attach the latest project zip every time)
- Next phase: `Do the next open phase of CODE/docs/HEX_PLAN.md.`
- A chosen phase: `Do phase H3 of CODE/docs/HEX_PLAN.md.`
- Unfinished phase: `Finish the PARTIAL phase of CODE/docs/HEX_PLAN.md.`
- After your PC test: `Record these results for phase H__ of CODE/docs/HEX_PLAN.md and fix failures: <paste>`

## 1. Rules for every phase
1. Read this file and the newest `HANDOFF_desk_hex_*.md` (none before H1). Read the code to be changed before editing.
2. One phase per session, in order. One phase = one row of section 5 (H6a and H6b are two sessions).
3. Stereo, headphone, legacy and quad behaviour stay bit-exact; golden tests stay green.
4. No EQ, crossover, bass fold or other filter in the hex path. Gain, whole-sample delay, pan and the soft limiter only. Master FX stay the user's choice.
5. No allocation or locks in the audio callback.
6. Every number that affects sound is a registry setting (min, max, default, one-line maths note).
7. Every formula gets a test against an analytic answer. Mutation-check the important tests.
8. End with: tests run, `HANDOFF_desk_hex_H__.md`, work board updated, CHANGELOG line, new PROJECT zip. Say what was not tested.
9. Save the session limit: unzip, then open only the files named in the phase (search with grep, read line ranges). Do not print whole large files. Run the phase's tests while working, the full suite once at the end.
10. If the session is running low: stop adding, keep the tests green, write the handoff, mark the board PARTIAL with the next step, make the zip.

## 2. Target
| Column | Logical | Angle (+ = right) | Windows 5.1 name | Jack (usual) | Amp |
|---|---|---|---|---|---|
| 0 | FL | -30 | Front L | green | 1 |
| 1 | FR | +30 | Front R | green | 1 |
| 2 | SL | -90 | Center | pink / orange | 2 |
| 3 | SR | +90 | LFE | pink / orange | 2 |
| 4 | RL | -150 | Rear L | blue / black | 3 |
| 5 | RR | +150 | Rear R | blue / black | 3 |

Radius 1.0 m (setting), ears and tweeters level. All six full range (`small = False`).
User reported (21 Dec): PC 3 jacks work as 5.1. Not yet reported: results of `run_hex_test.bat`, whether any mic / line input remains (looper recording needs one; on a 3-jack PC use a USB input).

## 3. Design decision
Do NOT copy the quad files into hex files. Add one `speaker_sets.py` descriptor (ids, angles, column count, level groups, preset prefix) and make the quad code read it. Quad = 4, hex = 6, later 8.
6-channel fallback is 6 -> 2 with a log line (never 4: the column meaning differs on a 5.1 device).

## 4. Wiring map (where 4 is assumed today)
| Component | File | Change | Phase |
|---|---|---|---|
| Speaker ids, geometry | `desk_quad.py`, new `speaker_sets.py` | descriptor, hex positions | H1 |
| Presets | `spatial_layout.py` | `desk_hex` preset | H1 |
| Settings | `spatial_params.py` | group `Desk Hex` | H1 |
| Stream ladder | `stream_config.py` | accept 6 | H2 |
| Saved setting | `settings_store.py`, `audio_settings_panel.py` | 2 / 4 / 6 | H2 |
| Column routing | `output_router.py` | N columns, channel map | H2 |
| Speaker tests | `speaker_test.py`, `tools/speaker_test_cli.py` | N speakers | H3 |
| Offline render | `spatial_export.py` (`render_quad_bed`) | add `render_hex_bed` path, shared code | H4 |
| Live renderer | `spatial_quad_live.py` | N instead of `N_SPEAKERS = 4` | H5 |
| Mixer, limiter | `quad_mixer.py` | N buffers, mode decision for `desk_hex` | H6a |
| Engine | `audio_engine.py` (`quad_sync`, `_mix_tracks_quad`, `_quad_output`, `_last_out`) | N columns | H6b, H7a |
| Profiling | `tools/profile_callback.py` | `--hex` | H7b |
| Screens | `tab_layout.py`, `tab_mixer.py` | preset, level sliders | H8a, H8b |
| Params help text, debug log | `spatial_params_dialog.py`, `debug_log.py` | check quad-only text | H7b |
| Calibration | `tools/speaker_probe.py` | N speakers | H9 |
Also search for literal 4, `range(4)`, `(4,` and `"FL", "FR", "RL", "RR"` before closing H7b.

## 5. Phases
Sizes are estimates for one Claude free session; limits vary, so rule 10 covers overruns. Copy one prompt, attach the latest zip.
H1 to H5 do not depend on H0. Music plays on six speakers from H6b.

### H0: Hardware check (you, no Claude)
Run `run_hex_test.bat identify`, `noise`, `pairs`, `circle`. Run the unit tests and save the result as the baseline.
Done when: All six identify correctly; Center and LFE sound like the others (no bass-only, no boost). If LFE is filtered, fix Windows / driver settings before testing H2 on the PC.

### H1: Speaker set, preset, settings
`speaker_sets.py` (ids, angles, column count, level groups, preset prefix); preset `desk_hex`; settings `dh_radius_m` (1.0), `dh_level_common_db`, `_front_db`, `_side_db`, `_rear_db` (0), `dh_rear_ambience_db` (-24 = off), `dh_column_map` (a 6-digit text choice such as `012345`). Files: `desk_quad.py`, `spatial_layout.py`, `spatial_params.py`, `hex_layout.py`.
Done when: `tests/test_desk_hex.py`: angles, equal distance, save/load round trip, `hex_layout.pan_gains` equals `VBAPPanner` at spread 0; quad unchanged.
Prompt:
```
Do phase H1 of CODE/docs/HEX_PLAN.md. Follow section 1. Open only the files the phase names. Finish with tests, handoff, work board and a new zip.
```

### H2: 6-channel stream and routing
`out_channels` accepts 6; ladder 6 -> 2; drop-down entry; router permutes N columns from `dh_column_map`; unused columns cleared. Files: `stream_config.py`, `settings_store.py`, `audio_settings_panel.py`, `output_router.py`.
Done when: Fake stream: ladder, one log line on fallback, identity and swapped maps, old settings files load.
Prompt:
```
Do phase H2 of CODE/docs/HEX_PLAN.md. Follow section 1. Open only the files the phase names. Finish with tests, handoff, work board and a new zip.
```

### H3: Speaker tests
T1 to T10 for 6 speakers (beeps 1 to 6, ring order for circle, three left/right pairs plus side pairs). `tools/hex_test.py` becomes a thin wrapper. Files: `speaker_test.py`, `tools/speaker_test_cli.py`, `tools/hex_test.py`.
Done when: Only target columns non-zero; polarity and level cases; quad tests unchanged. PC check: T1, T4, T6.
Prompt:
```
Do phase H3 of CODE/docs/HEX_PLAN.md. Follow section 1. Open only the files the phase names. Finish with tests, handoff, work board and a new zip.
```

### H4: Offline reference
`render_hex_bed` (panner gains, per-speaker delay and trim, no filter), sharing code with `render_quad_bed`. Independent `tests/reference_hex.py`. Files: `spatial_export.py` (only around `render_quad_bed`).
Done when: Agree within 1e-5; a source at a speaker angle gives only that speaker; 360 sweep keeps constant power.
Prompt:
```
Do phase H4 of CODE/docs/HEX_PLAN.md. Follow section 1. Open only the files the phase names. Finish with tests, handoff, work board and a new zip.
```

### H5: Live renderer
`LiveSpeakerRenderer` takes N speakers (also the literal `4` shapes, not only `N_SPEAKERS`); fold off and whole-sample delays for hex. Files: `spatial_quad_live.py`.
Done when: Live equals offline within 1e-5 at blocks 64, 256, 1024 and an odd size; no allocation; 100 sources under 25 % of block time; quad golden bit-exact.
Prompt:
```
Do phase H5 of CODE/docs/HEX_PLAN.md. Follow section 1. Open only the files the phase names. Finish with tests, handoff, work board and a new zip.
```

### H6a: Mixer
N buffers and limiter for N columns; mode decision for `desk_hex` (or custom with the six ids), needing 6 real channels; hex levels for front/side/rear and ambience to sides and rears. Files: `quad_mixer.py`.
Done when: `tests/test_hex_mixer.py`: decision table, level groups, limiter keeps ratios; quad tests unchanged.
Prompt:
```
Do phase H6a of CODE/docs/HEX_PLAN.md. Follow section 1. Open only the files the phase names. Finish with tests, handoff, work board and a new zip.
```

### H6b: Engine
Wire the hex mode into `quad_sync`, `_mix_tracks_quad`, `_quad_output`, `_last_out`, `_quad_fx_sync`. 3D tracks use the renderer; plain tracks and monitors go to FL/FR. The linked limiter must be on the hex output in this phase. Master FX chains become N. Files: `audio_engine.py` (those parts only).
Done when: Engine equals `render_hex_bed` within 1e-5; output never above full scale; other modes bit-exact; unmoved tracks reuse gains.
Prompt:
```
Do phase H6b of CODE/docs/HEX_PLAN.md. Follow section 1. Open only the files the phase names. Finish with tests, handoff, work board and a new zip.
```

### H7a: Output stage
Check FX per channel, ambience, click-free mode switch; left meter = FL, SL, RL and right = FR, SR, RR. Files: `audio_engine.py` (`_quad_output`, `quad_sync`), `quad_mixer.py`.
Done when: Channel ratios kept when limiting; FX independent; meters correct; no click on switch.
Prompt:
```
Do phase H7a of CODE/docs/HEX_PLAN.md. Follow section 1. Open only the files the phase names. Finish with tests, handoff, work board and a new zip.
```

### H7b: Speed and leftover 4s
`--hex` in `tools/profile_callback.py`; search every file for literal 4, `range(4)`, `(4,` and quad id tuples, and list each as changed or quad-only.
Done when: Whole callback under 50 % of block time at 100 tracks, block 256; full test suite.
Prompt:
```
Do phase H7b of CODE/docs/HEX_PLAN.md. Follow section 1. Open only the files the phase names. Finish with tests, handoff, work board and a new zip.
```

### H8a: Layout tab
`desk_hex` preset, radius, column map, six speakers in the drawing. Files: `tab_layout.py` (preset and drawing parts).
Done when: Preset and map save/load; drawing has six speakers. PC check: look at the tab.
Prompt:
```
Do phase H8a of CODE/docs/HEX_PLAN.md. Follow section 1. Open only the files the phase names. Finish with tests, handoff, work board and a new zip.
```

### H8b: Level sliders
Common/Front/Side/Rear sliders with Reset in Mixer and Layout tabs, "stored only" when inactive. Files: `tab_mixer.py` (`QuadLevelsStrip`), `tab_layout.py` (level part).
Done when: Sliders write the right settings; Reset works. PC check: each slider moves only its pair.
Prompt:
```
Do phase H8b of CODE/docs/HEX_PLAN.md. Follow section 1. Open only the files the phase names. Finish with tests, handoff, work board and a new zip.
```

## Later phases (not re-sized yet)
### H9: Phone calibration
Probe plays 6, writes `delay_ms` and trims into the layout JSON; replaces `hex_balance.json`.
Tests: injected delays recovered within 0.1 ms; level within 0.3 dB. PC check: verify run.

### H10: Release
README, CHANGELOG, QA rows, version, full test run, 40-minute soak on your PC with no crackle or dropout.

### H11: 8 channels (only after you have 2 more speakers, a 4th stereo amp and a 4th output)
Strict 5.1.2 = L R C LFE Ls Rs + 2 top. With all full-range speakers, hex + 2 front heights (6.0.2) is the other option: decide by listening. Windows 7.1 column order is FL FR C LFE BL BR SL SR, so write a new column map and test it with T1. 3D panning with heights, tests as H1 to H9.

## 6. Work board
| Phase | Needs your PC | Status |
|---|---|---|
| Step 1: hex test tool | to hear it | DONE in sandbox, result not reported |
| H0 | yes | open |
| H1 | no | DONE (sandbox) |
| H2 | later | DONE (sandbox) |
| H3 | yes | open |
| H4 | no | open |
| H5 | no | open |
| H6a | no | open |
| H6b | later | open |
| H7a | later | open |
| H7b | no | open |
| H8a | yes | open |
| H8b | yes | open |
| H9 | yes | open |
| H10 | yes | open |
| H11 | hardware to buy | future |

## 7. Test baseline note
21 Dec sandbox run lacked `tkinter`, `soundfile`, `h5py`: 989 ran, 3 failures, 26 errors, 179 skipped. Not a clean baseline; install those before judging a phase. The Phase E handoff reported 1048 tests with 1 known failure (`test_panel_public_names_still_exist`).
