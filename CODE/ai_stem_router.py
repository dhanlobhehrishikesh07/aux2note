"""
ai_stem_router.py  (Live Looper Pro v2.0 — Phase B3: 6.1.2 Per-Stem Dome Router)

Routes separated live/offline stems `[VocL, VocR, MusL, MusR, DrmL, DrmR, BasL, BasR]`
into the calibrated 8-channel 6.1.2 dome bed (`FL, FR, SL, SR, RL, RR, TL, TR`):
  * Music / Other stem -> `Upmixer612` (with vocal-ducking bypassed & `ai_music_wrap_boost`)
  * Vocals / Dialogue  -> Discrete 3D object at `(ai_vocal_az_deg, ai_vocal_elev_deg)` with
                          independent `ai_vocal_gain_db` (-24..+6 dB)
  * Drums (4-stem)     -> Tight, punchy Front + Side hexagon (`FL/FR/SL/SR`, zero rear/ceiling mud)
  * Bass (4-stem)      -> Phase-coherent Ear Ring (`FL/FR/SL/SR`) feeding downstream `LR4SubTap` (.1)

Zero heap allocations in `route_into()` for real-time callback safety.
"""

import math
import numpy as np


def _vocal_612_gains(az_deg: float, elev_deg: float) -> np.ndarray:
    """Compute constant-power 8-channel 6.1.2 gains for the discrete AI Vocal 3D object.

    At `az=0°, elev=0°`: pure front-center anchor (`FL=0.707, FR=0.707`).
    Positive `elev_deg` (0..45°) smoothly lifts the voice toward the overhead Altecs (`TL/TR`).
    Non-zero `az_deg` orbits the voice around the 6-speaker Chandan ear hexagon.
    """
    g = np.zeros(8, dtype=np.float32)
    az = ((float(az_deg) + 180.0) % 360.0) - 180.0
    el = max(-10.0, min(45.0, float(elev_deg)))
    # Elevation split: ear ring vs overhead canopy (TL/TR)
    ht_t = max(0.0, min(1.0, el / 45.0))
    ht_g = math.sin(0.5 * math.pi * ht_t) * 0.75
    ear_g = math.sqrt(max(0.0, 1.0 - ht_g * ht_g))

    # 6 ear speakers at nominal hexagon azimuths (deg): FL=-30, FR=+30, SL=-90, SR=+90, RL=-150, RR=+150
    spk_az = (-30.0, 30.0, -90.0, 90.0, -150.0, 150.0)
    w = np.zeros(6, dtype=np.float64)
    for i, sa in enumerate(spk_az):
        diff = abs(((az - sa + 180.0) % 360.0) - 180.0)
        if diff < 60.0:
            w[i] = math.cos(0.5 * math.pi * (diff / 60.0))
    norm = math.sqrt(float(np.sum(w * w))) + 1e-12
    g[:6] = (w / norm * ear_g).astype(np.float32)

    # Overhead TL (-90) / TR (+90) L/R balance from azimuth
    lr_pan = max(-1.0, min(1.0, math.sin(math.radians(az))))
    g[6] = np.float32(ht_g * math.sqrt(0.5 * (1.0 - lr_pan)))
    g[7] = np.float32(ht_g * math.sqrt(0.5 * (1.0 + lr_pan)))
    return g


class StemDomeRouter:
    """Zero-allocation 6.1.2 Per-Stem Dome Router (shared by live & offline paths)."""

    def __init__(self, max_block: int = 4096):
        self._max_block = max(1024, int(max_block))
        self._voc_mono = np.zeros(self._max_block, dtype=np.float32)
        self._mus_u8 = np.zeros((self._max_block, 8), dtype=np.float32)
        self.vocal_peak = 0.0
        self.music_peak = 0.0

    def route_into(
        self,
        stems_8ch: np.ndarray,
        upmixer,
        params,
        out_8ch: np.ndarray,
        frames: int,
        is_4stem: bool = False,
    ):
        """Route `[VocL, VocR, MusL, MusR, DrmL, DrmR, BasL, BasR]` into `out_8ch[:frames]`."""
        n = int(frames)
        if n <= 0:
            return
        if n > self._max_block:
            self._max_block = n
            self._voc_mono = np.zeros(n, dtype=np.float32)
            self._mus_u8 = np.zeros((n, 8), dtype=np.float32)

        blend = float(params["ai_blend"]) if (params is not None and "ai_blend" in params) else 1.0
        voc_db = float(params["ai_vocal_gain_db"]) if (params is not None and "ai_vocal_gain_db" in params) else 0.0
        voc_el = float(params["ai_vocal_elev_deg"]) if (params is not None and "ai_vocal_elev_deg" in params) else 8.0
        voc_az = float(params["ai_vocal_az_deg"]) if (params is not None and "ai_vocal_az_deg" in params) else 0.0
        wrap_boost = float(params["ai_music_wrap_boost"]) if (params is not None and "ai_music_wrap_boost" in params) else 0.20
        drum_punch = float(params["ai_drum_punch"]) if (params is not None and "ai_drum_punch" in params) else 0.65
        bass_db = float(params["ai_bass_sub_boost_db"]) if (params is not None and "ai_bass_sub_boost_db" in params) else 2.0

        # 1) Music / Other stem -> Upmixer612 with vocal-lock relaxed & extra dome wrap!
        mus_in = stems_8ch[:n, 2:4]
        upmixer.update_from_params(params)
        if upmixer.preset != "off" and blend > 1e-3:
            # Vocals are already separated out -> let music wrap freely without vocal-ducking!
            upmixer.vocal_lock = max(0.0, upmixer.vocal_lock * (1.0 - 0.80 * blend))
            upmixer.surround_wrap = min(1.0, upmixer.surround_wrap + wrap_boost * blend)
            upmixer.height_lift = min(1.0, upmixer.height_lift + 0.75 * wrap_boost * blend)
        uout = self._mus_u8[:n]
        upmixer.process_block(mus_in, uout, n)
        np.copyto(out_8ch[:n], uout)
        self.music_peak = float(np.max(np.abs(mus_in))) if n else 0.0

        # 2) Vocals / Dialogue stem -> Discrete 3D object in 6.1.2 dome
        vm = self._voc_mono[:n]
        np.add(stems_8ch[:n, 0], stems_8ch[:n, 1], out=vm)
        voc_lin = np.float32(0.5 * (10.0 ** (voc_db / 20.0)))
        np.multiply(vm, voc_lin, out=vm)
        self.vocal_peak = float(np.max(np.abs(vm))) if n else 0.0
        vg = _vocal_612_gains(voc_az, voc_el)
        for ch in range(8):
            g = vg[ch]
            if g > 1e-5:
                out_8ch[:n, ch] += vm * g

        # 3) 4-Stem Extras: Drums (tight front+side punch) + Bass (coherent ear ring -> LR4SubTap)
        if is_4stem:
            dl = stems_8ch[:n, 4]; dr = stems_8ch[:n, 5]
            df = np.float32(0.75 + 0.25 * drum_punch)
            ds = np.float32(0.45 * drum_punch)
            out_8ch[:n, 0] += dl * df; out_8ch[:n, 1] += dr * df
            out_8ch[:n, 2] += dl * ds; out_8ch[:n, 3] += dr * ds

            bl = stems_8ch[:n, 6]; br = stems_8ch[:n, 7]
            bg = np.float32(10.0 ** (bass_db / 20.0))
            out_8ch[:n, 0] += bl * (bg * np.float32(0.78))
            out_8ch[:n, 1] += br * (bg * np.float32(0.78))
            out_8ch[:n, 2] += bl * (bg * np.float32(0.32))
            out_8ch[:n, 3] += br * (bg * np.float32(0.32))
