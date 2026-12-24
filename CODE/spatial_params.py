"""
spatial_params.py  (Aux2Note Spatial Audio v3 — Phase 0)

Single source of truth for every spatial audio parameter (Section 2.4 of the
Aux2Note Spatial Audio v3 Developer Guide).

Every parameter is registered as a `ParamSpec` carrying:
    key, group, label, unit, kind, min, max, choices, default, description, math_note

The settings UI, project save/load, presets, DSP modules, and unit tests all
read from `PARAM_REGISTRY` / `PARAM_BY_KEY` — no hidden magic numbers in DSP.
"""

from dataclasses import dataclass
from typing import Any, Optional, Tuple


@dataclass(frozen=True)
class ParamSpec:
    """Schema entry for a single spatial audio setting."""
    key: str
    group: str
    label: str
    unit: str
    kind: str                              # "float" | "int" | "bool" | "enum" | "str"
    default: Any
    min: Optional[float] = None
    max: Optional[float] = None
    choices: Optional[Tuple[Any, ...]] = None
    description: str = ""
    math_note: str = ""

    def validate(self, value, strict=False):
        """Coerce and validate `value` against this spec.

        When `strict=False` (default, used when loading user/old project files),
        invalid types fall back to `self.default` and out-of-range numbers clamp
        to `[min, max]`. When `strict=True`, invalid values raise `ValueError`.
        """
        if self.kind == "bool":
            if isinstance(value, bool):
                return value
            if isinstance(value, (int, float)) and value in (0, 1):
                return bool(value)
            if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0"):
                return value.strip().lower() in ("true", "1")
            if strict:
                raise ValueError(f"{self.key}: expected bool, got {value!r}")
            return self.default

        if self.kind == "enum":
            if self.choices and value in self.choices:
                return value
            # Allow numeric coercion for integer choice enums like frac_delay_order (1, 3, 7)
            if self.choices and all(isinstance(c, int) for c in self.choices):
                try:
                    iv = int(value)
                    if iv in self.choices:
                        return iv
                except (TypeError, ValueError):
                    pass
            if strict:
                raise ValueError(f"{self.key}: {value!r} not in {self.choices}")
            return self.default

        if self.kind == "str":
            if self.key.endswith("_column_map"):
                n = len(str(self.default).split(","))
                if isinstance(value, str):
                    parts = [p.strip() for p in value.strip().replace(" ", ",").split(",") if p.strip()]
                    try:
                        vals = [int(p) for p in parts]
                    except ValueError:
                        vals = None
                elif isinstance(value, (tuple, list)):
                    if all(isinstance(x, int) and not isinstance(x, bool) for x in value):
                        vals = list(value)
                    else:
                        vals = None
                else:
                    vals = None
                if vals is not None and len(vals) == n and sorted(vals) == list(range(n)):
                    return ",".join(str(v) for v in vals)
                if strict:
                    raise ValueError(f"{self.key}: expected permutation of 0..{n - 1}, got {value!r}")
                return self.default
            if isinstance(value, str):
                return value
            if strict:
                raise ValueError(f"{self.key}: expected str, got {value!r}")
            return self.default

        if self.kind == "int":
            if isinstance(value, bool):
                if strict:
                    raise ValueError(f"{self.key}: expected int, got bool")
                return self.default
            try:
                iv = int(round(float(value)))
            except (TypeError, ValueError):
                if strict:
                    raise ValueError(f"{self.key}: expected int, got {value!r}")
                return self.default
            if self.min is not None and iv < int(self.min):
                if strict:
                    raise ValueError(f"{self.key}: {iv} < min {self.min}")
                iv = int(self.min)
            if self.max is not None and iv > int(self.max):
                if strict:
                    raise ValueError(f"{self.key}: {iv} > max {self.max}")
                iv = int(self.max)
            return iv

        # kind == "float"
        if isinstance(value, bool):
            if strict:
                raise ValueError(f"{self.key}: expected float, got bool")
            return self.default
        try:
            fv = float(value)
        except (TypeError, ValueError):
            if strict:
                raise ValueError(f"{self.key}: expected float, got {value!r}")
            return self.default
        if fv != fv or fv in (float("inf"), float("-inf")):
            if strict:
                raise ValueError(f"{self.key}: non-finite float {value!r}")
            return self.default
        if self.min is not None and fv < float(self.min):
            if strict:
                raise ValueError(f"{self.key}: {fv} < min {self.min}")
            fv = float(self.min)
        if self.max is not None and fv > float(self.max):
            if strict:
                raise ValueError(f"{self.key}: {fv} > max {self.max}")
            fv = float(self.max)
        return fv

    def to_meta_dict(self):
        return {
            "key": self.key,
            "group": self.group,
            "label": self.label,
            "unit": self.unit,
            "kind": self.kind,
            "min": self.min,
            "max": self.max,
            "choices": list(self.choices) if self.choices is not None else None,
            "default": self.default,
            "description": self.description,
            "math_note": self.math_note,
        }


# --------------------------------------------------------------------------- #
# Master Parameter Registry (Guide Section 2.4)
# --------------------------------------------------------------------------- #
PARAM_REGISTRY = (
    # ---- Global ---- #
    ParamSpec(
        key="output_mode", group="Global", label="Output Mode", unit="",
        kind="enum", default="headphones",
        choices=("headphones", "stereo_speakers", "multi_speakers"),
        description="Selects which spatial renderer runs (headphones, stereo speakers, or multichannel).",
        math_note="Routes scene to binaural HRTF, 2-speaker XTC, or N-speaker VBAP/Ambisonics.",
    ),
    ParamSpec(
        key="temperature_c", group="Global", label="Air Temperature", unit="°C",
        kind="float", default=20.0, min=-10.0, max=45.0,
        description="Ambient air temperature used to compute speed of sound.",
        math_note="c = 331.3 + 0.606 * T [m/s] (343.42 m/s at 20 °C).",
    ),
    ParamSpec(
        key="humidity_pct", group="Global", label="Relative Humidity", unit="%",
        kind="float", default=50.0, min=10.0, max=100.0,
        description="Ambient relative humidity affecting high-frequency air absorption.",
        math_note="Feeds air-absorption attenuation coefficient alpha(f, T, RH).",
    ),
    ParamSpec(
        key="air_absorption_mode", group="Global", label="Air Absorption Model", unit="",
        kind="enum", default="simple",
        choices=("simple", "iso9613"),
        description="High-frequency air-absorption model: fast 1/(1+k*r) cutoff or ISO 9613-1 atmospheric formula.",
        math_note="simple: f_c = 18000 / (1 + k*r); iso9613: solves alpha_ISO(f_c, T, RH) * r = 3.01 dB.",
    ),
    ParamSpec(
        key="stage_radius_m", group="Global", label="Stage Radius", unit="m",
        kind="float", default=5.0, min=1.0, max=20.0,
        description="Half-extent of the 3D stage used to normalize coordinates for Dolby Atmos ADM export.",
        math_note="p_adm = clamp(p_world / stage_radius_m, -1, +1).",
    ),

    # ---- Panning ---- #
    ParamSpec(
        key="panner", group="Panning", label="Speaker Panning Law", unit="",
        kind="enum", default="vbap",
        choices=("vbap", "ambisonic", "legacy"),
        description="Directional panning algorithm for speaker arrays (legacy preserves v1 sound).",
        math_note="vbap: g = p^T L^-1; ambisonic: g = D Y(az,el); legacy: ((dot+1)/2)^p.",
    ),
    ParamSpec(
        key="vbap_norm", group="Panning", label="VBAP Normalization", unit="",
        kind="enum", default="power",
        choices=("power", "amplitude", "energy"),
        description="Normalization norm for VBAP speaker gains (power=L2, amplitude=L1, energy=VBIP exact r_E).",
        math_note="power: g~/||g~||_2; amplitude: g~/||g~||_1; energy: sqrt(g~)/||sqrt(g~)||_2.",
    ),
    ParamSpec(
        key="vbap_spread_deg", group="Panning", label="VBAP / MDAP Spread", unit="deg",
        kind="float", default=0.0, min=0.0, max=90.0,
        description="Angular source spread for Multiple-Direction Amplitude Panning.",
        math_note="Sums power-normalized VBAP vectors distributed within +/- spread/2 around p.",
    ),
    ParamSpec(
        key="ambisonic_order", group="Panning", label="Ambisonics Order", unit="",
        kind="enum", default=1,
        choices=(1, 2, 3),
        description="Spherical-harmonic order for AmbiX SN3D Ambisonic encoding/decoding (4, 9, or 16 ch).",
        math_note="K = (N + 1)^2 real SN3D spherical harmonics Y_n^m(az, el).",
    ),
    ParamSpec(
        key="ambisonic_max_re", group="Panning", label="Ambisonics max-rE", unit="",
        kind="bool", default=True,
        description="Apply Daniel/Zotter 3D max-rE high-frequency order weighting to Ambisonic decoder.",
        math_note="a_n = P_n(x_max) where x_max is the largest root of Legendre P_{N+1}(x).",
    ),

    # ---- Distance ---- #
    ParamSpec(
        key="distance_law_exp", group="Distance", label="Distance Roll-off Exponent", unit="",
        kind="float", default=1.0, min=0.5, max=2.0,
        description="Exponent of the inverse-distance attenuation curve.",
        math_note="g_dist = (r_ref / max(r, r_min)) ** distance_law_exp.",
    ),
    ParamSpec(
        key="ref_distance_m", group="Distance", label="Reference Distance", unit="m",
        kind="float", default=1.0, min=0.25, max=5.0,
        description="Distance at which distance attenuation gain equals 1.0 (0 dB).",
        math_note="g_dist(r_ref) = 1.0.",
    ),
    ParamSpec(
        key="min_distance_m", group="Distance", label="Minimum Distance Clamp", unit="m",
        kind="float", default=0.25, min=0.1, max=1.0,
        description="Lower distance clamp preventing infinite gain near the listener origin.",
        math_note="r_eff = max(||p - L||, min_distance_m).",
    ),

    # ---- Doppler ---- #
    ParamSpec(
        key="doppler_enabled", group="Doppler", label="Doppler Pitch Shift", unit="",
        kind="bool", default=False,
        description="Enable physically consistent propagation-delay Doppler shift (off by default for music).",
        math_note="y(t) = x(t - tau(t)), f'/f = 1 - dtau/dt = 1 - r_dot / c.",
    ),
    ParamSpec(
        key="doppler_strength", group="Doppler", label="Doppler Strength", unit="",
        kind="float", default=1.0, min=0.0, max=1.0,
        description="Scales delay-line rate of change dtau/dt (0 = fixed delay, 1 = physical Doppler).",
        math_note="tau_eff = tau_0 + s * (tau - tau_0).",
    ),
    ParamSpec(
        key="max_delay_ms", group="Doppler", label="Max Propagation Delay", unit="ms",
        kind="float", default=300.0, min=50.0, max=1000.0,
        description="Maximum per-source propagation delay buffer length.",
        math_note="buf_samples = ceil(max_delay_ms * fs / 1000) + frac_delay_order.",
    ),
    ParamSpec(
        key="retarded_time_enabled", group="Doppler", label="Retarded Emission Time", unit="",
        kind="bool", default=False,
        description="Solve exact retarded emission time t - t_e = ||p(t_e) - L||/c via 2 fixed-point iterations.",
        math_note="t_e^(k+1) = t - ||p(t_e^(k)) - L|| / c (2 iterations; off = first-order tau = r(t)/c).",
    ),

    # ---- Interp ---- #
    ParamSpec(
        key="frac_delay_order", group="Interp", label="Fractional Delay Order", unit="",
        kind="enum", default=3,
        choices=(1, 3, 7),
        description="Interpolation order for fractional delay lines (1=linear, 3=Lagrange-3, 7=Lagrange-7).",
        math_note="Lagrange polynomial basis L_k(mu) of degree N = frac_delay_order.",
    ),

    # ---- Binaural ---- #
    ParamSpec(
        key="hrtf_source", group="Binaural", label="HRTF Source", unit="",
        kind="enum", default="model",
        choices=("model", "sofa"),
        description="Head-related transfer function source: analytic spherical model or SOFA dataset.",
        math_note="model: Woodworth ITD + head shadow + pinna; sofa: min-phase HRIR + pure ITD.",
    ),
    ParamSpec(
        key="itd_scale", group="Binaural", label="ITD Head-Size Scale", unit="",
        kind="float", default=1.0, min=0.0, max=1.5,
        description="Multiplier on interaural time difference (effective head radius scale).",
        math_note="ITD = itd_scale * (a / c) * (sin(theta) + theta), a = 0.0875 m.",
    ),

    # ---- XTC ---- #
    ParamSpec(
        key="xtc_enabled", group="XTC", label="True FIR Crosstalk Cancel", unit="",
        kind="bool", default=True,
        description="Apply 2x2 frequency-domain regularised FIR crosstalk cancellation in stereo_speakers mode.",
        math_note="Chain: binaural signal b -> H(w) = C^H(C C^H + beta(w)I)^-1 -> L/R speakers.",
    ),
    ParamSpec(
        key="xtc_mode", group="XTC", label="XTC Design", unit="",
        kind="enum", default="laptop",
        choices=("laptop", "classic"),
        description="laptop: tuned for built-in speakers (band-limited, tone-balanced, uses spacing and distance below). classic: previous full-band design.",
        math_note="laptop: H' = E * (W*H + (1-W)*I), W = 300 Hz..7 kHz band weight, E = shared tone EQ.",
    ),
    ParamSpec(
        key="xtc_speaker_spacing_cm", group="XTC", label="Laptop Speaker Spacing", unit="cm",
        kind="float", default=28.0, min=10.0, max=80.0,
        description="Measured distance between the centres of the two speaker grilles (laptop mode).",
        math_note="half-angle = atan((spacing / 2) / distance).",
    ),
    ParamSpec(
        key="xtc_listen_distance_cm", group="XTC", label="Listening Distance", unit="cm",
        kind="float", default=50.0, min=30.0, max=150.0,
        description="Distance from the middle of the speakers to the middle of your head (laptop mode).",
        math_note="half-angle = atan((spacing / 2) / distance).",
    ),
    ParamSpec(
        key="xtc_beta", group="XTC", label="XTC Regularization (beta)", unit="",
        kind="float", default=0.01, min=0.0001, max=0.3,
        description="Tikhonov regularization limiting inverse-filter boost in stereo crosstalk cancellation.",
        math_note="H(w) = C^H (C C^H + beta(w) * I)^-1; raised below 200 Hz and above 8 kHz.",
    ),
    ParamSpec(
        key="xtc_head_shadow", group="XTC", label="XTC Head Shadow Model", unit="",
        kind="float", default=0.75, min=0.0, max=0.95,
        description="Brown-Duda spherical head-shadow diffraction strength in the 2x2 XTC transfer matrix.",
        math_note="S(w, theta) = (1 + j * (1 + s*cos(theta)) * w/w0) / (1 + j * w/w0), w0 = c/a.",
    ),
    ParamSpec(
        key="xtc_fir_taps", group="XTC", label="XTC FIR Filter Taps", unit="",
        kind="enum", default=256,
        choices=(128, 256, 512),
        description="Causal FIR length for each entry of the 2x2 crosstalk-cancellation matrix.",
        math_note="IFFT -> circular shift by N/2 -> Hann window (strictly stable FIR).",
    ),
    ParamSpec(
        key="speaker_span_deg", group="XTC", label="Stereo Speaker Span", unit="deg",
        kind="float", default=30.0, min=10.0, max=90.0,
        description="Full angular separation between left and right stereo speakers seen from listener.",
        math_note="Speakers at +/- (speaker_span_deg / 2) in horizontal plane (or taken from real layout).",
    ),

    # ---- Source ---- #
    ParamSpec(
        key="directivity_a", group="Source", label="Source Directivity (a)", unit="",
        kind="float", default=1.0, min=0.0, max=1.0,
        description="Polar directivity factor (1.0 = omnidirectional, 0.5 = cardioid, 0.0 = figure-8).",
        math_note="g_dir = a + (1 - a) * cos(theta_f), theta_f = angle(facing, to_listener).",
    ),
    ParamSpec(
        key="directivity_hf_rolloff_hz", group="Source", label="Directivity Rear HF Cutoff", unit="Hz",
        kind="float", default=4000.0, min=1000.0, max=16000.0,
        description="Gentle high-frequency roll-off cutoff when listener is behind a directional source (theta_f -> 180 deg).",
        math_note="1-pole LPF cutoff interpolates down to this frequency as theta_f -> 180 deg for a < 1.",
    ),
    ParamSpec(
        key="width_deg", group="Source", label="Source Decorrelated Width", unit="deg",
        kind="float", default=0.0, min=0.0, max=120.0,
        description="Angular width over which decorrelated source copies are distributed.",
        math_note="n copies scaled by 1/sqrt(n) preserve total radiated energy.",
    ),
    ParamSpec(
        key="width_copies", group="Source", label="Width Decorrelated Copies", unit="",
        kind="enum", default=3,
        choices=(1, 3, 5),
        description="Number of all-pass decorrelated copies spread across width_deg.",
        math_note="All-pass unit-magnitude decorrelators with sub-ms delays; each scaled by 1/sqrt(n).",
    ),
    ParamSpec(
        key="near_field_enabled", group="Source", label="Near-Field Proximity", unit="",
        kind="bool", default=True,
        description="Enable near-field bass shelf and ILD widening when source distance r < near_field_radius_m.",
        math_note="Low-shelf boost_db = (1 - r / r_nf) * near_field_shelf_db for r < r_nf.",
    ),
    ParamSpec(
        key="near_field_radius_m", group="Source", label="Near-Field Radius", unit="m",
        kind="float", default=1.0, min=0.3, max=3.0,
        description="Distance threshold below which near-field proximity boost activates.",
        math_note="Active when r < near_field_radius_m (default 1.0 m).",
    ),
    ParamSpec(
        key="near_field_shelf_db", group="Source", label="Near-Field Bass Boost", unit="dB",
        kind="float", default=3.0, min=0.0, max=12.0,
        description="Maximum near-field low-frequency shelf boost extrapolated to r = 0 m.",
        math_note="boost_db(r) = (1 - r / r_nf) * near_field_shelf_db (default +(1 - r) * 3 dB).",
    ),
    ParamSpec(
        key="near_field_shelf_hz", group="Source", label="Near-Field Shelf Freq", unit="Hz",
        kind="float", default=250.0, min=80.0, max=600.0,
        description="Corner frequency of the 2nd-order near-field low-shelf filter.",
        math_note="RBJ 2nd-order low-shelf biquad at near_field_shelf_hz.",
    ),
    ParamSpec(
        key="occlusion_enabled", group="Source", label="Wall / Box Occlusion", unit="",
        kind="bool", default=False,
        description="Enable line-of-sight occlusion through room walls and scene occluder boxes.",
        math_note="When blocked: apply occlusion_atten_db and 1-pole LPF at occlusion_lpf_hz.",
    ),
    ParamSpec(
        key="occlusion_lpf_hz", group="Source", label="Occlusion LPF Cutoff", unit="Hz",
        kind="float", default=1500.0, min=300.0, max=8000.0,
        description="Low-pass filter cutoff applied when the direct line of sight is occluded.",
        math_note="1-pole LPF at occlusion_lpf_hz (default 1500 Hz).",
    ),
    ParamSpec(
        key="occlusion_atten_db", group="Source", label="Occlusion Attenuation", unit="dB",
        kind="float", default=-6.0, min=-24.0, max=0.0,
        description="Broadband attenuation applied when line of sight is fully blocked.",
        math_note="g_occ = 10 ** (occlusion_atten_db / 20) (default -6 dB).",
    ),
    ParamSpec(
        key="diffraction_enabled", group="Source", label="Fresnel Diffraction Smoothing", unit="",
        kind="bool", default=False,
        description="Smooth occlusion transitions around occluder edges using the Fresnel number.",
        math_note="N_F = 2 * (d_detour - d_direct) / lambda; smooth transition across shadow boundary.",
    ),
    ParamSpec(
        key="velocity_mod_enabled", group="Source", label="Velocity Brightness/Wet Mod", unit="",
        kind="bool", default=False,
        description="Optional velocity-driven brightness and room-wet modulation (off by default).",
        math_note="Modulates air cutoff and wet send linearly with source speed ||dp/dt||.",
    ),
    ParamSpec(
        key="velocity_bright_hz_per_ms", group="Source", label="Velocity Brightness Slope", unit="Hz/(m/s)",
        kind="float", default=400.0, min=0.0, max=2000.0,
        description="High-frequency brightness shift per m/s of source speed when velocity_mod_enabled is on.",
        math_note="delta_fc = speed_m_s * velocity_bright_hz_per_ms.",
    ),
    ParamSpec(
        key="velocity_wet_per_ms", group="Source", label="Velocity Wet Slope", unit="1/(m/s)",
        kind="float", default=0.03, min=0.0, max=0.2,
        description="Additional room wet send per m/s of source speed when velocity_mod_enabled is on.",
        math_note="delta_wet = speed_m_s * velocity_wet_per_ms (clamped to [0, 1]).",
    ),

    # ---- Room ---- #
    ParamSpec(
        key="room_b_enabled", group="Room", label="Virtual Room B Enabled", unit="",
        kind="bool", default=True,
        description="Enable virtual room acoustics (early reflections and late FDN reverb).",
        math_note="Switches Room B early reflection + FDN bus on/off.",
    ),
    ParamSpec(
        key="er_order", group="Room", label="Early Reflection Order", unit="",
        kind="int", default=1, min=0, max=3,
        description="Maximum image-source reflection order for cuboid virtual Room B.",
        math_note="Order 1 = 6 first-order wall images; order 2..3 adds higher-order bounces.",
    ),
    ParamSpec(
        key="er_auto_lod", group="Room", label="ER Auto Level-of-Detail", unit="",
        kind="bool", default=True,
        description="Automatically reduce image-source order when many tracks are active to stay within real-time budget.",
        math_note="<=8 tracks: full order; 9..24: <=2; 25..60: <=1; >60: shared FDN bus.",
    ),
    ParamSpec(
        key="late_enabled", group="Room", label="Late FDN Tail Enabled", unit="",
        kind="bool", default=True,
        description="Enable feedback delay network (FDN) diffuse reverberation tail.",
        math_note="8-line Householder FDN: A = I - 2 u u^T / N, g_i = 10^(-3 m_i / (fs * RT60)).",
    ),
    ParamSpec(
        key="er_late_crossfade_ms", group="Room", label="ER-to-Late Crossfade", unit="ms",
        kind="float", default=70.0, min=30.0, max=120.0,
        description="Transition delay where early reflections crossfade into the diffuse FDN late tail.",
        math_note="Smooth raised-cosine fade around er_late_crossfade_ms (60..80 ms typical).",
    ),
    ParamSpec(
        key="rt60_formula", group="Room", label="RT60 Formula", unit="",
        kind="enum", default="auto",
        choices=("auto", "sabine", "eyring"),
        description="Reverberation time equation (auto uses Eyring when a_mean > 0.2, else Sabine).",
        math_note="Sabine: 0.161 V / (S a); Eyring: 0.161 V / (-S ln(1 - a)).",
    ),
    ParamSpec(
        key="sphere_ray_count", group="Room", label="Sphere Ray Count", unit="",
        kind="int", default=256, min=64, max=1024,
        description="Number of Fibonacci-sphere rays traced for spherical Room B reflections.",
        math_note="Specular reflections d' = d - 2(d.n)n collected within detection radius.",
    ),
    ParamSpec(
        key="wet", group="Room", label="Virtual Room Wet Level", unit="",
        kind="float", default=0.24, min=0.0, max=1.0,
        description="Mix level of virtual Room B reflections and late reverb.",
        math_note="Linear wet return scale in [0, 1].",
    ),

    # ---- Compensation ---- #
    ParamSpec(
        key="roomA_comp_enabled", group="Compensation", label="Real Room A Compensation", unit="",
        kind="bool", default=False,
        description="Enable optional calibrated EQ/delay compensation for the physical listening room.",
        math_note="Applies bounded minimum-phase inverse EQ K_i(w) = target / |H_i(w)|.",
    ),
    ParamSpec(
        key="comp_max_cut_db", group="Compensation", label="Max Room A Cut", unit="dB",
        kind="float", default=6.0, min=0.0, max=12.0,
        description="Maximum attenuation allowed in Room A compensation EQ.",
        math_note="Clamps 20*log10(|K_i(w)|) >= -comp_max_cut_db.",
    ),
    ParamSpec(
        key="comp_max_boost_db", group="Compensation", label="Max Room A Boost", unit="dB",
        kind="float", default=3.0, min=0.0, max=6.0,
        description="Maximum boost allowed in Room A compensation EQ (smaller than cut to avoid null over-drive).",
        math_note="Clamps 20*log10(|K_i(w)|) <= +comp_max_boost_db.",
    ),
    ParamSpec(
        key="comp_eq_fir_taps", group="Compensation", label="Correction EQ FIR Taps", unit="",
        kind="enum", default=256,
        choices=(128, 256, 512),
        description="Minimum-phase FIR tap length for per-speaker Room A correction EQ.",
        math_note="Causal minimum-phase FIR derived via real cepstrum of bounded |K_i(w)|.",
    ),
    ParamSpec(
        key="comp_eq_f_lo_hz", group="Compensation", label="Correction EQ Low Limit", unit="Hz",
        kind="float", default=40.0, min=20.0, max=500.0,
        description="Lower frequency bound for Room A correction EQ (tapers smoothly to 0 dB below).",
        math_note="Avoids over-driving subsonic speaker roll-off.",
    ),
    ParamSpec(
        key="comp_eq_f_hi_hz", group="Compensation", label="Correction EQ High Limit", unit="Hz",
        kind="float", default=12000.0, min=1000.0, max=20000.0,
        description="Upper frequency bound for Room A correction EQ (tapers smoothly to 0 dB above).",
        math_note="Avoids chasing narrow high-frequency comb notches.",
    ),
    ParamSpec(
        key="comp_smooth_oct_denom", group="Compensation", label="EQ Smoothing (1/N Oct)", unit="",
        kind="enum", default=6,
        choices=(3, 6, 12),
        description="Fractional-octave smoothing denominator for measured magnitude response (default 1/6 oct).",
        math_note="Power average over [f * 2^(-1/(2N)), f * 2^(+1/(2N))].",
    ),
    ParamSpec(
        key="sweep_duration_s", group="Compensation", label="Test Sweep Duration", unit="s",
        kind="float", default=2.0, min=0.5, max=10.0,
        description="Duration of exponential sine sweep used for speaker/room impulse measurement.",
        math_note="x(t) = sin(K (e^(t/L) - 1)), K = w1 T / ln(w2/w1), L = T / ln(w2/w1).",
    ),
    ParamSpec(
        key="sweep_f1_hz", group="Compensation", label="Sweep Start Freq", unit="Hz",
        kind="float", default=20.0, min=10.0, max=200.0,
        description="Start frequency f1 of the exponential sine sweep.",
        math_note="w1 = 2 * pi * sweep_f1_hz.",
    ),
    ParamSpec(
        key="sweep_f2_hz", group="Compensation", label="Sweep End Freq", unit="Hz",
        kind="float", default=20000.0, min=2000.0, max=22000.0,
        description="End frequency f2 of the exponential sine sweep.",
        math_note="w2 = 2 * pi * sweep_f2_hz.",
    ),

    # ---- Bass ---- #
    ParamSpec(
        key="bass_mgmt_enabled", group="Bass", label="LR4 Bass Management", unit="",
        kind="bool", default=True,
        description="Route bass below xover_hz from speakers marked 'small' into the subwoofer/LFE channel.",
        math_note="4th-order Linkwitz-Riley HPF on small mains + LPF summed to LFE.",
    ),
    ParamSpec(
        key="xover_hz", group="Bass", label="Bass Crossover Frequency", unit="Hz",
        kind="float", default=80.0, min=40.0, max=200.0,
        description="Linkwitz-Riley 4th-order bass-management crossover frequency.",
        math_note="LR4 = cascaded 2nd-order Butterworth HPF/LPF; |H_LP + H_HP| = 1 (flat sum).",
    ),
    ParamSpec(
        key="lfe_gain_db", group="Bass", label="LFE Send Gain", unit="dB",
        kind="float", default=-15.0, min=-30.0, max=0.0,
        description="Subwoofer / LFE channel send level (replaces fixed v1 0.18 multiplier).",
        math_note="g_lfe = 10 ** (lfe_gain_db / 20) (-15 dB ≈ 0.1778).",
    ),

    # ---- Output ---- #
    ParamSpec(
        key="limiter_enabled", group="Output", label="True-Peak Limiter Enabled", unit="",
        kind="bool", default=True,
        description="Enable look-ahead 4x true-peak master limiter on v3 offline exports.",
        math_note="Multi-channel linked look-ahead gain reduction preserving spatial balance.",
    ),
    ParamSpec(
        key="limiter_ceiling_dbtp", group="Output", label="True-Peak Limiter Ceiling", unit="dBTP",
        kind="float", default=-1.0, min=-6.0, max=0.0,
        description="Maximum output ceiling for the master look-ahead true-peak limiter.",
        math_note="ceiling_lin = 10 ** (limiter_ceiling_dbtp / 20).",
    ),
    ParamSpec(
        key="limiter_lookahead_ms", group="Output", label="Limiter Look-ahead", unit="ms",
        kind="float", default=5.0, min=1.0, max=20.0,
        description="Look-ahead window for transparent gain reduction on output peaks.",
        math_note="N_la = round(limiter_lookahead_ms * fs / 1000).",
    ),
    ParamSpec(
        key="downmix_height_db", group="Output", label="7.1.4->5.1 Height Fold", unit="dB",
        kind="float", default=-3.0, min=-12.0, max=0.0,
        description="Gain applied to 7.1.4 height channels when downmixing to 5.1 surround.",
        math_note="g_h = 10 ** (downmix_height_db / 20) (-3 dB = 0.7079).",
    ),
    ParamSpec(
        key="export_room_free", group="Output", label="Room-Free Dry Export", unit="",
        kind="bool", default=False,
        description="Bypass virtual Room B reflections and FDN tail during offline export.",
        math_note="Sets room_b_enabled=False and wet=0 on the offline render scene copy.",
    ),

    # ---- Head ---- #
    ParamSpec(
        key="head_tracking", group="Head", label="Head Tracking Source", unit="",
        kind="enum", default="off",
        choices=("off", "manual", "osc", "camera"),
        description="Source of live listener head-orientation updates.",
        math_note="Applies p_head = q_head^-1 * (p_world - L).",
    ),
    ParamSpec(
        key="head_smooth_hz", group="Head", label="Head Orientation Smoothing", unit="Hz",
        kind="float", default=4.0, min=0.5, max=20.0,
        description="Cutoff frequency for smoothing listener head-orientation quaternion updates.",
        math_note="alpha = 1 - exp(-2*pi*f_c*dt); SLERP(q_cur, q_target, alpha).",
    ),
    ParamSpec(
        key="head_smooth_mode", group="Head", label="Head Smoother Filter", unit="",
        kind="enum", default="one_pole",
        choices=("one_pole", "one_euro"),
        description="Quaternion smoothing filter: fixed one-pole SLERP or velocity-adaptive One-Euro SLERP.",
        math_note="one_euro: f_c = head_smooth_hz + beta * |dOmega/dt|.",
    ),
    ParamSpec(
        key="head_one_euro_beta", group="Head", label="One-Euro Speed Beta", unit="",
        kind="float", default=0.05, min=0.0, max=0.5,
        description="Velocity sensitivity beta for adaptive One-Euro head orientation smoothing.",
        math_note="Higher beta reduces lag during fast head turns while staying smooth at rest.",
    ),
    ParamSpec(
        key="head_osc_port", group="Head", label="Head OSC UDP Port", unit="",
        kind="int", default=9000, min=1024, max=65535,
        description="Local UDP port listening for OSC head-tracking messages (/head/ypr, /head/quat, /head/pos).",
        math_note="Standard OSC 1.0 UDP packets parsed lock-free into quaternion target.",
    ),
    ParamSpec(
        key="listener_control_hz", group="Head", label="Listener Control Rate", unit="Hz",
        kind="float", default=100.0, min=20.0, max=200.0,
        description="Control-rate update frequency for recomputing speaker delays, gains, and VBAP on listener translation.",
        math_note="dt_ctrl = 1 / listener_control_hz (~10 ms at 100 Hz) with block smoothing.",
    ),
    ParamSpec(
        key="hoa_internal_enabled", group="Head", label="3rd-Order HOA Bus (16-ch)", unit="",
        kind="bool", default=False,
        description="Encode sources into an internal 3rd-order (16-ch) AmbiX bus for single-matrix rotation and flexible decoding.",
        math_note="B = Y_3^T X (16 x frames); rotate B' = R_SH3(q_head^-1) B; decode Y = D B'.",
    ),
    ParamSpec(
        key="wfs_enabled", group="Head", label="Experimental WFS Mode", unit="",
        kind="bool", default=False,
        description="Experimental 2.5D Wave Field Synthesis mode for large uniform linear/circular speaker arrays.",
        math_note="Valid below spatial aliasing f_alias = c / (2 * dx); +3 dB/oct pre-filter.",
    ),
    ParamSpec(
        key="wfs_ref_line_m", group="Head", label="WFS Reference Distance", unit="m",
        kind="float", default=2.0, min=0.5, max=5.0,
        description="Reference listening distance d_ref for 2.5D Wave Field Synthesis amplitude weighting.",
        math_note="w_i = sqrt(d_ref / (d_ref + r_i)) * cos(phi_i) / sqrt(r_i).",
    ),
    # ---- Desk Quad (Altec VS4121 front + Casio CTK-2500 rear), plan sections 3, 12, 13 ---- #
    ParamSpec(
        key="dq_front_spacing_cm", group="Desk Quad", label="Altec Spacing", unit="cm",
        kind="float", default=66.0, min=20.0, max=300.0,
        description="Distance between the two Altec satellites, centre to centre (preset Custom; Rectangle and Wide Front derive it).",
        math_note="S_f = 2 * d_f * tan(theta_f); Rectangle sets S_f = S_c.",
    ),
    ParamSpec(
        key="dq_front_distance_cm", group="Desk Quad", label="Altec Distance Ahead", unit="cm",
        kind="float", default=70.0, min=20.0, max=300.0,
        description="Distance from the head to the line joining the Altec satellites (preset Custom).",
        math_note="Front speakers at y = +d_f; front azimuth = atan((S_f / 2) / d_f).",
    ),
    ParamSpec(
        key="dq_front_height_cm", group="Desk Quad", label="Altec Driver Height", unit="cm",
        kind="float", default=105.0, min=30.0, max=200.0,
        description="Height of the Altec satellite drivers above the floor.",
        math_note="z_front = height - ear_height (relative to the ears).",
    ),
    ParamSpec(
        key="dq_rear_spacing_cm", group="Desk Quad", label="Casio Speaker Spacing", unit="cm",
        kind="float", default=66.0, min=20.0, max=200.0,
        description="Casio CTK-2500 speaker grille centre to grille centre (estimated from the 94.6 cm body; measure it).",
        math_note="Rear speakers at x = +-S_c / 2.",
    ),
    ParamSpec(
        key="dq_rear_distance_cm", group="Desk Quad", label="Casio Distance Behind", unit="cm",
        kind="float", default=70.0, min=20.0, max=300.0,
        description="Distance from the head back to the line joining the two Casio grilles.",
        math_note="Rear speakers at y = -d_r; rear azimuth = 180 - atan((S_c / 2) / d_r).",
    ),
    ParamSpec(
        key="dq_rear_height_cm", group="Desk Quad", label="Casio Grille Height", unit="cm",
        kind="float", default=90.0, min=30.0, max=200.0,
        description="Height of the Casio speaker grilles above the floor.",
        math_note="z_rear = height - ear_height (relative to the ears).",
    ),
    ParamSpec(
        key="dq_ear_height_cm", group="Desk Quad", label="Ear Height", unit="cm",
        kind="float", default=115.0, min=80.0, max=200.0,
        description="Seated ear height above the floor (origin of the layout frame).",
        math_note="All speaker z values are speaker height minus ear height.",
    ),
    ParamSpec(
        key="dq_altec_cable_cm", group="Desk Quad", label="Altec Cable Length", unit="cm",
        kind="float", default=0.0, min=0.0, max=1000.0,
        description="Altec satellite cable length (0 = unknown). Used only for a spacing warning.",
        math_note="Warn if S_f > cable length.",
    ),
    ParamSpec(
        key="casio_orientation", group="Desk Quad", label="Casio Orientation", unit="",
        kind="enum", default="back_panel_to_listener",
        choices=("back_panel_to_listener", "keys_to_listener"),
        description="Which side of the Casio faces you. Keys toward you puts its left speaker on your right, so the rear channels are swapped by the output router.",
        math_note="back_panel_to_listener: columns (0,1,2,3); keys_to_listener: (0,1,3,2).",
    ),
    ParamSpec(
        key="casio_spacing_measured", group="Desk Quad", label="Casio Spacing Measured", unit="",
        kind="bool", default=False,
        description="Tick once the Casio speaker spacing has been measured with a tape; clears the estimate warning.",
        math_note="Warning casio_spacing_unmeasured shows while false.",
    ),
    ParamSpec(
        key="quad_level_common_db", group="Desk Quad", label="Level: Common", unit="dB",
        kind="float", default=0.0, min=-60.0, max=0.0,
        description="Level slider that moves both pairs (Altec and Casio) together.",
        math_note="front_db = common + altec; rear_db = common + ctk; gain = 10^(dB/20).",
    ),
    ParamSpec(
        key="quad_level_altec_db", group="Desk Quad", label="Level: Altec only", unit="dB",
        kind="float", default=-4.8, min=-40.0, max=0.0,
        description="Level trim of the front (Altec) pair and its bass only. Start -4.8 dB = 10*log10(6 W / 2 W), an estimate; set by ear and an SPL app.",
        math_note="front_db = common + altec. Never above 0 dB: lower the stronger pair instead of boosting the Casio.",
    ),
    ParamSpec(
        key="quad_level_ctk_db", group="Desk Quad", label="Level: CTK (Casio) only", unit="dB",
        kind="float", default=0.0, min=-40.0, max=0.0,
        description="Level trim of the rear (Casio CTK) pair only.",
        math_note="rear_db = common + ctk. At 0 dB the rear gain is exactly 1.0.",
    ),
    ParamSpec(
        key="quad_xover_hz", group="Desk Quad", label="Casio Bass Fold Crossover", unit="Hz",
        kind="float", default=160.0, min=80.0, max=200.0,
        description="Crossover of the desk quad bass fold: the Casio pair keeps what is above it, the bass below it is added to the Altec pair at -3 dB each. Plan range 150 - 180 Hz.",
        math_note="LR4 split of the small speakers at this frequency (separate from the 7.1.4 xover_hz; same 200 Hz ceiling, because render_quad_bed hands it to the bass processor through xover_hz).",
    ),
    ParamSpec(
        key="quad_rear_ambience_db", group="Desk Quad", label="Rear Ambience (plain tracks)", unit="dB",
        kind="float", default=-24.0, min=-24.0, max=0.0,
        description="Tracks that are not placed in 3D normally play on the front pair only. Raise this to send a copy of their left / right signal to the rear pair (RL / RR) at this level. -24 dB (the minimum) is OFF: the rear pair then gets nothing from plain tracks.",
        math_note="rear gain = 10^(dB/20) on RL (from the track's left) and RR (from its right); off at -24 dB or lower, so the default output is identical to Phase D2a. Read once per block, the renderer smooths the change. Not part of the renderer signature (changing it never rebuilds the renderer).",
    ),
    # ---- Desk Hex (6 full-range speakers on 5.1 jacks), docs/HEX_PLAN.md ---- #
    ParamSpec(
        key="dh_radius_m", group="Desk Hex", label="Hex Radius", unit="m",
        kind="float", default=1.0, min=0.4, max=4.0,
        description="Distance from the listener head to each of the six Desk Hex speakers (ears and tweeters level).",
        math_note="Speaker i sits at (r * sin(az_i), r * cos(az_i), 0) for az in (-30, +30, -90, +90, -150, +150) deg.",
    ),
    ParamSpec(
        key="dh_level_common_db", group="Desk Hex", label="Level: Common (all 6)", unit="dB",
        kind="float", default=0.0, min=-60.0, max=0.0,
        description="Master level trim moving all three Desk Hex pairs (Front, Side, Rear) together.",
        math_note="group_db = common + pair_trim; linear gain = 10^(group_db / 20).",
    ),
    ParamSpec(
        key="dh_level_front_db", group="Desk Hex", label="Level: Front (FL/FR)", unit="dB",
        kind="float", default=0.0, min=-40.0, max=0.0,
        description="Level trim of the Front pair (FL / FR, amp 1) only.",
        math_note="front_db = dh_level_common_db + dh_level_front_db; gain = 10^(front_db / 20).",
    ),
    ParamSpec(
        key="dh_level_side_db", group="Desk Hex", label="Level: Side (SL/SR)", unit="dB",
        kind="float", default=0.0, min=-40.0, max=0.0,
        description="Level trim of the Side pair (SL / SR on Center/LFE jack, amp 2) only.",
        math_note="side_db = dh_level_common_db + dh_level_side_db; gain = 10^(side_db / 20).",
    ),
    ParamSpec(
        key="dh_level_rear_db", group="Desk Hex", label="Level: Rear (RL/RR)", unit="dB",
        kind="float", default=0.0, min=-40.0, max=0.0,
        description="Level trim of the Rear pair (RL / RR, amp 3) only.",
        math_note="rear_db = dh_level_common_db + dh_level_rear_db; gain = 10^(rear_db / 20).",
    ),
    ParamSpec(
        key="dh_rear_ambience_db", group="Desk Hex", label="Side/Rear Ambience (plain tracks)", unit="dB",
        kind="float", default=-24.0, min=-24.0, max=0.0,
        description="Sends a copy of plain (non-3D) tracks' L/R signal to sides (SL/SR) and rears (RL/RR). -24 dB is OFF.",
        math_note="gain = 10^(dB/20) on SL/RL (from L) and SR/RR (from R); off at <= -24 dB.",
    ),
    ParamSpec(
        key="dh_column_map", group="Desk Hex", label="Output Column Map (6ch)", unit="",
        kind="str", default="2,3,0,1,5,4",
        description="Maps logical speakers (FL, FR, SL, SR, RL, RR) to Windows 5.1 output columns 0..5. Default: front = pink jack, side = green, rear = blue. Edit if a jack pair is swapped.",
        math_note="Logical column i is written to physical output column map[i]; must be a permutation of 0..5.",
    ),
    ParamSpec(
        key="dh_level_height_db", group="Desk Hex", label="Level: Heights (TL/TR, USB)", unit="dB",
        kind="float", default=0.0, min=-40.0, max=0.0,
        description="Level trim of the overhead height pair (Altec Lansing VS4121 satellites via AB17X USB Audio).",
        math_note="height_db = dh_level_common_db + dh_level_height_db; gain = 10^(height_db / 20).",
    ),
    ParamSpec(
        key="dh_sub_tap_db", group="Desk Hex", label="Subwoofer Tap -> Altec USB (dB)", unit="dB",
        kind="float", default=-6.0, min=-60.0, max=0.0,
        description="Level of the LR4 bass-sum tap fed ONLY to the Altec Lansing VS4121 floor subwoofer via AB17X USB Audio. -60 dB is OFF.",
        math_note="sub_tap = LP_LR4(mean(FL..RR), dh_sub_xover_hz) * 10^(dh_sub_tap_db / 20); added ONLY to TL/TR USB channels.",
    ),
    ParamSpec(
        key="dh_sub_xover_hz", group="Desk Hex", label="Subwoofer Tap Crossover", unit="Hz",
        kind="float", default=80.0, min=40.0, max=160.0,
        description="LR4 low-pass cutoff for the subwoofer bass-sum tap sent exclusively to the Altec VS4121 USB dongle. The 6 Chandan ear-level speakers stay 100% unfiltered.",
        math_note="Two cascaded 2nd-order Butterworth LPFs (-24 dB/oct, -6 dB at cutoff).",
    ),
    ParamSpec(
        key="dh_height_elev_deg", group="Desk Hex", label="Height Elevation (TL/TR)", unit="deg",
        kind="float", default=45.0, min=15.0, max=75.0,
        description="Elevation angle of the Altec Lansing VS4121 overhead satellites (TL/TR) above the ear-level plane in desk_hex_612.",
        math_note="TL/TR placed at (+/-90 deg azimuth, +dh_height_elev_deg elevation, dh_radius_m distance).",
    ),
    ParamSpec(
        key="dh_height_az_deg", group="Desk Hex", label="Height Speaker Azimuth (±)", unit="deg",
        kind="float", default=90.0, min=15.0, max=150.0,
        description="Left/right azimuth angle of the overhead height pair (TL at -az, TR at +az; 90 deg = sides, 30-45 deg = front-high).",
        math_note="TL placed at (-dh_height_az_deg, +dh_height_elev_deg), TR at (+dh_height_az_deg, +dh_height_elev_deg).",
    ),
    ParamSpec(
        key="dh612_latency_mode", group="Desk Hex", label="6.1.2 Latency Mode", unit="",
        kind="enum", default="aligned", choices=("aligned", "live"),
        description="aligned delays ear speakers (0..5) by D so ears, heights, and sub arrive together; live sets D=0 for lowest recording latency.",
        math_note="aligned: delay_ear = dh612_align_delay_ms; live: delay_ear = 0 ms.",
    ),
    ParamSpec(
        key="dh612_live_heights", group="Desk Hex", label="6.1.2 Live Mode Heights/Sub", unit="",
        kind="enum", default="mute", choices=("mute", "play"),
        description="In live mode (D=0), mute heights/sub (default, avoids late arrival) or leave them playing.",
        math_note="Applied only when dh612_latency_mode == 'live'; mute scales USB feed (ch 6,7) by 0.",
    ),
    ParamSpec(
        key="dh612_align_delay_ms", group="Desk Hex", label="6.1.2 Ear Alignment Delay (D)", unit="ms",
        kind="float", default=0.0, min=0.0, max=150.0,
        description="Extra delay D applied to the 6 Realtek ear speakers in aligned mode to match the USB dongle + ring buffer latency.",
        math_note="delay_samples = round(dh612_align_delay_ms * sr / 1000); applied to ch 0..5 after sub tap and before live monitor.",
    ),
    ParamSpec(
        key="dh_sub_sum_mode", group="Desk Hex", label="Subwoofer Tap Sum Law", unit="",
        kind="enum", default="power", choices=("power", "mean"),
        description="power sums 6 ear channels by 1/sqrt(6) so single-speaker bass is full; mean divides by 6 (legacy v072).",
        math_note="power: sub_in = sum(FL..RR)/sqrt(6); mean: sub_in = sum(FL..RR)/6.",
    ),
    ParamSpec(
        key="dh_sub_polarity", group="Desk Hex", label="Subwoofer Tap Polarity", unit="",
        kind="enum", default="normal", choices=("normal", "invert"),
        description="Polarity of the LR4 sub tap fed to the Altec floor subwoofer (invert if phase cancels with ear speakers at crossover).",
        math_note="Multiplies sub tap by +1 (normal) or -1 (invert).",
    ),
    ParamSpec(
        key="dh_usb_trim_db", group="Desk Hex", label="USB Dongle Path Trim", unit="dB",
        kind="float", default=0.0, min=-24.0, max=6.0,
        description="Overall gain trim applied to the USB dongle stereo output (TL/TR + Sub) to match Altec amplifier gain to Realtek.",
        math_note="usb_out *= 10^(dh_usb_trim_db / 20) prior to the linked 8-channel limiter.",
    ),
    ParamSpec(
        key="dh_sub_align_mode", group="Desk Hex", label="Sub Group-Delay & Phase Align", unit="",
        kind="enum", default="auto", choices=("auto", "off"),
        description="auto aligns the ~5.7 ms LR4 subwoofer group delay and -180 deg crossover phase against the 6 unfiltered Chandan ear speakers and overhead Altec heights; off disables sub delay/phase compensation.",
        math_note="gd_ms = 455 / dh_sub_xover_hz (~5.69 ms @ 80 Hz); delays TL/TR and aligned ear channels by gd_ms and inverts sub polarity so sub + ears sum in phase at fc.",
    ),
    # ---- 6.1.2 Upmix (Phase A2: Pure-Math Real-Time STFT Dome Upmixer) ---- #
    ParamSpec(
        key="upmix_preset", group="6.1.2 Upmix", label="6.1.2 Upmix Mode", unit="",
        kind="enum", default="off",
        choices=("off", "music_dome", "cinema", "wide_concert", "subtle", "mono_dome"),
        description="Real-time STFT Primary-Ambient + Transient/Sustain 6.1.2 dome upmixer for Live PC Audio and plain stereo/mono tracks. 'off' keeps direct v082 behaviour bit-exact.",
        math_note="512-pt sqrt-Hann COLA STFT (256-sample hop, 10.67 ms @ 48 kHz) -> ERB coherence PAE + hexagonal steering + Schroeder all-pass decorrelation + Haas micro-delays.",
    ),
    ParamSpec(
        key="upmix_apply_to_tracks", group="6.1.2 Upmix", label="Upmix Plain Tracks (non-3D)", unit="",
        kind="bool", default=True,
        description="When 6.1.2 Upmix Mode is active, also upmix normal (non-3D) stereo/mono tracks through the dome upmixer instead of playing them only on FL/FR.",
        math_note="Non-3D tracks sum into stereo bus -> Upmixer612 -> 8 logical channels added before group levels, Master FX, LR4SubTap, and EarAlignmentDelay.",
    ),
    ParamSpec(
        key="upmix_vocal_lock", group="6.1.2 Upmix", label="Vocal / Center Lock", unit="",
        kind="float", default=0.75, min=0.0, max=1.0,
        description="Anchors in-phase center vocals and dialogue cleanly to Front L/R (FL/FR) and ducks vocal bleed into the overhead heights (TL/TR).",
        math_note="c_mask = d_mask * phi_pos * (1 - |psi|)^1.4 * vocal_band; height vocal duck = 1 - 0.88 * vocal_lock * c_mask.",
    ),
    ParamSpec(
        key="upmix_surround_wrap", group="6.1.2 Upmix", label="Surround Wrap (SL/SR/RL/RR)", unit="",
        kind="float", default=0.65, min=0.0, max=1.0,
        description="Controls how strongly wide-panned instruments and diffuse ambience wrap around the side (SL/SR) and rear (RL/RR) Chandan ear-level speakers.",
        math_note="Wide-pan steering factor steer_s = 0.75 * wrap * |psi| * d_mask with constant-power front compensation sqrt(1 - steer_s^2).",
    ),
    ParamSpec(
        key="upmix_height_lift", group="6.1.2 Upmix", label="Overhead Height Lift (TL/TR)", unit="",
        kind="float", default=0.50, min=0.0, max=1.0,
        description="Amount of high-passed (>250 Hz), vocal-ducked diffuse ambience and air shimmer sent to the Altec overhead height satellites (TL/TR).",
        math_note="H_ht(f) = height_lift * HPF_250(f) * vocal_duck * (0.55 + 0.45 * air_shelf(f)); <250 Hz stays out of overhead satellites.",
    ),
    ParamSpec(
        key="upmix_ambience", group="6.1.2 Upmix", label="Ambience & Decorrelation", unit="",
        kind="float", default=0.60, min=0.0, max=1.0,
        description="Level of low-coherence diffuse room ambience and Schroeder all-pass decorrelation intensity across SL/SR/RL/RR/TL/TR.",
        math_note="All-pass coefficient g = 0.18 + 0.42 * max(ambience, mono_blend * mono_width) on mutually prime delays (131..281 samples @ 48 kHz).",
    ),
    ParamSpec(
        key="upmix_mono_width", group="6.1.2 Upmix", label="Mono-to-3D Expansion", unit="",
        kind="float", default=0.55, min=0.0, max=1.0,
        description="Controls how much sustained (>140 Hz) harmonic energy from mono sources blooms into the surround ring and overhead canopy while sharp transients stay anchored in FL/FR.",
        math_note="Auto-detects mono via diff/sum power; separates transient vs sustain via dual-EMA spectral flux and expands sustain through decorrelated all-pass filters.",
    ),
    ParamSpec(
        key="upmix_haas_ms", group="6.1.2 Upmix", label="Haas Precedence Delay", unit="ms",
        kind="float", default=10.0, min=0.0, max=25.0,
        description="Psychoacoustic Haas precedence micro-delay applied to side, rear, and height feeds (0 ms on FL/FR) so front localization stays crisp and spacious.",
        math_note="Per-channel delay = upmix_haas_ms * w_ch with w = (0, 0, 0.42, 0.47, 0.92, 1.00, 0.68, 0.77) for FL..TR.",
    ),
    ParamSpec(
        key="upmix_room_er", group="6.1.2 Upmix", label="Hall / Ceiling Early Refl", unit="",
        kind="float", default=0.28, min=0.0, max=1.0,
        description="6-tap directional Cinema/Hall early-reflection canopy (14-37 ms band-limited 280 Hz..4.5 kHz wall & ceiling reflections) adding spaciousness even on bone-dry studio mixes.",
        math_note="6 mutually prime taps (14..37 ms) band-limited 280 Hz..4.5 kHz routed to SL, SR, RL, RR, TL, TR.",
    ),
    # ---- 6.1.2 Hybrid AI (Phase B: Multi-Model AI Conductor + Live Causal Stems) ---- #
    ParamSpec(key="ai_mode", group="6.1.2 Hybrid AI", label="Layer 2 AI Mode", unit="", kind="enum", default="off", choices=("off", "conductor_0ms", "hybrid_2stem", "hybrid_4stem"), description="Layer 2 Hybrid AI mode: off, conductor_0ms (0 ms Silero VAD + Semantic Scene), hybrid_2stem (Vocal/Music), hybrid_4stem (Vocals/Drums/Bass/Other).", math_note="conductor_0ms adds 0 samples latency; hybrid_2stem/4stem run in BELOW_NORMAL child process via SharedMemory SPSC rings."),
    ParamSpec(key="ai_conductor_strength", group="6.1.2 Hybrid AI", label="AI Conductor Strength", unit="", kind="float", default=0.70, min=0.0, max=1.0, description="Overall strength of 0 ms adaptive scene conducting.", math_note="Scales asymmetric attack/release modulation deltas on Upmixer612."),
    ParamSpec(key="ai_semantic_height", group="6.1.2 Hybrid AI", label="Semantic Sky Height Boost", unit="", kind="float", default=0.65, min=0.0, max=1.0, description="How strongly sky/overhead acoustic scenes lift energy into Altec TL/TR heights.", math_note="height_delta += ai_semantic_height * sky_prob * 0.28."),
    ParamSpec(key="ai_semantic_sub", group="6.1.2 Hybrid AI", label="Semantic Sub Impact", unit="", kind="float", default=0.50, min=0.0, max=1.0, description="Dynamic .1 subwoofer impact boost during explosions and deep bass drops.", math_note="Adds up to +3.0 dB dynamic sub boost."),
    ParamSpec(key="ai_blend", group="6.1.2 Hybrid AI", label="AI Stem Separation Blend", unit="", kind="float", default=1.0, min=0.0, max=1.0, description="Wet/dry blend between Layer 2 separated stems (1.0) and Layer 1 math upmix (0.0).", math_note="Crossfade applied after PDC alignment."),
    ParamSpec(key="ai_vocal_gain_db", group="6.1.2 Hybrid AI", label="AI Vocal / Dialogue Level", unit="dB", kind="float", default=0.0, min=-24.0, max=6.0, description="Independent gain trim for separated Vocal/Dialogue stem.", math_note="vocal_stem *= 10^(ai_vocal_gain_db / 20)."),
    ParamSpec(key="ai_vocal_elev_deg", group="6.1.2 Hybrid AI", label="AI Vocal Elevation", unit="deg", kind="float", default=5.0, min=-10.0, max=45.0, description="Vertical elevation angle of separated Vocal/Dialogue 3D object.", math_note="Routed as discrete 3D object through LiveSpeakerRenderer."),
    ParamSpec(key="ai_vocal_az_deg", group="6.1.2 Hybrid AI", label="AI Vocal Azimuth", unit="deg", kind="float", default=0.0, min=-180.0, max=180.0, description="Horizontal azimuth of separated Vocal/Dialogue 3D object (0 deg = screen center).", math_note="Interactive with 3D Stage AI VOCAL marker."),
    ParamSpec(key="ai_dialogue_dereverb", group="6.1.2 Hybrid AI", label="Dialogue Dereverb (Model 4)", unit="", kind="float", default=0.0, min=0.0, max=1.0, description="Optional Model 4 vocal dereverb/denoiser on isolated mono vocal stem.", math_note="Auto-shed first when worker RTF > 0.80."),
    ParamSpec(key="ai_music_wrap_boost", group="6.1.2 Hybrid AI", label="Music-Only Dome Boost", unit="", kind="float", default=0.14, min=0.0, max=0.50, description="Extra hexagonal surround wrap & height lift applied to vocal-free Music stem.", math_note="Safe because vocals are separated out."),
    ParamSpec(key="ai_bass_sub_boost_db", group="6.1.2 Hybrid AI", label="AI Bass -> .1 Sub Boost", unit="dB", kind="float", default=2.0, min=-6.0, max=6.0, description="Extra .1 subwoofer drive for isolated Bass stem in 4-stem mode.", math_note="Feeds LR4SubTap coherently."),
    ParamSpec(key="ai_drum_punch", group="6.1.2 Hybrid AI", label="AI Drum Front/Side Punch", unit="", kind="float", default=0.65, min=0.0, max=1.0, description="Keeps isolated Drums tight and punchy across FL/FR/SL/SR in 4-stem mode.", math_note="Controls direct-to-dome ratio for Drum stem."),
    ParamSpec(key="ai_immersive_360", group="6.1.2 Hybrid AI", label="360° Active Matrix & 3D Objects", unit="", kind="float", default=0.75, min=0.0, max=1.0, description="Phase C1+C2 360° Active Matrix rear steering + ITD/ILD Kalman 3D Object VBAP + YAMNet Semantic Sky canopy.", math_note="Steers rear-encoded and moving 3D objects across FL/FR/SL/SR/RL/RR/TL/TR."),
    ParamSpec(key="ai_binaural_decode", group="6.1.2 Hybrid AI", label="Binaural 3D Decode (YouTube 3D)", unit="", kind="bool", default=False, description="HRTF Pinna front/back & elevation decoder for headphone-binaural 3D demos (e.g. 360° walks, circling storms, fly-bys).", math_note="Uses 2-5 kHz presence vs 6.5-10 kHz pinna cues + ITD/ILD to project binaural demos onto physical 6.1.2 speakers."),
    ParamSpec(key="ai_rear_focus", group="6.1.2 Hybrid AI", label="Rear Pair Precision (RL/RR)", unit="", kind="float", default=0.70, min=0.0, max=1.0, description="Controls 24-direction KEMAR rear-hemisphere sensitivity, RL/RR VBAP precision, and front-plane cancellation when sounds move behind you.", math_note="Fuses Active Matrix L-R, concha scoop, mid-ICC drop, and angular momentum."),
    ParamSpec(key="ai_height_focus", group="6.1.2 Hybrid AI", label="Height Precision (TL/TR)", unit="", kind="float", default=0.75, min=0.0, max=1.0, description="Controls Blauert 8 kHz pinna elevation detection, YAMNet sky lift, stereo TL<->TR ceiling panning, and ear-plane vertical relief.", math_note="Lifts overhead sound into silky 320 Hz-9.5 kHz TL/TR canopy with -3.5 dB ear relief."),
    ParamSpec(key="ai_lfe_subharm", group="6.1.2 Hybrid AI", label="Cinema .1 Sub-Harmonic LFE (M6)", unit="", kind="float", default=0.40, min=0.0, max=1.0, description="Model 6 phase-locked 28-65 Hz psychoacoustic sub-harmonic synthesizer gated by YAMNet Explosion/Thunder/Sub Impact (speech-safe).", math_note="Generates /2 sub-octave sine from 55-125 Hz fundamental into Altec .1 LFE."),
    ParamSpec(key="ai_room_fdn", group="6.1.2 Hybrid AI", label="Adaptive 8ch FDN Room (M7)", unit="", kind="float", default=0.25, min=0.0, max=1.0, description="Model 7 scene-adaptive 8-channel 6.1.2 Householder FDN virtual cinema room morphing RT60 live between Studio, Cinema, Concert Hall & Sky Dome.", math_note="8 prime-delay lines mapped 1-to-1 to FL..TR with speech ducking."),
    ParamSpec(key="ai_auto_lufs", group="6.1.2 Hybrid AI", label="Auto-LUFS Live PC Leveller (-16 dB)", unit="", kind="bool", default=False, description="Silence-gated (-50 dBFS) EBU R128-style automatic loudness leveller keeping quiet YouTube videos in the optimal AI/6.1.2 dynamic sweet spot.", math_note="Clamped -6..+14 dB smooth trim with 0.92 peak ceiling."),
    # ---- Speaker Test (Desk Quad Phase B, plan section 8) ---- #
    ParamSpec(
        key="spk_test_level_dbfs", group="Speaker Test", label="Test Level (RMS)", unit="dBFS",
        kind="float", default=-20.0, min=-60.0, max=-6.0,
        description="RMS level of every speaker test signal (noise, beeps, tones). Clicks peak 12 dB above it. Start low: the Casio speakers are only 2 W.",
        math_note="gain = 10^(level/20) on a unit-RMS signal; capped so the peak never exceeds 0.99 full scale.",
    ),
    ParamSpec(
        key="spk_test_noise_lo_hz", group="Speaker Test", label="Test Noise Low Edge", unit="Hz",
        kind="float", default=200.0, min=50.0, max=2000.0,
        description="Lower band edge of the pink test noise (the Casio cannot reproduce bass).",
        math_note="|X(f)| = f^-1/2 for lo <= f <= hi, else 0 (pink, 3 dB per octave down), random phase.",
    ),
    ParamSpec(
        key="spk_test_noise_hi_hz", group="Speaker Test", label="Test Noise High Edge", unit="Hz",
        kind="float", default=8000.0, min=2000.0, max=16000.0,
        description="Upper band edge of the pink test noise.",
        math_note="Same spectrum as the low edge; the band is cut exactly in the frequency domain.",
    ),
    ParamSpec(
        key="spk_test_circle_period_s", group="Speaker Test", label="Circle Lap Time", unit="s",
        kind="float", default=12.0, min=4.0, max=60.0,
        description="Time for the moving test source (T7) to go once around the head.",
        math_note="azimuth(t) = 360 deg * t / period, panned in pairs between neighbouring speakers with a constant-power law.",
    ),
    # ---- Speaker Probe (Desk Quad Phase E, tools/speaker_probe.py, plan section 7) ---- #
    ParamSpec(
        key="spk_probe_level_dbfs", group="Speaker Probe", label="Probe Level (RMS)", unit="dBFS",
        kind="float", default=-20.0, min=-60.0, max=-6.0,
        description="RMS level of the probe sweeps and of the probe noise. Start low: the Casio speakers are only 2 W. Raise it if the phone recording is noisy.",
        math_note="gain = 10^(level/20) on a unit-RMS signal; capped so the peak never exceeds 0.99 full scale.",
    ),
    ParamSpec(
        key="spk_probe_rounds", group="Speaker Probe", label="Probe Rounds", unit="",
        kind="int", default=8, min=3, max=20,
        description="How many times the sweep visits FL, FR, RL, RR in turn (delay probe). More rounds average out room noise and let the tool remove the phone's clock drift.",
        math_note="Train length = 4 * rounds sweeps; the error of a speaker's delay falls about as 1 / sqrt(rounds).",
    ),
    ParamSpec(
        key="spk_probe_period_s", group="Speaker Probe", label="Probe Click Gap", unit="s",
        kind="float", default=1.0, min=0.5, max=2.0,
        description="Time between two sweeps in the delay probe (different speakers, one after the other). The analysis must use the same value.",
        math_note="Sweep n of the train is played at 1.4 s + n * period on speaker (n mod 4); phone clock offset cancels because only differences between speakers are used.",
    ),
    ParamSpec(
        key="spk_probe_sweep_lo_hz", group="Speaker Probe", label="Probe Sweep Start", unit="Hz",
        kind="float", default=600.0, min=200.0, max=2000.0,
        description="Start frequency of the probe sweep (the Casio cannot reproduce bass).",
        math_note="Linear chirp f(t) = lo + (hi - lo) * t / T, Hann window, matched filter in the analysis.",
    ),
    ParamSpec(
        key="spk_probe_sweep_hi_hz", group="Speaker Probe", label="Probe Sweep End", unit="Hz",
        kind="float", default=8000.0, min=2000.0, max=16000.0,
        description="End frequency of the probe sweep.",
        math_note="Time resolution of the matched filter is about 1 / (hi - lo) = 0.14 ms at the defaults; the peak is interpolated to a small fraction of a sample.",
    ),
    ParamSpec(
        key="spk_probe_sweep_ms", group="Speaker Probe", label="Probe Sweep Length", unit="ms",
        kind="float", default=20.0, min=5.0, max=100.0,
        description="Length of one probe sweep. Longer sweeps carry more energy and survive a noisy room better.",
        math_note="Matched-filter gain = 10 log10(T * (hi - lo)) dB over a single click of the same peak level.",
    ),
    ParamSpec(
        key="spk_probe_level_hold_s", group="Speaker Probe", label="Probe Noise Hold", unit="s",
        kind="float", default=4.0, min=2.0, max=10.0,
        description="Seconds of pink noise per speaker in the level probe. The first and last 0.4 s of each are not measured.",
        math_note="Level = 10 log10(mean(x^2)) of the band-passed recording inside the held part, noise floor subtracted in power.",
    ),
    ParamSpec(
        key="spk_probe_level_passes", group="Speaker Probe", label="Probe Noise Passes", unit="",
        kind="int", default=2, min=1, max=5,
        description="How many times the level probe visits FL, FR, RL, RR in turn; the levels are averaged.",
        math_note="Mean of the per-pass levels in dB.",
    ),
)

PARAM_BY_KEY = {spec.key: spec for spec in PARAM_REGISTRY}
GROUPS = tuple(dict.fromkeys(spec.group for spec in PARAM_REGISTRY))


def default_params():
    """Return a fresh dict mapping every registered parameter key to its default."""
    return {spec.key: spec.default for spec in PARAM_REGISTRY}


def validate_param(key, value, strict=False):
    """Validate and coerce a single parameter value by key."""
    if key not in PARAM_BY_KEY:
        if strict:
            raise KeyError(f"Unknown spatial parameter: {key!r}")
        return value
    return PARAM_BY_KEY[key].validate(value, strict=strict)


def schema_by_group():
    """Return dict `{group_name: [ParamSpec, ...]}` preserving registry order."""
    out = {g: [] for g in GROUPS}
    for spec in PARAM_REGISTRY:
        out[spec.group].append(spec)
    return out


class ParameterSet:
    """Validated container of all spatial audio settings backed by `PARAM_REGISTRY`."""

    def __init__(self, initial=None):
        self._values = default_params()
        if initial:
            self.from_dict(initial)

    def get(self, key, default=None):
        return self._values.get(key, default)

    def set(self, key, value, strict=False):
        if key not in PARAM_BY_KEY:
            if strict:
                raise KeyError(f"Unknown spatial parameter: {key!r}")
            return None
        clean = PARAM_BY_KEY[key].validate(value, strict=strict)
        self._values[key] = clean
        return clean

    def __getitem__(self, key):
        return self._values[key]

    def __setitem__(self, key, value):
        self.set(key, value, strict=False)

    def __contains__(self, key):
        return key in self._values

    def update(self, mapping, strict=False):
        if not isinstance(mapping, dict):
            return
        for k, v in mapping.items():
            if k in PARAM_BY_KEY or strict:
                self.set(k, v, strict=strict)

    def reset(self):
        self._values = default_params()

    def to_dict(self):
        return dict(self._values)

    def from_dict(self, d, strict=False):
        self._values = default_params()
        if isinstance(d, dict):
            self.update(d, strict=strict)
        return self

    def clone(self):
        return ParameterSet(self._values)

    def diff_from_defaults(self):
        """Return only parameters whose value differs from the registry default."""
        return {
            spec.key: self._values[spec.key]
            for spec in PARAM_REGISTRY
            if self._values[spec.key] != spec.default
        }
