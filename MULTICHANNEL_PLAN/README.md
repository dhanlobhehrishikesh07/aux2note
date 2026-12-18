# Multichannel Plan: findings, setup and next steps

Written 21 Dec 2026, on top of project v065 (Desk Quad, Phases A to E built, F not built).
This folder records a long planning discussion so nothing is lost. It is documentation only: no code was changed.

## Files

| File | What is in it |
|---|---|
| `01_PROJECT_MAP.md` | What the project is, how the surround / spatial engine works, what is fixed at 4 speakers, what must change for N speakers |
| `02_RESEARCH_FINDINGS.md` | Dolby vs Atmos vs our engine, cinema and home numbers (world and India), Sony and AV receiver prices, cinema install costs, market options |
| `03_HARDWARE_TEST_PLAN.md` | Channel counts, step-by-step test plan (5.1, 5.1.2, 7.1, 7.1.4), the clock-drift problem, USB dongle specification, shopping list, drift experiment |
| `04_TODO.md` | One-page checklist |

## The project in one line

A real-time, object-based spatial audio looper that renders moving 3D sound sources to a user-defined speaker layout, with built-in calibration for real, imperfect speakers.

Name for the concept: **object-based spatial audio** (also called 3D or immersive audio). It is **not** Dolby Atmos. Atmos is a licensed commercial product (renderer, certified hardware, content mastering, trademark). Our engine does the same kind of job with its own code, and can export Atmos-compatible ADM metadata.

## Decisions so far

1. We do not claim research novelty. The distinctive part is the integration: a live looper whose tracks are moving 3D objects, working on arbitrary, imperfect speakers with practical calibration.
2. The live engine is limited to exactly 4 speakers (FL FR RL RR). Generalising it to N speakers is the next major code job (see `01_PROJECT_MAP.md`).
3. Hardware path: step by step. First 5.1 on the onboard PC jacks (3 stereo jacks = 6 channels), then more channels.
4. For more than 6 channels, a single multi-channel USB device (one clock) is the safe route. Adding cheap stereo USB dongles to the onboard card is an experiment, not a plan, because each device has its own clock (drift).
5. In parallel: order one real 8-channel USB adapter (long delivery in India), and buy two cheap plain stereo dongles to measure drift.

## Honest status

- Verified by me in a sandbox: the core surround tests ran and passed (208 tests across quad engine, live core, reference, desk quad and Spatial phase 2).
- Not verified: anything on real hardware (QA rows M43 to M50), the full test suite, every file in the project.
- All prices and counts in this folder were found by web search on 21 Dec 2026 and vary by seller and date. Treat them as guides.
