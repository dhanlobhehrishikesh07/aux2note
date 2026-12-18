# Handoff: Desk Quad Phase D1b (live renderer core)

Date: 18 Dec 2026. Based on: Phase D1a (`HANDOFF_desk_quad_phaseD1a.md`). Next: Phase D2a (renderer in the engine callback), then D2b. D2 was split into D2a and D2b on 18 Dec 2026 (plan section 7).
Plan: `DESK_QUAD_PLAN.md` (sections 7 and 15). Work board: `HANDOFF_desk_quad_plan.md`.

## What was built

| File | Change |
|---|---|
| `spatial_quad_live.py` (new) | `LiveSpeakerRenderer(speakers, sample_rate, params=None, max_block=1024, max_sources=128, listener=None, fold=True, fold_gain_db=None, xover_hz=None, master_gain=1.0)`. `process(sources, positions, out, spread_degs=None)` and `process_with_gains(sources, gains, out)` (the allocation-free part), `compute_gains(positions, spread_degs)`, `spread_degs_for(track_spreads)`, `prepare(sizes)`, `reset()`, `reset_source(slot)`. Output: float32 `(N, 4)`, logical columns FL FR RL RR, no swapping. |
| `spatial_params.py` | New registry setting `quad_xover_hz` (group Desk Quad, default 160 Hz, range 80 - 200 Hz). |
| `spatial_export.py` | `render_quad_bed`: when `xover_hz` is not passed it now uses `quad_xover_hz` (was the 7.1.4 `xover_hz`, 80 Hz). Nothing else changed; `render_surround_bed` untouched (hash test still passes). |
| `tests/test_quad_live_core.py` (new) | 32 tests, about 4 s. |

## How it works (what D2 plugs into)

Per block: `sources` is `(K, N)` float32 (one row per active track, mono, after track FX), `positions` is `(K, 3)` world coordinates at the block centre (`_track_3d_pos`), `spread_degs` is `max(vbap_spread_deg, spread * 90)` per source (`spread_degs_for` does it).

1. Gains `G (4 x K)` from `SpatialPannerEngine.compute_gain_matrix`. Sources at the default spread go through one batched call; only wider ones take the per-source path.
2. Smoothing like `GainVectorSmoother`: `Y = G_prev X + ramp * ((G_new - G_prev) X)` with `ramp = linspace(0, 1, N)`; two small matmuls into preallocated buffers. A source whose block is exactly zero contributes nothing and keeps its previous gains; a source's first block has no ramp; `reset_source(slot)` makes a slot start fresh (D2: call it when a track starts or the slot is reused).
3. Per-speaker constant Lagrange-3 delay (`delay_ms`, taps from `lagrange3_static_taps`), history in preallocated buffers, then trim `polarity * 10^(gain_db/20)`.
4. Bass fold of the `small` speakers into the non-small ones at -3 dB. Exact LR4: `scipy.signal.sosfilt` allocates its output, so the two sections are used as a block state-space system probed from `sosfilt` itself (`T x + Z s`, `s' = A^m s + R x`, chunks of 256 frames). Equals the whole-signal LR4 to 1e-9 in the tests (about 1e-10 in practice) and `process_fold_block` to 1e-9.
5. `master_gain`, cast to float32 into `out`. The caller applies group gains, master FX, limiter and the router afterwards (D2 / D3).

The layout (delays, trims, which speakers are small, crossover) is read once in `__init__`; build a new renderer when the layout or crossover changes.

## Decision: where the crossover lives

Registry setting `quad_xover_hz`, Desk Quad group, default **160 Hz** (plan: 150 - 180 Hz for the Casio), range 80 - 200 Hz. The 200 Hz ceiling is the 7.1.4 `xover_hz` ceiling: `render_quad_bed` hands the value to `BassManagementProcessor` through `xover_hz`, and a larger value was silently clamped there (found by a test). The 7.1.4 `xover_hz` (80 Hz) is untouched. `LiveSpeakerRenderer(xover_hz=...)` and `render_quad_bed(xover_hz=...)` override it. The Layout tab has no control for it yet (D3 or later: a slider with the Casio bass-fold readout; set it by ear with T8).

## Results

- New tests: 32, all pass. Full run: 803 tests (771 before); failures 3, errors 26, skipped 173, **the failing set is identical to D1a test by test** (29 names, tkinter, h5py and soundfile missing in this sandbox). `test_golden` and the spatial goldens bit-exact.
- Parity live vs `render_quad_bed` (same block size): max error 6e-8 at block 64 and 256, 9e-8 at 1024, 6e-8 at 1000 (does not divide the length); also `max_block` 1024 with blocks of 100 and 700 (three fold chunks and a remainder), vbap and legacy panners, fold off, master gain 0.5, crossover from the registry. Scene: orbiting track reaching the rear pair, 3D-off panned track, two tracks with spread, static bass behind the listener. D1a had proven `render_quad_bed` against the independent reference (2.6e-7), so live is tied to the independent maths.
- No allocation: tracemalloc over 1000 blocks of `process_with_gains` (256 frames, 100 sources): net growth 184 bytes (tracemalloc bookkeeping), transient peak 1.6 KB (small NumPy view objects only). The test limits are net < 1 KB, peak < 8 KB, and every buffer keeps its identity. Odd block lengths (1, 64, 700, 1024) do not allocate either once `prepare(sizes)` or a first block has built the per-length fold matrices.
- Benchmark (this sandbox, block 256, 100 sources, 48 kHz): renderer core (`process_with_gains`) about 2 % of block time; with the batched panner (`process`, all tracks at the default spread, vbap) about 5 %; the test limit is 25 % for both. The test skips with a message when a matrix-multiply calibration shows the machine is too slow.
- Mutation checks (each fails the parity test): no delay, no trim, no fold, wrong fold level (-6 dB), no smoothing; the unbroken renderer passes.
- Fold: 60 Hz on one Casio speaker comes out on FL and FR at -3 dB times the LR4 response at 60 Hz (within 1 %), not on RL, and almost nothing remains on the Casio speaker itself.

## Notes for D2

- **Wide-spread tracks cost a Python panner call each (about 0.25 ms, 4 - 5 % of a 256-frame block).** With 5 wide tracks out of 100 the full `process()` measured about 28 % in this sandbox, above the 25 % renderer budget. The renderer core is not the problem. Options for D2: compute gains only for tracks whose position or spread changed since the last block (static tracks reuse `G`); update gains every second block for slow orbits; or group wide tracks by identical spread and add a batched call with a per-group spread. The legacy panner loops per source for every track (about 17 - 22 % at 100 sources), so quad mode should use `vbap` (the default).
- Call `renderer.prepare([block_size])` after creating the renderer, before the stream starts, so no matrix is built in the callback. Sources must be `(K, N)` float32, C-contiguous, with N equal to the real block length (a trailing short block is fine).
- The renderer does not know about the look-ahead path, the limiter, master FX per channel, group gains, non-3D tracks to the front or the rear ambience setting: all D2 / D3 as planned.
- `process_with_gains` returns `out[:N]`, a view; the next call overwrites the same `out`.
- `max_sources` defaults to 128; raise it if the engine allows more active tracks.

## Not run / still open

- Nothing here touches a sound card, Tk or `audio_engine.py`; QA rows M34 - M45 are unchanged.
- No test of the full engine callback (D2).
- The crossover has no UI control yet.

## Start prompt for the next session (attach the latest project zip)

Use the D2a prompt in `HANDOFF_desk_quad_plan.md` (then D2b, then D3 in later sessions). Copy of the D2a prompt:

`Start Desk Quad Phase D2a (attach the zip from D1b; read HANDOFF_desk_quad_phaseD1b.md and plan section 7 Phase D2a). Put spatial_quad_live.LiveSpeakerRenderer into audio_engine.py, nothing else: quad mode only when output_mode is multi_speakers, out_channels is 4, the stream really opened with 4 channels and the layout is a desk quad, otherwise the stereo path runs unchanged with one log line. Read _callback_body, _mix_tracks_direct, the _lookahead path, the master FX / soft_limit section and the OutputRouter placement first, and decide the look-ahead question. Build the renderer at mount (prepare([block])), reset_source when a track starts. Quad branch in _mix_tracks_direct, non-3D tracks to FL/FR as a plain pan, XTC off, reuse the gains of tracks that did not move (D1b open point), output stage = master_gain plus the existing per-channel soft_limit, router after. Do not do master FX per channel, the linked limiter, quad_rear_ambience_db, the benchmark or Tk. Tests with a fake 4-channel stream: music reaches RL/RR, FL-azimuth source lands in FL, engine equals render_quad_bed within 1e-5 (FX flat, below the limiter), stereo / legacy / headphone bit-exact, unmoved track does not call the panner, one fallback log line, mutation checks. Failing set identical to D1b (29). End with HANDOFF_desk_quad_phaseD2a.md and a PROJECT zip.`
