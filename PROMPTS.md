# Prompts for Live Looper Pro sessions

Open a NEW chat each time. Attach the LATEST `PROJECT_v###.zip`. Paste one block below. Keep only the newest zip.
The first line is always the same; the lines after it are optional overrides.

## 1. Normal session (Claude picks the next task by itself)
```
Read START_HERE.md in the attached zip and follow it exactly.
```
Today this runs T008 (GUI foundation: theme, scrollable frame, screenshot helper). Doc lag 3 or more makes Claude do a documentation session first; that is normal.

## 2. Run one specific task
```
Read START_HERE.md in the attached zip and follow it exactly.
task: T009
```
Ready now: T008 and T009 (independent). T010 (the tab shell) needs T008. Tab tasks T011-T014 come after T010. T005 and T006 are stubs: after the wave 2 tasks are done, prompt 1 makes Claude fill their cards first (DETAIL mode).

## 3. Give Claude your real-PC test results (task T004)
This audio checklist task is now behind the GUI phase (it runs after T017). Do the checks in `CODE/docs/QA_RESULTS.md` on your PC first (`run_looper.bat`, then M1-M18). Then paste:
```
Read START_HERE.md in the attached zip and follow it exactly.
task: T004
results:
M2: PASS/FAIL, what you saw
M3: ...
M14: ...
(only the rows you did; leave out the rest)
soak: run_soak.bat 128 10 -> overruns N of M, CPU X %
```
Claude writes only what you typed. Anything you do not report stays blank.

## 3b. Feedback on the new GUI (after T010 or any tab task)
Unzip the new zip, open `CODE`, run `python main.py` (Windows), and look at the screenshots in `DELIVERABLES/`. Then:
```
Read START_HERE.md in the attached zip and follow it exactly.
mode: plan
goal: GUI feedback: <tab name>: <what is hard, what you want>
```
Examples: "Tracks: rows too small", "Debug: log text too small". Claude adds a small fix task and a screenshot check.

## 4. Bug or odd sound on your PC
Press COPY DEBUG REPORT in the app (it is also saved in `logs\report_<time>.txt`). Paste the report text below. It lists your audio device names; remove them if you do not want to share them.
```
Read START_HERE.md in the attached zip and follow it exactly.
mode: plan
goal: Fix: <what you did, what you expected, what happened, which build>
<paste the debug report here>
```
Claude adds a small phase with a fix task and a test that fails before the fix.

## 4b. Crackle capture and diagnosis (available after T023)
1. On your PC, unzip the newest zip, open `CODE`, double-click `run_crackle_matrix.bat` (about 10 minutes: it tries each driver, mode and block size, with the scenarios described in `docs/CRACKLE_LAB.md`). Follow its on-screen prompts about cables.
2. It creates `captures\matrix_<time>\` with one `analysis_pack.zip` per run plus `matrix_summary.md`.
3. New chat, attach the latest PROJECT zip and the `matrix_summary.md` plus the packs you want checked (start with the worst two and the best one):
```
Read START_HERE.md in the attached zip and follow it exactly.
task: T024
```
Claude reads the reports and pictures (not the sound), writes `CODE/docs/CRACKLE_FINDINGS.md`, and says what points to hardware and what to software.

## 5. New feature
```
Read START_HERE.md in the attached zip and follow it exactly.
mode: plan
goal: <one sentence: what the user can do afterwards>
```

## 6. Overrides (add as extra lines)
`mode: doc` fold notes into docs | `mode: audit` check "done" claims against the code | `task: T00x` | `force` code despite doc lag 6+ | `skip audit`

## 7. After a usage limit or account switch
Attach the LAST zip Claude gave you and paste prompt 1 again. Anything after the last delivered zip is lost, which is why tasks are small.

## 8. Settings that save allowance (from HOW_TO_USE.md)
WORK / RESUME: Sonnet 5.5, medium effort. PLAN or a hard bug: high effort only if needed. DOC: low effort. Web search off. Code execution and file creation ON.

## 9. What Claude cannot do for you
The sandbox has no sound card, no Tk window and no Windows: live soak, GUI checks and the .exe build need you. Claude will say so in the session note and mark those parts unverified.
