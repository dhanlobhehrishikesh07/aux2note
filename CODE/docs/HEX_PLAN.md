# Desk Hex plan: 6 speakers on PC 5.1 jacks (later 8 channels)

Date: 21 Dec 2026. Base: v065 (Desk Quad, phases A to E) + hex test tool. This file is the plan AND the work board.

## 0. One-line prompts (attach the latest project zip every time)
- Next phase: `Do the next open phase of CODE/docs/HEX_PLAN.md.`
- A chosen phase: `Do phase H3 of CODE/docs/HEX_PLAN.md.`
- After your PC test: `Record these results for phase H__ of CODE/docs/HEX_PLAN.md and fix failures: <paste>`

## 1. Rules for every phase
1. Read this file and the newest `HANDOFF_desk_hex_*.md`. Read the code to be changed before editing.
2. One phase per session. Phases run in order.
3. Stereo, headphone, legacy and quad behaviour stay bit-exact; golden tests stay green.
4. No EQ, crossover, bass fold or other filter in the hex path. Gain, whole-sample delay, pan and the soft limiter only. Master FX stay the user's choice.
5. No allocation or locks in the audio callback.
6. Every number that affects sound is a registry setting (min, max, default, one-line maths note).
7. Every formula gets a test against an analytic answer. Mutation-check the important tests.
8. End with: tests run, `HANDOFF_desk_hex_H__.md`, work board updated, CHANGELOG line, new PROJECT zip. Say what was not tested.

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
| Mixer, limiter | `quad_mixer.py` | N buffers, mode decision for `desk_hex` | H6 |
| Engine | `audio_engine.py` (`quad_sync`, `_mix_tracks_quad`, `_quad_output`, `_last_out`) | N columns | H6, H7 |
| Profiling | `tools/profile_callback.py` | `--hex` | H7 |
| Screens | `tab_layout.py`, `tab_mixer.py` | preset, level sliders | H8 |
| Calibration | `tools/speaker_probe.py` | N speakers | H9 |
Also search for literal 4, `range(4)`, `(4,` and `"FL", "FR", "RL", "RR"` before closing H7.

## 5. Phases
### H0: Hardware check (you, no code)
Run `run_hex_test.bat identify`, `noise`, `pairs`, `circle`. Run the unit tests on your PC and save the result as the baseline. Record in `QA_RESULTS.md`.
Done when: all six identify correctly; SL and SR (Center, LFE) sound like the others (no bass-only, no boost). If LFE is filtered, fix Windows / driver settings before H2; fallback is a multichannel USB card.

### H1: Speaker set, preset, settings
`speaker_sets.py`; preset `desk_hex` in `spatial_layout.py`; settings `dh_radius_m` (1.0), `dh_level_common_db`, `_front_db`, `_side_db`, `_rear_db` (0), `dh_rear_ambience_db` (-24 = off), `dh_column_map`.
Tests (`tests/test_desk_hex.py`): angles, equal distance, save / load round trip, `hex_layout.pan_gains` equals `VBAPPanner` at spread 0, quad unchanged.

### H2: 6-channel stream and routing
`out_channels` accepts 6; ladder 6 -> 2; drop-down entry; router permutes N columns from `dh_column_map`; unused columns cleared.
Tests (fake stream): ladder, one log line on fallback, identity and swapped maps, old settings files load.

### H3: Speaker tests
T1 to T10 work for 6 (beeps 1 to 6, ring order for circle). `tools/hex_test.py` becomes a thin wrapper over the shared code.
Tests: only target columns non-zero; polarity and level cases. PC check: T1, T4, T6.

### H4: Offline reference
`render_hex_bed` (panner gains, per-speaker delay and trim, no filter). Independent `tests/reference_hex.py` sharing no code.
Tests: agree within 1e-5; a source at each speaker angle gives only that speaker; 360 sweep keeps constant power.

### H5: Live renderer
`LiveSpeakerRenderer` takes N speakers; fold off for hex; whole-sample delays for hex.
Tests: live equals offline within 1e-5 at blocks 64, 256, 1024 and an odd size; no allocation; 100 sources under 25 % of block time; quad golden bit-exact.

### H6: Engine and mixer
Mode on when `multi_speakers`, 6 real channels and preset `desk_hex` (or custom with the six ids). 3D tracks use the renderer; plain tracks and monitors go to FL / FR.
Tests: engine equals `render_hex_bed` within 1e-5; other modes bit-exact; unmoved tracks reuse gains.

### H7: Output stage and performance
Master FX chain per channel (6), one linked limiter, ambience to sides and rears, click-free mode switch.
Tests: channel ratios kept when limiting; FX independent; whole callback under 50 % of block time at 100 tracks, block 256.

### H8: Screens
Layout tab: preset, radius, column map. Mixer and Layout: Common / Front / Side / Rear sliders with Reset, "stored only" text when inactive.
PC check: each slider moves only its pair; layout drawing shows six speakers.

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
| Step 1: hex test tool (`hex_layout.py`, `tools/hex_test.py`) | to hear it | DONE in sandbox, result not reported |
| H0 | yes | open |
| H1 | no | DONE (21 Dec 2026) |
| H2 | later | DONE in sandbox (21 Dec 2026) |
| H3 | yes | DONE in sandbox, PC check pending (21 Dec 2026) |
| H4 | no | DONE (21 Dec 2026) |
| H5 | no | DONE (21 Dec 2026) |
| H6 | later | DONE in sandbox (21 Dec 2026) |
| H7 | later | DONE in sandbox (21 Dec 2026) |
| H8 | yes | DONE in sandbox, PC check pending (21 Dec 2026) |
| H9 | yes | open |
| H10 | yes | open |
| H11 | hardware to buy | future |
Music plays on six speakers from H6; full feature set at H10. H1 does not depend on H0.

## 7. Test baseline note
21 Dec sandbox run lacked `tkinter`, `soundfile`, `h5py`: 989 ran, 3 failures, 26 errors, 179 skipped. Not a clean baseline; install those before judging a phase. The Phase E handoff reported 1048 tests with 1 known failure (`test_panel_public_names_still_exist`).
