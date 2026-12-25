"""ai_stem_router.py (Phase B Pro / v090: Unity-Gain Zero-Flam 6.1.2 Per-Stem Dome Router)"""
import math, numpy as np


def _vocal_612_gains(az_deg: float, elev_deg: float) -> np.ndarray:
    """Stereo-unity 6.1.2 vocal panner: at (az=0, el=0) delivers exact 1.0 to FL and FR (0 dB hole)."""
    g = np.zeros(8, dtype=np.float32)
    az = ((float(az_deg) + 180.0) % 360.0) - 180.0; el = max(-10.0, min(45.0, float(elev_deg)))
    ht_g = math.sin(0.5 * math.pi * max(0.0, min(1.0, el / 45.0))) * 0.62
    ear_g = math.sqrt(max(0.0, 1.0 - ht_g * ht_g))
    w = np.zeros(6, dtype=np.float64)
    for i, sa in enumerate((-30.0, 30.0, -90.0, 90.0, -150.0, 150.0)):
        diff = abs(((az - sa + 180.0) % 360.0) - 180.0)
        if diff < 60.0: w[i] = math.cos(0.5 * math.pi * (diff / 60.0))
    # Multiply by sqrt(2) so phantom center (FL+FR) matches bypassed stereo level (0.0 dB vs -3.2 dB hole)
    g[:6] = (w / (math.sqrt(float(np.sum(w * w))) + 1e-12) * (math.sqrt(2.0) * ear_g)).astype(np.float32)
    lr_pan = max(-1.0, min(1.0, math.sin(math.radians(az))))
    g[6] = np.float32(ht_g * math.sqrt(0.5 * (1.0 - lr_pan)) * math.sqrt(2.0))
    g[7] = np.float32(ht_g * math.sqrt(0.5 * (1.0 + lr_pan)) * math.sqrt(2.0))
    return g


class _StemSyncDelay:
    def __init__(self, n_ch: int = 6, max_delay: int = 1024, max_block: int = 4096):
        self.n_ch = int(n_ch); self.max_delay = max(16, int(max_delay))
        self.cap = self.max_delay + max(int(max_block), 4096) + 16
        self._buf = np.zeros((self.cap, self.n_ch), dtype=np.float32); self._w = 0

    def reset(self): self._buf.fill(0.0); self._w = 0

    def process(self, src_6ch: np.ndarray, dst_6ch: np.ndarray, n: int, delay_samples: int):
        d = min(self.max_delay, max(0, int(delay_samples)))
        if n <= 0: return
        cap = self.cap; w = self._w; pos = w % cap; f1 = min(n, cap - pos)
        self._buf[pos:pos + f1] = src_6ch[:f1, :self.n_ch]
        if f1 < n: self._buf[:n - f1] = src_6ch[f1:n, :self.n_ch]
        w_end = w + n; self._w = w_end
        if d <= 0: np.copyto(dst_6ch[:n, :self.n_ch], src_6ch[:n, :self.n_ch]); return
        start = (w_end - n - d) % cap; rf1 = min(n, cap - start)
        np.copyto(dst_6ch[:rf1, :self.n_ch], self._buf[start:start + rf1])
        if rf1 < n: np.copyto(dst_6ch[rf1:n, :self.n_ch], self._buf[:n - rf1])


class StemDomeRouter:
    def __init__(self, max_block: int = 4096):
        self._max_block = max(1024, int(max_block))
        self._mus_in = np.zeros((self._max_block, 2), dtype=np.float32); self._mus_u8 = np.zeros((self._max_block, 8), dtype=np.float32)
        self._disc_in = np.zeros((self._max_block, 6), dtype=np.float32); self._disc_del = np.zeros((self._max_block, 6), dtype=np.float32)
        self._voc_mono = np.zeros(self._max_block, dtype=np.float32)
        self._sync_delay = _StemSyncDelay(n_ch=6, max_delay=1024, max_block=self._max_block)
        self._def_voc_gains = np.zeros(8, dtype=np.float32)
        self._def_voc_active = False
        self.vocal_peak = self.music_peak = self.drum_peak = self.bass_peak = 0.0

    def reset(self):
        self._sync_delay.reset(); self._def_voc_active = False; self.vocal_peak = self.music_peak = self.drum_peak = self.bass_peak = 0.0

    def _ensure_cap(self, n: int):
        if n <= self._max_block: return
        self._max_block = n
        self._mus_in = np.zeros((n, 2), dtype=np.float32); self._mus_u8 = np.zeros((n, 8), dtype=np.float32)
        self._disc_in = np.zeros((n, 6), dtype=np.float32); self._disc_del = np.zeros((n, 6), dtype=np.float32)
        self._voc_mono = np.zeros(n, dtype=np.float32); self._sync_delay = _StemSyncDelay(n_ch=6, max_delay=1024, max_block=n)

    def route_into(self, stems_8ch: np.ndarray, upmixer, params, out_8ch: np.ndarray, frames: int,
                   is_4stem: bool = False, preserve_upmixer_params: bool = False, defer_vocal: bool = False):
        n = int(frames)
        if n <= 0: return
        self._ensure_cap(n)
        blend = max(0.0, min(1.0, float(params["ai_blend"]) if (params is not None and "ai_blend" in params) else 1.0))
        voc_db = float(params["ai_vocal_gain_db"]) if (params is not None and "ai_vocal_gain_db" in params) else 0.0
        voc_el = float(params["ai_vocal_elev_deg"]) if (params is not None and "ai_vocal_elev_deg" in params) else 5.0
        voc_az = float(params["ai_vocal_az_deg"]) if (params is not None and "ai_vocal_az_deg" in params) else 0.0
        wrap_boost = float(params["ai_music_wrap_boost"]) if (params is not None and "ai_music_wrap_boost" in params) else 0.14
        drum_punch = float(params["ai_drum_punch"]) if (params is not None and "ai_drum_punch" in params) else 0.65
        bass_db = float(params["ai_bass_sub_boost_db"]) if (params is not None and "ai_bass_sub_boost_db" in params) else 2.0

        dry = np.float32(1.0 - blend); wet = np.float32(blend)
        mus_in = self._mus_in[:n]; np.copyto(mus_in, stems_8ch[:n, 2:4])
        if dry > 1e-4:
            mus_in[:, 0] += stems_8ch[:n, 0] * dry; mus_in[:, 1] += stems_8ch[:n, 1] * dry
            if is_4stem:
                mus_in[:, 0] += (stems_8ch[:n, 4] + stems_8ch[:n, 6]) * dry
                mus_in[:, 1] += (stems_8ch[:n, 5] + stems_8ch[:n, 7]) * dry
        if not preserve_upmixer_params:
            upmixer.update_from_params(params)
        upmix_active = (upmixer.preset != "off")
        if upmix_active and blend > 1e-3:
            # v090: Avoid double-mutating Upmixer612 when AI Conductor already adjusted it
            scale_b = 0.45 if preserve_upmixer_params else 0.85
            upmixer.vocal_lock = max(0.25, upmixer.vocal_lock * (1.0 - 0.40 * scale_b * blend))
            upmixer.surround_wrap = min(1.0, upmixer.surround_wrap + scale_b * wrap_boost * blend)
            upmixer.height_lift = min(0.92, upmixer.height_lift + 0.40 * scale_b * wrap_boost * blend)

        uout = self._mus_u8[:n]; upmixer.process_block(mus_in, uout, n); np.copyto(out_8ch[:n], uout)
        self.music_peak = float(np.max(np.abs(mus_in))) if n else 0.0

        disc_in = self._disc_in[:n]; disc_in[:, 0:2] = stems_8ch[:n, 0:2]
        if is_4stem: disc_in[:, 2:4] = stems_8ch[:n, 4:6]; disc_in[:, 4:6] = stems_8ch[:n, 6:8]
        else: disc_in[:, 2:6].fill(0.0)
        disc = self._disc_del[:n]
        self._sync_delay.process(disc_in, disc, n, upmixer.algorithmic_latency_samples if upmix_active else 0)

        self._def_voc_active = False
        if wet > 1e-4:
            vm = self._voc_mono[:n]; np.add(disc[:, 0], disc[:, 1], out=vm)
            np.multiply(vm, np.float32(0.5 * blend * (10.0 ** (voc_db / 20.0))), out=vm)
            self.vocal_peak = float(np.max(np.abs(vm))) if n else 0.0
            vg = _vocal_612_gains(voc_az, voc_el)
            if defer_vocal:
                np.copyto(self._def_voc_gains, vg)
                self._def_voc_active = True
            else:
                for ch in range(8):
                    if vg[ch] > 1e-5: out_8ch[:n, ch] += vm * vg[ch]
            if is_4stem:
                dl = disc[:, 2]; dr = disc[:, 3]; self.drum_peak = float(max(np.max(np.abs(dl)), np.max(np.abs(dr)))) if n else 0.0
                df = np.float32(blend * (0.85 + 0.18 * drum_punch))
                out_8ch[:n, 0] += dl * df; out_8ch[:n, 1] += dr * df
                if upmix_active:
                    # Subtle transient surround kick only when dome upmix is active (keeps off clean!)
                    ds = np.float32(blend * (0.22 * drum_punch))
                    out_8ch[:n, 2] += dl * ds; out_8ch[:n, 3] += dr * ds
                bl = disc[:, 4]; br = disc[:, 5]; self.bass_peak = float(max(np.max(np.abs(bl)), np.max(np.abs(br)))) if n else 0.0
                # Anchor bass cleanly on FL/FR (-> LR4SubTap sums it phase-coherently into .1 sub)
                bg = np.float32(blend * (10.0 ** (bass_db / 20.0)))
                out_8ch[:n, 0] += bl * (bg * np.float32(0.92)); out_8ch[:n, 1] += br * (bg * np.float32(0.92))
            else:
                self.drum_peak = 0.0; self.bass_peak = 0.0
        else:
            self.vocal_peak = 0.0; self.drum_peak = 0.0; self.bass_peak = 0.0

    def apply_deferred_vocal(self, out_8ch: np.ndarray, frames: int):
        """v094 Wiring Fix A: Sum protected front vocal bus AFTER 360° steering (zero ducking / zero rear pull)."""
        n = int(frames)
        if not self._def_voc_active or n <= 0:
            return
        vm = self._voc_mono[:n]
        vg = self._def_voc_gains
        for ch in range(8):
            if vg[ch] > 1e-5:
                out_8ch[:n, ch] += vm * vg[ch]
        self._def_voc_active = False
