# Aux2Note Spatial Audio v3: Developer Guide and Phase Plan

Resonance Lab · Aux2Note · Live Looper Pro · Upgrade of `spatial_audio.py` / `spatial_export.py` · Written 1 Dec 2026

## 0. How to use this guide

1. Work **one phase at a time**. Each phase ends with a zip (`PROJECT_v###`), tests passing, and a short `HANDOFF_spatial_phaseN.md`.
2. To start a phase, attach the latest project zip and paste that phase's **one-line start prompt** (found at the end of each phase and collected in section 14).
3. Rules that apply to every phase:
   - **Everything is a setting.** Every number that affects sound lives in the Parameter Registry (section 2) with a name, unit, min, max, default, and a one-line maths description. No magic numbers inside DSP code.
   - **Everything is explainable.** Each function has a docstring with its formula, units, and coordinate frame.
   - **Everything is testable.** Each formula has a unit test against an analytic answer (for example a source at +90 degrees must give a positive ITD of about 0.66 ms at 48 kHz).
   - **Real-time safe.** No allocation or locks in the audio callback. Block size 256 at 48 kHz is 5.33 ms; the whole spatial render must use under 50 percent of that with 100 tracks.
   - **Old projects still load.** Project files carry `spatial_version`; version 1 files are mapped to defaults.

## 1. Open questions, answered

| Question | Decision |
| --- | --- |
| Headphones or speakers first? | Support both. The output mode is a setting: `headphones`, `stereo_speakers`, `multi_speakers`. Default: `headphones`. |
| Is the room purely virtual, or does it also correct the real room? | Both, separately. **Room B (virtual)** is always available. **Room A (real) compensation** is optional and off by default, with small limits (plus or minus 6 dB), because Room A is only approximately known. |
| Can speakers remove the real room's echoes? | No, they can only add sound. Room A can be estimated and partly compensated (EQ, delay, level), not cancelled. The guide shows warnings when Room B is drier than Room A. |
| Which panning law for speakers? | VBAP (exact in direction, works with any layout) as default. Ambisonics decoding is a second option. The existing `((dot+1)/2)^p` law stays as `legacy` for old projects. |
| Which shapes for rooms? | Cuboid (exact image-source method) and sphere (ray tracing). Polygon extrusions and meshes come later. |
| How exact can the sphere be? | Only by ray tracing, with the caveat that a sphere focuses sound (echo at about 2R/c). It is labelled a special-effect room. |
| How is height known? | Entered by the user, or estimated: default `H = 2.6 m` for homes, or from the measured ceiling echo (Phase 7). |
| Real HRTF? | Optional SOFA file loader (check each dataset's licence). Until one is loaded, the current model (Woodworth ITD plus filters) is the fallback. |
| Doppler by default? | Off by default (music rarely wants pitch bends), with a strength slider from 0 to 1 when enabled. |
| How do we know it works? | Numeric diagnostics: Gerzon vectors `r_V` and `r_E`, ITD/ILD plots, RT60 readout, and golden tests. Plus an optional blind A/B listening test. |

## 2. Concepts and maths (shared reference)

### 2.1 Coordinates and units

- World frame (unchanged from the current code): listener at origin facing **+Y**, **+X right**, **+Z up**, metres, seconds.
- Spherical: azimuth 0 = front, +90 = right; elevation +90 = up. Conversions: `x = d cos(el) sin(az)`, `y = d cos(el) cos(az)`, `z = d sin(el)`.
- Cylindrical `(rho, phi, z)` is used only for ring layouts and the editor.
- Transform from world to listener frame: a 4x4 homogeneous matrix `M = [R t; 0 1]`, `p_listener = M^-1 p_world`. Rotations are stored as **unit quaternions** (no gimbal lock) and converted to 3x3 for batch maths. Interpolate with SLERP.
- Speed of sound: `c = 331.3 + 0.606 T` (T in Celsius). Default `T = 20`, so `c = 343.4 m/s`.

### 2.2 Superposition and the matrix form

Sound is linear, so the pressure at an ear is the sum of every speaker's contribution:

`p_ear(w) = sum_i C_i(w) g_i(w)`, in matrix form `p = C g`.

- Rendering (forward): `y = G x`, where `x` holds M source signals, `G` is N x M (speaker gains or filters), `y` holds N speaker feeds. Column j of `G` depends only on source j's position. All tracks are one matrix multiply (already how `DelayBankSpatialMixer` works).
- Ear-target (inverse): to make the ears receive `b`, solve `g = H b` with the regularised pseudo-inverse `H = C^H (C C^H + beta I)^-1`. Beta limits gain where `C` is nearly singular.
- Analysis (backtracking): given gains `g_i` and speaker unit vectors `u_i`, the **velocity vector** `r_V = sum g_i u_i / sum g_i` (low frequencies) and the **energy vector** `r_E = sum g_i^2 u_i / sum g_i^2` (high frequencies) predict the perceived direction. Perfect rendering gives both pointing at the source with length near 1. This is how we check the maths without listening.

### 2.3 Perception facts the design relies on

- Below about 1.5 kHz the brain uses **ITD** (interaural time difference); above it, **ILD** (level difference) and pinna spectral cues. Front/back and height rely on spectral cues and small head movements.
- Woodworth ITD: `ITD = (a/c)(sin(theta) + theta)`, head radius `a = 0.0875 m`, maximum about 0.66 ms.
- Precedence effect: a copy arriving 1 to 30 ms later fuses with the first and does not shift the image.
- Direction accuracy is roughly 1 to 5 degrees in front and worse at the sides, so accuracy targets below are set inside that envelope.

### 2.4 Parameter Registry (the settings system)

One file, `spatial_params.py`, holds every setting as `{key, label, unit, min, max, default, description, math_note}`. The settings UI, project save/load, presets, and tests are all generated from it. Key groups and defaults:

| Group | Key | Default | Range | Meaning |
| --- | --- | --- | --- | --- |
| Global | `output_mode` | headphones | headphones, stereo\_speakers, multi\_speakers | which renderer runs |
| Global | `temperature_c` | 20 | -10 to 45 | sets `c` |
| Global | `humidity_pct` | 50 | 10 to 100 | air absorption |
| Global | `stage_radius_m` | 5 | 1 to 20 | ADM export scaling |
| Panning | `panner` | vbap | vbap, ambisonic, legacy | speaker panning law |
| Panning | `vbap_norm` | power | power, amplitude | \` |
| Panning | `vbap_spread_deg` | 0 | 0 to 90 | MDAP source width |
| Distance | `distance_law_exp` | 1.0 | 0.5 to 2 | gain `~ 1/r^exp` |
| Distance | `ref_distance_m` | 1.0 | 0.25 to 5 | gain is 1 at this distance |
| Distance | `min_distance_m` | 0.25 | 0.1 to 1 | clamp to avoid infinity |
| Doppler | `doppler_enabled` | false | bool |  |
| Doppler | `doppler_strength` | 1.0 | 0 to 1 | scales `r-dot/c` |
| Doppler | `max_delay_ms` | 300 | 50 to 1000 | delay buffer size |
| Interp | `frac_delay_order` | 3 | 1, 3, 7 | linear, Lagrange 3, Lagrange 7 |
| Binaural | `hrtf_source` | model | model, sofa |  |
| Binaural | `itd_scale` | 1.0 | 0 to 1.5 | head size scale |
| XTC | `xtc_beta` | 0.01 | 0.0001 to 0.3 | regularisation |
| XTC | `speaker_span_deg` | 30 | 10 to 90 | speaker angle seen from the listener |
| Source | `directivity_a` | 1.0 | 0 to 1 | `1` = omni |
| Source | `width_deg` | 0 | 0 to 120 | decorrelated width |
| Room | `room_b_enabled` | true | bool |  |
| Room | `er_order` | 1 | 0 to 3 | image-source order |
| Room | `late_enabled` | true | bool | FDN tail |
| Room | `wet` | 0.24 | 0 to 1 | reverb level |
| Compensation | `roomA_comp_enabled` | false | bool |  |
| Compensation | `comp_max_cut_db` | 6 | 0 to 12 |  |
| Compensation | `comp_max_boost_db` | 3 | 0 to 6 |  |
| Bass | `xover_hz` | 80 | 40 to 200 | LR4 crossover |
| Bass | `lfe_gain_db` | -15 | -30 to 0 | LFE send (replaces fixed 0.18) |
| Output | `limiter_ceiling_dbtp` | -1 | -6 to 0 | true-peak ceiling |
| Output | `limiter_lookahead_ms` | 5 | 1 to 20 |  |
| Head | `head_tracking` | off | off, manual, osc, camera |  |
| Head | `head_smooth_hz` | 4 | 0.5 to 20 | one-pole smoothing of orientation |

## Phase 0: Foundations, registry, tests, migration

**Goal:** a clean maths base so every later phase is exact and testable.

**Build**

- `spatial_math.py`: vector helpers, spherical/cartesian/cylindrical conversions, quaternions, 4x4 transforms, SLERP, reflection `d' = d - 2(d.n)n`.
- `spatial_params.py`: the Parameter Registry (section 2.4) with validation and defaults; settings UI later reads it.
- `spatial_scene.py`: new scene model holding listener, speakers, Room A, Room B, parameters; `spatial_version = 2`; loader that maps version 1 projects (`SpatialScene` plus per-track `SpatialConfig`) to defaults without changing their sound (`panner = legacy`).
- Keep `SpatialConfig.evaluate` motion modes as they are; wrap them so a source path returns position, velocity (`dp/dt` by central difference or analytic), and facing vector.
- Golden audio test: render a fixed scene with `legacy` settings and compare with the current output (tolerance 1e-5) so nothing regresses.

**Acceptance:** round-trip conversions error under 1e-9; quaternion rotation matches matrix rotation; v1 projects load; golden test passes.

**Start prompt:** `Start Spatial Phase 0 from the Aux2Note Spatial Audio v3 guide: create spatial_math.py, spatial_params.py, spatial_scene.py with v1 migration and tests, one file at a time.`

## Phase 1: Speaker layout, listener, and the 3D editor

**Goal:** the user places speakers and listener in 3D; the system stores real geometry.

**Data model**

```
speaker = {id, x, y, z, aim_vector, delay_ms, gain_db, eq[], polarity, enabled}
listener = {x, y, z, orientation_quaternion}
```

- Presets as starting points: stereo (30 degrees span), 5.1, 7.1.4, quad, cube, custom.
- Editor: drag in 3D, type exact values, snap options, mirror-symmetry toggle, listener drag, units in metres.
- Layout checks (shown as warnings): speakers closer than 0.3 m, speakers on top of each other, a hole larger than 90 degrees in the sphere of directions (VBAP will pan poorly there), listener outside the speaker hull.
- Derived values shown live: each speaker's distance, azimuth, elevation, and the default delay and gain for time alignment: `delay_i = (r_max - r_i)/c`, `gain_i = r_i / r_ref` (compensating the 1/r law).

**Acceptance:** save/load layout; time alignment makes all speaker arrivals coincide at the listener within one sample (test with a click and the model).

**Start prompt:** `Start Spatial Phase 1: build the speaker and listener data model and the 3D layout editor tab with presets, validity warnings, and live delay/gain readouts, using the parameter registry.`

## Phase 2: Renderer core (VBAP, Ambisonics, diagnostics)

**Goal:** exact directional panning for any layout.

**VBAP maths.** Triangulate the speaker directions (convex hull on the unit sphere). For triplet with unit vectors `l1, l2, l3` forming matrix `L = [l1 l2 l3]` and source direction `p`:

`g~ = p^T L^-1`. If all components are nonnegative, `p` lies inside that triplet. Normalise `g = g~ / ||g~||_2` (power) or `/ ||g~||_1` (amplitude). Precompute `L^-1` per triplet. If the layout has no speakers below, add an *imaginary* speaker at the nadir and redistribute its gain to its neighbours. For two speakers use the pairwise form `g = p^T L^-1` with a 2x2 matrix.

**Width.** MDAP: pan to several directions around `p` within `vbap_spread_deg` and sum, so width does not change loudness (normalise afterwards).

**Ambisonic option.** Encode `b = Y(az, el) s` with real spherical harmonics (order 1 to 3, AmbiX/SN3D); decode `g = D b`, `D = pinv(Y_spk)` with max-rE weighting. Scene rotation becomes one matrix `b' = R b`.

**Distance gain.** `g_dist = (r_ref / max(r, r_min))^exp`.

**Smoothing.** Interpolate the gain vector linearly across the block (as now) so there is no zipper noise.

**Diagnostics panel:** per source show `r_V`, `r_E`, their lengths, and angular error to the intended direction; per layout show a coverage map of `r_E` error over the sphere.

**Acceptance targets (defaults):** angular error of `r_E` under 5 degrees for sources inside the speaker hull; `||g||_2 = 1` within 1e-6; the gain of every speaker continuous when the source crosses triplet edges.

**Start prompt:** `Start Spatial Phase 2: implement VBAP with imaginary speakers and MDAP width, the Ambisonic decoder option, and the r_V/r_E diagnostics panel, with tests for continuity and norm.`

## Phase 3: Distance, propagation delay, Doppler, interpolation

**Goal:** physically consistent timing and pitch for moving sources.

**Maths**

- Distance `r(t) = ||p(t) - L||`; propagation delay `tau(t) = r(t)/c`.
- Output `y(t) = x(t - tau(t))`. Instantaneous frequency ratio `f'/f = 1 - dtau/dt = 1 - r-dot/c`. So **Doppler is the delay-line derivative**: one mechanism gives both delay and pitch; never add them separately.
- Retarded time: a moving source's emission time `t_e` satisfies `t - t_e = ||p(t_e) - L||/c`; solve with 2 fixed-point iterations (converges for speeds below c). Default uses the first-order delay form.
- `doppler_strength` scales `dtau/dt`: `tau_eff = tau0 + s (tau - tau0)`, so strength 0 gives a fixed delay (no pitch change).
- Fractional delay: Lagrange interpolation of order 3 (default) or 7; windowed-sinc 16 taps for offline export. Linear interpolation (current) is kept as order 1.
- Buffer length `ceil(max_delay_ms fs / 1000) + order`; delay ramps are limited so `|dtau/dt| < 0.5` (pitch shift under one octave) to avoid aliasing; clamp and warn.
- Air absorption: low-pass cutoff `f_c = 18000 / (1 + k r)`, `k` from humidity and temperature (default 0.28 per metre as in current code), replaced later by the ISO 9613-1 formula as an option.

**Acceptance:** a source receding at 10 m/s lowers a 1 kHz tone by `1000 (10/343.4) = 29.1 Hz` within 1 percent; tau continuous; strength 0 gives no pitch change.

**Start prompt:** `Start Spatial Phase 3: add the fractional delay line with Lagrange interpolation, propagation delay and optional Doppler with strength, and the distance law from settings, with the 10 m/s tone test.`

## Phase 4: Binaural, HRTF, and true crosstalk cancellation

**Goal:** accurate headphone rendering and real two-speaker 3D.

**Headphones**

- Keep the model path (Woodworth ITD, head shadow, pinna filters) as default.
- Optional **SOFA HRTF** loader: for a direction, pick the three nearest measured directions and interpolate with barycentric weights on the sphere. Split each HRIR into a **minimum-phase filter** and a **pure ITD delay**, so interpolation does not smear timing.
- Partitioned FFT convolution (uniform partitions, block size from the engine) so a 256-tap HRIR costs little; one HRIR pair per source, computed in the batched mixer where possible.

**Two speakers (laptop) with crosstalk cancellation**

- Build the 2x2 path matrix per frequency bin from geometry: `C_ij(w) = e^(-j w r_ij / c) / r_ij`, optionally times a head-shadow term; `r_ij` from the real speaker and ear positions (ears at `+/- a` from the head centre).
- Inverse filter `H(w) = C^H (C C^H + beta(w) I)^-1`. Raise `beta(w)` below 200 Hz and above 8 kHz so the filters do not overboost.
- Convert to a 256-tap causal FIR by IFFT, window, and shift. Chain: binaural signal `b` then `H` then speakers.
- Default `speaker_span_deg = 30`, `xtc_beta = 0.01`; both editable, and automatically taken from the real layout when set.

**Acceptance:** with the model, channel separation at the left ear for a right-only target is at least 15 dB between 300 Hz and 6 kHz; stable (no pole outside unit circle); ITD tests within 1 sample of Woodworth.

**Start prompt:** `Start Spatial Phase 4: implement the min-phase plus ITD HRTF path with an optional SOFA loader, and the frequency-domain regularised crosstalk-cancellation FIR for two speakers, with separation tests.`

## Phase 5: Source physics (directivity, width, near field, occlusion)

**Goal:** each source behaves like a physical object.

- **Orientation.** Each track gets a facing vector `f` (default points to the listener). Directivity gain `g_dir = a + (1 - a) cos(theta_f)` where `theta_f` is the angle between `f` and the direction to the listener; default `a = 1` (omni). Add a gentle high-frequency roll-off as `theta_f` approaches 180 degrees.
- **Width.** Split into `n` decorrelated copies (all-pass or short delay differences under 1 ms) spread over `width_deg` through the renderer. Energy normalised: each copy gets `1/sqrt(n)`.
- **Near field.** For `r < 1 m` boost low frequencies and widen ILD (shelf `+ (1 - r) * 3 dB` default, editable).
- **Occlusion.** Line-of-sight test through room walls and optional boxes: if blocked, apply a low-pass (default 1.5 kHz) and `-6 dB`. Optional diffraction: smooth the transition with the Fresnel number.
- **Velocity tools.** Optional velocity-based brightness or wet modulation (setting, default off).
- **Motion upgrades.** Bezier and spline paths, damped pendulum, bounce with energy loss, follow/attract, flocking presets. All use the same `position, velocity, facing` interface.

**Acceptance:** directivity gain exact at 0, 90, 180 degrees; width keeps summed power constant within 0.1 dB; occlusion changes only when the line crosses a wall.

**Start prompt:** `Start Spatial Phase 5: add facing vector and directivity, decorrelated width, near-field shelf, simple occlusion, and the extra motion generators, all driven by the parameter registry.`

## Phase 6: Room model (Room A real, Room B virtual)

**Goal:** the virtual space you want to feel, plus knowledge of the room you are in.

**Data model**

```
room = {shape: cuboid | sphere, L, W, H | R, surfaces[], temperature, humidity}
surface = {material, alpha[band], scattering, enabled(openings)}
```

Material table with per-band absorption (125, 250, 500, 1k, 2k, 4k Hz); starting values from published acoustics tables, all user-editable: concrete, glass, plaster, wood floor, carpet, curtain, foam, open window. Pressure reflection factor per band: `R = sqrt(1 - alpha)`.

**Reverberation time**

- Sabine: `RT60 = 0.161 V / (S a_mean)`; Eyring: `RT60 = 0.161 V / (-S ln(1 - a_mean))` (default when `a_mean > 0.2`). `a_mean` is area-weighted and computed per band.
- Sphere: `V = 4/3 pi R^3`, `S = 4 pi R^2`, so `V/S = R/3`.
- Critical distance `d_c = 0.057 sqrt(Q V / RT60)` (Q = 1 omni). Schroeder frequency `f_S = 2000 sqrt(RT60 / V)`; below `f_S` room modes dominate.
- Room modes (cuboid): `f = (c/2) sqrt((nx/L)^2 + (ny/W)^2 + (nz/H)^2)`; shown as a chart.

**Early reflections, cuboid (image-source method).** Per axis with integers `q` and parity `p in {0, 1}`: image coordinate `x' = (1 - 2p) x_s + 2 q L`; wall hits `|q - p|` on the wall at 0 and `|q|` on the wall at L. Distance `r'`, delay `r'/c`, gain `(1/r') prod R_wall`, arrival direction from the image position, panned by the Phase 2 renderer. Default order 1 (6 images); orders 2 and 3 optional; auto level of detail reduces order when many tracks are active.

**Late tail.** Feedback delay network: N = 8 mutually prime delay lengths, feedback matrix an orthogonal Householder `A = I - 2 u u^T / N`; per-delay gain `g_i = 10^(-3 m_i / (fs RT60))` where `m_i` is the delay in samples, so the tail decays 60 dB in `RT60`. Per-band RT60 through a small shelving filter in each loop. Crossfade from early reflections to tail around 60 to 80 ms.

**Sphere.** Ray tracing: rays start at the source, reflect with `d' = d - 2 (d.n) n`, absorb with `R`, and are collected when passing within a detection radius of the listener. Show a warning that a centred listener hears a focus echo at about `2R/c`.

**Room A vs Room B logic**

- Output a comparison: RT60\_A, RT60\_B, `d_c`, listener distance to nearest speaker.
- Warnings: Room B much drier than Room A (cannot be removed), listener beyond `d_c`, Room B first reflections colliding with Room A's early reflections (within 3 ms).
- Headphones ignore Room A entirely.

**Acceptance:** RT60 within 10 percent of the formula for test rooms; first reflection delay equals `(r' - r)/c` for a one-wall test; FDN decay measured by Schroeder integration within 10 percent of the target.

**Start prompt:** `Start Spatial Phase 6: implement the cuboid and sphere room models, materials table, RT60 and mode readouts, image-source early reflections, FDN tail, and the Room A versus Room B comparison and warnings.`

## Phase 7: Calibration and Room A compensation

**Goal:** make the real speakers behave like the model.

- **Time and level alignment** (from Phase 1) recomputed live whenever the listener moves.
- **Test signals:** exponential sine sweep `x(t) = sin(K (e^(t/L) - 1))`, `K = w1 T / ln(w2/w1)`, `L = T / ln(w2/w1)`; pink noise per speaker; click for delay.
- **Measurement:** play sweep, record with a microphone; impulse response `h = IFFT(Y(w) conj(X(w)) / (|X(w)|^2 + eps))`. Report arrival time, level, and magnitude response (1/6-octave smoothing).
- **Estimating room height:** time the ceiling echo; path `sqrt(d^2 + (2H - h_s - h_m)^2)` solves for `H`.
- **Correction EQ:** `K_i(w) = target / |H_i(w)|`, minimum-phase FIR, limited to `-comp_max_cut_db` and `+comp_max_boost_db` (cut more than boost, because boosting a null wastes power and rarely helps). Apply only if `roomA_comp_enabled`.
- **Bass management:** Linkwitz-Riley 4th-order crossover at `xover_hz`; speakers marked small send bass to the subwoofer/LFE; LFE gain from the registry.
- **Approximate mode:** if only room size is typed (no measurement), only time/level alignment and a mode warning are applied, no EQ.

**Acceptance:** simulated measurement recovers delay within one sample and magnitude within 0.5 dB; correction never exceeds limits; bass management sums flat at the crossover (LR4 property).

**Start prompt:** `Start Spatial Phase 7: implement the sweep measurement and deconvolution, per-speaker delay/gain/EQ calibration with limits, bass management, and the approximate-room mode with warnings.`

## Phase 8: Head tracking, sweet-spot, and higher-order options

**Goal:** a stable image when the listener moves or turns.

- **Head tracking:** source in head frame `p_h = q_head^-1 (p - L)`. Orientation sources: manual sliders, OSC/UDP messages, or camera (optional). Smooth with a one-pole or one-euro filter (`head_smooth_hz`), interpolate with SLERP.
- **Listener translation:** when the listener moves, recompute per-speaker delay and gain and the VBAP matrices at control rate (about 100 Hz), smoothing across blocks.
- **Sweet-spot map:** a heat map of `r_E` error versus listener position for the current layout.
- **Higher-order Ambisonics:** order 3 internal format (16 channels) for rotation by matrix and flexible decoding.
- **Optional:** wave-field synthesis mode for large uniform arrays (documented as experimental).

**Acceptance:** a source fixed in the world stays within 1 degree of its world direction when the head rotates by 90 degrees (test with the transform maths); no clicks when the listener moves.

**Start prompt:** `Start Spatial Phase 8: add head-orientation input with quaternion SLERP smoothing, listener-translation recalculation, the sweet-spot error map, and third-order Ambisonic rotation.`

## Phase 9: Export, loudness, performance, and release

**Goal:** every export path uses the new maths, and the whole system is fast and verified.

- **Exports:** binaural WAV/MP3, 5.1, 7.1.4, Ambisonics up to order 3, and Atmos ADM all read the same scene and renderer (VBAP matrices from the real layout where relevant). The ADM `axml` keeps x/y/z keyframes (default 15 Hz) and gains source width and room metadata.
- **Downmix:** ITU-style stereo fold: `L = L + 0.7071 C + 0.7071 Ls` (and similarly for R); 7.1.4 to 5.1 with heights mixed into surrounds at `-3 dB` (setting).
- **Loudness and peaks:** look-ahead true-peak limiter (`limiter_ceiling_dbtp`, `limiter_lookahead_ms`), and an integrated LUFS meter.
- **Phase and comb-filter check:** mono-compatibility test for each preset; warn when summing to mono loses more than 3 dB.
- **Performance:** benchmark 100 tracks at block sizes 64, 128, 256; image-source order and decorrelation use an automatic level-of-detail rule to stay below 50 percent of the block time. Results saved to `docs/SPATIAL_BENCH.md`.
- **Documentation:** `docs/SPATIAL_MATH.md` listing each formula with its code location, and updates to `CHANGELOG.md` and the manual test guide.
- **Blind A/B listening test:** a built-in tool that plays the same moving source through two settings in random order and records the answers.

**Acceptance:** all golden and unit tests pass; v1 projects still open; benchmark within budget; exports match the live engine within numeric tolerance.

**Start prompt:** `Start Spatial Phase 9: port all exports to the new renderer, add downmix, limiter and LUFS, the mono-compatibility check, the 100-track benchmark with level of detail, and write SPATIAL_MATH.md.`

## 10. Additional ideas (optional, after Phase 9)

- Polygon, L-shaped, cylinder, and mesh rooms with ray tracing; coupled rooms with double-slope decay.
- Objects in the room with diffraction; outdoor mode (ground reflection only).
- Live input spatialisation (microphone or instrument in real time).
- Individual HRTF selection from a listening test.
- Room-size morphing and time-varying room parameters as a sound-design effect.
- Audio-reactive positioning (height follows pitch, distance follows loudness).

## 11. Current status and expected result

**Today:** strong motion engine, batched BLAS mixer for 100+ tracks, working binaural/laptop modes, working 5.1/7.1.4/ADM/Ambisonics-order-1 export. Perceptual rather than exact: heuristic panning law, single-tap crosstalk cancel, 5-tap fixed room, fixed layouts, no calibration, no Doppler.

**After Phase 9:** every source is a defined vector; every effect is a matrix, filter, or delay line with a stated formula; layouts and rooms are editable inputs; diagnostics prove the direction numerically; defaults give a good sound with no setup.

## 12. Honest limits (document in the app)

- The effect is strongest at the sweet spot; head movement breaks it unless tracked.
- Ear-level speakers give weak elevation; height speakers or a good HRTF are needed.
- Room A reflections cannot be removed by speakers, only added to or partly equalised.
- Approximate room sizes give estimates, not exact predictions; measurement improves them.
- Doppler and decorrelation can colour sound; they are off or mild by default for that reason.

## 13. Rules for every phase prompt

- Read the latest zip and this guide first; change only the files named for that phase.
- Show each new function with its formula and a unit test; run `python -m unittest discover -s tests -t . -v`.
- Add new settings only through the Parameter Registry with default, range, and description.
- End with updated `CHANGELOG.md`, `HANDOFF_spatial_phaseN.md`, and a new `PROJECT_v###` zip.

## 14. Start prompts (collected)

| Phase | One-line prompt |
| --- | --- |
| 0 | Start Spatial Phase 0 from the Aux2Note Spatial Audio v3 guide: create spatial\_math.py, spatial\_params.py, spatial\_scene.py with v1 migration and tests, one file at a time. |
| 1 | Start Spatial Phase 1: build the speaker and listener data model and the 3D layout editor tab with presets, validity warnings, and live delay/gain readouts, using the parameter registry. |
| 2 | Start Spatial Phase 2: implement VBAP with imaginary speakers and MDAP width, the Ambisonic decoder option, and the r\_V/r\_E diagnostics panel, with tests for continuity and norm. |
| 3 | Start Spatial Phase 3: add the fractional delay line with Lagrange interpolation, propagation delay and optional Doppler with strength, and the distance law from settings, with the 10 m/s tone test. |
| 4 | Start Spatial Phase 4: implement the min-phase plus ITD HRTF path with an optional SOFA loader, and the frequency-domain regularised crosstalk-cancellation FIR for two speakers, with separation tests. |
| 5 | Start Spatial Phase 5: add facing vector and directivity, decorrelated width, near-field shelf, simple occlusion, and the extra motion generators, all driven by the parameter registry. |
| 6 | Start Spatial Phase 6: implement the cuboid and sphere room models, materials table, RT60 and mode readouts, image-source early reflections, FDN tail, and the Room A versus Room B comparison and warnings. |
| 7 | Start Spatial Phase 7: implement the sweep measurement and deconvolution, per-speaker delay/gain/EQ calibration with limits, bass management, and the approximate-room mode with warnings. |
| 8 | Start Spatial Phase 8: add head-orientation input with quaternion SLERP smoothing, listener-translation recalculation, the sweet-spot error map, and third-order Ambisonic rotation. |
| 9 | Start Spatial Phase 9: port all exports to the new renderer, add downmix, limiter and LUFS, the mono-compatibility check, the 100-track benchmark with level of detail, and write SPATIAL\_MATH.md. |

**Very first step, if you want a single prompt for the whole project:** `Read the Aux2Note Spatial Audio v3 guide and start Phase 0; after each phase stop, give me the zip and wait for me to say next.`
