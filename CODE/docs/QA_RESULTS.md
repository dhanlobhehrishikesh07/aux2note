# QA results - Live Looper Pro 2.0

Status: **PARTIAL. Soak and latency measured on the real PC (below). Manual checklist M1-M13 and the GUI rows M19-M28 NOT yet done. Not released.**
Cells that are blank have not been verified. Fill them in, then change the status line.

## 1. Automated tests (sandbox, no sound card)

| Item | Result |
| --- | --- |
| Command | `python -m pytest -q` (also `python -m unittest discover -s tests -t .`) |
| Environment | Linux sandbox, Python 3.12, 1 shared CPU core, no Tk, no sound card |
| Result | 140 passed, 5 skipped, 0 failed |
| Skipped (need a real window) | Tk smoke tests of the settings panel and Debug Center |
| Later sandbox runs | Python 3.12 with Tk under Xvfb: 373 tests OK, 0 skipped (end of T016, 2026-11-11). Older numbers in this table are from earlier releases. Command: `python3.12 -m unittest discover -s tests -t .` |
| On the real PC | `python -m unittest discover -s tests -t .` (rc4): 149 tests OK, 0 skipped. rc5: **156 tests OK, 0 skipped** (2026-11-07; pytest 9.2 crashes on that PC, use unittest) |

## 2. Soak test, offline (CPU headroom, sandbox)

Command: `python tools/soak_test.py --offline --minutes 1 --block N`
Scenario: 4 takes recorded/overdubbed, every effect on 4 tracks and on the master bus.
This sandbox has 1 shared core, so timing spikes are noisy; the numbers show headroom, not the real PC.

| Block | Block time | Avg CPU | Worst callback | Overruns in 1 min |
| --- | --- | --- | --- | --- |
| 64 | 1.33 ms | 44-66 % | 4.5-9.5 ms | 37-107 (3 runs) |
| 128 | 2.67 ms | 26 % | 4.9 ms | 12 |
| 256 | 5.33 ms | 20 % | 6.4 ms | 1 |

Observations:
- `dsp_bench` at block 64: one full chain = 8.1 % (Phase 3 target < 20 %: met).
- 4 tracks + master (two chains) = 6 chains, so about 50 % average at block 64 matches the per-chain figure.
- Worst-callback spikes of 4-10 ms occur at every block size and do not go away with garbage collection off, so they look like sandbox scheduling noise, not DSP cost. This is a guess until it is measured on the real PC.
- The master bus still runs two full chains (one per channel). Phase 3 listed a one-chain option; it was not done. If the real-PC soak fails at block 64, this is the first thing to optimize.

## 3. Soak test, live (REAL PC) - 10 minutes, 4 takes, WASAPI exclusive 48000 Hz

PC: Windows 10 (19041), Python 3.10, Realtek onboard audio. **Power plan: High performance.**
Command: `run_soak.bat <block> 10` (all effects) or `python tools\soak_test.py --live --minutes 10 --block 128 --fx typical`.
`overruns` is the real failure number (`xruns` stays 0 in exclusive mode).

| Block | Effects | Avg CPU | Max callback | Late blocks (overruns) | Verdict |
| --- | --- | --- | --- | --- | --- |
| 64 | all | 55.1 % | 2.51 ms | 9 of 450,018 | FAIL (rare) |
| 128 | all | 32.6 % | 3.21 ms | 6 of 225,025 | FAIL (rare) |
| 128 | all (2nd run) | 31.8 % | 3.19 ms | 7 of 225,006 | FAIL (rare) |
| 128 | typical | 13.6 % | 0.81 ms | **0** of 225,023 | **PASS** |
| 256 | all | 21.1 % | 3.70 ms | **0** of 112,513 | **PASS** |
| 256 | all (2nd run) | 19.6 % | 1.81 ms | **0** of 112,511 | **PASS** |

Typical effects = EQ + compressor on every track, reverb on one track, EQ on the master.

Same code on the **Balanced** power plan (1-minute runs): block 64 typical 395 late blocks, block 128 all effects 843, so the power plan was the main cause of the original failure.
Not measured: block 64 with typical effects for 10 minutes (1-minute run was clean); the exact cause of the rare late blocks (about 3 ms stalls, probably Windows background activity: a guess).

Safe block size for this PC: **128 for typical use, 256 with every effect on every track.**

## 4. Manual checklist on the real PC

Tick when done. Write what you saw if it differs.

| Step | What you do | What you should see | Pass? | Notes |
| --- | --- | --- | --- | --- |
| M1 | `python main.py` (or run_looper.bat) | Window titled "Live Looper Pro 2.0", Debug Center shows the device inventory, no error lines | PASS | rc5, 19 devices listed, no errors |
| M2 | AUTO, then MOUNT | Status `WASAPI EXCL 48000/128`, log `Trying exclusive 48000/128 ... OK` | FAIL on rc5, retest on rc6 | rc5 AUTO picked the webcam microphone (16000 Hz): `Invalid sample rate` in every mode. Fixed in rc6, not yet verified on the PC. |
| M3 | Input loopback on, play or speak | You hear yourself with almost no delay; input meter moves | | |
| M4 | CALIBRATE LATENCY with the cable | RTT about 8 ms, level OK, record offset filled | PASS at 128 | Block 128: RTT 9.60 ms, jitter 0.00, level -8.6 dBFS, 6 of 6 bursts. Block 256: RTT 12.29 ms, level -8.4 dBFS, 6 of 6. Block 64 not measured. |
| M5 | Record a loop, overdub a second track | Tracks line up; no gap or flam at the start | | |
| M6 | All effects on 4 tracks | LOAD graph green, xruns 0 | | |
| M7 | Drag the reverb size slider while playing | No click, tail not cut | | |
| M8 | Save, close, open, load | Same audio, same effects, same audio settings | | |
| M9 | Export WAV and MP3 | Files play and match what you heard | | |
| M10 | Start another sound app while mounted | Clear message in the log (device busy), app does not crash | | |
| M11 | COPY DEBUG REPORT, paste in Notepad | Sections VERSIONS, SETTINGS, ENGINE, TELEMETRY, CALIBRATION, DEVICES, LAST 100 LOG LINES; file in logs\ | | |
| M12 | F12, START Sine (low Windows volume) | Quiet tone from the speakers; STOP ends it | | |
| M13 | Double-click `run_looper.bat` | App opens; if Python is missing, a clear message | | |
| M19 | Start the app, then maximize and press F11 twice | Window fills the screen; F11 toggles full screen and back; all four tabs fit without cut-off | | |
| M20 | Tracks tab: add 3 tracks, `Ctrl+wheel` over a clip, `Shift+wheel`, ZOOM -/+/FIT | Ctrl+wheel zooms about the pointer, Shift+wheel scrolls sideways, ruler follows | | |
| M21 | Tracks tab: record a take and watch the waveform | Waveform grows while recording and is complete after STOP; no freeze | | |
| M22 | Tracks tab: drag a clip, Shift+drag, Alt+drag, Left/Right nudge | Snaps (yellow guide); Shift+drag is 10x slower; Shift or Alt turns snapping off (Alt may be taken by the Windows menu: note it); arrows nudge 10 ms / 100 ms with Shift | | |
| M23 | Mixer tab with real audio playing | Level meters move; ARM / M / S match the Tracks tab both ways; fader and PAN follow | | |
| M24 | Mixer tab: move the master fader, then the top-bar master slider | Both always show the same value | | |
| M25 | Debug tab with a mounted stream | Log level chips and search work; Engine cards update; Load graph moves | | |
| M26 | Audio tab while mounted | Live Status shows mode, round trip, CPU, dropouts and moving meters; "not mounted" after UNMOUNT | | |
| M27 | `Ctrl+plus` x3, `Ctrl+minus`, `Ctrl+0`, then restart the app | Scale steps 10 % each, resets to 100 %, last value restored at start; test the US-layout keys `Ctrl+=` and `Ctrl+Shift+=` | | |
| M28 | UI scale 150 % and 200 % on the real screen | Everything readable; from 130 % the top bar has two lines; note any cut-off | | |
| M29 | Lab tab: Audio tab MOUNT, Lab tab, Silent input 20 s, START CAPTURE | Capture stops by itself; folder `captures\<time>_<label>\` has raw.wav, blocks.csv.gz, meta.json | PARTIAL 2026-11-12 | ran with Test tone (not Silent input) 3 times, 20 s each; folders have raw.wav, output.wav, blocks.csv.gz, meta.json; silent-input case not run |
| M30 | Lab tab: ANALYZE the capture | Verdict, evidence lines and report.png shown; `analysis\analysis_pack.zip` exists | PASS 2026-11-12 | analysis_pack.zip, report.md, report.png, events.csv made for all 3 captures (14:42 to 14:45) |
| M31 | `run_crackle_matrix.bat --dry-run` | Prints the plan and total time; opens no sound device | PASS 2026-11-12 | 16 configurations x 5 scenarios, about 31 min; also --help OK |
| M32 | `run_crackle_matrix.bat --quick` (follow the cable prompts) | Finishes; `matrix_summary.md` and `.csv` written; no run is `run_failed` | PARTIAL 2026-11-12 | quick runs of S1 and S3 only (separate commands); both finished and wrote matrix_summary.md/.csv; WASAPI failed with -9997 in S1, ok in S3; S2, S4, S5 not run |
| M33 | Attach `analysis_pack.zip` and `matrix_summary.md` to a Claude chat | Claude can read the verdict and the table | PASS 2026-11-12 | attached packs and matrix summaries were read (T024) |
| M34 | Desk Quad: Windows Configure Speakers > Quadraphonic > Test each speaker | Front left / right = Altec, rear left / right = the two Casio speakers | PASS 2026-12-18 | reported by you: blue jack = Rear speakers, Quadraphonic, each speaker tested in mmsys.cpl, enhancements off |
| M35 | Desk Quad: Casio auto power off cancelled, 40 minutes of rear noise | Rear pair still playing | PARTIAL 2026-12-18 | AC adapter and auto power off cancelled (reported by you); 40-minute run not reported |
| M36 | Desk Quad: speaker test T1 (identify) | Beep counts 1/2/3/4 come from FL / FR / RR / RL; if the Casio pair is swapped, set casio_orientation | PASS 2026-12-18 | order matches the real speakers; `speakers FL, FR, RL, RR; level -20.0 dBFS RMS; Casio back_panel_to_listener; output columns (0, 1, 2, 3)`; default orientation kept |
| M37 | Desk Quad: speaker test T4 (level match) with a phone SPL app | All four speakers within +-1 dB at the head position | | |
| M38 | Desk Quad: speaker test T5 + `tools/speaker_probe.py` (see M49) | One click point at the head with the probed layout; second probe with `--apply-layout` shows a spread under 0.1 ms | | |
| M39 | Desk Quad: speaker tests T7 (circle) and T8 (bass fold) | Smooth circle (note where the sides are weak); 60 Hz to RL heard from the Altec sub | | |
| M40 | Desk Quad: 4-channel output in WASAPI shared and exclusive | Opens 4 channels, or falls back to 2 with a log line saying why | | |
| M41 | Desk Quad: change `casio_orientation` while the T1 beeps play | The two Casio speakers swap on the next beep with no restart; with the right value, beep 3 comes from the Casio speaker on your right and beep 4 from the one on your left | | |
| M42 | Desk Quad: three level sliders (CTK, Altec, Common) with pink noise on all four | Common raises and lowers both pairs together; phone SPL app front-minus-rear difference stays within +-0.5 dB over the Common range; CTK moves only the rear, Altec only the front; no clicks when dragging | | |
| M43 | Desk Quad Phase A on the real screen: Layout tab > preset Desk Quad: Rectangle | Four speakers FL, FR, RL, RR; front at about +-25 deg, rear at about +-155 deg; Desk Quad fields, three sliders, Swap Casio L/R and Load measurements buttons appear; warnings list shows the Casio spacing estimate; changing Casio spacing rebuilds the layout; sliders move without freezing the tab | | |
| M44 | Desk Quad Phase B on the real PC: `run_speaker_test.bat T1` (then T2, T4, T7, T8; add the device number from `python tools\speaker_test_cli.py --list-devices` if the default is not the 4-channel one) | Opens 4 channels; beeps 1/2/3/4 come from FL / FR / RR / RL (if the two Casio speakers are swapped, run again with `keys_to_listener`); level -20 dBFS is comfortable; start and stop do not thump; if it cannot open 4 channels it prints why | PARTIAL 2026-12-18 | T1 only: opens 4 channels, order correct; T2, T4, T7, T8 not reported |
| M45 | Desk Quad Phase C on the real screen and PC: Audio panel > Output channels = 4 (quad), MOUNT AUDIO ENGINE (Windows speakers set to Quadraphonic first); then F12 test signal | The drop-down shows 2 (stereo) and 4 (quad); changing it asks to remount; the log shows `Trying ... 4ch` and `4-channel output: FL FR RL RR on columns 0 - 3`; if the driver refuses, the log says `4-channel output was not possible (reason); running 2 channels` and the app still mounts in stereo; the F12 signal comes from the Altec pair only and the Casio stays silent; stereo (2) behaves exactly as before | | |
| M46 | Desk Quad Phase D2a on the real PC: Layout tab > preset Desk Quad: Rectangle, output mode multi_speakers, Audio panel > Output channels = 4, MOUNT AUDIO ENGINE, load a project with a few 3D tracks and PLAY | Log shows `[QUAD] 4-speaker mode on ...`; music comes from all four speakers and a track orbiting the head passes through all four; rear-heavy sources come mostly from the Casio pair; low notes from the rear are heard from the Altec sub; (master EQ / FX: see M47); switching output mode to headphones returns to the stereo mix within a second | | |
| M47 | Desk Quad Phase D2b on the real PC (after M46): Master FX rack: raise one EQ band and enable the reverb while a quad project plays; then play loud (raise Master volume until the limiter works); Layout / settings: raise `quad_rear_ambience_db` from -24 to -12 with a plain (3D off) track playing; switch output mode multi_speakers <-> headphones while playing | EQ and reverb are heard from all four speakers, the same on both pairs; when loud the sound gets denser but nothing moves toward one speaker (no image shift) and there is no harsh clipping; at -24 dB a plain track plays from the Altec pair only, at -12 dB the Casio pair adds a quiet copy (left to the left Casio, right to the right) and moving the value makes no click; the output-mode switch makes no click or pop (a short fade of about 5 ms is normal) | | |
| M48 | Desk Quad Phase D3 on the real PC and screen (after M46; this is the slider part of M42): Mixer tab > Quad levels strip while a quad project plays; then the Layout tab sliders | The strip shows `Front -4.8 dB | Rear +0.0 dB | Front minus rear -4.8 dB` and says `active: all four speakers` (with a 2-channel stream it says `stored only`); drag Common: all four speakers get quieter together by the same amount and the Altec / Casio balance does not change; drag CTK: only the Casio pair changes; drag Altec: only the Altec pair and the bass it plays change; no click or zipper noise while dragging; Reset (button or double-click on a slider) returns that slider to its default; the same three sliders in the Layout tab move with the Mixer strip and the other way round; the strip does not push the faders off screen at 1366x768; with pink noise (T4 / T10) set CTK and Altec until both pairs sound equally loud and write the values into `DESK_QUAD_MEASUREMENTS.md` (M12) | | |
| M49 | Desk Quad Phase E on the real PC with a phone: save the layout from the Layout tab, unmount the engine, phone at the head position recording WAV, `run_speaker_probe.bat play --mode delay`, then `run_speaker_probe.bat analyze recording.wav --mode delay --layout my_layout.json`; load the layout in the Layout tab; verify with `play --mode delay --apply-layout my_layout.json`, record, `analyze ... --dry-run` | Analysis reports spread, per-speaker scatter under 0.1 ms and no warnings; written delay_ms are not larger than about 3 ms; the verify run shows a spread under 0.1 ms; geometry 'off' column shows the Casio latency if any | | |
| M50 | Desk Quad Phase E level mode on the real PC with a phone: `run_speaker_probe.bat play --mode level`, then `analyze recording.wav --mode level --layout my_layout.json`; compare with T4 / T10 by ear | Suggested Altec / CTK sliders make front and rear equally loud by ear (within about 1 dB); quietest speaker at least 15 dB above the room noise; FL-FR and RL-RR within 1 dB | | |

## 5. Pass criteria for 2.0

| Criterion | Status |
| --- | --- |
| Measured RTT at most 12 ms, exclusive (M4) | **met at block 128 (9.60 ms)**; block 256 = 12.29 ms (0.29 ms over); block 64 not measured |
| 0 xruns in 10-minute live soak with all effects on 4 tracks, or a documented safe block size (section 3) | **met by documented safe sizes**: 256 for all effects (0 late blocks, twice), 128 for typical effects (0 late blocks). 128 with all effects: 6-7 rare late blocks |
| All automated tests green | **done**: rc5 on the PC 156 OK, 0 skipped; sandbox 156 OK, 5 skipped (Tk) |
| CHANGELOG entry for every phase | done (checked by tests/test_phase7.py) |

Release decision: ______ (date, name) - not before M1-M3, M5-M13 and M19-M33 are ticked
