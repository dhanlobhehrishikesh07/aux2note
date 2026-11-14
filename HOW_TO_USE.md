# How to use (for you, not for Claude)

## Every session, always the same
1. Open a NEW chat. Attach the LATEST zip (highest `_v###`).
2. Paste the one line from `PROMPT.txt`:  `Read START_HERE.md in the attached zip and follow it exactly.`
3. Claude reports, does one task, and hands back a new zip. That zip replaces the old one. Keep only the newest.

## First time
1. Put your code in `CODE/`. Edit `ACTIVE_DOCS/STATE.md` (project name) and `README.md` (2-3 lines).
2. Zip the folder as `PROJECT_v001.zip`. Paste the one-line prompt and add `goal: build X` on the next line.
3. Session 1 runs task T001 (maps your old code into PROJECT_MAP.md). Session 2 plans the goal (PLAN mode): a phase, small tasks,
   and one card per task listing the files to read, directories allowed for searching, and files it may change.
4. Then it loops: one task per session (WORK), documentation folding when notes pile up (DOC), a check of "done" claims
   when a phase ends (AUDIT).

## Modes (Claude picks automatically)
WORK, DETAIL (fill later task cards), PLAN, DOC, AUDIT, RESUME, plus the research modes R-PLAN, R-BUILD, R-IMPORT, R-ANALYZE, R-SYNTH (next section). Doc lag (unfolded notes) of 3 forces DOC; at 6 coding is refused
unless you type `force`.

## Research (new in v041): same zip, same one-line prompt
Use it when a question must be answered with measurements before (or after) the product work: an architectural bet, a problem with an unknown cause, or an optimization.
Read `RESEARCH/README.md` first (one page). The loop, each step in a NEW chat with the LATEST zip:
1. **Plan** the study: `mode: r-plan` + `goal: <your question>`. Claude writes hypotheses, experiments and stage gates (pass/fail rules before any test). It may mark tasks that must wait (`Gate:`).
2. **Build** the experiment: automatic, or `mode: r-build`. Claude writes the script, tests it in the sandbox, writes a run sheet. You get at most 5 lines of instructions.
3. **You run it** on your PC (run sheet in `RESEARCH/studies/S###_.../experiments/`). The script ends with `rpack.py`, which asks a few questions and builds `results\E###_<label>.zip`. Write your notes honestly: they are evidence.
4. **Analyze**: attach the latest PROJECT zip plus the `results\E###_*.zip` packs and paste the normal one-line prompt. Claude picks R-ANALYZE by itself.
5. **Synthesize**: when a gate is ready (or 3 research notes pile up) Claude runs R-SYNTH by itself: decision, study report, changes to the main plan. The report `STUDY_REPORT.md` is the document to show people.
Overrides: `mode: r-plan | r-build | r-import | r-analyze | r-synth`, `study: S001` or `new`, `exp: E003`. Priority is set in STATE `Research priority`: `high` (research before work), `normal`, `paused`.
Learning and showcase (v043): every study keeps `LEARNING_LOG.md` (things you should be able to explain, with self-check questions; you mark them understood) and `SHOWCASE.md` + generated `showcase/FACTS.md` (the portfolio page; claims never stronger than the findings). Put `coursework`, `portfolio` or `academic` in your `goal:` line to get `Depth: deep` (statistics plan, background, data dictionary).
Research never changes `CODE/`. Big recordings stay on your PC; only packs (small) go to Claude. Research lag 3 forces a synthesis, 6 blocks new planning until one is done.

## When you hit the usage limit (or switch accounts)
- Wait, or open another account. Attach the LAST zip Claude gave you. Same one-line prompt. Nothing else is needed.
- Anything Claude did after its last delivered zip is lost. That is why tasks are small and zips are delivered after every task.
- Never edit files inside the zip yourself unless you also bump the Version in STATE.md.

## Overrides (add a line after the prompt)
`mode: doc` | `mode: plan` | `mode: audit` | `task: T004` | `goal: ...` | `force` (code despite doc lag 6+) | `skip audit`

## Suggested settings (claude.ai, free plan; check what your account offers)
- WORK / RESUME: Sonnet 5.5, medium effort. PLAN or hard bugs: high effort only if needed.
- DOC: low effort, or Haiku, to save usage.
- Turn off web search unless the task needs it. One task per chat. Do not continue old chats.
- Needs code execution / file creation enabled in Claude settings so it can unzip and build the zip.
  If that is unavailable, Claude uses the FALLBACK in START_HERE.md.

## Privacy
The zip includes ARCHIVE/ (old notes). Claude is told not to read it, but it IS uploaded. Delete ARCHIVE/ contents
from the zip before uploading if they are sensitive. Never store secrets in any file.

## This project (Live Looper Pro)
- Ready-to-paste prompts for every kind of session (next task, a chosen task, real-PC test results, bug report, new feature) are in `PROMPTS.md`.
- Template self-test (research tools): `python3 tools/test_research_tools.py` in the project folder.
- Tests: `cd CODE` then `python -m unittest discover -s tests -t .` (unittest, not pytest, on your PC).
- Your real-PC checklist is `CODE/docs/QA_RESULTS.md` (rows M1-M18). Task T004 records what you saw.
