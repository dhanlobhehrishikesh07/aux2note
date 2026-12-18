# Handoff: Desk Quad Phase D1a (offline quad reference and bass fold)

Date: 18 Dec 2026. Based on: Phase C (`HANDOFF_desk_quad_phaseC.md`) and the D1 split (plan section 7). Next: Phase D1b (live renderer).
Plan: `DESK_QUAD_PLAN.md` (sections 7 and 15). Work board: `HANDOFF_desk_quad_plan.md`.

## What was built

| File | Change |
|---|---|
| `spatial_calibration.py` | `FOLD_GAIN_DB = -3.0` and `BassManagementProcessor.process_fold_block(multi_in, fold_targets=None, fold_gain_db=-3.0, params=None)`: LR4 split of every enabled `small` speaker, the speaker keeps the high band, the low band summed over small speakers is added to each target at -3 dB. Targets default to every enabled non-small non-LFE speaker (FL, FR). dtype of the input is kept, filter state is kept between calls, filtering is float64. Returns an unchanged copy when bass management is off, or there is no small speaker or no target (bass is never removed without being added elsewhere). `process_block` (7.1.4 / LFE) is untouched. |
| `spatial_export.py` | `lagrange3_static_taps(D)`, `StaticFractionalDelay(D)` (constant Lagrange-3 delay, history kept across blocks, any block split gives the same output), and `render_quad_bed(tracks, sample_rate, scene, speakers, limiter=False, loop_count, master_gain, extra_tail_sec, progress_cb, block_size=RENDER_BLOCK, fold=True, fold_gain_db=None, xover_hz=None)` returning float32 `(frames, 4)` in logical order FL FR RL RR. `render_surround_bed` is **not edited** (its source hash is checked by a test and equals Phase C). |
| `tests/reference_quad.py` | Independent slow reference: only numpy and `scipy.signal.butter/sosfilt`, no project imports. Closed-form legacy panning law, distance law, per-block linear gain ramp, Lagrange-3 taps solved from polynomial exactness (a different derivation from the product formula), whole-signal `np.convolve` delay, whole-signal LR4 fold. |
| `tests/test_quad_reference.py` | 32 tests, about 1.3 s. |

## How `render_quad_bed` works (what D1b must match)

Per block of `block_size` frames and per active track: mono source, 3D position at the block centre (`_track_3d_pos`), gains from `SpatialPannerEngine.compute_gains(include_distance=True, spread_deg=max(vbap_spread_deg, spread*90))`, smoothed across blocks by `GainVectorSmoother`, summed into 4 feeds. A track whose block is exactly zero is skipped and keeps its previous gains (same as `render_surround_bed`). Then on the summed feeds: constant Lagrange-3 delay per speaker (`delay_ms * sr / 1000` samples), trim `polarity * 10^(gain_db/20)`, bass fold, `master_gain`. Output columns are logical, no swapping. `limiter=False` returns the signal before limiting. **`block_size` is a parameter on purpose:** gains are ramped per block, so the live renderer (blocks 64 / 256 / 1024) must be compared with `render_quad_bed(..., block_size=<same>)`. Doppler, air absorption and the room bus are not part of the quad bed.

## Results

- New tests: 32, all pass. Full run: 771 tests (739 before); failures 3, errors 26, skipped 173, **the failing set is identical to Phase C test by test** (tkinter, h5py and soundfile missing in this sandbox). Goldens bit-exact (`test_golden`, spatial goldens, 178 related tests pass).
- Parity `render_quad_bed` vs independent reference: max error 2.6e-7 (limit 1e-5) at blocks 64, 256, 1000 (does not divide the length), 1024 and 2048, with an orbiting track (full circle, reaches the rear pair; rear peaks 0.15 - 0.20), a 3D-off panned track, two tracks with spread and a static bass source behind the listener. With `panner = vbap` the stages after the panner match too (the gains come from the project panner in that test).
- Delay: impulse centroid equals `delay_ms` to 0.05 sample for 0 - 192 samples; a 1 kHz sine delayed 96.37 samples is within 0.05 sample; through the renderer an RL impulse with 3.37 ms lands at 161.76 samples within 0.05, with the -6 dB trim and polarity -1 exact.
- Bass fold: 60 Hz on one Casio speaker comes out on FL and FR at -3 dB (times the LR4 low-pass at 60 Hz, checked against the closed form within 1 %), not on RR, and about -34 dB on the speaker itself; 1 kHz untouched (rear 1.000, front below 0.002); two Casio speakers add up in each front speaker; the block-by-block fold equals the whole-signal LR4 to 1e-10.
- A source at a speaker azimuth puts more than 95 % of the energy into that speaker, for all four speakers (VBAP, desk_quad_rect, 1 kHz).
- Mutation checks (each makes the parity test fail): no delay 0.42, no trim 0.32, no polarity (fails above 1e-3), no fold 0.31, wrong fold level (-6 dB) 0.012, no gain smoothing (above 1e-4); the unbroken render passes at 2e-7.

## Notes for D1b

- Reuse `StaticFractionalDelay` / `lagrange3_static_taps` for the live per-speaker delay, or write the live version and test it against them. The plan asks for `spatial_native` when the C library is present; its `lagrange3_delay_batch` is built for variable delays, so decide in D1b whether a static NumPy version is already fast enough (check with the 25 % benchmark first).
- The fold is `process_fold_block`; it allocates in NumPy today. D1b has a no-allocation-after-`__init__` test, so the live renderer needs its own preallocated fold (same maths, the offline test `test_matches_the_independent_lr4_whole_signal` is the target) or a preallocated variant of this method.
- **Crossover frequency is open.** The registry default is `xover_hz = 80`; the plan says 150 - 180 Hz for the Casio. Nothing in the desk quad presets sets it. `render_quad_bed(xover_hz=...)` overrides it for one render, the tests use 160. D1b or D2 must decide where the quad value lives (a Desk Quad registry setting is the natural place) before the live fold is used.
- The reference proves the stages D1a added (delay, trim, polarity, fold, smoothing, summation) against independent maths. Panning itself is covered by the existing VBAP tests and by the "source at a speaker azimuth" test; a full independent VBAP (convex hull with imaginary speakers) was not written.
- Speakers must be passed in order FL FR RL RR; `render_quad_bed` raises `ValueError` for any other count.

## Not run / still open

- Nothing here touches a sound card or Tk; QA rows M34 - M45 are unchanged.
- No real-time benchmark yet (D1b).

## Start prompt for the next session (attach the latest project zip)

`Start Desk Quad Phase D1b (attach the zip from D1a; read HANDOFF_desk_quad_phaseD1a.md and plan section 7 Phase D1b). Build spatial_quad_live.py LiveSpeakerRenderer(speakers, sample_rate, params, max_block, max_sources).process(sources, positions, out): per block G (4 x K) @ sources from SpatialPannerEngine.compute_gain_matrix with smoothed gains (same silent-block rule as render_quad_bed), per-speaker fractional delay and trim, bass fold with block state (preallocated, same maths as BassManagementProcessor.process_fold_block). Output is logical columns FL FR RL RR, no swapping. Do not touch audio_engine.py, master FX, the limiter, group gains or any Tk code. Live must match render_quad_bed(block_size=<same block>) within 1e-5 before the limiter at blocks 64, 256, 1024 and a block size that does not divide the length; renderer alone under 25 percent of block time at block 256 with 100 sources; no allocation after __init__; mutation checks (delay, fold, smoothing); golden bit-exact. Decide where the quad crossover frequency lives (plan says 150 - 180 Hz, registry default is 80). End with HANDOFF_desk_quad_phaseD1b.md and a PROJECT zip laid out as in plan section 15.`
