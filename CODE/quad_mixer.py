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

from spatial_quad_live import LiveSpeakerRenderer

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
    preset = str(getattr(scene, "layout_preset", ""))
    # Moving a speaker by hand in the Layout tab turns any preset into "custom": that stays a
    # desk quad as long as the four speakers are still FL FR RL RR (checked below).
    if not (preset.startswith("desk_quad_") or preset == "custom"):
        return "the speaker layout is %r, not a desk quad preset" % preset
    spks = scene.speakers
    if len(spks) != 4 or tuple(s.id for s in spks) != SPEAKER_IDS:
        return "the desk quad layout needs exactly the speakers FL FR RL RR"
    return None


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
        tuple(ps._values.values()),
    )
    return sig, None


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
            self._gains[:, slot] = (1.0, 0.0, 0.0, 0.0)
            self._have[slot] = True
        elif kind == KIND_R:
            self._gains[:, slot] = (0.0, 1.0, 0.0, 0.0)
            self._have[slot] = True
        else:
            self._have[slot] = False
        return slot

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
            idx = np.array(chg, dtype=np.intp)
            pos = self._cur_pos[idx]
            sd = self._cur_sd[idx]
            self._gains[:, idx] = self.renderer.compute_gains(pos, sd)
            self._last_pos[idx] = pos
            self._last_sd[idx] = sd
            self._have[idx] = True
            self.gain_updates += len(chg)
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
