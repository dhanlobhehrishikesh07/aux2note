"""Desk Quad Phase D1b: live 4-speaker renderer core (FL FR RL RR).

`LiveSpeakerRenderer` is the real-time twin of `spatial_export.render_quad_bed`.
For the same scene and the same block size it gives the same samples (tests: within
1e-5 before any limiter).  It is pure DSP: no master FX, no limiter, no group gains, no
channel swapping (the output router does that), no `audio_engine.py`, no Tk.

Signal path per block (same order as `render_quad_bed`):

  sources (K x N, mono, float32)
    -> gains G (4 x K) from `SpatialPannerEngine.compute_gain_matrix` (once per block)
    -> smoothed across blocks: g[n] = g_prev + (g_new - g_prev) * ramp[n], ramp = linspace(0, 1, N)
       (a source whose block is exactly zero contributes nothing and keeps its previous gains)
    -> 4 speaker feeds  Y = G_prev X + ramp * ((G_new - G_prev) X)   (two small matmuls)
    -> per-speaker constant Lagrange-3 delay (delay_ms), then trim (polarity * 10^(gain_db/20))
    -> bass fold: the `small` speakers (Casio) keep the high band of an LR4 split, the low band
       is added to every non-small speaker (FL, FR) at -3 dB each
    -> master_gain -> `out` (N x 4 float32, logical columns FL FR RL RR)

No allocation after `__init__`, apart from tiny view objects: every buffer is preallocated
with `max_block` / `max_sources`.  The one lazy step is the first use of a new block length
for the fold (a 4 x 4 / chunk-size matrix is cached per length): call `prepare(sizes)` once,
or run a few blocks, before the real-time loop.  The panner call inside `process()`
(`compute_gain_matrix`) allocates inside the panner; `process_with_gains()` is the part that
does not, and is the one the no-allocation test measures.

The LR4 fold filter is exact, not an approximation.  `scipy.signal.sosfilt` allocates its
output, so the two LR4 sections are written as a block state-space system, probed from
`sosfilt` itself (one-sample map A, B, C, D of its transposed direct form II states):
    y_block = T x_block + Z s,        s_next = A^m s + R x_block
with `T` the lower-triangular Toeplitz matrix of the impulse response, `Z[i] = C A^i`,
`R[:, j] = A^(m-1-j) B`, all float64.  Blocks are processed in chunks of `FOLD_CHUNK`
frames so the matrices stay small.  It equals the whole-signal LR4 to about 1e-10.
"""

import math

import numpy as np
from scipy.signal import sosfilt

from spatial_calibration import FOLD_GAIN_DB, design_lr4_crossover
from spatial_export import lagrange3_static_taps
from spatial_panner import SpatialPannerEngine
from spatial_params import ParameterSet
from spatial_scene import ListenerSpec

FOLD_CHUNK = 256          # frames per fold chunk (matrix size FOLD_CHUNK x FOLD_CHUNK)
N_SPEAKERS = 4            # FL FR RL RR


# --------------------------------------------------------------------------- #
# Exact block form of an SOS cascade (the LR4 low-pass or high-pass)
# --------------------------------------------------------------------------- #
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
        self.z = np.zeros((nc, n_st))          # zero-input response of the state
        self.q = np.zeros((n_st, nc))          # q[:, m] = A^m B
        h = np.zeros(nc)                       # impulse response
        h[0] = d1
        pw = np.eye(n_st)                      # A^i
        v = b1.copy()                          # A^i B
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
        """In place on `feeds` (>= n rows, 4 columns, float64)."""
        pos = 0
        while pos < n:
            m = min(self.nc, n - pos)
            for j, ch in enumerate(self.small):
                self._x[:m, j] = feeds[pos:pos + m, ch]
            self._filter(self.lp, self.s_lp, self._y_lp, m)
            self._filter(self.hp, self.s_hp, self._y_hp, m)
            for j, ch in enumerate(self.small):
                feeds[pos:pos + m, ch] = self._y_hp[:m, j]
            np.sum(self._y_lp[:m], axis=1, out=self._bass[:m])
            np.multiply(self._bass[:m], self.gain, out=self._bt[:m])
            for t in self.targets:
                np.add(feeds[pos:pos + m, t], self._bt[:m], out=feeds[pos:pos + m, t])
            pos += m


# --------------------------------------------------------------------------- #
# The renderer
# --------------------------------------------------------------------------- #
class LiveSpeakerRenderer:
    """Real-time desk quad renderer. See the module docstring.

    `speakers`: four `SpeakerSpec` in the order FL FR RL RR.  `params`: a `ParameterSet`
    (panner, spread, distance law, `bass_mgmt_enabled`, `quad_xover_hz`).  `xover_hz`
    overrides `params["quad_xover_hz"]`.  The layout is read once in `__init__`; build a new
    renderer when the layout or the crossover changes.
    """

    def __init__(self, speakers, sample_rate, params=None, max_block=1024, max_sources=128,
                 listener=None, fold=True, fold_gain_db=None, xover_hz=None, master_gain=1.0):
        spks = [s.clone() for s in speakers]
        if len(spks) != N_SPEAKERS:
            raise ValueError("LiveSpeakerRenderer needs exactly 4 speakers in order FL FR RL RR, got %d"
                             % len(spks))
        self.sample_rate = float(sample_rate)
        self.max_block = int(max_block)
        self.max_sources = int(max_sources)
        if self.max_block < 1 or self.max_sources < 1:
            raise ValueError("max_block and max_sources must be >= 1")
        self.params = params.clone() if isinstance(params, ParameterSet) else ParameterSet()
        self.speakers = spks
        self.master_gain = float(master_gain)
        self.xover_hz = float(xover_hz) if xover_hz is not None else float(self.params["quad_xover_hz"])
        self.params["xover_hz"] = self.xover_hz
        self.listener = listener if listener is not None else ListenerSpec()
        self.engine = SpatialPannerEngine(spks, self.listener, self.params)
        self._smooth = True

        mb, ms = self.max_block, self.max_sources
        # gains and sources
        self._prev = np.zeros((ms, 4), dtype=np.float32)
        self._g1 = np.zeros((ms, 4), dtype=np.float32)
        self._dg = np.zeros((ms, 4), dtype=np.float32)
        self._has = np.zeros(ms, dtype=bool)
        self._act = np.zeros(ms, dtype=bool)
        self._nf = np.zeros(ms, dtype=bool)
        self._nb = np.zeros(ms, dtype=bool)
        self._nz = np.zeros(ms * mb, dtype=bool)      # flat: a contiguous (k, n) view per block
        self._ramp = np.zeros(mb, dtype=np.float64)
        self._ramp32 = np.zeros(mb, dtype=np.float32)
        self._arange = np.arange(mb, dtype=np.float64)
        self._ramp_n = -1
        self._y0 = np.zeros(4 * mb, dtype=np.float32)      # flat: a contiguous (4, n) view per block
        self._y1 = np.zeros(4 * mb, dtype=np.float32)
        # per-speaker delay and trim
        self._feeds = np.zeros((mb, 4), dtype=np.float64)
        self._tmp = np.zeros(mb, dtype=np.float64)
        self._trims = [float(s.polarity) * 10.0 ** (float(s.gain_db) / 20.0) for s in spks]
        self._hl = []
        self._steps = []
        self._ext = []
        self._tail = []
        for s in spks:
            b, w = lagrange3_static_taps(float(s.delay_ms) * self.sample_rate / 1000.0)
            hl = b + 3
            self._hl.append(hl)
            self._steps.append([(float(w[k]), hl - (b + k)) for k in range(4) if float(w[k]) != 0.0])
            self._ext.append(np.zeros(hl + mb, dtype=np.float64))
            self._tail.append(np.zeros(hl, dtype=np.float64))
        # bass fold
        self._fold = None
        self._fold_active = False
        fold_db = FOLD_GAIN_DB if fold_gain_db is None else float(fold_gain_db)
        if fold and bool(self.params["bass_mgmt_enabled"]):
            small = [i for i, s in enumerate(spks) if s.enabled and getattr(s, "small", False)]
            targets = [i for i, s in enumerate(spks) if s.enabled and not getattr(s, "small", False)]
            if small and targets:
                self._fold = _LiveFold(small, targets, self.xover_hz, self.sample_rate, fold_db, mb)
                self._fold_active = True

    # ------------------------------------------------------------------ #
    def reset(self):
        """Clear all state (gain memory, delay lines, filter states)."""
        self._prev.fill(0.0)
        self._has.fill(False)
        for e in self._ext:
            e.fill(0.0)
        if self._fold is not None:
            self._fold.reset()

    def reset_source(self, slot):
        """Forget the previous gains of one source slot (a new source starts without a ramp)."""
        self._has[int(slot)] = False

    def prepare(self, sizes):
        """Pre-build the per-length fold matrices for the block sizes that will be used."""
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
        """Per-source spread in degrees as `render_quad_bed` uses it: max(vbap_spread_deg, spread * 90)."""
        base = float(self.params["vbap_spread_deg"])
        return np.maximum(base, np.asarray(track_spreads, dtype=np.float64) * 90.0)

    # ------------------------------------------------------------------ #
    def process(self, sources, positions, out, spread_degs=None):
        """Render one block. `sources` (K, N) float32, `positions` (K, 3) world coordinates,
        `out` (>= N, 4) float32 preallocated. Fills `out[:N]` and returns it.
        The panner call allocates; use `process_with_gains` for the allocation-free part."""
        k = sources.shape[0]
        gains = self.compute_gains(positions, spread_degs) if k else np.zeros((N_SPEAKERS, 0), np.float32)
        return self.process_with_gains(sources, gains, out)

    def compute_gains(self, positions, spread_degs=None):
        """`(4, K)` float32 gain matrix. Sources at the default spread go through one batched
        panner call; only the sources with a wider spread (`spread_degs` above
        `vbap_spread_deg`) take the per-source path, which costs a Python call each."""
        pos = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
        if spread_degs is None:
            return self.engine.compute_gain_matrix(pos, include_distance=True)
        sd = np.asarray(spread_degs, dtype=np.float64).reshape(-1)
        wide = sd > float(self.params["vbap_spread_deg"]) + 1e-9
        if not wide.any():
            return self.engine.compute_gain_matrix(pos, include_distance=True)
        if wide.all():
            return self.engine.compute_gain_matrix(pos, include_distance=True, spread_degs=sd)
        g = np.zeros((N_SPEAKERS, pos.shape[0]), dtype=np.float32)
        g[:, ~wide] = self.engine.compute_gain_matrix(pos[~wide], include_distance=True)
        g[:, wide] = self.engine.compute_gain_matrix(pos[wide], include_distance=True, spread_degs=sd[wide])
        return g

    def _set_ramp(self, n):
        if n != self._ramp_n:
            step = 1.0 / (n - 1) if n > 1 else 0.0
            np.multiply(self._arange[:n], step, out=self._ramp[:n])
            np.copyto(self._ramp32[:n], self._ramp[:n], casting="same_kind")
            self._ramp_n = n

    def process_with_gains(self, sources, gains, out):
        """Same as `process` with the `(4, K)` gain matrix already computed. No allocation."""
        k, n = sources.shape
        if n > self.max_block or k > self.max_sources:
            raise ValueError("block %d x %d sources exceeds max_block %d / max_sources %d"
                             % (n, k, self.max_block, self.max_sources))
        if out.shape[0] < n or out.shape[1] != N_SPEAKERS:
            raise ValueError("out must be at least (%d, 4)" % n)
        if n == 0:
            return out[:0]
        y0 = self._y0[:4 * n].reshape(4, n)             # channel-major: row ch is contiguous
        if k:
            self._mix(sources, gains, k, n)
        else:
            y0.fill(0.0)

        feeds = self._feeds
        tmp = self._tmp[:n]
        for ch in range(N_SPEAKERS):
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
        np.copyto(out[:n], feeds[:n], casting="same_kind")      # float64 -> float32, no ufunc buffer
        return out[:n]

    def _mix(self, sources, gains, k, n):
        """Smoothed `G @ sources` into `self._y0` as a contiguous (4, n) float32 view."""
        nz = self._nz[:k * n].reshape(k, n)       # contiguous out: a sliced 2-D out makes NumPy buffer
        np.not_equal(sources, 0.0, out=nz)
        act = self._act[:k]
        np.any(nz, axis=1, out=act)
        has = self._has[:k]
        prev = self._prev[:k]
        g1 = self._g1[:k]
        np.copyto(g1, gains.T)
        if self._smooth:
            np.logical_not(has, out=self._nb[:k])
            np.logical_and(act, self._nb[:k], out=self._nf[:k])
            np.copyto(prev, g1, where=self._nf[:k, None])       # first block of a source: no ramp
            np.subtract(g1, prev, out=self._dg[:k])
        else:
            np.copyto(prev, g1)
            self._dg[:k].fill(0.0)
        self._set_ramp(n)
        y0 = self._y0[:4 * n].reshape(4, n)
        y1 = self._y1[:4 * n].reshape(4, n)
        np.matmul(prev.T, sources, out=y0)                      # G_prev @ X
        np.matmul(self._dg[:k].T, sources, out=y1)              # (G_new - G_prev) @ X
        ramp = self._ramp32[:n]
        for ch in range(4):                                     # row by row: no broadcast buffer
            np.multiply(y1[ch], ramp, out=y1[ch])
            np.add(y0[ch], y1[ch], out=y0[ch])
        np.logical_or(has, act, out=has)
        np.copyto(prev, g1, where=act[:, None])                  # silent sources keep their gains


# --------------------------------------------------------------------------- #
# Desk Quad Phase D3: the three level sliders as two smoothed group gains
# --------------------------------------------------------------------------- #
GROUP_RAMP_SEC = 0.030     # a slider move reaches its new gain in about 30 ms (plan section 13)


class _GainRamp:
    """One linear gain that glides to a new target over `n_ramp` samples, block after block.

    A new target starts a fresh straight ramp from wherever the gain is now (so a drag that
    changes the target on every block never jumps); the step per sample is
    `(target - current) / n_ramp`. All buffers are preallocated; `fill` writes the gain curve of
    the next `n` samples into `out`.
    """

    def __init__(self, value, n_ramp, max_block):
        self.n_ramp = max(1, int(n_ramp))
        self.cur = float(value)
        self.tgt = float(value)
        self.step = 0.0
        self.left = 0
        self._idx = np.arange(1, max(int(max_block), self.n_ramp) + 1, dtype=np.float32)

    def snap(self, value):
        """Jump to `value` at once (first block, no fade-in)."""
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
        """Gain of the next `n` samples into `out[:n]` (float32). Call only while `ramping`."""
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
    """Front (FL FR) and rear (RL RR) group gains, each smoothed over about 30 ms.

    `set_gains(front, rear)` takes linear gains (from `desk_quad.quad_group_gains_db`) and may be
    called every block: an unchanged value costs two float compares. `apply(q, frames)` scales
    the columns of `q` in place. A gain that is exactly 1.0 and not moving leaves its columns
    untouched, so with Common 0 dB and CTK 0 dB the rear pair is bit-identical to the unscaled
    signal. No allocation after `__init__` (apart from the small view objects of the slices).
    """

    def __init__(self, sample_rate, max_block, front=1.0, rear=1.0):
        n = int(round(GROUP_RAMP_SEC * float(sample_rate)))
        self.front = _GainRamp(front, n, max_block)
        self.rear = _GainRamp(rear, n, max_block)
        self._g = np.empty(int(max_block), dtype=np.float32)
        self._started = False

    def snap(self, front, rear):
        self.front.snap(front)
        self.rear.snap(rear)
        self._started = True

    def set_gains(self, front, rear):
        if not self._started:
            self.snap(front, rear)          # the first value after a (re)build has no ramp
            return
        self.front.set_target(front)
        self.rear.set_target(rear)

    def apply(self, q, frames):
        n = int(frames)
        if n <= 0:
            return
        for ramp, c0 in ((self.front, 0), (self.rear, 2)):
            cols = q[:n, c0:c0 + 2]
            if ramp.ramping:
                g = self._g
                ramp.fill(g, n)
                np.multiply(cols, g[:n, None], out=cols)
            elif ramp.cur != 1.0:
                np.multiply(cols, ramp.cur, out=cols)
