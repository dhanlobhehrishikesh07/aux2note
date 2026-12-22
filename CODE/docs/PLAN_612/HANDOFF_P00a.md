# HANDOFF P00a (22 Dec 2026, PROJECT_v079_612_P00a.zip)
## Done
Probe script, launcher, test, MEASUREMENTS_612.md (CODE/).
## Changed files
New: tools/probe_612.py, run_probe_612.bat, tests/test_probe_612.py, MEASUREMENTS_612.md. No app code changed.
## Tests: see bottom
## Not tested (sandbox limits, hardware)
Real devices, WASAPI exclusive, the .bat on Windows, a 30-minute run.
## Your PC checks
Follow MEASUREMENTS_612.md and send the CSV, JSON and recordings.
## Decisions made, and plan changes
The FL click is 1 kHz and TL is 3 kHz, 0.5 s apart, so the recording can tell them apart (subtract 0.5 s).
Column-map order for rears/sides is checked in P00b by ear; the probe only needs FL (column 2).
## Next phase and its start prompt
P01: `Do phase P01 from aux2note/CODE/docs/PLAN_612. Only that phase.` P00b waits for your results.

### Test results (cloud Linux)
tests.test_probe_612: 1 passed. Full suite (second run): 1062 ran, 5 failures, 27 errors, 183 skipped.
This does not match TEST_BASELINE.md (1117 ran, 8 failures, 20 errors). Some test modules fail to import here;
this environment's libraries were not checked against the baseline one. No app code was changed.
