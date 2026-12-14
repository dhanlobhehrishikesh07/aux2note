"""
spatial_binaural.py  (Aux2Note Spatial Audio v3 — Phase 4)

Headphone binaural rendering (model + optional SOFA HRTF datasets) and true
two-speaker frequency-domain regularised crosstalk cancellation (XTC).

Core components (Guide Phase 4):
  1. Minimum-phase + pure-ITD HRIR decomposition (`to_minimum_phase`,
     `estimate_itd_samples`, `decompose_hrir_pair`, `apply_fractional_itd_to_hrir`):
     Splits every measured HRIR pair into minimum-phase filters + signed pure ITD
     so spherical interpolation never smears interaural timing.
  2. `HRTFDataset` + `load_sofa` / `save_sofa_hdf5` / `build_model_hrtf_dataset`:
     Loads standard AES69 SOFA (HDF5/NetCDF4 via `h5py`) or `.npz` HRIR tables,
     resamples automatically if SOFA rate != engine rate, and interpolates any
     direction using positive barycentric weights across the 3 nearest measured
     directions on S^2.
  3. Uniform Partitioned FFT Convolution (`PartitionedConvolver`,
     `BatchedBinauralConvolver`):
     Engine-block-sized uniform partitions (overlap-save with FDL), summing all
     K sources in the frequency domain so 100 tracks with 256-tap HRIRs require
     only 2 inverse FFTs per block (< 1 ms at 48 kHz / block 256).
  4. True 2-Speaker Crosstalk Cancellation (`design_xtc_filters`,
     `CrosstalkCanceller`):
     Builds the 2x2 acoustic transfer matrix from real speaker & ear positions
     `C_ij(w) = (r_ref / r_ij) * exp(-j w (r_ij - r_min) / c) * S_ij(w)`,
     computes Tikhonov-regularised inverse `H(w) = C^H (C C^H + beta(w) I)^-1`
     with raised `beta(w)` below 200 Hz and above 8 kHz, and converts to a causal
     256-tap Hann-windowed FIR (inherently stable, all poles at z = 0).

Coordinate frame:
    World / Listener frame (+X right, +Y front, +Z up; metres, seconds, degrees).
    Ears sit at (-a, 0, 0) [Left] and (+a, 0, 0) [Right] in listener-local frame,
    with a = 0.0875 m (default head radius).
    Positive ITD means sound arrives at the RIGHT ear earlier (source on +X side).
"""

from dataclasses import dataclass
import math
import os

import numpy as np
from scipy.signal import resample_poly
from scipy.spatial import ConvexHull, QhullError

import spatial_math as sm
from spatial_params import ParameterSet
from spatial_scene import ListenerSpec

DEFAULT_HEAD_RADIUS_M = sm.DEFAULT_HEAD_RADIUS_M
DEFAULT_XTC_TAPS = 256


# --------------------------------------------------------------------------- #
# 1. Minimum-Phase + Pure-ITD HRIR Decomposition
# --------------------------------------------------------------------------- #
def to_minimum_phase(ir, nfft=None):
    """Compute the causal minimum-phase impulse response matching |FFT(ir)|.

    Formula (Oppenheim & Schafer real-cepstrum method):
        c[n]    = IFFT(log(|FFT(h)|))
        w[n]    = 1 (n = 0, N/2),  2 (1 <= n < N/2),  0 (n > N/2)
        H_mp(w) = exp(FFT(c[n] * w[n]))
        h_mp    = IFFT(H_mp)[:len(ir)]
    """
    h = np.asarray(ir, dtype=np.float64).reshape(-1)
    n = len(h)
    if n == 0:
        return h.copy()
    m = int(nfft) if nfft is not None else max(1024, 1 << int(math.ceil(math.log2(max(n * 4, 64)))))
    H = np.fft.rfft(h, n=m)
    mag = np.maximum(np.abs(H), 1e-12)
    cep = np.fft.irfft(np.log(mag), n=m)
    lifter = np.zeros(m, dtype=np.float64)
    lifter[0] = 1.0
    lifter[1:m // 2] = 2.0
    lifter[m // 2] = 1.0
    H_mp = np.exp(np.fft.rfft(cep * lifter, n=m))
    return np.fft.irfft(H_mp, n=m)[:n]


def estimate_itd_samples(h_l, h_r, max_lag_samples=64):
    """Estimate signed interaural time difference (samples) between HRIR pair `(h_l, h_r)`.

    Positive ITD => sound arrives at the RIGHT ear earlier (`h_l` delayed relative to `h_r`).
    Uses parabolic-interpolated FFT cross-correlation for sub-sample accuracy.
    """
    hl = np.asarray(h_l, dtype=np.float64).reshape(-1)
    hr = np.asarray(h_r, dtype=np.float64).reshape(-1)
    n = min(len(hl), len(hr))
    if n < 4:
        return 0.0
    hl = hl[:n]
    hr = hr[:n]
    nfft = 1 << int(math.ceil(math.log2(2 * n)))
    cc = np.fft.irfft(np.fft.rfft(hl, n=nfft) * np.conj(np.fft.rfft(hr, n=nfft)), n=nfft)
    max_lag = min(int(max_lag_samples), n - 2)
    lags = np.arange(-max_lag, max_lag + 1, dtype=np.int64)
    vals = cc[lags % nfft]
    pk_i = int(np.argmax(vals))
    lag_int = float(lags[pk_i])
    if 0 < pk_i < len(vals) - 1:
        a, b, g = float(vals[pk_i - 1]), float(vals[pk_i]), float(vals[pk_i + 1])
        denom = a - 2.0 * b + g
        delta = 0.5 * (a - g) / denom if abs(denom) > 1e-18 else 0.0
        delta = sm.clamp(delta, -0.5, 0.5)
    else:
        delta = 0.0
    return lag_int + delta


def decompose_hrir_pair(h_l, h_r, sample_rate=48000):
    """Split a measured HRIR pair `(h_l, h_r)` into `(h_mp_l, h_mp_r, itd_sec)`."""
    sr = float(sample_rate)
    max_lag = max(16, int(math.ceil(0.0015 * sr)))
    itd_samp = estimate_itd_samples(h_l, h_r, max_lag_samples=max_lag)
    return to_minimum_phase(h_l), to_minimum_phase(h_r), float(itd_samp / sr)


def _fractional_shift_ir(ir, delay_samples):
    """Apply a causal sub-sample delay `delay_samples >= 0` in the frequency domain."""
    h = np.asarray(ir, dtype=np.float64).reshape(-1)
    d = max(0.0, float(delay_samples))
    if d < 1e-9:
        return h.copy()
    n = len(h)
    nfft = max(512, 1 << int(math.ceil(math.log2(n + int(math.ceil(d)) + 64))))
    H = np.fft.rfft(h, n=nfft)
    k = np.arange(len(H), dtype=np.float64)
    phase = np.exp(-1j * (2.0 * math.pi * d / float(nfft)) * k)
    return np.fft.irfft(H * phase, n=nfft)[:n]


def apply_fractional_itd_to_hrir(h_mp_l, h_mp_r, itd_sec, sample_rate=48000, itd_scale=1.0):
    """Recombine minimum-phase `(h_mp_l, h_mp_r)` with pure signed ITD `itd_sec * itd_scale`."""
    d_samp = float(itd_sec) * float(itd_scale) * float(sample_rate)
    if d_samp >= 0.0:
        hl = _fractional_shift_ir(h_mp_l, d_samp)
        hr = np.asarray(h_mp_r, dtype=np.float64).copy()
    else:
        hl = np.asarray(h_mp_l, dtype=np.float64).copy()
        hr = _fractional_shift_ir(h_mp_r, -d_samp)
    return hl.astype(np.float32), hr.astype(np.float32)


# --------------------------------------------------------------------------- #
# 2. HRTF Dataset, Spherical Barycentric Interpolation & SOFA Loader
# --------------------------------------------------------------------------- #
def _sofa_spherical_to_world_unit(az_ccw_deg, el_deg):
    """Convert AES69 SOFA spherical angles (`az` CCW from front, `el` up)
    to Aux2Note World-frame unit vector (+X right, +Y front, +Z up)."""
    return np.asarray(sm.spherical_to_cartesian(-float(az_ccw_deg), float(el_deg), 1.0), dtype=np.float64)


class HRTFDataset:
    """Measured or analytic HRTF dataset stored in min-phase + pure-ITD form
    with 3-point spherical barycentric interpolation."""

    def __init__(self, unit_dirs, hrir_mp_l, hrir_mp_r, itd_sec, sample_rate=48000, metadata=None):
        D = np.asarray(unit_dirs, dtype=np.float64).reshape(-1, 3)
        norms = np.linalg.norm(D, axis=1, keepdims=True)
        self.unit_dirs = np.where(norms > sm.EPS, D / np.maximum(norms, sm.EPS), np.array([[0.0, 1.0, 0.0]]))
        self.hrir_mp_l = np.asarray(hrir_mp_l, dtype=np.float32)
        self.hrir_mp_r = np.asarray(hrir_mp_r, dtype=np.float32)
        self.itd_sec = np.asarray(itd_sec, dtype=np.float64).reshape(-1)
        self.sample_rate = int(sample_rate)
        self.n_dirs = self.unit_dirs.shape[0]
        self.n_taps = self.hrir_mp_l.shape[1]
        self.metadata = dict(metadata or {})

        self._tri_verts = None
        self._tri_linvs_flat = None
        self._build_triangulation()

    def _build_triangulation(self):
        if self.n_dirs < 4:
            return
        try:
            hull = ConvexHull(self.unit_dirs)
        except QhullError:
            return
        verts = []
        linvs = []
        for simp in hull.simplices:
            i0, i1, i2 = int(simp[0]), int(simp[1]), int(simp[2])
            L = np.vstack([self.unit_dirs[i0], self.unit_dirs[i1], self.unit_dirs[i2]])
            if abs(float(np.linalg.det(L))) < 1e-8:
                continue
            verts.append((i0, i1, i2))
            linvs.append(np.linalg.inv(L))
        if verts:
            self._tri_verts = np.asarray(verts, dtype=np.int32)
            arr = np.stack(linvs, axis=0)
            self._tri_linvs_flat = np.ascontiguousarray(arr.transpose(1, 0, 2).reshape(3, -1))

    def lookup_weights(self, direction_listener):
        """Find the 3 nearest measured directions and barycentric weights on S^2."""
        p = sm.normalize(direction_listener)
        if self.n_dirs == 0:
            return (), np.zeros(0, dtype=np.float64)
        if self.n_dirs <= 3:
            dots = self.unit_dirs @ p
            w = np.maximum(0.0, dots + 1.0)
            s = float(np.sum(w))
            return tuple(range(self.n_dirs)), (w / s if s > sm.EPS else np.full(self.n_dirs, 1.0 / self.n_dirs))

        if self._tri_linvs_flat is not None:
            G = (p @ self._tri_linvs_flat).reshape(len(self._tri_verts), 3)
            mins = np.min(G, axis=1)
            best_t = int(np.argmax(mins))
            if mins[best_t] >= -1e-6:
                w = np.maximum(0.0, G[best_t])
                sw = float(np.sum(w))
                if sw > sm.EPS:
                    idx = tuple(int(v) for v in self._tri_verts[best_t])
                    return idx, w / sw

        dots = np.clip(self.unit_dirs @ p, -1.0, 1.0)
        angles = np.arccos(dots)
        nearest = np.argsort(angles)[:3]
        ang3 = angles[nearest]
        if ang3[0] < 1e-7:
            return tuple(int(i) for i in nearest), np.array([1.0, 0.0, 0.0], dtype=np.float64)
        inv_a = 1.0 / np.maximum(ang3, 1e-6)
        w = inv_a / float(np.sum(inv_a))
        return tuple(int(i) for i in nearest), w

    def interpolate(self, direction_listener, itd_scale=1.0):
        """Blend min-phase HRIRs and pure ITD separately, then apply exact fractional ITD."""
        idxs, weights = self.lookup_weights(direction_listener)
        h_mp_l = np.zeros(self.n_taps, dtype=np.float64)
        h_mp_r = np.zeros(self.n_taps, dtype=np.float64)
        itd = 0.0
        for i, w in zip(idxs, weights):
            h_mp_l += w * self.hrir_mp_l[i]
            h_mp_r += w * self.hrir_mp_r[i]
            itd += w * float(self.itd_sec[i])
        hl, hr = apply_fractional_itd_to_hrir(
            h_mp_l, h_mp_r, itd, sample_rate=self.sample_rate, itd_scale=itd_scale
        )
        return hl, hr, float(itd * float(itd_scale))


def build_model_hrtf_dataset(sample_rate=48000, n_taps=256, temperature_c=20.0,
                             head_radius_m=DEFAULT_HEAD_RADIUS_M):
    """Build an analytic Brown-Duda spherical-head + elevation pinna + Woodworth ITD
    HRTF dataset on a uniform 98-direction sphere."""
    sr = int(sample_rate)
    c = sm.speed_of_sound(temperature_c)
    a = float(head_radius_m)
    w0 = c / a

    dirs = []
    for el, cnt in ((-60.0, 12), (-30.0, 18), (0.0, 24), (30.0, 18), (60.0, 12)):
        for k in range(cnt):
            az = -180.0 + k * (360.0 / cnt)
            dirs.append(sm.spherical_to_cartesian(az, el, 1.0))
    dirs.append((0.0, 0.0, 1.0))
    dirs.append((0.0, 0.0, -1.0))
    U = np.asarray(dirs, dtype=np.float64)

    nfft = max(1024, 1 << int(math.ceil(math.log2(n_taps * 4))))
    freqs = np.fft.rfftfreq(nfft, d=1.0 / float(sr))
    w = 2.0 * math.pi * freqs
    eL_norm = np.array([-1.0, 0.0, 0.0])
    eR_norm = np.array([+1.0, 0.0, 0.0])

    mp_l = np.zeros((len(U), n_taps), dtype=np.float32)
    mp_r = np.zeros((len(U), n_taps), dtype=np.float32)
    itds = np.zeros(len(U), dtype=np.float64)

    for m_i, u in enumerate(U):
        az_deg, el_deg, _ = sm.cartesian_to_spherical(*u)
        itds[m_i] = sm.woodworth_itd(az_deg, el_deg, head_radius_m=a, temperature_c=temperature_c)

        front = float(u[1])
        up = float(u[2])
        rear_lp = 1.0 / (1.0 + 1j * (freqs / (11000.0 - 5500.0 * max(0.0, -front))) * 0.5) if front < 0.0 else 1.0
        el_shelf = (1.0 + 0.25 * up * (freqs / (freqs + 3200.0)))

        for ear_norm, out_arr in ((eL_norm, mp_l), (eR_norm, mp_r)):
            cos_th = float(np.dot(u, ear_norm))
            alpha = 1.0 + 0.80 * cos_th
            H_sh = (1.0 + 1j * (alpha * w / w0)) / (1.0 + 1j * (w / w0))
            H = H_sh * rear_lp * el_shelf
            ir = np.fft.irfft(H, n=nfft)[:n_taps]
            out_arr[m_i] = to_minimum_phase(ir, nfft=nfft).astype(np.float32)

    return HRTFDataset(
        U, mp_l, mp_r, itds, sample_rate=sr,
        metadata={
            "title": "Aux2Note Analytic Spherical-Head HRTF Model (Brown-Duda + Woodworth)",
            "database": "built-in",
            "license": "MIT / Built-in Analytic Model",
        },
    )


def save_sofa_hdf5(path, hrtf_dataset):
    """Write an `HRTFDataset` to a standard AES69 SimpleFreeFieldHRIR `.sofa` HDF5 file."""
    import h5py

    ds = hrtf_dataset
    m = ds.n_dirs
    n = ds.n_taps
    ir_data = np.zeros((m, 2, n), dtype=np.float32)
    src_pos = np.zeros((m, 3), dtype=np.float64)
    for i in range(m):
        hl, hr = apply_fractional_itd_to_hrir(ds.hrir_mp_l[i], ds.hrir_mp_r[i], ds.itd_sec[i], ds.sample_rate)
        ir_data[i, 0, :] = hl
        ir_data[i, 1, :] = hr
        az_aux, el_aux, _ = sm.cartesian_to_spherical(*ds.unit_dirs[i])
        src_pos[i, :] = (-az_aux, el_aux, 1.5)

    with h5py.File(path, "w") as hf:
        hf.attrs["SOFAConventions"] = "SimpleFreeFieldHRIR"
        hf.attrs["Version"] = "2.1"
        hf.attrs["Title"] = ds.metadata.get("title", "Aux2Note SOFA HRTF")
        hf.attrs["DatabaseName"] = ds.metadata.get("database", "Aux2Note")
        hf.attrs["License"] = ds.metadata.get("license", "Check dataset license")
        hf.create_dataset("Data.IR", data=ir_data)
        sr_d = hf.create_dataset("Data.SamplingRate", data=np.array([float(ds.sample_rate)], dtype=np.float64))
        sr_d.attrs["Units"] = "hertz"
        sp_d = hf.create_dataset("SourcePosition", data=src_pos)
        sp_d.attrs["Type"] = "spherical"
        sp_d.attrs["Units"] = "degree, degree, metre"
    return path


def load_sofa(path, target_sample_rate=48000):
    """Load an AES69 `.sofa` (HDF5/NetCDF4) or `.npz` HRIR file into an `HRTFDataset`,
    decomposing every measured HRIR pair into minimum-phase filters + pure ITD."""
    ext = os.path.splitext(str(path))[1].lower()
    if ext == ".npz":
        z = np.load(path, allow_pickle=False)
        dirs = np.asarray(z["unit_dirs"], dtype=np.float64)
        ir_l = np.asarray(z["hrir_l"], dtype=np.float64)
        ir_r = np.asarray(z["hrir_r"], dtype=np.float64)
        file_sr = int(np.asarray(z["sample_rate"]).reshape(-1)[0])
        meta = {"source_path": os.path.abspath(path), "title": os.path.basename(path), "license": "NPZ dataset"}
    else:
        try:
            import h5py
        except ImportError as exc:
            raise ImportError(
                "Loading .sofa files requires 'h5py' (pip install h5py). "
                "Built-in model HRTF and .npz datasets work without h5py."
            ) from exc

        with h5py.File(path, "r") as hf:
            ir = np.asarray(hf["Data.IR"], dtype=np.float64)
            if ir.ndim != 3 or ir.shape[1] < 2:
                raise ValueError(f"Unsupported SOFA Data.IR shape: {ir.shape}")
            ir_l = ir[:, 0, :]
            ir_r = ir[:, 1, :]
            file_sr = int(round(float(np.asarray(hf["Data.SamplingRate"]).reshape(-1)[0])))
            sp_ds = hf["SourcePosition"]
            pos = np.asarray(sp_ds, dtype=np.float64)
            pos_type = sp_ds.attrs.get("Type", "spherical")
            if isinstance(pos_type, bytes):
                pos_type = pos_type.decode("utf-8", "replace")
            pos_type = str(pos_type).strip().lower()

            if pos_type == "cartesian":
                dirs = np.column_stack([-pos[:, 1], pos[:, 0], pos[:, 2]])
            else:
                dirs = np.vstack([_sofa_spherical_to_world_unit(p[0], p[1]) for p in pos])

            def _attr(key, default=""):
                val = hf.attrs.get(key, default)
                if isinstance(val, bytes):
                    return val.decode("utf-8", "replace")
                return str(val)

            meta = {
                "source_path": os.path.abspath(path),
                "title": _attr("Title", os.path.basename(path)),
                "database": _attr("DatabaseName", ""),
                "license": _attr("License", "Unknown — verify dataset license before redistribution"),
                "conventions": _attr("SOFAConventions", ""),
            }

    target_sr = int(target_sample_rate)
    if file_sr != target_sr and file_sr > 0:
        g = math.gcd(target_sr, file_sr)
        up, down = target_sr // g, file_sr // g
        ir_l = resample_poly(ir_l, up, down, axis=1)
        ir_r = resample_poly(ir_r, up, down, axis=1)
        file_sr = target_sr

    m, n = ir_l.shape
    mp_l = np.zeros((m, n), dtype=np.float32)
    mp_r = np.zeros((m, n), dtype=np.float32)
    itds = np.zeros(m, dtype=np.float64)
    for i in range(m):
        ml, mr, itd_s = decompose_hrir_pair(ir_l[i], ir_r[i], sample_rate=file_sr)
        mp_l[i] = ml.astype(np.float32)
        mp_r[i] = mr.astype(np.float32)
        itds[i] = itd_s

    return HRTFDataset(dirs, mp_l, mp_r, itds, sample_rate=file_sr, metadata=meta)


# --------------------------------------------------------------------------- #
# 3. Uniform Partitioned FFT Convolution (Single & Batched 100+ Tracks)
# --------------------------------------------------------------------------- #
class PartitionedConvolver:
    """Real-time-safe uniform partitioned overlap-save FFT convolver."""

    def __init__(self, block_size=256, n_taps=256):
        self.block_size = int(block_size)
        self.n_taps = int(n_taps)
        self.nfft = 2 * self.block_size
        self.n_bins = self.nfft // 2 + 1
        self.n_parts = max(1, int(math.ceil(self.n_taps / float(self.block_size))))

        self._H_parts = np.zeros((self.n_parts, self.n_bins), dtype=np.complex64)
        self._fdl = np.zeros((self.n_parts, self.n_bins), dtype=np.complex64)
        self._fdl_idx = 0
        self._prev_in = np.zeros(self.block_size, dtype=np.float32)
        self._in_buf = np.zeros(self.nfft, dtype=np.float32)

    def reset(self):
        self._fdl.fill(0.0)
        self._fdl_idx = 0
        self._prev_in.fill(0.0)
        self._in_buf.fill(0.0)

    def set_ir(self, ir):
        h = np.asarray(ir, dtype=np.float32).reshape(-1)
        B = self.block_size
        self._H_parts.fill(0.0)
        for p in range(self.n_parts):
            seg = h[p * B:(p + 1) * B]
            if len(seg) == 0:
                break
            padded = np.zeros(self.nfft, dtype=np.float32)
            padded[:len(seg)] = seg
            self._H_parts[p] = np.fft.rfft(padded).astype(np.complex64)

    def process_block(self, x_block):
        x = np.asarray(x_block, dtype=np.float32).reshape(-1)
        n = len(x)
        B = self.block_size
        if n == 0:
            return x.copy()
        if n != B:
            padded = np.zeros(B, dtype=np.float32)
            padded[:n] = x
            return self.process_block(padded)[:n]

        self._in_buf[:B] = self._prev_in
        self._in_buf[B:] = x
        self._prev_in[:] = x

        X = np.fft.rfft(self._in_buf).astype(np.complex64)
        self._fdl[self._fdl_idx] = X

        Y = np.zeros(self.n_bins, dtype=np.complex64)
        P = self.n_parts
        idx = self._fdl_idx
        for p in range(P):
            Y += self._fdl[(idx - p) % P] * self._H_parts[p]

        self._fdl_idx = (idx + 1) % P
        y_full = np.fft.irfft(Y, n=self.nfft)
        return y_full[B:].astype(np.float32)


class BatchedBinauralConvolver:
    """High-speed batched uniform partitioned FFT binaural mixer for K tracks.

    Sums all K tracks in the frequency domain so only 2 inverse FFTs run per block.
    """

    def __init__(self, n_sources, block_size=256, n_taps=256):
        self.n_sources = max(1, int(n_sources))
        self.block_size = int(block_size)
        self.n_taps = int(n_taps)
        self.nfft = 2 * self.block_size
        self.n_bins = self.nfft // 2 + 1
        self.n_parts = max(1, int(math.ceil(self.n_taps / float(self.block_size))))

        self._H_l = np.zeros((self.n_parts, self.n_sources, self.n_bins), dtype=np.complex64)
        self._H_r = np.zeros((self.n_parts, self.n_sources, self.n_bins), dtype=np.complex64)
        self._fdl = np.zeros((self.n_parts, self.n_sources, self.n_bins), dtype=np.complex64)
        self._fdl_idx = 0
        self._prev_in = np.zeros((self.n_sources, self.block_size), dtype=np.float32)
        self._in_buf = np.zeros((self.n_sources, self.nfft), dtype=np.float32)

    def reset(self):
        self._fdl.fill(0.0)
        self._fdl_idx = 0
        self._prev_in.fill(0.0)
        self._in_buf.fill(0.0)

    def set_hrir(self, source_idx, h_l, h_r):
        B = self.block_size
        hl = np.asarray(h_l, dtype=np.float32).reshape(-1)
        hr = np.asarray(h_r, dtype=np.float32).reshape(-1)
        for p in range(self.n_parts):
            sl = hl[p * B:(p + 1) * B]
            sr = hr[p * B:(p + 1) * B]
            pl = np.zeros(self.nfft, dtype=np.float32)
            pr = np.zeros(self.nfft, dtype=np.float32)
            pl[:len(sl)] = sl
            pr[:len(sr)] = sr
            self._H_l[p, source_idx] = np.fft.rfft(pl).astype(np.complex64)
            self._H_r[p, source_idx] = np.fft.rfft(pr).astype(np.complex64)

    def process_batch(self, src_2d):
        k, n = src_2d.shape
        B = self.block_size
        if k == 0 or n == 0:
            z = np.zeros(n, dtype=np.float32)
            return z, z
        if n != B:
            padded = np.zeros((k, B), dtype=np.float32)
            padded[:, :n] = src_2d
            ol, or_ = self.process_batch(padded)
            return ol[:n], or_[:n]

        self._in_buf[:k, :B] = self._prev_in[:k]
        self._in_buf[:k, B:] = src_2d
        self._prev_in[:k] = src_2d

        X = np.fft.rfft(self._in_buf[:k], axis=1).astype(np.complex64)
        idx = self._fdl_idx
        self._fdl[idx, :k] = X

        Yl = np.zeros(self.n_bins, dtype=np.complex64)
        Yr = np.zeros(self.n_bins, dtype=np.complex64)
        P = self.n_parts
        for p in range(P):
            Xp = self._fdl[(idx - p) % P, :k]
            Yl += np.sum(Xp * self._H_l[p, :k], axis=0)
            Yr += np.sum(Xp * self._H_r[p, :k], axis=0)

        self._fdl_idx = (idx + 1) % P
        out_l = np.fft.irfft(Yl, n=self.nfft)[B:].astype(np.float32)
        out_r = np.fft.irfft(Yr, n=self.nfft)[B:].astype(np.float32)
        return out_l, out_r


# --------------------------------------------------------------------------- #
# 4. Frequency-Domain Regularised 2x2 Crosstalk Cancellation (XTC) FIR
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class XTCFilterBank:
    """2x2 causal crosstalk-cancellation FIR matrix and acoustic plant model."""
    h_fir: np.ndarray
    C_plant: np.ndarray
    freqs_hz: np.ndarray
    sample_rate: int
    n_taps: int
    speaker_span_deg: float
    beta: float
    head_shadow: float

    def evaluate_achieved_matrix(self):
        nfft = (len(self.freqs_hz) - 1) * 2
        H_eval = np.zeros_like(self.C_plant)
        for i in range(2):
            for j in range(2):
                H_eval[:, i, j] = np.fft.rfft(self.h_fir[i, j].astype(np.float64), n=nfft)
        return np.einsum("kij,kjl->kil", self.C_plant, H_eval)

    def measure_separation_db(self, f_lo=300.0, f_hi=6000.0, target_ear="right"):
        """Measure channel separation (dB) over `[f_lo, f_hi]` for a single-ear target."""
        P = self.evaluate_achieved_matrix()
        col = 1 if target_ear == "right" else 0
        other = 0 if col == 1 else 1
        p_want = np.abs(P[:, col, col])
        p_leak = np.abs(P[:, other, col])
        sep = 20.0 * np.log10(np.maximum(p_want, 1e-12) / np.maximum(p_leak, 1e-12))

        band = (self.freqs_hz >= float(f_lo)) & (self.freqs_hz <= float(f_hi))
        sep_b = sep[band]
        f_b = self.freqs_hz[band]
        e_want = float(np.mean(p_want[band] ** 2))
        e_leak = float(np.mean(p_leak[band] ** 2))
        bb = 10.0 * math.log10(max(e_want, 1e-18) / max(e_leak, 1e-18))
        idx_min = int(np.argmin(sep_b))
        return {
            "min_db": float(sep_b[idx_min]),
            "median_db": float(np.median(sep_b)),
            "mean_db": float(np.mean(sep_b)),
            "broadband_db": float(bb),
            "min_freq_hz": float(f_b[idx_min]),
        }


def extract_stereo_speaker_positions(speakers=None, listener=None, params=None, default_dist_m=2.0):
    """Extract listener-local `(pos_L, pos_R, effective_span_deg)` from layout or registry."""
    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    ps = params if isinstance(params, ParameterSet) else ParameterSet()

    if speakers:
        enabled = [s for s in speakers if s.enabled and str(s.id).strip().upper() != "LFE"]
        sL = next((s for s in enabled if str(s.id).strip().upper() == "L"), None)
        sR = next((s for s in enabled if str(s.id).strip().upper() == "R"), None)
        if sL is None or sR is None:
            if len(enabled) == 2:
                p0 = lis.world_to_listener(enabled[0].position)
                p1 = lis.world_to_listener(enabled[1].position)
                if p0[0] <= p1[0]:
                    sL, sR = enabled[0], enabled[1]
                else:
                    sL, sR = enabled[1], enabled[0]
        if sL is not None and sR is not None:
            pL = lis.world_to_listener(sL.position)
            pR = lis.world_to_listener(sR.position)
            if sm.norm(pL) > 0.25 and sm.norm(pR) > 0.25:
                span = math.degrees(sm.angle_between(pL, pR))
                return pL, pR, float(span)

    span = float(ps["speaker_span_deg"])
    half = 0.5 * span
    pL = np.asarray(sm.spherical_to_cartesian(-half, 0.0, default_dist_m), dtype=np.float64)
    pR = np.asarray(sm.spherical_to_cartesian(+half, 0.0, default_dist_m), dtype=np.float64)
    return pL, pR, span


LAPTOP_XTC_LO_HZ = 150.0       # below this small speakers give little and inversion costs headroom
LAPTOP_XTC_HI_HZ = 10000.0     # above this a few mm of head movement flips the phase
LAPTOP_XTC_MAX_GAIN_DB = 6.0   # worst-case boost of the filter for one input channel


def design_xtc_filters(
    sample_rate=48000,
    params=None,
    speakers=None,
    listener=None,
    head_radius_m=DEFAULT_HEAD_RADIUS_M,
    n_taps=None,
):
    """Design the crosstalk canceller selected by `xtc_mode`.

    "classic": full-band regularised inverse using the scene's speaker layout.
    "laptop": symmetric pair at the measured spacing / distance (used unless the
    scene has a custom speaker layout), cancellation faded out below 300 Hz and above 7 kHz,
    one shared tone EQ on all four filters (leaves separation unchanged) and a
    cap on the worst-case boost.
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    if ps["xtc_mode"] != "laptop":
        return _design_classic_xtc(sample_rate, ps, speakers, listener, head_radius_m, n_taps)

    sr = int(sample_rate)
    taps = int(n_taps if n_taps is not None else ps["xtc_fir_taps"])
    half = math.atan2(0.5 * ps["xtc_speaker_spacing_cm"], ps["xtc_listen_distance_cm"])
    dist = math.hypot(0.5 * ps["xtc_speaker_spacing_cm"], ps["xtc_listen_distance_cm"]) / 100.0
    pos = tuple(np.asarray(sm.spherical_to_cartesian(sign * math.degrees(half), 0.0, dist), dtype=np.float64)
                for sign in (-1.0, 1.0))
    positions = (pos[0], pos[1], math.degrees(2.0 * half))
    if speakers:
        pL, pR, span = extract_stereo_speaker_positions(speakers, listener, ps)
        untouched = (abs(span - 30.0) < 0.1 and abs(sm.norm(pL) - 2.0) < 0.01
                     and abs(sm.norm(pR) - 2.0) < 0.01)
        if not untouched:
            positions = (pL, pR, span)

    core_taps = 512
    core = _design_classic_xtc(sr, ps, None, None, head_radius_m, core_taps, positions=positions)

    nfft = 4096
    freqs = np.fft.rfftfreq(nfft, d=1.0 / float(sr))
    padded = np.zeros((2, 2, nfft))
    padded[:, :, :core_taps] = core.h_fir
    H = np.fft.rfft(np.roll(padded, -(core_taps // 2), axis=-1), axis=-1)

    f = np.maximum(freqs, 1.0)
    weight = 1.0 / ((1.0 + (LAPTOP_XTC_LO_HZ / f) ** 4) * (1.0 + (f / LAPTOP_XTC_HI_HZ) ** 4))
    H = weight * H + (1.0 - weight) * np.eye(2)[:, :, None]

    centre = np.abs(H[0, 0] + H[0, 1])                                  # same signal in L and R
    side = np.sqrt(np.abs(H[0, 0]) ** 2 + np.abs(H[1, 0]) ** 2)         # one channel only
    level = np.sqrt(0.5 * (centre ** 2 + side ** 2))
    one_input = np.max(np.abs(H[:, 0]) + np.abs(H[:, 1]), axis=0)
    cap = 10.0 ** (LAPTOP_XTC_MAX_GAIN_DB / 20.0)
    eq = np.minimum(np.clip(1.0 / np.maximum(level, 1e-9), 0.25, 3.0), cap / np.maximum(one_input, 1e-9))
    kernel = np.exp(-2.0 * np.linspace(-1.0, 1.0, 9) ** 2)
    eq = np.convolve(np.pad(eq, 4, mode="edge"), kernel / kernel.sum(), mode="valid")
    H = H * eq

    h = np.roll(np.fft.irfft(H, n=nfft, axis=-1), taps // 2, axis=-1)[:, :, :taps]
    ramp = max(1, taps // 8)
    edge = np.hanning(2 * ramp)
    window = np.ones(taps)
    window[:ramp] = edge[:ramp]
    window[-ramp:] = edge[ramp:]
    h = h * window

    mag = np.abs(np.fft.rfft(h, n=nfft, axis=-1))
    peak = float(np.max(mag[:, 0] + mag[:, 1]))
    h *= min(1.0, 10.0 ** (LAPTOP_XTC_MAX_GAIN_DB / 20.0) / max(peak, 1e-9))

    # Plant model on the same frequency grid, for the separation diagnostics.
    old = core.freqs_hz
    plant = np.zeros((len(freqs), 2, 2), dtype=np.complex128)
    for i in range(2):
        for j in range(2):
            c_ij = core.C_plant[:, i, j]
            mags = np.interp(freqs, old, np.abs(c_ij))
            phase = np.interp(freqs, old, np.unwrap(np.angle(c_ij)))
            plant[:, i, j] = mags * np.exp(1j * phase)

    return XTCFilterBank(
        h_fir=h.astype(np.float32),
        C_plant=plant,
        freqs_hz=freqs,
        sample_rate=sr,
        n_taps=taps,
        speaker_span_deg=core.speaker_span_deg,
        beta=core.beta,
        head_shadow=core.head_shadow,
    )


def _design_classic_xtc(
    sample_rate=48000,
    params=None,
    speakers=None,
    listener=None,
    head_radius_m=DEFAULT_HEAD_RADIUS_M,
    n_taps=None,
    positions=None,
):
    """Design a 2x2 frequency-domain regularised crosstalk-cancellation causal FIR bank.

    Formulas (Guide Phase 4):
        C_ij(w) = (r_ref / r_ij) * exp(-j w (r_ij - r_min) / c) * S_ij(w)
        H(w)    = C^H (C C^H + beta(w) I)^-1
        h_ij[n] = roll(IFFT(H_ij(w)), N/2)[:N] * hann(N)
    with raised beta(w) below 200 Hz and above 8 kHz.
    """
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    sr = int(sample_rate)
    taps = int(n_taps if n_taps is not None else ps["xtc_fir_taps"])
    beta = float(ps["xtc_beta"])
    sh_str = float(ps["xtc_head_shadow"])
    c = sm.speed_of_sound(ps["temperature_c"])
    a = float(head_radius_m)

    pL, pR, span_deg = positions or extract_stereo_speaker_positions(speakers, listener, ps)
    eL = np.array([-a, 0.0, 0.0], dtype=np.float64)
    eR = np.array([+a, 0.0, 0.0], dtype=np.float64)

    rLL = max(sm.distance(eL, pL), 0.1)
    rLR = max(sm.distance(eL, pR), 0.1)
    rRL = max(sm.distance(eR, pL), 0.1)
    rRR = max(sm.distance(eR, pR), 0.1)
    r_ref = 0.5 * (rLL + rRR)
    r_min = min(rLL, rLR, rRL, rRR)

    nfft = max(2048, taps * 4)
    freqs = np.fft.rfftfreq(nfft, d=1.0 / float(sr))
    w = 2.0 * math.pi * freqs
    w0 = c / a

    def _head_shadow(ear_normal, spk_pos, ear_pos):
        if sh_str <= 1e-6:
            return np.ones_like(w, dtype=np.complex128)
        u = sm.normalize(spk_pos - ear_pos)
        cos_th = float(np.dot(u, ear_normal))
        alpha = max(0.05, 1.0 + sh_str * cos_th)
        return (1.0 + 1j * (alpha * w / w0)) / (1.0 + 1j * (w / w0))

    nL = np.array([-1.0, 0.0, 0.0], dtype=np.float64)
    nR = np.array([+1.0, 0.0, 0.0], dtype=np.float64)

    C = np.zeros((len(freqs), 2, 2), dtype=np.complex128)
    C[:, 0, 0] = (r_ref / rLL) * np.exp(-1j * w * (rLL - r_min) / c) * _head_shadow(nL, pL, eL)
    C[:, 0, 1] = (r_ref / rLR) * np.exp(-1j * w * (rLR - r_min) / c) * _head_shadow(nL, pR, eL)
    C[:, 1, 0] = (r_ref / rRL) * np.exp(-1j * w * (rRL - r_min) / c) * _head_shadow(nR, pL, eR)
    C[:, 1, 1] = (r_ref / rRR) * np.exp(-1j * w * (rRR - r_min) / c) * _head_shadow(nR, pR, eR)

    beta_w = np.full(len(freqs), beta, dtype=np.float64)
    lo = freqs < 200.0
    if np.any(lo):
        beta_w[lo] += 0.40 * (((200.0 - freqs[lo]) / 200.0) ** 2)
    hi = freqs > 8000.0
    if np.any(hi):
        nyq = max(0.5 * float(sr), 8001.0)
        beta_w[hi] += 0.40 * (((freqs[hi] - 8000.0) / (nyq - 8000.0)) ** 2)

    CH = np.conj(np.swapaxes(C, 1, 2))
    A = np.einsum("kij,kjl->kil", C, CH)
    A[:, 0, 0] += beta_w
    A[:, 1, 1] += beta_w
    det = A[:, 0, 0] * A[:, 1, 1] - A[:, 0, 1] * A[:, 1, 0]
    inv_det = 1.0 / np.where(np.abs(det) > 1e-18, det, 1e-18)
    A_inv = np.empty_like(A)
    A_inv[:, 0, 0] = A[:, 1, 1] * inv_det
    A_inv[:, 1, 1] = A[:, 0, 0] * inv_det
    A_inv[:, 0, 1] = -A[:, 0, 1] * inv_det
    A_inv[:, 1, 0] = -A[:, 1, 0] * inv_det
    H = np.einsum("kij,kjl->kil", CH, A_inv)

    half = taps // 2
    win = np.hanning(taps)
    h_fir = np.zeros((2, 2, taps), dtype=np.float32)
    for i in range(2):
        for j in range(2):
            ir_full = np.fft.irfft(H[:, i, j], n=nfft)
            h_fir[i, j] = (np.roll(ir_full, half)[:taps] * win).astype(np.float32)

    return XTCFilterBank(
        h_fir=h_fir,
        C_plant=C,
        freqs_hz=freqs,
        sample_rate=sr,
        n_taps=taps,
        speaker_span_deg=span_deg,
        beta=beta,
        head_shadow=sh_str,
    )


class CrosstalkCanceller:
    """Real-time-safe stereo 2x2 FIR crosstalk-cancellation processor."""

    def __init__(self, xtc_bank, block_size=256):
        self.bank = xtc_bank
        self.block_size = int(block_size)
        self._c00 = PartitionedConvolver(block_size, xtc_bank.n_taps)
        self._c01 = PartitionedConvolver(block_size, xtc_bank.n_taps)
        self._c10 = PartitionedConvolver(block_size, xtc_bank.n_taps)
        self._c11 = PartitionedConvolver(block_size, xtc_bank.n_taps)
        self.update_bank(xtc_bank)

    def update_bank(self, xtc_bank):
        self.bank = xtc_bank
        self._c00.set_ir(xtc_bank.h_fir[0, 0])
        self._c01.set_ir(xtc_bank.h_fir[0, 1])
        self._c10.set_ir(xtc_bank.h_fir[1, 0])
        self._c11.set_ir(xtc_bank.h_fir[1, 1])

    def reset(self):
        self._c00.reset()
        self._c01.reset()
        self._c10.reset()
        self._c11.reset()

    def process_block(self, b_left, b_right):
        y_l = self._c00.process_block(b_left) + self._c01.process_block(b_right)
        y_r = self._c10.process_block(b_left) + self._c11.process_block(b_right)
        return y_l.astype(np.float32), y_r.astype(np.float32)
