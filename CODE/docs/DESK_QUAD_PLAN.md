# Desk Quad Plan: Altec VS4121 (front) + Casio CTK-2500 (rear)

Aux2Note / Live Looper Pro. Written 18 Dec 2026, on top of v057. **Status: plan only, nothing built yet.**
Work board and start prompts: `HANDOFF_desk_quad_plan.md`. Fill-in sheet for your measurements: `DESK_QUAD_MEASUREMENTS.md`.

## 1. What the project does today, and the two gaps

**Live path (`audio_engine.py`):** one input channel, input cleanup, every track (track FX), then either a plain L/R pan or, for 3D tracks, the spatial bank (binaural or laptop mode, then optional crosstalk cancellation), into `mix_l` / `mix_r`, master FX (one chain per channel), soft limiter, and `outdata[:,0]`, `outdata[:,1]`.

**Offline path (`spatial_export.py`):** the same scene can be rendered to many speakers with `SpatialPannerEngine` (VBAP or Ambisonics), per-speaker delay and gain alignment, LR4 bass management and a true-peak limiter, then written to a file.

**Gap 1: the live engine writes two channels only.** `StreamConfig.channels_out` is 2 and the callback fills columns 0 and 1. `TestSignal` (`debug_log.py`) also writes only two columns.

**Gap 2: the multi-speaker renderer is never used live.** The `quad` preset exists (FL -45, FR +45, RL -135, RR +135 degrees, radius 2 m) and `output_mode = multi_speakers` exists in the registry, but neither drives a live stream, and the preset assumes a perfect square that a desk cannot make.

**Reusable parts:** `SpeakerSpec` (x, y, z, delay_ms, gain_db, polarity, `small`), `compute_speaker_metrics` and `apply_auto_alignment` (delay = (r_max - r_i)/c, level = (r_i/r_ref)^exp), the Layout tab, layout JSON save/load, Gerzon r_V / r_E diagnostics, LR4 bass management, and `spatial_pipeline.py` (read it before Phase D).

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

Consequences: place the Casio first and fit the Altec around it; trim the Casio pair by ear (about 4.8 dB less power than a satellite, little bass) and fold its bass into the front pair so the Altec sub plays it.

## 3. Coordinates and measurements

Origin = midpoint between your ears at the normal seated position. +Y = ahead (toward the screen), +X = your right, +Z = up. Metres in code, centimetres on the tape. Same frame as the rest of the project.

| ID | Measure | Used for |
|---|---|---|
| M1 | Ear height above floor | all z values |
| M2 | Altec left satellite: forward (Y), sideways (X), grille height | FL position |
| M3 | Altec right satellite: same three numbers | FR position |
| M4 | Casio speaker spacing S_c (grille centre to grille centre) | width of the rear pair |
| M5 | Casio distance behind head d_r (origin to the line joining the grilles) | RL / RR position |
| M6 | Casio grille height above floor | rear z |
| M7 | Casio orientation: keys toward you or back panel toward you | left/right channel mapping |
| M8 | Room temperature | c = 331.3 + 0.606 T (343.4 m/s at 20 C, 346.4 m/s at 25 C) |
| M9 | Distance of each speaker to the nearest wall | reflection warning (under 20 cm is bad) |
| M10 | Subwoofer position | note only (bass is non-directional below 150 Hz) |
| M11 | Altec cable length | maximum front spacing and distance |

Accuracy needed: positions within 1 cm (0.03 ms) and angles within about 2 degrees.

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
3. `desk_quad_close` Desk Quad: Close Rear. Casio 35 - 40 cm behind the head for the widest rear image the cabinet allows.
4. `desk_quad_custom` Desk Quad: Custom. Enter M2 - M6 directly.

**Physical tips**

- Altec satellites: tweeter within about 10 cm of ear height, turned in to point at your head, at least 20 cm from side walls, not hidden behind the monitor. Sub on the floor at the front.
- Casio: centred exactly on your centre line (string test), level left to right so both grilles are the same distance from you within 1 cm, top panel tilted toward your head with a wedge under the far edge if the grilles fire upward.
- **Left/right trap.** If the keys face you, the Casio's left speaker is on your right. If the back panel faces you (where AUDIO IN is, easiest to wire), left stays left. Preset setting `casio_orientation` swaps the rear channels; test T1 confirms it.
- Honest limit: a narrow rear pair gives weak images at +-90 degrees. The r_E map for your exact layout shows this before listening.

## 5. Windows settings (in order)

1. Device Manager, Sound, video and game controllers. Realtek High Definition Audio = Realtek Audio Console / HD Audio Manager can re-task jacks. A generic Microsoft HD Audio driver usually cannot; then install the Realtek driver from the PC or motherboard maker.
2. Re-task jacks: green = Front speakers, blue = **Rear speakers (output)**, pink = Microphone. Speaker configuration = **Quadraphonic**.
3. `mmsys.cpl` > Playback > Speakers > **Configure** > Quadraphonic > Test each speaker (front left = Altec left, front right = Altec right, rear left / right = the two Casio speakers) > tick full-range for all.
4. Speakers > Properties > Advanced: pick a 4-channel format (for example 4 channel, 24 bit, 48000 Hz) if offered; keep 48000 Hz. Tick exclusive control only if you want exclusive mode.
5. Enhancements: Disable all enhancements. Spatial sound: Off. Turn off any Dolby / DTS / vendor surround.
6. Make Speakers the default device. Windows volume moderate (about 50 - 60 %); the Casio amplifier is only 2 W.
7. Use **WASAPI shared** for this listening setup (latency is irrelevant; shared was clean in the S001 measurements, exclusive crackled). Shared is also the fallback if a 4-channel exclusive format is refused.
8. Recording: with blue as an output there is no Line In. To record the Casio again, set blue back to Line In and unplug it from the Casio AUDIO IN first (otherwise feedback).

Windows quad channel order: 0 = front left, 1 = front right, 2 = rear left, 3 = rear right. The project uses exactly this order.

## 6. Casio-side settings

- AC adapter (9.5 V), not batteries.
- Cancel auto power off (see the manual) or the rear pair goes silent after about 30 minutes.
- Volume knob about mid; raise only until the rear pair matches the front at the listening point; software gain at 0 dB or below.
- Use AUDIO IN only; do not plug the headphone jack (it mutes the speakers).
- Hum: same power strip for PC, Altec and Casio adapters; if it stays, a ground-loop isolator on the Casio cable.

## 7. Code plan

Rules for every phase (from the Spatial v3 guide): everything is a registry setting, every function documents its formula, every formula has a unit test, no allocation in the audio callback, v1 projects stay bit-exact (golden error 0.000e+00).

### Phase A: geometry and preset (pure Python, no audio)

- New `desk_quad.py`: `DeskQuadGeometry` dataclass (M1 - M7), `build_desk_quad_layout()` returning four `SpeakerSpec` FL, FR, RL, RR with real x, y, z, `small = True` on the Casio pair, auto delay and gain, `casio_orientation` channel swap, `warnings()` (spacing unmeasured, rear closer than 0.30 m, front half-angle above 45 degrees, speaker height mismatch, Altec spacing above cable reach).
- Edit `spatial_layout.py`: add the four presets to `LAYOUT_PRESETS`, a branch in `make_preset_layout`.
- Edit `spatial_params.py`: new group `Desk Quad` (front spacing, front distance, rear spacing, rear distance, ear height, speaker heights, `casio_orientation`, `casio_spacing_measured`). Update registry tests that list parameters.
- Edit `tab_layout.py`: measurement fields and warnings.
- Load defaults from `presets/desk_quad_measurements.template.json`.
- Tests: new `tests/test_desk_quad.py`.
- Done when: azimuths match the formula to 0.1 degrees; the rectangle preset gives zero delay and 0 dB trim; JSON round-trips; all older tests and goldens still pass.

### Phase B: speaker test generator

- New `speaker_test.py` and `MultiChannelTestSignal` (writes a chosen output column); `AudioEngine.set_speaker_test()`.
- Signals: band-limited pink noise 200 Hz - 8 kHz at -20 dBFS; beep-count identification (FL 1, FR 2, RR 3, RL 4).
- Done when: only the target column is non-zero; levels within 0.1 dB of target.

### Phase C: 4-channel stream

- `stream_config.py` / `settings_store.py` (`out_channels` 2 or 4, sanitize + migration) / `audio_settings_panel.py` / `tab_audio.py` / `audio_engine.py`.
- Ladder tries 4 channels, falls back to 2 and logs why. Callback writes columns 0 - 3.
- Done when: 2-channel behaviour unchanged (all existing tests pass); a fake 4-channel stream test gets four columns; F12 and speaker tests reach the right column.

### Phase D: live quad renderer

- New `spatial_quad_live.py` `LiveSpeakerRenderer`: per block `G (4 x K) @ sources` from `SpatialPannerEngine.compute_gain_matrix`; per-speaker fractional delay and gain; bass management (high-pass the Casio pair at about 150 - 180 Hz, add the removed bass to FL and FR at -3 dB each); master FX cloned per channel; one linked limiter; non-3D tracks to the front pair with optional rear ambience upmix (-6 dB or off); XTC off in this mode.
- Edit `audio_engine.py` (`_mix_tracks_direct`, master chain).
- Done when: live output equals offline `render_surround_bed` within 1e-5 for the same scene; a source at the FL azimuth lands mostly in FL; 100 tracks stay under 50 % of block time at block 256; legacy projects bit-exact.

### Phase E: calibration tool

- New `tools/speaker_probe.py`: plays a click train one speaker at a time, 1.000 s apart; you record it with a phone at the listening spot; it finds each click, compares the gaps with 1.000 s to get per-speaker extra delay (phone clock cancels because only differences matter) and writes `delay_ms` trims to the layout JSON. Second mode: pink noise per speaker for level matching.
- Done when: injected delays of 0.5, 1 and 3 ms are recovered within 0.1 ms on synthetic recordings.

### Phase F: docs and release

- CHANGELOG v058, HANDOFF file, QA rows M34 - M40, README section, `version.py` bump (it still says 2.0), full `python -m unittest discover -s tests -t .` run.

**Order:** A, B, C, D, E, F. A and B need no sound card.

## 8. Speaker test suite

Band-limited pink noise (the Casio cannot reproduce bass); each speaker identified by beeps, no speech needed.

| Test | What you hear | Pass if |
|---|---|---|
| T1 Identify | one speaker at a time: FL 1 beep, FR 2, RR 3, RL 4 | each comes from the right physical speaker; if the Casio pair is swapped set `casio_orientation` and repeat |
| T2 Solo hold | hold one speaker | no buzz or distortion at normal level, no sound from the others |
| T3 Pair tests | FL+FR, RL+RR, FL+RL, FR+RR | clear centred image on the centre line for each pair |
| T4 Level match | pink noise per speaker, phone SPL app at the head position | all four within +-1 dB |
| T5 Delay check | click from all four at once | one point at the head; then confirm with the probe tool |
| T6 Polarity | mono noise to a pair in phase, then one speaker inverted | in phase = focused; inverted = hollow and wide; also front-to-rear |
| T7 Circle | moving source around the head, one lap in 12 s | smooth motion; note where it jumps (expect sides weakest) |
| T8 Bass fold | 60 Hz tone to RL | heard from the Altec sub (front), not the Casio |
| T9 Clip check | 1 kHz sine at the highest comfortable level per speaker | no flattening or buzzing; if the Casio distorts lower its knob and the front trims, not the reverse |

Calibration rule: match everything to the weakest speaker (the Casio). Never boost it in software above 0 dB.

## 9. Risks and open items

- Casio spacing, Altec cable length and real driver response are not measured; defaults are placeholders marked MEASURE.
- The driver may refuse a 4-channel exclusive format; shared mode is the fallback. Not testable without the real PC.
- Channel order and jack mapping must be confirmed by ear (T1) before trusting any layout.
- Casio AUDIO IN internals are unknown; it may add a small delay. The probe tool measures it.
- Narrow rear pair means weak side images.
- Windows enhancements and the generic Microsoft driver can break the plan (steps 1 and 5).
- Real-time budget: four channels plus per-speaker delays must stay under 50 % of block time.
- None of the new audio code has been run on a real sound card.

## 10. Open questions for the owner

1. Measurements M1 - M7 (and M11 if possible): write them into `DESK_QUAD_MEASUREMENTS.md`.
2. Casio orientation: keys toward you, or back panel toward you?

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
