"""Desk Quad Phase D1b -> Desk Hex Phase H5: live N-speaker renderer core (4 quad, 6 hex).

`LiveSpeakerRenderer` is the real-time twin of `spatial_export.render_quad_bed` (4 ch)
and `spatial_export.render_hex_bed` (6 ch). For the same scene and block size it agrees
within 1e-5 before any limiter.

Signal path per block:
  sources (K x N, mono, float32)
    -> gains G (S x K) from `SpatialPannerEngine.compute_gain_matrix` (once per block)
    -> smoothed across blocks: g[n] = g_prev + (g_new - g_prev) * ramp[n], ramp = linspace(0, 1, N)
    -> S speaker feeds  Y = G_prev X + ramp * ((G_new - G_prev) X)
    -> per-speaker delay:
         * Quad (whole_sample_delay=False): constant Lagrange-3 fractional delay
         * Hex  (whole_sample_delay=True) : exact whole-sample integer delay (zero filtering)
    -> per-speaker trim (polarity * 10^(gain_db/20))
    -> bass fold: LR4 split for small speakers (disabled for Desk Hex full-range sets)
    -> master_gain -> `out` (N x S float32, logical column order)

No allocation in `process_with_gains()` after `__init__`.
"""

import numpy as np
from scipy.signal import sosfilt

from spatial_calibration import FOLD_GAIN_DB, design_lr4_crossover
from spatial_export import lagrange3_static_taps
from spatial_panner import SpatialPannerEngine
from spatial_params import ParameterSet
from spatial_scene import ListenerSpec
from speaker_sets import SPEAKER_SET_BY_CHANNELS, speaker_set_for_speakers

FOLD_CHUNK = 256          # frames per fold chunk (matrix size FOLD_CHUNK x FOLD_CHUNK)
N_SPEAKERS = 4            # legacy constant (Quad = 4; LiveSpeakerRenderer supports 4 or 6)


class _BlockSOS:
    """Block matrices of a (2-section) SOS filter, probed from `sosfilt` states."""

    def __init__(self, sos, chunk):
        sos = np.asarray(sos, dtype=np.float64)
        n_st = 2 * sos.shape[0]
        self.n_state = n_st
        self.chunk = int(chunk)
        zero1 = np.zeros(1)

        def run(x, zi):
            y, zf = sosfilt(sos, x, zi=zi.reshape(-1, 2))
            return float(y[0]), zf.reshape(-1).copy()

        a1 = np.zeros((n_st, n_st))
        c1 = np.zeros(n_st)
        for m in range(n_st):
            e = np.zeros(n_st)
            e[m] = 1.0
            y, zf = run(zero1, e)
            c1[m] = y
            a1[:, m] = zf
        d1, b1 = run(np.ones(1), np.zeros(n_st))

        nc = self.chunk
        self.z = np.zeros((nc, n_st))
        self.q = np.zeros((n_st, nc))
        h = np.zeros(nc)
        h[0] = d1
        pw = np.eye(n_st)
        v = b1.copy()
        self.apow = [np.eye(n_st)]
        for i in range(nc):
            self.z[i] = c1 @ pw
            self.q[:, i] = v
            if i + 1 < nc:
                h[i + 1] = c1 @ v
            pw = a1 @ pw
            v = a1 @ v
            self.apow.append(pw.copy())
        idx = np.arange(nc)
        diff = idx[:, None] - idx[None, :]
        self.t = np.where(diff >= 0, h[np.clip(diff, 0, nc - 1)], 0.0)
        self._cache = {}

    def block(self, m):
        """`(R, A^m)` for a chunk of m frames (cached, contiguous)."""
        c = self._cache.get(m)
        if c is None:
            r = np.ascontiguousarray(self.q[:, :m][:, ::-1])
            c = (r, np.ascontiguousarray(self.apow[m]))
            self._cache[m] = c
        return c


class _LiveFold:
    """Allocation-free LR4 fold: small speakers -> high band stays, low band -> targets."""

    def __init__(self, small, targets, xover_hz, sample_rate, gain_db, max_block):
        self.small = [int(s) for s in small]
        self.targets = [int(t) for t in targets]
        self.gain = float(10.0 ** (float(gain_db) / 20.0))
        sos_lp, sos_hp = design_lr4_crossover(xover_hz, sample_rate)
        nc = min(FOLD_CHUNK, int(max_block))
        self.nc = nc
        self.lp = _BlockSOS(sos_lp, nc)
        self.hp = _BlockSOS(sos_hp, nc)
        s_n = len(self.small)
        ns = self.lp.n_state
        self.s_lp = np.zeros((ns, s_n))
        self.s_hp = np.zeros((ns, s_n))
        self._s_new = np.zeros((ns, s_n))
        self._s_tmp = np.zeros((ns, s_n))
        self._x = np.zeros((nc, s_n))
        self._y_lp = np.zeros((nc, s_n))
        self._y_hp = np.zeros((nc, s_n))
        self._tmp = np.zeros((nc, s_n))
        self._bass = np.zeros(nc)
        self._bt = np.zeros(nc)
        self.prepare(nc)

    def prepare(self, m):
        self.lp.block(m)
        self.hp.block(m)

    def reset(self):
        self.s_lp.fill(0.0)
        self.s_hp.fill(0.0)

    def _filter(self, bs, s, y, m):
        r, apow = bs.block(m)
        x = self._x[:m]
        np.matmul(bs.t[:m, :m], x, out=y[:m])
        np.matmul(bs.z[:m], s, out=self._tmp[:m])
        np.add(y[:m], self._tmp[:m], out=y[:m])
        np.matmul(r, x, out=self._s_new)
        np.matmul(apow, s, out=self._s_tmp)
        np.add(self._s_new, self._s_tmp, out=s)

    def process(self, feeds, n):
        """In place on `feeds` (>= n rows, S columns, float64)."""
        pos = 0
        while pos < n:
            m = min(self.nc, n - pos)
            for j, ch in enumerate(self.small):
                self._x[:m, j] = feeds[pos:pos + m, ch]
            self._filter(self.lp, self.s_lp, self._y_lp, m)
            self._filter(self.hp, self.s_hp, self._y_hp, m)
            for j, ch in enumerate(self.small):
                feeds[pos:pos + m, ch] = self._y_hp[:m, j]
            np.add.reduce(self._y_lp[:m], axis=1, out=self._bass[:m])
            np.multiply(self._bass[:m], self.gain, out=self._bt[:m])
            for t in self.targets:
                np.add(feeds[pos:pos + m, t], self._bt[:m], out=feeds[pos:pos + m, t])
            pos += m


class LiveSpeakerRenderer:
    """Real-time N-speaker desk renderer (4 quad, 6 hex, later 8)."""

    def __init__(self, speakers, sample_rate, params=None, max_block=1024, max_sources=128,
                 listener=None, fold=True, fold_gain_db=None, xover_hz=None, master_gain=1.0,
                 whole_sample_delay=None, speaker_set=None):
        spks = [s.clone() for s in speakers]
        if speaker_set is not None:
            if len(spks) != speaker_set.n_channels:
                raise ValueError(
                    "LiveSpeakerRenderer expected %d speakers for %s, got %d"
                    % (speaker_set.n_channels, speaker_set.name, len(spks))
                )
            self.speaker_set = speaker_set
        else:
            if len(spks) not in SPEAKER_SET_BY_CHANNELS:
                raise ValueError(
                    "LiveSpeakerRenderer needs a supported speaker count (%s), got %d"
                    % (tuple(SPEAKER_SET_BY_CHANNELS), len(spks))
                )
            self.speaker_set = speaker_set_for_speakers(spks)
        self.n_speakers = len(spks)
        n_spk = self.n_speakers
        self.sample_rate = float(sample_rate)
        self.max_block = int(max_block)
        self.max_sources = int(max_sources)
        if self.max_block < 1 or self.max_sources < 1:
            raise ValueError("max_block and max_sources must be >= 1")
        self.params = params.clone() if isinstance(params, ParameterSet) else ParameterSet()
        self.speakers = spks
        self.master_gain = float(master_gain)

        is_full_range_set = bool(self.speaker_set is not None and self.speaker_set.full_range)
        if whole_sample_delay is None:
            self.whole_sample_delay = bool(self.speaker_set is not None and self.speaker_set.whole_sample_delay)
        else:
            self.whole_sample_delay = bool(whole_sample_delay)

        self.xover_hz = float(xover_hz) if xover_hz is not None else float(self.params["quad_xover_hz"])
        if not is_full_range_set:
            self.params["xover_hz"] = self.xover_hz
        self.listener = listener if listener is not None else ListenerSpec()
        self.engine = SpatialPannerEngine(spks, self.listener, self.params)
        self._smooth = True

        mb, ms = self.max_block, self.max_sources
        self._prev = np.zeros((ms, n_spk), dtype=np.float32)
        self._g1 = np.zeros((ms, n_spk), dtype=np.float32)
        self._dg = np.zeros((ms, n_spk), dtype=np.float32)
        self._has = np.zeros(ms, dtype=bool)
        self._act = np.zeros(ms, dtype=bool)
        self._nf = np.zeros(ms, dtype=bool)
        self._nb = np.zeros(ms, dtype=bool)
        self._nz = np.zeros(ms * mb, dtype=bool)
        self._ramp = np.zeros(mb, dtype=np.float64)
        self._ramp32 = np.zeros(mb, dtype=np.float32)
        self._arange = np.arange(mb, dtype=np.float64)
        self._ramp_n = -1
        self._y0 = np.zeros(n_spk * mb, dtype=np.float32)
        self._y1 = np.zeros(n_spk * mb, dtype=np.float32)

        self._feeds = np.zeros((mb, n_spk), dtype=np.float64)
        self._tmp = np.zeros(mb, dtype=np.float64)
        self._trims = [(float(s.polarity) * 10.0 ** (float(s.gain_db) / 20.0) if s.enabled else 0.0) for s in spks]
        self._hl = []
        self._steps = []
        self._ext = []
        self._tail = []
        for s in spks:
            d_samp = float(s.delay_ms) * self.sample_rate / 1000.0
            if self.whole_sample_delay:
                d_int = max(0, int(round(d_samp)))
                self._hl.append(d_int)
                self._steps.append([(1.0, 0)])
                self._ext.append(np.zeros(d_int + mb, dtype=np.float64))
                self._tail.append(np.zeros(d_int, dtype=np.float64))
            else:
                b, w = lagrange3_static_taps(d_samp)
                hl = b + 3
                self._hl.append(hl)
                self._steps.append([(float(w[k]), hl - (b + k)) for k in range(4) if float(w[k]) != 0.0])
                self._ext.append(np.zeros(hl + mb, dtype=np.float64))
                self._tail.append(np.zeros(hl, dtype=np.float64))

        self._fold = None
        self._fold_active = False
        fold_db = FOLD_GAIN_DB if fold_gain_db is None else float(fold_gain_db)
        if fold and (not is_full_range_set) and bool(self.params["bass_mgmt_enabled"]):
            small = [i for i, s in enumerate(spks) if s.enabled and getattr(s, "small", False)]
            targets = [i for i, s in enumerate(spks) if s.enabled and not getattr(s, "small", False)]
            if small and targets:
                self._fold = _LiveFold(small, targets, self.xover_hz, self.sample_rate, fold_db, mb)
                self._fold_active = True

    def reset(self):
        self._prev.fill(0.0)
        self._has.fill(False)
        for e in self._ext:
            e.fill(0.0)
        if self._fold is not None:
            self._fold.reset()

    def reset_source(self, slot):
        self._has[int(slot)] = False

    def prepare(self, sizes):
        if self._fold is None:
            return
        for n in sizes:
            n = int(n)
            full, rem = divmod(n, self._fold.nc)
            if full:
                self._fold.prepare(self._fold.nc)
            if rem:
                self._fold.prepare(rem)

    def spread_degs_for(self, track_spreads):
        base = float(self.params["vbap_spread_deg"])
        return np.maximum(base, np.asarray(track_spreads, dtype=np.float64) * 90.0)

    def process(self, sources, positions, out, spread_degs=None):
        k = sources.shape[0]
        gains = self.compute_gains(positions, spread_degs) if k else np.zeros((self.n_speakers, 0), np.float32)
        return self.process_with_gains(sources, gains, out)

    def compute_gains(self, positions, spread_degs=None):
        pos = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
        if spread_degs is None:
            return self.engine.compute_gain_matrix(pos, include_distance=True)
        sd = np.asarray(spread_degs, dtype=np.float64).reshape(-1)
        wide = sd > float(self.params["vbap_spread_deg"]) + 1e-9
        if not wide.any():
            return self.engine.compute_gain_matrix(pos, include_distance=True)
        if wide.all():
            return self.engine.compute_gain_matrix(pos, include_distance=True, spread_degs=sd)
        g = np.zeros((self.n_speakers, pos.shape[0]), dtype=np.float32)
        g[:, ~wide] = self.engine.compute_gain_matrix(pos[~wide], include_distance=True)
        g[:, wide] = self.engine.compute_gain_matrix(pos[wide], include_distance=True, spread_degs=sd[wide])
        return g

    def _set_ramp(self, n):
        if n != self._ramp_n:
            step = 1.0 / (n - 1) if n > 1 else 0.0
            np.multiply(self._arange[:n], step, out=self._ramp[:n])
            np.copyto(self._ramp32[:n], self._ramp[:n], casting="same_kind")
            self._ramp_n = n

    def process_with_gains(self, sources, gains, out, pre_cal_add=None, pdc_ring=None, pdc_samples=0):
        """Same as `process` with the `(S, K)` gain matrix already computed. No allocation."""
        k, n = sources.shape
        n_spk = self.n_speakers
        if n > self.max_block or k > self.max_sources:
            raise ValueError("block %d x %d sources exceeds max_block %d / max_sources %d"
                             % (n, k, self.max_block, self.max_sources))
        if out.shape[0] < n or out.shape[1] != n_spk:
            raise ValueError("out must be at least (%d, %d)" % (n, n_spk))
        if n == 0:
            return out[:0]
        y0 = self._y0[:n_spk * n].reshape(n_spk, n)
        if k:
            self._mix(sources, gains, k, n)
        else:
            y0.fill(0.0)
        if pdc_ring is not None and pdc_samples > 0:
            pdc_ring.process_channels_first_inplace(y0, n, pdc_samples)
        if pre_cal_add is not None:
            y0 += pre_cal_add[:n, :n_spk].T

        feeds = self._feeds
        tmp = self._tmp[:n]
        if self.whole_sample_delay:
            for ch in range(n_spk):
                d = self._hl[ch]
                dst = feeds[:n, ch]
                if d == 0:
                    np.copyto(dst, y0[ch])
                else:
                    ext = self._ext[ch]
                    np.copyto(ext[d:d + n], y0[ch])
                    np.copyto(dst, ext[:n])
                    tail = self._tail[ch]
                    np.copyto(tail, ext[n:n + d])
                    np.copyto(ext[:d], tail)
                trim = self._trims[ch]
                if trim != 1.0:
                    np.multiply(dst, trim, out=dst)
        else:
            for ch in range(n_spk):
                hl = self._hl[ch]
                ext = self._ext[ch]
                np.copyto(ext[hl:hl + n], y0[ch])
                dst = feeds[:n, ch]
                first = True
                for wk, start in self._steps[ch]:
                    if first:
                        np.multiply(ext[start:start + n], wk, out=dst)
                        first = False
                    else:
                        np.multiply(ext[start:start + n], wk, out=tmp)
                        np.add(dst, tmp, out=dst)
                if first:
                    dst.fill(0.0)
                tail = self._tail[ch]
                np.copyto(tail, ext[n:n + hl])
                np.copyto(ext[:hl], tail)
                np.multiply(dst, self._trims[ch], out=dst)
        if self._fold_active:
            self._fold.process(feeds, n)
        if self.master_gain != 1.0:
            np.multiply(feeds[:n], self.master_gain, out=feeds[:n])
        np.copyto(out[:n], feeds[:n], casting="same_kind")
        return out[:n]

    def _mix(self, sources, gains, k, n):
        n_spk = self.n_speakers
        nz = self._nz[:k * n].reshape(k, n)
        np.not_equal(sources, 0.0, out=nz)
        act = self._act[:k]
        np.logical_or.reduce(nz, axis=1, out=act)
        has = self._has[:k]
        prev = self._prev[:k]
        g1 = self._g1[:k]
        np.copyto(g1, gains.T)
        if self._smooth:
            np.logical_not(has, out=self._nb[:k])
            np.logical_and(act, self._nb[:k], out=self._nf[:k])
            np.copyto(prev, g1, where=self._nf[:k, None])
            np.subtract(g1, prev, out=self._dg[:k])
        else:
            np.copyto(prev, g1)
            self._dg[:k].fill(0.0)
        self._set_ramp(n)
        y0 = self._y0[:n_spk * n].reshape(n_spk, n)
        y1 = self._y1[:n_spk * n].reshape(n_spk, n)
        np.matmul(prev.T, sources, out=y0)
        np.matmul(self._dg[:k].T, sources, out=y1)
        ramp = self._ramp32[:n]
        for ch in range(n_spk):
            np.multiply(y1[ch], ramp, out=y1[ch])
            np.add(y0[ch], y1[ch], out=y0[ch])
        np.logical_or(has, act, out=has)
        np.copyto(prev, g1, where=act[:, None])


GROUP_RAMP_SEC = 0.030


class _GainRamp:
    """One linear gain that glides to a new target over `n_ramp` samples, block after block."""

    def __init__(self, value, n_ramp, max_block):
        self.n_ramp = max(1, int(n_ramp))
        self.cur = float(value)
        self.tgt = float(value)
        self.step = 0.0
        self.left = 0
        self._idx = np.arange(1, max(int(max_block), self.n_ramp) + 1, dtype=np.float32)

    def snap(self, value):
        self.cur = self.tgt = float(value)
        self.step = 0.0
        self.left = 0

    def set_target(self, value):
        value = float(value)
        if value == self.tgt:
            return
        self.tgt = value
        self.step = (value - self.cur) / self.n_ramp
        self.left = self.n_ramp

    @property
    def ramping(self):
        return self.left > 0

    def fill(self, out, n):
        m = min(int(n), self.left)
        head = out[:m]
        np.multiply(self._idx[:m], self.step, out=head)
        head += self.cur
        if m < n:
            out[m:n] = self.tgt
        self.left -= m
        if self.left <= 0:
            self.left = 0
            self.cur = self.tgt
        else:
            self.cur += self.step * m


class QuadGroupGains:
    """Smoothed per-pair speaker group gains (2 groups for Quad, 3 groups for Hex)."""

    def __init__(self, sample_rate, max_block, front=1.0, rear=1.0,
                 group_cols=((0, 1), (2, 3)), initial_gains=None):
        n = int(round(GROUP_RAMP_SEC * float(sample_rate)))
        self.group_cols = tuple(tuple(int(c) for c in gc) for gc in group_cols)
        if initial_gains is None:
            if len(self.group_cols) == 2:
                init = (float(front), float(rear))
            else:
                init = tuple(1.0 for _ in self.group_cols)
        else:
            init = tuple(float(g) for g in initial_gains)
            if len(init) != len(self.group_cols):
                raise ValueError("initial_gains length must match group_cols")
        self.ramps = [_GainRamp(v, n, max_block) for v in init]
        self._slices = []
        for cols in self.group_cols:
            if len(cols) >= 1 and list(cols) == list(range(cols[0], cols[0] + len(cols))):
                self._slices.append((cols[0], cols[0] + len(cols)))
            else:
                self._slices.append(None)
        self._g = np.empty(int(max_block), dtype=np.float32)
        self._started = False

    @property
    def front(self):
        return self.ramps[0]

    @property
    def rear(self):
        return self.ramps[-1]

    def snap_group_gains(self, gains):
        for ramp, val in zip(self.ramps, gains):
            ramp.snap(val)
        self._started = True

    def set_group_gains(self, gains):
        if not self._started:
            self.snap_group_gains(gains)
            return
        for ramp, val in zip(self.ramps, gains):
            ramp.set_target(val)

    def snap(self, front, rear):
        self.snap_group_gains((front, rear))

    def set_gains(self, front, rear):
        self.set_group_gains((front, rear))

    def apply(self, q, frames):
        n = int(frames)
        if n <= 0:
            return
        for ramp, slc, cols in zip(self.ramps, self._slices, self.group_cols):
            if ramp.ramping:
                g = self._g
                ramp.fill(g, n)
                if slc is not None:
                    sub = q[:n, slc[0]:slc[1]]
                    np.multiply(sub, g[:n, None], out=sub)
                else:
                    for c in cols:
                        np.multiply(q[:n, c], g[:n], out=q[:n, c])
            elif ramp.cur != 1.0:
                if slc is not None:
                    sub = q[:n, slc[0]:slc[1]]
                    np.multiply(sub, ramp.cur, out=sub)
                else:
                    for c in cols:
                        np.multiply(q[:n, c], ramp.cur, out=q[:n, c])
