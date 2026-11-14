# Usage log

Claude fills date, task, outcome. You fill account, model/effort, and whether you hit the limit.
Purpose: see what actually burns your allowance and tune task sizes.

| Date | Account | Model / effort | Task | Outcome | Hit limit? |
|---|---|---|---|---|---|
| 2026-11-09 | | | T001 + import of rc10 + Phase 9 plan | done: 198 tests OK, project mapped, v002 zip | |
| 2026-11-10 | | | PLAN: tabbed GUI phase | done: T008-T017 planned, old plan deferred, v003 zip | |
| 2026-11-10 | | | PLAN 2: Crackle Lab + offline cleanup phases | done: T018-T027 planned, v004 zip | |
| 2026-11-10 | | | T008: GUI foundation | done: 14 new tests, 212 total OK, demo.png, v005 zip | |
| 2026-11-10 | | | DOC: fold T001, PLAN, T008 notes | done: docs current through T008, doc lag 0, v006 zip | |
| 2026-11-10 | | | T009: timeline view model | done: 18 new tests, 230 total OK, v007 zip | |
| 2026-11-10 | | | T010: app shell with tabs | done: 19 new tests, 249 total OK, 4 screenshots, v008 zip | |
| 2026-11-10 | | | T011: Tracks tab workspace | done: 31 new tests, 280 total OK, 2 screenshots, v009 zip | |
| 2026-11-10 | | | DOC: fold T009, T010, T011 notes | done: docs current through T011, doc lag 0, v010 zip | |
| 2026-11-10 | | | T012: Audio tab | done: 10 new tests, 290 total OK, 2 screenshots, v011 zip | |
| 2026-11-10 | | | T013: Debug tab | done: 10 new tests, 300 total OK, 4 screenshots, v012 zip (started from v011 in the outputs folder; no new zip was attached) | |
| 2026-11-10 | | | T014: Mixer tab | done: 21 new tests, 321 total OK (golden bit-identical), 2 screenshots, v013 zip | |
| 2026-11-10 | | | DOC: fold T012, T013, T014 | done: docs current through T014, doc lag 0, v014 zip (started from v013; no new zip attached) | |
| 2026-11-11 | | | T015: Clip editing aids | done: 29 new tests, 350 total OK (golden bit-identical), 1 screenshot, v015 zip (zip attached at start was PROJECT_v014_1) | |
| 2026-11-11 | | | T016: UI scale and zoom | done: 23 new tests, 373 total OK (golden untouched), 4 screenshots at 150%, v016 zip (session continued after a tool-call limit) | |
| 2026-11-11 | | | T017: GUI phase check | partial: README tour, CHANGELOG rc11, QA rows M19-M28 written; suite + screenshots NOT run (no Tk, installs blocked); v017 zip | |
| 2026-11-11 | | | T017: RESUME | partial: PROJECT_MAP count fixed; suite + screenshots still NOT run (no Tk, no numpy, installs blocked); v018 zip | |
| 2026-11-11 | | | T017: RESUME | done: apt python3-tk installed, suite 373 OK under Xvfb, 8 screenshots saved, T017 closed; v019 zip | |
| 2026-11-11 | | | DOC: fold T015-T017 | done: docs folded, Phase 9 completed, Audit due: yes, doc lag 0; v020 zip | |
| 2026-11-11 | | | AUDIT: Phase 9 | done: claims verified, T028 added, Corrections logged; v021 zip | |
| 2026-11-11 | | | T018: crackle_core | done: 53 new tests, 424 total OK, v022 zip (started from the v021 zip attached) | |
| 2026-11-11 | | | DOC: fold DOC, AUDIT, T018 notes | done: docs current through T018, doc lag 0, v023 zip (started from v022 built in this chat; no new zip attached) | |
| 2026-11-11 | | | T020: raw capture tap | done: capture_recorder.py + engine hook, 17 new tests, 443 total OK, v024 zip | |
| 2026-11-11 | | | T019: analyze_audio tool | done: crackle_report.py + tools/analyze_audio.py, 20 new tests, 463 total OK, v025 zip (started from the v024 zip built in this chat; no new zip attached) | |
| 2026-11-11 | | | T021: DETAIL (cards T021, T022 made full) | done: no code change, doc lag 3, v026 zip (started from the v025 zip attached) | |
| 2026-11-11 | | | T021: Lab tab | done: tab_lab.py + tabs.py, 21 new tests, 484 total OK, doc lag 4, v027 zip (started from the v026 built in this chat; no new zip attached) | |
| 2026-11-11 | | | DOC: fold T020, T019, T021 (x2) notes | done: docs current through T021, doc lag 0, v028 zip (started from the v027 built in this chat; no new zip attached) | |
| 2026-11-11 | | | T028: GUI polish | done: app.py, waveform_widget.py, track.py, 8 new tests, 492 total OK, doc lag 1, v029 zip (started from the v028 zip attached) | |
| 2026-11-11 | | | T022: engine-mode test matrix | done: tools/crackle_matrix.py + run_crackle_matrix.bat, 24 new tests, 516 total OK, doc lag 2, v030 zip (started from the v029 built in this chat; no new zip attached) | |
| 2026-11-11 | | | T023: Crackle Lab check | done: baseline test (3 new, 519 total OK), CRACKLE_LAB.md, README s10, QA M29-M33, sample packs; finding: effect tails cut at exact-silence blocks; doc lag 3, v031 zip (started from the v030 zip attached) | |
| 2026-11-11 | | | DOC: fold T028, T022, T023 notes | done: docs current through T023, doc lag 0, v032 zip (started from the v031 built in this chat; no new zip attached) | |
| 2026-11-12 | | | T024 partial: first real-PC data (S1, S3), interim report + handoff | partial: WASAPI exclusive loopback tone has noise bursts, shared/MME clean; no code change; v033 zip | |
| 2026-11-12 | | | T024 done: Lab captures with output.wav analysed, final CRACKLE_FINDINGS.md, T029 logged | done: output clean, exclusive input path faulty (intermittent), use shared; no code change; doc lag 2; v034 zip | |
| 2026-11-12 | | | T024 addendum: looper.log + console output folded into findings | done: ASIO correction, late blocks = ANALYZE load, D-8..D-10, T029 confirmed; no code change; doc lag 2; v035 zip | |
| 2026-11-12 | | | T029: mouse-wheel crash fix | done: fail-before / pass-after test, 520 tests OK, doc lag 3 (DOC next), v036 zip (started from the v035 built in this chat) | |
| 2026-11-12 | | | DOC: fold T024 (x2) and T029 notes | done: docs current through T029, doc lag 0, D059-D064, PROJECT_MAP fixed, v037 zip (started from the v036 zip attached) | |
| 2026-11-12 | | | T030: fold Split in/out patch + trace, counters, Lab verdict | partial: 538 tests OK, cause NOT analysed (trace csv not attached), T031 needs owner csv; doc lag 1; v038 zip | |
| 2026-11-12 | | | T031: read split trace, add diagnostics | partial: cause of 1.45x input frame rate open, no fix claimed, doc lag 2, v039 zip | |
| 2026-11-14 | | | PROCESS: research track added to the template | done: RESEARCH/ + 5 research modes + gates + result packs + research tools and validate checks; no code touched; v041 zip | |
| 2026-11-14 | | | R-IMPORT S001: CrackleLab evidence v2 -> study S001 | done: V001-V014, E001-E003 (retroactive), H001-H006, F-01..F-23, legacy_index; no latency evidence exists; CODE untouched; v042 zip | |
| 2026-11-14 | | | PROCESS: research learning + showcase layer (D066) | done: LEARNING_LOG / SHOWCASE / DOMAIN templates, showcase command, Depth deep, rule 13, 5 tests; S001 filled; no code touched; v043 zip | |
| 2026-11-14 | | | R-PLAN S001: stages, gates, hypotheses, cards E004-E008 | done: G001-G003, H007-H008, 5 planned cards (2 sandbox, 3 owner), statistics plan, learning log +5, T007 gated; no run yet; CODE untouched; v044 zip | |
| 2026-11-14 | | | R-BUILD E006: latency repeatability script + run sheet | done: selftest PASSED (simulated loopback), pack check OK, E006 ready, awaiting owner run; CODE untouched; v045 zip | |
| 2026-11-14 | | | R-ANALYZE E006: ingest pack V015, verdict, findings F-24..F-27 | done: E006 analyzed, NOT passed (unplugged control FAILED 2 of 2, inconclusive); plugged 5 of 5 each path (shared ~40.8 ms, MME ~127.5 ms, provisional); instrument stays untrusted; RNOTE added (lag 4); CODE untouched; v046 zip | |
