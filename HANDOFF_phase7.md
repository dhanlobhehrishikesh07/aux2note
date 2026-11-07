# HANDOFF after Phase 7 (Live Looper Pro v2.0 plan)

Status: PARTIAL. All code, docs and packaging are done. The real-PC verification (soak test, calibration, manual checklist) has NOT been run, so v2.0 is a release candidate, not signed off.
Files changed: app.py (title uses version), debug_log.py (version from version.py), project_io.py (app_version stamp), latency_lab.py (%% fix), requirements.txt (pytest removed, it is in requirements-dev.txt), README.md (rewritten), CHANGELOG.md (v2.0 entry)
New files: version.py, run_looper.bat, tools/soak_test.py, tests/test_phase7.py, docs/QA_RESULTS.md, HANDOFF_phase7.md
Tests: 140 passed, 5 skipped (Tk smoke tests, no screen in sandbox). Command: python -m pytest -q

Offline soak (sandbox, 1 shared core, 1 min): block 64 = 44-66 % avg CPU, overruns 37-107; block 128 = 26 %, 12 overruns; block 256 = 20 %, 1 overrun. One chain = 8.1 % at block 64. Worst-callback spikes (4-10 ms) appear at all block sizes and not from GC, so probably sandbox noise, but unproven.

What the user must do on the PC (details in docs/QA_RESULTS.md):
 1. python -m pytest -q  -> expect 0 skipped
 2. python tools\soak_test.py --live --minutes 10   -> need 0 xruns; if not, try --block 128 and record it as the safe block
 3. Manual checklist M1-M13, fill in the table
 4. Then set the status in QA_RESULTS.md to DONE

Known issues / risks:
 - Master bus still runs two EffectsChain objects (L and R). If the live soak fails at block 64, merge them into one 2-row chain first.
 - PyInstaller build not made (needs Windows).
 - run_looper.bat is untested on a real Windows PC.
Decisions made: PROJECT_VERSION (file format) stays 1; new key app_version="2.0" is informational only. pytest moved out of requirements.txt. MP3 library install is non-fatal in the launcher.
Next phase needs: none. If the live soak fails, a fix session needs audio_engine.py, effects.py, docs/QA_RESULTS.md and the soak output.
