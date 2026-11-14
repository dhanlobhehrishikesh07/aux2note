# Live Looper Pro

Last updated: 2026-11-12 16:00

Multi-track live looper / mini DAW for Windows 10 (Python 3.10, Tkinter, sounddevice, NumPy/SciPy). Low-latency WASAPI exclusive mode,
in-app latency calibration, vectorized effects (EQ, compressor, distortion, delay, reverb), Debug Center, project files (`.llproj`).
Owner is a beginner user testing on one Windows PC (Realtek onboard audio). Product manual: `CODE/README.md`. Dev process: this template.

Current build: **v2.0-rc11 (Phase 9 GUI done in code, not yet checked on the real PC)** (phases 0-9 done; 520 tests pass under Xvfb; the manual checklist on the real PC is mostly still open, see STATE "Known issues").

Phase 9 (tabbed full-screen GUI) is finished: persistent top bar, Tracks tab (zoom, scroll, clip select / snap / nudge), Mixer, Audio and Debug tabs, and a global UI scale (Ctrl+plus / minus / 0).
Audit of Phase 9 is done (all claims held, polish task T028 queued). Phase 10 Crackle Lab is under way: `CODE/crackle_core.py` (T018) finds clicks, dropouts, clipping, DC and hum and ranks likely causes; the engine can record the raw sound card input with per-block timing (T020);
`python3 tools/analyze_audio.py` turns a capture into a small pack to attach to a Claude chat (T019); and the app has a fifth tab, **Lab** (Ctrl+5), that does capture, analysis and reading the verdict in one place (T021). 
The engine-mode matrix (`run_crackle_matrix.bat`, T022), GUI polish (T028) and the lab check with a software-only baseline and guide `CODE/docs/CRACKLE_LAB.md` (T023) are done; the baseline found that effect tails are cut when a clip ends in exact silence.
First real-PC captures (T024, 2026-11-12): the engine's own output is clean; the crackle comes from the WASAPI exclusive path after the engine (intermittent, not attributable to playback or capture), WASAPI shared and MME were clean, so use shared mode on this PC for now (`CODE/docs/CRACKLE_FINDINGS.md`). The same captures exposed ten defects in the Lab tools (D-1..D-10). A mouse-wheel error in `scroll_frame.py` is fixed (T029).
Next: PLAN the tool fixes and a low-latency research phase (goal 10-20 ms or less, no crackle); then Phase 11 offline cleanup (T025-T027, declick first); Phase 12 audio click fixes and sign-off.

Research track (since v041, process only): `RESEARCH/` holds studies, hypotheses, experiments and evidence that decide architectural questions before work tasks change; start with `RESEARCH/README.md` (decision D065). No study exists yet.
