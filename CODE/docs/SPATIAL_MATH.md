# Aux2Note Spatial Audio v3 — Mathematical Reference

Every sound-affecting formula implemented across Phases 0–9 with its exact code location, coordinate frame, and physical units.

## 0. Coordinate Frame & Units (`CODE/spatial_math.py`)

- **World / Listener Frame (right-handed, metres, seconds, degrees/radians):**
  - $+X$ = Right, $+Y$ = Front, $+Z$ = Up.
  - Azimuth $\theta = 0^\circ$ at Front ($+Y$), $+90^\circ$ Right ($+X$), $-90^\circ$ Left ($-X$), $\pm 180^\circ$ Back ($-Y$).
  - Elevation $\phi = 0^\circ$ horizontal, $+90^\circ$ Up ($+Z$), $-90^\circ$ Down ($-Z$).
- **Spherical $\leftrightarrow$ Cartesian** (`spatial_math.spherical_to_cartesian`, `cartesian_to_spherical`):
  $$x = r \cos\phi \sin\theta,\quad y = r \cos\phi \cos\theta,\quad z = r \sin\phi$$
  $$r = \sqrt{x^2 + y^2 + z^2},\quad \theta = \mathrm{atan2}(x, y),\quad \phi = \arcsin(z / r)$$
- **Cylindrical $\leftrightarrow$ Cartesian** (`spatial_math.cylindrical_to_cartesian`, `cartesian_to_cylindrical`):
  $$x = \rho \sin\theta,\quad y = \rho \cos\theta,\quad z = z$$
- **Speed of Sound** (`spatial_math.speed_of_sound`):
  $$c(T) = 331.3 + 0.606 \, T \quad [\text{m/s}],\quad T \text{ in } ^\circ\text{C}\quad (343.42\text{ m/s at } 20^\circ\text{C})$$
- **Woodworth Spherical-Head ITD** (`spatial_math.woodworth_itd`):
  $$\mathrm{ITD} = \frac{a}{c}\bigl(\sin\alpha + \alpha\bigr),\quad \alpha = \arcsin(\cos\phi \sin\theta),\quad a = 0.0875\text{ m}$$
- **Quaternions & Homogeneous Transforms** (`spatial_math.quat_from_ypr`, `quat_to_matrix3`, `quat_slerp`, `make_transform`, `invert_transform`):
  $$p_{\text{local}} = M_{\text{listener}}^{-1} p_{\text{world}} = R_{\text{listener}}^T (p_{\text{world}} - L)$$
- **Specular Reflection** (`spatial_math.reflect`):
  $$d' = d - 2(d \cdot \hat{n})\hat{n}$$

## 1. Speaker Layout & Time/Level Alignment (`CODE/spatial_layout.py`)

- **Auto Time Alignment** (`spatial_layout.compute_speaker_metrics`, `apply_auto_alignment`):
  $$r_i = \|s_i - L\|_2,\quad r_{\max} = \max_i r_i,\quad \Delta t_i = \frac{r_{\max} - r_i}{c}$$
- **Auto Level Alignment:**
  $$g_i = \left(\frac{r_i}{r_{\text{ref}}}\right)^{\text{distance\_law\_exp}},\quad G_i = 20 \log_{10}(g_i)\;[\text{dB}]$$

## 2. Directional Panning & Gerzon Diagnostics (`CODE/spatial_panner.py`)

- **3D VBAP** (`VBAPPanner`): for unit speaker triplet $L = [l_1, l_2, l_3]^T$ on the spherical `ConvexHull` (with automatic imaginary nadir $(0,0,-1)$ / zenith $(0,0,+1)$ redistributed across fixed real hull neighbors for $C^0$ continuity):
  $$\tilde{g} = p^T L^{-1} \ge 0,\qquad g_{\text{power}} = \frac{\tilde{g}}{\|\tilde{g}\|_2},\quad g_{\text{amp}} = \frac{\tilde{g}}{\|\tilde{g}\|_1},\quad g_{\text{energy (VBIP)}} = \frac{\sqrt{\tilde{g}}}{\|\sqrt{\tilde{g}}\|_2}$$
- **MDAP Width Spreading** (`VBAPPanner._mdap_subdirections`, `VBAPPanner.pan`): sums power-normalized VBAP vectors distributed within $\pm \text{vbap\_spread\_deg}/2$ around $p$, then re-normalizes.
- **AmbiX ACN / SN3D Ambisonics Orders 1–3** (`sh_encode_sn3d`, `max_re_weights_3d`, `sh_rotation_matrix`, `AmbisonicPanner`):
  $$b = Y_N(\theta, \phi)\,s \in \mathbb{R}^{(N+1)^2},\qquad b' = R_{\text{SH},N}\,b,\qquad D = \mathrm{pinv}(Y_{\text{spk}}^T)\,\mathrm{diag}(a_{\max r_E})$$
- **Gerzon Velocity & Energy Vectors** (`compute_gerzon_vectors`, `compute_layout_coverage_map`):
  $$r_V = \frac{\sum_i g_i u_i}{\sum_i g_i},\qquad r_E = \frac{\sum_i g_i^2 u_i}{\sum_i g_i^2},\qquad \epsilon_E = \arccos(\hat{r}_E \cdot \hat{p})$$
- **Inverse-Distance Gain Law** (`distance_gain`):
  $$g_{\text{dist}}(r) = \left(\frac{r_{\text{ref}}}{\max(r, r_{\min})}\right)^{\text{distance\_law\_exp}}$$

## 3. Propagation Delay, Doppler & Air Absorption (`CODE/spatial_propagation.py`)

- **Propagation Delay & Doppler Strength** (`PropagationProcessor`, `BatchedPropagationBank`):
  $$\tau(t) = \frac{\|p(t) - L\|_2}{c},\qquad \tau_{\text{eff}}(t) = \tau_0 + s_{\text{doppler}}\bigl(\tau(t) - \tau_0\bigr),\qquad y(t) = x\bigl(t - \tau_{\text{eff}}(t)\bigr)$$
  with anti-aliasing slew-rate clamp $|d\tau/dt| \le 0.499 < 0.5$.
- **Retarded Emission Time** (`solve_retarded_time`, 2 fixed-point iterations):
  $$t_e^{(k+1)} = t - \frac{\|p(t_e^{(k)}) - L\|_2}{c}$$
- **Fractional Delay Kernels** (`lagrange_weights`, `windowed_sinc16_weights`, `FractionalDelayLine`): Lagrange orders 1, 3 (default), 7, plus offline 16-tap Blackman-windowed sinc.
- **Air Absorption** (`air_absorption_cutoff_hz`, `iso9613_alpha_db_per_m`, `AirAbsorptionFilter`): fast $f_c(r) = 18000 / (1 + k(T, \mathrm{RH}) \max(0, r - r_{\text{ref}}))$ plus ISO 9613-1 atmospheric attenuation.

## 4. Binaural HRTF, Partitioned FFT & True 2×2 XTC (`CODE/spatial_binaural.py`)

- **Minimum-Phase + Pure-ITD Decomposition** (`to_minimum_phase`, `estimate_itd_samples`, `decompose_hrir_pair`, `HRTFDataset.interpolate`):
  $$c[n] = \mathrm{IFFT}(\log|\mathrm{FFT}(h)|),\quad H_{\text{mp}}(\omega) = \exp\bigl(\mathrm{FFT}(c[n]\,w_{\text{mp}}[n])\bigr)$$
- **Uniform Partitioned Overlap-Save FFT** (`PartitionedConvolver`, `BatchedBinauralConvolver`): block-sized partitions $P = \lceil N_{\text{taps}}/B\rceil$, frequency-domain summation across all $K$ tracks (2 IFFTs total).
- **2-Speaker Frequency-Domain Regularised XTC** (`design_xtc_filters`, `CrosstalkCanceller`):
  $$C_{ij}(\omega) = \frac{r_{\text{ref}}}{r_{ij}} e^{-j\omega(r_{ij} - r_{\min})/c} S_{ij}(\omega),\qquad H(\omega) = C^H\bigl(C C^H + \beta(\omega) I\bigr)^{-1}$$
  converted to causal Hann-windowed FIR $h_{ij}[n] = \mathrm{roll}(\mathrm{IFFT}(H_{ij}), N/2)[:N]\cdot w_{\text{Hann}}$.

## 5. Source Physics & Extra Motion Generators (`CODE/spatial_source.py`)

- **Polar Directivity** (`directivity_gain`, `DirectivityFilter`): $g_{\text{dir}} = a + (1 - a)\cos\theta_f$.
- **Decorrelated Width** (`DecorrelatedWidthProcessor`): $n \in \{1,3,5\}$ cascaded unity-magnitude Schroeder all-pass copies with $<1\text{ ms}$ delays scaled by $1/\sqrt{n}$.
- **Near-Field Proximity** (`near_field_boost_db`, `NearFieldShelfFilter`): RBJ 2nd-order low-shelf boost $(1 - r / r_{\text{nf}})\cdot \text{near\_field\_shelf\_db}$ for $r < r_{\text{nf}}$.
- **Occlusion & Fresnel Diffraction** (`segment_intersects_aabb`, `fresnel_diffraction_amount`, `evaluate_occlusion`): 3D Kay-Kajiya slab intersection + Fresnel number $N_F = 2(d_{\text{detour}} - d_{\text{direct}})/\lambda$.
- **Motion Curves** (`eval_bezier_motion`, `eval_spline_motion`, `eval_damped_pendulum_motion`, `eval_bounce_loss_motion`, `FollowAttractAgent`, `FlockingSimulation`).

## 6. Room Acoustics: Room A, Room B, Image Sources & FDN (`CODE/spatial_room.py`)

- **Pressure Reflection Factor** (`surface_pressure_reflection`): $R_b = \sqrt{1 - \alpha_b}$ across 6 octave bands (125–4000 Hz).
- **Sabine & Eyring RT60** (`sabine_rt60`, `eyring_rt60`, `analyze_room`):
  $$\mathrm{RT}_{60,\text{Sabine}} = \frac{0.161\,V}{S\,\bar{\alpha}},\qquad \mathrm{RT}_{60,\text{Eyring}} = \frac{0.161\,V}{-S\ln(1 - \bar{\alpha})}\quad (\text{sphere: } V/S = R/3)$$
- **Critical Distance, Schroeder Frequency & Cuboid Modes** (`critical_distance_m`, `schroeder_frequency_hz`, `compute_cuboid_modes`):
  $$d_c = 0.057\sqrt{\frac{Q V}{\mathrm{RT}_{60}}},\qquad f_S = 2000\sqrt{\frac{\mathrm{RT}_{60}}{V}},\qquad f_{n_x,n_y,n_z} = \frac{c}{2}\sqrt{\left(\frac{n_x}{L}\right)^2 + \left(\frac{n_y}{W}\right)^2 + \left(\frac{n_z}{H}\right)^2}$$
- **Cuboid Image-Source Method** (`compute_cuboid_image_sources`): $u' = (1 - 2p)u_s + 2qD$, $\Delta t = (r' - r)/c$, $g = (1/r')\prod R_{\text{wall}}$.
- **8-Line Orthogonal Householder FDN** (`HouseholderFDN`, `measure_schroeder_rt60`): $A = I - \frac{2}{N} u u^T$, $g_i = 10^{-3 m_i / (f_s \cdot \mathrm{RT}_{60})}$.

## 7. Calibration, Room A EQ & LR4 Bass Management (`CODE/spatial_calibration.py`)

- **Exponential Sine Sweep & Deconvolution** (`generate_exp_sine_sweep`, `deconvolve_sweep`, `smooth_fractional_octave`):
  $$x(t) = \sin\!\left(K\bigl(e^{t/L} - 1\bigr)\right),\quad h = \mathrm{IFFT}\!\left(\frac{Y(\omega) X^*(\omega)}{|X(\omega)|^2 + \varepsilon}\right)$$
- **Ceiling-Echo Height Estimation** (`solve_height_from_ceiling_echo`, `estimate_room_height_from_ir`): $d_{\text{ceil}} = \sqrt{d^2 + (2H - h_s - h_m)^2}$.
- **Bounded Minimum-Phase Correction EQ** (`design_correction_eq_fir`): clamped strictly to $[-\text{comp\_max\_cut\_db}, +\text{comp\_max\_boost\_db}]$.
- **Linkwitz-Riley 4th-Order (LR4) Crossover** (`design_lr4_crossover`, `BassManagementProcessor`): $|H_{\text{LP,LR4}}(\omega) + H_{\text{HP,LR4}}(\omega)| \equiv 1$.

## 8. Head Tracking, HOA3 Rotation & Experimental WFS (`CODE/spatial_head_tracking.py`)

- **Head-Frame Transform & SLERP Smoothing** (`world_to_head_frame`, `HeadTrackerSmoother`): $p_h = q_{\text{head}}^{-1}(p_{\text{world}} - L)$, $q_{\text{cur}} \leftarrow \mathrm{SLERP}(q_{\text{cur}}, q_{\text{tgt}}, \alpha)$.
- **Third-Order Ambisonics (16-ch) Bus** (`HOA3RotationBus`): $B = Y_3^T X$, $B' = R_{\text{SH},3}(q_{\text{head}}^{-1}) B$, $Y = D B'$.
- **Experimental 2.5D WFS** (`WFSRenderer`): $f_{\text{alias}} = c / (2\Delta x)$.

## 9. Downmix, Limiter, Loudness & Mono Check (`CODE/spatial_mastering.py`)

- **ITU Downmix** (`downmix_51_to_stereo`, `downmix_714_to_51`):
  $$L_{\text{st}} = L + 0.7071 C + 0.7071 L_s,\qquad R_{\text{st}} = R + 0.7071 C + 0.7071 R_s$$
  $$L_{s,5.1} = L_s + 0.7071 L_{rs} + g_h(L_{tf} + L_{tr}),\quad g_h = 10^{\text{downmix\_height\_db}/20}$$
- **Look-Ahead 4× True-Peak Limiter** (`measure_true_peak_dbtp`, `LookaheadTruePeakLimiter`): $\mathrm{TP}_{\text{dBTP}} \le \text{limiter\_ceiling\_dbtp}$.
- **Integrated Loudness** (`measure_integrated_lufs`): ITU-R BS.1770-4 K-weighting + 400 ms gating blocks (75% overlap), $-70\text{ LKFS}$ absolute gate, $-10\text{ dB}$ relative gate.
- **Mono-Compatibility Check** (`check_mono_compatibility`): $M = (L + R)/\sqrt{2}$, $\text{loss}_{\text{dB}} = 10\log_{10}(\overline{L^2 + R^2}/\overline{M^2})$ (warns if $> 3.0\text{ dB}$).
