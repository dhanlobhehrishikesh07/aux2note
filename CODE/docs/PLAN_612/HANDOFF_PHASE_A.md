# HANDOFF Phase A Complete — Rich 6.1.2 Surround Edition (2026-12-23, PROJECT_v084_612_phaseA_rich.zip)

## Done (Sub-Phases A1–A5 + v084 Rich Surround Audit Fixes)
- **Root Cause Fix #1 — True Stereo Track Preservation (`track.py`, `project_io.py`, `audio_engine.py`, `spatial_export.py`, `app.py`):**
  - Imported MP3/WAV/FLAC songs now retain full 2-channel stereo (`Track.stereo_buffer`) alongside mono `Track.buffer` (preserving waveforms, 3D point objects, and backwards compatibility). Imported songs now automatically trigger full **`STEREO-PAE`** 6.1.2 surround separation instead of collapsing to mono.
- **Root Cause Fix #2 — Avendano/Jot PAE + Kendall Phase Diffusion + Lauridsen/Hilbert Mono-to-3D (`upmix_612.py` v2):**
  - `d_mask = max(gamma^1.25, |psi|)` keeps hard-panned instruments crisp on their matching side (`FL/SL` or `FR/SR`) with zero cross-leak, while routing balanced uncorrelated stereo ambience into `SL/SR`, `RL/RR`, and >240 Hz `TL/TR` heights.
  - Added Kendall bounded-group-delay spectral phase diffusion, 90-deg Hilbert quadrature + Lauridsen ERB complementary bands for Mono-to-3D, Haas-compensated dome balance (`Cinema`: ~60% Front, ~21% Sides at `-4.4 dB`, ~11% Rears at `-7.0 dB`, ~8% Heights at `-8.4 dB`; `Wide Concert`: ~56% Front, ~20% Sides, ~12% Rears, ~12% Heights), and strict per-bin constant-power energy conservation.
- **Root Cause Fix #3 — Log-dB `-60..0 dB` `8ch+Sub` Meters & Auto-Refreshing Live PC Tags (`tab_mixer.py`, `tab_audio.py`):**
  - Upgraded `Hex612LevelsStrip` `8ch+Sub` meters to `-60..0 dB` log scale with smooth peak decay (`0.82`) and live `Sur% / Ht%` energy share readout in `Upmix612Strip`.
  - Auto-refreshed Live PC `[FEEDBACK RISK]` labels immediately after mount and USB attach.

## Quick Verification on Your Windows PC
1. Extract `PROJECT_v084_612_phaseA_rich.zip` and run `aux2note/CODE/run_looper.bat`.
2. Mount **Realtek 6ch** + attach **AB17X USB** (`6.1.2 8ch [LOCKED]`).
3. Re-import your stereo song (e.g., *Yad Lagla*) — Debug log will confirm **`stereo 2ch -> STEREO-PAE 6.1.2 ready`**.
4. In the **Mixer** tab, press **PLAY** and flip between **`Off (Direct)`**, **`Music Dome`**, **`Cinema / Theater`**, and **`Wide Concert Hall`**. Confirm the readout switches to **`STEREO-PAE | coh=<1.00 | Sur=..% Ht=..%`** and all 9 log-dB meters (`FL..TR` + `SUB`) visibly dance in sync with your 6 Chandans + 2 overhead Altecs + floor sub.

## Next Phase (Phase B)
Start prompt: `Read aux2note/CODE/docs/PLAN_612/PLAN_612_IMMERSIVE_LAYERS.md and begin Phase B (Layer 2 Hybrid Causal ONNX Vocal/Music separator feeding upmix_612.py).`
