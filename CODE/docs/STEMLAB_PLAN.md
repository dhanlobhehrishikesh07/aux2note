# StemLab Plan: smart multi-model stem separation (new Stems tab)

> **v071 update (22 Dec 2026).** This plan was written on v065 and is now added to v071. Nothing is built yet.
> Since v065: Desk Hex (v068, v069), output-only mode (v070), speed/drift fixes (v071).
> Before SL0, run the old tests on your PC and save the list of failures; that list is the baseline, not the single known failure named below.
> SL1: read `track.decode_audio_file()` and `resample_buffer()` in `track.py` before writing new decode or resample code.
> SL14: `project_io.load_project()` now takes `target_sample_rate`; attach the v071 `project_io.py` and `track.py`.


Date: 19 Dec 2026. Status: PLAN ONLY (nothing built). Work board and start prompts: `HANDOFF_stemlab_plan.md`.
Based on: PROJECT_v065_desk_quad_phaseE. Desk Quad Phase F is NOT blocked by this plan and does not depend on it.

## 0. At a glance

**Goal (Phase 1 of the stem project).** Give the tool a normal stereo song (file) and get back clean stems (vocals, drums, bass, guitar, piano, other) of the highest accuracy that open-source models allow, with the least bleed. Offline, quality first, time is not a constraint. The stems load into the looper as tracks, so the existing 3D / quad engine can place them.

**How (the idea in six lines).**
1. Several open-source separation models (BS-RoFormer family, HT-Demucs, MDX-Net specialists, dereverb models) sit in a **model registry**.
2. A **recipe** says per stem which models run and in what order. Sounds that are far apart (vocals vs. drums and bass) are split in a **cascade**; sounds that overlap (guitar / piano / synth, lead / backing vocal) run in **parallel**, every model seeing the full mix, so one early error cannot spread.
3. The models' answers are **blended per stem and per second** (smooth crossfades), using how much the models agree, how well the stems add back to the original mix, and whether each stem still "looks like" its role.
4. The first blender is rule-based (the baseline). The **smart blender** is a small trained model that predicts the best weights, trained on public datasets that have the true stems (MUSDB18-HQ, MoisesDB) and on synthetic mixes. It is used only if it beats the rules on songs it never saw.
5. Everything is measured (SDR, SI-SDR, residual) and can be **A/B listened** (blind, level-matched).
6. All of it is a new package `stemlab/` and a new **Stems tab**. Nothing old is changed except one list entry and one test number (section 3).

**Not in this plan.** Real-time / low-latency separation and picture-based placement (Phases 2 and 3, section 12). Hardware output (the 4-channel device is bought separately; Desk Quad M40).

## 1. Facts and assumptions

| Item | Value | Source |
|---|---|---|
| Laptop | Intel Core i7-13620H (6P + 4E cores, 16 threads), 15.6 GB RAM (about 9 GB in use at idle with browsers), Intel UHD Graphics with 7.8 GB shared memory, NVMe SSD | Task Manager screenshots, 19 Dec 2026 |
| Desktop GPU | GeForce 210 (too old for AI) | you |
| Free-tier Claude sessions | small context, limited tool time, no GPU, may have no internet to model hosts | assumption, drives sections 2 and 4 |
| Model families | BS-RoFormer (best overall in the 2023 challenge and listed as state of the art in 2026 toolkits), HT-Demucs (strong, best vocal score in one 2026 benchmark), MDX-Net (community specialists), dereverb and refinement models | web search 19 Dec 2026; re-check at SL5 |
| Typical quality | about 10 dB SDR class on the standard test; bleed and artifacts never fully vanish | literature |
| Compute guess | 5 to 15 min per song for one big model on this CPU; ensembles multiply it | **estimate, not measured**; SQ2 measures it |

Everything marked estimate is a guess until the real-PC rows (section 11) are filled.

## 2. Design rules (read before every session)

1. **Isolation.** All new code lives in `CODE/stemlab/` (package) plus one new tab file `CODE/tab_stems.py`. No old module imports `stemlab`. Only `tab_stems.py` does, lazily, inside try/except; if the optional libraries are missing the tab shows a clear message and the rest of the app works exactly as before.
2. **Old files that may be edited (the complete list).** `tabs.py` (add `"stems"` to `TAB_NAMES`, done only in SL12) and `tests/test_phase10_lab_tab.py` (one number, 7 becomes 8, only in SL12). Nothing else. Not `audio_engine.py`, not any `spatial_*`, not `project_io.py` (read only).
3. **Old tests stay green.** After every session the old suite gives the same result as before (1 known failure: `test_panel_public_names_still_exist`; one flaky timing test). Golden tests bit-exact.
4. **Free-tier sized sessions.** One section = one session. A session attaches only the files named in its "Attach" line, never the whole 14 MB zip. About 600 lines of new code including tests is the ceiling.
5. **Fake models in tests.** Free-tier sandboxes cannot run real separation. Every section is tested with small synthetic signals and a `FakeModel` (known, exact behavior). Real models are checked on your laptop in the QA rows (section 11).
6. **Light core, heavy edges.** Core modules (audio I/O, chunking, metrics, datasets, recipes, blending, cache) need only `numpy`, `scipy`, `soundfile`. Anything needing `torch`, `onnxruntime` or `openvino` is imported lazily inside the adapter, and its tests skip when the library is missing. Heavy and optional libraries go in `requirements-stems.txt`, never in `requirements.txt`.
7. **Every number is a setting.** Chunk length, overlap, crossfade time, weights, thresholds: each is an entry in `stemlab/params.py` (same style as the project's registry: name, default, min, max, unit, one-line maths note). Not in `spatial_params.py`.
8. **Every formula has an analytic test** (known answer), and every combination logic has **mutation checks** (break the code on purpose, a test must fail), as in the Desk Quad phases.
9. **No silent changes of results.** Every output records which models (name, version, checksum), which recipe and which settings made it (`stem_job.json`).
10. **One machine of truth for memory.** One model in memory at a time; unload and free before the next; refuse to start a model whose size would leave less than a safety margin of free RAM (setting).
11. **Licenses.** Each model and dataset gets a row in `docs/STEMLAB_LICENSES.md` (source link, license text as read, allowed use, date checked). A model without a clear license is not added. Dataset licenses (MUSDB18 and MoisesDB are research datasets) must be checked at SL3 before anything is trained or shared.
12. **One section per zip.** Each section ends with `HANDOFF_stemlab_<ID>.md` and a `STEMLAB_<ID>.zip` containing only the new / changed files (section 14 of the board explains), so the next free-tier session can attach it.

## 3. Folder layout

```
CODE/
  tab_stems.py                  new: the Stems tab (SL12), only file that imports stemlab
  requirements-stems.txt        new: optional heavy libraries
  stemlab/
    __init__.py                 version, feature flag, optional-library check
    params.py                   settings registry (rule 7)
    audio_io.py                 decode, resample, channel handling, write WAV   (SL1)
    chunking.py                 overlap-add chunker, shift averaging (TTA)      (SL1)
    metrics.py                  SDR, SI-SDR, residual, agreement, stem features (SL2)
    datasets.py                 MUSDB18-HQ / MoisesDB loaders, splits           (SL3)
    synth.py                    synthetic mixes from stems                      (SL3)
    models/
      base.py                   SeparatorModel interface, FakeModel            (SL4)
      registry.py               model list, tags, checksum, license row        (SL4)
      download.py               fetch + verify checkpoints, offline-safe        (SL4)
      runtime.py                backend choice (torch CPU / ONNX / OpenVINO), RAM guard (SL4)
      bs_roformer.py            adapter                                        (SL5a)
      htdemucs.py               adapter                                        (SL5b)
      mdx_net.py                adapter (+ dereverb)                           (SL5c)
    cache.py                    per-model output cache, keys                    (SL6)
    jobs.py                     separate-process worker, progress, resume       (SL6)
    recipe.py                   recipe description, cascade / parallel graph    (SL7)
    combine.py                  fixed-weight combiner, residual re-insertion    (SL7)
    bench.py                    run recipes on a dataset, report, baseline      (SL8)
    blend_rules.py              rule-based time-varying blender                 (SL9)
    features.py                 per-frame features for the smart blender        (SL10)
    oracle.py                   best weights from true stems (training target)  (SL10)
    smart_blend.py              small trained blender + fallback                (SL11)
    ab_test.py                  blind level-matched A/B session logic           (SL13)
    export_project.py           stems -> .llproj tracks                         (SL14)
  tests/
    test_sl_<area>.py           flat names like the rest of the project
    sl_fixtures.py              synthetic signals shared by the tests
  docs/
    STEMLAB_PLAN.md  HANDOFF_stemlab_plan.md  HANDOFF_stemlab_<ID>.md
    STEMLAB_LICENSES.md  STEMLAB_QA.md
  stem_data/                    models, caches, jobs, datasets (never in a zip; in .gitignore-style list)
```

## 4. Section overview (one free-tier session each)

| ID | Section | Needs | Output | Real PC? |
|---|---|---|---|---|
| SL0 | Skeleton, feature flag, isolation guard | nothing | package + guard tests | no |
| SL1 | Audio I/O and chunking (overlap-add, shift averaging) | SL0 | `audio_io.py`, `chunking.py` | no |
| SL2 | Metrics and stem-character features | SL0 | `metrics.py` | no |
| SL3 | Datasets, splits, synthetic mixer, license log | SL0, SL1 | `datasets.py`, `synth.py` | later (download) |
| SL4 | Model interface, registry, downloader, runtime, RAM guard | SL0, SL1 | `models/base,registry,download,runtime` | no |
| SL5a | BS-RoFormer adapter | SL4 | `models/bs_roformer.py` | yes (SQ1) |
| SL5b | HT-Demucs adapter | SL4 | `models/htdemucs.py` | yes (SQ1) |
| SL5c | MDX-Net specialists and dereverb adapter | SL4 | `models/mdx_net.py` | yes (SQ1) |
| SL6 | Output cache and separate-process job runner | SL4 | `cache.py`, `jobs.py` | no |
| SL7 | Recipes (cascade / parallel), fixed combiner, residual re-insertion | SL2, SL4 | `recipe.py`, `combine.py` | no |
| SL8 | Benchmark harness and baseline table | SL2, SL3, SL6, SL7 | `bench.py` | yes (SQ3) |
| SL9 | Rule-based time-varying blender | SL2, SL7 | `blend_rules.py` | no |
| SL10 | Smart blender data: features and oracle weights | SL2, SL3, SL9 | `features.py`, `oracle.py` | no |
| SL11 | Smart blender: training, evaluation, fallback | SL10, SL8 | `smart_blend.py` | yes (SQ4) |
| SL12 | Stems tab (UI) | SL6, SL9 | `tab_stems.py`, `tabs.py` entry | yes (SQ5) |
| SL13 | Blind A/B listening tool | SL12 | `ab_test.py`, panel in the tab | yes (SQ6) |
| SL14 | Export to looper project with default roles | SL12 | `export_project.py` | yes (SQ7) |
| SL15 | Docs, QA sheet, license sheet, release | all | docs, version note | no |

Order. SL0 first. SL1, SL2, SL3, SL4 can follow in any order (all independent). Then SL5a / b / c (any order), SL6, SL7, SL8, SL9, SL10, SL11, SL12, SL13, SL14, SL15. SL0 to SL4 and SL6, SL7, SL9, SL10 need no model download and no internet, which is why they suit the free tier. A real baseline (SL8) must exist before the smart blender (SL11) is judged.

## 5. Part A: foundations (SL0 to SL4)

### SL0. Skeleton, feature flag, isolation guard
**Goal.** An empty but importable `stemlab` package and the tests that keep the rest of the app safe.
**Attach.** `docs/STEMLAB_PLAN.md`, `tabs.py` (read only), `requirements.txt`.
**Build.** `stemlab/__init__.py` (`STEMLAB_VERSION`, `optional_libs()` returning which of torch / onnxruntime / openvino / sklearn are importable, never raising), `stemlab/params.py` (registry class with name, default, min, max, unit, note; `get`, `set` with clamping, `describe_all`; settings stored in `stem_data/stemlab_settings.json`, never in `settings.json`), `requirements-stems.txt`, `stem_data/` rules, `docs/STEMLAB_LICENSES.md` template, `docs/STEMLAB_QA.md` template.
**Tests (`test_sl_guard.py`).** Importing `stemlab` imports no torch / onnxruntime / openvino / sklearn. No old module (scan every `CODE/*.py` except `tab_stems.py`) contains `import stemlab` or `from stemlab`. `settings.json` code path untouched (hash of `settings_store.py` equals the recorded value in the test). Registry clamps and round-trips. Mutation: add an `import torch` at the top of `__init__` and the first test must fail.
**Do not touch.** Everything old.
**Done when.** New tests pass; old suite unchanged.

### SL1. Audio I/O and chunking
**Goal.** Read any common audio file to float32 stereo at the model sample rate and process long audio in overlapping chunks without seams.
**Attach.** `stemlab/` (from SL0), the plan.
**Build.** `audio_io.py`: `load_audio(path) -> (x[2,N], sr)` using `soundfile` (wav, flac, ogg; mp3 where the installed libsndfile supports it, else a clear message naming `ffmpeg` as the fallback and an optional ffmpeg call, no crash), mono to stereo, more than two channels to the first two with a warning, `resample(x, sr_in, sr_out)` with `scipy.signal.resample_poly`, `write_wav` 32-bit float. `chunking.py`: `chunk_plan(n, chunk, overlap)`, `process_in_chunks(x, fn, chunk, overlap, window)` with a Hann-squared or Hann window so that overlapped windows sum to exactly 1, and `shift_average(x, fn, shifts)` (time-shift test-time augmentation: shift by a few ms, process, un-shift, average; plus optional polarity flip).
**Tests (`test_sl_chunking.py`).** Identity `fn` returns the input within 1e-6 for lengths that are and are not multiples of the chunk, for chunks shorter than the audio and longer than it. Window sum equals 1 to 1e-9. Shift average of a linear `fn` equals `fn`. Resampling a 1 kHz sine keeps its frequency and level within 0.1 dB. Mutation: wrong window normalisation makes the identity test fail.
**Done when.** Passes; memory use stays flat for a 10-minute synthetic input (test measures peak array count, not the OS).

### SL2. Metrics and stem-character features
**Goal.** The measuring stick for everything later, with analytic tests.
**Attach.** `stemlab/`, the plan.
**Build.** `metrics.py`: `sdr(ref, est)` (the challenge definition: 10 log10 of reference energy over error energy, with a small epsilon), `si_sdr`, `nsdr`, `residual_db(mix, stems)` (energy of mix minus sum of stems relative to the mix), `agreement(stem_a, stem_b, frame)` (per-frame distance between two models' versions of the same stem, a number from 0 = identical upward), and `stem_features(x, sr, frame)` returning per-frame: percussive ratio (median-filter harmonic / percussive split), low-frequency energy ratio (below 150 Hz), pitch clarity (normalized autocorrelation peak in 80 to 1000 Hz), spectral flatness, loudness (RMS dB).
**Tests (`test_sl_metrics.py`).** SDR of identical signals is very high and of x versus 0.5x is 6.02 dB (analytic: error equals 0.5x so the ratio is 4). SI-SDR ignores a gain. Residual of exact stems is below -100 dB; of stems missing a known sine, equals the sine's level to 0.1 dB. Percussive ratio is high for clicks and low for a sine; low-frequency ratio is about 1 for a 60 Hz sine and about 0 for 4 kHz; pitch clarity is high for a sine and low for white noise. Mutation: swap ref and est in `sdr` (must fail the 6.02 dB test).
**Done when.** Passes. Every formula's maths note is in `params.py` or the docstring.

### SL3. Datasets, splits, synthetic mixer, license log
**Goal.** Ground truth for tuning and for training the smart blender, without breaking any license.
**Attach.** `stemlab/`, the plan.
**Build.** `datasets.py`: loader interface `Dataset.tracks() -> list[TrackRef]`, `TrackRef.load() -> (mix, stems dict, sr)`, loaders for **MUSDB18-HQ** (wav stems: vocals, drums, bass, other) and **MoisesDB** (more stems, mapped to the project's stem names by a table), a folder loader for the user's own songs with stems. **Fixed split** by a hash of the track id (train 70 %, validation 15 %, test 15 %), stored in the dataset index so it can never change by accident; the test split is never used for training (a function `training_tracks()` simply does not return it). `synth.py`: `make_mix(stems, rng, gain_range_db, ...)` random gains, small random time offsets, optional reverb on one stem, optional mastering-style soft limiter, deterministic by seed; used to enlarge training data and to build edge cases (loud drums over quiet vocals, and so on). `docs/STEMLAB_LICENSES.md`: dataset rows, written from the actual license texts (a web search or the user's paste; if it cannot be read, the row says "NOT VERIFIED" and the dataset stays disabled).
**Tests (`test_sl_datasets.py`).** Loaders on a tiny fake dataset folder written by the test. Split is stable across runs and machines, disjoint, and the test split is absent from `training_tracks()`. Synthetic mix: sum of its stems with the recorded gains equals the mix to 1e-6; the same seed gives bit-identical output; different seeds differ. Mutation: put a test track into training and the leak test must fail.
**Done when.** Passes. Downloading the real datasets is a user step (QA SQ0) and is documented; nothing is downloaded by the tests.

### SL4. Model interface, registry, downloader, runtime
**Goal.** One clean way to plug any separation model in, so models can be added without touching the pipeline.
**Attach.** `stemlab/` (with `audio_io.py`, `chunking.py`), the plan.
**Build.** `models/base.py`: `SeparatorModel` (attributes `name`, `version`, `stems`, `sample_rate`, `chunk_samples`, `ram_estimate_mb`; methods `load()`, `unload()`, `separate_chunk(x[2,N]) -> dict[stem, x[2,N]]`; a `separate(x, sr)` helper that resamples, chunks, and calls it), and `FakeModel` (a known, exact separator for tests: for example "vocals = left minus right, drums = high-passed part, bass = low-passed part" on synthetic mixes, with settable error and delay). `registry.py`: model descriptors (name, family, stems it is good at as tags, source URL, SHA-256 of the checkpoint, license row id, RAM estimate), listing, lookup. `download.py`: fetch to `stem_data/models/` with progress, verify checksum, refuse on mismatch, **offline-safe** (if a file is present and verified, no network call; if the network is down the error message says which file to place where). `runtime.py`: backend choice (torch CPU, ONNX Runtime with CPU or DirectML, OpenVINO), `free_ram_mb()` using `psutil` if present else a fallback, and `guard(model)` which refuses to load when free RAM minus the estimate is below the safety margin setting.
**Tests (`test_sl_models.py`).** FakeModel separates a synthetic mix; `separate` with chunks matches the unchunked result within 1e-6; load / unload cycles leave no reference (weakref test); checksum mismatch raises and leaves no partial file; the offline path makes no network call (patch the network function and assert it is not called); RAM guard refuses a model that is too large and allows a small one. Mutation: skip the checksum check and the mismatch test fails.
**Done when.** Passes with no heavy library installed.

## 6. Part B: real models (SL5a to SL5c)

All three share this method. **First** read the model's current official page and license (web search, or the user pastes the link and the license text if the session has no internet); record both in `docs/STEMLAB_LICENSES.md`; do not use weights whose license forbids personal use. **Then** write the adapter so it only translates the model's own input and output to `SeparatorModel`. **Tests** use a tiny stand-in network with the same shapes (a few thousand parameters, random fixed weights) to check shape handling, chunk edges, stem naming and unloading; they skip when `torch` is missing. The real checkpoint is exercised in QA SQ1 on the laptop.

### SL5a. BS-RoFormer adapter
Vocals, instrumental or multi-stem checkpoints from the BS-RoFormer family, plus the dereverb variant as a separate registry entry (`bs_roformer_dereverb`, vocal clean-up). Chunk length, overlap and the torch inference mode (no grad, float32, CPU threads count as a setting) in `params.py`. Registry rows carry the stems each checkpoint outputs.

### SL5b. HT-Demucs adapter
The fine-tuned HT-Demucs checkpoints (4 stems; the 6-stem variant as a separate row, flagged "less reliable on guitar and piano"). Handles the model's own segment length and its internal overlap rules; a setting chooses its "shifts" count (it already has shift averaging, avoid doing it twice: the adapter reports `has_builtin_tta=True` and `chunking.shift_average` skips it).

### SL5c. MDX-Net specialists and dereverb
ONNX-based community checkpoints (for example instrumental / vocal specialists, and a drums or bass specialist where a good one exists). This adapter uses ONNX Runtime so it can test the Intel GPU path (DirectML / OpenVINO) in QA SQ2. Registry rows record "specialist for: ...".

**Done when (each).** Adapter tests pass (stand-in network); descriptor row complete; license row filled or marked NOT VERIFIED (then disabled).

## 7. Part C: pipeline (SL6, SL7, SL8)

### SL6. Cache and job runner
**Goal.** Never repeat expensive work; never freeze the app.
**Attach.** `stemlab/` (models/base, audio_io), the plan.
**Build.** `cache.py`: key = SHA-256 of (audio samples hash, model name + version + checksum, relevant settings, chunk plan); stores each model's stems as 32-bit float WAV plus a JSON; `get`, `put`, `has`, `size`, `evict_oldest(limit_gb)`. `jobs.py`: a job is (song, recipe, quality tier); a **separate process** (`multiprocessing`, spawn) runs it so the Tk app and the audio engine never share its memory or GIL; progress messages (stage, model, chunk i of n, elapsed, estimated remaining) over a queue; cancel; **resume** after a crash or cancel from the cache; `stem_job.json` written at the end (rule 9). One job at a time; a second is queued.
**Tests (`test_sl_jobs.py`).** Same inputs give the same key; a changed setting or model version changes it; a cache hit skips the model call (FakeModel call counter); a job killed half-way resumes and calls the model only for the missing chunks; cancel returns within a second and leaves a valid cache; progress is monotonic; the worker process is gone after the job. Mutation: key ignores the model version and the key test fails.
**Done when.** Passes with FakeModel only.

### SL7. Recipes, fixed combiner, residual re-insertion
**Goal.** Describe what runs in which order, then combine the results (first with fixed weights).
**Attach.** `stemlab/` (models/base, metrics, cache), the plan.
**Build.** `recipe.py`: a recipe is a small graph (JSON / dataclass): nodes = (model, input), where input is `mix` or the output stem of an earlier node ("instrumental from node A"), and for each final stem a list of `(node, stem, weight)` sources. Helpers build the **built-in recipes**: *fast* (one model, 4 stems), *balanced* (cascade: vocals specialist, then drums / bass specialists on the instrumental, then a multi-stem model splits the remainder in parallel with a second multi-stem model), *maximum* (balanced plus a second and third model per stem with shift averaging). The cascade-or-parallel rule of thumb is a documented default, not a law: far apart sounds (vocals vs. bass / drums) cascade; overlapping sounds (guitar, piano, synths, lead vs. backing vocal) run parallel on the full mix. `combine.py`: `combine(stems_per_source, weights)` weighted average per stem; `reinsert_residual(mix, stems, target="other")` which puts the leftover (mix minus sum of stems) into one chosen stem or into a separate `residual` track, so that **stems always add back to the original mix** (setting chooses; default keeps a separate residual so nothing is hidden).
**Tests (`test_sl_recipe.py`).** A recipe validates (no cycles, every input exists, every final stem has sources). With FakeModels of known behavior the *cascade* recipe gives a better drums stem than the parallel one when the fake vocal model leaks into drums in a controlled way, and the reverse for a controlled overlap case (this proves the rule on synthetic data, not on music). Weighted average of equal weights equals the mean; weights are normalised. With re-insertion on, stems plus residual equal the mix to 1e-6. Mutation: weights not normalised makes the sum test fail.
**Done when.** Passes; built-in recipes load and validate.

### SL8. Benchmark harness and baseline table
**Goal.** A fair, repeatable score table before any smart blending is allowed to claim anything.
**Attach.** `stemlab/` (datasets, metrics, recipe, combine, cache, jobs), the plan.
**Build.** `bench.py`: run a recipe over a dataset split, per-track and per-stem SDR, SI-SDR, residual, plus time per song and peak RAM; write `bench_<recipe>_<date>.json` and a markdown table (stems as columns, recipes as rows, mean and median, the number of songs); `compare(a, b)` with a paired difference and a simple confidence interval across songs so a tiny gain on few songs is not reported as a win; a `baseline.json` that stores the accepted reference numbers and a command that fails (non-zero) when a change makes the baseline worse than a tolerance. Works on any `Dataset`, including a tiny synthetic one for tests.
**Tests (`test_sl_bench.py`).** On a synthetic dataset with FakeModels of known quality the table shows the expected order; paired comparison detects a planted 1 dB improvement and does not report a planted zero difference (fixed seeds); regression command fails when the baseline is made worse. Mutation: compare without pairing and the planted-zero test fails.
**Real PC.** QA SQ3 runs the three built-in recipes on a small number of real test songs and records the table and the timings in `STEMLAB_QA.md`. These numbers are the real baseline.

## 8. Part D: smart blending (SL9, SL10, SL11)

### SL9. Rule-based time-varying blender (the baseline blender)
**Goal.** Blend several models' versions of each stem with weights that change smoothly in time.
**Attach.** `stemlab/` (metrics, combine, recipe), the plan.
**Build.** `blend_rules.py`: frames of `blend_frame_s` (default 1 s, hop 0.5 s, from `params.py`). Per frame and per candidate (a model's version of a stem) a **trust score** from rule features: (1) agreement with the other candidates (a version far from all others gets less trust, a robust "median-like" pull), (2) residual contribution (does adding this version bring the sum of stems closer to the mix), (3) role fit (drums candidates should be percussive, bass candidates low, vocal candidates pitched; a score of how well the candidate's `stem_features` match the role's profile, profiles in `params.py`), (4) model prior per stem (static weight from the registry tags, for example the vocal specialist is trusted more for vocals). Scores become weights by a softmax with a temperature setting; weights are crossfaded between frames (Hann) so changes are smooth (no weight may change faster than a setting allows, to avoid pumping); an optional **consistency step** keeps the four stems summing to the mix (the residual rule of SL7). Everything is vectorised NumPy; a 5-minute song blends in seconds.
**Tests (`test_sl_blend_rules.py`).** Two FakeModels, one clean and one with a planted error in seconds 10 to 12: the blend leans on the clean one in those seconds (weight above 0.8) and is about equal elsewhere. A candidate that is silent or wildly off gets near-zero weight. Weights sum to 1 in every frame; no weight step exceeds the rate limit (analytic bound); output length equals input; single candidate passes through bit-exactly. Mutation: remove the rate limit and the smoothness test fails; flip the agreement sign and the planted-error test fails.
**Done when.** Passes; SL8 can score "recipe + rule blender" (the real baseline in SQ3).

### SL10. Smart blender data: features and oracle weights
**Goal.** Build the training table. Nothing is trained yet.
**Attach.** `stemlab/` (datasets, synth, metrics, blend_rules, cache), the plan.
**Build.** `features.py`: for each frame and candidate, a fixed-length feature vector: the rule features of SL9 (agreement, residual contribution, role fit parts), the candidate's own `stem_features`, frame loudness, how many other stems are loud (busyness), position in the song, the candidate's model id (one-hot). `oracle.py`: the **target weights** from the true stems: per frame, the non-negative weights summing to 1 that make the weighted sum of candidates closest to the true stem (non-negative least squares with a sum-to-one constraint; a closed-form or `scipy.optimize.nnls` per frame). It also reports the **oracle SDR**, the best any blender could reach with these candidates, which bounds what the smart blender can gain. A builder writes `stem_data/blend_table/*.npz` for training tracks (from the cache of model outputs; training and validation splits only, the test split is refused by the builder).
**Tests (`test_sl_oracle.py`).** If the true stem equals 0.3 A + 0.7 B the oracle returns (0.3, 0.7) to 1e-6; weights are non-negative and sum to 1; oracle SDR is never below the best single candidate (planted case); the builder refuses the test split; features have the same length for every frame and are finite for silent frames. Mutation: allow negative weights and the first test fails.
**Done when.** Passes. If the oracle SDR is barely above the best single model on the real data (QA SQ4), that is a **valid result**: it means smart blending cannot help much, and SL11 is then reduced to a short report.

### SL11. Smart blender: training, evaluation, fallback
**Goal.** A small model that predicts the weights, used only if it wins.
**Attach.** `stemlab/` (features, oracle, blend_rules, bench), the plan.
**Build.** `smart_blend.py`: a small model chosen by validation score among (a) gradient-boosted trees or a random forest (`scikit-learn`, optional) and (b) a tiny multilayer network (NumPy or torch, a few thousand parameters); input = frame features, output = weights (softmax). Trained on the training split, early stopped on validation, **evaluated once** on the untouched test split. Same smoothing and sum-to-one rules as SL9. **Fallback:** `choose_blender()` returns the rule blender when the smart model file is missing, when its version does not match the model registry, or when its recorded test result is not better than the baseline by the margin in `params.py`. A model card (`smart_blend_card.json`): training data ids, seed, features version, scores versus baseline with the paired confidence interval from SL8.
**Tests (`test_sl_smart_blend.py`).** On synthetic data with a learnable rule (candidate A good when the frame is loud, B otherwise) the trained model reaches a lower error than the rule blender; seeds reproduce; a corrupted or mismatched model file falls back to rules with one log line; the test split was never read during training (an access log in the data loader asserts it); output weights obey the same bounds as SL9. Mutation: let the trainer see the test split and the leak test fails.
**Real PC.** QA SQ4: build the table on the real training songs (long, run over a night), train, evaluate; fill the result, win or not, in `STEMLAB_QA.md`.

## 9. Part E: the tab and the tools (SL12, SL13, SL14)

### SL12. The Stems tab
**Goal.** A tab that runs a job and shows the stems, without risk for the rest of the app.
**Attach.** `tabs.py`, `tab_lab.py` (as the pattern), `ui_theme.py`, `scroll_frame.py`, `stemlab/jobs.py`, `stemlab/recipe.py`, `tests/test_phase10_lab_tab.py`, the plan.
**Build.** `tab_stems.py`: class `Tab(BaseTab)` with the Lab tab's structure. Controls: pick a song, pick a quality tier (fast / balanced / maximum) and the blender (rules / smart / auto), START / CANCEL, a progress bar with the stage text and the time estimate, a free-RAM readout, the list of produced stems with a play button each (played in the tab through its own simple `sounddevice` output, **not** through the audio engine), solo / mute, a residual readout, OPEN FOLDER. If `stemlab` or a library is missing the tab shows what to install (`requirements-stems.txt`) and nothing else. The heavy work always runs in the job process. Pure functions (the status text, the tier descriptions, the file naming) are plain functions so tests need no Tk. **Edits to old files:** `tabs.py` `TAB_NAMES` gets `"stems"` as the 8th entry (so it is Ctrl+8 and appears in the View menu by the existing loop); `test_phase10_lab_tab.py` line 188 changes 7 to 8. Both edits are listed in the handoff.
**Tests (`test_sl_stems_tab.py`, Tk under Xvfb, skipped without a display).** Tab builds with and without `stemlab` importable (patch the import); no network or model call at build; START with a FakeModel job fills the stem list; CANCEL works; closing the app while a job runs terminates the worker. Old suite: failing set unchanged apart from the deliberate 7 to 8 edit.
**Real PC.** QA SQ5: look at the tab on the real screen at 1366x768 and at UI scale 100 and 150 percent.

### SL13. Blind A/B listening tool
**Goal.** Judge by ear which method sounds better, fairly.
**Attach.** `stemlab/` (audio_io, metrics), `tab_stems.py`, the plan.
**Build.** `ab_test.py` (no Tk): takes two versions of the same stem (or of the whole separated mix) for a time range, **matches their loudness** (RMS or a simple LUFS-style measure over the range, gain applied to B), randomises which is shown as X and Y (seeded, recorded), picks 5 to 10 s excerpts (setting) and repeats for N rounds, logs each choice, and reports the **preference count with a sign-test p-value**. The tab panel: two buttons play X or Y from the same position (instant switch), a "which is cleaner?" answer, and the reveal at the end.
**Tests (`test_sl_ab.py`).** Loudness match within 0.1 dB; the same seed gives the same assignment; assignment is balanced over many rounds; sign-test p-value matches the exact binomial for known counts; the log never reveals A or B before the end. Mutation: skip the loudness match and the match test fails.
**Real PC.** QA SQ6: do a session comparing the rule blender with the single best model.

### SL14. Export to a looper project
**Goal.** Stems appear as tracks in the existing looper, ready for the 3D engine.
**Attach.** `project_io.py`, `track.py` (both **read only**), `stemlab/` (audio_io), `tab_stems.py`, the plan.
**Build.** `export_project.py`: writes a `.llproj` (zip with `project.json` and one WAV per track, exactly the format `project_io.save_project` writes; the session first reads `project_io.py` and `track.py` and copies the schema, with a test that loads the result with `project_io.load_project`). One track per stem, all starting at 0, sample rate as the project's, names like "Song - vocals". **Default roles** are written as track names / a sidecar `stem_roles.json` (role per track: vocals, drums, bass, guitar, piano, other, residual) so a later phase can place them; it does **not** set 3D positions (that is Phase 2 and the spatial engine's business). The tab gets an EXPORT TO LOOPER button and an "open in the app" hint (File > Open).
**Tests (`test_sl_export.py`).** Round trip through the real `project_io.load_project`: track count, lengths, sample rate, names, and bit-exact audio; stems + residual sum to the mix to 1e-6. Mutation: off-by-one in the length and the round trip fails.
**Real PC.** QA SQ7: open the exported project, play it in the stereo / quad engine, listen.

## 10. SL15. Docs, QA, release
Fill `STEMLAB_LICENSES.md` and `STEMLAB_QA.md`, README section "Stem separation (optional)", `CHANGELOG.md` entry, quick-start (install `requirements-stems.txt`, download models, run the first song), the model table with the real timings from SQ2, the benchmark table from SQ3, the smart blender result from SQ4 (win or "rules stay default"), a full unittest run (old failing set unchanged), version note.

## 11. Real-PC checks (QA rows, filled by you; sessions cannot do them)

| Row | What | Expected |
|---|---|---|
| SQ0 | Download MUSDB18-HQ (and MoisesDB if license allows), check disk space and license text | datasets present, rows in LICENSES |
| SQ1 | Download each model checkpoint, checksum OK, run one 30 s clip | stems written, no crash, RAM peak noted |
| SQ2 | Time one full song per model on CPU and on the Intel GPU path (OpenVINO / DirectML) | seconds per song, peak RAM, which backend is faster |
| SQ3 | Benchmark table for fast / balanced / maximum with the rule blender on a small test set | table + timings saved; this is the **baseline** |
| SQ4 | Build the smart-blender table, train, evaluate | smart vs rules with confidence interval; keep or drop |
| SQ5 | Stems tab on the real screen (1366x768; UI scale 100 / 150) | all controls visible, no overlap |
| SQ6 | Blind A/B session, rules vs best single model, 10 rounds | preference count and p-value |
| SQ7 | Export, open in the looper, play | stems line up, sum sounds like the original |

## 12. After Phase 1 (not planned in detail)

- **Phase 2, smart placement.** Positions from the picture (people / instruments detected in frames, matched to stems by role, mapped to angles in the speaker layout, moving over time), with a role-based fallback for audio with no video. New package `stemlab/vision/`, same isolation rules.
- **Phase 3, latency.** Streaming separation with small chunks and light models, a measured quality-versus-delay table, and video / audio offset handling. Decided only after SQ2 shows what the laptop can do.
- **Output hardware.** The 4-channel device arrives separately; the Desk Quad row M40 checks it.

## 13. Risks and open items

1. **Time per song on this laptop is a guess** until SQ2. If the maximum tier needs over an hour per song, ensembles are cut to the stems where they help most (the benchmark shows where).
2. **RAM (15.6 GB, about 9 GB in use at idle).** Close browsers during a job; the RAM guard refuses a model that does not fit.
3. **Smart blender may not win.** The oracle score (SL10) bounds the possible gain before any training; if the bound is small the plan stops at the rule blender and that is a success of the method, not a failure.
4. **Licenses.** Not every strong checkpoint may be used for what you plan. Rows are checked at each adapter and dataset; a model without a clear license stays disabled.
5. **Training data size.** Public datasets are small (the standard one has 150 songs). Synthetic mixes help but can differ from real mastering; the held-out test split and your A/B ears decide.
6. **Free-tier sessions cannot run real models.** The design depends on exact fake-model tests plus your QA rows. A bug that only appears with real checkpoints is found in SQ1 and fixed in a short follow-up session.
7. **Dependency weight.** `torch` is large; the plan allows ONNX Runtime or OpenVINO only installs for the models that support them.
8. **TAB count test.** The one old test edit (7 to 8) is deliberate; it is the only change to old tests.

## 14. Zip structure for free-tier sessions

Do not attach the whole project. Each session attaches: (1) `STEMLAB_PLAN.md`; (2) the latest `STEMLAB_<ID>.zip` from the previous section, containing the `stemlab/` folder and the tests so far (small); (3) only the old files named in the section's "Attach" line. Each session returns one zip with the **same folder layout** (`CODE/stemlab/...`, `CODE/tests/test_sl_*.py`, `CODE/docs/HANDOFF_stemlab_<ID>.md`) so you can merge it by unzipping over the project. Name: `STEMLAB_<ID>.zip`. Keep `stem_data/` out of every zip.

## 15. Decisions and reasons (so no session reopens them)

| Decision | Reason |
|---|---|
| Separation runs on the **laptop** (i7-13620H, 15.6 GB RAM, Intel UHD), not the desktop | The desktop GPU (GeForce 210) cannot run modern models; the laptop CPU can run them offline. The quad speakers are a setup, not tied to one computer. |
| The 4-channel output device is bought separately and is **not part of this plan** | The laptop jack has only 2 channels. A 4-output USB sound card fixes it; Desk Quad row M40 checks it. Phase 1 output is files, so it does not wait for the device. |
| Phase 1 is **offline, quality first** | Time is free; real-time separation costs delay and quality. Real time is Phase 3, decided after measuring (SQ2). |
| **Multi-model**, best model per stem | No single model wins every stem; errors of different models partly cancel when combined. |
| **Cascade** for sounds far apart, **parallel** for overlapping sounds | Far-apart sounds hardly leak into each other, so a cascade cannot spread an error; overlapping sounds would spread an early mistake, so each model sees the full mix. A default to be checked by the benchmark, not a law. |
| Blend weights change **per second with smooth crossfades** | Trust in a model varies through a song; abrupt changes would pump and glitch. |
| **Rule blender first, smart blender second** | The rules are the baseline and the fallback; the smart one is kept only if it beats the rules on songs it never saw (SL8 baseline, SL10 oracle bound, SL11 test). |
| "Stems add up to the mix" is **not enough** to judge a blend | Two wrong stems can cancel in the sum. Use model agreement, role-fit features and the oracle on true-stem data as well. |
| Training data = **public datasets with true stems** (MUSDB18-HQ, MoisesDB) plus synthetic mixes | A trained blender needs ground truth. Licenses must be checked (SL3). |
| **A/B listening is blind and loudness-matched** | Louder sounds better to the ear, and names bias; numbers like SDR miss how it sounds. |
| Everything lives in a **new package and tab**, old code untouched | It is an experiment and must not risk the finished looper, spatial engine or Desk Quad work. Only a tab-list entry and one test number change (section 2). |
| One section per session, **fake-model tests**, real checks are the SQ rows | Free-tier chats are small and cannot run real models. |
| Memory lives in the **project files** (plan, handoffs, zip chain) | Each chat starts with no memory; only attached files carry state. |

Open questions for later: stem count default (4 or 6), the exact time per song, and whether MoisesDB's license allows your use.
