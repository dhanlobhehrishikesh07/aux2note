# Handoff: Desk Quad Phase E (phone calibration tool)

Date: 18 Dec 2026. Based on: Phase D3 (`HANDOFF_desk_quad_phaseD3.md`). Next: Phase F (docs and release).
Plan: `DESK_QUAD_PLAN.md` (section 7, Phase E). Work board: `HANDOFF_desk_quad_plan.md`.

## Real-PC facts you gave at the start of this session (recorded in QA_RESULTS)

`run_speaker_test.bat T1`: beeps FL 1, FR 2, RR 3, RL 4 come from the right physical speakers with the default Casio orientation `back_panel_to_listener`, output columns (0, 1, 2, 3). So four channels reach the hardware, the quad order is right and the orientation question is answered (the setting stays changeable). Windows quad setup and the Casio AC adapter / auto power off were also reported done. No bug fix was needed first.

## What was built

| File | Change |
|---|---|
| `tools/speaker_probe.py` (new) | Delay probe, level probe, analysis, layout writer, command line, `selftest`. |
| `run_speaker_probe.bat` (new) | Same arguments as the tool, like `run_speaker_test.bat`. |
| `spatial_params.py` | New registry group `Speaker Probe`: `spk_probe_level_dbfs` (-20), `spk_probe_rounds` (8), `spk_probe_period_s` (1.0), `spk_probe_sweep_lo_hz` (600), `spk_probe_sweep_hi_hz` (8000), `spk_probe_sweep_ms` (20), `spk_probe_level_hold_s` (4), `spk_probe_level_passes` (2). The level probe also uses the existing `spk_test_noise_lo_hz` / `_hi_hz`. Each has min, max, description and a maths note. |
| `tests/test_speaker_probe.py` (new) | 54 tests, synthetic recordings only. |
| docs | `QA_RESULTS.md` (M34, M35, M36, M44 filled from your report; M38 reworded; new M49, M50), `CHANGELOG.md`, plan, work board, README section 11. |

No audio engine, renderer, Tk or golden file was touched.

## How it works

**Delay mode.** `play --mode delay` plays through the same `OutputRouter` as the engine: a start marker (the same 20 ms sweep twice, 0.4 s apart, from all four speakers), then 4 x rounds sweeps, one speaker at a time, in the order FL FR RL RR FL FR ..., 1.000 s apart (35 s at the defaults). `analyze` finds every sweep with a matched filter (peak interpolated to a fraction of a sample), uses the marker to know which sweep is which, and fits `t = a + (1 + eps) * n * period + tau_k`. `a` (phone start offset plus sound-card latency) cancels because only differences between speakers are used. `eps` (phone clock vs sound card) is fitted, so clock drift cancels. Output: `tau_k` (arrival at the phone, mean 0) and `delay_ms_k = max(tau) - tau_k` (never negative, the slowest speaker gets 0).

**Level mode.** `play --mode level` plays the marker, then pink noise (200 Hz - 8 kHz, the Speaker Test band) on FL, FR, RL, RR in turn, twice. `analyze` band-passes the recording, measures each speaker inside its segment (first and last 0.4 s skipped), subtracts the room-noise floor in power, and suggests the sliders: the louder pair is lowered, the weaker pair stays at 0 dB, nothing above 0, Common unchanged.

**Writing.** `analyze ... --layout FILE` (a layout saved from the Layout tab, with FL FR RL RR) sets `delay_ms` of those four speakers (delay mode) or `quad_level_altec_db` / `quad_level_ctk_db` in `params` (level mode, through the registry so ranges clamp), keeps every other key, adds a `speaker_probe` block (date, numbers), and keeps a timestamped `.bak` copy of the old file. `--dry-run` writes nothing. A delay spread above 10 ms is not written without `--force` (almost surely a wrong detection).

**Verify.** `play --mode delay --apply-layout FILE` delays each speaker by the layout's `delay_ms` with the live renderer's own Lagrange-3 taps. Record it and analyze again: the four arrivals should now agree (spread under 0.1 ms). This is the "then confirm with the probe tool" of plan test T5.

## Decisions (please veto what you do not like)

1. **Round-robin train and a sweep instead of the plan's "click train per speaker" (plan change 4).** If one speaker plays all its clicks and then the next speaker does, a phone clock that is 100 ppm fast looks exactly like a delay between speakers (0.4 ms over 4 s). Round-robin lets a least-squares fit tell them apart. The 1 ms click became a 20 ms sweep because the matched filter turns its energy into a sharp peak: same timing precision, far better against room noise and a quiet Casio. Both are settings (`spk_probe_*`).
2. **The written delays REPLACE the geometry delays.** The probe plays with no delay, so the measured `tau_k` already contain the distance differences and any latency inside the Casio. The report also shows the difference to what the geometry predicts ("off" column): a large value for RL / RR is Casio latency or a speaker that is not where the layout says.
3. **Level mode ignores the layout's `gain_db` distance trims** (plan section 13: the group gains and the distance trims are separate). It makes the raw acoustic levels equal with the sliders.
4. **Only the layout JSON is written.** Nothing reaches the running app until you load the file (Layout tab, load layout). The project file picks it up from the scene when you save the project.
5. **Eight settings added to the registry** (group `Speaker Probe`) because the rule says every number that affects sound is a registry setting. `--set key=value` overrides them (validated by the registry); play and analyze must use the same values.

## Important: what overwrites the probed delays (read before M49)

Loading a layout file does NOT touch delays. These Layout tab actions DO rewrite `delay_ms` (and `gain_db`) from the geometry: choosing a preset, the Auto-align button, editing a Desk Quad geometry field, and "Load measurements...". After any of them, load the probed layout file again (or run the probe again). The tool does not guard against this; a "keep probed delays" lock in the Layout tab would be a separate UI change (not built).

## What you do on the real PC (QA M49, M50)

1. Layout tab: preset Desk Quad: Rectangle, save the layout to a file (for example `my_layout.json`). Close or unmount the audio engine (the tool opens its own 4-channel stream).
2. Phone: put it at the listening spot (between your ears, microphone toward the screen), turn off noise suppression / auto gain if the recorder has such a switch, record as WAV (m4a / mp3 are not read; export or convert with Audacity). Start recording, wait 2 s.
3. `run_speaker_probe.bat play --mode delay` (add `--device N` as for the speaker test). About 35 s. Stop the recording 2 s after it ends.
4. Copy the WAV to the PC, `run_speaker_probe.bat analyze recording.wav --mode delay --layout my_layout.json`. Read the table: scatter under 0.1 ms and no warnings is a good run.
5. Load `my_layout.json` in the Layout tab. Verify: `run_speaker_probe.bat play --mode delay --apply-layout my_layout.json`, record, `analyze ... --dry-run`: spread under 0.1 ms.
6. Level mode: the same with `--mode level` (about 50 s). Compare the suggestion with T4 / T10 by ear.
7. If analysis says it cannot find the start marker: start the recording BEFORE the probe, keep the phone still, check that all four speakers play (T1), raise `--set spk_probe_level_dbfs=-14`.
8. No phone handy: `python tools\speaker_probe.py selftest` runs a synthetic check.

## Results

- **`tests/test_speaker_probe.py`:** 54 tests, all pass (about 22 s). Signals: one speaker per sweep, marker on all four, RMS level within 0.05 dB (peak capped at 0.99), in band. Delay: 0.5 / 1 / 3 ms recovered to better than 0.02 ms (asked: 0.1 ms) at default settings; each speaker in turn made slow; phone at 44.1 / 48 / 16 kHz with -300 ... +250 ppm drift and a late start; noise down to 0 dB SNR; Casio 14 dB quieter than the Altec; reflections 3 dB louder than the direct sound, different for each speaker, 3 - 9 ms later; clicks of noise before the marker; non-default settings; a lost sweep counted for the right speaker. Failures give a clear message: silent speaker named, recording started late, silence, noise only, spread above 10 ms. Level: relative levels within 0.3 dB, slider suggestions (weaker pair 0 dB, never above 0, clamped, equalise the pairs), pair imbalance warning, loud room, drowned speaker, truncated recording. Layout: round trip through `spatial_layout.load_layout_json`, other keys and speakers untouched, backup, no negative delay, refusals, registry clamping. Verify: applied delay accurate to 0.05 sample, second probe shows spread under 0.1 ms. Command line on real WAV files (16 bit and float), `--dry-run`, `--force`, `--set` validation, `play --dry-run`, router orientation swap, `selftest`.
- **Mutation checks (each makes a test fail):** fit without the clock term, strongest instead of earliest peak, sweeps mapped to the wrong speaker, report counts for the wrong speaker, inverted delay sign, level suggestion raising the weak pair, delays written to the wrong speaker, outliers never removed. One real bug was found by the tests while building: removing all large residuals at once threw away the good sweeps of the speaker the bad peak had dragged along; now the worst point is removed one at a time.
- **Full run in this sandbox (Python 3.12, tkinter, soundfile and h5py installed, Xvfb):** 1048 tests (994 + 54 new), 1 failure: `test_phase9_audio_tab ... test_panel_public_names_still_exist` (the audio panel returns `out_channels` since Phase C), the same as D3. Not fixed (outside Phase E). Golden tests (stereo, legacy, D1b modes, D2a quad) bit-exact. One run also showed `test_phase2 ... NoLockInCallback.test_ui_calls_during_10000_blocks` failing once under load; it passed on the first run, 3 of 3 alone and on the rerun, so it is timing-flaky, not caused by Phase E (no engine code changed).

## Known gaps (open)

- **Never used with a real phone or the real speakers.** Phone microphone response, Bluetooth / USB audio latency jitter, room echoes and the Casio's electronics are only modelled by the synthetic recordings. QA M49, M50.
- The tool measures the arrival time of a 600 Hz - 8 kHz sweep. The Altec's 150 Hz crossover to its sub and the Casio's low-frequency roll-off can differ in group delay at low frequencies; the probe cannot see that.
- Level mode measures band-passed noise at one phone position; it does not know the speakers' directivity. Use T4 / T10 by ear to confirm.
- No lock that protects probed delays from the Layout tab's auto-alignment (see above).
- Still open from D3 and earlier: M46, M47, M48 (quad playback, master FX, sliders), M43 / M45 (Layout tab and Output channels drop-down on a real screen), the optional Speaker test panel (QA M41), the unfixed `test_panel_public_names_still_exist`, level defaults (Common 0, Altec -4.8, CTK 0) are estimates.

## Start prompt for the next session (attach the latest project zip)

Use the F prompt in `HANDOFF_desk_quad_plan.md`. Say first whether you want `test_panel_public_names_still_exist` fixed in Phase F (it is a one-line test update) and paste the results of M46 - M50 if you have them.
