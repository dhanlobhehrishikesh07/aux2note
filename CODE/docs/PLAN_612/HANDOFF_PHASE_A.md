# HANDOFF Phase A Final Closure (2026-12-24, PROJECT_v086_612_phaseA_final.zip)

## Status: PHASE A CLOSED & VERIFIED — READY FOR PHASE B

### All Audit Fixes (F1–F7) & Research Upgrades Completed
- **F1 (Per-Speaker Calibration Parity):** Upmixer612 & Live PC feeds inject *before* `LiveSpeakerRenderer` (`delay_ms`, `gain_db`, `polarity`, `enabled` mute), matching live playback and offline `render_hex612_bed`.
- **F2 (Exact 512-Sample PDC & Outline Loopback):** Zero-allocation `_FixedPDCDelay` aligns 3D objects with the 512-sample (10.67 ms) STFT upmixer in both live & offline renders, and outline recording captures upmixed & Live PC beds.
- **F3 (LR4 Sub-to-Dome Group-Delay & Phase Align):** `dh_sub_align_mode="auto"` compensates the exact `~5.69 ms` / `-180°` LR4 crossover lag at 80 Hz across ears, heights, and the Altec floor sub.
- **F4 (Universal Stereo Tracks):** Imported stereo songs stay stereo across 6.1.2, 6.0 hex, Headphones, Stereo, and Lookahead paths.
- **F5 (3rd-Clock PPM Sign):** `LivePCInputBridge.stats()` reports accurate capture-clock ppm sign.
- **F6 (`Calibrate D`, `sub_peak`, Debug CSV):** `output_latency_ms()` excludes input latency; `sub_peak` resets cleanly to `0.0` when Sub is off/muted; Debug tab adds `EXPORT LIVE-PC CSV` button and `PC:` sync readout on the `6.1.2 SYNC` card.
- **F7 & Research DSP (`upmix_612.py`):** Native float32 `scipy.fft`, batched 6-channel Schroeder all-pass banks, Olli Niemitalo 4+4 pole IIR Hilbert 90° orthogonal decorrelation (`corr(TL-TR)=+0.05`, `corr(RL-RR)=+0.14`, pure-sine THD+N `-49 to -61 dB`), 6-tap band-limited (`280 Hz .. 4.5 kHz`) directional Cinema/Hall early-reflection canopy (`upmix_room_er`), loudness-matched presets (`+0.01..+0.14 dB`), and standalone `hex_612_bridge.py` STFT parity.

### Verified Sandbox Results (v086)
- **Syntax check:** `165 / 165` Python files compiled cleanly (`0` errors).
- **Phase A Closure + Core + Drift Sync + 6.1.2 (7 suites):** `49 / 49` OK (`test_phase_a_closure`, `test_upmix_612`, `test_live_pc_input`, `test_drift_sync`, `test_probe_612`, `test_hex_612`, `test_hex_612_full`).
- **Live Tkinter (`xvfb-run`) GUI Suites (5 suites):** `35 / 35` OK (`test_phase_a_gui`, `test_hex_612_gui`, `test_hex_ui`, `test_phase9_debug_tab`, `test_phase9_mixer_tab`).

### Windows PC Sign-Off Checklist (5 Minutes)
1. Extract `PROJECT_v086_612_phaseA_final.zip` and run `aux2note/CODE/run_looper.bat`.
2. Mount **Realtek 6ch** + attach **AB17X USB** (`6.1.2 8ch [LOCKED]`), then click **`Calibrate D`** once in the **Audio** tab.
3. Play a stereo song in **`Music Dome` / `Cinema / Theater` / `Wide Concert Hall`**, sweep **`Hall ER`** and **`Sub Group-Delay & Phase Align`** (`auto` vs `off` in Layout) to verify crisp bass punch and clean, non-fatiguing overhead Altecs.
4. Optionally run `run_probe_612.bat` to fill `MEASUREMENTS_612.md` with your measured hardware numbers.

### Next Phase (Phase B)
Start prompt: `Attach PROJECT_v086_612_phaseA_final.zip — Read aux2note/CODE/docs/PLAN_612/PLAN_612_IMMERSIVE_LAYERS.md and begin Phase B (Layer 2 Hybrid Causal ONNX Vocal/Music separator feeding upmix_612.py).`
