# Spatial Audio v3 — Phase 4 Handoff

Date: 1 Dec 2026
Archive: `PROJECT_v050_spatial_phase4.zip`
Previous: `PROJECT_v049_spatial_phase3.zip`

## What Was Built in Phase 4

1. **`CODE/spatial_binaural.py`** (Min-phase + pure-ITD HRTF, SOFA loader, partitioned FFT, & true 2x2 XTC)
   - **Min-Phase + Pure-ITD HRIR Decomposition:** `to_minimum_phase` (real-cepstrum causal lifter preserving `|H(w)|` within `< 0.05 dB`), `estimate_itd_samples` (sub-sample parabolic cross-correlation), `decompose_hrir_pair`, and `apply_fractional_itd_to_hrir` (exact frequency-domain fractional delay `exp(-j w d)`).
   - **SOFA HRTF Loader & Spherical Interpolation:** `HRTFDataset`, `load_sofa` (AES69 HDF5/NetCDF4 via optional `h5py`, plus `.npz` fallback and automatic `scipy.signal.resample_poly` rate conversion + license metadata reading), `save_sofa_hdf5`, and `build_model_hrtf_dataset` (98-direction Brown-Duda + Woodworth model). Interpolates any direction via positive barycentric weights across the 3 nearest measured directions on S^2 without timing smear.
   - **Uniform Partitioned FFT Convolution:** `PartitionedConvolver` (overlap-save with FDL matching `np.convolve` to `< 1e-5`) and `BatchedBinauralConvolver` (sums K tracks in the frequency domain so 100 tracks need only 2 inverse FFTs per block).
   - **True 2-Speaker Regularised Crosstalk Cancellation (XTC):** `extract_stereo_speaker_positions` (automatically pulls real L/R geometry from the Layout tab when set, else registry `speaker_span_deg`), `design_xtc_filters` (`C_ij(w)` with Brown-Duda head shadow, Tikhonov inverse `H(w) = C^H (C C^H + beta(w) I)^-1` with raised `beta(w)` below 200 Hz and above 8 kHz, causal 256-tap Hann-windowed FIR), `XTCFilterBank.measure_separation_db`, and real-time stereo `CrosstalkCanceller`.

2. **Parameter Registry (`CODE/spatial_params.py`) & Scene (`CODE/spatial_scene.py`)**
   - Added `xtc_enabled` (`bool`, default `True`), `xtc_head_shadow` (`0..0.95`, default `0.75`), `xtc_fir_taps` (`128, 256, 512`, default `256`), and `SpatialSceneV2.sofa_path`.

3. **Engine, Export & UI Integration (`CODE/audio_engine.py`, `CODE/spatial_export.py`, `CODE/tab_layout.py`)**
   - Wired SOFA `BatchedBinauralConvolver` and stereo `CrosstalkCanceller` into live playback and offline stereo export (when `panner != "legacy"`), keeping migrated v1 `legacy` projects bit-exact (`0.000e+00`).
   - Added **LOAD SOFA HRTF...** button, Phase 4 Parameter Registry fields, and live **XTC 300–6 kHz Separation** readout to `tab_layout.py`.
   - Also optimized `BatchedPropagationBank` (`spatial_propagation.py`) with pre-allocated in-place scratch buffers + 1D flat `np.take(..., out=...)` indexing, speeding up 100-track Lagrange-3 Doppler from ~3 ms to ~1.0 ms (**~18%** of the 5.33 ms budget).

## Verification Results

- `py_compile`: 95/95 Python files compiled cleanly.
- `python tools/golden_spatial.py --check`: `0.000e+00` max error across all 4 legacy cases (`headphones`, `laptop`, `surround_51`, `bed_714`).
- `tests.test_spatial_phase4` + `phase3` + `phase2` + `phase1` + `phase0` + `3d`: **66/66 OK**.
- Core + Spatial suites (22 test modules): **336 tests run, 0 failures, 0 errors**.
- **XTC Channel Separation (300 Hz – 6 kHz):**
  - Default 30° span, beta=0.01, 256 taps: min=22.9 dB (@ 305 Hz), median=51.0 dB, broadband=34.6 dB (target >= 15 dB)
- **Real-Time Performance (48 kHz / block 256 = 5.33 ms budget, target < 50%):**
  - 100 tracks x 256 frames Partitioned-FFT Binaural (256-tap HRIR): 0.536 ms (10.0% of 5.33 ms budget)
  - Stereo bus 2x2 XTC FIR (256 taps x 4 convolvers @ 256 frames): 0.202 ms (3.8% of 5.33 ms budget)

## Next Step (Phase 5)

Start prompt:
> `Start Spatial Phase 5: add facing vector and directivity, decorrelated width, near-field shelf, simple occlusion, and the extra motion generators, all driven by the parameter registry.`
