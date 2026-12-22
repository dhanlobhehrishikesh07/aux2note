# Handoff: StemLab work board (smart multi-model stem separation, new Stems tab)

> **v071 update (22 Dec 2026).** This plan was written on v065 and is now added to v071. Nothing is built yet.
> Since v065: Desk Hex (v068, v069), output-only mode (v070), speed/drift fixes (v071).
> Before SL0, run the old tests on your PC and save the list of failures; that list is the baseline, not the single known failure named below.
> SL1: read `track.decode_audio_file()` and `resample_buffer()` in `track.py` before writing new decode or resample code.
> SL14: `project_io.load_project()` now takes `target_sample_rate`; attach the v071 `project_io.py` and `track.py`.


Date: 19 Dec 2026. Status: **PLAN ONLY. Nothing built.** Full plan: `STEMLAB_PLAN.md`.
Independent of Desk Quad Phase F (the two can be done in any order).

## How to use this board

1. Open a new chat. Attach what the "Attach" column says (never the whole project zip).
2. Paste the **common preface** and then the section's start prompt.
3. The session builds its section, runs its tests, writes `HANDOFF_stemlab_<ID>.md` and returns `STEMLAB_<ID>.zip`.
4. Unzip it over your project folder (same layout), then tick the row below.
5. Real-PC checks (SQ rows in the plan, section 11) are done by you, not by the chat.

## Work board

| ID | Task | Attach | Real PC? | Status |
|---|---|---|---|---|
| SL0 | Skeleton, feature flag, isolation guard, params registry | plan, `tabs.py`, `requirements.txt` | no | open |
| SL1 | Audio I/O, overlap-add chunking, shift averaging | plan, `STEMLAB_SL0.zip` | no | open |
| SL2 | Metrics (SDR, SI-SDR, residual, agreement, stem features) | plan, `STEMLAB_SL0.zip` | no | open |
| SL3 | Datasets, fixed splits, synthetic mixer, license log | plan, latest zip | SQ0 | open |
| SL4 | Model interface, registry, downloader, runtime, RAM guard | plan, latest zip | no | open |
| SL5a | BS-RoFormer adapter (+ dereverb entry) | plan, latest zip | SQ1 | open |
| SL5b | HT-Demucs adapter | plan, latest zip | SQ1 | open |
| SL5c | MDX-Net specialists / dereverb adapter | plan, latest zip | SQ1, SQ2 | open |
| SL6 | Output cache + separate-process job runner | plan, latest zip | no | open |
| SL7 | Recipes (cascade / parallel), combiner, residual re-insertion | plan, latest zip | no | open |
| SL8 | Benchmark harness + baseline table | plan, latest zip | SQ3 | open |
| SL9 | Rule-based time-varying blender | plan, latest zip | no | open |
| SL10 | Smart blender data: features, oracle weights | plan, latest zip | no | open |
| SL11 | Smart blender: train, evaluate, fallback | plan, latest zip | SQ4 | open |
| SL12 | Stems tab (UI) | plan, latest zip, `tabs.py`, `tab_lab.py`, `ui_theme.py`, `scroll_frame.py`, `tests/test_phase10_lab_tab.py` | SQ5 | open |
| SL13 | Blind A/B listening tool | plan, latest zip, `tab_stems.py` | SQ6 | open |
| SL14 | Export to looper project (`.llproj`) | plan, latest zip, `project_io.py`, `track.py` | SQ7 | open |
| SL15 | Docs, QA sheet, license sheet, release | plan, latest zip | no | open |

Order: SL0 first. SL1 to SL4 in any order. Then SL5a/b/c, SL6, SL7, SL8, SL9, SL10, SL11, SL12, SL13, SL14, SL15. SL8 (real baseline) must be filled before SL11 is judged.

## Common preface (paste before every start prompt)

```
This is the StemLab sub-project of Live Looper Pro (a Python/Tkinter looper). Read STEMLAB_PLAN.md first, especially section 2 (design rules) and your section. Hard rules: all new code goes in CODE/stemlab/ (and CODE/tab_stems.py only in SL12); do not edit any old file except the two listed in plan section 2, and only in SL12; no old module may import stemlab; core modules need only numpy / scipy / soundfile and import torch / onnxruntime / openvino lazily; every setting goes in stemlab/params.py with default, min, max, unit and a one-line maths note; every formula gets a test against an analytic answer; add mutation checks (break the code on purpose, a test must fail); tests use unittest (not pytest) and synthetic signals or a FakeModel only; this chat cannot run real separation models. Run the new tests and also the old suite (python -m unittest discover -s tests -t .) and say exactly which tests fail before and after (the known failure is test_panel_public_names_still_exist). Do not write more than about 600 lines of new code including tests; if the section does not fit, stop at a clean point and say what is left. End with CODE/docs/HANDOFF_stemlab_<ID>.md (what was built, decisions to veto, results, known gaps, what I must do on my PC) and a zip STEMLAB_<ID>.zip containing only new or changed files in the same folder layout (CODE/stemlab/..., CODE/tests/test_sl_*.py, CODE/docs/...). Keep stem_data/ out of the zip.
```

## Start prompts

- **SL0 (start here):**
```
Start StemLab section SL0 (skeleton, feature flag, isolation guard). Attached: STEMLAB_PLAN.md, tabs.py, requirements.txt. Build CODE/stemlab/__init__.py (STEMLAB_VERSION, optional_libs() that reports which of torch / onnxruntime / openvino / sklearn / psutil are importable and never raises), CODE/stemlab/params.py (settings registry with name, default, min, max, unit, note; get / set with clamping / describe_all; stored in stem_data/stemlab_settings.json, never in settings.json; put the settings that later sections will need as empty groups with a comment, and add only the ones SL0 itself uses), CODE/requirements-stems.txt (optional heavy libraries, with a comment per line), stem_data/ rules, and templates docs/STEMLAB_LICENSES.md and docs/STEMLAB_QA.md (SQ0 to SQ7 rows from the plan, empty results). Tests in tests/test_sl_guard.py: importing stemlab imports no heavy library; scanning every CODE/*.py except tab_stems.py finds no import of stemlab; settings_store.py is unchanged (record its hash in the test); registry clamps and round-trips; a mutation check (an import torch in __init__ must fail the first test). Do not touch any old file.
```
- **SL1:**
```
Start StemLab section SL1 (audio I/O and chunking). Attached: STEMLAB_PLAN.md and STEMLAB_SL0.zip. Build stemlab/audio_io.py (load_audio to float32 stereo with a clear message when a format needs ffmpeg, mono to stereo, more than two channels warned and cut, resample with scipy resample_poly, write_wav 32-bit float) and stemlab/chunking.py (chunk_plan, process_in_chunks with a window whose overlapped copies sum to exactly 1, shift_average with optional polarity flip). Settings chunk_s, overlap_s, shifts in params.py. Tests as in plan section 5 SL1: identity function returns the input within 1e-6 for lengths that are and are not multiples of the chunk, window sum is 1 to 1e-9, resampling keeps a 1 kHz sine within 0.1 dB, flat memory use on a 10-minute synthetic input, a mutation check on the window normalisation.
```
- **SL2:**
```
Start StemLab section SL2 (metrics and stem-character features). Attached: STEMLAB_PLAN.md and STEMLAB_SL0.zip. Build stemlab/metrics.py: sdr (the MDX-challenge definition), si_sdr, nsdr, residual_db, agreement(stem_a, stem_b, frame), stem_features (percussive ratio by median-filter harmonic / percussive split, low-frequency ratio below 150 Hz, pitch clarity from normalised autocorrelation in 80 to 1000 Hz, spectral flatness, loudness dB; all per frame). Analytic tests from plan section 5 SL2: SDR of x versus 0.5x is 6.02 dB, SI-SDR ignores gain, residual of exact stems below -100 dB and equals a missing sine's level to 0.1 dB, features on clicks / sine / noise, a mutation check (swap ref and est). Maths note for every formula in the docstring and params.py.
```
- **SL3:**
```
Start StemLab section SL3 (datasets, splits, synthetic mixer, license log). Attached: STEMLAB_PLAN.md and the latest STEMLAB zip. Build stemlab/datasets.py (Dataset / TrackRef interface, loaders for MUSDB18-HQ and MoisesDB with a stem-name mapping table, a folder loader for my own songs with stems, fixed hash-based 70 / 15 / 15 split stored in an index, training_tracks() never returns the test split) and stemlab/synth.py (make_mix with seeded random gains, small offsets, optional reverb and soft limiter on a stem). Fill the dataset rows in docs/STEMLAB_LICENSES.md from the real license texts (search the web or ask me to paste them; if unread, mark NOT VERIFIED and keep the dataset disabled). Tests on a tiny fake dataset written by the test: stable disjoint split, no test-split leak (mutation check), synthetic mix equals the sum of its stems with the recorded gains to 1e-6, same seed gives identical output. Nothing is downloaded by tests.
```
- **SL4:**
```
Start StemLab section SL4 (model interface, registry, downloader, runtime). Attached: STEMLAB_PLAN.md and the latest STEMLAB zip. Build stemlab/models/base.py (SeparatorModel with name, version, stems, sample_rate, chunk_samples, ram_estimate_mb, load / unload / separate_chunk, a separate() helper using chunking, has_builtin_tta flag; FakeModel with settable error and delay), registry.py (descriptors with family, stem tags, source URL, SHA-256, license row id, RAM estimate), download.py (checksum-verified, offline-safe, no partial files), runtime.py (backend choice torch CPU / ONNX Runtime / OpenVINO, free_ram_mb with psutil or a fallback, guard(model) with a safety-margin setting). Tests as in plan section 5 SL4 including the weakref unload test, the no-network-when-present test and a checksum mutation check. No heavy library may be needed.
```
- **SL5a:**
```
Start StemLab section SL5a (BS-RoFormer adapter). Attached: STEMLAB_PLAN.md and the latest STEMLAB zip. First read the current official page and license of the BS-RoFormer family checkpoints you will register (search the web; if you cannot, I will paste links and license text), and fill their rows in docs/STEMLAB_LICENSES.md (NOT VERIFIED means disabled). Build stemlab/models/bs_roformer.py as a SeparatorModel adapter only translating the model's own input / output; add the dereverb variant as its own registry entry. Settings (chunk, overlap, CPU thread count) in params.py. Tests with a tiny stand-in network of the same shapes (skip when torch is missing): shape handling, chunk edges, stem names, unload. The real checkpoint is checked by me in QA SQ1.
```
- **SL5b:**
```
Start StemLab section SL5b (HT-Demucs adapter). Same method as SL5a: read the current official page and license first and fill the rows, then an adapter in stemlab/models/htdemucs.py for the fine-tuned 4-stem checkpoints and the 6-stem variant as a separate row flagged less reliable on guitar and piano. It has built-in shift averaging, so set has_builtin_tta and make chunking.shift_average skip it. Stand-in network tests only; the real checkpoint is my QA SQ1.
```
- **SL5c:**
```
Start StemLab section SL5c (MDX-Net specialists and dereverb). Same method as SL5a: read each community checkpoint's source and license first (any without a clear license stays disabled). Build stemlab/models/mdx_net.py using ONNX Runtime so my Intel GPU path (DirectML / OpenVINO) can be tested in QA SQ2; registry rows say what each specialist is for. Stand-in ONNX model tests (skip when onnxruntime is missing).
```
- **SL6:**
```
Start StemLab section SL6 (cache and job runner). Attached: STEMLAB_PLAN.md and the latest STEMLAB zip. Build stemlab/cache.py (key from audio hash + model name / version / checksum + relevant settings + chunk plan; float WAV plus JSON; get / put / has / evict_oldest) and stemlab/jobs.py (a separate spawned process per job so the Tk app and audio engine never share its memory or GIL; progress messages with stage, model, chunk i of n, elapsed, estimate; cancel; resume from the cache; stem_job.json at the end; one job at a time). FakeModel tests from plan section 7 SL6: same key same inputs, changed setting or version changes it, cache hit skips the model call, killed job resumes and calls the model only for missing chunks, cancel under a second, monotonic progress, no worker left behind, mutation check on the key.
```
- **SL7:**
```
Start StemLab section SL7 (recipes, combiner, residual). Attached: STEMLAB_PLAN.md and the latest STEMLAB zip. Build stemlab/recipe.py (graph of (model, input) nodes where input is the mix or an earlier node's stem; per final stem a list of (node, stem, weight); validation; built-in recipes fast / balanced / maximum; cascade for far-apart sounds, parallel on the full mix for overlapping ones, as a documented default) and stemlab/combine.py (normalised weighted average, reinsert_residual so stems plus residual equal the mix, setting for target stem or a separate residual track). Tests with FakeModels: validation catches cycles and missing inputs; cascade beats parallel in a planted leak case and the reverse in a planted overlap case; stems plus residual equal the mix to 1e-6; mutation check on weight normalisation.
```
- **SL8:**
```
Start StemLab section SL8 (benchmark harness). Attached: STEMLAB_PLAN.md and the latest STEMLAB zip. Build stemlab/bench.py: run a recipe over a dataset split, per-track and per-stem SDR / SI-SDR / residual, time and peak RAM, JSON plus a markdown table, a paired comparison with a confidence interval across songs, a baseline.json and a command that exits non-zero when a change makes the baseline worse than a tolerance. Tests on a synthetic dataset with FakeModels of known quality: expected order, a planted 1 dB gain is detected, a planted zero difference is not, regression command fails on a worse baseline, mutation check (compare without pairing).
```
- **SL9:**
```
Start StemLab section SL9 (rule-based time-varying blender). Attached: STEMLAB_PLAN.md and the latest STEMLAB zip. Build stemlab/blend_rules.py: frames of blend_frame_s (1 s, hop 0.5 s), per candidate a trust score from agreement with the other candidates, residual contribution, role fit (profiles in params.py) and a per-stem model prior; softmax with a temperature setting; Hann crossfade between frames with a maximum weight change rate; optional sum-to-mix consistency; vectorised NumPy. Tests: two FakeModels with a planted error in seconds 10 to 12 (weight on the clean one above 0.8 there, about equal elsewhere); silent or wildly wrong candidate gets near-zero weight; weights sum to 1 every frame; rate limit holds (analytic bound); single candidate passes through bit-exactly; mutation checks on the rate limit and the agreement sign.
```
- **SL10:**
```
Start StemLab section SL10 (smart blender data). Attached: STEMLAB_PLAN.md and the latest STEMLAB zip. Build stemlab/features.py (fixed-length per-frame, per-candidate vector: rule features, the candidate's stem_features, loudness, busyness, position, model id one-hot) and stemlab/oracle.py (best non-negative sum-to-one weights per frame from the TRUE stems by NNLS, plus oracle SDR as the upper bound of any blender), and a table builder writing stem_data/blend_table/*.npz that refuses the test split. Tests: true stem = 0.3 A + 0.7 B returns (0.3, 0.7) to 1e-6; weights non-negative and sum to 1; oracle SDR never below the best single candidate; builder refuses the test split; finite features for silent frames; mutation check (allow negative weights).
```
- **SL11:**
```
Start StemLab section SL11 (smart blender training and fallback). Attached: STEMLAB_PLAN.md and the latest STEMLAB zip. Build stemlab/smart_blend.py: choose by validation score between gradient-boosted trees or a random forest (scikit-learn, optional) and a tiny network (NumPy or torch); predict per-frame weights (softmax) with the same smoothing and bounds as SL9; evaluate once on the test split; choose_blender() falls back to the rule blender when the model file is missing, mismatched, or not better than the baseline by the margin in params.py; write smart_blend_card.json (training track ids, seed, features version, scores versus baseline with the paired confidence interval). Tests on synthetic data with a learnable rule; reproducible seeds; fallback on a corrupted file with one log line; an access log proves the test split was never read during training (mutation check: let the trainer read it, the leak test must fail). If the oracle bound from SL10 is small, say so in the handoff.
```
- **SL12:**
```
Start StemLab section SL12 (the Stems tab). Attached: STEMLAB_PLAN.md, the latest STEMLAB zip, tabs.py, tab_lab.py, ui_theme.py, scroll_frame.py, tests/test_phase10_lab_tab.py. Build CODE/tab_stems.py following tab_lab.py: pick a song, quality tier (fast / balanced / maximum), blender (rules / smart / auto), START / CANCEL, progress with stage text and time estimate, free-RAM readout, produced stems list with play / solo / mute (played in the tab with its own sounddevice output, not through the audio engine), residual readout, OPEN FOLDER. If stemlab or a library is missing, show what to install and nothing else. Jobs run only in the SL6 process; pure functions for texts and names so tests need no Tk. The ONLY old-file edits: add "stems" as the 8th entry of TAB_NAMES in tabs.py and change 7 to 8 on line 188 of tests/test_phase10_lab_tab.py; list both in the handoff. Tests under Xvfb (skipped without a display): builds with and without stemlab importable, no model call at build, START with a FakeModel fills the list, CANCEL works, closing the app terminates the worker. Old failing set must be unchanged.
```
- **SL13:**
```
Start StemLab section SL13 (blind A/B listening tool). Attached: STEMLAB_PLAN.md, the latest STEMLAB zip, tab_stems.py. Build stemlab/ab_test.py (no Tk): two versions of the same stem or mix over a time range, loudness-matched to 0.1 dB, seeded random X / Y assignment recorded, 5 to 10 s excerpts, N rounds, choice log, preference count with an exact binomial sign-test p-value, no reveal before the end; add the panel to the Stems tab (instant X / Y switching from the same position, "which is cleaner?"). Tests: loudness match, same seed same assignment, balanced assignment, p-value equals the exact binomial for known counts, mutation check (skip the loudness match).
```
- **SL14:**
```
Start StemLab section SL14 (export to a looper project). Attached: STEMLAB_PLAN.md, the latest STEMLAB zip, project_io.py and track.py (READ ONLY, do not edit), tab_stems.py. First read project_io.py and track.py and copy the project.json schema exactly. Build stemlab/export_project.py: one track per stem, all starting at 0, names like "Song - vocals", plus a sidecar stem_roles.json (role per track; no 3D positions, that is Phase 2). Add an EXPORT TO LOOPER button to the tab. Tests: round trip through the real project_io.load_project (track count, lengths, sample rate, names, bit-exact audio); stems plus residual equal the mix to 1e-6; mutation check (off-by-one length).
```
- **SL15:**
```
Start StemLab section SL15 (docs and release). Attached: STEMLAB_PLAN.md and the latest STEMLAB zip. Fill docs/STEMLAB_LICENSES.md and docs/STEMLAB_QA.md from the handoffs and from the results I paste (SQ0 to SQ7), write a README section "Stem separation (optional)" with a quick start (install requirements-stems.txt, download models, first song), add a CHANGELOG entry, the model table with my real timings, the benchmark table and the smart blender result (win, or "rules stay default"), run the full unittest suite and report the failing set against the old one.
```

## Notes for you

- If a chat says it cannot reach the internet for model pages, paste the official page link and the license text into the chat; do not let it guess a checkpoint name or checksum.
- If a section does not fit in one session, the chat stops at a clean point and says what is left. Run it again with the same prompt plus "continue from HANDOFF_stemlab_<ID>.md".
- Paste your real-PC results (SQ0 to SQ7) at the start of the session that needs them (SL8 needs SQ1 and SQ2, SL11 needs SQ3, SL15 needs all).

## SESSION PROTOCOL (every session follows this; the one-line start prompt points here)

You have no memory of earlier chats; everything is in the attached files. Finish your section in this one session.

**Read (keep it short).** This file's "Common preface" and your section's start prompt; `STEMLAB_PLAN.md` sections 0, 2, 3 and only your section; the latest `HANDOFF_stemlab_*.md`. Do not read other files in full (use grep / head). Never re-read a file you already read.

**Work efficiently.**
1. Plan in about 5 lines of thinking, then build. No long explanations in the chat.
2. Write each file once, complete, with create_file; never print whole files in the chat; edit with small str_replace changes, not rewrites.
3. Order: params, code, tests, run new tests, fix, run the old suite once, handoff, zip.
4. Run tests in as few commands as possible; show only failures and the final counts.
5. Do not ask questions. If something is unclear, choose the safest option, write it under "Decisions to veto" in the handoff, and continue. Ask only if completely blocked (a required file is missing), and then ask ONE question.
6. Budget: about 600 lines of new code including tests. If running out of room, STOP at a clean point (everything written passes its tests), still produce the handoff and zip, and list what is left under "Open". Never end without the zip.

**Never.** Invent a model name, checksum, URL or license (look it up, or write NOT VERIFIED and keep it disabled). Claim a real-model result (those are my SQ rows). Delete, rewrite or clean up anything outside your section.

**Deliver, in order.** (1) New tests pass; report old-suite failures before and after. (2) `CODE/docs/HANDOFF_stemlab_<ID>.md`: built, files changed, decisions to veto, results (test counts, mutation checks), known gaps, what I must do on my PC. (3) `STEMLAB_<ID>.zip` with only new or changed files in the same layout, no stem_data, caches or logs. (4) Present the zip and the handoff, then a reply of at most 8 lines: done, open, and what to attach to the next session.

**If I say "continue":** read the latest handoff's "Open" list and finish only that.

## Using ONE project zip (simplest way)

You may attach only the project zip (for example `PROJECT_v066_stemlab_plan.zip`) to every session instead of the separate files listed in the board. The session must NOT read or print the whole zip: list it with `unzip -l`, then read only the files its section needs with `unzip -p` or by extracting those few files into a work folder. After each session, unzip its `STEMLAB_<ID>.zip` over your project folder, re-zip the project, and attach that new project zip to the next session. Rule: do not touch or re-read the big historical folders (RESEARCH, DELIVERABLES, figures, logs, .spatial_cache).
