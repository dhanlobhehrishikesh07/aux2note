# Desk Quad Plan: Altec VS4121 (front) + Casio CTK-2500 (rear)

Aux2Note / Live Looper Pro. Written 18 Dec 2026, on top of v057. **Status: Phases A (geometry, presets, settings, Layout tab controls) and B (speaker test generator) built; Phase C built; Phases D1a (offline quad reference and bass fold), D1b (live renderer core), D2a and D2b (engine integration), D3 (level sliders, Quad levels strip) and E (phone calibration tool) built; Phase D is split into D1a, D1b, D2a, D2b, D3 (section 7); Phase F not built. On the real PC so far: Windows quad set up, T1 beeps heard from the right speakers.**
**Rev 2 (18 Dec 2026):** (1) the Casio orientation question is now a pinned open item and a setting you can change at any time (section 12); (2) three level sliders, one for the Casio (CTK), one for the Altec, one common to both (section 13). Phases A, C, D, F, tests T4 / T10 and QA rows M41 - M42 were updated to match. The plan was also tidied: at-a-glance box, contents, a one-page checklist (section 14), and details from the separate written-up copy were merged in.
Work board and start prompts: `HANDOFF_desk_quad_plan.md`. Fill-in sheet for your measurements: `DESK_QUAD_MEASUREMENTS.md`.

### At a glance

| | |
|---|---|
| Goal | Four real speakers around one listener at a desk: Altec VS4121 in front, Casio CTK-2500 built-in speakers behind, played live as 4-channel 3D sound |
| Hardware | Altec on the green jack (2.1, stereo into the sub unit), Casio AUDIO IN on the blue jack set as Rear speakers; Windows Quadraphonic, 48000 Hz, WASAPI shared |
| Layout | Casio first (fixed width), Altec fitted around it; recommended start = Rectangle, 66 cm wide, 70 cm ahead and behind (section 11) |
| Level control | Three sliders: CTK only, Altec only, Common for both (section 13) |
| Casio orientation | `back_panel_to_listener` confirmed by T1 on 18 Dec 2026 (still a setting you can change any time, section 12) |
| Code | Phases A to F, A and B need no sound card (section 7); `run_speaker_test.bat` plays the tests already |
| Status | Phases A, B, C, D1a, D1b, D2a, D2b, D3 and E built and tested (38 + 62 + 42 + 32 + 32 + 50 + 45 + 32 + 54 new tests); Phase D split into D1a / D1b / D2a / D2b / D3, all built, F not built; real PC so far: Windows quad, Casio power, T1 beep order (all correct); Layout tab controls and the Output channels drop-down not yet seen on a real screen |
| Next step | You: run the quad playback checks (QA M46 - M48), then record the phone probes (QA M49 delay, M50 level; `HANDOFF_desk_quad_phaseE.md` has the steps), check the Layout tab and the Output channels drop-down on a real screen (M43, M45). Then Phase F (docs and release), one session. |

### Contents

1 Today and the two gaps · 2 Hardware facts · 3 Coordinates and measurements · 4 Placement · 5 Windows settings · 6 Casio-side settings · 7 Code plan (phases A to F) · 8 Speaker tests T1 to T10 · 9 Risks · 10 Open questions · 11 Calculated placement · 12 Casio orientation setting · 13 Three level sliders · 14 One-page checklist · 15 Project zip structure

## 1. What the project does today, and the two gaps

**Live path (`audio_engine.py`):** one input channel, input cleanup, every track (track FX), then either a plain L/R pan or, for 3D tracks, the spatial bank (binaural or laptop mode, then optional crosstalk cancellation), into `mix_l` / `mix_r`, master FX (one chain per channel), soft limiter, and `outdata[:,0]`, `outdata[:,1]`.

**Offline path (`spatial_export.py`):** the same scene can be rendered to many speakers with `SpatialPannerEngine` (VBAP or Ambisonics), per-speaker delay and gain alignment, LR4 bass management and a true-peak limiter, then written to a file.

**Gap 1: the live engine writes two channels only.** `StreamConfig.channels_out` is 2 and the callback fills columns 0 and 1. The F12 test signal (`TestSignal` in `debug_log.py`) also writes only two columns.

**Gap 2: the multi-speaker renderer is never used live.** The `quad` preset exists (FL -45, FR +45, RL -135, RR +135 degrees, radius 2 m) and `output_mode = multi_speakers` exists in the registry, but neither drives a live stream, and the preset assumes a perfect square that a desk cannot make.

**Reusable parts:** `SpeakerSpec` (x, y, z, delay_ms, gain_db, polarity, `small`), `compute_speaker_metrics` and `apply_auto_alignment` (delay = (r_max - r_i)/c, level = (r_i/r_ref)^exp), the Layout tab, layout JSON save/load, Gerzon r_V / r_E diagnostics, LR4 bass management, and `spatial_pipeline.py` (a pipelined multi-track processor; read it before Phase D1b). So the work is: a geometry preset, 4-channel plumbing, a live renderer, test tones, level sliders and a calibration tool.

## 2. Hardware facts

| | Front pair: Altec Lansing VS4121 | Rear pair: Casio CTK-2500 |
|---|---|---|
| Drivers | 2 satellites, each two 28 mm full-range + one 3 in mid-bass; 6.5 in subwoofer | 2 built-in speakers, 10 cm each |
| Power | 6 W per satellite, 19 W sub (31 W total) | 2 W + 2 W |
| Range | satellites about 150 Hz - 20 kHz; sub 20 - 150 Hz | not published; assume about 150 Hz - 10 kHz (assumption, check by ear) |
| Size | satellite 10 x 12 x 23 cm | body 94.6 x 30.7 x 9.2 cm |
| Spacing | movable (limited by cable length: measure) | fixed by the cabinet: measure centre to centre |
| Input | stereo 3.5 mm into the sub unit (green jack) | AUDIO IN 3.5 mm (blue jack set as output) |
| Notes | sub carries L+R bass only | auto power off after about 30 min unless cancelled; check where the grilles are |

Two consequences drive the whole design. First, the Casio pair has a fixed width, so place it first and fit the Altec around it. Second, the Casio speakers are small and weak (2 W against 6 W, about 4.8 dB less power, no real bass), so trim the Casio pair by ear (section 13 sliders) and fold its bass into the front pair so the Altec sub plays it. In short:  trim the Casio pair by ear (about 4.8 dB less power than a satellite, little bass) and fold its bass into the front pair so the Altec sub plays it.

## 3. Coordinates and measurements

Origin = midpoint between your ears at the normal seated position. +Y = ahead (toward the screen), +X = your right, +Z = up. Metres in code, centimetres on the tape. Same frame as the rest of the project. Use a tape measure and a piece of string stretched between the two speakers of a pair to find the centre line.

| ID | Measure | Used for |
|---|---|---|
| M1 | Ear height above floor | all z values |
| M2 | Altec left satellite: forward (Y), sideways (X), grille height | FL position |
| M3 | Altec right satellite: same three numbers | FR position |
| M4 | Casio speaker spacing S_c (grille centre to grille centre) | width of the rear pair |
| M5 | Casio distance behind head d_r (origin to the line joining the grilles) | RL / RR position |
| M6 | Casio grille height above floor | rear z |
| M7 | Casio orientation: keys toward you or back panel toward you (OPEN, see section 12) | left/right channel mapping; changeable setting |
| M8 | Room temperature | c = 331.3 + 0.606 T (343.4 m/s at 20 C, 346.4 m/s at 25 C) |
| M9 | Distance of each speaker to the nearest wall | reflection warning (under 20 cm is bad) |
| M10 | Subwoofer position | note only (bass is non-directional below 150 Hz) |
| M11 | Altec cable length | maximum front spacing and distance |
| M12 | Slider values you settle on (Common, Altec, CTK) | starting levels, section 13 |

Accuracy needed: positions within 1 cm (0.03 ms) and angles within about 2 degrees; easy with a tape. The preset flags "spacing not measured" until M4 is entered, the same way XTC laptop mode flags its unmeasured 28 cm estimate.

## 4. Placement

**Rule 1: the Casio goes first.** Speakers at x = +-S_c/2, y = -d_r. Rear azimuth magnitude:

    azimuth = 180 - atan( (S_c / 2) / d_r )

A true +-135 degree corner needs d_r = S_c/2, which is 25 - 35 cm for a 50 - 70 cm spacing. The layout checker flags anything closer than 0.30 m and it is uncomfortable, so the rear pair will be a **narrow pair behind you**.

| S_c | d_r = 35 cm | 50 cm | 70 cm | 100 cm |
|---|---|---|---|---|
| 50 cm | +-144 | +-153 | +-160 | +-166 |
| 60 cm | +-139 | +-149 | +-157 | +-163 |
| 70 cm | +-135 | +-145 | +-153 | +-161 |

(S_c values are examples; the real spacing is not measured. Estimated 50 - 70 cm from the 94.6 cm body only.)

**Rule 2: fit the Altec to the Casio.** `S_f = 2 * d_f * tan(theta_f)`.

| d_f | +-20 | +-25 | +-30 | +-45 |
|---|---|---|---|---|
| 60 cm | 44 cm | 56 cm | 69 cm | 120 cm |
| 70 cm | 51 cm | 65 cm | 81 cm | 140 cm |
| 80 cm | 58 cm | 75 cm | 92 cm | 160 cm |
| 100 cm | 73 cm | 93 cm | 115 cm | 200 cm |

**Presets to build (Layout tab):**

1. `desk_quad_rect` Desk Quad: Rectangle (recommended start). S_f = S_c and d_f = d_r (for example 70 cm). Equal distances, no delay or level correction, mirror-symmetric. With S_c = 60 cm and d = 70 cm the front pair is at +-23 degrees.
2. `desk_quad_wide` Desk Quad: Wide Front. Altec at +-30 degrees (81 cm apart at 70 cm), automatic delay and level trim.
3. `desk_quad_close` Desk Quad: Close Rear. Casio 35 - 40 cm behind the head for the widest rear image the cabinet allows. Weakest on level (the Casio is closest, so the level trim lowers it) but the widest rear image.
4. `desk_quad_custom` Desk Quad: Custom. Enter M2 - M6 directly.

**Physical tips**

- Altec satellites: tweeter within about 10 cm of ear height, turned in to point at your head, at least 20 cm from side walls, not hidden behind the monitor. Sub on the floor at the front; it carries only front-pair bass.
- Casio: centred exactly on your centre line (string test), level left to right so both grilles are the same distance from you within 1 cm, top panel tilted toward your head with a wedge under the far edge if the grilles fire upward.
- **Left/right trap.** If the keys face you, the Casio's left speaker is on your right. If the back panel faces you (where AUDIO IN is, easiest to wire), left stays left. Setting `casio_orientation` swaps the rear channels; test T1 confirms it. You can change it at any time without rebuilding the layout (section 12).
- Honest limit: a narrow rear pair gives weak images at +-90 degrees. The r_E map for your exact layout shows this before listening; if the sides sound empty, widen the Altec pair or bring the Casio closer.

## 5. Windows settings (in order)

1. Device Manager, Sound, video and game controllers. Realtek High Definition Audio = Realtek Audio Console / HD Audio Manager can re-task jacks. The project README recorded a generic Microsoft HD Audio driver on the test PC; that usually cannot re-task jacks, so if the options below are missing, install the Realtek driver from the PC or motherboard maker's support page. You changed the blue jack once already, so you probably have the option.
2. Re-task jacks: green = Front speakers, blue = **Rear speakers (output)**, pink = Microphone. Speaker configuration = **Quadraphonic**.
3. `mmsys.cpl` > Playback > Speakers > **Configure** > Quadraphonic > Test each speaker (front left = Altec left, front right = Altec right, rear left / right = the two Casio speakers) > tick full-range for all.
4. Speakers > Properties > Advanced: pick a 4-channel format (for example 4 channel, 24 bit, 48000 Hz) if offered; keep 48000 Hz. Tick exclusive control only if you want exclusive mode (shared is planned; see step 7).
5. Enhancements: Disable all enhancements. Spatial sound: Off. Turn off any Dolby / DTS / vendor surround.
6. Make Speakers the default device. Windows volume moderate (about 50 - 60 %); the Casio amplifier is only 2 W.
7. Use **WASAPI shared** for this listening setup (latency is irrelevant; shared was clean in the S001 measurements, exclusive crackled). Shared is also the fallback if a 4-channel exclusive format is refused.
8. Recording: with blue as an output there is no Line In. To record the Casio again, set blue back to Line In and unplug it from the Casio AUDIO IN first (otherwise feedback).

Windows quad channel order: 0 = front left, 1 = front right, 2 = rear left, 3 = rear right. The project uses exactly this order.

## 6. Casio-side settings

- AC adapter (9.5 V), not batteries (battery level changes the volume).
- Cancel auto power off (see the manual for the exact key combination) or the rear pair goes silent after about 30 minutes.
- Volume knob about mid; raise only until the rear pair matches the front at the listening point; software gain at 0 dB or below.
- Use AUDIO IN only; do not plug the headphone jack (it mutes the speakers).
- Hum: same power strip for PC, Altec and Casio adapters; if it stays, a ground-loop isolator on the Casio cable.

## 7. Code plan

Rules for every phase (from the Spatial v3 guide): everything is a registry setting, every function documents its formula, every formula has a unit test, no allocation in the audio callback, v1 projects stay bit-exact (golden error 0.000e+00).

### Phase A: geometry and preset (pure Python, no audio) - BUILT in v058 step 1

- New `desk_quad.py`: `DeskQuadGeometry` dataclass (M1 - M7), `build_desk_quad_layout()` returning four `SpeakerSpec` FL, FR, RL, RR with real x, y, z, `small = True` on the Casio pair, auto delay and gain, `warnings()` (spacing unmeasured, rear closer than 0.30 m, front half-angle above 45 degrees, speaker height mismatch, Altec spacing above cable reach).
- Edit `spatial_layout.py`: add the four presets to `LAYOUT_PRESETS`, a branch in `make_preset_layout`.
- Edit `spatial_params.py`: new group `Desk Quad` (front spacing, front distance, rear spacing, rear distance, ear height, speaker heights, `casio_orientation`, `casio_spacing_measured`, and the three level settings `quad_level_common_db`, `quad_level_altec_db`, `quad_level_ctk_db`; see sections 12 and 13). Update registry tests that list parameters.
- Pure functions in `desk_quad.py`: `casio_column_map(orientation)` returning the output column order (section 12) and `quad_group_gains_db(common, altec, ctk)` returning (front_db, rear_db) (section 13). The layout itself never swaps channels; the swap lives in exactly one place, the output router (Phase C).
- Edit `tab_layout.py`: measurement fields and warnings, a Casio orientation drop-down and the three level sliders (store only in Phase A; they act live in Phase D3).
- Load defaults from `presets/desk_quad_measurements.template.json`.
- Tests: new `tests/test_desk_quad.py`.
- Done when: azimuths match the formula to 0.1 degrees; an equal-distance rectangle gives zero delay and equal trims on all four speakers (the 1/r law still lowers all four by the same amount, for example -2.15 dB at 78 cm); JSON round-trips; `casio_column_map` and `quad_group_gains_db` match their analytic answers; all older tests and goldens still pass.

### Phase B: speaker test generator - BUILT in v058 step 2

- New `speaker_test.py` and `MultiChannelTestSignal` (writes a chosen output column); `AudioEngine.set_speaker_test()`.
- Signals: band-limited pink noise 200 Hz - 8 kHz at -20 dBFS; beep-count identification (FL 1, FR 2, RR 3, RL 4).
- Done when: only the target column is non-zero; levels within 0.1 dB of target.
- Built as: all ten tests (T1 - T10) in `speaker_test.py`, `AudioEngine.set_speaker_test`, registry group `Speaker Test`, and `tools/speaker_test_cli.py` (plays a test on a 4-channel device before Phase C exists). Level is RMS dBFS (clicks peak 12 dB higher); pink noise has a crest factor of about 13 dB, so above about -13.5 dBFS RMS the peak cap (0.99) lowers the noise level; the effective level is reported.

### Phase C: 4-channel stream - BUILT in v058 step 3

- `stream_config.py` / `settings_store.py` (`out_channels` 2 or 4, sanitize + migration) / `audio_settings_panel.py` / `tab_audio.py` / `audio_engine.py`.
- Ladder tries 4 channels, falls back to 2 and logs why. Callback writes columns 0 - 3.
- Output router: the single place where `casio_orientation` is applied (columns 2 and 3 swapped when the keys face you). It reads the setting once per block as a plain integer (no lock, no allocation), so changing it while audio plays takes effect on the next block. Speaker tests, music and the probe tool all pass through it.
- Done when: 2-channel behaviour unchanged (all existing tests pass); a fake 4-channel stream test gets four columns; F12 and speaker tests reach the right column.
- Built as: `out_channels` in `settings_store.py` + Audio panel drop-down; `build_ladder` tries every 4-channel step before any 2-channel step (a 4-channel shared stream is preferred over a 2-channel exclusive one, because losing the rear pair is worse than a little latency); `check_out_channels` skips 4-channel steps on a device that has fewer; `output_router.py` (`OutputRouter.route`, called from `AudioEngine._callback` after every output path, so the capture tap also sees the routed output); columns 2 and above cleared on every non-test block; F12 and calibration on the front pair only. 42 tests in `tests/test_quad_stream.py`. The audio settings panel is Tk and was not run in the sandbox (no tkinter): QA M45.

### Phase D: live quad renderer (split into D1a, D1b, D2a, D2b, D3 on 18 Dec 2026)

Phase D as first written asked for eight things in one session (renderer, delay and gain, bass fold, master FX per channel, linked limiter, smoothed level gains, a Mixer tab strip, a benchmark) and a parity target that does not exist yet. It is now four sessions, each with its own zip, tests and handoff (`HANDOFF_desk_quad_phaseD1a.md`, `_phaseD1b.md`, `_phaseD2.md`, `_phaseD3.md`). D1 was first planned as one session and then split again (18 Dec 2026) because it still held a new bass-fold mode, a new offline renderer, a second independent reference, the live renderer with its delay lines, and a parity, no-allocation, benchmark and mutation test set, and the parity debugging alone can use a session. Order: D1a, D1b, D2a, D2b, D3. Start prompts are in `HANDOFF_desk_quad_plan.md`.

**Budget rule across D1b - D3:** the whole 4-channel callback must stay under 50 % of block time at block 256 with 100 tracks. The renderer alone (D1b) must stay under 25 %, which leaves the other half for the rest of the callback (track FX, master FX, limiter, router).

**Signal path (all three parts together):** track FX -> mono sources -> `G (4 x K) @ sources` with smoothed gains -> per-speaker fractional delay and trim -> bass fold (Casio bass added to FL and FR at -3 dB each) -> group gains (section 13) -> master FX per channel -> linked limiter -> logical columns FL FR RL RR -> output router (swaps the Casio columns). The renderer never swaps channels.

#### D1a: offline quad reference and bass fold (pure DSP, no live renderer, no engine edits, no tkinter) - BUILT 18 Dec 2026

Result: `process_fold_block` in `spatial_calibration.py`, `render_quad_bed` (+ `StaticFractionalDelay`, `lagrange3_static_taps`) in `spatial_export.py`, `tests/reference_quad.py`, `tests/test_quad_reference.py` (32 tests, parity 2.6e-7). Open point for D1b / D2: the Casio crossover frequency (plan 150 - 180 Hz, registry default 80 Hz). See `HANDOFF_desk_quad_phaseD1a.md`.

Goal: build and prove the parity target first, so D1b has something trusted to match.

- Bass fold: a fold-into-front mode for the bass split (new function or a `fold_targets` argument next to `BassManagementProcessor` in `spatial_calibration.py`). High-pass the `small` speakers (the Casio pair) at `xover_hz` (150 - 180 Hz) and add the removed low band to FL and FR at -3 dB each. The existing processor sums the low band into an LFE channel and a quad layout has none, so this is new; the 7.1.4 behaviour is left untouched.
- Offline reference: new `render_quad_bed(tracks, sample_rate, scene, speakers, limiter=False, ...)` in `spatial_export.py`, built from the same helpers as `render_surround_bed` but for a 4-speaker desk layout: panner gains, per-speaker fractional delay (`SpeakerSpec.delay_ms`, Lagrange-3), per-speaker trim (`gain_db`, polarity), the bass fold. Output is logical columns FL FR RL RR, no swapping. `render_surround_bed` itself is **not edited** (legacy exports stay bit-exact).
- Independent slow reference: `tests/reference_quad.py`, plain NumPy, written from the maths in `SPATIAL_MATH.md`, no shared code with `render_quad_bed`, so a bug copied into both sides cannot pass.
- Not in D1a: `spatial_quad_live.py`, block processing, smoothing across blocks, the benchmark, master FX, limiter, group gains, `audio_engine.py`, any Tk code.
- Tests (`tests/test_quad_reference.py`): `render_quad_bed` equals `reference_quad` within 1e-5 for several scenes (static, moving, non-3D track, a track with spread) and lengths; a source at the FL azimuth lands mostly in FL (energy ratio threshold stated in the test); delays equal `delay_ms` to 0.05 sample on an impulse; bass fold: a 60 Hz tone on a Casio-only source comes out on FL and FR at -3 dB each and not on RL and RR, a 1 kHz tone is untouched; 7.1.4 bass management output unchanged; `render_surround_bed` unchanged (existing export tests and spatial goldens bit-exact); mutation check (remove the delay, the fold, the trim: each must fail a test).
- Done when: the above pass and the failing set in this sandbox (no tkinter, h5py, soundfile) is identical to Phase C, compared test by test. End with `HANDOFF_desk_quad_phaseD1a.md` and a PROJECT zip.

#### D1b: live renderer core (pure DSP, no engine edits, no tkinter; needs D1a) - BUILT 18 Dec 2026

Result: `spatial_quad_live.py` (`LiveSpeakerRenderer`), `tests/test_quad_live_core.py` (32 tests, parity 9e-8 at blocks 64 / 256 / 1000 / 1024, renderer core about 2 % and 5 % with the batched panner at block 256 with 100 sources), new registry setting `quad_xover_hz` (default 160 Hz, 80 - 200 Hz) decides the open crossover question; `render_quad_bed` now defaults to it. See `HANDOFF_desk_quad_phaseD1b.md`. Open point for D2a: each wide-spread track costs a Python panner call (about 0.25 ms); D2a reuses gains of tracks that did not move.

- New `spatial_quad_live.py` `LiveSpeakerRenderer(speakers, sample_rate, params, max_block, max_sources)`. `process(sources, positions, out)` takes `sources` (K x N, float32) and the per-source positions, fills a preallocated `out` (N x 4) in logical order FL FR RL RR.
- Gains: `SpatialPannerEngine.compute_gain_matrix` once per block, smoothed across blocks with the existing `GainVectorSmoother` logic so there is no zipper noise. Spread comes from `vbap_spread_deg` and each track's spread, as in `render_surround_bed`.
- Per-speaker fractional delay (Lagrange-3, reuse `spatial_native` when the C library is present, NumPy fallback) and per-speaker trim; delay lines allocated in `__init__`. Bass fold uses the D1a function with block state kept between blocks.
- Not in D1b: master FX, limiter, group gains, `audio_engine.py` changes, any Tk code.
- Tests (`tests/test_quad_live_core.py`): live equals `render_quad_bed` (D1a) within 1e-5 **before the limiter** for the same scene, at blocks 64, 256 and 1024 and with a block size that does not divide the length; no allocation after `__init__` (tracemalloc over 1000 blocks); the benchmark (renderer alone under 25 % of block time at block 256, 100 sources; the test skips with a message on a machine too slow to be meaningful); mutation check (remove the delay, the fold, the smoothing: each must fail a test); `tests/test_golden.py` and the spatial goldens unchanged.
- Done when: all of the above pass and the failing set is identical to D1a's, compared test by test. End with `HANDOFF_desk_quad_phaseD1b.md` and a PROJECT zip.

#### D2: engine integration, split into D2a and D2b on 18 Dec 2026 (the risky part: `audio_engine.py`)

D2 was planned as one session. `audio_engine.py` is 1373 lines, the callback and `_mix_tracks_direct` (about 170 lines) have to be read first, every non-quad mode must stay bit-exact, and D2 also held master FX per channel, the linked limiter, the rear ambience setting, the gain-reuse fix for the panner cost found in D1b, a 100-track callback benchmark, a no-allocation test and a click test. That does not fit one session (D1b, a much smaller job, already used most of one). So: **D2a** puts the renderer into the callback (music reaches all four speakers), **D2b** makes it safe and finished (master FX per channel, linked limiter, ambience, benchmark, allocation, clicks). Each has its own zip, tests and handoff (`HANDOFF_desk_quad_phaseD2a.md`, `_phaseD2b.md`).

#### D2a: the quad branch in the callback (needs D1b; edits `audio_engine.py`, no new UI)

- First read: `_callback_body`, `_mix_tracks_direct`, the `_lookahead` pre-render path, the master FX and `soft_limit` section (lines near 798), and `OutputRouter` placement. Check whether the look-ahead path can feed the quad renderer; if not, quad mode mixes directly (decide and log it).
- Quad mode is on only when `output_mode` is `multi_speakers`, `out_channels` is 4, the stream really opened with 4 channels and the layout is a desk quad. Otherwise the existing stereo path runs unchanged and logs one line saying why (for example the stream fell back to 2 channels).
- Renderer lifecycle: `LiveSpeakerRenderer` is built at mount and when the layout, the crossover or the output mode changes (never in the callback), with `prepare([block])`; `reset_source` when a track starts or its slot is reused.
- `_mix_tracks_direct` gets a quad branch that collects per-track mono sources and positions for the renderer instead of summing into `mix_l` / `mix_r`. Non-3D tracks go to FL and FR as a plain pan (no rear ambience yet). XTC is bypassed in this mode.
- **Gain reuse (the D1b open point):** a track whose position and spread did not change since the last block reuses its gains; only moved or wide-spread tracks call the panner (`LiveSpeakerRenderer.compute_gains` / `process_with_gains`).
- Output stage in D2a (kept simple on purpose; replaced in D2b by master FX per channel and the linked limiter): `master_gain` and the existing per-channel `soft_limit` on the four columns. Master FX per channel and the linked limiter are D2b. The router runs afterwards as before; the capture tap still sees the routed output.
- Tests (`tests/test_quad_engine.py`, fake 4-channel stream): music reaches RL and RR; a source at the FL azimuth lands mostly in FL through the whole callback; a stereo stream and legacy and headphone modes are bit-exact against the Phase C output (golden error 0.000e+00); the engine output equals `render_quad_bed` within 1e-5 with master FX flat and the signal below the soft limiter; a track that did not move reuses its gains (the panner is not called); mode fallback logs one line; mutation checks on the branch condition and on the renderer's fold.
- Not in D2a: master FX per channel, the linked limiter, `quad_rear_ambience_db`, the 100-track benchmark, the no-allocation test, the mode-switch click test, any Tk code.
- Done when: the above pass, golden unchanged, the failing set identical to D1b's (29 names). End with `HANDOFF_desk_quad_phaseD2a.md` and a PROJECT zip.
- **Result (18 Dec 2026, built):** `quad_mixer.py` (`quad_reason`, `QuadMixer`: slots, gain reuse, renderer glue) and `AudioEngine.quad_sync` / `_mix_tracks_quad` / `_quad_output`; a separate method instead of a branch inside `_mix_tracks_direct`, so the stereo mixer is untouched. `tests/test_quad_engine.py` (50 tests): other modes equal the D1b engine exactly (`tests/golden/engine_modes_D1b.npz`), engine equals `render_quad_bed` (measured 8e-8 vbap, 2e-7 legacy), gain reuse, one log line, mutation checks. Decisions: look-ahead is off in quad mode (it carries a stereo mix); the renderer is built on the UI thread (`quad_sync` at mount and from `housekeeping`); non-3D tracks use two fixed-gain slots so they keep the speaker delay and trim. Master FX are NOT applied in quad mode until D2b. See `HANDOFF_desk_quad_phaseD2a.md`.

#### D2b: master FX per channel, linked limiter, ambience, benchmark (needs D2a; edits `audio_engine.py`)

- Master FX: four clones of the master chain (one per channel), created at mount and on chain change, not in the callback. Linked limiter: one gain computed from the loudest of the four channels and applied to all four, so the image does not shift; zero added latency (a soft, peak-linked design like the existing `soft_limit`, not the offline look-ahead limiter). It replaces D2a's per-channel `soft_limit` in quad mode.
- Non-3D tracks: optional rear ambience upmix at `quad_rear_ambience_db` (new registry setting in `spatial_params.py`, default off, range -24 to 0 dB).
- `tools/profile_callback.py` gets a quad option.
- Tests (`tests/test_quad_engine.py`, extended): engine output equals `render_quad_bed` within 1e-5 with the limiter and master FX disabled; linked limiter keeps the ratio between the four channels; master FX clones are independent and rebuilt on chain change; rear ambience off is bit-identical to D2a, on adds the stated level to RL and RR; 100 tracks stay under 50 % of block time at block 256 through the real callback; no allocation in the callback after warm-up; switching modes while playing does not click or crash; mutation checks on the limiter link and the ambience gain; stereo, legacy and headphone modes still bit-exact.
- Done when: the above pass, golden unchanged, the failing set identical to D2a's. End with `HANDOFF_desk_quad_phaseD2b.md` and a PROJECT zip.
- **Result (18 Dec 2026, built):** four master FX chains built on the UI thread (`_quad_fx_sync`), `LinkedLimiter` in `quad_mixer.py`, `quad_rear_ambience_db` (-24 dB = off, read per block, not in the renderer signature), declick on every mode switch, `tools/profile_callback.py --quad`. `tests/test_quad_engine.py` now has 95 tests (45 new). Whole callback, 100 tracks, block 256, sandbox: median 23 % of block time (33 % with compressor + reverb + EQ on the master rack). Quad output with ambience off equals the D2a engine exactly (`tests/golden/engine_quad_D2a.npz`). See `HANDOFF_desk_quad_phaseD2b.md`.

#### D3: level sliders, Quad levels strip, speaker test panel

- Group gains (section 13): `QuadGroupGains` in `spatial_quad_live.py` (or `desk_quad.py`) holds the smoothed front and rear gains, about 30 ms ramp, no allocation. The engine reads `quad_level_common_db`, `quad_level_altec_db`, `quad_level_ctk_db` once per block and applies FL and FR times the front gain and RL and RR times the rear gain after the bass fold and before the master FX and limiter (the folded bass therefore follows the Altec slider). With Common 0 and CTK 0 the rear gain is exactly 1.0 and the rear path is bit-identical to the unscaled signal.
- Mixer tab (`tab_mixer.py`): a Quad levels strip with the three sliders, a Reset button per slider and the readout `Front -4.8 dB | Rear 0.0 dB | Front minus rear -4.8 dB`; the same settings drive the Layout tab sliders, which are mirrored, like the master fader and the top-bar slider (M24). The strip is active only in quad mode; with a 2-channel stream the sliders stay "stored only" and say so.
- Optional, if the session has room (decide at the start): the small Speaker test panel in the Debug tab (test list, level, Stop, Swap Casio L/R) from Phase C's open items, QA M41.
- Tests (`tests/test_quad_levels.py`, no tkinter needed for the gain logic): `quad_group_gains_db(0, -4.8, 0) = (-4.8, 0)`; adding x to Common adds x dB to both pairs and leaves the front minus rear difference unchanged to 1e-12; clamping at the range ends; the ramp reaches the target within 150 ms with no step larger than the ramp slope; engine FL / FR / RL / RR scaled by the right gain within 1e-6 of the unscaled output; bit-identical rear at defaults; the Mixer tab and Layout tab sliders write the same registry keys (tests that need tkinter use the existing skip pattern, as in `test_phase9_mixer_tab.py`).
- The strip is Tk and is not run in the sandbox: QA M42 (sliders with pink noise on all four) and M45 are checked on your PC.
- Done when: the logic tests pass, the UI code follows the existing tab pattern and is listed in the handoff as "not seen on a real screen", golden unchanged.
- **Result (18 Dec 2026, built):** `QuadGroupGains` (`spatial_quad_live.py`, 30 ms glide per gain), `QuadMixer.set_levels` / `apply_levels` and `levels_active` (`quad_mixer.py`), levels applied in `_quad_output` after the monitors and before the master FX; the three keys are excluded from the renderer signature. Quad levels strip in `tab_mixer.py`, Reset per slider and the same readout in `tab_layout.py`, mirrored both ways. `tests/test_quad_levels.py`: 32 tests (maths, ramp, engine scaling, bit-identical rear, no rebuild, 2-channel / headphone ignore, mutation checks, both tabs write the same keys under Xvfb). The optional Speaker test panel was not built. See `HANDOFF_desk_quad_phaseD3.md`.

**Overall Phase D done when** (the original list, now spread over D1a - D3): live output equals the offline quad render within 1e-5 for the same scene (D1a, D1b, D2); a source at the FL azimuth lands mostly in FL (D1a, D1b, D2); 100 tracks under 50 % of block time at block 256 (D1b renderer under 25 %, D2 whole callback under 50 %); legacy projects bit-exact (every part); moving Common changes both pairs by the same number of dB and leaves the front-to-rear difference unchanged (D3); with Common 0 and CTK 0 the rear pair is bit-identical to the unscaled signal (D3).

### Phase E: calibration tool - BUILT 18 Dec 2026

- New `tools/speaker_probe.py`: plays a click train one speaker at a time, 1.000 s apart; you record it with a phone at the listening spot; it finds each click, compares the gaps with 1.000 s to get per-speaker extra delay (phone clock cancels because only differences matter) and writes `delay_ms` trims to the layout JSON. Second mode: pink noise per speaker for level matching.
- Done when: injected delays of 0.5, 1 and 3 ms are recovered within 0.1 ms on synthetic recordings.
- **Result (18 Dec 2026, built; plan change 4):** `tools/speaker_probe.py`, `run_speaker_probe.bat`, registry group `Speaker Probe` (8 settings), `tests/test_speaker_probe.py` (54 tests). Two changes to the text above, both for the same reason (the phone clock): the clicks are not played one speaker after another in blocks but round-robin (FL FR RL RR FL FR ...), because with speaker blocks a phone clock that runs 100 ppm fast looks exactly like a delay between speakers, while with round-robin a least-squares fit separates the two; and each click is a 20 ms sweep 600 Hz - 8 kHz found by a matched filter (same timing precision as a pulse, much better against room noise and a quiet Casio). A start marker (the sweep twice, 0.4 s apart, all four speakers) tells the analysis which sweep is which. Injected 0.5 / 1 / 3 ms are recovered to better than 0.02 ms (asked: 0.1 ms), also with a phone at 44.1 kHz, +-300 ppm clock drift, 0 dB SNR and reflections 3 dB louder than the direct sound. The written `delay_ms` are `max(tau) - tau_k`: they replace the geometry delays (the probe plays with no delay, so they contain the distance differences and the Casio's own latency). `play --apply-layout` verifies them with a second recording. Level mode suggests the Altec and CTK sliders (weaker pair stays at 0 dB). Not tried with a real phone: QA M49, M50.

### Phase F: docs and release

- CHANGELOG v058, HANDOFF file, QA rows M34 - M42, README section, `version.py` bump (it still says 2.0), full `python -m unittest discover -s tests -t .` run.

**Order:** A, B, C, D1a, D1b, D2a, D2b, D3, E, F. A and B need no sound card.

## 8. Speaker test suite

Band-limited pink noise (the Casio cannot reproduce bass); each speaker identified by beeps, no speech needed.

| Test | What you hear | Pass if |
|---|---|---|
| T1 Identify | one speaker at a time: FL 1 beep, FR 2, RR 3, RL 4 | each comes from the right physical speaker; if the Casio pair is swapped set `casio_orientation` and repeat |
| T2 Solo hold | hold one speaker | no buzz or distortion at normal level, no sound from the others |
| T3 Pair tests | FL+FR, RL+RR, FL+RL, FR+RR | clear centred image on the centre line for each pair |
| T4 Level match | pink noise per speaker, phone SPL app at the head position; use the Altec and CTK sliders to get there | all four within +-1 dB (set the Casio knob first, then the CTK / Altec sliders, then `gain_db` trims) |
| T5 Delay check | click from all four at once | one point at the head; then confirm with the probe tool |
| T6 Polarity | mono noise to a pair in phase, then one speaker inverted | in phase = focused; inverted = hollow and wide; also front-to-rear |
| T7 Circle | moving source around the head, one lap in 12 s | smooth motion; note where it jumps (expect sides weakest) |
| T8 Bass fold | 60 Hz tone to RL | heard from the Altec sub (front), not the Casio |
| T9 Clip check | 1 kHz sine at the highest comfortable level per speaker | no flattening or buzzing; if the Casio distorts lower its knob and the front trims, not the reverse |
| T10 Slider balance | pink noise on all four at once; move the Altec slider until front and rear sound equally loud, then drag Common up and down | Common moves both pairs together and the balance holds; SPL app difference front vs rear stays within +-0.5 dB over the whole Common range |

Calibration rule: match everything to the weakest speaker (the Casio). Never boost it in software above 0 dB. The sliders enforce this: none of them goes above 0 dB, so you always lower the stronger Altec instead of raising the Casio.

## 9. Risks and open items

- Casio spacing, Altec cable length and real driver response are not measured; defaults are placeholders marked MEASURE.
- The driver may refuse a 4-channel exclusive format; shared mode is the fallback. Not testable without the real PC.
- Channel order and jack mapping must be confirmed by ear (T1) before trusting any layout.
- Casio AUDIO IN internals are unknown; it may add a small delay. The probe tool measures it.
- Narrow rear pair means weak side images; the r_E map and T7 show how weak.
- Windows enhancements and the generic Microsoft driver can break the plan (steps 1 and 5).
- Real-time budget: four channels plus per-speaker delays must stay under 50 % of block time; D1b benchmarks the renderer alone (under 25 %) and D2b the whole callback (under 50 %).
- Casio orientation is still unanswered (section 12); until T1 is done by ear the default `back_panel_to_listener` is only a guess.
- The Altec starting offset of -4.8 dB (section 13) is an estimate from the power ratio, not a measurement; T4 and T10 replace it.
- None of the new audio code has been run on a real sound card.

## 10. Open questions for the owner

With these answered, Phase A can ship with your real numbers instead of placeholders.

1. Measurements M1 - M7 (and M11 if possible): write them into `DESK_QUAD_MEASUREMENTS.md`.
2. **OPEN: Casio orientation.** Do you want the Casio with its keys toward you or its back panel toward you? It decides whether the Casio's left and right speakers need swapping. Either answer works: it is a setting (`casio_orientation`) you can change at any time, and T1 confirms it by ear. Back panel toward you is easiest to wire (AUDIO IN is on the back) and needs no swap; keys toward you needs the swap.

## 11. Calculated placement (manufacturer data + standard desk geometry, no tape measure needed)

Computed with the project's own `apply_auto_alignment` (speed of sound 343.4 m/s at 20 C, 1/r level law, reference distance 1 m). Origin = point between your ears; sideways + = right, forward + = toward the screen; height is relative to your ears.

**Assumptions (typical values, change them only if your desk is very different):** desk height 75 cm; seated ear height 115 cm above the floor; head 70 cm from the line joining the Altec satellites; Altec satellites raised 15 cm on a riser or stand (driver centre about 105 cm above the floor); Casio speaker grilles about 90 cm above the floor (on a stand or a second table behind you), top panel tilted toward your head; **Casio speaker spacing 66 cm**, estimated from the published 94.6 cm body width because Casio does not publish it. A 5 cm error in that estimate moves the rear azimuth by only about 1.7 degrees, so it does not need measuring.

### Recommended: Rectangle (preset `desk_quad_rect`)

| Speaker | Sideways | Forward | Height vs ears | Distance | Azimuth | Delay | Level trim |
|---|---|---|---|---|---|---|---|
| FL (Altec left) | -33 cm | +70 cm | -10 cm | 78.0 cm | -25.2 deg | 0.096 ms | -2.15 dB |
| FR (Altec right) | +33 cm | +70 cm | -10 cm | 78.0 cm | +25.2 deg | 0.096 ms | -2.15 dB |
| RL (Casio left) | -33 cm | -70 cm | -25 cm | 81.3 cm | -154.8 deg | 0 | -1.79 dB |
| RR (Casio right) | +33 cm | -70 cm | -25 cm | 81.3 cm | +154.8 deg | 0 | -1.79 dB |

Place the Altec satellites 66 cm apart (centre to centre), 70 cm ahead of your head. Place the Casio so its two speaker grilles are 70 cm behind your head, centred on your centre line, grilles about 90 cm high, top panel tilted about 30 degrees toward your head (a wedge about 15 cm high under the far edge). Altec sub on the floor under the desk, 5 cm or more from any wall, not in a corner; its bass is non-directional.

### Alternative 1: Wide Front (preset `desk_quad_wide`)

Altec satellites 80.8 cm apart, 70 cm ahead (front pair at +-30 deg, 81.4 cm away, delay 0, trim -1.78 dB). Casio exactly as in the recommended layout (rear delay 0.004 ms, trim -1.79 dB).

### Alternative 2: Close Rear (preset `desk_quad_close`)

Altec as in the recommended layout. Casio grilles 40 cm behind your head (57.6 cm away, azimuth +-140.5 deg, delay 0.596 ms, trim -4.80 dB). Widest rear image the cabinet allows; the rear trim is large because the Casio is close and weak.

### Sensitivity (rear azimuth if the Casio spacing differs from 66 cm)

| Casio spacing | 56 cm | 61 cm | 66 cm | 71 cm | 76 cm |
|---|---|---|---|---|---|
| Rear azimuth at 70 cm behind | +-158.2 | +-156.5 | +-154.8 | +-153.1 | +-151.5 |
| Rear azimuth at 40 cm behind | +-145.0 | +-142.7 | +-140.5 | +-138.4 | +-136.5 |

### Why these numbers

- A rectangle (front spacing = rear spacing, front distance = rear distance) makes all four distances almost equal, so delay and level corrections stay under 0.1 ms and 0.4 dB.
- The Casio is the fixed part, so everything else is set from it. A true +-135 deg corner would need the Casio only 33 cm from your head, which is too close.
- The front pair at +-25 deg is a normal stereo angle; +-30 deg is the widest comfortable angle for one listener.
- Raising the satellites and tilting the Casio keeps the elevation error under about 8 deg (front) and 18 deg (rear), which is small for the ear.
- Measuring is now optional: it only refines the result (especially the real Casio spacing and your real ear height).


## 12. Casio orientation: a setting you can change any time (added in Rev 2)

**Open question (unanswered):** keys toward you, or back panel toward you? It decides whether the Casio's left and right speakers need swapping. Until you answer, the default is `back_panel_to_listener` and T1 is the check.

**Why it matters.** The Casio sits behind you. Its left and right speakers are named from the point of view of someone playing it, facing the keys.

| Orientation | Casio's own left speaker is on | Swap needed? | Setting value |
|---|---|---|---|
| Back panel toward you (AUDIO IN side faces you) | your left | no | `back_panel_to_listener` (default) |
| Keys toward you | your right | yes, swap output columns 2 and 3 | `keys_to_listener` |

**Mapping.** Windows quad order is 0 FL, 1 FR, 2 RL, 3 RR, where RL means "the speaker on your left behind you". With `keys_to_listener` the router sends RL to the Casio's right input and RR to its left input:

    casio_column_map("back_panel_to_listener") = [0, 1, 2, 3]
    casio_column_map("keys_to_listener")       = [0, 1, 3, 2]

**How it behaves in the project**

- Registry setting `casio_orientation`, group `Desk Quad`, enum, default `back_panel_to_listener`, saved in the project and in the measurements JSON.
- Changeable at any time: a drop-down in the Layout tab (Desk Quad group) and a "Swap Casio L/R" shortcut next to the level sliders. No restart and no layout rebuild; it takes effect on the next audio block.
- It is applied in exactly one place, the output router (Phase C). The layout geometry always describes physical left and right as seen from your seat, so swapping twice by accident cannot happen.
- Speaker tests (T1 and the rest) go through the router, so once the setting is right, "beep 3 = right rear" is literally true.
- Stereo and headphone modes ignore it (legacy projects stay bit-exact).
- Tests: `casio_column_map` for both values; router swaps columns 2 and 3 only; changing it mid-stream changes the next block; round-trips through the project file. QA row M41.

**Decide it in 30 seconds with T1:** play the beeps; if beep 3 (right rear) comes from the speaker on your left, flip the setting.

## 13. Three level sliders: CTK, Altec, Common (added in Rev 2)

The Casio (2 W per side, little bass) and the Altec (6 W per satellite) are very different in strength, so level has three controls:

| Slider | Registry key | Range | Default | What it does |
|---|---|---|---|---|
| CTK | `quad_level_ctk_db` | -40 to 0 dB | 0.0 | trim of the rear pair (RL, RR) only |
| Altec | `quad_level_altec_db` | -40 to 0 dB | -4.8 | trim of the front pair (FL, FR) and the bass the Altec sub plays, only |
| Common | `quad_level_common_db` | -60 to 0 dB | 0.0 | moves both pairs together |

**Maths (dB, then linear):**

    front_db = common + altec        rear_db = common + ctk
    gain = 10 ^ (db / 20)

Common changes both pairs by the same number of dB, so the balance between Altec and Casio never changes when you use it; the CTK and Altec sliders set the balance. That is the "automatic" link: the Common slider adjusts both accordingly, and the two separate sliders stay where you put them.

**Why the defaults.** The Casio is the weakest part, so it stays at 0 dB and the Altec is lowered. -4.8 dB is 10 log10(6 W / 2 W), the power ratio, as a starting estimate only. Real sensitivities differ, so set the final values with T4 (SPL app) and T10 (by ear) and write them into `DESK_QUAD_MEASUREMENTS.md` (M12). No slider goes above 0 dB on purpose (headroom and the "never boost the Casio" rule).

**Where it sits in the signal path (Phase D2a / D2b / D3):** source gains from the panner, per-speaker delay and alignment trims, bass fold (the Casio's removed bass is added to FL and FR), then the group gains, then the linked limiter. The folded bass therefore follows the Altec slider, which is what you want from the sub. The group gains are separate from the layout's own distance trims (`gain_db`), so calibration and taste never fight.

**Behaviour**

- Live and smooth: each group gain is ramped over about 30 ms, so dragging never clicks; no allocation or locks in the callback.
- At defaults the rear gain is exactly 1.0, so the rear path is bit-identical to the unscaled signal.
- Only active in `multi_speakers` output mode; stereo and headphone modes ignore the sliders (legacy bit-exact).
- UI: a "Quad levels" strip in the Mixer tab (always visible while playing) mirrored in the Layout tab; both are bound to the same settings, like the master fader and the top-bar slider (M24). It shows the effective values, for example `Front -4.8 dB | Rear 0.0 dB | Front minus rear -4.8 dB`, and has a Reset button per slider.
- Saved with the project and in the measurements JSON (`levels_db`).
- Tests: `quad_group_gains_db(0, -4.8, 0) = (-4.8, 0)`; adding x to Common adds x to both outputs and leaves the difference unchanged to 1e-12; clamping at the range ends; the ramp reaches the target within 150 ms with no step larger than the ramp slope; live FL / FR / RL / RR scaled by the right gain within 1e-6 of the offline render; legacy goldens bit-exact. QA row M42, speaker test T10.

## 14. One-page checklist (everything in order)

**You (no code needed)**

| # | Do | Where |
|---|---|---|
| 1 | Answer: Casio keys toward you or back panel toward you (can be changed later) | sections 10, 12 |
| 2 | Place the speakers with the calculated numbers (Rectangle: 66 cm wide, 70 cm ahead / behind, Casio about 90 cm high and tilted) | section 11 |
| 3 | Windows: green = Front, blue = Rear speakers, Quadraphonic, test each speaker, enhancements off, WASAPI shared | section 5 |
| 4 | Casio: AC adapter, cancel auto power off, knob about mid, headphone jack empty | section 6 |
| 5 | Optional: measure M1 - M7 and M11 to refine; later write the final slider values as M12 | `DESK_QUAD_MEASUREMENTS.md` |

**Build (one phase per session, each ends with a zip, passing tests and a short handoff)**

| Phase | Delivers | New in Rev 2 |
|---|---|---|
| A | geometry, 4 presets, registry group, Layout tab fields | `casio_orientation`, 3 level settings, `casio_column_map`, `quad_group_gains_db`, orientation drop-down and sliders (store only) |
| B | speaker test generator (T1 - T7, T9) | tests go through the router so T1 is literal |
| C | 4-channel stream, fallback to 2 | output router applies `casio_orientation` live |
| D1a | offline quad reference: bass fold into FL/FR, `render_quad_bed`, independent `tests/reference_quad.py`, reference tests (**built**) | none (DSP only) |
| D1b | live renderer core: `LiveSpeakerRenderer` (panner gains, per-speaker delay and trim, bass fold), parity with D1a within 1e-5, no-allocation test, renderer benchmark (**built**) | none (DSP only) |
| D2a | engine integration part 1: quad branch in the callback, renderer lifecycle, gain reuse, non-3D tracks to FL/FR, per-channel soft limit (**built**) | none |
| D2b | engine integration part 2: master FX per channel, linked limiter, rear ambience setting, whole-callback benchmark, no-allocation and click tests | none |
| D3 | smoothed CTK / Altec / Common gains, Mixer tab Quad levels strip mirrored in Layout tab, optional Speaker test panel | the three sliders go live |
| E | phone-based delay probe and level mode | none |
| F | CHANGELOG v058, HANDOFF, README, version bump, QA M34 - M42, full test run | rows M41 - M42 |

**Real-PC checks:** T1 (identify, decides orientation) then T4 and T10 (levels and sliders), T5 with the probe, T7 circle, T8 bass fold, T9 clip; QA rows M34 - M42 in `QA_RESULTS.md`.

## 15. Project zip structure (added 18 Dec 2026)

Every session starts from the latest project zip and ends with a new one, so the layout has to stay the same.

**File name:** `PROJECT_v<snapshot>_desk_quad_phase<X>[_note].zip`, for example `PROJECT_v060_desk_quad_phaseC_D1split.zip`. The snapshot number is the project number in the file name; the CHANGELOG release heading for this work is v058. Next zips: `..._phaseD1a.zip`, `..._phaseD1b.zip`, `..._phaseD2a.zip`, `..._phaseD2b.zip`, `..._phaseD3.zip`, `..._phaseE.zip`, `..._phaseF.zip`.

**Layout (one root folder, `aux2note/`):**

```
aux2note/
  README.md                     project overview
  CODE/                         the app; this is what runs on your PC
    *.py                        app and engine modules (audio_engine.py, spatial_*.py, tab_*.py, desk_quad.py ...)
    CHANGELOG.md                newest entry on top (v058 Desk Quad)
    README.md                   how to run; section 11 is Desk Quad
    version.py
    *.bat                       run_speaker_test.bat, run_experiments.bat ...
    presets/                    desk_quad_measurements.template.json
    native/                     spatial_accel.c, build_native.py, libspatial_accel.so
    tools/                      speaker_test_cli.py, profile_callback.py, golden*.py ...
    tests/                      test_*.py, reference_*.py, golden/*.npz
    docs/                       DESK_QUAD_PLAN.md, HANDOFF_desk_quad_plan.md (work board),
                                HANDOFF_desk_quad_phase<X>.md (one per finished phase),
                                DESK_QUAD_MEASUREMENTS.md, QA_RESULTS.md, MANUAL_TEST_GUIDE.md
  DELIVERABLES/                 per-task evidence (screenshots, usage notes); INDEX.md lists them
  RESEARCH/                     study S001 (low latency without crackle): protocol, notes, evidence
  figures/                      report figures and app screenshots
  src/                          make_figures.py
  docs/                         LINKEDIN_POST.md, BLOG_DRAFT.md, PHOTO_CHECKLIST.md
```

**Where each phase puts its files:**

| Phase | New code | New tests | New handoff (all in `CODE/docs/`) |
|---|---|---|---|
| D1a | bass fold in `spatial_calibration.py`; `render_quad_bed` in `spatial_export.py` | `tests/reference_quad.py`, `tests/test_quad_reference.py` | `HANDOFF_desk_quad_phaseD1a.md` |
| D1b | `spatial_quad_live.py` | `tests/test_quad_live_core.py` | `HANDOFF_desk_quad_phaseD1b.md` |
| D2a | quad branch in `audio_engine.py` (renderer lifecycle, gain reuse), `quad_mixer.py` | `tests/test_quad_engine.py`, `tests/engine_mode_cases.py`, `tests/golden/engine_modes_D1b.npz` | `HANDOFF_desk_quad_phaseD2a.md` |
| D2b | master FX per channel, linked limiter in `audio_engine.py`; `quad_rear_ambience_db` in `spatial_params.py`; quad option in `tools/profile_callback.py` | `tests/test_quad_engine.py` (extended) | `HANDOFF_desk_quad_phaseD2b.md` |
| D3 | `QuadGroupGains`; Quad levels strip in `tab_mixer.py` and `tab_layout.py`; optional Speaker test panel | `tests/test_quad_levels.py` | `HANDOFF_desk_quad_phaseD3.md` |
| E | `tools/speaker_probe.py` | its tests | `HANDOFF_desk_quad_phaseE.md` |
| F | `version.py`, README, CHANGELOG | full run | `HANDOFF_desk_quad_phaseF.md` |

**End of every session, in this order:** (1) new tests pass and the failing set matches the previous phase test by test; (2) golden tests bit-exact; (3) `CHANGELOG.md` entry on top; (4) the status line and table row in `DESK_QUAD_PLAN.md` and `HANDOFF_desk_quad_plan.md`; (5) the handoff file with a start prompt for the next phase; (6) `DELIVERABLES/INDEX.md` row if there is evidence; (7) the new PROJECT zip, with the same layout as above and no stray folders.
