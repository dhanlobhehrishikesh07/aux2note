# HANDOFF after Phase 7 + first real-PC tests (Live Looper Pro v2.0 plan)

Date: 2026-11-07
Status: **PARTIAL. v2.0 is a release candidate that has FAILED its main pass criterion on the real PC. Not released.**
User: beginner, Windows 10 (build 19041), Python 3.10, Realtek onboard audio. Give step-by-step commands.
Release zip: `live_looper_pro_v2_0_rc4.zip` (latest; 149 tests, includes profiler, experiment .bat files, faster reverb/compressor).

---

## 1. What was done (Phase 7, in the sandbox)

| Item | Result |
| --- | --- |
| Version 2.0 | New `version.py`. Window title, debug report use it. Project files get `app_version: "2.0"`. File format version stays 1, old files load. |
| `latency_lab.py` | Two literal `%%` heading prints fixed. |
| `tools/soak_test.py` (new) | 4 takes recorded/overdubbed, every effect on 4 tracks and the master bus. `--offline` (no sound card) and `--live` (WASAPI exclusive, default devices). Exit 0 = PASS (0 xruns AND 0 overruns). |
| `tools/profile_callback.py` (new, after the live fail) | Offline. Prints cost per 10 s window (creep), spikes and their spacing, cProfile top 12. `--nogc` switches garbage collection off. |
| `run_looper.bat` (new) | Checks Python 3.10+, installs libs if missing, MP3 lib optional, starts app. **Untested on the real PC.** |
| Docs | `README.md` rewritten, `CHANGELOG.md` v2.0 entry, `docs/QA_RESULTS.md` (sandbox part filled, real-PC part blank), `tests/test_phase7.py`. |
| `requirements.txt` | pytest removed (it is in `requirements-dev.txt`). |
| Not done | PyInstaller build (needs Windows). |

## 2. Tests and results

### 2.1 Automated tests

| Where | Command | Result |
| --- | --- | --- |
| Sandbox (Linux, Py 3.12, 1 shared core, no Tk) | `python -m pytest -q` | 140 passed, 5 skipped (Tk window tests) |
| **User PC** | `python -m unittest discover -s tests -t .` | **Ran 145 tests, OK, 0 skipped** (so the 5 Tk tests also pass) |
| User PC | `python -m pytest -q` | **pytest 9.2.0 crashed inside itself** (`AttributeError: 'NodeId' object has no attribute '_str_cache'` in `_pytest\nodeid.py`). Not a looper bug. Workaround: use `unittest`, or `pip install --force-reinstall "pytest<9"` (untested). |
| User PC | | Only cosmetic `ResourceWarning: unclosed file` lines from `tests/test_phase6.py` line 42 and `tests/test_phase7.py` (open() without close). To tidy. |

### 2.2 Offline soak in the sandbox (1 min, noisy, 1 shared core)

| Block | Avg CPU | Worst callback | Overruns |
| --- | --- | --- | --- |
| 64 | 44-66 % | 4.5-9.5 ms | 37-107 (3 runs) |
| 128 | 26 % | 4.9 ms | 12 |
| 256 | 20 % | 6.4 ms | 1 |

`dsp_bench` block 64: one chain = 8.1 % (EQ 2.2, comp 2.2, dist 0.3, delay 0.3, reverb 2.0). Garbage collection off did not remove the spikes in the sandbox.

### 2.3 LIVE soak on the user's PC (the real test) - **FAIL at every block size**

Scenario: WASAPI exclusive 48000 Hz, default devices, instrument on the blue jack, 4 takes then everything looping with all effects on.

| Block | Duration | Block time | Avg callback | Avg CPU | Peak CPU | Max callback | xruns | **Overruns** | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 64 | 10 min | 1.333 ms | 1.485 ms | **111.4 %** | 383.7 % | 5.12 ms | 0 | **103,103 of 365,081 (28 %)** | FAIL |
| 128 | 2 min | 2.667 ms | 2.261 ms | **84.8 %** | 253.9 % | 6.77 ms | 0 | **5,305 of 41,711 (13 %)** | FAIL |
| 256 | 2 min | 5.333 ms | 1.616 ms | **30.3 %** | 173.6 % | 9.26 ms | 0 | **338 of 22,222 (1.5 %, about 3 per second)** | FAIL |

Stream opened fine each time: `Trying exclusive 48000/N ... OK`, `Running: WASAPI EXCLUSIVE 48000 Hz / N` (Phase 1 ladder works on the real PC).

User report: during block 64 the instrument did not sound "exact", something was heard, and **a garbled sound rose and fell in specific periods** while the test ran.

### 2.4 What is NOT yet tested on the real PC

- Calibration (M4, RTT target <= 12 ms), overdub alignment (M5), save/load (M8), exports (M9), busy-device message (M10), debug report (M11), F12 test tone (M12), `run_looper.bat` (M13). Checklist is in `docs/QA_RESULTS.md`, all blank.
- `profile_callback.py` has not been run on the user's PC yet (script tested in the sandbox only).

## 3. Findings and what is still only a guess

**Facts (from the data):**
1. `xruns` stays 0 in exclusive mode even when the callback is late. **Use `overruns` as the real failure number.** The tools already do (verdict needs both 0).
2. The PC is about 2x slower per block than the sandbox (block 64 avg 1.49 ms live vs 0.58-0.88 ms sandbox).
3. Average callback time does not scale with block size: 1.49 ms (64), 2.26 ms (128), 1.62 ms (256). Fixed per-block overhead is large.
4. **The load creeps up over time** even after all 4 takes are done (block 256: 20 % -> 44 % between 0.3 and 1.8 min; block 128: 28 % -> 93 %). A steady loop should be flat.
5. Spikes of 5-9 ms (several times the median) occur at every block size, on the PC and in the sandbox.
6. Sandbox cProfile (20 s, block 128): the time is spread over many small Python calls: reverb 48 comb + 24 all-pass `process_chunk` calls per block (6 chains x 12 lines), `_circ_read`/`_circ_write` 585,000 calls each, compressor `_follow` the top single function (1.0 s of 8.2 s). Python call overhead looks dominant.
7. The master bus still runs **two** full EffectsChain objects (L and R). The soak is therefore about 6 chains.

**Hypotheses (NOT proven; the profile output from the PC decides):**
- H1: creep is caused by something that grows or slows over time (denormal floats in filter/reverb/delay state, a growing list or buffer, telemetry history, CPU throttling).
- H2: the periodic spikes are Python GC, Windows timer resolution (15.6 ms default) or thread scheduling.
- H3: the garble was dropouts from late blocks (consistent with 111 % CPU), not a broken input path. The soak plays heavily effected loops, not a clean live signal.

## 4. Next procedure (in this order)

**Step 1 - user runs the profiler on the PC** (2 min each, no sound card, no cables):
```
python tools\profile_callback.py --block 128 --minutes 2
python tools\profile_callback.py --block 128 --minutes 2 --nogc
```
User pastes both full outputs.

**Step 2 - read the output:**
- Section 1 flat or rising? Rising means look for H1 first (denormals, growth).
- Section 2 spike spacing regular? Does `--nogc` remove them? If yes, freeze or disable GC around the callback (`gc.freeze()` after setup, `gc.disable()` while mounted, collect on unmount). If no, try raising process priority and `timeBeginPeriod(1)` through ctypes on Windows, and test.
- Section 3 top functions: confirms where to cut.

**Step 3 - fix session (Phase 7c, risk High because it touches DSP):**
1. Fix the creep first if Step 2 finds a cause (for example flush tiny values to zero in feedback paths).
2. Merge the master bus L/R chains into one stateful 2-row chain, or run one chain on a mixed approach; skip disabled stages cheaply (guide Phase 3 item 4, never done).
3. Vectorize reverb across all comb lines (one 2-D array per bank instead of 8 separate Python calls), same for the 4 all-pass lines; reduce `_circ_read/_circ_write` calls.
4. Compressor `_follow`: reduce per-call overhead (guide allows block-rate envelope; optional `numba` extra, never required).
5. Keep every existing test green. DSP changes must pass `tests/test_phase3.py` (golden and reference comparison, tolerance below -60 dBFS), state-continuity (1 block of 4096 = 64 blocks of 64) and no NaN/inf.
6. Re-measure with `profile_callback.py` in the sandbox, then the user re-runs the live soak.

**Step 4 - pass criteria still to meet (guide section 7.3):** live soak 10 min with **0 overruns** at block 64, or a documented safe block size (and a lower default block in AUTO); measured RTT <= 12 ms; all tests green. If block 64 cannot be reached, decide with the user: ship block 128/256 as AUTO default and document it, and say the effect count per track that is safe.

**Step 5 - finish Phase 7:** user completes M1-M13 in `docs/QA_RESULTS.md` (cables: green-to-blue for calibration M4, instrument on blue for M3/M5), set status DONE, rebuild zip, bump CHANGELOG.

**Do not** mark v2.0 DONE and do not claim the soak passed.

## 5. Decisions and notes

- File format version stays 1; `app_version` is informational.
- AUTO (WASAPI exclusive 48000/64) may need to change to a safer default after the fix session; that is a decision to take with the user once real numbers exist.
- Interim advice already given to the user: for real use today, block 256 with only a few effects on (30 % average at full load, but about 3 late blocks per second when everything is on, so occasional crackle).
- The soak test is a worst case (4 tracks, every effect, master FX on). Realistic use may be lighter, but the guide's criterion is this scenario.
- Do not trust sandbox timing for pass/fail; only the user's PC counts.

## 6. What to attach to the next Claude session

**Attach these (minimum):**
1. `live_looper_pro_v2_0.zip` (latest; contains all code, tests, tools, docs). If only single files are wanted: `audio_engine.py`, `effects.py`, `track.py`, `telemetry.py`, `tools/soak_test.py`, `tools/profile_callback.py`, `tests/test_phase3.py`, `tests/reference_dsp.py`, `tests/golden/baseline_dsp.npz`, `docs/QA_RESULTS.md`.
2. This file, `HANDOFF_phase7b_live_soak.md`.
3. `Live_Looper_Pro_v2_0_Developer_Guide___Phase_Plan.md` (the session should read only sections 1-3 and Phase 3 and Phase 7).
4. **The two `profile_callback.py` outputs** from the user's PC (paste into the message as text), plus the three live soak result blocks above if they are not already in this file.

**Paste this start message:**

> I am continuing the Live Looper Pro v2.0 plan. This session is **Phase 7c: performance fix**. I attach: the latest project zip, `HANDOFF_phase7b_live_soak.md`, and the Developer Guide. Read the handoff first, then only sections 1-3 and the Phase 3 and Phase 7 sections of the guide. The live soak failed on my PC at blocks 64, 128 and 256 (numbers in the handoff). Below are the outputs of `tools\profile_callback.py` (with and without `--nogc`). Do only the performance fix described in handoff section 4, step 3. Beginner user on Windows 10, Python 3.10, give step-by-step commands. Run the tests you can, show the exact files you changed, and tell me what to run on my PC.
>
> [paste both profile outputs here]

**Rules for that session (from guide section 6):** run the tests before and after; full replacement files for small files; stop at the last green test if room runs out and write `HANDOFF_phase7c.md` in the same template (Status, Files changed, New files, Tests, GUI checks, Known issues, Decisions, Next phase needs, Tokens used).

## 7. Handoff template fields (summary)

```
Status: PARTIAL (release candidate failed live soak; performance fix pending)
Files changed this stage: version.py (new), app.py, debug_log.py, project_io.py, latency_lab.py, requirements.txt, README.md, CHANGELOG.md
New files: tools/soak_test.py, tools/profile_callback.py, run_looper.bat, docs/QA_RESULTS.md, tests/test_phase7.py, HANDOFF_phase7.md, this file
Tests: sandbox 140 passed / 5 skipped; user PC unittest 145 OK, 0 skipped; pytest 9.2.0 broken on user PC
GUI checks the user must do on the PC: M1-M13 (not done yet)
Known issues: live soak FAIL at 64/128/256; load creeps up over time; periodic spikes; master bus has two chains; pytest 9.2 crash; ResourceWarnings in two test files; run_looper.bat untested
Decisions made: see section 5
Next phase needs: files in section 6
Tokens used: about 150k in this thread (estimate)
```

---

## UPDATE (after the profiler ran on the user's PC)

Files: `logs\profile_128.txt` (GC on) and `logs\profile_128_nogc.txt` (GC off), offline, block 128, 2 min, 4 tracks + master, all effects.

| Result | GC on | GC off |
| --- | --- | --- |
| Avg callback after all 4 takes (30 s+) | 1.11 ms (42 % of 2.67 ms) | 1.14 ms |
| Max callback | 1.14-2.10 ms | 0.95-1.90 ms |
| Late blocks | 0 of 45,000 | 0 of 45,000 |
| Spikes > 2x median | 0 | 0 |

Conclusions (facts):
- Offline, on the user's PC, the callback is steady and fast at block 128. GC is NOT the cause (H2 partly ruled out).
- The "creep" in the profile (0.59 -> 1.12 ms in the first 30 s, then flat) is just the 4 takes being added one by one. It is NOT a leak (H1 growth/denormals ruled out for the offline path).
- The LIVE soak at block 128 averaged 2.26 ms (2x the offline 1.11 ms), peaked at 6.8 ms, and its CPU % swung 28 -> 87 -> 41 -> 70 over 2 min. So the extra cost and the spikes appear only when the real sound card drives the callback.
- cProfile (PC): top costs are compressor `_follow` (effects.py:371, 1.6 s of 11.3 s), reverb comb `process_chunk` (215, 360,000 calls) and all-pass `process_chunk` (230, 180,000 calls), reverb/delay `_circ_read/_circ_write` (585,000 calls each), `Track.get_samples` (30,000 calls). Python call overhead dominates; compute is real (about 42 % at block 128, with no tuning).

New hypotheses for the live-only slowdown (UNPROVEN, being tested):
- L1: CPU clock drops between callback bursts (Windows Balanced power plan). Test: set power plan High performance, re-run baseline.
- L2: Python thread switch interval (default 5 ms) delays the callback thread when another thread holds the GIL; worst callbacks 5.1 / 6.8 / 9.3 ms are near 5 ms. Test: `--switch-interval 0.0005`.
- L3: Windows timer resolution / process priority. Test: `--timer1`, `--priority high`.

New tooling: `tools/soak_test.py` live options `--switch-interval S`, `--priority high`, `--timer1`; `run_experiments.bat` (offline block 64 profile, then 5 live 1-minute runs at block 128: baseline, switch-interval, priority, timer, all three; outputs `logs\exp_*.txt`). Tests: 146 (unittest OK).

Next step for the user: close sound apps, set Windows volume low, run `run_experiments.bat` (about 7 min), then switch the Windows power plan to High performance and run `run_soak.bat 128 1` once more; send all `logs\exp_*.txt` plus the second baseline.
Next step for the developer after that: (a) whichever tuning wins gets built into the app (call it when MOUNT succeeds, undo on UNMOUNT); (b) still reduce compute: merge master L/R chains, vectorize reverb banks, cheaper compressor `_follow`, fewer `get_samples` calls (cuts the 42 % at block 128 regardless of tuning); (c) re-run the live soak at 64 and 128 for 10 min.

---

## UPDATE 2 (round-1 live experiments, then rc4)

Live, block 128, 1 min, all effects (avg_ms / max_ms / CPU % / overruns):
baseline 1.594 / 6.71 / 59.8 / 2630; switch-interval 0.0005: 1.959 / 6.29 / 73.4 / 2780; priority HIGH: 1.589 / 6.78 / 59.6 / 2819 (**priority did NOT apply: bug, now fixed**); timer 1 ms: 2.333 / 6.27 / 87.5 / 2323; all three: 2.006 / 6.38 / 75.2 / 2115.
Conclusion: no tuning knob gives a clear gain (differences look like noise). L2 (switch interval) and L3 (timer) not supported by the data; priority untested (bug). Overruns grow as takes are added (61 -> 426 -> 1479 -> 2630 over the minute), so the load scales with the number of playing tracks. Worst callback about 6.3-6.8 ms in every run.
Still missing: `logs\exp_offline64.txt`, and the run with the Windows power plan on High performance (L1 untested).

rc4 changes: reverb loop restructure (identical output, golden tests pass), compressor REFINE 2 -> 1 (error below -99 dBFS), `--fx none|typical|all`, `run_experiments2.bat`, priority fix. Sandbox: dsp_bench block 128 chain 4.5 % -> 4.1 %; all-effects offline soak about 15 % less CPU.
Next for the user: run `run_experiments2.bat` (5 live 1-min runs: block 64 none / typical, block 128 typical / all / all+priority) and paste the SUMMARY. How to read it: block 64 with `none` showing overruns means the problem is the live engine path, not the DSP; `typical` passing at 64 or 128 gives a documented safe setup; `all` still failing at 128 means the DSP needs the bigger redesign.
Bigger options if still needed (not done): render-ahead thread (track effects pre-rendered in large blocks, callback only mixes; adds 50-100 ms to effect-parameter response, risk: GIL contention, seek/loop/solo logic), batching master L/R into one 2-row chain, vectorizing the 4 combs into one 2-D operation.

---

## UPDATE 3 (offline block-64 profile from the user's PC, rc3 code)

`exp_offline64.txt`: offline, block 64 (1.33 ms), 1 min, 4 tracks + master, all effects ON, rc3 code (before the rc4 speed-ups).
- After all takes (30 s+): avg 0.86 ms per block = **about 65 % of the block time**, flat, 0 spikes (> 2x median), max 1.39 ms, 2 late blocks of 45,000.
- cProfile top (20 s): compressor `_follow` (effects.py:371) 2.99 s tottime / 4.97 s cum of 17.9 s total; compressor `process` 1.6 s; reverb comb/all-pass `process_chunk` 1.1 + 0.8 s tottime; reverb `process` 1.0 s; `_circ_read/_circ_write` 630,000 calls each; `Track.get_samples` 60,000 calls (0.63 s).
- Meaning: at block 64 with every effect on, the pure compute already uses about 65 % of the budget, so almost any extra slowdown makes blocks late. Live at block 64 averaged 1.485 ms vs about 0.86 ms offline for the same work: the live path is about 1.7x slower and also spiky (max 5.1 ms vs 1.4 ms offline). Cause still unknown (L1 CPU clock / power plan untested; engine-only path untested live).
- rc4 should lower this (reverb about 29 % cheaper, compressor about 20 % faster in sandbox), not yet measured on the PC.

## CURRENT OPEN QUESTIONS (in order)

1. Does the live engine alone (no effects) show late blocks? -> `run_experiments2.bat` step 1 (block 64, `--fx none`).
2. Does a realistic setup pass? -> steps 2-3 (`--fx typical` at blocks 64 and 128).
3. Do all effects pass at 128 with the rc4 speed-ups, with priority HIGH now working? -> steps 4-5.
4. Does the Windows High performance power plan change anything? -> `run_soak.bat 128 1` after switching the plan (L1).

Decision table after the user pastes the SUMMARY:
- `none` at 64 has overruns: the cost is in the live callback path (audio_engine `_callback`, get_samples, telemetry, GIL/stream handling), investigate that before more DSP work.
- `none` clean, `typical` passes at 64: document "typical effects at block 64" as the v2.0 safe setup, set AUTO accordingly, finish the manual checklist, release.
- `typical` passes only at 128: document block 128 for typical use; AUTO default becomes 128.
- `all` fails at 128 even after rc4: do the bigger redesign (see below) only if the user needs all effects on many tracks; otherwise document the limit.
- Priority HIGH helps: build it into the app (set on MOUNT, restore on UNMOUNT, Windows only, safe fallback).

Bigger redesign options (NOT done; risk High): (a) render-ahead thread so track effects are rendered in large blocks and the callback only mixes (adds 50-100 ms to effect-parameter response; risks: GIL contention, seek/loop/solo logic); (b) one 2-row master chain instead of two (L and R); (c) vectorize the 4 reverb combs into one 2-D operation; (d) cheaper compressor envelope; (e) fewer `get_samples` calls.

## FILES CHANGED IN rc2 -> rc4 (for the developer)

- `effects.py`: `Reverb.process` stage-by-stage (new `_comb_chunk`, `_AllPass.process_all`), `Compressor.REFINE` 2 -> 1.
- `tools/soak_test.py`: `--fx none|typical|all` (everything starts OFF; the track EQ and master EQ are ON by default in the engine), `--switch-interval`, `--priority high` (ctypes types fixed), `--timer1`.
- New: `tools/profile_callback.py`, `run_diagnostics.bat`, `run_soak.bat`, `run_experiments.bat`, `run_experiments2.bat`, `docs/Live_Looper_Pro_v2_0_Developer_Guide___Phase_Plan.md`.
- Tests: 149 (unittest OK, sandbox 5 skipped for Tk; on the user PC all ran). pytest 9.2.0 crashes on the user PC, use `python -m unittest discover -s tests -t .`.

## NEXT SESSION: WHAT TO ATTACH AND SAY (updated)

Attach: `live_looper_pro_v2_0_rc4.zip`, this file, the Developer Guide `.md`, and paste the text SUMMARY from `run_experiments2.bat` (plus the `run_soak.bat 128 1` result under High performance power plan if done). Single files if needed: `audio_engine.py`, `effects.py`, `track.py`, `telemetry.py`, `tools/soak_test.py`, `tools/profile_callback.py`, `tests/test_phase3.py`, `tests/reference_dsp.py`, `tests/golden/baseline_dsp.npz`, `docs/QA_RESULTS.md`.

Start message:

> I am continuing the Live Looper Pro v2.0 plan. Stage: **Phase 7c, performance**. I attach the latest project zip (rc4), `HANDOFF_phase7b_live_soak.md` and the Developer Guide. Read the handoff first (especially UPDATE 2, UPDATE 3 and the decision table), then only sections 1-3 and the Phase 3 and Phase 7 sections of the guide. Below is the SUMMARY from `run_experiments2.bat`. Use the decision table to choose the next work, change only what the results justify, run the tests before and after, and give beginner-friendly Windows steps. Do not mark v2.0 done until the live soak passes at a documented block size and the manual checklist M1-M13 is filled in.
>
> [paste SUMMARY here]
