# Handoff: Desk Quad Phase D2b (master FX per channel, linked limiter, rear ambience, declick, benchmark)

Date: 18 Dec 2026. Based on: Phase D2a (`HANDOFF_desk_quad_phaseD2a.md`). Next: Phase D3 (level sliders, Quad levels strip, optional Speaker test panel), then E and F.
Plan: `DESK_QUAD_PLAN.md` (sections 7 and 15). Work board: `HANDOFF_desk_quad_plan.md`.

## What was built

| File | Change |
|---|---|
| `audio_engine.py` | `_quad_fx_sync()` (UI thread): four master FX chains `_quad_fx` (FL FR RL RR). `_quad_output()` rewritten: monitors, four chains, master gain, one linked limiter, peaks, columns 4+ cleared. `_declick()` and the switch detection at the end of `_callback_body`. `sync_master_fx()` and `quad_sync()` call `_quad_fx_sync()`. `_mix_tracks_quad()` calls `quad.set_ambience(...)` once per block. `_mix_tracks_direct` and the stereo output stage are untouched. |
| `quad_mixer.py` | `LinkedLimiter`, `ambience_gain()`, `QuadMixer.set_ambience()`, the changed-slot list in a preallocated buffer (no `np.array`), the limiter and a contiguous FX buffer owned by the mixer. `quad_decision` leaves `quad_rear_ambience_db` out of the signature. |
| `spatial_params.py` | New setting `quad_rear_ambience_db` (group Desk Quad, -24 to 0 dB, default -24 = OFF). |
| `tools/profile_callback.py` | `--quad`, `--quad-tracks N` (default 100), `--quad-fx`. Prints the cost as a share of the block time. |
| `tests/test_quad_engine.py` | 45 new tests (95 in the file). Two D2a tests changed on purpose (below). |
| `tests/quad_golden_cases.py`, `tests/golden/engine_quad_D2a.npz` (new) | Three quad runs written with the unchanged D2a engine. With ambience off the D2b engine must reproduce them with `array_equal`. |

## Decisions (please veto what you do not like)

- **Ambience "off" = the bottom of the range.** The plan said one setting, "default off, -24 to 0 dB". So `quad_rear_ambience_db` = -24.0 (the minimum) means OFF and gives exactly the D2a output; anything above -24 is on. The price: you cannot ask for exactly -24 dB, only "off". A separate on/off tick would cost one more setting; say so if you want it.
- **How the ambience works.** A plain (non-3D) track already uses two fixed-gain slots (left row, right row). They now have gains FL = (1, 0, a, 0) and FR = (0, 1, 0, a) with a = 10^(dB/20), so RL gets the track's left signal and RR its right signal at `a`. The copy goes through the speaker delay, trim and bass fold like everything else (its bass below the crossover ends up on the Altec pair, as intended). 3D tracks are not touched. The value is read once per block and is not in the renderer signature, so moving it never rebuilds the renderer (a rebuild would empty the delay lines); the renderer's own gain smoothing ramps the change, no click.
- **Master FX in quad mode.** `master_fx_l` stays the one chain the Master FX rack edits. Four more chains are made from it: `from_dict` after each rack edit (via `sync_master_fx`) and after any change found by `housekeeping` (project load writes `master_fx_l` directly). An edit copies the parameters and keeps each chain's own state, the same as `master_fx_r` always did. New chains are made only at the first quad mount and after a sample-rate change, never in the callback (a test patches `EffectsChain` and `from_dict` to fail inside the callback). A chain that is flat (`is_bypassed()`) is skipped for that block.
- **Order in the output stage:** monitors on FL and FR, master FX per channel, master gain, linked limiter. The same order as the stereo path (FX, gain, limiter).
- **Linked limiter.** Per sample: p = loudest of the four channels; gain = soft(p) / p when p is above 0.8, else 1; the same gain on all four channels. The curve is the one of `effects.soft_limit` (linear to 0.8, then tanh to 1.0), no look-ahead, no added latency, so a static loud channel is rounded the same way as before, but the others follow it and the ratios stay (a unit test shows the old per-channel limit moving FR/FL from 0.5 by more than 0.05). Below the knee the block is not touched at all. Because the limiter now sees all four channels, a loud rear channel lowers the front too; that is the point.
- **Mode-switch declick (new, not in the plan text).** The stereo path and the quad path pan, delay and fold differently, so the first sample after a switch would jump (measured: largest step next to the switch 0.065 against 0.009 for the signal itself). On any change of the quad mixer object between two blocks (stereo to quad, quad to stereo, a rebuilt renderer after a layout edit) the new block starts from the last output sample of the old one and the difference fades out linearly over about 5 ms (or the block, if shorter). With it the largest step is 0.020 (the stereo path's own slope). Only streams with 4 or more channels run it; the stereo goldens are untouched. The first rear block after a switch to stereo therefore carries a short fade of RL / RR instead of an instant cut (the D2a "switch off" test now checks that the rear is silent after 6 ms).
- **Look-ahead hand-over.** The ring holds a stereo mix of the other path, so it is invalidated on every switch (the worker re-renders from the playhead). A chunk the worker already finished can still reach a stateful track effect twice for one block (D2a open point). I did not reset track effects at the switch because that would cut reverb tails; the declick hides the join. A test runs the real worker with 20 tracks across three switches: no crash, all samples finite.
- **No-allocation test, what it covers.** `tracemalloc` over 300 blocks after 200 warm-up blocks, counting growth only in `quad_mixer.py` and `spatial_quad_live.py` (the code this phase owns): 30 static tracks, 5 orbiting + 10 static tracks, and the limiter acting. Result: at most 128 bytes in the whole run (three NumPy view objects of `prev.T` in the renderer, alive at the snapshot, not growth); the test allows 256. A separate test checks the whole callback's peak over baseline stays under 256 KB. NumPy temporaries inside track effects, the track reader and the panner (`spatial_panner.py`) are not counted: they exist in the stereo path too and are not part of this phase. Not "zero allocation in the whole callback".

## Results

- **Tests:** 95 in `test_quad_engine.py` (50 + 45 new), about 14 s. Full run 898 tests (853 before), skipped 173, failing names **29, identical to D2a test by test** (diff of the sorted lists is empty; tkinter, h5py, soundfile missing in this sandbox). Golden tests unchanged.
- **Other modes bit-exact:** the five D1b runs (`engine_modes_D1b.npz`) still equal with error 0.000e+00. **Quad with ambience off:** three runs (3D VBAP, 3D + plain + master gain 0.5, legacy panner) equal the D2a engine with error 0.000e+00 (`engine_quad_D2a.npz`).
- **Parity:** engine vs `render_quad_bed`, FX flat, below the limiter: 3.7e-8 (vbap, blocks 64 / 128 / 256) and 1.7e-7 to 2.2e-7 (legacy); limit 1e-5. With a master EQ boost: engine vs the same chain run offline on each reference channel: 3.0e-8. Twenty loud tracks: engine equals `render_quad_bed` followed by the linked limiter within 1e-5, and the gain is the same on all four channels (spread under 2e-4).
- **Benchmark (whole callback, 100 tracks = 95 static + 5 orbiting, block 256, sandbox, best of three medians):** 22.6 % of the block time with a flat rack, 31 to 33 % with compressor + reverb + EQ enabled on the master rack. Limit 50 %. `profile_callback.py --quad` (104 tracks, 2250 blocks) gave a median 29 % and no late block; single blocks reach 50 to 110 % of the block time in this shared sandbox (OS noise, 2 of 2250 blocks over twice the median), so the real PC needs the QA run (M47). Where the time goes: per-track position (`spatial_audio.evaluate`), reading tracks, not the renderer.
- **Mutation checks (each makes a test fail as it should):** per-channel limiting instead of the linked one (ratio test fails); ambience gain doubled (level test fails); master FX stage skipped (EQ test fails); declick switched off (click test fails: step 0.065 against the limit 0.026).
- **Ambience level:** at -6, -12 and -20 dB the RL / FL and RR / FR RMS ratio equals 10^(dB/20) within 3 % (zero trims, 1 kHz).

## Changed on purpose

- `test_parity_holds_with_twenty_tracks_and_look_ahead_enabled` now compares with `render_quad_bed` + `LinkedLimiter` (D2a compared with the per-channel `soft_limit`, which the quad path no longer uses).
- `test_switching_the_mode_off_takes_effect_on_the_next_block`: the declick tail may show on RL / RR during the first 5 ms; afterwards the stereo path runs on FL and FR only.
- The `[QUAD] ... on` log line no longer says "master FX are not applied yet".

## Known gaps (open)

- Nothing here touches a sound card or Tk. New QA row M47 (quad FX, loud passage, ambience, mode switch on the real PC); M46 still open.
- `quad_rear_ambience_db` has no control in the UI yet (settings file / the registry only). D3 adds the Quad levels strip; an ambience slider next to it is a small addition if you want one.
- Level sliders (CTK / Altec / Common) are still stored only: D3.
- Not in the quad bed (as in `render_quad_bed`): Doppler, air absorption, source physics, the room bus, head tracking, XTC, SOFA.
- A stateful track effect can see one look-ahead chunk twice at a switch (above); a rack edit that changes the reverb or delay length resets that chain's tail (same as the stereo master chains).
- "Record with output" still hears `0.5 * (FL + FR + RL + RR)` before master FX and gain.

## Start prompt for the next session (attach the latest project zip)

Use the D3 prompt in `HANDOFF_desk_quad_plan.md`. Notes for D3: apply the group gains after the bass fold and before the master FX (in `QuadMixer.render` / `_quad_output`, before the `fx` loop); read the three level keys once per block like `quad_rear_ambience_db` (not part of the renderer signature, so moving a slider never rebuilds the renderer); keep the rear gain exactly 1.0 at Common 0 / CTK 0 so the golden `engine_quad_D2a.npz` still passes (the Altec default is -4.8 dB, so the front gain is not 1.0: the golden cases must set `quad_level_altec_db` to 0 or be rewritten from the D2b engine with a note).
