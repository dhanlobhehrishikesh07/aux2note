# 6.1.2 integration plan (6 ch Realtek + 2 ch USB dongle -> Altec 2.1)

Base: PROJECT_v076_rear_fix. Plan written 22 Dec 2026. This folder is the plan AND the work board.
No app code was changed while writing it.

## Prompts (attach the newest project zip every time)
- `Do the next open phase of CODE/docs/PLAN_612/00_START_HERE.md.`
- `Do phase P03 of CODE/docs/PLAN_612.`
- `Here are my PC results for phase P__, record them and fix failures: <paste>`

## Read in this order
1. this file  2. `01_CURRENT_STATE.md`  3. `02_DESIGN.md`  4. your phase file  5. newest `HANDOFF_P*.md` here

## Rules for every phase
1. One phase per session. Check "Depends on" in the work board first.
2. Read the code before editing. Line numbers and claims in this plan can go stale: re-check them.
3. Stereo, headphone, legacy, quad and hex output stay bit-exact (golden tests green).
4. Audio callbacks: no allocation, locks, file or log I/O. Telemetry is numbers only.
5. No filter on the six ear speakers. Gain, delay, pan, limiter and the user's master FX only.
6. Every number that affects sound is a registry setting (min, max, default, maths note).
7. Every formula has a test against an analytic answer.
8. Sandbox results are not PC results. Say what was not tested.
9. End with: tests run and compared with the baseline, `HANDOFF_P__.md` (from the template),
   work board updated, CHANGELOG entry, new `PROJECT_v<next>_612_P__.zip` with the same layout.
10. If a phase will not fit, split it (P__a / P__b), record that on the board, finish part a cleanly.

## Work board
| Phase | File | Depends on | Needs your PC | Status |
|---|---|---|---|---|
| P00 Hardware facts and measurements | P00 | none | YES | open |
| P01 Test baseline and safety fixes | P01 | none | short check | open |
| P02 USB device manager and lifecycle | P02 | P01 | yes | open |
| P03 Drift compensator v2 (core) | P03 | P01 | no (P00 traces help) | open |
| P04 Compensator in the engine | P04 | P02, P03 | yes | open |
| P05 Latency alignment and live/aligned modes | P05 | P00, P04 | yes | open |
| P06 3D panning with heights | P06 | P00, P01 | listen | open |
| P07 Sub and height gain, limiter | P07 | P04, P06 | listen | open |
| P08 Speaker tests and 8-speaker calibration | P08 | P05, P07 | yes | open |
| P09 Live rendering: speed and safety | P09 | P04-P07 | yes | open |
| P10 Audio and Debug tabs | P10 | P02, P04, P05 | yes | open |
| P11 Tracks and Mixer tabs | P11 | P07 | yes | open |
| P12 Layout, Spatial and Lab tabs | P12 | P06, P07, P08 | yes | open |
| P13 Export, project files, downmix | P13 | P06, P07 | listen | open |
| P14 System audio (YouTube) bridge | P14 | P04, P05, P07 | yes | open |
| P15 Release and soak | P15 | all | YES | open |

Order: P00 and P01 can be done in either order. P03 and P06 can run ahead of hardware results.
The full 6.1.2 is trustworthy for listening after P07, and complete at P15.
