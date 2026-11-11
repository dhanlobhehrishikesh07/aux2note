# Live Looper Pro

Last updated: 2026-11-11 12:30

Multi-track live looper / mini DAW for Windows 10 (Python 3.10, Tkinter, sounddevice, NumPy/SciPy). Low-latency WASAPI exclusive mode,
in-app latency calibration, vectorized effects (EQ, compressor, distortion, delay, reverb), Debug Center, project files (`.llproj`).
Owner is a beginner user testing on one Windows PC (Realtek onboard audio). Product manual: `CODE/README.md`. Dev process: this template.

Current build: **v2.0-rc11 (Phase 9 GUI done in code, not yet checked on the real PC)** (phases 0-9 done; 519 tests pass under Xvfb; the manual checklist on the real PC is mostly still open, see STATE "Known issues").

Phase 9 (tabbed full-screen GUI) is finished: persistent top bar, Tracks tab (zoom, scroll, clip select / snap / nudge), Mixer, Audio and Debug tabs, and a global UI scale (Ctrl+plus / minus / 0).
Audit of Phase 9 is done (all claims held, polish task T028 queued). Phase 10 Crackle Lab is under way: `CODE/crackle_core.py` (T018) finds clicks, dropouts, clipping, DC and hum and ranks likely causes; the engine can record the raw sound card input with per-block timing (T020);
`python3 tools/analyze_audio.py` turns a capture into a small pack to attach to a Claude chat (T019); and the app has a fifth tab, **Lab** (Ctrl+5), that does capture, analysis and reading the verdict in one place (T021). Nothing has run on a real sound card yet.
The engine-mode matrix (`run_crackle_matrix.bat`, T022), GUI polish (T028) and the lab check with a software-only baseline and guide `CODE/docs/CRACKLE_LAB.md` (T023) are done; the baseline found that effect tails are cut when a clip ends in exact silence.
Next: the findings from the user's real captures (T024, needs the user to run the lab on the real PC); Phase 11 offline cleanup; Phase 12 audio click fixes and sign-off.
