# HANDOFF after Phase 7c (power plan found, safe block chosen, rc6)

Date: 2026-11-07
Status: **PARTIAL. rc6 is a release candidate. Performance is solved with documented safe settings. The manual checklist M1-M13 is NOT done (only M4). v2.0 is NOT released.**
User: beginner, Windows 10 (build 19041), Python 3.10, Realtek onboard audio. Give step-by-step commands.
Release zip: `live_looper_pro_v2_0_rc6.zip` (latest; rc5 had the AUTO device bug below).

---

## 1. What was found (facts, measured on the user's PC)

**Root cause of the live-only dropouts: the Windows Balanced power plan.** With High performance the same rc4 code passes.

Balanced vs High performance, 1-minute runs (late blocks = `overruns`; `xruns` stays 0 in exclusive mode):

| Run | Balanced | High performance |
| --- | --- | --- |
| block 64, no effects | 0 | 0 |
| block 64, typical effects | 395 | 0 |
| block 128, typical effects | 0 | 0 |
| block 128, all effects | 843 | 0 |
| block 128, all effects, priority HIGH | 937 | 0 |

10-minute live soaks, High performance, 4 takes, WASAPI exclusive 48000 Hz:

| Block | Effects | Avg CPU | Max callback | Late blocks | Verdict |
| --- | --- | --- | --- | --- | --- |
| 64 | all | 55.1 % | 2.51 ms | 9 of 450,018 | FAIL (rare) |
| 128 | all | 32.6 % | 3.21 ms | 6 of 225,025 | FAIL (rare) |
| 128 | all, 2nd run | 31.8 % | 3.19 ms | 7 of 225,006 | FAIL (rare) |
| 128 | typical | 13.6 % | 0.81 ms | 0 of 225,023 | PASS |
| 256 | all | 21.1 % | 3.70 ms | 0 of 112,513 | PASS |
| 256 | all, 2nd run | 19.6 % | 1.81 ms | 0 of 112,511 | PASS |

Typical effects = EQ + compressor on every track, reverb on one track, EQ on the master (see `tools/soak_test.py`).

Latency (CALIBRATE LATENCY, cable green jack to blue jack, M4):

| Block | Round trip | Jitter | Level | Bursts |
| --- | --- | --- | --- | --- |
| 128 | 9.60 ms (461 samples) | 0.00 ms | -8.6 dBFS | 6 of 6 |
| 256 | 12.29 ms (590 samples) | 0.00 ms | -8.4 dBFS | 6 of 6 |
| 64 | not measured | | | |

Target is RTT <= 12 ms: met at 128, missed by 0.29 ms at 256.

Other facts:
- Process priority HIGH, switch interval and 1 ms timer gave no measurable gain. Not built into the app.
- Load is flat over 10 minutes (no leak, no creep). Late blocks at 64/128 come in small bursts at random times.
- On the user PC: `python -m unittest discover -s tests -t .` gives **156 tests OK, 0 skipped**. pytest 9.2 crashes on that PC (not a looper bug); always use unittest.

**Guesses, not proven:** the rare late blocks are ~3 ms stalls from Windows background activity; block 64 with typical effects over 10 minutes should pass (only a 1-minute run is clean).

## 2. What was done in rc5

| Item | Result |
| --- | --- |
| AUTO and default block | 128 (was 64). `settings_store.auto_choice()`, `DEFAULT_SETTINGS`, panel default and AUTO log line. Old `settings.json` keeps its block until AUTO is pressed. `StreamConfig` dataclass default (`stream_config.DEFAULT_BLOCK`) is still 64 on purpose (low-level default). |
| `power_plan.py` (new) | Reads `powercfg /getactivescheme` (Windows only, 3 s timeout). `warning_for()` returns a text only for Balanced and Power saver. Never changes the plan. |
| `app.py` | After a successful MOUNT: logs the WARN line from `power_plan` if the plan is slow. |
| `debug_log.py` | Debug report has a `Power plan:` line in VERSIONS. |
| README | New "Windows power plan and block size" section with the measured table, `--fx typical` command, updated troubleshooting and limitations. |
| CHANGELOG | v2.0-rc5 entry. |
| `docs/QA_RESULTS.md` | Section 3 soak table and M4 filled with real numbers; pass criteria updated. M1-M3 and M5-M13 are still blank. |
| Tests | New `tests/test_phase7c.py`. `test_phase4b.py` updated (AUTO now 128; the 2 Tk tests were missed in the sandbox because Tk is not installed there, they failed on the PC and were fixed). 156 tests. |
| Not changed | DSP code and effect behaviour. |

## 2b. Bug found at M2 and fixed in rc6

- Symptom (M2, rc5): AUTO then MOUNT failed in every mode with `Invalid sample rate [PaErrorCode -9997]`, while `tools\soak_test.py --live --block 128` mounted fine on the same PC.
- Cause: a USB webcam microphone (ZQ-1080RL HD Camera, WASAPI, 16000 Hz) is now in the device list (device count 15 -> 19, four new entries, one per driver). AUTO preselected the first WASAPI input, which is now the webcam mic. The default-device flags only knew the MME default and the name match failed because MME truncates names to 31 characters. The soak tool uses the WASAPI host API's own default devices, so it was not affected.
- Fix: `settings_store.default_device_ids()` (default of every host API) used by `AudioEngine.probe_all_devices()`; `preferred_index()` also matches MME-shortened names. 5 new regression tests (161 total, sandbox OK).
- **Not yet verified on the real PC**: after installing rc6, AUTO must pick WASAPI Line In and WASAPI Speakers and MOUNT must work with the webcam still plugged in.
- Workaround in rc5: choose the WASAPI "Line In (Realtek High Definition Audio)" input and the WASAPI "Speakers (Realtek High Definition Audio)" output by hand, or unplug the webcam.
- Checklist finding for M10: a failed mount shows a message box and a CRIT log line and does not crash, but the text says "Invalid sample rate", not "device busy", so it is only partly clear. Record as a note, not a clean pass.

## 3. Not tested / not verified

- `power_plan.get_active_scheme()` on real Windows: the text parsing is unit-tested, the actual `powercfg` call has not been seen working. Check at M2: with High performance there must be no power-plan warning; with Balanced there must be one.
- Manual checklist M1-M3, M5-M13 (below).
- RTT at block 64; 10-minute typical-effects soak at block 64.
- `run_looper.bat` (M13) on the real PC.
- PyInstaller build (needs Windows).

## 4. Manual checklist status (docs/QA_RESULTS.md section 4)

Wiring: instrument on the **blue jack** for M3 and M5; **green-to-blue cable only for M4** (done). Windows power plan must be High performance. Volume low.

| Step | What | Status |
| --- | --- | --- |
| M1 | `run_looper.bat`, title "Live Looper Pro 2.0", Debug Center shows devices, no errors | **PASS** (rc5, 2026-11-07: 19 devices listed, no errors) |
| M2 | AUTO then MOUNT: `WASAPI EXCL 48000/128`, `Trying exclusive 48000/128 ... OK`, no power-plan warning on High performance | FAILED on rc5 (webcam mic picked, see 2b); retest on rc6 |
| M3 | INPUT LOOPBACK on: hear yourself, no noticeable delay, IN meter moves | TODO |
| M4 | CALIBRATE LATENCY | **DONE** (128: 9.60 ms; 256: 12.29 ms) |
| M5 | Record a loop, overdub a second track: lined up, no gap or flam | TODO |
| M6 | All effects on 4 tracks: LOAD graph green, xruns 0 | TODO |
| M7 | Drag reverb size slider while playing: no click, tail not cut | TODO |
| M8 | Save, close, open, load: same audio, effects, audio settings | TODO |
| M9 | Export WAV and MP3: files play and match | TODO |
| M10 | Start another sound app while mounted: clear "device busy" message, no crash | TODO |
| M11 | COPY DEBUG REPORT into Notepad: sections VERSIONS, SETTINGS, ENGINE, TELEMETRY, CALIBRATION, DEVICES, LAST 100 LOG LINES; has the `Power plan:` line | TODO |
| M12 | F12, START Sine at low volume: quiet tone, STOP ends it | TODO |
| M13 | Double-click `run_looper.bat`: app opens; clear message if Python is missing | TODO |

## 5. Decisions and notes

- Safe block size on the test PC: **128 for typical use, 256 with every effect on every track.** AUTO = 128 (RTT 9.6 ms, 0 late blocks at typical effects in 10 min). Block 256 is documented as the "guaranteed clean" option (RTT 12.3 ms).
- The 12 ms RTT goal is met only at 128 and below; the all-effects zero-click goal is met only at 256. This trade-off is documented, not hidden. If the user wants both, the optional DSP work below is the way.
- The app only warns about the power plan. It never changes it.
- File format version stays 1; `app_version` is "2.0".
- Do not mark v2.0 DONE until M1-M3 and M5-M13 are ticked, the status line is changed, and the release decision line in QA_RESULTS is filled.

## 6. Next procedure (in this order)

1. User does M1-M3 together (see section 4), sends a screenshot and answers: hear yourself with no delay? crackles? red lines in the Log? Power-plan warning absent on High performance?
2. M2 extra check: switch Windows to Balanced, UNMOUNT, MOUNT, expect the WARN line; switch back to High performance.
3. M5-M7 (record, overdub, effects, reverb slider), then M8-M9 (save/load, exports), then M10-M13.
4. After each group, update `docs/QA_RESULTS.md` section 4 with Pass? and Notes.
5. Optional, only if the user wants zero clicks with all effects at block 128 or 64: merge the master L/R chains into one 2-row chain, vectorize the 4 reverb combs, cheaper compressor `_follow`, fewer `Track.get_samples` calls. Risk High (touches DSP; keep `tests/test_phase3.py` golden tests green, state continuity 1x4096 = 64x64, no NaN/inf). Then re-run `run_soak.bat 128 10`.
6. Optional: measure RTT at block 64 and run a 10-minute typical soak at 64 (`python tools\soak_test.py --live --minutes 10 --block 64 --fx typical`).
7. Finish: set QA status to DONE, fill the release decision, rebuild the zip, bump CHANGELOG (v2.0 final), remove "rc" from the zip name.

## 7. Commands the user needs

```
python -m unittest discover -s tests -t .
run_soak.bat 128 10
python tools\soak_test.py --live --minutes 10 --block 128 --fx typical
```
Close the looper window (UNMOUNT) before any soak test: exclusive mode blocks the sound card. Remove the green-to-blue cable for soak tests.

## 8. What to attach to the next Claude session

1. `live_looper_pro_v2_0_rc6.zip` (all code, tests, tools, docs including the Developer Guide).
2. This file, `HANDOFF_phase7c.md`.
3. `docs/MANUAL_TEST_GUIDE.md` is inside the zip: step-by-step instructions, expected results and what to send for every checklist step.
4. The screenshots or text of the checklist steps done so far.

**Start message to paste:**

> I am continuing the Live Looper Pro v2.0 plan. Stage: **Phase 7 final QA (manual checklist)**. I attach the latest zip (rc6) and `HANDOFF_phase7c.md`. Read the handoff first (sections 1, 4, 5, 6). Performance is solved: High performance power plan, AUTO = block 128, block 256 for all effects. I am now on the manual checklist. Give me one group of steps at a time, beginner-friendly for Windows 10, and tell me exactly what to send back. Update `docs/QA_RESULTS.md` section 4 with my results, rebuild the zip each time you change something, and give me a handoff and a zip at the end. Do not mark v2.0 done until M1-M13 are ticked.
>
> Results so far: [paste what you did, e.g. "M1-M3 done, screenshot attached"]

**Rules from the guide:** run the tests before and after changes; full replacement files for small files; the user's PC is the only place that counts for timing and Tk tests (the sandbox has no Tk, so Tk tests are skipped there).

## 9. Handoff template fields (summary)

```
Status: PARTIAL (RC5; performance solved with documented safe settings; manual checklist M1-M13 open except M4)
Files changed this stage: settings_store.py, audio_engine.py, audio_settings_panel.py, app.py, debug_log.py, README.md, CHANGELOG.md, docs/QA_RESULTS.md, tests/test_phase4b.py
New files: power_plan.py, tests/test_phase7c.py, HANDOFF_phase7c.md
Tests: PC unittest 156 OK, 0 skipped (rc5); sandbox rc6 161 OK, 5 skipped (no Tk). Run the 161 on the PC
GUI checks the user must do on the PC: M1-M3, M5-M13
Known issues: (rc6 fix for AUTO device pick not yet verified on the PC); block 64 and 128 with all effects give rare clicks (6-9 late blocks per 10 min); RTT at 256 is 12.29 ms (target 12); pytest 9.2 crashes on the user PC; power_plan powercfg call untested on real Windows; run_looper.bat untested; no PyInstaller build
Decisions made: see section 5
Next phase needs: files in section 8
Tokens used: not tracked
```
