## v095 — Phase F Zero-Overrun Master: GIL-Free C99 ABI v95, Overrun-Immune Sync & Pooled Low-GIL UI (2026-12-25)

### Zero-Overrun GIL Elimination & C99 ABI v95
* **2 New GIL-Releasing C99 ABI v95 Kernels (`native/spatial_accel.c`, `spatial_native.py`):**
  * `causal_sep_mask_f32` (**Model 3 + Model 4**): Moves STFT vocal/music/drum/bass spectral masking, 7-hop sorting-network median HPR, Wiener soft-masking, and per-bin dereverb directly into C99 (`max_diff = 0.00e+00`, **`2.22x` faster**, releasing the Python GIL via `ctypes.CDLL`).
  * `gcc_phat_erb16_f32` (**Model 8**): Moves the 16-ERB cross-spectral EMA, ILD, coherence (DRR), and anti-phase rear loop into C99 (`3.81e-6` deg parity, releasing the GIL on Core 2).
* **Optional OS Process Isolation (`ai_worker_process` in `tab_audio.py`, `audio_engine.py`, `settings_store.py`, `app.py`):**
  * Added 1-click **`Isolate OS Process (0-GIL)`** toggle next to `Worker Threads` (persisted in `settings.json`) to run Model 3 in a dedicated OS process (`4S/PROC`) with zero shared GIL on multi-core systems.

### Overrun-Immune Sync & Low-GIL UI
* **Overrun-Immune `ClockDLL` + Saturation Auto-Recovery (`drift_sync.py`):**
  * Rejects anomalous callback overrun spikes (`> max(11 ms, 1.9× block_ms)`) from corrupting `period_est` / `rate_hz` (holds exact `48,000.0 Hz / 0.0 ppm` across repeated 22 ms OS stalls instead of collapsing to `47,857 Hz`).
  * Added a `2.5 s` saturation auto-recovery watchdog in `DriftEstimator` so neither `AB17X USB` nor `LIVE-PC` can stay permanently pinned at `±2000 ppm`.
* **Pooled Low-GIL `AI Live` Canvas Renderer (`tab_ai_live.py`):**
  * Replaced per-frame `canvas.delete("all")` destruction across all 4 canvases (`spec_canvas`, `stems_canvas`, `brain_canvas`, `dome_canvas`) with persistent pre-created canvas item pools updated in-place via `coords()` / `itemconfigure()`, plus a `12.5 Hz` (`80 ms`) `on_tick()` throttle to eliminate `46 ms` Tkinter GIL stalls.

---

## v094 — Phase E Precision Master: 10-Model Multi-Core Engine, Zero-Rear-Vocal PDC Fix & 4-Band C99 v94 (2026-12-25)

### Critical Wiring & Vocal-Localization Fixes
* **Exact `±0`-Sample PDC Alignment (`audio_engine.py`, `ai_stem_router.py`):**
  * Added zero-allocation `_DOAPDCDelay` so `SpatialDOA360` steering input arrives at the **exact same sample** as `uout` across `conductor_0ms`, `hybrid_2stem`, and `hybrid_4stem`, completely eliminating the `37.3 ms / 53.3 ms` Haas Precedence rear-vocal hijack and comb-filtering.
* **Protected Front Vocal Bus (`ai_stem_router.py`, `audio_engine.py`):**
  * In normal stereo `Hybrid 2S/4S` mode (`Binaural 3D Decode = OFF`), `StemDomeRouter` defers the separated vocal bus and sums it into `FL/FR` **after** 360° steering runs on the vocal-free music/FX bed — dialogue can no longer be ducked or pulled into `RL/RR`.
* **True Relative Front/Back Dry-Center Gate (`spatial_doa_decoder.py`):**
  * Seeded spectral HRTF baselines (`_concha_ema`, `_pinna_el_ema`, `_shadow_ema`) from the first active frames and removed hardcoded warm-voice rear penalties. Dry, centered, in-phase voices (`L ≈ R`) stay rock-solid in `FL/FR` (`Az ≈ 0°`, `RearP = 0%`) even when `Binaural 3D Decode` is ON, while real binaural front→back transitions still lock cleanly onto `RL/RR`.

### 3 New Precision Models (10-Model Architecture) & C99 ABI v94
* **Model 8 (`spatial_precision_models.py` — `GccPhat16BandEstimator`):** 16-ERB-band GCC-PHAT sub-sample ITD (`±2 µs` precision), IPD, ILD, and DRR estimator driving 4 independent macro spatial bands on Core 2.
* **Model 9 (`native/spatial_accel.c` v94 — `spatial_multiband4_steer_8ch_f32`):** Zero-delay complementary 4-band crossover (`140–650`, `650–2400`, `2400–6500`, `6500–14000 Hz`) steering 4 independent 6.1.2 VBAP objects simultaneously in one C99 v94 kernel (`1.88e-6` NumPy parity) with zero broadband pumping.
* **Model 10 (`spatial_precision_models.py` — `IMMCircularTracker`):** Interacting Multiple Model (Stationary `LOCK` vs. Orbital `ORBIT`) Bayes circular tracker + Cubic-Hermite sub-step interpolation for `< 0.5°` stationary lock and silk-smooth 360° arcs.

### System Polish & UX
* **Idle Silence Short-Circuit (`audio_engine.py`, `spatial_doa_decoder.py`):** Automatically bypasses heavy C99 loops when idle/paused to slash idle Core 0 load and prevent idle `fb` ticks.
* **Full Settings Persistence (`settings_store.py`, `app.py`):** Persists `dh_column_map`, `upmix_preset`, `ai_mode`, `ai_binaural_decode`, `ai_rear_focus`, `ai_height_focus`, `ai_lfe_subharm`, `ai_room_fdn`, `ai_auto_lufs`, and `ai_immersive_360` across restarts.
* **Compact `1366×768` `AI Live` Layout (`tab_ai_live.py`, `tab_setup.py`):** Tightened vertical geometry so all 10-model readouts (`M8 PHAT`, `M9 4-Band`, `M10 IMM`) and all 12 rack sliders fit cleanly on `1366×768` without clipping.

---

## v093 — Phase D Master: 7-Model Multi-Core 6.1.2 Engine (DirAC 3-Obj + Multi-Scale HPR + Cinema LFE + Adaptive 8ch FDN + Auto-LUFS) (2026-12-24)

### Research-Grade 7-Model DSP & C99 ABI v93 Upgrades
* **3 New Native C99 ABI v93 Kernels (`native/spatial_accel.c`, `spatial_native.py`):**
  * `spatial_dirac_steer_8ch_f32` — Triple-Object DirAC/SIRR 8-channel VBAP steering + rear distance air-absorption LPF (~5.5 kHz) + active rear steering + vertical ear relief + stereo silky overhead canopy (`320 Hz–9.5 kHz`).
  * `cinema_lfe_subharm_f32` (**Model 6**) — Phase-locked `/2` sub-harmonic `.1` LFE synthesizer (`28–65 Hz` theater chest-punch) gated dynamically by YAMNet Sub Impact (`Explosion / Thunder / Kick`) with speech auto-ducking so dialogue never booms.
  * `adaptive_fdn8_612_f32` (**Model 7**) — True 8-channel 6.1.2 Householder Feedback Delay Network mapped 1-to-1 to all 8 physical speakers (`FL..TR`), morphing `RT60` live between `STUDIO (0.22s)`, `CINEMA (0.55s)`, `HALL (0.92s)`, and `SKY DOME (1.10s)` from YAMNet + Silero VAD.
  * Combined Core 0 cost of **all three C99 v93 kernels**: **`~0.27 ms` / 256-blk (`5.1%` of 1 core)** with exact NumPy fallback parity (`<= 4.2e-6`).
* **Model 5 v2: Inter-Frame Per-Bin DirAC Diffuseness + 3-Object CTRV Circular Kalman (`spatial_doa_decoder.py`):**
  * Computes time-averaged cross-spectral DirAC diffuseness (`mean_diffuseness`), upgrades circular tracking to **CTRV (Constant-Turn-Rate & Velocity) + One-Euro Minimum-Jerk smoothing**, and adds **Object 3 (Dedicated Overhead Sky / Fly-By Object)** panning smoothly across `TL ↔ TR` alongside Object 1 (Primary) and Object 2 (Secondary Rear/Counter-Object).
* **Model 3: Multi-Scale Causal HPR + Wiener Refinement (`ai_worker.py`):**
  * Upgraded 4-Stem `CausalDspSeparator` with 7-hop temporal median harmonic persistence + 5-bin spectral percussive continuity + iterative Wiener soft-masking (`p = 1.6`) while preserving exact 512-sample PDC and 1.00 unity sum reconstruction.
* **Fast-Seeding Auto-LUFS Live PC Leveller (`live_pc_input.py`, `tab_audio.py`, `tab_ai_live.py`):**
  * Optional silence-gated (`< -50 dBFS`) EBU R128-style `-16 dBFS` automatic loudness leveller (`-6..+14 dB` smooth trim, `0.92` peak ceiling) that converges within ~0.5 s and freezes cleanly during silence.
* **7-Model Studio UI & Per-Core Telemetry (`tab_ai_live.py`, `tab_spatial.py`, `tab_setup.py`, `tab_layout.py`):**
  * Added live **M6 (Cinema LFE)**, **M7 (Adaptive 8ch FDN Room)**, and **Multi-Core Load (`C0 RT / C1 Stems / C2 AI / 4-Core Total`)** cards plus `LFE`, `Room`, and `Auto-LUFS` controls, and 3-object live rendering (`OBJ1`, `OBJ2`, `SKY FLYBY OBJ3`) on both Dome Radar and `3D Stage`.

---

## v092 — Phase C Master: 5-Model Multi-Core 24-Dir KEMAR HRTF-DOA, High-Accuracy Rear & Height + C99 v92 (2026-12-24)

### Multi-Core Efficiency & C99 ABI v92
* **Model 5 Dedicated Multi-Core Thread (`spatial_doa_decoder.py`, `audio_engine.py`):**
  * Moved all 360° HRTF-DOA FFTs, 24-direction template matching, sub-band ICC, and dual-object One-Euro smoothing off the Core 0 audio callback into a dedicated `Model5-HRTF-DOA-360` worker thread fed via a lock-free SPSC ring (~60 Hz update cadence, 0 ms FFT on Core 0).
* **New C99 ABI v92 Kernel `spatial_steer_8ch_f32` (`native/spatial_accel.c`, `spatial_native.py`):**
  * Performs sample-by-sample click-free gain ramping for Dual Simultaneous 3D Objects, Active Rear Steering, Front/Ear Vertical Relief, and True Stereo Band-Limited Overhead Sky Canopy (`320 Hz .. 9.5 kHz`) in **~0.23 ms total Core 0 cost (`4.3%` of 1 core — 4.3x faster than `v091`!)** with `1.76e-6` NumPy fallback parity.

### High-Accuracy Rear (`RL/RR`), Height (`TL/TR`) & Smooth 3D Paths
* **24-Direction KEMAR Acoustic Template Matcher (`spatial_doa_decoder.py`):**
  * 12 horizontal azimuths × 2 elevation planes (`0°` ear, `+45°` overhead) matching 5 physical cues (`ILD/ITD`, `2.2–5.4 kHz` concha presence, `6.2–9.8 kHz` Blauert overhead pinna peak, `9.8–15 kHz` head shadow + matrix rear, and `ICC_low - ICC_mid` mid-band coherence drop).
* **Rear-Pair Precision (`ai_rear_focus`, default `0.70`):**
  * Fuses Active Matrix `L-R`, KEMAR rear templates, mid-band ICC drop, rear hold hysteresis, and side-to-rear angular momentum so bright sounds (waterfalls, voices, storms) lock decisively into `RL/RR` and complete clean `360°` orbits without pulling back to `FL/FR`.
* **Height Precision & Realism (`ai_height_focus`, default `0.75`):**
  * Fuses Blauert `6.2–9.8 kHz` overhead pinna peak + YAMNet 521-class Semantic Sky prior + stereo overhead `TL <-> TR` panning + gentle ear-plane vertical relief (up to `-3.5 dB` when `elev > 20°`) so rain, thunder, and fly-by aircraft genuinely lift above your head.
* **One-Euro Adaptive Circular Tracker & Dual Simultaneous 3D Objects:**
  * Eliminates stationary 3D radar zig-zag while preserving smooth, low-lag curved 360° motion for **Object 1 (Primary Moving FX/Voice)** and **Object 2 (Secondary Rear/Overhead Counter-Object)**.
* **5-Model UI (`tab_ai_live.py`, `tab_spatial.py`, `tab_setup.py`, `tab_layout.py`):**
  * Added **Model 5 (`M5: 360° HRTF & HEIGHT`)** live card, `Rear` and `Height` precision sliders in `AI Live`, and Dual-Object live visualization in both Dome Radar and `3D Stage`.

---

## v091 — Phase C1 + C2: True 360° Object Immersive Engine & YAMNet 521-Class ONNX (2026-12-24)

### Phase C1: 360° Active Matrix, Binaural HRTF-Pinna DOA & Moving 3D Objects
* **New `spatial_doa_decoder.py` (`SpatialDOA360` + `compute_612_object_gains`):**
  * Sub-band **ITD** (Woodworth cross-spectral phase delay, `250-1400 Hz`) + **ILD** (`800-6000 Hz`) localization.
  * **Active Matrix 360° Surround Decoding** (Dolby Pro Logic II / Logic-7 style `M/S/Quadrature` steering) with active front-channel anti-phase ducking so rear-encoded effects cleanly move behind you to `RL/RR`.
  * **Binaural 3D Decode Mode (`ai_binaural_decode`):** HRTF pinna front-vs-back (`2-5 kHz` presence vs `6.5-10 kHz` notch) and elevation classifier tailored for headphone-binaural 3D YouTube demos (e.g., 360° voice walks, circling storms, overhead fly-bys).
  * **Causal Circular Kalman 3D Trajectory Tracker:** Smoothly tracks `(az_deg, elev_deg, obj_conf)` across `±180°` without wrap glitches, projecting moving objects onto all 8 speakers (`FL/FR/SL/SR/RL/RR/TL/TR`) via equal-power 6.1.2 VBAP with zero clicks.
* **Live 3D Object Visualization (`tab_ai_live.py`, `tab_spatial.py`):**
  * Added **`Binaural 3D Decode`** toggle and 12th rack slider **`360° Object`** (`ai_immersive_360`) in `AI Live`.
  * Live moving **`360° OBJ`** orb + motion trail rendered inside both the `AI Live` 6.1.2 Dome Radar and the `3D Stage` room.

### Phase C2: Google YAMNet 521-Class ONNX Semantic Brain & Causal HPSS
* **Real Semantic AI (`ai_conductor.py`, `tools/fetch_ai_models.py`, `ai_model_registry.py`, `tab_setup.py`):**
  * Upgraded 1-click `download_ai_models.bat` / `Setup -> 2. Download AI Models` to fetch **Google YAMNet ONNX (~15 MB, Apache 2.0)** + **`yamnet_class_map.csv`** alongside `Silero VAD v5`.
  * Built-in **AudioSet 521-Class → 6.1.2 Spatial Zone Ontology** automatically routes Rain, Thunder, Aircraft, Helicopters, Birds, and Wind overhead (`TL/TR` Sky Canopy), Crowds/Ocean/Whoosh/Tornado to the `360° Ring`, Explosions/Booms to `.1 Sub`, and Speech to the screen anchor (`FL/FR`).
  * Live detected sound event readout displayed on Model 2 card in `AI Live` and `3D Stage` HUD.
* **Causal HPSS Stem Refinement & Mount Auto-Start (`ai_worker.py`, `audio_engine.py`):**
  * Added spectral-continuity HPSS masking inside 4-Stem `CausalDspSeparator` for cleaner percussive drum vs harmonic music separation.
  * `AudioEngine.open_stream()` now automatically starts the Model 3 worker if `ai_mode` is already set to `hybrid_2stem` or `hybrid_4stem`, preventing `AI:4S[IDLE]` on relaunch.

---

## v090 — Master Reference 6.1.2 Dome, Zero-Click AI Worker & True Per-Bin Dereverb (2026-12-24)

### Audio Quality, Phase & Calibration Upgrades
* **Silky Overhead Canopy & Warm Coherent Hex Ring (`upmix_612.py`, `native/spatial_accel.c`):**
  * Added 10th STFT spectral weight `w_ht_lp` (smooth cosine roll-off `6.5 -> 15 kHz`) to remove metallic treble sizzle from `TL/TR` height speakers and keep `FL/FR` dominant and warm across all 6 presets.
  * Matched Schroeder all-pass polarities across stereo pairs, raised mono widening crossover to `180-320 Hz`, removed `< 160 Hz` bass bleed from `RL/RR`, trimmed `SL/SR` bass bleed, and sped `mono_blend` settling (`0.960 / 0.040`) to eliminate prolonged `±2 Hz` skirts.
  * Re-voiced all 6 presets (`off`, `music_dome`, `cinema`, `wide_concert`, `subtle`, `mono_dome`) for natural cinema ratios with `max |NumPy - C99| <= 3.6e-7`.
* **C99 ABI Version Guard (`native/spatial_accel.c`, `spatial_native.py`, `audio_engine.py`, `tab_audio.py`):**
  * Exported `spatial_accel_version() == 90`; if an older `v088`/`v089` DLL is left behind on Windows, `v090` cleanly logs a warning and falls back to exact v090 NumPy math instead of running mismatched DSP.
* **Zero-Click AI Worker (`ai_worker.py`):**
  * Fixed the incomplete crossfade hard-snap pop on fallback transitions using a **sticky equal-power cosine/sine crossfade state machine** (never snaps `_wet_cur` mid-ramp when `_primed == False`).
  * Increased worker output cushion from `2` hops to **`3` hops (`32 ms`)** and switched the lightweight DSP thread to `NORMAL` priority so Tkinter `AI Live` redraws don't starve it (`fb = 0`).
* **True Per-Bin Causal Late-Reverb Dereverb — Model 4 (`ai_worker.py`):**
  * Removed the dry-vocal-dimming `m_voc ** (1 + 0.8 * dereverb)` power curve; replaced with a per-bin decaying peak-envelope + coherence-gated late-reverb tail suppressor that preserves dry vocals at `0 dB` while actively increasing dry-to-tail SNR.
* **Unity Vocal Preservation & Single-Source Steering (`ai_stem_router.py`, `ai_conductor.py`, `spatial_params.py`):**
  * Fixed the `-3.2 dB` midrange hole (`500 Hz - 2 kHz`) in `Hybrid 2S/4S` by normalizing phantom-center vocal panning by `sqrt(2)`.
  * Prevented `StemDomeRouter` from double-mutating `Upmixer612` parameters already steered by `AISceneConductor`.
  * Anchored `4-Stem` bass cleanly to `FL/FR` (-> `LR4SubTap` subwoofer) and kept `off` + `4S` free of stray `SL/SR` bleed.
  * Tamed Model 2 sky lift (`0.28 -> 0.20`) and sub boost (`3.0 -> 2.5 dB`); refined defaults `ai_vocal_elev_deg = 4.0`, `ai_music_wrap_boost = 0.14`.

### Sync Resilience & UI Fixes
* **36 ms Ring Cushion (`dual_output.py`, `live_pc_input.py`):** Raised default `USB` and `Live PC` targets to **`36.0 ms`** (`320 ms` capacity) so `10-20 ms` Windows WASAPI Shared bursts lock cleanly with `0` xruns.
* **Live PC Dropdown Lock & dBFS Readout (`tab_audio.py`):** Locked the `Isolated PC Source` selector to the actively running device (preventing reversion to `CABLE Input [Loopback]`) and added live `(dBFS)` peak display.

---

## v089 — Phase B Pro Stability, Model 3 Zero-Spike Worker & Self-Healing 6.1.2 Sync (2026-12-24)

### Critical Fixes
* **Model 3 (`2-Stem` / `4-Stem`) Zero-Spike Worker (`ai_worker.py`, `main.py`):**
  * Built-in Causal `2-Stem` and `4-Stem` DSP now runs inside a lock-free `BELOW_NORMAL` worker thread instead of spawning a new Windows Python interpreter (`multiprocessing("spawn")`), eliminating the `21 ms / 397%` CPU stall on 4-core CPUs and locking in `< 100 ms` with zero audio drop.
  * Process isolation (`multiprocessing`) is preserved automatically for external `.onnx` neural stem models; `main.py` defers `tkinter` and `app` imports into `main()` so spawned child processes never import GUI/PortAudio.
  * EMA-smoothed worker `RTF` stabilizes Model 4 (`Dereverb`) auto-shedding (`> 0.80 RTF`).
* **Self-Healing Clock Sync for `AB17X USB` & `Live PC` (`drift_sync.py`, `dual_output.py`):**
  * Fixed the `+89.5 ms` phantom-error underrun death spiral and `+1996 ppm` lockup caused by DLL phase divergence after OS/CPU stalls: `ClockDLL` now re-anchors above `~50 ms`, `DriftEstimator` cross-checks `dt_dll` against wall-clock `dt_raw_pair`, adds conditional PI anti-windup, and re-anchors/decays on `notify_xrun()`.
  * Added a preallocated 64-sample click-free linear fade-in ramp after any underrun/overrun ring re-center.
* **AI Mode / Worker Synchronization & Watchdog (`audio_engine.py`, `tab_audio.py`, `tab_ai_live.py`, `tab_mixer.py`, `tab_layout.py`):**
  * Clicking **Start AI Worker** in `Audio` now always activates `Hybrid 2-Stem` / `Hybrid 4-Stem` (even when already in `AI Conductor (0 ms)`), preventing Model 3 from sitting un-fed in `PRIMING`.
  * Clicking **Stop** cleanly reverts to `AI Conductor (0 ms)`, and switching back to `Off` / `AI Conductor (0 ms)` in `AI Live`, `Mixer`, or `Layout` stops the unused Model 3 worker to save CPU.
  * Added an 8-second AI worker watchdog and `Live PC` soft auto-reconnect in `AudioEngine.housekeeping()`.
  * Model 4 card in `AI Live` now clearly displays `STANDBY (Needs Hybrid)` when Model 3 is idle.

### Usability & UI Polish
* **2nd USB Dropdown Safety (`tab_audio.py`):** Excludes VB-Audio / VoiceMeeter virtual cables from the 2nd USB output selector and keeps the actively attached USB dongle (`ID 20`) locked in place.
* **Live PC Source Ranking & Rate Safety (`live_pc_input.py`, `tab_audio.py`):** Ranks direct 2ch `48 kHz` `CABLE Output (Windows WASAPI)` `#1` ahead of `CABLE In 16ch [Loopback]`, tags native sample rates (`48kHz` / `RATE 16kHz`), blocks mismatched-rate capture devices with a clear hint, and adds a `LOW LEVEL` indicator when `CABLE Input` volume is quiet.
* **Top Status Bar & 6ch Mount (`app.py`, `audio_engine.py`):** Compacted top status bar tags so `SHARED 48000/256`, `USB`, and `LIVE-PC` no longer clip at `1366x768`, and auto-switches `output_mode` to `multi_speakers` when mounting 6ch with a `desk_hex` / `6.1.2` configuration.
* **Regression Suite (`tests/test_v089_audit_fixes.py`):** Added automated tests reproducing a `120 ms` CPU stall, stopped-transport Live PC `Hybrid 2-Stem`/`4-Stem`, watchdog failover, source ranking, and deferred `main.py` imports.

---

# Changelog

## v088 Phase B Pro: All 16 Audit Fixes (B-F1–B-F16) + Zero-USB-Drop Hardening + `Setup` & `AI Live` Tabs (9-Tab Suite)
- **Zero USB Disconnects & Windows i3-9th Gen Hardening (`B-F9`, `B-F10`, `B-F15`, `B-F16`):**
  - `ai_worker.py`: Capped `OPENBLAS/OMP/MKL/NUMEXPR_NUM_THREADS=1` before spawn, moved worker spawn off the Tkinter UI thread (`async_spawn=True`), set Windows `BELOW_NORMAL_PRIORITY_CLASS` immediately on `proc.pid`, added `winmm.timeBeginPeriod(1)` for ~1 ms wakeup, honored 4-core `recommended_hop=512`, added a **2-hop output pre-buffer cushion** (`LOADING -> PRIMING -> LOCKED`), SharedMemory UTF-8 error slot, live 4-stem peaks, and Model 4 vocal dereverb in both DSP & ONNX runners.
  - `dual_output.py`, `drift_sync.py`, `audio_engine.py`: Raised USB stall watchdog (`1.5 s -> 4.0 s`) + `DriftEstimator.stall_timeout_s` (`1.0 s -> 3.5 s`) + 6.0 s AI-worker boot grace window + soft auto-reconnect + soft underrun recentering.
  - `upmix_612.py`, `native/build_native.py`, `spatial_native.py`: Optimized pure-NumPy/SciPy `sosfilt` to contiguous `axis=-1`, added smart Windows compiler discovery outside `PATH`, and hot-reload `reload_native()`.
- **Exact Audio DSP & Calibration Fixes (`B-F2`, `B-F4`–`B-F8`, `B-F13`, `B-F14`):**
  - `ai_stem_router.py`: Added zero-allocation 512-sample `_StemSyncDelay` on Vocals/Drums/Bass (`0`-sample alignment), preserved `AISceneConductor` modulation deltas in Hybrid 2S/4S, and implemented true zero-cost wet/dry `ai_blend`.
  - `ai_conductor.py`: Fixed Silero VAD v5 official 64-sample rolling context (`[1, 576]`), added explicit error diagnostics + live `reload_models()`, optional Model 2 `semantic_scene.onnx` loader, and background 32-band spectrum + 10 s brain history (computed ONLY when `AI Live` tab is visible).
  - `audio_engine.py`, `spatial_export.py`: Wired `ai_semantic_sub` into `LR4SubTap`, allowed Phase B AI even when `upmix_preset == "off"`, and tapped 3D-spatialized tracks into the Conductor/Visualizer.
- **Installer, Hardware Safety & Complete 9-Tab GUI (`B-F1`, `B-F3`, `B-F11`, `B-F12`):**
  - `requirements.txt`, `run_looper.bat`: Automatic `onnxruntime` installation.
  - `tab_audio.py`, `live_pc_input.py`: Excluded active primary Realtek from `2nd USB Interface` list and blocked `Stereo Mix` (with Realtek) & `AB17X [Loopback]` from `[SAFE *]`.
  - `tab_spatial.py`, `debug_center.py`: Interactive draggable `AI VOCAL` sphere in `3D Stage`, `LAYER 2 AI` card + `EXPORT AI CSV` in `Debug`.
  - **New Tab: `Setup` (`tab_setup.py`)** + **New Tab: `AI Live` (`tab_ai_live.py`)** with strict audio-first priority (`0%` hidden CPU, auto-pauses if audio CPU > 65%).

## v087 Phase B Complete: Native C99 DSP Offload + Multi-Model Hybrid Live AI 6.1.2 Dome Engine (B0–B5)
- **Sub-Phase B0 — Native C99 DSP Offload (`native/spatial_accel.c`, `spatial_native.py`, `upmix_612.py`):**
  - Added 4 GIL-free ISO C99 kernels (`upmix_pae_synth_f32`, `schroeder_ap_bank6_f32`, `hilbert_quad4_f32`, `haas_delay8_f32`), compiled cleanly to `libspatial_accel.so` (and `spatial_accel.dll` via `build_native.bat`).
  - Verified exact float32 parity (`max_abs_diff = 5.96e-08`) vs. NumPy/SciPy while cutting `Upmixer612` CPU by **2.60×** (`2.23 ms -> 0.86 ms` per 256-sample block), freeing CPU headroom on 4-core Intel i3-9th Gen desktops.
- **Sub-Phase B1 — 0 ms Multi-Model AI Scene Conductor (`ai_conductor.py`, `spatial_params.py`, `quad_mixer.py`):**
  - Registered 12 `"6.1.2 Hybrid AI"` parameters (all in `LIVE_KEYS` for click-free live tweaking).
  - Built `AISceneConductor` with lock-free 48 kHz -> 16 kHz decimation ring, Model 1 Speech Gate (`silero_vad_v5.onnx` + built-in formant fallback), and Model 2 Semantic Scene Brain (`speech`, `sky -> TL/TR`, `sub_impact -> .1`, `ring_360 -> SL..RR`) with 60 ms attack / 450 ms release smoothing and strictly **0 ms added audio latency**.
- **Sub-Phase B2 — Process-Isolated ONNX/Causal AI Worker & Resource Manager (`ai_worker.py`, `ai_model_registry.py`, `tools/fetch_ai_models.py`, `download_ai_models.bat`):**
  - Built lock-free `multiprocessing.shared_memory` SPSC child-process worker (`BELOW_NORMAL_PRIORITY_CLASS` + CPU core affinity pinning, `enable_cpu_mem_arena=False` for 8 GB shared-RAM laptops) supporting pluggable causal ONNX models + zero-download built-in `CausalDspSeparator` (2-stem & 4-stem).
  - Added Adaptive Quality Governor (auto-sheds Model 4 vocal dereverb if `RTF > 0.80`) and 10 ms click-free deadline fallback crossfade to Layer 1.
- **Sub-Phase B3 — 6.1.2 Per-Stem Dome Router, Dynamic PDC & Export Parity (`ai_stem_router.py`, `audio_engine.py`, `quad_mixer.py`, `spatial_export.py`):**
  - Routed Vocals as a discrete 3D dome object (`ai_vocal_gain_db`, `ai_vocal_elev_deg`, `ai_vocal_az_deg`), vocal-free Music through C99 `Upmixer612` (`ai_music_wrap_boost`), Drums to front/side hexagon, and Bass to ear ring + `.1` sub boost, with expanded `8192`-sample dynamic PDC and offline `render_hex612_bed` parity.
- **Sub-Phase B4 & B5 — Full 7-Tab GUI Integration, Verification & Docs (`app.py`, `settings_store.py`, `tab_audio.py`, `tab_mixer.py`, `tab_layout.py`, `tab_spatial.py`, `debug_log.py`, `tab_lab.py`, `test_phase_b_gui.py`, `HANDOFF_PHASE_B.md`):**
  - Added AI Engine & Hardware Resource Manager in `Audio`, mirrored `HybridAIStrip` in `Mixer` & `Layout`, live `AI` HUD in `3D Stage` & top bar, C99/AI lines in `Debug` Report, and `6.1.2 Hybrid AI + Upmix` preset in `Lab`.

## v086 Phase A Final Closure: Full Audit Fixes (F1–F7) + Research-Grade Hilbert 90° / Sub-Align / Early-Reflection 6.1.2 DSP
- **Audit Fault Fixes (F1–F7):**
  - **F1 — Per-Speaker Calibration & Live/Offline Parity (`spatial_quad_live.py`, `quad_mixer.py`, `audio_engine.py`, `spatial_export.py`):** Upmixer612 and Live PC feeds now inject *before* `LiveSpeakerRenderer` per-speaker `delay_ms`, `gain_db`, `polarity`, and `enabled` mute so calibrated 6.1.2 layouts apply uniformly to Live PC Audio, upmixed tracks, and offline `render_hex612_bed`.
  - **F2 — Exact 512-Sample PDC & Outline Loopback (`quad_mixer.py`, `audio_engine.py`, `spatial_export.py`):** Added zero-allocation `_FixedPDCDelay` (512 samples = 10.67 ms) on 3D object tracks whenever `Upmixer612` is active (with automatic FIFO tail drain), eliminating 3D-vs-upmix flam and ensuring `record_with_output_enabled` captures upmixed & Live PC beds.
  - **F3 — Exact LR4 Sub-to-Dome Group-Delay & Phase Alignment (`dual_output.py`, `audio_engine.py`, `spatial_params.py`, `tab_layout.py`):** Added `lr4_group_delay_ms(fc)` (`~5.69 ms` @ 80 Hz) and `dh_sub_align_mode` (`"auto"` / `"off"`), delaying `TL/TR` and aligned ear speakers by the LR4 crossover group delay and inverting sub crossover polarity (`-180°` compensation) so the Altec floor sub, 6 Chandans, and 2 overhead Altecs sum in phase at crossover.
  - **F4 — Stereo Track Support Everywhere (`audio_engine.py`):** Extended `_mix_tracks_direct()` with `get_stereo_samples()` + `effects_r` so imported stereo songs remain true stereo in Headphones, Stereo, and Lookahead modes.
  - **F5 — Live PC 3rd-Clock PPM Sign (`live_pc_input.py`):** Corrected `LivePCInputBridge.stats()["ppm"]` and `ms_per_min` sign for producer-side capture clocks (`+200 ppm` capture reports `+200 ppm`).
  - **F6 — Duplex `Calibrate D` & Clean `sub_peak` / Debug CSV (`audio_engine.py`, `tab_audio.py`, `debug_center.py`):** Added `output_latency_ms()` for duplex-safe `Calibrate D`, zeroed `sub_peak` when Sub is off/muted, and added **`EXPORT LIVE-PC CSV`** + live PC status on the `6.1.2 SYNC` Debug card.
  - **F7 — Native Float32 FFT + Batched All-Pass Optimization (`upmix_612.py`):** Switched STFT to native float32 `scipy.fft.rfft`/`irfft` and batched `_BatchedSchroederAllPassBank` + `_BatchedHilbertQuadrature` once per block, cutting CPU cost and callback allocations.
- **Research-Grade DSP Upgrades (`upmix_612.py`, `hex_612_bridge.py`):**
  - **Olli Niemitalo 4+4 Pole IIR Hilbert 90° Orthogonal All-Pass Pair (`90.0° ± 0.70°`, 40–20 kHz, 0.000 dB flat):** Drives `corr(TL-TR)` from `-0.44` to **`+0.05`** and `corr(RL-RR)` to **`+0.14`**, removing anti-phase hollowness on close desk speakers.
  - **6-Tap Band-Limited (`280 Hz .. 4.5 kHz`) Directional Cinema/Hall Early Reflections (`upmix_room_er`):** Adds air-damped wall & ceiling canopy even on dry studio tracks while keeping 50–80 Hz sub-bass strictly out of the Altec overhead satellites.
  - **Loudness-Matched Presets (`+0.01` to `+0.14 dB` vs Off)** and **Standalone Bridge STFT Mode** (`Hex612Processor.enable_stft_upmix()`).
- **Closure Verification (`tests/test_phase_a_closure.py`):** Added 6 dedicated audit/research closure tests covering F1–F6, Hilbert ICC, Early Reflections, loudness matching, and bridge STFT parity.

## v085 Phase A Zero-Crackle Patch: 75%-Overlap Clean STFT + Time-Domain All-Pass + 28 ms USB Ring Cushion
- **Zero-Crackle STFT Overhaul (`upmix_612.py` v3):**
  - Removed circular frequency-domain phase scrambling (`_phase_diff` / `quad_j`) that caused circular wrap-around grit (`-23 dB` THD+N on `TR` / `SR`).
  - Upgraded to exact **75%-overlap Hann-Hann COLA STFT** (`N_FFT=512, HOP=128`, `PR SNR = 137 dB`) with temporally & spectrally smoothed constant-power normalization (eliminating hop-rate AM buzz), cutting surround & Altec height artifacts by **+25 to +39 dB** (`-49 to -70 dB` THD+N, pure-sine click crest factor `~1.42`).
  - Moved 100% of decorrelation to continuous time-domain 2-stage mutually-prime Schroeder all-pass filters with opposite L/R polarity, and raised height HPF to `200–380 Hz` so Altec satellites stay free of low-bass double excursion.
- **Safer USB Ring Margin (`dual_output.py`):**
  - Increased `DEFAULT_TARGET_MS` from `20.0 ms` → `28.0 ms` so Windows WASAPI Shared 10 ms USB wake bursts cannot starve the Altec USB ring (`0` underrun pops at block 160/256; click `Calibrate D` in the Audio tab to update `D` to match).
- **Regression Guard (`tests/test_upmix_612.py`):**
  - Added `test_v085_zero_crackle_clean_sine_thdn_and_no_clicks_on_heights` enforcing `< -45 dB` THD+N and `< 2.2` click crest across all 8 channels.

## v084 Phase A Rich Surround Polish: True Stereo Track Import + Avendano/Jot & Kendall 6.1.2 Upmixer + Log-dB 8ch+Sub Meters
- **Root Cause Fix #1 — True Stereo Preservation on Imported Tracks (`track.py`, `project_io.py`, `audio_engine.py`, `spatial_export.py`, `app.py`):**
  - Fixed `decode_audio_file()` collapsing every imported MP3/WAV to 1-channel mono (which forced `Upmixer612` into `MONO-3D` with 94% of power on `FL/FR`).
  - Added `Track.stereo_buffer` alongside mono `Track.buffer`, preserving full L/R stereo through live playback, independent L/R track FX (`effects_r`), `.llproj` save/load, and offline `render_hex612_bed`. Imported songs now automatically run full **`STEREO-PAE`** 6.1.2 immersion!
- **Root Cause Fix #2 — Richer Avendano/Jot + Kendall 6.1.2 Surround & Overhead Canopy DSP (`upmix_612.py` v2):**
  - Upgraded `d_mask = max(gamma^1.25, |psi|)` so hard-panned instruments steer crisply onto `SL/SR` without cross-leaking, while balanced uncorrelated ambience fills `SL/SR`, `RL/RR`, and >240 Hz `TL/TR` heights.
  - Added Kendall bounded-group-delay spectral phase diffusion, Lauridsen ERB complementary-band + 90-deg Hilbert quadrature Mono-to-3D synthesis, Haas-compensated dome balance (`Cinema`: ~60% Front, ~21% Sides at `-4.4 dB`, ~11% Rears at `-7.0 dB`, ~8% Heights at `-8.4 dB`; `Wide Concert`: ~56% Front, ~20% Sides, ~12% Rears, ~12% Heights), and strict per-bin constant-power energy conservation.
- **Root Cause Fix #3 — Logarithmic `-60..0 dB` `8ch+Sub` Meters & Auto-Refreshing Feedback Tags (`tab_mixer.py`, `tab_audio.py`):**
  - Upgraded `Hex612LevelsStrip` `8ch+Sub` meters from linear to `-60..0 dB` log scale with smooth peak decay (`0.82`) and live `Sur% / Ht%` energy share readout in `Upmix612Strip`.
  - Auto-refreshed Live PC source `[FEEDBACK RISK]` labels immediately upon engine mount and USB attach.

## v083 Phase A Complete: Live PC Audio (3-Clock Sync) + Industry-Grade Pure-Math 6.1.2 STFT Upmixer (A1–A5)
- **Sub-Phase A1 — Live PC Audio Input & 3rd-Clock Drift Sync (`live_pc_input.py`, `settings_store.py`, `telemetry.py`):**
  - Added feedback-safe capture guard (`validate_live_pc_source`) blocking self-capture of active Realtek 6ch / AB17X USB outputs while discovering isolated **VB-Cable**, **VoiceMeeter**, and **WASAPI Loopback (`pyaudiowpatch`)** endpoints.
  - Built lock-free 3rd-clock `LivePCInputBridge` wrapping `DriftCompensatedRing` + `DriftEstimator` (Lagrange-3 ASRC, zero callback heap allocations, rate-mismatch check, 1.5 s stall watchdog, gain trim, peak metering), resolving **C19**.
  - Persisted `live_pc_*` machine settings in `settings_store.py` and added 300-sample 3rd-clock rolling history in `telemetry.py`.
- **Sub-Phase A2 — Pure-Math 6.1.2 STFT Upmixer (`upmix_612.py`, `spatial_params.py`):**
  - 512-point sqrt-Hann COLA STFT (`HOP=256`, **10.67 ms** algorithmic latency @ 48 kHz, arbitrary block size FIFOs, **~16% CPU** @ block 256).
  - ERB-smoothed Primary-Ambient Extraction (`gamma`, `phi+`, `psi`), vocal/dialogue front anchoring (`FL/FR`) + overhead vocal ducking, wide-pan hexagonal ear-ring steering (`SL/SR`), >250 Hz overhead canopy lift (`TL/TR`), automatic mono detection + streaming Transient-vs-Sustain split, constant-power normalization, vectorized Schroeder all-pass decorrelators, Haas micro-delays, and 8 registered `"6.1.2 Upmix"` parameters with 6 presets.
- **Sub-Phase A3 — Engine & Export Integration (`audio_engine.py`, `quad_mixer.py`, `spatial_export.py`):**
  - Wired `LivePCInputBridge` + `Upmixer612` ahead of group levels, Master FX, `LR4SubTap` (Altec `.1` sub), `EarAlignmentDelay` (`D`), and the linked 8-channel limiter. Live PC monitors continuously while stopped and can record onto armed tracks in output-only mode. Added `upmix_*` to `LIVE_KEYS`, kept `Off` mode bit-exact, and added offline `render_hex612_bed` parity.
- **Sub-Phase A4 — All 7 Tabs & Top Bar (`app.py`, `tab_audio.py`, `tab_mixer.py`, `tab_layout.py`, `tab_tracks.py`, `tab_spatial.py`, `debug_center.py`, `debug_log.py`, `tab_lab.py`):**
  - Integrated Live PC controls + `IN-SYNC` light (`Audio`), top-bar `LIVE-PC` & `UPMIX` status (`app.py`), mirrored `Upmix612Strip` (`Mixer` & `Layout`), `LIVE PC` badge (`Tracks`), `UPMIX`/`LIVE-PC` HUD (`3D Stage`), 3rd-clock plot/CSV/report (`Debug`), and `6.1.2 Live PC + Upmix` preset + `meta.json` (`Lab`).
- **Sub-Phase A5 — Verification & Docs (`test_upmix_612.py`, `test_live_pc_input.py`, `test_phase_a_gui.py`, `HANDOFF_PHASE_A.md`):**
  - Verified 158/158 `.py` compile check, Phase A DSP/sync/engine suites, 6.1.2/hex/quad regression suites, and live `xvfb-run` 7-tab GUI suites.

## v082 Complete 6.1.2 Full-Stack & All-Tabs GUI Integration Audit
- **Full 7-tab & live Tkinter (`xvfb-run`) integration pass (23 Dec 2026):**
  - Fixed `speaker_sets.hex612_levels_readout` (`NameError: hex612_effective_db` -> `hex612_group_gains_db`) and `spatial_params.py` (`kind="choice"` -> `kind="enum"` so Layout dropdowns render as read-only Comboboxes).
  - Fixed `app.py` `_save_settings()`, `mount_engine()`, and `on_audio_settings_change()` so mounting or changing audio settings never wipes saved 6.1.2 USB keys (`usb_enabled`, `usb_device`, `usb_hostapi`, `dh612_latency_mode`, `dh612_align_delay_ms`, `usb_ratio_cache`).
  - Added top-bar `6.1.2 8ch [STATE]` sync readout and `heard_playhead` tracking (`P05b`, `P10b`) in `app.py`.
  - Cleaned up `tab_audio.py` (removed orphan `after(300)` timer; driven by `on_tick()`; added **Calibrate D** button).
  - Upgraded `debug_center.py` & `debug_log.py` (`P10b`): added `6.1.2 SYNC` Engine card, USB drift/error history plot in Load tab, **EXPORT 6.1.2 SYNC CSV** button, and rich USB/mode/`D` lines in Debug Report (keeping `"USB drift (6.1.2)"` key intact).
  - Upgraded `tab_mixer.py` & `audio_engine.py` (`P11a`): separate `HexLevelsStrip` (6.0 hex, 4 sliders) and `Hex612LevelsStrip` (6.1.2 dome, 6 sliders + **8ch + SUB** live peak meters + `engine.sub_peak`).
  - Upgraded `waveform_widget.py` (`P11b`): added **`HT`** (`send_to_heights`) toggle checkbox in `TrackHeader`.
  - Upgraded `tab_layout.py` (`P12a`): exposed all 10 6.1.2 registry parameters, mirrored `Heights TL/TR` + `Sub Tap USB` sliders with Mixer, and rendered the **`SUB (.1 USB)`** floor icon in the 3D viewport.
  - Upgraded `tab_spatial.py` (`P12b`): renamed cage toggle to **`Speaker Cage`** and added bed-mode HUD notice (`Head Tracking & XTC bypassed`).
  - Upgraded `capture_recorder.py`, `audio_engine.py`, and `tab_lab.py` (`P04b`, `P12c`): dual-device `usb_output.wav` capture (backwards-compatible with 7-arg `feed()` stubs), `usb_612` sync metadata in `meta.json`, and **`6.1.2 Drift & Sync`** Lab preset.
  - Upgraded `spatial_export_dialog.py` (`P13a`): auto-checks and highlights `bed_612` (`6.1.2 Dome Bed WAV`) for `desk_hex_612` projects.
  - Added live 7-tab Tkinter GUI test suite `tests/test_hex_612_gui.py`. Verified **322 tests** across 24 DSP, sync, engine, and live `xvfb-run` GUI suites (153/153 `.py` files compiled cleanly).

## v081 Audio Tab 6.1.2 UI Fix
- Fixed `tab_audio.py` not loading in `tabs.load_tab("audio")` (renamed class to `Tab(BaseTab)`, fixed `ScrollableFrame.body`, `ui_theme.PALETTE["surface1"]`, `theme.font(...)`, and `[Host API]` USB label parsing) so the **6.1.2 Secondary USB Interface** selector, Attach/Detach/Reconnect, Latency Mode, Ear Delay D, SYNC light, and 1-by-1 speaker tests render right below Audio Devices & Calibration. Also restored saved USB dongle & latency mode settings on startup in `app.py`.

## v080 Full 6.1.2 Integration (PLAN_612 P00a..P14 + basic 8-ch calibration)
- **Full 6.1.2 end-to-end integration (22 Dec 2026):**
  - **Probe & Calibration (P00a, P08b):** Added `tools/probe_612.py`, `run_probe_612.bat`, `docs/PLAN_612/MEASUREMENTS_612.md`, and 8-speaker matched-filter phone delay calibration (`build_delay_train_612`, `analyze_hex612_delays`) in `tools/speaker_probe.py`.
  - **Two-clock Drift Sync & Lock-Free Ring (P03a, P03b, C6, C7, C20):** Added `drift_sync.py` (`ClockDLL` anchored to `perf_counter` + critically damped presentation-time PI loop with `ACQUIRE/LOCKED/HOLD/LOST` states and slew limit); rewrote `DriftCompensatedRing` in `dual_output.py` as strict SPSC lock-free with preallocated Lagrange-3 scratch arrays; replaced per-sample Python biquads in `LR4SubTap` with C-speed `scipy.signal.sosfilt` + power-sum (`1/sqrt(6)`) and polarity options.
  - **Engine Lifecycle, Safety, Alignment & Modes (P01, P02a/b, P04a/b, P05a/b, P07, P08a, C1, C3-C5, C8, C11, C16-C19):** Fixed `close_stream()` USB shutdown (C3), `desk_hex_612` 6.0 hex fallback when dongle absent/lost (C4), unplug watchdog + Reconnect (P02b), USB persisted by name + Host API + cached ratio (C10), explicit low-latency open & sample-rate check (C17), 3rd-clock input warning (C19), USB fed on every callback path (C5), `02_DESIGN.md` output stage order with `EarAlignmentDelay` `D` (`aligned` vs `live` mode, C1/C18), overdub record offset `+D` (P05b), full-channel outline loopback (C16), and 8-speaker + SUB 60 Hz identification tones played through the running engine with no second stream (C8/C11).
  - **Symmetric 3D Height Panning (P06, C2):** Added virtual zenith + coplanar upper-facet center triangulation in `VBAPPanner` (strictly for 1-2 height-speaker domes; stereo/quad/hex/5.1/7.1.4 unchanged) plus `dh_height_az_deg` setting in `spatial_params.py` / `speaker_sets.py`.
  - **Export, Projects, Bridge & UI (P09a-P14, C9, C12-C14):** Added `render_hex612_bed` + `bed_612` 8-ch WAV export (C13), `Track.send_to_heights` & machine-param stripping on project save (P11b/P13b), deduplicated `hex_612_bridge.py` onto `dual_output.py` with `ears_only` + `align_delay_ms` + feedback guard (C14/P14), added `--hex612` to `tools/profile_callback.py` (P09a), preserved user `dh_column_map` on Attach (C12), and updated `tab_audio.py`, `tab_mixer.py`, `tab_layout.py`, `telemetry.py`, and `app.py` (C9/P10-P12).

- 6.0 wiring default: dh_column_map is now 2,3,0,1,4,5 (front = pink, side = green, rear = blue) in the app, speaker_test_cli --hex and hex_test.py. Not heard on real hardware.

## v071 Speed/drift fixes (import, resampling, rate sync & clock monitor)
- **Fixed all possible speed/drift paths (22 Dec 2026):** Added `track.decode_audio_file()` (uses `ffmpeg` when installed for compressed formats to avoid VBR MP3 header skips, falls back to `soundfile`, warns on decoded vs container duration mismatch) and anti-aliased `resample_buffer()` (`scipy.signal.resample_poly`, exact rational ratio, zero endpoint skew fallback); added `Track.resample_to()`. `project_io.load_project()` now honors WAV `file_sr` and accepts `target_sample_rate` (auto-resampling projects opened while mounted at a different rate). `AudioEngine._apply_sample_rate()` now resamples existing tracks and scales playhead/loop markers; `open_stream()` verifies actual `stream.samplerate` (including `SplitStream.samplerate`); `Telemetry` measures live callback clock rate (`measured_sr`, `clock_ratio`, `clock_drift_pct`) and logs a `[CLOCK]` warning if drift >= 1.5%; `_LookaheadMixer` validates `expected_pos` on every read and pauses lookahead while `loop_enabled`.

## v070 Output-only listening mode (no input device)
- **Added output-only mode (22 Dec 2026):** `settings_store.NO_INPUT_LABEL` (`"None (output only)"`) is now always listed first in the Audio tab's Input Device dropdown and auto-selected when a driver (e.g., Windows WASAPI with all 3 jacks assigned to 5.1 output) has 0 input devices. `StreamConfig.output_only` (`channels_in == 0`), `AudioEngine._build_output_stream_kwargs` / `_out_only_callback` (`sd.OutputStream` with a reused silent buffer), float `latency_ms()` support, and `app.py` mount/record/calibration guards allow mounting and playing 2/4/6-channel audio (including Windows WASAPI Shared alongside YouTube) with no input device.

## v069 Desk Hex (Phases H1-H8 built)
- **Phases H5-H8 built (21 Dec 2026):** Generalized `LiveSpeakerRenderer` and `QuadGroupGains` to N speakers with whole-sample delays and fold disabled for Desk Hex (H5: live vs offline <= 1e-5, zero allocation, 100-source core well under 25% of block time); generalized `QuadMixer`, `LinkedLimiter(N)`, and `AudioEngine` for 6-speaker live mode with 6 independent Master FX chains, linked limiter, side+rear ambience, click-free mode switches, and `tools/profile_callback.py --hex` (H6-H7); added Desk Hex controls (`dh_radius_m`, `dh_column_map`, `dh_rear_ambience_db`) and mirrored Front / Side / Rear / Common level sliders with per-slider Reset and 'stored only' status to `tab_layout.py` and `tab_mixer.py` (H8).

## v068 Desk Hex (Phases H1-H4 built)
- **Phases H1-H4 built (21 Dec 2026):** Added shared `speaker_sets.py` (`QUAD_SET` / `HEX_SET`), `desk_hex` 6-speaker preset and `Desk Hex` parameter registry group (H1); 6-channel `6 -> 2` stream ladder, settings dropdown, and generalized N-column `OutputRouter` using `dh_column_map` (H2); N-speaker `speaker_test.py` (T1-T10 for 6 ch), `--hex` CLI support, and thin `tools/hex_test.py` wrapper (H3); shared offline `render_hex_bed` (whole-sample delay, no filter/fold) and independent `tests/reference_hex.py` agreeing within `1e-5` (H4). Verified 239/239 unit tests across new hex and existing quad/golden suites.

## v058 Desk Quad (IN PROGRESS: Phases A, B, C, D1a, D1b, D2a, D2b, D3 and E built, F planned)
- **Phase E built (18 Dec 2026):** `tools/speaker_probe.py` (+ `run_speaker_probe.bat`), the phone-based calibration tool. **Delay mode:** `play` sends a start marker (the same sweep twice, 0.4 s apart, from all four speakers) and then a train of short sweeps, one speaker at a time, FL FR RL RR FL FR ..., `spk_probe_rounds` rounds, `spk_probe_period_s` (1.000 s) apart, through the same `OutputRouter` as the engine; `analyze` finds every sweep in a WAV recording with a matched filter (peak interpolated to a fraction of a sample), takes the earliest strong peak (a louder reflection is not mistaken for it), and fits `t = a + (1 + eps) * n * period + tau_k` by least squares (outliers removed worst first), so the phone's start offset and clock drift cancel; it writes `delay_ms = max(tau) - tau_k` for FL FR RL RR into the layout JSON (timestamped `.bak` copy, other keys untouched, refuses a spread above 10 ms without `--force`). `play --apply-layout FILE` plays the probe through the layout's own delays (renderer Lagrange-3 taps) so a second recording verifies the result. **Level mode:** pink noise (Speaker Test band) on one speaker at a time, band level per speaker with the room-noise floor subtracted, suggests `quad_level_altec_db` / `quad_level_ctk_db` (the weaker pair stays at 0 dB, none above 0), writes them with `--layout`. `selftest` needs no hardware. New registry group `Speaker Probe` (8 settings: level, rounds, click gap, sweep start / end / length, noise hold, noise passes; `--set key=value`). Plan change 4: the plan's per-speaker click train became a round-robin train with a start marker and a short sweep instead of a 1 ms click (see `HANDOFF_desk_quad_phaseE.md`). Tests: `tests/test_speaker_probe.py`, 54 tests (injected delays of 0.5, 1 and 3 ms recovered to better than 0.02 ms, phone at 44.1 / 48 / 16 kHz, drift of -300 ... +250 ppm, noise down to 0 dB SNR, reflections 3 dB louder than the direct sound, level differences to 0.3 dB, layout round trip through the project's own loader, CLI, 8 mutation checks that each make a test fail). Only synthetic recordings so far: QA M49, M50 are the real-phone checks. Also recorded: your real-PC T1 result (beeps FL 1, FR 2, RR 3, RL 4 come from the right speakers with `back_panel_to_listener`, so the default orientation stays).
- **Phase D3 built (18 Dec 2026):** the three level sliders are live. `spatial_quad_live.py`: `QuadGroupGains` (front FL FR and rear RL RR gain, each glides to a new value in about 30 ms, no allocation, a gain of exactly 1.0 that is not moving leaves its columns untouched, so the rear pair is bit-identical at Common 0 / CTK 0). `quad_mixer.py`: `QuadMixer.set_levels` / `apply_levels`, `levels_active`; the three level keys are read once per block and are left out of the renderer signature (like `quad_rear_ambience_db`), so moving a slider never rebuilds the renderer. `audio_engine._quad_output`: levels applied after the bass fold and the monitors, before the master FX and the linked limiter (the folded bass follows the Altec slider). `desk_quad.py`: `LEVEL_SLIDERS`, `levels_readout`. `tab_mixer.py`: Quad levels strip (three sliders, Reset per slider, readout `Front -4.8 dB | Rear +0.0 dB | Front minus rear -4.8 dB`, `stored only` note when quad mode is not running). `tab_layout.py`: Reset per slider, the same readout, mirrored with the Mixer strip. `tests/test_quad_levels.py` (32 tests); `tests/test_quad_engine.py` helper sets the Altec trim to 0 dB (the D2a / D2b tests compare with the unscaled offline render). See `docs/HANDOFF_desk_quad_phaseD3.md`.
- **Phase D2b built (18 Dec 2026):** the quad output stage is finished. `audio_engine.py`: four master FX chains (FL FR RL RR), one per channel with separate filter / delay / reverb state, built on the UI thread by `_quad_fx_sync()` (from `quad_sync`, and after every Master FX rack edit through `sync_master_fx`; an edit is copied with `from_dict`, so no state is reset; skipped per channel while the rack is flat); master FX now run in quad mode. `quad_mixer.py`: `LinkedLimiter` (zero latency, driven by the loudest of the four channels, same knee and tanh curve as `soft_limit`, one gain for all four channels so the image does not shift, no allocation) replaces D2a's per-column `soft_limit`; `set_ambience()` and new registry setting `quad_rear_ambience_db` (Desk Quad, -24 to 0 dB, default -24 = OFF): plain (non-3D) tracks also feed RL / RR at that level; read every block, not part of the renderer signature, so changing it never rebuilds the renderer; the changed-slot list uses a preallocated buffer (no `np.array` in the callback). Mode switch declick: when the callback changes between the stereo path and the quad path, or the renderer is replaced, the first block starts from the last output sample and the difference fades out over about 5 ms; the look-ahead ring is invalidated on every switch; 2-channel streams never run it. `tools/profile_callback.py --quad [--quad-tracks N] [--quad-fx]`. New tests in `tests/test_quad_engine.py` (45 added, 95 in the file): other modes still equal to the D1b engine, quad mode with ambience off equal to the D2a engine (`tests/quad_golden_cases.py`, `tests/golden/engine_quad_D2a.npz`, error 0.000e+00), engine equals `render_quad_bed` (3.7e-8 vbap, 2.2e-7 legacy) and the offline chain per channel (3e-8), linked limiter ratios, no-allocation, whole-callback benchmark (100 tracks at block 256: median 23 % flat, 33 % with compressor + reverb + EQ on the rack, limit 50 %), mode-switch click tests, mutation checks. Two D2a tests changed on purpose (limiter parity now against the linked limiter; the switch test allows the 5 ms declick tail on the rear columns). Full run 898 tests; failing set identical to D2a (29 names, tkinter / h5py / soundfile missing).
- **Phase D2a built (18 Dec 2026):** the live quad renderer runs in the engine callback. New `quad_mixer.py` (`quad_reason`: quad mode only when `output_mode` is `multi_speakers`, the stream really opened with 4 channels, the layout is a `desk_quad_*` preset, or `custom` after a hand edit, with speakers FL FR RL RR; `QuadMixer`: stable source slots, gain reuse so only tracks whose position or spread changed call the panner, renderer glue). `audio_engine.py`: `quad_sync()` builds or rebuilds the renderer on the UI thread (at mount and from `housekeeping`, when the layout, listener or any registry value such as `quad_xover_hz` changes) and logs each change once with a `[QUAD]` line; `_mix_tracks_quad()` (3D tracks: mono row + position + spread; other tracks: plain pan to FL and FR through two fixed-gain slots, so they keep the speaker delay, trim and bass fold); `_quad_output()` (input monitors on FL and FR, master gain, per-column `soft_limit`, columns 4+ cleared); the router runs afterwards as before. Look-ahead mixing is off in quad mode (it carries a stereo mix). `_mix_tracks_direct` and the stereo output stage are unchanged. **Master FX are not applied in quad mode yet (D2b).** New `tests/test_quad_engine.py` (50 tests): engine equals `render_quad_bed` (8e-8 vbap, 2e-7 legacy, limit 1e-5), five other-mode runs bit-identical to the D1b engine (`tests/engine_mode_cases.py`, `tests/golden/engine_modes_D1b.npz`), gain reuse, one log line per state change, mutation checks. Full run 853 tests; failing set identical to D1b (29 names, tkinter / h5py / soundfile missing).
- **Plan change 3 (18 Dec 2026):** D2 split into D2a (quad branch in the callback, renderer lifecycle, gain reuse, non-3D tracks to FL/FR, per-channel soft limit) and D2b (master FX per channel, linked limiter, `quad_rear_ambience_db`, whole-callback benchmark, no-allocation and click tests). Reason: `audio_engine.py` is 1373 lines, every non-quad mode must stay bit-exact, and D2 held ten things; D1b, a smaller job, already used most of a session. Start prompts in `HANDOFF_desk_quad_plan.md`; the plan is `DESK_QUAD_PLAN.md` section 7.
- **Phase D1b built (18 Dec 2026):** live quad renderer core. New `spatial_quad_live.py`: `LiveSpeakerRenderer(speakers, sample_rate, params, max_block, max_sources)` with `process(sources, positions, out)` / `process_with_gains` (smoothed gains as two matmuls, per-speaker Lagrange-3 delay and trim, exact allocation-free LR4 bass fold into FL and FR at -3 dB, logical columns FL FR RL RR, no swapping). New registry setting `quad_xover_hz` (Desk Quad, default 160 Hz, 80 - 200 Hz); `render_quad_bed` uses it when `xover_hz` is not passed (the 7.1.4 `xover_hz` is untouched). New `tests/test_quad_live_core.py` (32 tests): live equals `render_quad_bed` within 1e-5 (measured 9e-8) at blocks 64, 256, 1000, 1024 and a `max_block` larger than the block; no allocation over 1000 blocks; renderer core about 2 % of block time at block 256 with 100 sources; mutation checks. `audio_engine.py`, master FX, limiter, group gains and Tk untouched. Failing set in the sandbox identical to D1a (29, tkinter / h5py / soundfile missing); 803 tests.
- **Phase D1a built (18 Dec 2026):** offline quad reference. `spatial_calibration.py`: `FOLD_GAIN_DB` and `BassManagementProcessor.process_fold_block` (low band of the `small` speakers added to FL and FR at -3 dB each, instead of to an LFE channel; `process_block` and 7.1.4 unchanged). `spatial_export.py`: `render_quad_bed` (panner gains smoothed per block, per-speaker Lagrange-3 delay, trim and polarity, bass fold; float32 FL FR RL RR; `limiter=False` returns the signal before limiting), `StaticFractionalDelay`, `lagrange3_static_taps`; `render_surround_bed` not edited. New `tests/reference_quad.py` (independent NumPy reference) and `tests/test_quad_reference.py` (32 tests: delay accuracy 0.05 sample, 60 Hz fold at -3 dB, parity within 1e-5 at blocks 64 - 2048 with measured 2.6e-7, source at a speaker azimuth, mutation checks, `render_surround_bed` source hash). Full run 771 tests; failing set identical to Phase C; goldens bit-exact. No live renderer yet (D1b).
- **Plan change 2 (18 Dec 2026):** D1 split again into D1a (bass fold into FL/FR, offline `render_quad_bed`, independent `tests/reference_quad.py`, reference tests) and D1b (live `LiveSpeakerRenderer`, parity with D1a, no-allocation test, renderer benchmark). Reason: D1 still held a new bass mode, two reference implementations, the live renderer with delay lines, and parity, no-allocation, benchmark and mutation tests. Plan section 15 (new) documents the project zip structure and file naming. Docs only: `DESK_QUAD_PLAN.md` sections 7, 14, 15, `HANDOFF_desk_quad_plan.md`, `HANDOFF_desk_quad_phaseC.md`; no code changed.
- **Plan change (18 Dec 2026):** Phase D split into D1 (renderer core, offline `render_quad_bed` reference, bass fold, parity and renderer benchmark; later split into D1a and D1b, see above), D2 (engine integration, master FX per channel, linked limiter, whole-callback benchmark) and D3 (live CTK / Altec / Common gains, Mixer tab Quad levels strip, optional Speaker test panel). Reason: one session cannot hold all of it, and `render_surround_bed` has no quad mode so the parity reference had to be planned first. Docs only: `DESK_QUAD_PLAN.md` section 7 and 14, `HANDOFF_desk_quad_plan.md`, `HANDOFF_desk_quad_phaseC.md`; no code changed.
- **Phase C built (18 Dec 2026):** 4-channel output stream. New setting `out_channels` (2 or 4, default 2; older `settings.json` files stay stereo) in `settings_store.py`, with an "Output channels" drop-down in the Audio panel (`audio_settings_panel.py`); a change asks for a remount like every other audio setting. `stream_config.py`: the fallback ladder now tries all 4-channel steps (exclusive, other rate, shared) and then the same steps with 2 channels; a device with fewer output channels than asked for skips the 4-channel steps up front (`check_out_channels`); labels get a ` 4ch` suffix only when not stereo, so stereo logs and the stereo ladder are exactly as before. `audio_engine.py`: logs `4-channel output was not possible (reason); running 2 channels. The rear speakers stay silent.` on a step-down; the normal mix writes FL and FR and clears columns 2 and above on every block (PortAudio buffers are not guaranteed to be zero); the F12 test signal and the latency calibration chirp play on the front pair only. New `output_router.py` (`OutputRouter`): the single place where `casio_orientation` is applied (columns 2 and 3 swapped for `keys_to_listener`); it runs once per block after every kind of output, reads the setting as one plain string, allocates nothing and is skipped on a stereo stream. `set_speaker_test` now writes logical columns and the router maps them; its `casio_orientation` argument sets the project setting (default `None` = leave it alone, it used to force `back_panel_to_listener`); `set_speaker_test_orientation` and the new `set_casio_orientation` do the same, so the Layout tab drop-down, Swap Casio L/R and the tests share one value. `tools/speaker_test_cli.py` goes through the router too. The speaker test warning for a 2-channel stream now says to set Output channels to 4. Tests: `tests/test_quad_stream.py` (42); one string check in `tests/test_speaker_test.py` updated for the new warning text.
- **Phase B built (18 Dec 2026):** new `speaker_test.py` (`MultiChannelTestSignal`, `build_loop`, `pink_noise`, `circle_gains`): ten tests T1 identify (FL 1 beep, FR 2, RR 3, RL 4), T2 solo, T3 pairs, T4 level, T5 click, T6 polarity, T7 circle, T8 60 Hz bass, T9 1 kHz clip, T10 all four. Every test is a pre-computed loop in logical order FL FR RL RR; the callback only copies slices and multiplies by a gain (no allocation, no lock). Pink noise 200 Hz - 8 kHz is exactly 3 dB per octave down, RMS level within 0.1 dB of the target, default -20 dBFS; start and stop slew in 20 ms; the Casio orientation swap reaches the right output column and changes on the next block. `AudioEngine.set_speaker_test(test_id, casio_orientation, level_dbfs, **options)`, `set_speaker_test_orientation`; plays instead of the mix (after calibration and F12 in priority). A 2-channel stream plays FL and FR only and logs that the rear needs Phase C. New registry group `Speaker Test` (4 settings: `spk_test_level_dbfs`, `spk_test_noise_lo_hz`, `spk_test_noise_hi_hz`, `spk_test_circle_period_s`). New `tools/speaker_test_cli.py` and `run_speaker_test.bat` play a test on a 4-channel device without the project (not yet tried on a real sound card). Tests: `tests/test_speaker_test.py` (62).
- **Phase A built (18 Dec 2026):** new `desk_quad.py` (geometry, four presets, `casio_column_map`, `quad_group_gains_db`, warnings, measurement sheet loader); four presets in `spatial_layout.py` (`desk_quad_rect`, `desk_quad_wide`, `desk_quad_close`, `desk_quad_custom`); registry group `Desk Quad` (13 settings incl. `casio_orientation`, `quad_level_common_db`, `quad_level_altec_db`, `quad_level_ctk_db`); Layout tab: Desk Quad fields, three level sliders, Swap Casio L/R, Load measurements, desk quad warnings; layout JSON carries the new settings; tests `tests/test_desk_quad.py` (38). Old projects and goldens unchanged. The sliders and orientation are stored only; they act live in Phases C and D.
- Plan: four-speaker desk layout (Altec VS4121 front pair + Casio CTK-2500 rear pair), 4-channel live output, test tones and a phone-based delay probe.
- Full plan `docs/DESK_QUAD_PLAN.md`, work board and start prompts `docs/HANDOFF_desk_quad_plan.md`, measurement sheet `docs/DESK_QUAD_MEASUREMENTS.md`, template `presets/desk_quad_measurements.template.json`.
- Phases: A geometry and presets, B speaker test generator, C 4-channel stream, D live quad renderer, E calibration tool, F docs and release.
- Rev 2 (plan only): `casio_orientation` is a setting you can change at any time (output router swaps Casio columns 2 and 3; question still open), and three level sliders CTK / Altec / Common (`quad_level_ctk_db`, `quad_level_altec_db`, `quad_level_common_db`; Common moves both pairs together). See plan sections 12 and 13; QA rows M41 - M42; speaker test T10.

## v057: Laptop crosstalk-cancellation mode
- New `xtc_mode` (default `laptop`; `classic` is the previous design).
- New `xtc_speaker_spacing_cm` (default 28, an estimate) and `xtc_listen_distance_cm` (default 50).
- Laptop mode: cancellation fades out below 150 Hz and above 10 kHz, one shared tone EQ, boost capped at 6 dB.
- A custom speaker layout still overrides the two measurements; the untouched 30 degree / 2 m pair does not.
- Tests: `tests/test_xtc_laptop.py`.

## Spatial Audio v3 — Final Performance, Native C99 & GUI Unfreeze Upgrade (v056)
1. **Root-Cause GUI Startup Freeze Fixes (`tab_layout.py`, `tab_spatial.py`, `app.py`):**
   - Fixed the infinite `<<TreeviewSelect>>` re-entrancy loop in `tab_layout.py` where `refresh_all()` called `selection_set()` on startup and queued an asynchronous `<<TreeviewSelect>>` after `_syncing_ui` cleared, causing `main.py` to spin at 100% CPU before painting the window.
   - Removed all heavy synchronous diagnostics (`CoverageMap`, `SweetSpotMap`, `XTC`, `RoomComparison`) from `tab_layout.Tab.__init__`, guarded and debounced `tk.Scale` probe callbacks, and deferred diagnostics to lazy `on_show()` + background worker threads.
   - Eliminated per-frame `SpatialPannerEngine.from_scene()` rebuilds in `tab_spatial.py` (`redraw_stage()` now pulls memoized engines from `GLOBAL_DP_CACHE` in `< 0.02 ms`).
   - Moved startup PortAudio/ASIO/WASAPI driver probing (`app.refresh_devices(blocking=False)`) onto a background thread scheduled after the window paints, and added `StartupPrewarmer` to warm up common layouts after launch.
2. **Portable ISO C99 Acceleration Engine (`native/spatial_accel.c`, `native/build_native.py`, `build_native.bat`, `spatial_native.py`):**
   - Compiled GIL-free C99 kernels via `ctypes.CDLL` (with transparent pure-NumPy fallback when no binary is built): `vbap_pan_batch_c`, `gerzon_metrics_batch_c`, `sweet_spot_map_c`, `lagrange3_delay_batch_c`, `householder_fdn_process_c`, and `limiter_release_envelope_c`.
   - Speedups: Sphere Coverage Map **>100×** faster, Sweet-Spot XY Map **>200×** faster, 100-track Lagrange-3 Doppler **~3–5×** faster, and 8-line Householder FDN **~5×** faster.
3. **Multi-Threading, Pipelining, Interleaving, Look-Ahead & Dynamic Programming (`spatial_pipeline.py`):**
   - **`SpatialDPCache`**: thread-safe LRU + optional `.spatial_cache/` disk memoization for panner engines, coverage maps, sweet-spot maps, XTC filter banks, room comparisons, and model HRTFs (`< 0.05 ms` hits).
   - **`DiagnosticsPipeline`**: multi-threaded worker pool with generation-ID coalescing and 2-pass interleaved coarse-to-fine rendering so GUI diagnostics never block Tk.
   - **`PipelinedSpatialProcessor`**: 3-stage pipeline combining **Stage 1 Look-Ahead Pre-Calculation** (block `k+1` gains/distances), **Stage 2 Interleaved Parallel GIL-Free C99 DSP** (`tracks[tid::W]` across CPU cores + BLAS `G @ Y`), and **Stage 3 Async Post-Calculation Telemetry** (RMS / peak / mono compatibility).
   - **`StartupPrewarmer`**: background daemon warming standard layouts (`stereo`, `5.1`, `7.1.4`) after startup.
4. **Tests:** added `tests/test_spatial_perf.py` verifying bit-close C99 vs. Python parity, DP memory+disk caching, async diagnostics coalescing, 3-stage 100-track pipelined DSP, background prewarmer, and GUI freeze regressions.

## Spatial Audio v3 — Phase 9 (Final Release: Export, Loudness, Downmix, Registry GUI, Benchmarks & Docs)
1. **New `spatial_mastering.py`:** mastering, standards-compliant downmix, loudness, mono-compatibility, and blind A/B testing driven by `spatial_params.ParameterSet`:
   - **ITU Downmix (`downmix_51_to_stereo`, `downmix_714_to_51`, `downmix_714_to_stereo`):** ITU-R BS.775 stereo fold (`L + 0.7071 C + 0.7071 Ls`) and 7.1.4 -> 5.1 fold with registry-controlled height attenuation `downmix_height_db` (default `-3.0 dB`).
   - **4× Look-Ahead True-Peak Limiter (`measure_true_peak_dbtp`, `LookaheadTruePeakLimiter`, `apply_true_peak_limiter`):** multi-channel linked look-ahead peak envelope (`limiter_ceiling_dbtp`, `limiter_lookahead_ms`) preserving spatial balance and strictly bounding inter-sample true peaks.
   - **ITU-R BS.1770-4 Integrated LUFS Meter (`k_weighting_filter`, `measure_integrated_lufs`):** exact bilinear K-weighting + 400 ms gating blocks (75% overlap), `-70 LKFS` absolute gate, `-10 dB` relative gate, momentary/short-term max, and true peak.
   - **Phase & Comb-Filter / Mono-Compatibility Check (`check_mono_compatibility`):** computes stereo-to-mono energy loss and Pearson correlation, warning whenever mono folding loses `> 3.0 dB`.
   - **Built-In Blind A/B Listening Test (`BlindABSession`):** randomized hidden X/Y auditioning of two settings with unblinding and exact two-sided binomial p-value upon completion.
2. **All Exports Ported (`spatial_export.py`, `spatial_export_dialog.py`):**
   - Added **AmbiX Order 2 (9-ch SOA)** and **AmbiX Order 3 (16-ch TOA)** via `render_ambix(order=1|2|3)` alongside FOA, Binaural WAV/MP3, Laptop/XTC WAV/MP3, 5.1, 7.1.4, and Atmos ADM.
   - Upgraded Atmos ADM `axml` to include `<width>` (source width in degrees) and `aux2noteRoomMetadata` (Room B shape, dimensions, RT60, wet) alongside 15 Hz x/y/z keyframes.
   - Added optional **Room-Free Dry Export** (`room_free=True`) and **Look-Ahead True-Peak Limiter** checkboxes to `SpatialExportDialog` while keeping migrated v1 `legacy` exports bit-exact (`0.000e+00`).
3. **Complete Parameter Registry GUI (`spatial_params_dialog.py`, `tab_layout.py`):**
   - Full grouped Parameter Registry dialog covering all registered parameters with hover **Math Tooltips** (`description`, `math_note`, range, default), per-parameter / per-group / global **Reset to Default**, an **Honest Limits** tab (Guide Section 12), and the **Blind A/B Test** dialog.
4. **Benchmarks & Final Release Documentation (`tools/bench_spatial.py`, `docs/SPATIAL_BENCH.md`, `docs/SPATIAL_MATH.md`, `docs/MANUAL_TEST_GUIDE.md`):**
   - Measured 100-track benchmark across block sizes 64, 128, and 256 (`< 50%` of block time across all DSP stages with automatic LOD) saved to `docs/SPATIAL_BENCH.md`.
   - Complete formula-to-code reference saved to `docs/SPATIAL_MATH.md`, and Spatial Audio v3 verification checklist appended to `docs/MANUAL_TEST_GUIDE.md`.
5. **Tests:** added `tests/test_spatial_phase9.py` verifying ITU downmix, true-peak limiter, BS.1770-4 LUFS, mono-compatibility warnings, AmbiX O1–O3, room-free export, ADM `<width>` + room metadata, Blind A/B test, Parameter Registry tooltips, live-vs-export parity, and v1 `.llproj` migration.

## Spatial Audio v3 — Phase 8 (Head Tracking, Sweet-Spot Map, HOA3 Rotation & Experimental WFS)
1. **New `spatial_head_tracking.py`:** complete head-tracking, listener-motion, sweet-spot, HOA3, and experimental WFS module driven by `spatial_params.ParameterSet`:
   - **Head-Frame Transform & Quaternion Smoothing (`world_to_head_frame`, `head_to_world_frame`, `HeadTrackerSmoother`):** computes `p_h = q_head^-1 * (p_world - L)` with lock-free quaternion SLERP smoothing supporting both fixed One-Pole (`head_smooth_hz`) and velocity-adaptive One-Euro (`head_smooth_mode = "one_euro"`, `head_one_euro_beta`) filters.
   - **OSC / UDP & Camera Head-Tracking Receiver (`encode_osc_message`, `parse_osc_packet`, `OSCHeadTracker`):** pure-Python OSC 1.0 UDP receiver supporting `/head/ypr`, `/head/quat`, `/head/pos`, and `/head/pose`, plus external camera pose hook (`feed_camera_pose`).
   - **Control-Rate Listener-Translation Controller (`ListenerMotionController`):** recomputes per-speaker alignment delays, gains, and VBAP matrices at `listener_control_hz` (~100 Hz) while smoothing gains (`GainVectorSmoother`) and fractional delays (`FractionalDelayLine`) across blocks for click-free listener motion.
   - **Sweet-Spot Map (`SweetSpotMap`, `compute_sweet_spot_map`):** evaluates a 2D horizontal `(x, y)` heat map of mean Gerzon `r_E` error versus listener position (with physical `1/r` speaker propagation from center calibration).
   - **Third-Order Ambisonics Internal Rotation Bus (`HOA3RotationBus`):** 16-channel order-3 AmbiX ACN/SN3D bus (`B = Y_3^T X`), rotating the entire 16-ch soundfield by head orientation in one 16×16 matrix multiply (`B' = R_SH3(q_head^-1) B`, exact to `< 1e-5` float32) and decoding flexibly to any layout (`D @ B'`).
   - **Experimental 2.5D Wave Field Synthesis (`WFSRenderer`):** documented experimental mode for large uniform linear/circular arrays with secondary-source selection, driving delays, 2.5D amplitude weights, `+3 dB/oct` pre-filter, and explicit spatial aliasing limit `f_alias = c / (2 * dx)`.
2. **Parameter Registry (`spatial_params.py`) & Engine / UI (`audio_engine.py`, `tab_layout.py`):** added `head_smooth_mode`, `head_one_euro_beta`, `head_osc_port`, `listener_control_hz`, `hoa_internal_enabled`, `wfs_enabled`, and `wfs_ref_line_m`; wired live `HeadTrackerSmoother` into `audio_engine.py` (golden legacy `head_tracking = "off"` bit-exact at `0.000e+00`); added Phase 8 registry controls and **Sphere `r_E` Map / Sweet-Spot XY Map** toggle in `tab_layout.py`.
3. **Tests:** added `tests/test_spatial_phase8.py` verifying world-direction invariance `< 1°` across 90° head rotation, One-Euro reduced lag on fast turns, live localhost OSC UDP packets, click-free listener translation (`max |dy| < 0.05`), sweet-spot map degradation off-center, HOA3 16-ch exact rotation + 100-track budget, experimental WFS driving parameters, and live audio engine 90° head-turn L/R shift.

## Spatial Audio v3 — Phase 7 (Calibration, Room A Compensation & LR4 Bass Management)
1. **New `spatial_calibration.py`:** complete speaker & real-room calibration module driven by `spatial_params.ParameterSet`:
   - **Test Signals (`generate_exp_sine_sweep`, `generate_pink_noise`, `generate_delay_click`):** exact Farina exponential sine sweep `x(t) = sin(K (e^(t/L) - 1))`, `-3 dB/oct` pink noise, and impulse delay click.
   - **Sweep Measurement & Deconvolution (`deconvolve_sweep`, `smooth_fractional_octave`, `analyze_measurement`):** regularised frequency-domain deconvolution `h = IFFT(Y(w) conj(X(w)) / (|X(w)|^2 + eps))` with sub-sample arrival peak refinement (`< 1` sample error), mid-band level readout, and 1/6-octave smoothed magnitude response (`< 0.5 dB` error).
   - **Ceiling-Echo Room Height Estimator (`solve_height_from_ceiling_echo`, `estimate_room_height_from_ir`):** inverts `sqrt(d^2 + (2H - h_s - h_m)^2)` from the measured ceiling reflection delay to estimate room height `H` within `< 0.02 m`.
   - **Bounded Minimum-Phase Correction EQ (`design_correction_eq_fir`):** computes `K_i(w) = target / |H_i(w)|` clamped strictly to `[-comp_max_cut_db, +comp_max_boost_db]` (cut > boost by default: `-6 / +3 dB`), tapered smoothly outside `[comp_eq_f_lo_hz, comp_eq_f_hi_hz]`, converted to causal minimum-phase FIR with iterative spectral bound verification; applied ONLY when `roomA_comp_enabled` AND `room_a.measured` are True.
   - **Linkwitz-Riley 4th-Order (LR4) Bass Management (`design_lr4_crossover`, `BassManagementProcessor`):** cascaded 2nd-order Butterworth HPF/LPF at `xover_hz` with exact `0.000 dB` flat magnitude sum `|H_LP + H_HP| == 1`, routing bass from speakers marked `small = True` to LFE and scaling LFE via registry `lfe_gain_db`.
   - **Live Alignment & Approximate-Room Mode (`recompute_live_alignment`, `SpeakerCalibrationProcessor`):** recomputes time/level alignment live whenever the listener moves; when `room_a.measured == False` (only room dimensions typed), applies ONLY time/level alignment, skips EQ, and emits `approx_room_no_eq` warning.
2. **Parameter Registry (`spatial_params.py`) & Scene (`spatial_scene.py`):** added `comp_eq_fir_taps`, `comp_eq_f_lo_hz`, `comp_eq_f_hi_hz`, `comp_smooth_oct_denom`, `sweep_duration_s`, `sweep_f1_hz`, `sweep_f2_hz`, and `bass_mgmt_enabled`; added `small` flag and `eq_fir` to `SpeakerSpec`.
3. **Export & UI Integration (`spatial_export.py`, `tab_layout.py`):** wired `BassManagementProcessor` into v3 surround bed export (legacy bit-exact at `0.000e+00`); added `Small (LR4)` per-speaker toggle, automatic live time/level alignment on listener move/drag, Phase 7 Compensation/Bass registry controls, and Calibration/Approximate-Room status readout to `tab_layout.py`.
4. **Tests:** added `tests/test_spatial_phase7.py` verifying test signals, simulated sweep deconvolution (`< 1` sample delay & `< 0.5 dB` magnitude error), ceiling-echo height inversion, strict EQ cut/boost bounds, LR4 flat crossover sum (`< 0.001 dB`), bass routing to LFE, approximate-room mode warning & EQ suppression, and surround export integration.

## Spatial Audio v3 — Phase 6 (Room Model: Room A Real, Room B Virtual, Image Sources & FDN Tail)
1. **New `spatial_room.py`:** complete physical room acoustics module driven by `spatial_params.ParameterSet`:
   - **Published Materials Table (`MATERIALS_TABLE`):** 6 octave bands (125, 250, 500, 1k, 2k, 4k Hz) for `concrete`, `glass`, `plaster`, `wood_floor`, `carpet`, `curtain`, `foam`, and `open_window`, all user-editable per surface, with pressure reflection factor `R = sqrt(1 - alpha)` (`R = 0` when `surface.enabled = False`).
   - **RT60, Critical Distance, Schroeder Frequency & Room Modes (`analyze_room`, `sabine_rt60`, `eyring_rt60`, `critical_distance_m`, `schroeder_frequency_hz`, `compute_cuboid_modes`):** computes per-band area-weighted absorption and RT60 for cuboid and sphere (`V/S = R/3`, auto-selecting Eyring when `a_mean > 0.2`, else Sabine), critical distance `d_c = 0.057 sqrt(Q V / RT60)`, Schroeder frequency `f_S = 2000 sqrt(RT60 / V)`, and sorted axial/tangential/oblique cuboid eigenmodes `f = (c/2) sqrt((nx/L)^2 + (ny/W)^2 + (nz/H)^2)`.
   - **Cuboid Image-Source Early Reflections (`compute_cuboid_image_sources`, `effective_er_order`):** Allen-Berkley parity/hit-count image-source method (orders 0..3: 6 / 24 / 62 images) with exact `(r' - r)/c` excess delay, `(1/r') prod R_wall` gain, arrival direction for Phase 2 panning, and automatic level-of-detail scaling at high track counts.
   - **Sphere Ray Tracing (`trace_sphere_reflections`):** specular ray tracing inside spherical rooms using `spatial_math.reflect`, with automatic focus-echo warning at `2R / c`.
   - **8-Line Orthogonal Householder FDN Late Tail (`HouseholderFDN`, `VirtualRoomProcessor`, `measure_schroeder_rt60`):** mutually prime delay lengths, orthogonal feedback `A = I - (2/N) u u^T`, exact per-line decay gain `g_i = 10^(-3 m_i / (fs * RT60))`, per-band 1-pole loop damping, raised-cosine ER-to-late crossfade around `er_late_crossfade_ms` (~70 ms), and Schroeder T30 verification matching target RT60 within `< 1%` (target `< 10%`) at `~0.12 ms/block`.
   - **Room A vs. Room B Comparison & Warnings (`compare_room_a_vs_room_b`):** reports `RT60_A`, `RT60_B`, `d_c`, `f_S`, nearest speaker distance, and first reflection delays; warns on Room B drier than Room A, listener beyond `d_c`, first-reflection collision within 3 ms, and sphere focus echoes; automatically ignores Room A on `headphones`.
2. **Parameter Registry (`spatial_params.py`) & UI (`tab_layout.py`):** added `er_auto_lod`, `er_late_crossfade_ms`, `rt60_formula`, and `sphere_ray_count` to the `Room` group; added Room A / Room B shape, dimensions, and material controls, live Room A vs. Room B comparison & warnings readout, and a **Cuboid Room Modes Chart** canvas to `tab_layout.py`.
3. **Engine & Export Integration (`audio_engine.py`, `spatial_export.py`):** wired `VirtualRoomProcessor` (Room B FDN late bus) into live playback and offline stereo export for v3 scenes while preserving bit-exact v1 `legacy` parity (`0.000e+00`).
4. **Tests:** added `tests/test_spatial_phase6.py` verifying materials & reflection factors, Sabine/Eyring/sphere RT60 formulas, one-wall first reflection delay `(r' - r)/c`, order 1/2/3 image counts & auto-LOD, sphere focus echo, Schroeder-integrated FDN decay `< 10%` error across 0.4–2.5 s, Room A vs. Room B warnings + headphone ignore, and live/export FDN tail integration.

## Spatial Audio v3 — Phase 5 (Source Physics: Directivity, Width, Near Field, Occlusion & Extra Motions)
1. **New `spatial_source.py`:** complete physical source model and motion library driven by `spatial_params.ParameterSet`:
   - **Orientation & Directivity (`directivity_gain`, `directivity_rear_cutoff_hz`, `DirectivityFilter`):** exact polar law `g_dir = a + (1 - a) * cos(theta_f)` (exact at 0°, 90°, 180°) with gentle off-axis/rear HF 1-pole roll-off (`directivity_hf_rolloff_hz`).
   - **Decorrelated Source Width (`DecorrelatedWidthProcessor`, `spread_directions_tangent`):** splits mono source into `n` (`1, 3, 5`) unity-magnitude cascaded Schroeder all-pass decorrelated copies with sub-ms offsets (`< 1 ms`) spread across `width_deg`, scaled by `1 / sqrt(n)` so summed incoherent and VBAP speaker power remain invariant within `< 0.1 dB`.
   - **Near-Field Proximity (`near_field_boost_db`, `near_field_ild_scale`, `NearFieldShelfFilter`):** RBJ 2nd-order low-shelf boost `+(1 - r / r_nf) * near_field_shelf_db` (default `+(1 - r) * 3 dB` for `r < 1 m`) and near-field ILD widening; exact bypass for `r >= r_nf`.
   - **Line-of-Sight Occlusion & Optional Fresnel Diffraction (`OccluderBox`, `room_wall_occluders`, `segment_intersects_aabb`, `fresnel_diffraction_amount`, `evaluate_occlusion`, `OcclusionFilter`):** exact 3D Kay-Kajiya ray/box intersection through room walls and custom boxes applying `occlusion_atten_db` (default `-6 dB`) and `occlusion_lpf_hz` (default `1500 Hz`) strictly when blocked, with optional Fresnel-number (`N_F = 2 * delta_d / lambda`) shadow smoothing.
   - **Optional Velocity Modulation (`compute_velocity_modulation`):** speed-driven brightness and wet modulation (off by default).
   - **Extra Motion Generators (all returning `SourceKinematics(position, velocity, facing, ...)`):** Cubic Bezier (`eval_bezier_motion`), Catmull-Rom Spline (`eval_spline_motion`), Damped Pendulum (`eval_damped_pendulum_motion`), Ballistic Bounce with energy loss (`eval_bounce_loss_motion`), Spring-Damper Follow/Attract (`FollowAttractAgent`), and Reynolds Boids Flocking (`FlockingSimulation`, `generate_flocking_paths`).
2. **Parameter Registry (`spatial_params.py`) & UI (`tab_layout.py`):** added 13 Phase 5 Source physics settings (`directivity_hf_rolloff_hz`, `width_copies`, `near_field_enabled`, `near_field_radius_m`, `near_field_shelf_db`, `near_field_shelf_hz`, `occlusion_enabled`, `occlusion_lpf_hz`, `occlusion_atten_db`, `diffraction_enabled`, `velocity_mod_enabled`, `velocity_bright_hz_per_ms`, `velocity_wet_per_ms`) and exposed them in the Layout tab registry panel.
3. **Scene, Motion & Engine Integration (`spatial_scene.py`, `spatial_audio.py`, `audio_engine.py`, `spatial_export.py`):** added serialized `occluders` on `SpatialSceneV2`, added `bezier`, `spline`, `damped_pendulum`, `bounce_loss` to `MOTION_MODES` and `flocking` to `BULK_PRESETS`, and wired `SourcePhysicsProcessor` into live playback and offline export (keeping v1 `legacy` scenes bit-exact at `0.000e+00`).
4. **Tests:** added `tests/test_spatial_phase5.py` verifying directivity exactness at 0/90/180°, decorrelated width power invariance `< 0.1 dB`, near-field RBJ low-shelf, strict wall-crossing occlusion + Fresnel diffraction, all 6 extra motion generators, and live/export integration.

## Spatial Audio v3 — Phase 4 (Binaural, Min-Phase + ITD HRTF, SOFA Loader & True XTC)
1. **New `spatial_binaural.py`:**
   - **Min-phase + Pure-ITD HRTF decomposition (`to_minimum_phase`, `estimate_itd_samples`, `decompose_hrir_pair`, `apply_fractional_itd_to_hrir`):** real-cepstrum minimum-phase conversion preserves exact HRIR magnitude (`< 0.05 dB`) while factoring signed pure ITD so spherical interpolation never smears interaural timing.
   - **SOFA HRTF Loader & Barycentric Spherical Interpolation (`HRTFDataset`, `load_sofa`, `save_sofa_hdf5`, `build_model_hrtf_dataset`):** reads standard AES69 `.sofa` (HDF5/NetCDF4 via optional `h5py`) and `.npz` HRIR tables, automatically resamples to engine sample rate, reports dataset license metadata, and interpolates any 3D direction via positive barycentric weights across the 3 nearest measured directions on S^2.
   - **Uniform Partitioned FFT Convolution (`PartitionedConvolver`, `BatchedBinauralConvolver`):** engine-block-sized uniform overlap-save partitions with frequency-domain delay line; batches all K sources into a single `rfft` and frequency-domain sum so 100 tracks with 256-tap HRIRs require only 2 inverse FFTs per block.
   - **True 2-Speaker Regularised Crosstalk Cancellation (`design_xtc_filters`, `CrosstalkCanceller`, `extract_stereo_speaker_positions`):** builds the 2x2 acoustic path matrix `C_ij(w)` from real speaker & ear positions (falling back to registry `speaker_span_deg`), applies Brown-Duda spherical head-shadowing (`xtc_head_shadow`), computes `H(w) = C^H (C C^H + beta(w) I)^-1` with raised regularisation below 200 Hz and above 8 kHz, and converts to a strictly stable causal 256-tap Hann-windowed FIR (`>= 22 dB` minimum and `>= 34 dB` broadband channel separation across 300 Hz – 6 kHz at default 30° span).
2. **Parameter Registry (`spatial_params.py`) & Scene (`spatial_scene.py`):** added `xtc_enabled` (`bool`, default `True`), `xtc_head_shadow` (`0..0.95`, default `0.75`), `xtc_fir_taps` (`128, 256, 512`, default `256`), and scene `sofa_path`.
3. **Engine, Export & UI Integration (`audio_engine.py`, `spatial_export.py`, `tab_layout.py`):** wired optional SOFA `BatchedBinauralConvolver` and stereo `CrosstalkCanceller` into live playback and offline export (keeping `panner == "legacy"` bit-exact at `0.000e+00`); added **LOAD SOFA HRTF...** button, Phase 4 registry fields, and live **XTC 300–6 kHz Separation** diagnostics readout in `tab_layout.py`.
4. **Tests:** added `tests/test_spatial_phase4.py` verifying min-phase magnitude preservation, Woodworth ITD match within `< 1` sample across interpolated directions, AES69 SOFA HDF5 write/read/resample round-trip, partitioned FFT convolution exactness, XTC `>= 15 dB` separation across 300 Hz – 6 kHz + time-domain 1 kHz test, live/export integration, and 100-track real-time budget.

## Spatial Audio v3 — Phase 3 (Distance, Propagation Delay, Doppler & Interpolation)
1. **New `spatial_propagation.py`:** physically consistent propagation delay, Doppler, air absorption, and distance law driven by `spatial_params.ParameterSet`:
   - **`FractionalDelayLine`**: variable fractional delay implementing `y(t) = x(t - tau(t))` with buffer size `ceil(max_delay_ms * fs / 1000) + order`, supporting Lagrange interpolation orders **1** (linear), **3** (cubic, default), **7** (8-tap), and **16-tap Blackman-windowed sinc** (`"sinc16"`) for offline export; continuous per-sample delay ramps across blocks; anti-aliasing slew-rate clamp `|dtau/dt| <= 0.499 < 0.5` with clamp counter and warning.
   - **`solve_retarded_time`**: solves exact emission time `t - t_e = ||p(t_e) - L|| / c` via 2 fixed-point iterations (optional via `retarded_time_enabled`, default first-order delay).
   - **`PropagationProcessor`**: combines distance `r(t) = ||p(t) - L||`, `tau_eff = tau_0 + doppler_strength * (tau - tau_0)` (so `doppler_enabled = False` or `doppler_strength = 0` produces fixed delay and zero pitch shift), `FractionalDelayLine`, `AirAbsorptionFilter`, and smooth distance attenuation `(r_ref / max(r, r_min))^distance_law_exp`.
   - **Air Absorption (`air_absorption_cutoff_hz`, `iso9613_alpha_db_per_m`, `AirAbsorptionFilter`)**: supports both the fast `18000 / (1 + k * r)` model (`k = 0.28 / m` at 20 °C, 50% RH) and the full **ISO 9613-1** atmospheric attenuation formula (`air_absorption_mode = "iso9613"`).
   - **`BatchedPropagationBank`**: real-time-safe vectorized 2D power-of-two circular delay + Doppler + distance bank for 100+ tracks simultaneously.
2. **Parameter Registry (`spatial_params.py`) & UI (`tab_layout.py`):** added `retarded_time_enabled` (`bool`, default `False`) and `air_absorption_mode` (`"simple"`, `"iso9613"`, default `"simple"`); exposed all Phase 3 controls (`doppler_enabled`, `doppler_strength`, `max_delay_ms`, `frac_delay_order`, `retarded_time_enabled`, `humidity_pct`, `air_absorption_mode`) in the Layout tab Parameter Registry inspector.
3. **Engine & Export Integration (`audio_engine.py`, `spatial_export.py`):** optional real-time Doppler/propagation on active 3D tracks when `doppler_enabled = True` and offline 16-tap windowed-sinc Doppler in stereo & surround exports; default `doppler_enabled = False` preserves bit-exact golden legacy output (`0.000e+00`).
4. **Tests:** added `tests/test_spatial_phase3.py` verifying all 4 interpolation kernels, the **10 m/s receding 1 kHz tone Doppler test** (within `< 0.01%` vs 1% acceptance target), `tau` continuity, `doppler_strength = 0` zero pitch shift, retarded-time convergence, slew-rate clamping + warning, ISO 9613-1 air absorption, live/offline integration, and 100-track real-time budget.

## Spatial Audio v3 — Phase 2 (Renderer Core: VBAP, Ambisonics & Gerzon Diagnostics)
1. **New `spatial_panner.py`:** exact directional panning core driven by `spatial_params.ParameterSet`:
   - **`VBAPPanner`**: 3D spherical `ConvexHull` triangulation with precomputed `L^-1` per triplet, single-BLAS vectorized `pan_batch`, automatic imaginary nadir `(0, 0, -1)` (and zenith `(0, 0, +1)` for planar rings) with fixed-neighbor redistribution guaranteeing strict C^0 continuity across every triplet edge, pairwise 2x2 VBAP for stereo with continuous rear crossfade wedge, `power` (`||g||_2 = 1`), `amplitude` (`||g||_1 = 1`), and `energy`/VBIP (`sqrt(g~)`) norms, plus Pulkki MDAP spread (`vbap_spread_deg`) preserving loudness.
   - **`AmbisonicPanner`**: real AmbiX (ACN / SN3D) spherical harmonics for orders 1–3 (4, 9, 16 channels), exact Daniel/Zotter 3D max-rE order weighting (`ambisonic_max_re`), pseudo-inverse decoder `D = pinv(Y_spk^T) diag(a)`, vectorized `pan_batch`, and exact block-diagonal SH scene rotation matrix `sh_rotation_matrix` (`b' = R_sh @ b`, error `< 1e-12`).
   - **`LegacyPanner`**, **`distance_gain`** (`(r_ref / max(r, r_min))^exp`), **`GainVectorSmoother`** (click-free linear block ramp), **`SpatialPannerEngine`** (`G @ X` batched matrix output), and **Gerzon Diagnostics** (`compute_gerzon_vectors` for `r_V`, `r_E`, lengths, angular errors, norms, plus `compute_layout_coverage_map`).
2. **Parameter Registry (`spatial_params.py`):** added `ambisonic_order` (`1, 2, 3`), `ambisonic_max_re` (`bool`, default `True`), and `"energy"` (VBIP) option on `vbap_norm`.
3. **Diagnostics UI & Export Integration:** added Panning registry controls, live per-source `r_V`/`r_E` probe readout, and interactive **Sphere Coverage Heatmap** (`r_E` error over Azimuth x Elevation with speaker markers) to `tab_layout.py`; added live selected-track Gerzon readout to `tab_spatial.py`; wired `spatial_export.py` surround rendering to `SpatialPannerEngine` for `vbap`/`ambisonic` while preserving bit-exact `legacy` parity (`0.000e+00` golden error).
4. **Tests:** added `tests/test_spatial_phase2.py` verifying VBAP norms (`< 1e-6`), imaginary speakers, triplet-edge continuity, MDAP loudness invariance, Ambisonic SH rotation (`< 1e-12`) & max-rE, Gerzon `r_E < 5 deg` acceptance targets, coverage map, gain smoother, surround export, and 100-track real-time budget (`< 50%` of 5.33 ms).

## Spatial Audio v3 — Phase 1 (Speaker Layout, Listener & 3D Layout Editor)
1. **New `spatial_layout.py`:** full speaker/listener layout preset generator (`stereo` with registry `speaker_span_deg`, `5.1`, `7.1.4`, `quad`, `cube`, `custom`), live derived speaker metrics (`distance_m`, `azimuth_deg`, `elevation_deg`, `auto_delay_ms = (r_max - r_i)/c`, `auto_gain_lin = (r_i / r_ref)^exp`), one-click auto-alignment, click-arrival acoustic verification model (`simulate_aligned_click`), geometric validity checks (`coincident_speakers < 0.05 m`, `too_close < 0.30 m`, `listener_too_close < 0.30 m`, `sphere_hole_gt_90 > 90°`, `listener_outside_hull`), snap options (`0.1/0.25/0.5 m` grid, `15°/0.25 m` ring), L/R mirror symmetry, and standalone JSON layout save/load.
2. **New `tab_layout.py` (7th tab `Layout`, `Ctrl+7`):** interactive pure-Tkinter 3D Layout Editor with preset selector, draggable speakers & listener (left-drag X/Y, Shift/right-drag Z, background drag orbit, wheel zoom), exact metre/degree/ms/dB numeric inspector, live alignment table, color-coded warnings box, mirror-symmetry & snap toggles, and Parameter Registry acoustic controls (`output_mode`, `temperature_c`, `ref_distance_m`, `min_distance_m`, `distance_law_exp`, `speaker_span_deg`).
3. **Scene v2 Integration:** `audio_engine.py` and `app.py` now hold `SpatialSceneV2` natively (preserving 100% v1 `.llproj` compatibility); `tab_spatial.py` renders the real layout speakers when `7.1.4 Cage` / speakers overlay is active.
4. **Tests:** added `tests/test_spatial_phase1.py` verifying all presets, derived alignment formulas, click arrival coincidence within `< 1` sample, all 4 layout warning types, snap & mirror symmetry, and JSON layout save/load; updated tab shell tests for 7 tabs.

## Spatial Audio v3 — Phase 0 (Foundations, Parameter Registry, Scene v2 & Migration)
1. **New `spatial_math.py`:** float64 3D vector helpers, World-frame spherical/Cartesian/cylindrical conversions (+X right, +Y front, +Z up), unit quaternions (multiply, axis-angle, yaw/pitch/roll, 3x3 matrix conversion, vector rotation, shortest-arc SLERP), 4x4 homogeneous rigid-body transforms (`M = [R t; 0 1]`, `M^-1`, `world_to_listener` / `listener_to_world`), specular ray reflection (`d' = d - 2(d.n)n`), temperature-dependent speed of sound (`c = 331.3 + 0.606 T`), and analytic Woodworth ITD. Every function documents its formula, units, and coordinate frame.
2. **New `spatial_params.py`:** single-source-of-truth Parameter Registry (`PARAM_REGISTRY`, `PARAM_BY_KEY`, `ParameterSet`) covering all 33 spatial parameters from Section 2.4 with `key, group, label, unit, min, max, choices, default, description, math_note`, clamping/strict validation, and serialization.
3. **New `spatial_scene.py`:** `SpatialSceneV2` (`spatial_version = 2`) holding `ListenerSpec`, `SpeakerSpec`, `RoomSpec` (Room A real + Room B virtual, cuboid/sphere, default home ceiling `H = 2.6 m`), and `ParameterSet`; automatic v1 -> v2 migration (`migrate_v1_scene`, setting `panner = "legacy"` so old projects keep identical sound); and `evaluate_source_kinematics` (`SpatialConfig.evaluate_kinematics`) returning `(position, velocity dp/dt, facing)` while keeping `SpatialConfig.evaluate` unchanged.
4. **Project I/O & Golden Regression Net:** `project_io.py` stamps `spatial_version = 2` on save and migrates v1 `.llproj` scenes automatically on load. Added `tools/golden_spatial.py`, `tests/golden/spatial_v1_legacy.npz`, and `tests/test_spatial_phase0.py` verifying round-trip conversions (< 1e-9), quaternion/matrix equivalence, SLERP, analytic circular-orbit kinematics, and golden legacy audio match within 1e-5.

## v2.0-rc12 - crackle fix: split streams on by default, AUTO block 160
Found with tools/split_test.py on the test PC (WASAPI, Microsoft HD Audio): ONE exclusive duplex stream crackles at every block size (about 1000-2900 clicks/min, status flags 0, so it is not a callback overrun). Separate input and output streams are clean at block 256 and 64, but split with exclusive input at block 128 is BAD (about 4000 clicks/min).
1. **Split in/out is now the default** (`DEFAULT_SETTINGS["split"]`, the panel checkbox and the AUTO button). The old default opened the single duplex stream.
2. **AUTO block is 160** (was 128). One constant: `settings_store.AUTO_BLOCK`. 160 is not yet confirmed by a long split_test.py run on the test PC; change the constant if it is not clean.
3. **Old settings.json is migrated once** (`audio_defaults` = 2): a file without it gets split on and block 128 replaced by 160. Other block sizes are kept; after the migration the user's own choice is kept.
4. AUTO log line now prints the real rate and block size.
- Tests: updated the defaults tests, added LegacySettingsMigrationTests. Latency: split adds about one block (PREFILL_BLOCKS) - re-measure the round trip.

## v2.0-rc11 - tabbed full-screen GUI (phase 9)
The single crowded window is replaced by a top bar plus four tabs. No audio or DSP behaviour changed (golden files untouched).
1. **App shell (T010):** persistent top bar (transport, master volume, meters, status line) and tabs Tracks / Mixer / Audio / Debug; opens maximized, F11 full screen, `Ctrl+1`..`Ctrl+4` switch tabs.
2. **Tracks tab (T011, T015):** full-screen editing workspace with ZOOM -/+/FIT, Ctrl+wheel zoom about the pointer, ROWS -/+, wheel and Shift+wheel scrolling, virtual horizontal scrolling (deep zoom stays fast), follow-playhead only while playing. Clip editing: click to select, drag with snapping (playhead, 0, other clips; Shift or Alt turns snapping off, Shift+drag = 10x slower), Left/Right nudge 10 ms (Shift 100 ms), time readout, double-click opens FX, double-click the name renames.
3. **Mixer tab (T014):** channel strips with live level meters (new per-track `Track.peak`), ARM / M / S, PAN, fader with dB readout, five FX buttons, MASTER strip in step with the top-bar slider.
4. **Audio tab (T012):** devices, calibration, monitoring switches and a big Live Status. **Debug tab (T013):** Log with level chips and search, Engine cards, sortable Devices and Tracks, Load graph, Report preview.
5. **UI scale (T016):** 80-200 %, `Ctrl+plus` / `Ctrl+minus` / `Ctrl+0` and View menu, saved as `ui_scale` in settings.json. From 130 % the top bar wraps onto a second line.
6. **Foundation (T008, T009):** theme and scalable fonts (`ui_theme.py`), `scroll_frame.py`, `timeline_view.py` (zoom, fit, row heights, ruler ticks), screenshot helper `tools/gui_shot.py`.
- README: new window tour, shortcut table, project layout; test command is unittest (pytest crashes on the test PC).
- Tests: 373 at the end of T016 (sandbox, Xvfb, all OK). T017 could NOT re-run them (no Tk in that session); see the session note.
- Known limits: at 200 % on a 1366 px screen the top bar row 1 is wider than the screen (175 % fits); Mixer strips are rebuilt on each scale change (meters reset); VOL and PAN sliders overlap a little in the 96 px track row. Real-PC checks are rows M19 onward in docs/QA_RESULTS.md.

## v2.0-rc10 - clean audio pack (crackle / noise / pops)
Found while testing M3-M7: crackle at the END of notes, constant clicks, and a buzz after STOP.
1. **STOP now really stops.** The callback kept mixing the same frozen block when the transport was stopped (a buzz). Playback now fades out over ~8 ms on STOP, fades in on PLAY, and tracks are skipped while stopped.
2. **CLEAN INPUT** (new checkbox, on by default): a 20 Hz DC blocker plus a gentle downward expander (threshold -55 dBFS, 2:1, max -30 dB, 1 ms attack, 100 ms release) on the live input, before monitoring, recording and all effects. Hiss and the noisy end of a fading note are no longer amplified by the compressor / distortion. The IN meter still shows the raw input.
3. **Distortion**: first-order anti-derivative anti-aliasing (ADAA) instead of plain tanh (27-55 dB less aliasing in tests, no latency apart from a 0.5-sample smoothing), and small-signal gain capped at 6x (was 10x), so quiet tails are boosted less. Sound at the same drive setting is therefore a little less extreme.
4. **Master limiter**: plain tanh (which bent even quiet signals) replaced by a transparent soft-knee limiter: unchanged below 0.8, smoothly rounded above, never over 1.0. Live output and exported mixdown use the same function. Note: normal levels are now a little louder than in rc9.
5. **Smoothing (no zipper clicks)**: master volume, track volume, pan, mute/solo, distortion drive/mix, compressor threshold/ratio/makeup, delay mix, reverb mix and room size now glide over ~8-10 ms; changing the delay TIME crossfades between old and new tap. Not smoothed (known gap): EQ band gains, delay feedback.
6. **Tails and denormals**: a track's chain keeps running at least 0.25 s after its audio ends, the last block is faded, then ALL filter/delay/reverb memory is cleared in place (no stale state to click on the next note). Stopping the transport clears it too. Always-running master chains get a cheap sweep that zeroes values below 1e-30 (1/8 of the work every ~40 ms) so decaying tails never become slow denormal numbers. (Python cannot set the CPU's flush-to-zero flag, hence the sweep.)
- Not done: crossfade at the loop-wrap point and at record punch-in/out.
- Tests: 198 (was 161). Updated on purpose: engine / project tests that expected tanh, the room-size test (now glides), golden `all_fx` (distortion changed; delay / reverb / compressor baselines untouched and still match to 3e-8). New: tests/test_phase8_clean_audio.py. Tests that check bit-exact audio paths run with CLEAN INPUT off (tests/fake_stream.py).
- CPU: about +0.2 ms per block on average in the worst case (4 tracks, every effect, master FX, live monitoring) on the build sandbox; worst block 1.1-1.5 ms against a 2.67 ms budget. Re-run the soak on the real PC.
- Includes the rc7 layout, rc8 ruler and rc9 export-button fixes.

## v2.0-rc9 - EXPORT MIX button stayed on "RENDERING..." (found at checklist M8)
- Bug: the export itself worked (the file was written and "Mixdown exported" was logged within a second), but the button kept saying RENDERING... and stayed greyed out, so a second export was impossible without restarting.
- Cause: the 30 ms housekeeping loop tested `export_btn["state"] == "disabled"`; ttk returns a Tcl object there, not a string, so the test was never true.
- Fix: the loop now restores the button by checking its text. No audio or DSP code changed. Includes the rc7 layout fix and the rc8 ruler fix.

## v2.0-rc8 - time ruler did not follow ZOOM (found at checklist M5)
- Bug: ZOOM + / ZOOM - rescaled the waveform clips but not the time ruler, so after zooming the ruler showed wrong times (a 5.44 s clip looked 13 s long).
- Fix: the ruler now redraws on every zoom change (`self.view.add_listener(self.ruler.redraw)`). Click-to-seek was already correct. No audio or DSP code changed.
- Also includes the rc7 layout fix below.

## v2.0-rc7 - track rows were hidden on small screens (found at checklist M5)
- Bug: on a 1440x900 screen the timeline area shrank to just the ruler, so the track rows (name, ARM, FX, waveform) were not visible and a track could not be armed.
- Fix: the timeline row now keeps a minimum height of 190 px (one full track row, ruler and scrollbar), and the Debug Center tabs are shorter (4 rows instead of 7). No audio or DSP code changed.
- Tip: the green hint banner at the top can be closed with "Got it" to free more room.

## v2.0-rc6 - AUTO picked the wrong input device (found at checklist M2)
- Bug: with a USB webcam microphone plugged in, AUTO selected it as the input (it was the first WASAPI input in the list and only supports 16000 Hz), so MOUNT failed with `Invalid sample rate` in every mode. Cause: the "default device" flags only knew the MME default, which never matches a WASAPI device, and the name fallback failed because MME cuts names at 31 characters. The soak tool was not affected because it asks WASAPI for its own default devices.
- Fix: the default flags now cover the default device of every host API (`settings_store.default_device_ids`, used by `AudioEngine.probe_all_devices`), and the name fallback also matches MME-shortened names. The Devices tab now shows DEFAULT-IN / DEFAULT-OUT for each driver's default.
- README troubleshooting: row for `Invalid sample rate`.
- tests: 161 (unittest OK), 5 new regression tests in tests/test_phase7c.py using the real device list from the user's PC.

## v2.0-rc5 - power plan found, safe block size chosen
- Root cause of the live-only dropouts: the Windows **Balanced** power plan. With High performance, the rc4 code passes: 5 of 5 one-minute experiments clean, and 10-minute soaks with all effects: block 256 = 0 late blocks (twice), block 128 = 6-7 late blocks in 225,000, block 64 = 9 in 450,018.
- Measured round trip (cable calibration): 9.60 ms at block 128, 12.29 ms at block 256.
- 10-minute soak, block 128, typical effects: 0 late blocks in 225,023 (13.6 % CPU).
- AUTO and the default block size are now **128** (was 64). Settings saved by older versions keep their block size until AUTO is pressed.
- New `power_plan.py`: after MOUNT the app reads the Windows power plan and logs a WARN if it is Balanced or Power saver. It never changes the plan. The debug report has a `Power plan:` line.
- README: power plan section with the measured table, `--fx` soak option, updated troubleshooting.
- tests: 156 (unittest OK on the real PC, 0 skipped), new tests/test_phase7c.py. Two Tk panel tests that assumed the old default block 64 were updated to 128.
- Not changed: DSP code and effect behaviour, process priority/timer tuning (no measurable gain). Not done: RTT at block 64, 10-minute typical-effects soak at block 64, manual checklist M1-M13 on the real PC (mostly), PyInstaller build.

## v2.0-rc4 - first real speed-ups (DSP) and engine-only test
- Round-1 live experiments (switch interval, process priority, 1 ms timer) did not help. The priority option had a bug (did not apply) and is fixed (proper ctypes types).
- Reverb: combs now process the whole block and each all-pass is chunked by its own delay length (same samples as before, 12 -> 7 Python calls per block at block 128). dsp_bench reverb 1.4 % -> 1.0 % at block 128.
- Compressor: REFINE 2 -> 1 (about 20 % faster). Max error vs the v1.1 reference stays below -99 dBFS on noise, bursts, clicks, level steps and a square wave (test limit -60 dBFS).
- `tools/soak_test.py --fx none|typical|all` (all start from every effect OFF). `none` measures the engine alone. New `run_experiments2.bat`.
- tests: 149 (unittest OK).

## v2.0-rc3 - live speed experiments
- Profiler on a real PC: offline callback is steady (1.11 ms at block 128, no spikes, GC not the cause); the live soak is twice as slow with spikes, so the cause is live-only.
- `tools/soak_test.py` live options: `--switch-interval`, `--priority high`, `--timer1`. New `run_experiments.bat`. tests/test_phase7.py: tuning test (146 tests).
- Still not fixed: live soak fails at blocks 64/128/256.

## v2.0-rc2 - performance diagnostics (after the first live soak FAILED on a real PC)
- Live soak at block 64/128/256 failed (see HANDOFF_phase7b_live_soak.md). New `tools/profile_callback.py`, `run_diagnostics.bat`, `run_soak.bat`.
- Tests: unclosed-file warnings fixed. docs/ now holds the Developer Guide.
- The performance fix itself is NOT done yet (next session).

## v2.0 - Phase 7 (final QA, packaging, docs)
- Version 2.0 everywhere: one `version.py`, shown in the window title and the debug report. Project files get an `app_version` stamp (file format version is unchanged; v1.x files still load).
- New `tools/soak_test.py`: 4 takes recorded and overdubbed, all effects on every track and the master bus. `--offline` checks CPU headroom without a sound card; `--live` uses the real sound card (WASAPI exclusive 48000/64) and judges xruns. Exit code 0 = PASS.
- `latency_lab.py dsp-bench`: the literal `%%` in the two heading lines now prints `%`.
- New `run_looper.bat` (checks Python 3.10+, installs requirements, starts the app, writes `logs\launcher.log` on failure).
- README rewritten for v2.0: install, exclusive mode and its side effects, GUI tour, calibration, Debug Center, troubleshooting table, how to run tests and the soak test.
- New `docs/QA_RESULTS.md`: automated results filled in, manual checklist M1-M11 and the real-PC soak left for the user to tick.
- tests/test_phase7.py.
- Not done on purpose: PyInstaller build (needs a Windows machine; see README).

## Phase 6 - Debug Center and logging
- New `debug_log.py` (pure Python): levels DEBUG/INFO/WARN/ERROR/CRIT, ring buffer (last 2,000 lines), rotating file `logs/looper.log`, `log_rt()` for the audio callback (only counts; the GUI turns counts into lines), debug report builder, global exception handler, test-signal generator.
- New `debug_center.py`: panel [4] is now a DEBUG CENTER with tabs Log (level filter + search, coloured), Engine (live values), Devices (inventory + Rescan), Tracks (length, offset, effects on, estimated CPU).
- COPY DEBUG REPORT: clipboard + `logs/report_<time>.txt` (versions, settings, engine, telemetry, calibration, devices, last 100 log lines).
- Errors in the GUI or in threads are written to the log with traceback and shown as a short message; the app keeps running.
- F12 shows a test signal bar (sine 440 Hz / noise, level 0.1) that plays instead of the looper mix, no cable needed. It stops on UNMOUNT.
- `app.log()` keeps its signature; every line now also goes to the file. Audio callback counts PortAudio status flags via `log_rt`.
- tests/test_phase6.py (16 tests).

## Phase 5 - in-app latency calibration
- New `latency_core.py`: chirp, analysis and verdict code moved out of `latency_lab.py` (CLI now imports it: one copy).
- `AudioEngine.run_calibration()`, `set_calibration()`, `measured_rtt_ms()`; log lines `[CALIB] ...`.
- Panel [1]: CALIBRATE LATENCY button + result card (RTT, jitter, level dBFS, status OK / TOO QUIET / CLIPPING / NO SIGNAL).
- Good result is saved in settings.json (`calibration`), fills Record offset and `engine.record_latency_samples`.
- Status line: `RTT x ms (measured)` in blue when calibrated for the running mode, else grey `(reported, not measured)`.
- tests/test_phase5.py (14 tests). 4a status-text test updated for the new label.

## v1.2-dev — Phase 4b (audio settings panel + settings.json)

- New panel [1] `audio_settings_panel.py`: Driver, Exclusive/Shared, sample rate (44100/48000), block size (32-512), input/output lists filtered by the chosen driver, **Record offset (ms)**, **AUTO (recommended)** button (WASAPI exclusive 48000 / 64 + Windows default devices), MOUNT button. Exclusive is only offered on WASAPI. The sample-rate box is locked while tracks exist.
- Changing a setting while mounted asks "unmount and mount again now?"; "No" puts the old value back. Changing only the record offset never asks.
- Record offset (ms) is converted to samples when you press RECORD and feeds `engine.record_latency_samples` (log: `[LOOPER] Record offset compensated by ... ms`).
- New `settings_store.py` (pure Python): `settings.json` next to `main.py` stores driver, mode, rate, block, record offset and the device NAMES (ids change between boots). Missing or broken files and bad values are ignored per key. Saved on mount, on a settings change and on close; used to preselect everything at start.
- Project files get an `audio` section (`sample_rate`, `block_size`). Old files load with defaults. Loading a project while unmounted switches the engine rate to the project's rate.
- Tests: `tests/test_phase4b.py` (21 tests, 4 of them a real-Tk smoke test that is skipped where Tk is missing). Total 107.

## v1.2-dev — Phase 4a (telemetry + status line + load graph)

- New `telemetry.py`: the audio callback times itself (`time.perf_counter`) and stores last / average / worst callback time, a 100-block history, and counters for xruns (input/output underflow/overflow flags from PortAudio) and overruns (callback slower than the block). Plain numbers only, read by the GUI without a lock.
- The callback no longer writes a log line for stream status (it only counts); the GUI logs at most one `[AUDIO] N dropout(s) ...` line per 150 ms tick.
- `engine.cpu_load()` (our measure: callback time / block time) and `engine.pa_cpu_load()` (PortAudio's own figure).
- Status line under the meters: `WASAPI EXCL 48000/64 | RTT 15.2 ms (reported) | CPU 12% | xruns 0 | peak 0.42`. It turns red above 70 % CPU or when the output peak is 0.85+. RTT stays labelled "reported" until Phase 5 measures it.
- New LOAD graph (beside the meters): one bar per block, full height = 150 % of block time, red line = 100 %, bars above 70 % are red.
- Tests: `tests/test_phase4a.py` (13 tests). Total 86.
- Still to do in Phase 4b: audio settings panel, `settings.json`, `audio` section in project files, record-offset field.

## v1.2-dev — Phase 3 (DSP vectorization)

- `Delay`: slice reads/writes on the circular buffer, no per-sample loop (chunked only if the delay is shorter than the block). Output identical to v1.1.
- `Reverb`: every comb and all-pass line is processed with slices (blocks longer than the shortest line, 81 samples, are split into chunks); the damping low-pass uses `scipy.signal.lfilter` with carried state. Output matches v1.1 to about -145 dBFS.
- `Reverb.set_room_size()` and `from_dict()` no longer rebuild or zero the buffers (fixes the click when moving the slider and a cut tail). They change a float and set a flag; the audio thread applies the new comb feedback at the start of its next block. `Reverb.reset()` is the only way to clear a tail.
- `Compressor`: same envelope maths, solved per block with `cumprod`/`cumsum` (attack/release choice estimated, then refined twice) and vectorized gain. Matches v1.1 exactly on the golden test.
- Safety clamps: delay feedback max 0.98, reverb damping/room size 0..1, compressor ratio at least 1. Extreme settings no longer give NaN/inf.
- Master bus keeps two chains (L and R); with vectorized effects the extra cost is small.
- `effects.benchmark_costs()` + new `tools/dsp_bench.py`; FX dialog shows a "CPU cost" line on every tab.
- Whole chain, all effects on, block 64: about 9.6% of block time (was about 87%). Measured in the build sandbox, re-check on your PC.
- Tests: `tests/test_phase3.py` (11 tests), `tests/reference_dsp.py` (the old v1.1 loops, tests only). Total 73 tests.

## v1.2-dev — Phase 2 (callback safety + recording compensation)

- Audio callback no longer takes `engine.lock`. It reads one immutable tuple of tracks (`_tracks_view`); add/remove/load swap that tuple. `engine.tracks` still works (returns a list copy; assigning a list swaps the snapshot).
- Recording buffer is pre-allocated (5 min) when RECORD starts; stopping a take trims it (no `np.concatenate`). `engine.housekeeping()` (called by the UI timer) enlarges it by doubling off the audio thread; the callback only grows it as a last resort, losing no audio.
- Callback scratch arrays (`mix_l`, `mix_r`, input copy) are allocated once per block size.
- New `engine.record_latency_samples`: new takes are anchored `latency` samples earlier on the timeline (head trimmed if that is before time 0). Log: `[LOOPER] Record offset compensated by 8.2 ms`. Phase 4 adds the field to type it in, Phase 5 fills it from calibration.
- Delay/reverb tails keep ringing when a clip's audio ends or goes silent (`track.tail_samples_left`).
- Tests: `tests/test_phase2.py` (11 tests: lock not needed, 10,000-block stress with UI calls from a second thread, recording buffer, compensation, tails).

## v1.2-dev — Phase 1 (exclusive-mode engine)

- New `stream_config.py`: `StreamConfig` and the fallback ladder (exclusive at chosen rate -> exclusive at other rate -> shared 48000 -> clear error).
- `AudioEngine.open_stream(in, out, cfg=None)` now opens WASAPI exclusive (`latency="low"`, mono in / stereo out) and logs every step, e.g. `[AUDIO] Trying exclusive 48000/64 ... OK`.
- Exclusive needs both devices on WASAPI; this is checked first and explained in the log.
- Engine sample rate only changes when no tracks exist; master FX are rebuilt at the new rate.
- `engine.mode_name` / `engine.active_config` added; status bar shows the mode. Default block size is now 64.
- App preselects the WASAPI default devices.
- Tests: `tests/test_stream_ladder.py` (13 tests, mocked sounddevice).

## v1.2-dev — Phase 0 (test safety net)

- Added `tests/` (38 tests): recording, playback, pan/gain/mute/solo, loop wrap, offline render vs live callback, project save/load, effects behaviour, golden DSP comparison.
- Added `tests/fake_stream.py` to drive the audio callback with no sound card, and `tests/_stubs.py` to run without PortAudio.
- Added `tools/golden.py` and `tests/golden/baseline_dsp.npz` (reference output of the v1.1 effects).
- No application code changed.

## v1.1 — Production / UX pass

### Bugs fixed (confirmed with automated regression tests, see below)

1. **Recording data-loss on arm/unarm.** Arming a different track (or
   un-arming one) while a track was mid-recording used to wipe the take
   with `track.recording = False` instead of committing it. Now every
   arm/unarm path routes through `Track.stop_recording()`, so the buffer is
   always saved first.
2. **Master bus effects were mostly decorative.** The compressor,
   distortion, delay and reverb on the Master FX rack were fully modeled,
   editable, and saved/loaded — but the realtime callback and the offline
   exporter only ever ran the EQ stage. Turning on master compression or
   reverb audibly did nothing. Both paths now run the full chain.
3. **Mounting the engine silently started playback.** `open_stream()` used
   to set `is_playing = True`, so the very first press of "PLAY" (which
   still read "PLAY") actually *stopped* the transport. Mounting now only
   starts the I/O stream; the transport stays stopped until you press PLAY.
4. **Solo was ignored on export.** The live engine correctly muted
   non-soloed tracks, but `render_mix()` (used by EXPORT MIX) always
   rendered every unmuted track regardless of solo, so a soloed preview
   never matched the exported file. Export now mirrors solo exactly.
5. **Timeline ruler stopped tracking scroll position.** `TimelineRuler` had
   no `scrollregion` configured, so calling `xview()` on it to keep it in
   sync with the waveform area was a silent no-op — scrolling right showed
   the wrong time markers and ruler-click-to-seek landed in the wrong spot.
6. **Per-track controls scrolled out of view.** Arm/mute/solo/FX/volume/pan
   used to live inside the same horizontally-scrolling strip as the
   waveform, so scrolling right on a long arrangement scrolled your mixing
   controls away too. Controls now live in a frozen header column that only
   scrolls vertically; the waveform area scrolls independently.
7. **FX sliders that appeared to do nothing.** Every effect except EQ starts
   disabled, and the only way to turn one on was a separate, easy-to-miss
   checkbox above the sliders — moving a knob and hearing nothing is the
   #1 "this feels broken" complaint for a rack like this. Touching any
   slider for an effect now auto-enables it (and ticks its checkbox).
8. **Stale checkboxes after arming.** Arming one track auto-unarms every
   other track in the engine, but the other tracks' ARM checkboxes stayed
   visually checked. Every track strip now re-syncs from the model whenever
   any track's state changes.
9. **Recording without pressing Play first recorded in isolation.** You
   could hit RECORD without PLAY; capture worked, but the playhead never
   advanced and existing tracks never played back, so overdubbing was
   impossible without a separate manual PLAY press first. `RECORD ARMED`
   now starts the transport automatically if it isn't already running.
10. **Duplicate FX windows.** Clicking `FX` on a track (or `MASTER FX`)
    twice used to spawn two separate windows editing the same effect state.
    Opening FX on a track/bus that's already open now just focuses the
    existing window.
11. **Race conditions on save / export.** `save_project()` and the export
    worker thread used to read `engine.tracks` directly while the realtime
    audio thread could be mutating it (adding a track, committing a
    recording). Both now take a locked snapshot first.

### New in this pass (production-readiness / usability)

- **REWIND** button + `Home` shortcut.
- **NEW PROJECT** button to start fresh without restarting the app.
- **Getting-started banner** spelling out the exact first-run click order
  (device → mount → add track → arm → record), dismissible.
- **Live numeric readouts** for each track's Volume/Pan sliders (previously
  no way to see the exact value).
- **Empty-state messaging**: "No tracks yet" placeholder in the timeline,
  and "Empty — ARM this track, then hit RECORD ARMED" on blank track
  waveforms, so a new user isn't looking at a blank canvas with no hint.
  The PLAY button also self-corrects if the transport starts/stops from
  something other than the button itself (e.g. auto-play on record).
- **Track count indicator** next to the level meters.
- **Keyboard shortcuts**: `Space` (Play/Stop), `R` (Record), `Home`
  (Rewind) — automatically disabled while typing in a track name field.
- Minor lint cleanup (unused `lfilter_zi` import).

### How this was verified

Per the request, the app was **not** run interactively in this environment
(no audio hardware / display here). Instead:

- Every module was syntax-checked (`py_compile`) and linted (`pyflakes`,
  clean).
- All engine, track, effects, and project I/O logic was exercised with a
  real `sounddevice`/`numpy`/`scipy`/`soundfile` install and a dedicated
  regression script covering each bug above (arm-mid-recording, master FX
  chain, solo-on-export, rewind, save/load round-trip with effect state,
  new-project/snapshotting) — all passing.
- The GUI modules (`app.py`, `waveform_widget.py`, `fx_dialog.py`) were
  statically checked for structural consistency (every referenced method
  has a matching definition) since a live Tk session isn't meaningful
  without a real display or audio device on your end.

You should still do a quick smoke test on your machine (mount a device,
add a track, record a few seconds, export) before relying on it live.
