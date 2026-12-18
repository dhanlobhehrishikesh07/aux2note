# 01. Project map: how the surround / spatial engine works

Based on reading the README, CHANGELOG, Spatial v3 developer guide, SPATIAL_MATH, DESK_QUAD_PLAN and the main code (`audio_engine.py`, `spatial_audio.py`, `spatial_panner.py`, `spatial_quad_live.py`, `quad_mixer.py`, `spatial_room.py`, `stream_config.py`). About 30k lines of Python (Tk GUI, numpy, scipy). Folder: `CODE/`.

## What the app is

Live Looper Pro / Aux2Note: a multi-track live looper and mini DAW (record, import, loop, mix, EQ, effects, WASAPI exclusive low-latency mode) with a 3D spatial audio engine on top. Current line: v058 "Desk Quad".

## Concept

Every track can be a **3D object**: a position that can move (orbit, figure-8, spiral, bounce, pendulum, Bezier and spline paths, ballistic bounce, flocking, hand-recorded path). The engine reads the position each audio block and works out how loud, and how delayed, each speaker or ear should be.

## Three output paths

| Path | When | How |
|---|---|---|
| Headphones (binaural) | `output_mode = headphones` | Per-track ITD (Woodworth), head shadow, rear and height cues, distance falloff. All 3D tracks go through one batched matrix multiply (`DelayBankSpatialMixer`). Optional SOFA HRTF. |
| Laptop / 2 speakers | `stereo_speakers` | Same bank plus a 2x2 crosstalk canceller (regularised FIR, `design_xtc_filters`). |
| Multi-speaker (desk quad) | `multi_speakers` and a 4-channel stream | VBAP gains to 4 real speakers, per-speaker delay and trim, bass fold, level sliders, 4 master FX chains, linked limiter. |

## Effects on the stereo / binaural path

Doppler (off by default, delay-line based), air absorption, source physics (directivity, near-field boost, occlusion, decorrelated width), Room B virtual room (image-source early reflections plus 8-line Householder FDN tail), head tracking (manual, OSC/UDP, camera hook).

## Desk quad live path (the newest work)

Hardware: Altec VS4121 front pair (FL FR), Casio CTK-2500 built-in speakers as rear pair (RL RR). Windows quad order: 0 FL, 1 FR, 2 RL, 3 RR.

Per audio block:
1. Track becomes a mono row plus (x, y, z) and spread.
2. `SpatialPannerEngine` computes VBAP gains for the 4 speakers (only for sources that moved).
3. Gains smoothed across blocks (no zipper noise).
4. Per-speaker Lagrange-3 fractional delay, trim, polarity.
5. Bass fold: the small speakers (Casio) keep the high band of an LR4 split; the low band is added to FL and FR at -3 dB (crossover `quad_xover_hz`, default 160 Hz). Exact block-matrix form, no allocation.
6. Three level sliders: CTK, Altec, Common (front/rear group gains, about 30 ms glide, never rebuilds the renderer).
7. Four master FX chains (one per channel).
8. Linked limiter driven by the loudest channel, one gain for all four (image does not shift).
9. `OutputRouter` applies the Casio left/right swap (`casio_orientation`) in one place only.

Plain (non-3D) tracks go to FL and FR; optional rear leak via `quad_rear_ambience_db`.

Tools: speaker tests T1 to T10 (`speaker_test.py`, `run_speaker_test.bat`), phone calibration `tools/speaker_probe.py` (delay mode with drift fit, level mode with pink noise), render reference `render_quad_bed`.

## Known limits of quad mode (important)

In quad mode there is **no** Doppler, air absorption, source physics, Room B bus, head tracking or crosstalk cancellation. It is panning plus delay, trim, bass fold, limiter. Look-ahead mixing is off. Those effects only run in headphone and laptop modes.

Quad mode needs all of: `output_mode = multi_speakers`, Output channels = 4 in the Audio tab, a `desk_quad_*` (or `custom`) layout with exactly FL FR RL RR. Otherwise it falls back and logs a `[QUAD]` reason line.

## What is fixed at 4 speakers (to generalise for N)

| Where | Fixed assumption |
|---|---|
| `stream_config.py` | `SUPPORTED_OUT_CHANNELS = (2, 4)`; fallback ladder is 4 then 2 |
| `settings_store.py` | `out_channels` accepts only 2 or 4 |
| `spatial_quad_live.py` | `LiveSpeakerRenderer` requires exactly 4 speakers; `N_SPEAKERS = 4`; all buffers sized (.., 4) |
| `quad_mixer.py` | `quad_reason` requires speaker ids exactly FL FR RL RR; plain tracks go to FL/FR only |
| Bass fold | small speakers fold into the non-small speakers; no LFE / subwoofer channel |
| `audio_engine.py` | four master FX chains, `LinkedLimiter` built for 4 columns, `_quad_output` |
| `output_router.py`, level sliders | front pair / rear pair split, Casio column swap |
| `speaker_test.py` | test loops are in order FL FR RL RR |

What is already general: `SpatialPannerEngine` (VBAP and Ambisonics for any layout), the layout presets (stereo, 5.1, 7.1.4, quad, cube, custom), the offline `render_surround_bed` and the 7.1.4 export, bass management with LFE (offline), Gerzon r_V / r_E diagnostics.

## Suggested order for the N-speaker job

1. Decide the LFE / subwoofer rule (a real LFE channel with `lfe_gain_db`, or fold into the mains as in desk quad).
2. Allow 6 (5.1) and 8 (5.1.2, 7.1) output channels in `stream_config` and `settings_store`; keep 2 and 4 working bit-exactly.
3. Generalise `LiveSpeakerRenderer` and `QuadMixer` to N speakers (rename, keep the quad golden files as regression tests).
4. Layout presets 5.1, 5.1.2, 7.1, 7.1.2, 7.1.4 for live use; relax `quad_reason`.
5. Generalise the output router (logical to physical column map), speaker test loops, master FX chains (N), linked limiter (N).
6. Extend the probe tool to N speakers.
7. Keep every existing golden test passing (`tests/golden/*.npz`, error 0.000e+00).

Effort note: this is a real refactor of the audio callback path (`audio_engine.py` is about 1660 lines and every non-quad mode must stay bit-exact), so plan it in phases like the desk quad work (D1a, D1b, D2a ...).

## Test health seen in the sandbox

`tests.test_quad_engine`, `test_quad_live_core`, `test_quad_reference`, `test_desk_quad`, `test_spatial_phase2`: 208 tests, all OK. The documented full run has 29 failing names only because tkinter, h5py and soundfile are missing in the sandbox.

## Stale labels

`version.py` and `README.md` still say "Live Looper Pro 2.0" while the changelog is at v058. Phase F (docs and release) is not built.
