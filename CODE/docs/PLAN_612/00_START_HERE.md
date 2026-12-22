# 6.1.2 integration plan (6 ch Realtek + 2 ch USB dongle -> Altec 2.1)

Base: PROJECT_v077. Revised 22 Dec 2026. This folder is the plan AND the work board.
Plan documents only: no app code has been changed for this plan.

## Start a session (attach the newest project zip)
- Next phase: `Read aux2note/CODE/docs/PLAN_612/00_START_HERE.md and do the next open phase. Only that one.`
- A given phase: `Do phase P03a from aux2note/CODE/docs/PLAN_612. Only that phase.`
- Ran out of messages mid-phase: `Continue phase P__. Read HANDOFF_P__.md first.`
- Your results: `Here are my PC results for P__. Record them and fix failures: <paste>`

## Reading order (keep it small, sessions have limited room)
1. this file  2. your phase file  3. `02_DESIGN.md` if the phase touches sound or sync
4. the problem rows in `01_CURRENT_STATE.md` that your phase names  5. the newest handoffs of your dependencies
Do not open DELIVERABLES, RESEARCH, figures or logs.

## Rules
1. One phase per session.
2. Re-check this plan's claims in the code before editing.
3. Stereo, headphone, legacy, quad and hex output stay unchanged.
4. Audio callbacks: no allocation, locks, file or log I/O.
5. No filter on the six ear speakers.
6. Every number that affects sound is a registry setting (min, max, default, maths note).
7. Every formula has a test against a known answer.
8. Sandbox results are not PC results. Say what was not tested.
9. Create `HANDOFF_P__.md` at the start and update it after each step, so a cut-off session loses little.

## Ending a session
Run the tests and compare with `TEST_BASELINE.md`; finish the handoff (template); mark the board;
add a CHANGELOG line; return a zip with the same folder layout, named `PROJECT_v<next>_612_<phase>.zip`.
If the phase will not fit, stop at a working step, mark it `part` on the board and list what is left.

## Where every tab and feature is handled
| Area | Phase |
|---|---|
| Audio tab | P10a |
| Debug tab, top bar | P10b |
| Mixer tab | P11a |
| Tracks tab, timeline, track FX | P11b |
| Layout tab | P12a |
| Spatial tab | P12b |
| Lab tab | P12c |
| Live rendering | P05a, P06, P07, P09a, P09b |
| Drift compensation, continuous | P03a, P03b, P04a, P04b |
| Recording and overdub | P05b, P11b |
| Export, project files | P13a, P13b |
| YouTube / system audio | P14 |

## Work board
| Phase | Title | Depends on | Your PC | Status |
|---|---|---|---|---|
| P00a | Probe script for the two devices | none | run it | done (PC run optional) |
| P00b | Record the measurements | P00a | YES | deferred (PC calibration) |
| P01 | Test baseline and safety fixes | none | short check | done |
| P02a | USB device settings and open/close | P01 | yes | done |
| P02b | Unplug and replug | P02a | yes | done |
| P03a | Drift estimator and simulator | P01 | no | done |
| P03b | Lock-safe ring and resampler | P03a | no | done |
| P04a | Compensator inside the engine | P02b, P03b | yes | done |
| P04b | Feed the dongle in every state | P04a | yes | done |
| P05a | Delay line and live / aligned modes | P00b, P04b | yes | done |
| P05b | Recording offset and playhead | P05a | yes | done |
| P06 | 3D panning with heights | P00b, P01 | listen | done |
| P07 | Sub feed, height gain, limiter | P04b, P06 | listen | done |
| P08a | 8-speaker test through the engine | P07 | yes | done |
| P08b | 8-speaker phone calibration | P05b, P08a | yes | done (PC cal optional) |
| P09a | Profile 8-channel rendering | P04b, P05a, P06, P07 | yes | done |
| P09b | Speed and safety fixes | P09a | yes | done |
| P10a | Audio tab | P02b, P04a, P05a | yes | done |
| P10b | Debug tab and top bar | P10a | yes | done |
| P11a | Mixer tab | P07 | yes | done |
| P11b | Tracks tab and timeline | P11a | yes | done |
| P12a | Layout tab | P06, P07 | yes | done |
| P12b | Spatial tab | P12a | yes | done |
| P12c | Lab tab | P08b, P12a | yes | done |
| P13a | 8-channel export | P06, P07 | listen | done |
| P13b | Project files and downmix | P13a | listen | done |
| P14 | System audio (YouTube) bridge | P04b, P05a, P07 | yes | done |
| P15 | Release and soak | all others | YES | ready (PC soak) |

Start with P00a or P01. P03a, P03b and P06 can go ahead before your measurements
(P06 then uses the current position, +-90 deg / 45 deg, and is revisited after P00b).
The sound is fit to judge after P07; the work is complete at P15.
