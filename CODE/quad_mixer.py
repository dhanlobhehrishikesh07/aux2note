"""Desk Quad Phase D2a: glue between `audio_engine.py` and `LiveSpeakerRenderer`.

Kept out of `audio_engine.py` on purpose: the engine only gets small hooks, so every
non-quad mode stays bit-exact by construction.

Two things live here:

* `quad_decision(scene, channels_out)`: is quad mode wanted right now?  Returns
  `(signature, None)` when yes, `(None, reason)` when no.  The signature is a plain tuple of
  everything the renderer was built from (speakers, listener, all registry values), so the
  engine can tell, once per block and without allocation worth mentioning, that the renderer
  is out of date and must be rebuilt (on the UI thread, never in the callback).
* `QuadMixer`: owns one `LiveSpeakerRenderer`, the source matrix, the stable source slots and
  the gain cache.  The callback fills one row per source, the mixer computes panner gains only
  for sources whose position or spread changed since the last block (gain reuse, the D1b open
  point), then calls `renderer.process_with_gains`.

Source slots.  The renderer smooths gains per source slot, so a track must keep the same slot
from block to block.  A 3D track uses one slot (kind `KIND_3D`).  A track that is not 3D
(its `spatial` is off, or the scene is off) uses two slots with fixed unit gains, `KIND_L`
-> FL and `KIND_R` -> FR; its row is `samples * left_gain` / `samples * right_gain`, so the
plain stereo pan, mute, solo and 8 ms gain glide of the stereo path are kept, and the track
still goes through the speaker delay, trim and bass fold.  Slots are freed when the track is no
longer in the engine's track tuple and reused after `reset_source`.
"""

import numpy as np

import desk_quad as dq
from spatial_quad_live import LiveSpeakerRenderer, QuadGroupGains

AMBIENCE_KEY = "quad_rear_ambience_db"
AMBIENCE_OFF_DB = -24.0    # the bottom of the range means OFF (Phase D2b)
LEVEL_KEYS = dq.LEVEL_KEYS  # quad_level_common_db / altec_db / ctk_db (Phase D3)
LIVE_KEYS = frozenset((AMBIENCE_KEY,) + tuple(LEVEL_KEYS))   # read every block, not in the signature
LIMITER_KNEE = 0.8         # same knee as effects.soft_limit

KIND_3D = 0
KIND_L = 1
KIND_R = 2
SPEAKER_IDS = ("FL", "FR", "RL", "RR")
MAX_SOURCES = 512          # slots (a non-3D track takes two)
MIN_MAX_BLOCK = 2048       # the renderer is built for at least this block length


def quad_reason(scene, channels_out):
    """None if quad mode is wanted, else the reason it is not. Cheap (no allocation worth
    mentioning), so the audio callback can call it every block.

    Wanted only when `output_mode` is `multi_speakers`, the stream really opened with at least
    4 output channels and the layout is a desk quad (preset `desk_quad_*`, or `custom` after a hand
    edit, with exactly the speakers FL FR RL RR).
    """
    ps = getattr(scene, "params", None)
    if ps is None:
        return "the scene has no spatial parameters"
    if str(ps["output_mode"]) != "multi_speakers":
        return "output mode is %s, not multi_speakers" % str(ps["output_mode"])
    if int(channels_out) < 4:
        return ("the stream has %d output channel(s), 4 are needed (set Output channels to 4)"
                % int(channels_out))
    if int(channels_out) == 6:
        # H2: columns 2 and 3 of a 5.1 device are Center and LFE, so quad must not write there.
        return "the stream has 6 output channels (5.1), set Output channels to 4 for the desk quad"
    preset = str(getattr(scene, "layout_preset", ""))
    # Moving a speaker by hand in the Layout tab turns any preset into "custom": that stays a
    # desk quad as long as the four speakers are still FL FR RL RR (checked below).
    if not (preset.startswith("desk_quad_") or preset == "custom"):
        return "the speaker layout is %r, not a desk quad preset" % preset
    spks = scene.speakers
    if len(spks) != 4 or tuple(s.id for s in spks) != SPEAKER_IDS:
        return "the desk quad layout needs exactly the speakers FL FR RL RR"
    return None


def levels_active(scene, channels_out, stream_active=True):
    """True when the three level sliders act on the sound right now: the stream is running and
    quad mode is wanted. Otherwise the sliders are 'stored only' (the UI says so)."""
    return bool(stream_active) and quad_reason(scene, channels_out) is None


def quad_decision(scene, channels_out):
    """`(signature, None)` if quad mode is wanted, else `(None, reason)`. The signature is a plain
    tuple of everything the renderer is built from (speakers, listener, every registry value);
    when it differs from the built renderer's signature the renderer is rebuilt (UI thread)."""
    reason = quad_reason(scene, channels_out)
    if reason is not None:
        return None, reason
    ps = scene.params
    lis = scene.listener
    sig = (
        tuple((s.x, s.y, s.z, s.delay_ms, s.gain_db, s.polarity, s.enabled, s.small, s.aim_vector)
              for s in scene.speakers),
        (lis.x, lis.y, lis.z, lis.orientation),
        # every registry value except the ones read live each block: the rear ambience
        # (QuadMixer.set_ambience) and the three level sliders (QuadMixer.set_levels), so moving
        # one never rebuilds the renderer or resets the delay lines
        tuple(v for k, v in ps._values.items() if k not in LIVE_KEYS),
    )
    return sig, None


def ambience_gain(db):
    """Linear gain of the rear ambience for a setting in dB; 0.0 when it is off (<= -24 dB)."""
    db = float(db)
    if db <= AMBIENCE_OFF_DB:
        return 0.0
    return float(10.0 ** (db / 20.0))


class LinkedLimiter:
    """Zero-latency soft limiter driven by the loudest of the four channels (Phase D2b).

    One gain per sample, `soft(peak) / peak` with the same curve as `effects.soft_limit`
    (pass below the knee, tanh above it, never past 1.0), applied to all four channels, so
    the ratios between FL FR RL RR do not change and the image does not shift when one
    channel is loud.  Every channel stays within +-1.0 because no channel is louder than the
    peak.  Below the knee the block is returned untouched.  All buffers are preallocated.
    """

    def __init__(self, max_block, knee=LIMITER_KNEE):
        self.knee = float(knee)
        self.room = 1.0 - self.knee
        mb = int(max_block)
        self._abs = np.empty((mb, 4), dtype=np.float32)
        self._pk = np.empty(mb, dtype=np.float32)
        self._lim = np.empty(mb, dtype=np.float32)
        self._g = np.empty(mb, dtype=np.float32)
        self._over = np.empty(mb, dtype=bool)
        self._col_pk = np.empty(4, dtype=np.float32)
        self.last_reduction = 1.0       # smallest gain of the last block (1.0 = untouched)

    def apply(self, q):
        """Limit `q` (frames, 4) float32 in place. Returns True when the limiter acted."""
        n = q.shape[0]
        a = self._abs[:n]
        np.abs(q, out=a)
        pk = self._pk[:n]
        np.max(a, axis=1, out=pk)
        if n == 0 or pk.max() <= self.knee:
            self.last_reduction = 1.0
            return False
        over = self._over[:n]
        np.greater(pk, self.knee, out=over)
        lim = self._lim[:n]
        np.subtract(pk, self.knee, out=lim)
        np.multiply(lim, 1.0 / self.room, out=lim)
        np.tanh(lim, out=lim)
        np.multiply(lim, self.room, out=lim)
        np.add(lim, self.knee, out=lim)
        g = self._g[:n]
        g.fill(1.0)
        np.divide(lim, pk, out=g, where=over)
        self.last_reduction = float(g.min())
        np.multiply(q, g[:, None], out=q)
        return True

    def column_peaks(self, q):
        """Peak of each of the 4 columns of `q` (frames, 4); returns a reused (4,) array."""
        n = q.shape[0]
        a = self._abs[:n]
        np.abs(q, out=a)
        np.max(a, axis=0, out=self._col_pk)
        return self._col_pk


class QuadMixer:
    """One live renderer plus the per-block bookkeeping. Audio thread: `begin_block`, `slot_for`,
    `row`, `add_3d`, `render`. UI thread: construction (`build`)."""

    def __init__(self, renderer, sig, block_size, max_sources=MAX_SOURCES):
        self.renderer = renderer
        self.sig = sig
        self.block_size = int(block_size)
        self.max_block = int(renderer.max_block)
        self.max_sources = int(max_sources)
        ms, mb = self.max_sources, self.max_block
        self.out = np.zeros((mb, 4), dtype=np.float32)
        self._src = np.zeros(ms * mb, dtype=np.float32)
        self._rows = None
        self._rows_n = -1
        self._gains = np.zeros((4, ms), dtype=np.float32)
        self._last_pos = np.zeros((ms, 3), dtype=np.float64)
        self._last_sd = np.zeros(ms, dtype=np.float64)
        self._cur_pos = np.zeros((ms, 3), dtype=np.float64)
        self._cur_sd = np.zeros(ms, dtype=np.float64)
        self._have = np.zeros(ms, dtype=bool)
        self._chg = []
        self._idx = np.empty(ms, dtype=np.intp)     # changed-slot list without allocating
        self.limiter = LinkedLimiter(mb)
        self.fxbuf = np.zeros((4, mb), dtype=np.float32)    # contiguous copy of one column for master FX
        self.groups = QuadGroupGains(renderer.sample_rate, mb)   # D3: front / rear level gains
        self._lv = None             # last (common, altec, ctk) seen, raw floats
        self.front_db = 0.0         # effective values after clamping, for the UI readout and tests
        self.rear_db = 0.0
        self.ambience_db = AMBIENCE_OFF_DB
        self._amb = 0.0             # linear rear gain of plain tracks (0.0 = off)
        self._slots = {}            # key -> (slot, track); the track reference keeps id() unique
        self._hi = 0                # rows in use: highest allocated slot + 1
        self._live = ()
        self._needs_reset = False
        self.gain_updates = 0       # sources whose gains went through the panner (tests, stats)

    # ------------------------------------------------------------------ #
    @classmethod
    def build(cls, scene, sig, sample_rate, block_size):
        """Build the renderer from the scene (UI thread). Calls `prepare([block_size])`."""
        mb = max(MIN_MAX_BLOCK, int(block_size))
        ps = scene.params.clone()
        rend = LiveSpeakerRenderer(
            scene.speakers, sample_rate, params=ps, max_block=mb, max_sources=MAX_SOURCES,
            listener=scene.listener.clone() if hasattr(scene.listener, "clone") else scene.listener,
        )
        rend.prepare([int(block_size)])
        return cls(rend, sig, block_size)

    # ------------------------------------------------------------------ #
    def begin_block(self, frames, tracks):
        """Zero the source rows and remember the live tracks (for slot pruning)."""
        if frames != self._rows_n:
            self._rows = self._src[:self.max_sources * frames].reshape(self.max_sources, frames)
            self._rows_n = frames
        if self._hi:
            self._rows[:self._hi].fill(0.0)
        self._chg.clear()
        self._live = tracks

    def slot_for(self, track, kind):
        """Stable slot of (track, kind), or -1 when all slots are taken."""
        key = id(track) * 4 + kind
        hit = self._slots.get(key)
        if hit is not None:
            return hit[0]
        return self._allocate(key, track, kind)

    def _allocate(self, key, track, kind):
        live = set(id(t) for t in self._live)
        for k in [k for k, (_, tr) in self._slots.items() if id(tr) not in live]:
            del self._slots[k]
        used = set(s for s, _ in self._slots.values())
        slot = 0
        while slot in used:
            slot += 1
        if slot >= self.max_sources:
            return -1
        self._slots[key] = (slot, track)
        self._hi = max(s for s, _ in self._slots.values()) + 1
        self.renderer.reset_source(slot)            # a new or reused slot starts without a ramp
        if kind == KIND_L:
            self._gains[:, slot] = (1.0, 0.0, self._amb, 0.0)
            self._have[slot] = True
        elif kind == KIND_R:
            self._gains[:, slot] = (0.0, 1.0, 0.0, self._amb)
            self._have[slot] = True
        else:
            self._have[slot] = False
        return slot

    def set_ambience(self, db):
        """Rear ambience of plain (non-3D) tracks, in dB (<= -24 is off). Cheap when unchanged
        (one float compare per block); on a change the fixed gains of every plain slot get the
        new rear gain and the renderer's own smoothing ramps it, so there is no click."""
        if db == self.ambience_db:
            return
        self.ambience_db = db
        amb = ambience_gain(db)
        if amb == self._amb:
            return
        self._amb = amb
        for key, (slot, _) in self._slots.items():
            kind = key & 3
            if kind == KIND_L:
                self._gains[2, slot] = amb
            elif kind == KIND_R:
                self._gains[3, slot] = amb

    def set_levels(self, common_db, altec_db, ctk_db):
        """Level sliders (Phase D3): `front = common + altec`, `rear = common + ctk` in dB, each
        clamped to its registry range. Read once per block; one tuple compare when nothing moved.
        The first call after a build sets the gains without a ramp; later changes glide over about
        30 ms inside `QuadGroupGains`, so dragging never clicks and never rebuilds the renderer."""
        lv = self._lv
        if lv is not None and lv[0] == common_db and lv[1] == altec_db and lv[2] == ctk_db:
            return
        self._lv = (common_db, altec_db, ctk_db)
        f_db, r_db = dq.quad_group_gains_db(common_db, altec_db, ctk_db)
        self.front_db = f_db
        self.rear_db = r_db
        self.groups.set_gains(dq.db_to_gain(f_db), dq.db_to_gain(r_db))

    def apply_levels(self, q, frames):
        """Scale FL FR by the front gain and RL RR by the rear gain, in place (after the bass
        fold, before the master FX)."""
        self.groups.apply(q, frames)

    def row(self, slot):
        return self._rows[slot]

    def add_3d(self, slot, x, y, z, spread):
        """Record the position and spread of a 3D source; mark it for a gain update if they
        changed since the last block (or if it never had gains)."""
        sd = max(float(self.renderer.params["vbap_spread_deg"]), float(spread) * 90.0)
        lp = self._last_pos[slot]
        if (self._have[slot] and lp[0] == x and lp[1] == y and lp[2] == z
                and self._last_sd[slot] == sd):
            return
        cp = self._cur_pos[slot]
        cp[0] = x
        cp[1] = y
        cp[2] = z
        self._cur_sd[slot] = sd
        self._chg.append(slot)

    def render(self, frames):
        """Gains for the changed sources, then the renderer. Returns `out[:frames]` (float32, 4 cols)."""
        chg = self._chg
        if chg:
            nchg = len(chg)
            idx = self._idx[:nchg]
            for i in range(nchg):
                idx[i] = chg[i]
            pos = self._cur_pos[idx]
            sd = self._cur_sd[idx]
            self._gains[:, idx] = self.renderer.compute_gains(pos, sd)
            self._last_pos[idx] = pos
            self._last_sd[idx] = sd
            self._have[idx] = True
            self.gain_updates += nchg
        k = self._hi
        return self.renderer.process_with_gains(self._rows[:k], self._gains[:, :k], self.out)

    def silence(self, frames):
        """Transport stopped: one reset of all renderer state, then zeros."""
        if not self._needs_reset:
            self.renderer.reset()
            self._needs_reset = True
        o = self.out[:frames]
        o.fill(0.0)
        return o

    def resume(self):
        self._needs_reset = False
