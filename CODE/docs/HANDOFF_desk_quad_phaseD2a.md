# Handoff: Desk Quad Phase D2a (quad branch in the engine callback)

Date: 18 Dec 2026. Based on: Phase D1b (`HANDOFF_desk_quad_phaseD1b.md`). Next: Phase D2b (master FX per channel, linked limiter, ambience, whole-callback benchmark), then D3.
Plan: `DESK_QUAD_PLAN.md` (sections 7 and 15). Work board: `HANDOFF_desk_quad_plan.md`.

## What was built

| File | Change |
|---|---|
| `quad_mixer.py` (new) | `quad_reason(scene, channels_out)` (None, or why quad is not wanted; cheap, called every block), `quad_decision` (adds the signature: speakers, listener, every registry value), `QuadMixer` (one `LiveSpeakerRenderer`, source matrix, stable source slots, gain cache). |
| `audio_engine.py` | `quad_sync()` (UI thread: decide, build, log), `_quad_for_block()`, `_mix_tracks_quad()`, `_quad_output()`; small hooks in `_callback_body`, `open_stream`, `close_stream`, `housekeeping`, `lookahead_active` and the look-ahead worker gate. `_mix_tracks_direct` and the stereo output stage are untouched. |
| `tests/test_quad_engine.py` (new) | 50 tests, about 4 s. |
| `tests/engine_mode_cases.py`, `tests/golden/engine_modes_D1b.npz` (new) | Five deterministic engine runs written with the unchanged D1b engine; the tests require `array_equal` on the current engine. |

Why `quad_mixer.py` and a separate `_mix_tracks_quad` instead of editing `_mix_tracks_direct`: the plan said "quad branch in `_mix_tracks_direct`". A separate method keeps the 170-line stereo function byte-for-byte as it was, so every other mode is bit-exact by construction (and the test proves it). The look-ahead worker also calls `_mix_tracks_direct`, so it never sees the quad code.

## Decisions

- **Quad mode is on only when all four hold:** `output_mode` is `multi_speakers`; the stream really opened with 4 channels (`active_config.channels_out`); the layout preset starts with `desk_quad_`, or is `custom` (the Layout tab sets `custom` when a speaker is moved by hand); the speakers are exactly FL FR RL RR. The generic `quad` preset is not a desk quad. Otherwise the stereo path runs unchanged.
- **Look-ahead question: decided, quad mixes directly.** The look-ahead ring holds a stereo mix (`mix_l`, `mix_r`) and cannot carry four speaker feeds. In quad mode `use_lookahead` is not consulted, `lookahead_active` is False and the worker idles (it checks `_quad_want`). The mount log line says so.
- **Where the renderer is built:** never in the callback. `quad_sync()` runs at mount (`open_stream`) and from `housekeeping()` (the app calls it about every 100 ms). It rebuilds when the signature changes (any speaker field, listener, any registry value such as `quad_xover_hz` or the panner) and logs each change of state once. `prepare([block_size])` is called on build. The callback only calls `quad_reason()` (about 1.2 microseconds); if the mode is switched away it falls back to stereo on the very next block, and a stale renderer is used for at most one `housekeeping` period after a layout edit.
- **Log lines (all start with `[QUAD]`):** on: `4-speaker mode on: live renderer for FL FR RL RR (crossover 160 Hz). Look-ahead mixing is off in this mode; master FX are not applied yet (Phase D2b).` Off: `4-speaker mode is off: <reason>. The stereo mix runs on FL and FR.` Logged only when the person shows intent (4-channel stream or a desk quad layout), so an ordinary stereo project logs nothing. When a 4-channel request already fell back to 2 channels, the existing Phase C step-down line is the one line.
- **Sources and slots.** The renderer smooths gains per slot, so a track keeps one slot. 3D track: one slot, mono row after track FX and the smoothed volume / mute / solo gain, plus position (`sp.evaluate` at the block centre) and spread. Non-3D track: two slots with fixed gains FL = (1,0,0,0) and FR = (0,1,0,0); the rows are `samples * left_gain` and `samples * right_gain`, so the plain pan, mute, solo and the 8 ms glide of the stereo path are kept, and the track still passes the speaker delay, trim and bass fold. Slots are freed when a track leaves the track tuple (the track reference is held so `id()` cannot be reused) and `reset_source` is called when a slot is (re)assigned. 512 slots; a track that finds none is skipped.
- **Gain reuse (the D1b open point).** `QuadMixer.add_3d` compares position and spread with the last block (exact float equality). Only changed sources go to the panner, in one batched `compute_gains` call; the rest reuse their column. Static tracks call the panner once; a moving track costs one panner call per block, batched with the other movers (no per-source Python call unless the spread is wider than `vbap_spread_deg`).
- **Output stage.** `quad.out` (before limiting) gets the input and record monitors on FL and FR, then per column `soft_limit(column * master_gain)` (the same `_master_smooth` as stereo), written to outdata columns 0 - 3; columns 4 and up are cleared. `peak_l` is the larger of FL and RL, `peak_r` the larger of FR and RR. The router then runs as before (Casio orientation), and the capture tap still sees the routed output.
- **Stopped transport:** per-track resets as in stereo, one `renderer.reset()` (delay lines, fold state, gain memory), zeros out.
- **Block longer than the renderer's `max_block`** (built for at least 2048 frames): that block uses the stereo path.

## Known gaps in quad mode (all planned for D2b)

- **Master FX are not applied** (the two master chains are stateful stereo chains; four clones are D2b). The master EQ / FX of the project are silent in quad mode until D2b. The `[QUAD] ... on` line says so.
- Linked limiter: D2a has the per-column `soft_limit` only; it can shift the image when one column is loud.
- No `quad_rear_ambience_db`: non-3D tracks play on the front pair only.
- Not in the quad bed (same as `render_quad_bed`): Doppler, air absorption, source physics, the room bus, head tracking, XTC, SOFA.
- "Record with output" (outline loopback) hears `0.5 * (FL + FR + RL + RR)` of the quad mix, before master gain.
- Mode switch while playing: the look-ahead worker may finish one chunk while quad takes over (stateful track FX could see that one chunk twice). Click and crash test is D2b.
- Allocation in the callback is not yet tested or optimised (`np.array` for the changed-slot list, `soft_limit`, the `set` in slot allocation on a new track). D2b has the no-allocation test.

## Results

- New tests: 50, all pass. Full run: 853 tests (803 before); skipped 173; failing names **29, identical to D1b test by test** (tkinter, h5py, soundfile missing in this sandbox). One more name appears when 6 test files run in parallel (`test_phase3.Speed.test_benchmark_reports_every_effect` in one tree, `test_spatial_perf...pipelined_100_track...` in the other, also on the unchanged D1b tree); both pass when run alone, so they are load-sensitive timing tests, not a regression.
- **Other modes bit-exact:** five runs (2-channel headphones, 4-channel stream with headphones, 2-channel multi_speakers with the legacy panner, 4-channel multi_speakers with a stereo layout, stereo_speakers with XTC) equal the D1b engine's output with error 0.000e+00. `test_golden` and the spatial goldens unchanged.
- **Parity:** whole callback vs `render_quad_bed` (3D tracks, FX flat, below the limiter), vbap and legacy panners, blocks 64, 128, 256: measured max error 4.8e-8 / 8.0e-8 / 4.5e-8 with vbap and 2.2e-7 / 1.9e-7 / 2.1e-7 with the legacy panner (limit 1e-5). 20 tracks with the look-ahead enabled: equal to `render_quad_bed(limiter=True)`, look-ahead ring never read. Master gain 0.5 equal to `render_quad_bed(master_gain=0.5)` (1.7e-8).
- **Routing:** a source behind the listener reaches RL and RR (rear RMS over 5 times the front); an orbit visits all four speakers; a source at the FL azimuth gives FL over 4 times FR and over 8 times the rear; a non-3D track equals the stereo path on FL and FR within 1e-6; Casio orientation swaps RL and RR after the renderer.
- **Gain reuse:** static tracks, one panner call in total; an orbit plus a static track, one call per block with one source; moving a static track or widening its spread triggers one more call.
- **Mutation checks (all fail the tests as they should):** drop the output-mode check, the channel check or the layout check in `quad_reason` (source-level: 6, 2 and 1 tests fail), disable gain reuse (4 fail), switch the fold off or halve the fold level (parity fails), ignore the output mode with a built renderer (rear columns must stay silent: caught).
- Indicative load (not the D2b benchmark): whole callback at block 256 with 100 tracks, quiet material: 100 static tracks 23 %, 95 static + 5 orbiting 25 %, 50 + 50 25 % of block time in this sandbox (mostly track reading, not the panner).

## Not run / still open

- Nothing here touches a sound card or Tk. QA rows M34 - M45 unchanged; new row M46 (quad mode on the real PC).
- The Output channels drop-down and the Layout tab have no switch for quad mode: it follows `output_mode` = multi_speakers + a desk quad preset + Output channels 4. The Layout tab output-mode control has not been checked against this (D3 or the QA row).
- The crossover has no UI control yet.

## Start prompt for the next session (attach the latest project zip)

Use the D2b prompt in `HANDOFF_desk_quad_plan.md`. Notes for D2b: replace `_quad_output`'s per-column `soft_limit` with the linked limiter; add four master FX clones next to `master_fx_l / _r` (built in `quad_sync`, not in the callback); the no-allocation test will need `QuadMixer.render` (the `np.array(chg)` and `_allocate` sets) and `_quad_output` (`soft_limit`) looked at; the mode-switch click test should include the look-ahead worker hand-over described above; `tools/profile_callback.py` needs a quad option.
