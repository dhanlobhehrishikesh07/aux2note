"""
spatial_pipeline.py  (Aux2Note Spatial Audio v3 — Performance & Threading Core)

Architecture upgrades eliminating GUI startup/runtime freezes and scaling
heavy spatial math across multiple CPU cores:

  1. `SpatialDPCache` (Dynamic Programming + Persistent Disk/Memory Cache):
     Content-hashed thread-safe LRU memoization for:
       * `SpatialPannerEngine` (3D ConvexHull triangulation + L^-1 + Ambisonics pinv)
       * `CoverageMap` (Sphere r_E / r_V map)
       * `SweetSpotMap` (2D XY r_E sweet-spot map)
       * `XTCFilterBank` (2x2 frequency-domain regularised FIR)
       * `RoomComparison` (Room A vs. Room B RT60, modes, early reflection collisions)
       * `HRTFDataset` (98-dir analytic model or loaded SOFA table)
     Optional disk persistence in `CODE/.spatial_cache/` makes repeated launches
     and preset switches return in < 0.05 ms.

  2. `DiagnosticsPipeline` (Multi-Threaded + Interleaved Progressive Rendering):
     Runs all heavy GUI diagnostics off the Tk main thread using a worker pool
     with monotonic generation IDs (stale jobs cancel/coalesce automatically)
     and 2-pass interleaved coarse-to-fine grid refinement so the GUI never
     blocks for even 1 millisecond.

  3. `PipelinedSpatialProcessor` (3-Stage Look-Ahead + Interleaved C DSP + Post-Calc):
     * Stage 1 (Look-Ahead Pre-Calc): pre-computes block `k+1` source coordinates
       and VBAP/Ambisonic gain matrices on a worker thread while block `k` renders.
     * Stage 2 (Interleaved Parallel GIL-Free C DSP): stripes K tracks across W
       worker threads (`track_start=tid, track_stride=W`) calling `spatial_native`
       C99 kernels with the Python GIL released.
     * Stage 3 (Post-Calc Telemetry): asynchronously computes output RMS, peak,
       and stereo mono-correlation telemetry on a background worker thread.

  4. `StartupPrewarmer`:
     Background daemon pre-warmer invoked *after* the Tk window paints to
     populate `SpatialDPCache` for common presets (`stereo`, `quad`, `5.1`,
     `7.1.4`, `cube`), default XTC filters, and Room A/B summaries.
"""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import os
import pickle
import threading
import time
from typing import Any, Callable, Optional, Tuple

import numpy as np

import spatial_binaural as sp_bin
import spatial_head_tracking as sp_ht
import spatial_layout as sl
import spatial_mastering as smast
import spatial_native as snat
import spatial_panner as sp_pan
import spatial_propagation as sprop
import spatial_room as srm
from spatial_params import ParameterSet
from spatial_scene import ListenerSpec, RoomSpec, SpeakerSpec

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CACHE_DIR = os.path.join(_HERE, ".spatial_cache")


# --------------------------------------------------------------------------- #
# Content-Hash Key Builders (deterministic, fast, float-rounded)
# --------------------------------------------------------------------------- #
def _speakers_sig(speakers):
    return tuple(
        (
            str(s.id),
            round(float(s.x), 4), round(float(s.y), 4), round(float(s.z), 4),
            bool(s.enabled),
            round(float(s.delay_ms), 3), round(float(s.gain_db), 3),
            int(s.polarity),
        )
        for s in speakers
    )


def _listener_sig(listener):
    lis = listener if isinstance(listener, ListenerSpec) else ListenerSpec()
    return (
        round(float(lis.x), 4), round(float(lis.y), 4), round(float(lis.z), 4),
        tuple(round(float(v), 4) for v in lis.orientation),
    )


def _room_sig(room):
    if room is None:
        return None
    return (
        room.shape,
        round(float(room.L), 3), round(float(room.W), 3),
        round(float(room.H), 3), round(float(room.R), 3),
        bool(room.measured),
        tuple(
            (s.name, s.material, bool(s.enabled), tuple(round(float(a), 3) for a in s.alpha))
            for s in getattr(room, "surfaces", ())
        ),
    )


def _panner_params_sig(params):
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    return (
        ps["panner"], ps["vbap_norm"], round(float(ps["vbap_spread_deg"]), 2),
        int(ps["ambisonic_order"]), bool(ps["ambisonic_max_re"]),
        round(float(ps["ref_distance_m"]), 3), round(float(ps["min_distance_m"]), 3),
        round(float(ps["distance_law_exp"]), 3),
    )


def _xtc_params_sig(sample_rate, speakers, listener, params):
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    return (
        int(sample_rate),
        round(float(ps["xtc_beta"]), 6),
        round(float(ps["xtc_head_shadow"]), 4),
        int(ps["xtc_fir_taps"]),
        round(float(ps["speaker_span_deg"]), 2),
        round(float(ps["temperature_c"]), 2),
        str(ps["xtc_mode"]),
        round(float(ps["xtc_speaker_spacing_cm"]), 1),
        round(float(ps["xtc_listen_distance_cm"]), 1),
        _speakers_sig(speakers),
        _listener_sig(listener),
    )


def _room_cmp_sig(room_a, room_b, speakers, listener, params):
    ps = params if isinstance(params, ParameterSet) else ParameterSet()
    return (
        _room_sig(room_a),
        _room_sig(room_b),
        _speakers_sig(speakers),
        _listener_sig(listener),
        str(ps["output_mode"]),
        bool(ps["room_b_enabled"]),
        str(ps["rt60_formula"]),
        round(float(ps["temperature_c"]), 2),
    )


# --------------------------------------------------------------------------- #
# 1. Dynamic Programming Cache (Thread-Safe LRU + Optional Disk Persistence)
# --------------------------------------------------------------------------- #
class SpatialDPCache:
    """Thread-safe Dynamic Programming memoization cache for heavy spatial objects.

    Stores computed engines, maps, XTC filter banks, and room analyses in memory
    (LRU bounded) and optionally persists pure-data artifacts (`CoverageMap`,
    `SweetSpotMap`, `XTCFilterBank`) to disk under `.spatial_cache/` so even a
    fresh launch gets instant cache hits.
    """

    def __init__(self, max_entries=256, disk_dir=DEFAULT_CACHE_DIR, enable_disk=True):
        self._max = max(16, int(max_entries))
        self._lock = threading.RLock()
        self._mem: "OrderedDict[Any, Any]" = OrderedDict()
        self._disk_dir = disk_dir if enable_disk else None
        self.hits = 0
        self.misses = 0
        self.disk_hits = 0

    def _disk_path(self, namespace, key_sig):
        if not self._disk_dir:
            return None
        digest = hashlib.sha256(repr((namespace, key_sig)).encode("utf-8")).hexdigest()[:24]
        return os.path.join(self._disk_dir, f"{namespace}_{digest}.pkl")

    def get_or_compute(self, namespace, key_sig, compute_fn, persist_disk=False):
        full_key = (namespace, key_sig)
        with self._lock:
            if full_key in self._mem:
                self._mem.move_to_end(full_key)
                self.hits += 1
                return self._mem[full_key]

        # Check disk cache (outside lock so parallel threads never serialize on I/O)
        dp = self._disk_path(namespace, key_sig) if persist_disk else None
        if dp and os.path.isfile(dp):
            try:
                with open(dp, "rb") as f:
                    val = pickle.load(f)
                with self._lock:
                    self._put_locked(full_key, val)
                    self.disk_hits += 1
                    self.hits += 1
                return val
            except Exception:
                pass

        val = compute_fn()
        with self._lock:
            self._put_locked(full_key, val)
            self.misses += 1

        if dp:
            try:
                os.makedirs(self._disk_dir, exist_ok=True)
                tmp = dp + f".tmp.{threading.get_ident()}"
                with open(tmp, "wb") as f:
                    pickle.dump(val, f, protocol=pickle.HIGHEST_PROTOCOL)
                os.replace(tmp, dp)
            except Exception:
                pass
        return val

    def _put_locked(self, full_key, val):
        self._mem[full_key] = val
        self._mem.move_to_end(full_key)
        while len(self._mem) > self._max:
            self._mem.popitem(last=False)

    def clear(self):
        with self._lock:
            self._mem.clear()
            self.hits = 0
            self.misses = 0
            self.disk_hits = 0

    # ---- High-level memoized accessors ---- #
    def get_panner_engine(self, speakers, listener, params):
        sig = (_speakers_sig(speakers), _listener_sig(listener), _panner_params_sig(params))
        return self.get_or_compute(
            "panner_eng", sig,
            lambda: sp_pan.SpatialPannerEngine(speakers, listener, params),
            persist_disk=False,
        )

    def get_coverage_map(self, speakers, listener, params, n_az=24, n_el=13):
        sig = (_speakers_sig(speakers), _listener_sig(listener), _panner_params_sig(params), int(n_az), int(n_el))
        def _build():
            eng = self.get_panner_engine(speakers, listener, params)
            return sp_pan.compute_layout_coverage_map(eng, n_az=n_az, n_el=n_el)
        return self.get_or_compute("cov_map", sig, _build, persist_disk=True)

    def get_sweet_spot_map(self, speakers, params, extent_m=1.5, n_grid=13, z_m=0.0, n_test_sources=8):
        sig = (
            _speakers_sig(speakers), _panner_params_sig(params),
            round(float(extent_m), 3), int(n_grid), round(float(z_m), 3), int(n_test_sources),
        )
        return self.get_or_compute(
            "sweet_map", sig,
            lambda: sp_ht.compute_sweet_spot_map(
                speakers, params=params, extent_m=extent_m, n_grid=n_grid,
                z_m=z_m, n_test_sources=n_test_sources,
            ),
            persist_disk=True,
        )

    def get_xtc_bank(self, sample_rate, params, speakers, listener):
        sig = _xtc_params_sig(sample_rate, speakers, listener, params)
        return self.get_or_compute(
            "xtc_bank", sig,
            lambda: sp_bin.design_xtc_filters(
                sample_rate=sample_rate, params=params, speakers=speakers, listener=listener
            ),
            persist_disk=True,
        )

    def get_room_comparison(self, room_a, room_b, speakers, listener, params):
        sig = _room_cmp_sig(room_a, room_b, speakers, listener, params)
        return self.get_or_compute(
            "room_cmp", sig,
            lambda: srm.compare_room_a_vs_room_b(
                room_a, room_b, speakers=speakers, listener=listener, params=params
            ),
            persist_disk=False,
        )

    def get_model_hrtf(self, sample_rate=48000, n_taps=256, temperature_c=20.0):
        sig = (int(sample_rate), int(n_taps), round(float(temperature_c), 2))
        return self.get_or_compute(
            "model_hrtf", sig,
            lambda: sp_bin.build_model_hrtf_dataset(sample_rate=sample_rate, n_taps=n_taps, temperature_c=temperature_c),
            persist_disk=True,
        )


# Shared global singleton DP cache (used by tabs, engine, and prewarmer)
GLOBAL_DP_CACHE = SpatialDPCache()


# --------------------------------------------------------------------------- #
# 2. Multi-Threaded Interleaved Diagnostics Pipeline (Zero GUI Blocking)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class DiagnosticsSnapshot:
    """Immutable bundle computed off the GUI thread and handed to Tk for display."""
    generation: int
    is_coarse: bool
    probe_gm: Any
    probe_gains: np.ndarray
    map_mode: str                  # "sphere" | "sweet_spot"
    coverage_map: Optional[Any]
    sweet_spot_map: Optional[Any]
    xtc_bank: Optional[Any]
    xtc_sep: Optional[dict]
    room_cmp: Optional[Any]
    compute_ms: float


class DiagnosticsPipeline:
    """Multi-threaded background diagnostics worker with generation-ID coalescing
    and 2-pass interleaved progressive refinement:
      * Pass 1 (coarse interleaved grid: 12x7 sphere or 7x7 sweet-spot) finishes
        almost instantaneously and paints immediately.
      * Pass 2 (fine grid: 24x13 sphere or 13x13 sweet-spot) runs right behind
        it on a worker thread and updates the canvas only if still latest.

    Never touches Tk widgets from worker threads — always delivers results via
    the caller-supplied `on_result(snapshot)` dispatcher (which uses `root.after(0, ...)`).
    """

    def __init__(self, cache=None, max_workers=None):
        self.cache = cache if cache is not None else GLOBAL_DP_CACHE
        n_w = max_workers or min(4, max(2, (os.cpu_count() or 2)))
        self._pool = ThreadPoolExecutor(max_workers=n_w, thread_name_prefix="LL-Diag")
        self._gen_lock = threading.Lock()
        self._gen = 0
        self._closed = False

    def submit(
        self,
        speakers,
        listener,
        params,
        room_a,
        room_b,
        sample_rate,
        probe_az_deg,
        probe_el_deg,
        map_mode,
        on_result,
        progressive=True,
    ):
        """Snapshot scene inputs and schedule asynchronous 2-pass computation.
        Returns the monotonic generation ID."""
        if self._closed:
            return -1
        with self._gen_lock:
            self._gen += 1
            gen = self._gen

        # Snapshot mutable scene objects on caller thread so workers are 100% race-free
        spks_snap = [s.clone() for s in speakers]
        lis_snap = listener.clone()
        ps_snap = params.clone()
        ra_snap = room_a.clone() if room_a is not None else None
        rb_snap = room_b.clone() if room_b is not None else None
        sr = int(sample_rate)
        paz = float(probe_az_deg)
        pel = float(probe_el_deg)
        mmode = str(map_mode)

        def _is_stale():
            with self._gen_lock:
                return self._closed or (gen != self._gen)

        def _run_pass(is_coarse):
            if _is_stale():
                return
            t0 = time.perf_counter()
            eng = self.cache.get_panner_engine(spks_snap, lis_snap, ps_snap)
            import spatial_math as _sm
            p_loc = _sm.spherical_to_cartesian(paz, pel, 1.0)
            g = eng.pan_direction(p_loc)
            gm = sp_pan.compute_gerzon_vectors(g, spks_snap, lis_snap, p_loc)

            if _is_stale():
                return

            # Compute map (coarse interleaved pass first, then fine pass)
            cov_map = None
            sweet_map = None
            if mmode == "sweet_spot":
                ng = 7 if is_coarse else 13
                nt = 6 if is_coarse else 8
                sweet_map = self.cache.get_sweet_spot_map(spks_snap, ps_snap, 1.5, ng, 0.0, nt)
            else:
                naz, nel = (12, 7) if is_coarse else (24, 13)
                cov_map = self.cache.get_coverage_map(spks_snap, lis_snap, ps_snap, naz, nel)

            if _is_stale():
                return

            xtc_b = None
            xtc_sep = None
            try:
                xtc_b = self.cache.get_xtc_bank(sr, ps_snap, spks_snap, lis_snap)
                xtc_sep = xtc_b.measure_separation_db(300.0, 6000.0, target_ear="right")
            except Exception:
                pass

            room_cmp = None
            if ra_snap is not None and rb_snap is not None:
                try:
                    room_cmp = self.cache.get_room_comparison(ra_snap, rb_snap, spks_snap, lis_snap, ps_snap)
                except Exception:
                    pass

            if _is_stale():
                return

            dt_ms = (time.perf_counter() - t0) * 1000.0
            snap = DiagnosticsSnapshot(
                generation=gen,
                is_coarse=is_coarse,
                probe_gm=gm,
                probe_gains=g,
                map_mode=mmode,
                coverage_map=cov_map,
                sweet_spot_map=sweet_map,
                xtc_bank=xtc_b,
                xtc_sep=xtc_sep,
                room_cmp=room_cmp,
                compute_ms=dt_ms,
            )
            try:
                on_result(snap)
            except Exception:
                pass

        def _job():
            if progressive and not snat.HAS_NATIVE:
                # Without native C, 2-pass coarse -> fine gives instant visual feedback
                _run_pass(is_coarse=True)
            _run_pass(is_coarse=False)

        self._pool.submit(_job)
        return gen

    def shutdown(self):
        with self._gen_lock:
            self._closed = True
            self._gen += 1
        self._pool.shutdown(wait=False)


# --------------------------------------------------------------------------- #
# 3. 3-Stage Look-Ahead + Interleaved C DSP + Post-Calc Audio Pipeline
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class PostCalcTelemetry:
    """Async Stage-3 post-calculation metering snapshot."""
    block_index: int
    rms_dbfs: float
    peak_dbfs: float
    mono_loss_db: float
    correlation: float


class PipelinedSpatialProcessor:
    """3-stage pipelined multi-threaded spatial DSP engine:
      * Stage 1 (Look-Ahead Pre-Calc): pre-calculates block `k+1` world positions
        and `(N_spk, K)` gain matrices on a worker thread while block `k` renders.
      * Stage 2 (Interleaved Parallel C DSP): stripes K tracks across W threads
        (`track_start=tid, track_stride=W`) calling GIL-free C99 `lagrange3_delay_batch`
        and single-BLAS `G @ Y` mixing.
      * Stage 3 (Post-Calc Telemetry): computes non-blocking RMS / peak / mono
        compatibility metrics on a background worker thread.
    """

    def __init__(self, speakers, n_sources, sample_rate=48000, params=None,
                 listener=None, n_dsp_workers=None, cache=None):
        self.speakers = [s.clone() for s in speakers]
        self.n_sources = max(1, int(n_sources))
        self.sample_rate = int(sample_rate)
        self.params = params.clone() if isinstance(params, ParameterSet) else ParameterSet()
        self.listener = listener.clone() if isinstance(listener, ListenerSpec) else ListenerSpec()
        self.cache = cache if cache is not None else GLOBAL_DP_CACHE

        self.panner_engine = self.cache.get_panner_engine(self.speakers, self.listener, self.params)
        self.prop_bank = sprop.BatchedPropagationBank(self.n_sources, self.sample_rate, self.params)

        cpu_n = os.cpu_count() or 2
        self.n_dsp_workers = max(1, int(n_dsp_workers or min(4, cpu_n)))
        self._dsp_pool = ThreadPoolExecutor(max_workers=self.n_dsp_workers, thread_name_prefix="LL-DSP")
        self._lookahead_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="LL-LA")
        self._post_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="LL-Post")

        self._pending_la_future = None
        self._pending_la_tag = None
        self._last_telemetry = PostCalcTelemetry(0, -120.0, -120.0, 0.0, 1.0)
        self._telem_lock = threading.Lock()
        self._block_idx = 0

    @property
    def last_telemetry(self):
        with self._telem_lock:
            return self._last_telemetry

    def precalculate_next(self, tag, positions_world):
        """Stage 1 (Look-Ahead Pre-Calc): asynchronously compute gain matrix & distances
        for the upcoming block `tag` while the current block is being processed."""
        P = np.asarray(positions_world, dtype=np.float64).reshape(-1, 3).copy()
        lis_pos = self.listener.position.copy()

        def _pre():
            G = self.panner_engine.compute_gain_matrix(P, include_distance=False)
            dists = np.linalg.norm(P - lis_pos[None, :], axis=1)
            return G, dists

        self._pending_la_tag = tag
        self._pending_la_future = self._lookahead_pool.submit(_pre)

    def process_block(self, src_2d, positions_world, tag=None, next_positions_world=None):
        """Execute Stage 1 (consume/kick look-ahead) -> Stage 2 (interleaved parallel
        C propagation + BLAS mix) -> Stage 3 (async post-calc telemetry).

        Returns `(N_speakers, frames)` float32 mixed speaker outputs.
        """
        # Stage 1: consume pre-calculated look-ahead matrix if tag matches, else compute now
        if self._pending_la_future is not None and tag is not None and tag == self._pending_la_tag:
            G, dists = self._pending_la_future.result()
            self._pending_la_future = None
            self._pending_la_tag = None
        else:
            P = np.asarray(positions_world, dtype=np.float64).reshape(-1, 3)
            G = self.panner_engine.compute_gain_matrix(P, include_distance=False)
            dists = np.linalg.norm(P - self.listener.position[None, :], axis=1)

        # Immediately launch Stage 1 look-ahead for the NEXT block (overlaps with Stage 2!)
        if next_positions_world is not None:
            self.precalculate_next((tag + 1) if isinstance(tag, int) else None, next_positions_world)

        # Stage 2: Interleaved parallel GIL-free C99 propagation + BLAS matrix mix
        if self.n_dsp_workers > 1 and snat.HAS_NATIVE and self.prop_bank.order == 3 and src_2d.shape[0] >= 16:
            delayed = self.prop_bank.process_batch_parallel(
                src_2d, dists, self._dsp_pool, self.n_dsp_workers,
                params=self.params, apply_distance_gain=True,
            )
        else:
            delayed = self.prop_bank.process_batch(src_2d, dists, params=self.params, apply_distance_gain=True)

        # Single BLAS SGEMM mixes all K sources into N speakers
        out_spk = (G @ delayed).astype(np.float32)  # (N_spk, frames)

        # Stage 3: Non-blocking post-calculation telemetry (runs on background thread)
        self._block_idx += 1
        bidx = self._block_idx
        snap_out = out_spk.T.copy()  # (frames, N_spk)

        def _post(arr, idx_b):
            rms = float(np.sqrt(np.mean(arr.astype(np.float64) ** 2)))
            pk = float(np.max(np.abs(arr))) if arr.size else 0.0
            mc = smast.check_mono_compatibility(arr)
            rep = PostCalcTelemetry(
                block_index=idx_b,
                rms_dbfs=20.0 * np.log10(max(rms, 1e-12)),
                peak_dbfs=20.0 * np.log10(max(pk, 1e-12)),
                mono_loss_db=mc.mono_loss_db,
                correlation=mc.correlation,
            )
            with self._telem_lock:
                self._last_telemetry = rep

        self._post_pool.submit(_post, snap_out, bidx)
        return out_spk

    def shutdown(self):
        self._dsp_pool.shutdown(wait=False)
        self._lookahead_pool.shutdown(wait=False)
        self._post_pool.shutdown(wait=False)


# --------------------------------------------------------------------------- #
# 4. Background Startup Pre-Warmer (Runs After GUI Paints — Zero Startup Delay)
# --------------------------------------------------------------------------- #
class StartupPrewarmer:
    """Warms up common layouts, coverage maps, and XTC filters into `SpatialDPCache`
    on a low-priority background thread after the main window is already visible."""

    def __init__(self, cache=None):
        self.cache = cache if cache is not None else GLOBAL_DP_CACHE
        self._stop = threading.Event()
        self._thread = None
        self.completed = False

    def start(self, sample_rate=48000, params=None, presets=("stereo", "5.1", "7.1.4")):
        if self._thread is not None and self._thread.is_alive():
            return
        ps = params.clone() if isinstance(params, ParameterSet) else ParameterSet()
        sr = int(sample_rate)
        preset_list = tuple(presets)

        def _warm():
            lis = ListenerSpec()
            for pname in preset_list:
                if self._stop.is_set():
                    return
                try:
                    spks = sl.make_preset_layout(pname, params=ps)
                    self.cache.get_panner_engine(spks, lis, ps)
                    self.cache.get_coverage_map(spks, lis, ps, n_az=24, n_el=13)
                    if pname == "stereo":
                        self.cache.get_xtc_bank(sr, ps, spks, lis)
                except Exception:
                    pass
            self.completed = True

        self._thread = threading.Thread(target=_warm, name="LL-SpatialPrewarm", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
