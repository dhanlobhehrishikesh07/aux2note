"""Desk Quad Phase D2a -> Desk Hex Phase H6/H7: glue between `audio_engine.py` and `LiveSpeakerRenderer`.

Supports both 4-speaker Desk Quad (`QUAD_SET`) and 6-speaker Desk Hex (`HEX_SET`) via
`speaker_sets.SpeakerSet`, keeping stereo / headphone / legacy / quad bit-exact.
"""

import numpy as np

import desk_quad as dq
import speaker_sets as ssets
from spatial_quad_live import LiveSpeakerRenderer, QuadGroupGains

AMBIENCE_KEY = "quad_rear_ambience_db"
HEX_AMBIENCE_KEY = "dh_rear_ambience_db"
AMBIENCE_OFF_DB = -24.0
LEVEL_KEYS = dq.LEVEL_KEYS
HEX_LEVEL_KEYS = ssets.HEX_LEVEL_KEYS
HEX612_LEVEL_KEYS = ssets.HEX612_LEVEL_KEYS
LIVE_KEYS = frozenset(
    (
        AMBIENCE_KEY, HEX_AMBIENCE_KEY, "dh_column_map",
        "dh_sub_tap_db", "dh_sub_xover_hz", "dh_sub_sum_mode", "dh_sub_polarity", "dh_usb_trim_db",
        "dh612_latency_mode", "dh612_live_heights", "dh612_align_delay_ms", "dh_sub_align_mode",
        "upmix_preset", "upmix_apply_to_tracks", "upmix_vocal_lock",
        "upmix_surround_wrap", "upmix_height_lift", "upmix_ambience",
        "upmix_mono_width", "upmix_haas_ms", "upmix_room_er",
        "ai_mode", "ai_conductor_strength", "ai_semantic_height", "ai_semantic_sub",
        "ai_blend", "ai_vocal_gain_db", "ai_vocal_elev_deg", "ai_vocal_az_deg",
        "ai_dialogue_dereverb", "ai_music_wrap_boost", "ai_bass_sub_boost_db", "ai_drum_punch",
        "ai_immersive_360", "ai_binaural_decode", "ai_rear_focus", "ai_height_focus",
        "ai_lfe_subharm", "ai_room_fdn", "ai_auto_lufs",
    ) + tuple(LEVEL_KEYS) + tuple(HEX_LEVEL_KEYS) + tuple(HEX612_LEVEL_KEYS)
)
LIMITER_KNEE = 0.8

KIND_3D = 0
KIND_L = 1
KIND_R = 2
SPEAKER_IDS = ssets.QUAD_SET.speaker_ids
MAX_SOURCES = 512
MIN_MAX_BLOCK = 2048


def active_speaker_set(scene, channels_out):
    """Return `(SpeakerSet, None)` when live multi-speaker mode (Quad or Hex) is wanted,
    else `(None, reason)`."""
    ps = getattr(scene, "params", None)
    if ps is None:
        return None, "the scene has no spatial parameters"
    if str(ps["output_mode"]) != "multi_speakers":
        return None, "output mode is %s, not multi_speakers" % str(ps["output_mode"])
    ch = int(channels_out)
    preset = str(getattr(scene, "layout_preset", "")).strip().lower()
    spks = scene.speakers

    is_612_preset = ssets.HEX612_SET.matches_preset(preset)
    is_612_custom = (preset == "custom") and ssets.HEX612_SET.matches_speakers(spks)
    if is_612_preset or is_612_custom:
        if ch >= 8:
            if not ssets.HEX612_SET.matches_speakers(spks):
                return None, "the desk_hex_612 layout needs exactly FL FR SL SR RL RR TL TR"
            return ssets.HEX612_SET, None
        if ch >= 6:
            ear_spks = [s for s in spks if str(s.id).strip().upper() in ssets.HEX_SET.column_of]
            if ssets.HEX_SET.matches_speakers(ear_spks): return ssets.HEX_SET, None
            return None, "the desk_hex_612 layout needs ear speakers FL FR SL SR RL RR for 6.0 fallback"
        return None, ("the stream has %d output channel(s), 6 are needed for 6.0 / 6.1.2" % ch)

    is_hex_preset = ssets.HEX_SET.matches_preset(preset)
    is_hex_custom = (preset == "custom") and ssets.HEX_SET.matches_speakers(spks)
    if is_hex_preset or is_hex_custom:
        if ch < 6:
            return None, ("the stream has %d output channel(s), 6 are needed (set Output channels to 6)" % ch)
        if not ssets.HEX_SET.matches_speakers(spks):
            return None, "the desk hex layout needs exactly the speakers FL FR SL SR RL RR"
        return ssets.HEX_SET, None

    if ch < 4:
        return None, ("the stream has %d output channel(s), 4 are needed (set Output channels to 4)" % ch)
    if not (ssets.QUAD_SET.matches_preset(preset) or preset == "custom"):
        return None, "the speaker layout is %r, not a desk quad or desk hex preset" % preset
    if not ssets.QUAD_SET.matches_speakers(spks):
        return None, "the desk quad layout needs exactly the speakers FL FR RL RR"
    return ssets.QUAD_SET, None


def quad_reason(scene, channels_out):
    _, reason = active_speaker_set(scene, channels_out)
    return reason


def levels_active(scene, channels_out, stream_active=True, speaker_set=None):
    if not stream_active:
        return False
    sset, reason = active_speaker_set(scene, channels_out)
    if reason is not None:
        return False
    if speaker_set is not None:
        return sset is speaker_set
    return True


def hex_levels_active(scene, channels_out, stream_active=True):
    return (levels_active(scene, channels_out, stream_active=stream_active, speaker_set=ssets.HEX_SET)
            or levels_active(scene, channels_out, stream_active=stream_active, speaker_set=ssets.HEX612_SET))


def hex612_levels_active(scene, channels_out, stream_active=True):
    return levels_active(scene, channels_out, stream_active=stream_active, speaker_set=ssets.HEX612_SET)


def quad_levels_active(scene, channels_out, stream_active=True):
    return levels_active(scene, channels_out, stream_active=stream_active, speaker_set=ssets.QUAD_SET)


def quad_decision(scene, channels_out):
    sset, reason = active_speaker_set(scene, channels_out)
    if reason is not None:
        return None, reason
    ps = scene.params
    lis = scene.listener
    sig = (
        sset.name,
        tuple((s.x, s.y, s.z, s.delay_ms, s.gain_db, s.polarity, s.enabled, s.small, s.aim_vector)
              for s in scene.speakers),
        (lis.x, lis.y, lis.z, lis.orientation),
        tuple(v for k, v in ps._values.items() if k not in LIVE_KEYS),
    )
    return sig, None


def ambience_gain(db):
    db = float(db)
    if db <= AMBIENCE_OFF_DB:
        return 0.0
    return float(10.0 ** (db / 20.0))


class LinkedLimiter:
    """Zero-latency soft limiter driven by the loudest of all N channels."""

    def __init__(self, max_block, knee=LIMITER_KNEE, n_channels=4):
        self.knee = float(knee)
        self.room = 1.0 - self.knee
        self.n_channels = int(n_channels)
        mb = int(max_block)
        self._abs = np.empty((mb, self.n_channels), dtype=np.float32)
        self._pk = np.empty(mb, dtype=np.float32)
        self._lim = np.empty(mb, dtype=np.float32)
        self._g = np.empty(mb, dtype=np.float32)
        self._over = np.empty(mb, dtype=bool)
        self._col_pk = np.empty(self.n_channels, dtype=np.float32)
        self.last_reduction = 1.0

    def apply(self, q):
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
        n = q.shape[0]
        a = self._abs[:n]
        np.abs(q, out=a)
        np.max(a, axis=0, out=self._col_pk)
        return self._col_pk


class _FixedPDCDelay:
    """Zero-allocation integer sample delay for exact 3D-vs-Upmixer PDC alignment (F2)."""

    def __init__(self, n_channels, max_delay=1024, max_block=2048):
        self.n_ch = int(n_channels)
        self.max_delay = max(16, int(max_delay))
        self.cap = self.max_delay + max(int(max_block), 2048) + 16
        self._buf = np.zeros((self.n_ch, self.cap), dtype=np.float32)
        self._tmp = np.zeros(max(int(max_block), 2048), dtype=np.float32)
        self._w = 0

    def reset(self):
        self._buf.fill(0.0); self._w = 0

    def process_channels_first_inplace(self, y0, n, delay_samples):
        d = min(self.max_delay, max(0, int(delay_samples)))
        if n <= 0 or d <= 0: return
        if n > len(self._tmp): self._tmp = np.zeros(n, dtype=np.float32)
        cap = self.cap; w = self._w; pos = w % cap; first = min(n, cap - pos)
        self._buf[:, pos:pos + first] = y0[:, :first]
        if first < n: self._buf[:, :n - first] = y0[:, first:n]
        w_end = w + n; self._w = w_end
        start = (w_end - n - d) % cap; f1 = min(n, cap - start)
        tmp = self._tmp[:n]
        for ch in range(self.n_ch):
            np.copyto(tmp[:f1], self._buf[ch, start:start + f1])
            if f1 < n: np.copyto(tmp[f1:n], self._buf[ch, :n - f1])
            np.copyto(y0[ch, :n], tmp)


class QuadMixer:
    """One live N-speaker renderer (Quad=4 or Hex=6) plus per-block bookkeeping."""

    def __init__(self, renderer, sig, block_size, max_sources=MAX_SOURCES):
        self.renderer = renderer
        self.speaker_set = (
            getattr(renderer, "speaker_set", None)
            or ssets.speaker_set_for_channels(renderer.n_speakers)
        )
        self.n_channels = int(renderer.n_speakers)
        n_ch = self.n_channels
        self.sig = sig
        self.block_size = int(block_size)
        self.max_block = int(renderer.max_block)
        self.max_sources = int(max_sources)
        ms, mb = self.max_sources, self.max_block
        self.out = np.zeros((mb, n_ch), dtype=np.float32)
        self._src = np.zeros(ms * mb, dtype=np.float32)
        self._rows = None
        self._rows_n = -1
        self._gains = np.zeros((n_ch, ms), dtype=np.float32)
        self._last_pos = np.zeros((ms, 3), dtype=np.float64)
        self._last_sd = np.zeros(ms, dtype=np.float64)
        self._cur_pos = np.zeros((ms, 3), dtype=np.float64)
        self._cur_sd = np.zeros(ms, dtype=np.float64)
        self._have = np.zeros(ms, dtype=bool)
        self._chg = []
        self._idx = np.empty(ms, dtype=np.intp)
        self.limiter = LinkedLimiter(mb, n_channels=n_ch)
        self.fxbuf = np.zeros((n_ch, mb), dtype=np.float32)
        group_cols = tuple(g[3] for g in self.speaker_set.level_groups)
        self.groups = QuadGroupGains(renderer.sample_rate, mb, group_cols=group_cols)
        self._lv = None
        self.front_db = 0.0
        self.side_db = 0.0
        self.rear_db = 0.0
        self.ambience_db = AMBIENCE_OFF_DB
        self._amb = 0.0
        self._amb_l = self.speaker_set.ambience_left_cols
        self._amb_r = self.speaker_set.ambience_right_cols
        self._slots = {}
        self._hi = 0
        self._live = ()
        self._needs_reset = False
        self.gain_updates = 0
        self._pdc = _FixedPDCDelay(n_ch, max_delay=8192, max_block=mb)

    @classmethod
    def build(cls, scene, sig, sample_rate, block_size):
        mb = max(MIN_MAX_BLOCK, int(block_size))
        ps = scene.params.clone()
        want_name = sig[0] if (isinstance(sig, tuple) and sig) else None
        if want_name == ssets.HEX_SET.name and ssets.HEX612_SET.matches_speakers(scene.speakers):
            sset = ssets.HEX_SET
            by_id = {str(s.id).strip().upper(): s for s in scene.speakers}
            speakers_use = [by_id[sid] for sid in ssets.HEX_SET.speaker_ids]
        else:
            sset = ssets.speaker_set_for_speakers(scene.speakers)
            speakers_use = scene.speakers
        rend = LiveSpeakerRenderer(
            speakers_use,
            sample_rate,
            params=ps,
            max_block=mb,
            max_sources=MAX_SOURCES,
            listener=scene.listener.clone() if hasattr(scene.listener, "clone") else scene.listener,
            speaker_set=sset,
        )
        rend.prepare([int(block_size)])
        return cls(rend, sig, block_size)

    def begin_block(self, frames, tracks):
        if frames != self._rows_n:
            self._rows = self._src[:self.max_sources * frames].reshape(self.max_sources, frames)
            self._rows_n = frames
        if self._hi:
            self._rows[:self._hi].fill(0.0)
        self._chg.clear()
        self._live = tracks

    def slot_for(self, track, kind):
        key = id(track) * 4 + kind
        hit = self._slots.get(key)
        if hit is not None:
            slot = hit[0]
            if self.n_channels >= 8 and kind in (KIND_L, KIND_R):
                want_h = 0.5 if getattr(track, "send_to_heights", False) else 0.0
                col_h = 6 if kind == KIND_L else 7
                if self._gains[col_h, slot] != want_h: self._gains[col_h, slot] = want_h
            return slot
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
        self.renderer.reset_source(slot)
        if kind == KIND_L:
            self._gains[:, slot] = 0.0; self._gains[0, slot] = 1.0
            for c in self._amb_l: self._gains[c, slot] = self._amb
            if self.n_channels >= 8 and getattr(track, "send_to_heights", False): self._gains[6, slot] = 0.5
            self._have[slot] = True
        elif kind == KIND_R:
            self._gains[:, slot] = 0.0; self._gains[1, slot] = 1.0
            for c in self._amb_r: self._gains[c, slot] = self._amb
            if self.n_channels >= 8 and getattr(track, "send_to_heights", False): self._gains[7, slot] = 0.5
            self._have[slot] = True
        else:
            self._have[slot] = False
        return slot

    def set_ambience(self, db):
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
                for c in self._amb_l:
                    self._gains[c, slot] = amb
            elif kind == KIND_R:
                for c in self._amb_r:
                    self._gains[c, slot] = amb

    def set_levels(self, common_db, altec_db, ctk_db):
        lv = self._lv
        if lv is not None and len(lv) == 3 and lv[0] == common_db and lv[1] == altec_db and lv[2] == ctk_db:
            return
        self._lv = (common_db, altec_db, ctk_db)
        f_db, r_db = dq.quad_group_gains_db(common_db, altec_db, ctk_db)
        self.front_db = f_db
        self.rear_db = r_db
        self.groups.set_group_gains((dq.db_to_gain(f_db), dq.db_to_gain(r_db)))

    def set_hex_levels(self, common_db, front_db, side_db, rear_db):
        lv = self._lv
        if (lv is not None and len(lv) == 4
                and lv[0] == common_db and lv[1] == front_db
                and lv[2] == side_db and lv[3] == rear_db):
            return
        self._lv = (common_db, front_db, side_db, rear_db)
        f_db, s_db, r_db = ssets.hex_group_gains_db(common_db, front_db, side_db, rear_db)
        self.front_db = f_db
        self.side_db = s_db
        self.rear_db = r_db
        self.groups.set_group_gains((
            dq.db_to_gain(f_db),
            dq.db_to_gain(s_db),
            dq.db_to_gain(r_db),
        ))

    def set_hex612_levels(self, common_db, front_db, side_db, rear_db, height_db):
        lv = self._lv
        if (lv is not None and len(lv) == 5
                and lv[0] == common_db and lv[1] == front_db
                and lv[2] == side_db and lv[3] == rear_db and lv[4] == height_db):
            return
        self._lv = (common_db, front_db, side_db, rear_db, height_db)
        f_db, s_db, r_db, h_db = ssets.hex612_group_gains_db(
            common_db, front_db, side_db, rear_db, height_db
        )
        self.front_db, self.side_db, self.rear_db, self.height_db = f_db, s_db, r_db, h_db
        self.groups.set_group_gains((
            dq.db_to_gain(f_db),
            dq.db_to_gain(s_db),
            dq.db_to_gain(r_db),
            dq.db_to_gain(h_db),
        ))

    def set_levels_from_params(self, ps):
        if self.speaker_set is ssets.HEX612_SET:
            self.set_hex612_levels(
                ps["dh_level_common_db"],
                ps["dh_level_front_db"],
                ps["dh_level_side_db"],
                ps["dh_level_rear_db"],
                ps["dh_level_height_db"],
            )
        elif self.speaker_set is ssets.HEX_SET:
            self.set_hex_levels(
                ps["dh_level_common_db"],
                ps["dh_level_front_db"],
                ps["dh_level_side_db"],
                ps["dh_level_rear_db"],
            )
        else:
            self.set_levels(
                ps[LEVEL_KEYS[0]],
                ps[LEVEL_KEYS[1]],
                ps[LEVEL_KEYS[2]],
            )

    def apply_levels(self, q, frames):
        self.groups.apply(q, frames)

    def row(self, slot):
        return self._rows[slot]

    def add_3d(self, slot, x, y, z, spread):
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

    def render(self, frames, pre_cal_add=None, pdc_3d_samples=0):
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
        return self.renderer.process_with_gains(
            self._rows[:k], self._gains[:, :k], self.out,
            pre_cal_add=pre_cal_add,
            pdc_ring=self._pdc if pdc_3d_samples > 0 else None,
            pdc_samples=pdc_3d_samples,
        )

    def silence(self, frames):
        if not self._needs_reset:
            self.renderer.reset()
            self._pdc.reset()
            self._needs_reset = True
        o = self.out[:frames]
        o.fill(0.0)
        return o

    def resume(self):
        self._needs_reset = False
