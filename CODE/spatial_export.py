"""
spatial_export.py
Offline multi-format 3D spatial, surround, and Dolby Atmos ADM BWF renderer.

Supported output formats (all rendered offline from a stable track snapshot
without touching live playback DSP state):
  * binaural_mp3  - Stereo 3D Binaural MP3 via lameenc (Headphones HRTF)
  * binaural_wav  - 24-bit Stereo 3D Binaural WAV (Headphones HRTF)
  * laptop_mp3    - Stereo Wide-3D MP3 via lameenc (Normal Laptop Speakers)
  * laptop_wav    - 24-bit Stereo Wide-3D WAV (Normal Laptop Speakers)
  * atmos_adm     - Dolby Atmos ADM BWF .wav (ITU-R BS.2076 bext + chna + axml
                    with per-track 3D Cartesian motion keyframes, RF64-safe)
  * bed_714       - 12-channel 7.1.4 Dolby Atmos Bed WAV (L R C LFE Ls Rs Lrs Rrs Ltf Rtf Ltr Rtr)
  * surround_51   - 6-channel 5.1 Surround WAV (L R C LFE Ls Rs)
  * ambix_foa     - 4-channel First-Order Ambisonics WAV (AmbiX ACN/SN3D: W Y Z X)
"""

import datetime
import math
import os
import struct
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import xml.sax.saxutils as xml_escape

import numpy as np
from scipy.signal import lfilter

from effects import soft_limit
from spatial_audio import (
    DelayBankSpatialMixer,
    SpatialPanner,
    SpatialRoomFX,
    SpatialScene,
    cartesian_to_adm,
    clamp,
    spherical_to_cartesian,
)

RENDER_BLOCK = 2048
MAX_ADM_OBJECTS = 118        # Dolby Atmos standard limit (128 ch total minus 10 bed)
RIFF_MAX_BYTES = 0xFFFFFF00  # Switch to RF64 above ~4 GB

EXPORT_FORMATS = (
    ("binaural_mp3", "3D Binaural MP3 (Headphones)", "_3D_headphones.mp3"),
    ("binaural_wav", "3D Binaural WAV 24-bit (Headphones)", "_3D_headphones.wav"),
    ("laptop_mp3", "3D Laptop-Speaker MP3 (Normal Laptop)", "_3D_laptop.mp3"),
    ("laptop_wav", "3D Laptop-Speaker WAV 24-bit (Normal Laptop)", "_3D_laptop.wav"),
    ("atmos_adm", "Dolby Atmos ADM BWF (.wav, Dynamic 3D Objects)", "_DolbyAtmos_ADM.wav"),
    ("bed_612", "6.1.2 Dome Bed WAV (8-ch FL FR SL SR RL RR TL TR)", "_6.1.2_DomeBed.wav"),
    ("bed_714", "7.1.4 Surround Bed WAV (12-ch Atmos Bed)", "_7.1.4_AtmosBed.wav"),
    ("surround_51", "5.1 Surround WAV (6-ch Home Theater)", "_5.1_Surround.wav"),
    ("ambix_foa", "Ambisonics AmbiX FOA WAV (4-ch Order 1)", "_Ambisonics_FOA.wav"),
    ("ambix_soa", "Ambisonics AmbiX SOA WAV (9-ch Order 2)", "_Ambisonics_SOA.wav"),
    ("ambix_toa", "Ambisonics AmbiX TOA WAV (16-ch Order 3)", "_Ambisonics_TOA.wav"),
)

FORMAT_MAP = {k: (label, suffix) for k, label, suffix in EXPORT_FORMATS}


def _unit_vec(az_deg, el_deg):
    x, y, z = spherical_to_cartesian(az_deg, el_deg, 1.0)
    n = math.sqrt(x * x + y * y + z * z)
    return (x / n, y / n, z / n)


# SMPTE / ITU 7.1.4 order: L, R, C, LFE(index 3), Ls, Rs, Lrs, Rrs, Ltf, Rtf, Ltr, Rtr
SPEAKERS_714 = (
    (0, _unit_vec(-30.0, 0.0)),    # L
    (1, _unit_vec(+30.0, 0.0)),    # R
    (2, _unit_vec(0.0, 0.0)),      # C
    (4, _unit_vec(-90.0, 0.0)),    # Ls
    (5, _unit_vec(+90.0, 0.0)),    # Rs
    (6, _unit_vec(-135.0, 0.0)),   # Lrs
    (7, _unit_vec(+135.0, 0.0)),   # Rrs
    (8, _unit_vec(-45.0, 45.0)),   # Ltf
    (9, _unit_vec(+45.0, 45.0)),   # Rtf
    (10, _unit_vec(-135.0, 45.0)), # Ltr
    (11, _unit_vec(+135.0, 45.0)), # Rtr
)

# SMPTE 5.1 order: L, R, C, LFE(index 3), Ls, Rs
SPEAKERS_51 = (
    (0, _unit_vec(-30.0, 0.0)),    # L
    (1, _unit_vec(+30.0, 0.0)),    # R
    (2, _unit_vec(0.0, 0.0)),      # C
    (4, _unit_vec(-110.0, 0.0)),   # Ls
    (5, _unit_vec(+110.0, 0.0)),   # Rs
)


def compute_speaker_gains(x, y, z, layout, n_channels, spread=0.0, sharpness=4.5):
    """Smooth 3D vector-base directional panning gains (energy-normalized) for
    7.1.4 or 5.1 speaker layouts. Returns array of length `n_channels`."""
    gains = np.zeros(n_channels, dtype=np.float32)
    dist = math.sqrt(x * x + y * y + z * z)
    if dist < 1e-6:
        ux, uy, uz = 0.0, 1.0, 0.0
    else:
        ux, uy, uz = x / dist, y / dist, z / dist

    d_att = 1.0 / (1.0 + 0.30 * max(0.0, dist - 0.9))
    sp = clamp(float(spread), 0.0, 1.0)
    p = max(1.0, sharpness * (1.0 - 0.72 * sp))

    w_sum2 = 0.0
    for ch, (sx, sy, sz) in layout:
        dot = ux * sx + uy * sy + uz * sz
        w = max(0.0, 0.5 * (dot + 1.0)) ** p
        gains[ch] = w
        w_sum2 += w * w

    if w_sum2 > 1e-12:
        inv = d_att / math.sqrt(w_sum2)
        for ch, _ in layout:
            gains[ch] *= inv
    else:
        gains[2] = d_att
    return gains


def ambix_foa_gains(x, y, z):
    """First-Order Ambisonics (AmbiX ACN order, SN3D normalization): W, Y, Z, X."""
    dist = math.sqrt(x * x + y * y + z * z)
    if dist < 1e-6:
        ux, uy, uz = 0.0, 1.0, 0.0
    else:
        ux, uy, uz = x / dist, y / dist, z / dist
    d_att = 1.0 / (1.0 + 0.30 * max(0.0, dist - 0.9))
    w = 0.70710678 * d_att
    y_ambi = (-ux) * d_att   # AmbiX +Y is Left
    z_ambi = uz * d_att      # AmbiX +Z is Up
    x_ambi = uy * d_att      # AmbiX +X is Front
    return w, y_ambi, z_ambi, x_ambi


def _active_tracks(tracks):
    any_solo = any(t.solo for t in tracks)
    return [t for t in tracks if (not t.mute) and (not any_solo or t.solo)]


def _arrangement_total(tracks, sample_rate, loop_count, extra_tail_sec):
    arr_len = max((t.end_offset for t in tracks), default=0)
    loops = max(1, int(loop_count))
    total_len = max(1, arr_len * loops + int(float(extra_tail_sec) * sample_rate))
    return arr_len, loops, total_len


def _render_track_mono(track, chain, timeline_pos, n):
    samples = track.get_samples(timeline_pos, n)
    if np.any(samples):
        samples = chain.process(samples)
    return (samples * float(track.gain)).astype(np.float32)


def _track_3d_pos(track, t_sec, scene):
    sp = getattr(track, "spatial", None)
    if sp is not None and sp.enabled and (scene is None or scene.enabled):
        mrot = scene.effective_rotation_deg(t_sec) if scene is not None else 0.0
        return sp.evaluate(t_sec, master_rot_deg=mrot)
    az = clamp(float(getattr(track, "pan", 0.0)), -1.0, 1.0) * 60.0
    x, y, z = spherical_to_cartesian(az, 0.0, 1.5)
    return x, y, z, az, 0.0, 1.5


def _read_track_fast(track, chain, fx_bypassed, timeline_pos, dst):
    """Zero-allocation gather + conditional FX into `dst` (length n).
    Returns True if non-silent audio was written."""
    has_audio = track.read_into(timeline_pos, dst)
    if has_audio:
        if not fx_bypassed:
            dst[:] = chain.process(dst)
        return True
    if not fx_bypassed:
        # Keep delay/reverb tail alive during tail blocks
        out = chain.process(dst)
        if np.any(out):
            dst[:] = out
            return True
    return False


def render_spatial_stereo(
    tracks,
    sample_rate,
    scene=None,
    listening_mode=None,
    loop_count=1,
    master_gain=1.0,
    master_fx=None,
    extra_tail_sec=1.5,
    progress_cb=None,
    room_free=False,
):
    """Render all tracks offline into stereo float32 (N, 2) with full 3D motion.
    Uses the vectorized OpenBLAS DelayBankSpatialMixer so 100+ instruments render
    ~20x faster while releasing the GIL for multi-core parallel exports."""
    if not tracks:
        return np.zeros((sample_rate, 2), dtype=np.float32)

    sc = scene.clone() if scene is not None else SpatialScene()
    eff_room_free = bool(room_free or (hasattr(sc, "params") and sc.params["export_room_free"]))
    if eff_room_free:
        sc.room_wet = 0.0
        if hasattr(sc, "params"):
            sc.params["room_b_enabled"] = False
            sc.params["wet"] = 0.0
    lmode = listening_mode or sc.listening_mode
    active = _active_tracks(tracks)
    arr_len, loops, total_len = _arrangement_total(tracks, sample_rate, loop_count, extra_tail_sec)

    chains = [t.effects.clone() for t in active]
    bypassed = [c.is_bypassed() for c in chains]
    use_doppler = bool(hasattr(sc, "params") and sc.params["doppler_enabled"])
    if use_doppler:
        from spatial_propagation import PropagationProcessor
        prop_procs = [PropagationProcessor(sample_rate, sc.params, offline_sinc16=True) for _ in active]
        lis_pos = sc.listener.position if hasattr(sc, "listener") else (0.0, 0.0, 0.0)
    else:
        prop_procs = None
        lis_pos = (0.0, 0.0, 0.0)
    has_v3_params = hasattr(sc, "params")
    use_true_xtc = (
        has_v3_params
        and lmode == "laptop"
        and sc.params["panner"] != "legacy"
        and bool(sc.params["xtc_enabled"])
    )
    sofa_ds = getattr(sc, "_hrtf_dataset", None)
    if (sofa_ds is None and has_v3_params and sc.params["hrtf_source"] == "sofa"
            and getattr(sc, "sofa_path", "") and os.path.isfile(sc.sofa_path)):
        from spatial_binaural import load_sofa
        sofa_ds = load_sofa(sc.sofa_path, target_sample_rate=sample_rate)
    use_sofa = (
        has_v3_params
        and sc.params["hrtf_source"] == "sofa"
        and sofa_ds is not None
        and lmode in ("headphones", "laptop")
    )
    sofa_conv = None
    if use_sofa:
        from spatial_binaural import BatchedBinauralConvolver
        sofa_conv = BatchedBinauralConvolver(max(len(active), 1), RENDER_BLOCK, sofa_ds.n_taps)
    xtc_proc = None
    if use_true_xtc:
        from spatial_binaural import CrosstalkCanceller, design_xtc_filters
        xtc_bank = design_xtc_filters(
            sample_rate=sample_rate,
            params=sc.params,
            speakers=getattr(sc, "speakers", None),
            listener=getattr(sc, "listener", None),
        )
        xtc_proc = CrosstalkCanceller(xtc_bank, block_size=RENDER_BLOCK)

    use_source_phys = bool(has_v3_params and sc.params["panner"] != "legacy")
    if use_source_phys:
        from spatial_source import SourcePhysicsProcessor
        src_phys_procs = [SourcePhysicsProcessor(sample_rate) for _ in active]
    else:
        src_phys_procs = None
    use_v3_room = bool(has_v3_params and sc.params["panner"] != "legacy" and hasattr(sc, "room_b"))
    if use_v3_room:
        from spatial_room import VirtualRoomProcessor
        v3_room_proc = VirtualRoomProcessor(sample_rate)
    else:
        v3_room_proc = None
    bank = DelayBankSpatialMixer(sample_rate)
    room_fx = SpatialRoomFX(sample_rate)
    fx_l = master_fx.clone() if master_fx is not None else None
    fx_r = master_fx.clone() if master_fx is not None else None
    mfx_bypassed = fx_l is None or fx_l.is_bypassed()

    out_l = np.zeros(total_len, dtype=np.float32)
    out_r = np.zeros(total_len, dtype=np.float32)
    n_act = len(active)
    src_mat = np.zeros((max(n_act, 1), RENDER_BLOCK), dtype=np.float32)
    mono_tmp = np.zeros(RENDER_BLOCK, dtype=np.float32)

    pos = 0
    while pos < total_len:
        n = min(RENDER_BLOCK, total_len - pos)
        block_l = np.zeros(n, dtype=np.float32)
        block_r = np.zeros(n, dtype=np.float32)
        t_mid = (pos + 0.5 * n) / float(sample_rate)

        k3d = 0
        az_l, el_l, dist_l, gain_l, rm_l, sp_l = [], [], [], [], [], []

        for loop_idx in range(loops):
            timeline_pos = pos - loop_idx * arr_len
            if arr_len > 0 and (timeline_pos + n <= 0 or timeline_pos >= arr_len):
                continue
            for t_idx, (t, chain, is_byp) in enumerate(zip(active, chains, bypassed)):
                sp = getattr(t, "spatial", None)
                if sc.enabled and sp is not None and sp.enabled:
                    row = src_mat[k3d, :n]
                    if not _read_track_fast(t, chain, is_byp, timeline_pos, row):
                        continue
                    tx, ty, tz, az, el, dist = _track_3d_pos(t, t_mid, sc)
                    if use_doppler:
                        t_end = (pos + n) / float(sample_rate)
                        pfn = (lambda tt, _t=t, _sc=sc: _track_3d_pos(_t, tt, _sc)[:3]) if sc.params["retarded_time_enabled"] else None
                        row[:], _ = prop_procs[t_idx].process_block(
                            row, (tx, ty, tz), listener_pos=lis_pos, params=sc.params,
                            apply_distance_gain=False, apply_air_absorption=True,
                            pos_fn=pfn, t_end_sec=t_end,
                        )
                    rm_eff = float(sp.room_send)
                    if use_source_phys:
                        ps = sc.params
                        dir_ov = getattr(sp, "directivity_a_override", None)
                        need_phys = (
                            (dir_ov is not None and dir_ov < 0.999)
                            or ps["directivity_a"] < 0.999
                            or (ps["near_field_enabled"] and dist < ps["near_field_radius_m"])
                            or ps["occlusion_enabled"]
                            or ps["velocity_mod_enabled"]
                        )
                        if need_phys:
                            mrot_sc = sc.effective_rotation_deg(t_mid)
                            kin = sp.evaluate_kinematics(t_mid, master_rot_deg=mrot_sc, listener_pos=lis_pos)
                            row[:], pinfo = src_phys_procs[t_idx].process_block(
                                row, kin, listener_pos=lis_pos, params=ps,
                                occluders=getattr(sc, "occluders", ()),
                                directivity_a_override=dir_ov,
                            )
                            rm_eff = min(1.0, rm_eff + pinfo["velocity_delta_wet"])
                    az_l.append(az)
                    el_l.append(el)
                    dist_l.append(dist)
                    gain_l.append(float(t.gain))
                    rm_l.append(rm_eff)
                    sp_l.append(sp.spread)
                    k3d += 1
                    if k3d >= src_mat.shape[0]:
                        src_mat = np.vstack([src_mat, np.zeros_like(src_mat)])
                else:
                    dst = mono_tmp[:n]
                    if not _read_track_fast(t, chain, is_byp, timeline_pos, dst):
                        continue
                    pan = clamp(t.pan, -1.0, 1.0)
                    g = float(t.gain)
                    block_l += dst * (g * (1.0 - max(pan, 0.0)))
                    block_r += dst * (g * (1.0 + min(pan, 0.0)))

        if k3d > 0:
            if use_sofa:
                itd_sc = float(sc.params["itd_scale"])
                if sofa_conv.n_sources < k3d:
                    from spatial_binaural import BatchedBinauralConvolver
                    sofa_conv = BatchedBinauralConvolver(k3d, RENDER_BLOCK, sofa_ds.n_taps)
                for idx_s in range(k3d):
                    p_dir = spherical_to_cartesian(az_l[idx_s], el_l[idx_s], 1.0)
                    hl, hr, _ = sofa_ds.interpolate(p_dir, itd_scale=itd_sc)
                    g_s = float(gain_l[idx_s]) / (1.0 + 0.34 * max(0.0, float(dist_l[idx_s]) - 0.9))
                    sofa_conv.set_hrir(idx_s, hl * g_s, hr * g_s)
                tl, tr = sofa_conv.process_batch(src_mat[:k3d, :n])
                rl = np.zeros(n, dtype=np.float32)
                rr = np.zeros(n, dtype=np.float32)
            else:
                eff_lmode = "headphones" if use_true_xtc else lmode
                tl, tr, rl, rr = bank.process_batch(
                    src_mat[:k3d, :n],
                    np.asarray(az_l, dtype=np.float32),
                    np.asarray(el_l, dtype=np.float32),
                    np.asarray(dist_l, dtype=np.float32),
                    np.asarray(gain_l, dtype=np.float32),
                    np.asarray(rm_l, dtype=np.float32),
                    np.asarray(sp_l, dtype=np.float32),
                    listening_mode=eff_lmode,
                )
            if sc.room_wet > 1e-4 and np.any(rl):
                if use_v3_room and v3_room_proc is not None:
                    wl, wr = v3_room_proc.process_bus(rl, rr, sc.room_b, sc.params)
                else:
                    wl, wr = room_fx.process(rl, rr, wet=sc.room_wet, room_size=sc.room_size)
                tl = (tl + wl).astype(np.float32)
                tr = (tr + wr).astype(np.float32)
            if use_true_xtc and xtc_proc is not None:
                tl, tr = xtc_proc.process_block(tl, tr)
            block_l += tl
            block_r += tr
        elif use_v3_room and v3_room_proc is not None and sc.room_wet > 1e-4:
            # Keep draining the Room B FDN late tail smoothly after clips finish!
            z0 = np.zeros(n, dtype=np.float32)
            wl, wr = v3_room_proc.process_bus(z0, z0, sc.room_b, sc.params)
            if use_true_xtc and xtc_proc is not None:
                wl, wr = xtc_proc.process_block(wl, wr)
            block_l += wl
            block_r += wr

        if not mfx_bypassed:
            block_l = fx_l.process(block_l)
            block_r = fx_r.process(block_r)

        out_l[pos:pos + n] = block_l * float(master_gain)
        out_r[pos:pos + n] = block_r * float(master_gain)
        pos += n
        if progress_cb is not None:
            progress_cb(min(1.0, pos / float(total_len)))

    if has_v3_params and sc.params["panner"] != "legacy" and sc.params["limiter_enabled"]:
        from spatial_mastering import apply_true_peak_limiter
        return apply_true_peak_limiter(np.stack([out_l, out_r], axis=1), sample_rate=sample_rate, params=sc.params)
    out_l = soft_limit(out_l)
    out_r = soft_limit(out_r)
    return np.stack([out_l, out_r], axis=1)


def render_surround_bed(
    tracks,
    sample_rate,
    scene=None,
    layout_name="7.1.4",
    loop_count=1,
    master_gain=1.0,
    extra_tail_sec=1.5,
    progress_cb=None,
    room_free=False,
):
    """Render offline 7.1.4 (12-ch) or 5.1 (6-ch) surround float32 array."""
    if layout_name == "7.1.4":
        layout = SPEAKERS_714
        n_ch = 12
    else:
        layout = SPEAKERS_51
        n_ch = 6

    if not tracks:
        return np.zeros((sample_rate, n_ch), dtype=np.float32)

    sc = scene.clone() if scene is not None else SpatialScene()
    panner_mode = sc.params["panner"] if hasattr(sc, "params") else "legacy"
    use_v3_panner = (panner_mode in ("vbap", "ambisonic"))

    v3_engine = None
    lfe_send_lin = 0.18
    bass_mgr = None
    if use_v3_panner:
        from spatial_scene import ListenerSpec, SpeakerSpec
        from spatial_panner import SpatialPannerEngine, GainVectorSmoother
        from spatial_calibration import BassManagementProcessor
        smpte_spks = [None] * n_ch
        # Carry over `small` flags from scene.speakers if matching count, else default False
        sc_spks = getattr(sc, "speakers", ())
        for ch_idx, (ux, uy, uz) in layout:
            is_small = bool(sc_spks[ch_idx].small) if ch_idx < len(sc_spks) else False
            smpte_spks[ch_idx] = SpeakerSpec(f"CH{ch_idx}", ux * 2.0, uy * 2.0, uz * 2.0, small=is_small)
        smpte_spks[3] = SpeakerSpec("LFE", 0.0, 2.0, -0.35)
        v3_engine = SpatialPannerEngine(smpte_spks, ListenerSpec(), sc.params)
        lfe_send_lin = float(10.0 ** (float(sc.params["lfe_gain_db"]) / 20.0))
        if sc.params["bass_mgmt_enabled"] and any(s.small for s in smpte_spks):
            bass_mgr = BassManagementProcessor(smpte_spks, sample_rate, sc.params)

    active = _active_tracks(tracks)
    arr_len, loops, total_len = _arrangement_total(tracks, sample_rate, loop_count, extra_tail_sec)
    chains = [t.effects.clone() for t in active]
    prev_gains = [None] * len(active)
    smoothers = [GainVectorSmoother(n_ch) for _ in active] if use_v3_panner else None
    use_doppler_bed = bool(hasattr(sc, "params") and sc.params["doppler_enabled"])
    if use_doppler_bed:
        from spatial_propagation import PropagationProcessor
        bed_props = [PropagationProcessor(sample_rate, sc.params, offline_sinc16=True) for _ in active]
        bed_lis_pos = sc.listener.position if hasattr(sc, "listener") else (0.0, 0.0, 0.0)
    else:
        bed_props = None
        bed_lis_pos = (0.0, 0.0, 0.0)

    a_lfe = float(math.exp(-2.0 * math.pi * 120.0 / float(sample_rate)))
    lfe_z = 0.0

    out = np.zeros((total_len, n_ch), dtype=np.float32)
    pos = 0
    while pos < total_len:
        n = min(RENDER_BLOCK, total_len - pos)
        block = np.zeros((n, n_ch), dtype=np.float32)
        lfe_bus = np.zeros(n, dtype=np.float32)
        t_mid = (pos + 0.5 * n) / float(sample_rate)
        ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)

        for loop_idx in range(loops):
            timeline_pos = pos - loop_idx * arr_len
            if arr_len > 0 and (timeline_pos + n <= 0 or timeline_pos >= arr_len):
                continue
            for idx, (t, chain) in enumerate(zip(active, chains)):
                mono = _render_track_mono(t, chain, timeline_pos, n)
                if not np.any(mono):
                    continue
                x, y, z, _, _, _ = _track_3d_pos(t, t_mid, sc)
                if use_doppler_bed:
                    t_end = (pos + n) / float(sample_rate)
                    pfn = (lambda tt, _t=t, _sc=sc: _track_3d_pos(_t, tt, _sc)[:3]) if sc.params["retarded_time_enabled"] else None
                    mono, _ = bed_props[idx].process_block(
                        mono, (x, y, z), listener_pos=bed_lis_pos, params=sc.params,
                        apply_distance_gain=False, apply_air_absorption=True,
                        pos_fn=pfn, t_end_sec=t_end,
                    )
                sp = getattr(t, "spatial", None)
                spread = sp.spread if sp is not None else 0.0
                if use_v3_panner:
                    sp_deg = max(float(sc.params["vbap_spread_deg"]), float(spread) * 90.0)
                    g_new = v3_engine.compute_gains((x, y, z), include_distance=True, spread_deg=sp_deg)
                    smoothers[idx].apply_add(mono, g_new, block)
                    lfe_bus += mono * lfe_send_lin
                else:
                    g_new = compute_speaker_gains(x, y, z, layout, n_ch, spread=spread)
                    g_old = prev_gains[idx]
                    if g_old is None:
                        g_old = g_new
                    prev_gains[idx] = g_new
                    for ch, _ in layout:
                        g0, g1 = float(g_old[ch]), float(g_new[ch])
                        if g0 > 1e-5 or g1 > 1e-5:
                            if abs(g1 - g0) < 1e-5:
                                block[:, ch] += mono * g1
                            else:
                                block[:, ch] += mono * (g0 + (g1 - g0) * ramp)
                    lfe_bus += mono * 0.18

        if np.any(lfe_bus):
            lfe_filt, zf = lfilter([1.0 - a_lfe], [1.0, -a_lfe], lfe_bus, zi=[lfe_z])
            lfe_z = float(zf[0]) if abs(float(zf[0])) > 1e-30 else 0.0
            block[:, 3] = lfe_filt.astype(np.float32)

        if bass_mgr is not None:
            block = bass_mgr.process_block(block, params=sc.params, scale_direct_lfe=False)

        out[pos:pos + n, :] = block * float(master_gain)
        pos += n
        if progress_cb is not None:
            progress_cb(min(1.0, pos / float(total_len)))

    if use_v3_panner and hasattr(sc, "params") and sc.params["limiter_enabled"]:
        from spatial_mastering import apply_true_peak_limiter
        out = apply_true_peak_limiter(out, sample_rate=sample_rate, params=sc.params)
    else:
        for ch in range(n_ch):
            out[:, ch] = soft_limit(out[:, ch])
    return out


# --------------------------------------------------------------------------- #
# Desk quad (FL FR RL RR) offline bed: the reference the live renderer must match
# --------------------------------------------------------------------------- #
def lagrange3_static_taps(delay_samples):
    """Lagrange-3 taps for a constant fractional delay `D = delay_samples >= 0`.

    Returns `(b, w)`: `y[n] = sum_k w[k] * x[n - b - k]` for `k = 0..3`.
    The four nodes are `b .. b+3` with `b = max(floor(D) - 1, 0)` so the stencil is
    causal and, for `D >= 2`, centred on `D`. `w` sums to 1 and reproduces every
    polynomial up to degree 3, so the first moment of the impulse response is exactly `D`.
    """
    d = max(0.0, float(delay_samples))
    b = max(int(math.floor(d)) - 1, 0)
    t = d - b
    w = np.ones(4, dtype=np.float64)
    for k in range(4):
        for j in range(4):
            if j != k:
                w[k] *= (t - j) / float(k - j)
    return b, w


class StaticFractionalDelay:
    """Constant fractional delay (Lagrange-3) with history kept between blocks.
    Block size does not change the result: any split of a signal gives the same output."""

    def __init__(self, delay_samples):
        self.delay_samples = max(0.0, float(delay_samples))
        self.b, self.w = lagrange3_static_taps(self.delay_samples)
        self._hist_len = self.b + 3
        self._hist = np.zeros(self._hist_len, dtype=np.float64)

    def reset(self):
        self._hist.fill(0.0)

    def process(self, x):
        x = np.asarray(x, dtype=np.float64)
        n = len(x)
        if n == 0:
            return x.copy()
        ext = np.concatenate([self._hist, x])
        y = np.zeros(n, dtype=np.float64)
        for k in range(4):
            wk = float(self.w[k])
            if wk == 0.0:
                continue
            start = self._hist_len - (self.b + k)
            y += wk * ext[start:start + n]
        self._hist = ext[ext.shape[0] - self._hist_len:].copy()
        return y


class StaticWholeSampleDelay:
    """Whole-sample constant delay line (zero filtering, exact integer sample shift)."""

    def __init__(self, delay_samples):
        self.d = max(0, int(round(float(delay_samples))))
        self._hist = np.zeros(self.d, dtype=np.float64)

    def process(self, x):
        x = np.asarray(x, dtype=np.float64)
        if self.d == 0:
            return x.copy()
        n = x.shape[0]
        ext = np.concatenate((self._hist, x))
        y = ext[:n].copy()
        self._hist = ext[n:].copy()
        return y


def _render_speaker_bed(
    tracks,
    sample_rate,
    *,
    n_channels,
    expected_label,
    scene=None,
    speakers=None,
    limiter=False,
    loop_count=1,
    master_gain=1.0,
    extra_tail_sec=1.5,
    progress_cb=None,
    block_size=RENDER_BLOCK,
    fold=True,
    fold_gain_db=None,
    xover_hz=None,
    whole_sample_delay=False,
    use_quad_xover=True,
):
    """Shared offline N-speaker bed renderer used by `render_quad_bed` and `render_hex_bed`."""
    from spatial_scene import ListenerSpec, SpatialSceneV2
    from spatial_panner import SpatialPannerEngine, GainVectorSmoother
    from spatial_calibration import BassManagementProcessor, FOLD_GAIN_DB

    n_ch = int(n_channels)
    sc = scene.clone() if scene is not None else SpatialSceneV2()
    ps = sc.params.clone()
    if use_quad_xover:
        ps["xover_hz"] = float(xover_hz) if xover_hz is not None else float(ps["quad_xover_hz"])
    spks = [s.clone() for s in (speakers if speakers is not None else sc.speakers)]
    if len(spks) != n_ch:
        raise ValueError(
            "render_%s_bed needs exactly %d speakers in order %s, got %d"
            % ("quad" if n_ch == 4 else "hex", n_ch, expected_label, len(spks))
        )
    block_size = int(block_size)
    if block_size < 1:
        raise ValueError("block_size must be >= 1")
    fold_db = FOLD_GAIN_DB if fold_gain_db is None else float(fold_gain_db)

    if not tracks:
        return np.zeros((int(sample_rate), n_ch), dtype=np.float32)

    listener = sc.listener if hasattr(sc, "listener") else ListenerSpec()
    engine = SpatialPannerEngine(spks, listener, ps)
    active = _active_tracks(tracks)
    arr_len, loops, total_len = _arrangement_total(tracks, sample_rate, loop_count, extra_tail_sec)
    chains = [t.effects.clone() for t in active]
    smoothers = [GainVectorSmoother(n_ch) for _ in active]

    if whole_sample_delay:
        delays = [StaticWholeSampleDelay(float(sp.delay_ms) * float(sample_rate) / 1000.0) for sp in spks]
    else:
        delays = [StaticFractionalDelay(float(sp.delay_ms) * float(sample_rate) / 1000.0) for sp in spks]
    trims = np.array(
        [(float(sp.polarity) * 10.0 ** (float(sp.gain_db) / 20.0) if sp.enabled else 0.0) for sp in spks], dtype=np.float64
    )
    bass = None
    if fold and bool(ps["bass_mgmt_enabled"]) and any(sp.small and sp.enabled for sp in spks):
        bass = BassManagementProcessor(spks, sample_rate, ps)

    _ai_m_exp = str(ps["ai_mode"]) if ("ai_mode" in ps) else "off"
    use_upmix = (
        n_ch >= 6
        and bool(ps["upmix_apply_to_tracks"])
        and ((("upmix_preset" in ps) and str(ps["upmix_preset"]) != "off") or (_ai_m_exp in ("hybrid_2stem", "hybrid_4stem")))
    )
    has_any_plain = any(
        not bool(sc.enabled and getattr(t, "spatial", None) is not None and t.spatial.enabled)
        for t in active
    )
    use_upmix = bool(use_upmix and has_any_plain)
    upmixer = None
    pdc_delays = None
    ai_sep = None
    ai_router = None
    ai_mode = str(ps["ai_mode"]) if ("ai_mode" in ps) else "off"
    if use_upmix:
        from upmix_612 import Upmixer612
        upmixer = Upmixer612(sample_rate=float(sample_rate), max_block=max(2048, int(block_size)))
        upmixer.update_from_params(ps)
        tot_pdc = upmixer.algorithmic_latency_samples if upmixer.preset != "off" else 0
        if ai_mode in ("hybrid_2stem", "hybrid_4stem"):
            from ai_worker import CausalDspSeparator
            from ai_stem_router import StemDomeRouter
            ai_sep = CausalDspSeparator(sample_rate=int(sample_rate), stems=4 if ai_mode == "hybrid_4stem" else 2)
            ai_router = StemDomeRouter(max_block=max(2048, int(block_size)))
            tot_pdc += ai_sep.algo_latency_samples
        pdc_delays = [StaticWholeSampleDelay(tot_pdc) for _ in range(n_ch)]

    out = np.zeros((total_len, n_ch), dtype=np.float32)
    pos = 0
    while pos < total_len:
        n = min(block_size, total_len - pos)
        block = np.zeros((n, n_ch), dtype=np.float32)
        plain_st = np.zeros((n, 2), dtype=np.float32) if use_upmix else None
        has_plain = False
        t_mid = (pos + 0.5 * n) / float(sample_rate)
        for loop_idx in range(loops):
            timeline_pos = pos - loop_idx * arr_len
            if arr_len > 0 and (timeline_pos + n <= 0 or timeline_pos >= arr_len):
                continue
            for idx, (t, chain) in enumerate(zip(active, chains)):
                mono = _render_track_mono(t, chain, timeline_pos, n)
                if not np.any(mono):
                    continue
                sp = getattr(t, "spatial", None)
                is_3d = bool(sc.enabled and sp is not None and sp.enabled)
                if use_upmix and not is_3d:
                    pan = max(-1.0, min(1.0, float(getattr(t, "pan", 0.0))))
                    lg = float(t.gain) * (1.0 - max(pan, 0.0))
                    rg = float(t.gain) * (1.0 + min(pan, 0.0))
                    if getattr(t, "has_stereo", False):
                        sl_t, sr_t = t.get_stereo_samples(timeline_pos, n)
                        plain_st[:, 0] += sl_t * np.float32(lg)
                        plain_st[:, 1] += sr_t * np.float32(rg)
                    else:
                        plain_st[:, 0] += mono * np.float32(lg)
                        plain_st[:, 1] += mono * np.float32(rg)
                    has_plain = True
                    continue
                x, y, z, _, _, _ = _track_3d_pos(t, t_mid, sc)
                spread = sp.spread if sp is not None else 0.0
                sp_deg = max(float(ps["vbap_spread_deg"]), float(spread) * 90.0)
                g_new = engine.compute_gains((x, y, z), include_distance=True, spread_deg=sp_deg)
                smoothers[idx].apply_add(mono, g_new, block)
        if use_upmix:
            if pdc_delays is not None:
                for ch in range(n_ch):
                    block[:, ch] = pdc_delays[ch].process(block[:, ch]).astype(np.float32)
            u8 = np.zeros((n, 8), dtype=np.float32)
            if ai_sep is not None and ai_router is not None:
                st8 = np.zeros((n, 8), dtype=np.float32)
                derev = float(ps["ai_dialogue_dereverb"]) if "ai_dialogue_dereverb" in ps else 0.0
                ai_sep.process_block(plain_st, st8, n, dereverb=derev)
                ai_router.route_into(st8, upmixer, ps, u8, n, is_4stem=(ai_mode == "hybrid_4stem"))
            else:
                upmixer.process_block(plain_st, u8, n)
            block[:, :n_ch] += u8[:, :n_ch]

        feeds = np.empty((n, n_ch), dtype=np.float64)
        for ch in range(n_ch):
            feeds[:, ch] = delays[ch].process(block[:, ch]) * trims[ch]
        if bass is not None:
            feeds = bass.process_fold_block(feeds, fold_gain_db=fold_db)
        out[pos:pos + n, :] = (feeds * float(master_gain)).astype(np.float32)
        pos += n
        if progress_cb is not None:
            progress_cb(min(1.0, pos / float(total_len)))

    if limiter:
        for ch in range(n_ch):
            out[:, ch] = soft_limit(out[:, ch])
    return out


def render_quad_bed(
    tracks,
    sample_rate,
    scene=None,
    speakers=None,
    limiter=False,
    loop_count=1,
    master_gain=1.0,
    extra_tail_sec=1.5,
    progress_cb=None,
    block_size=RENDER_BLOCK,
    fold=True,
    fold_gain_db=None,
    xover_hz=None,
):
    """Offline 4-speaker desk quad render: float32 `(frames, 4)` in logical order FL FR RL RR."""
    return _render_speaker_bed(
        tracks,
        sample_rate,
        n_channels=4,
        expected_label="FL FR RL RR",
        scene=scene,
        speakers=speakers,
        limiter=limiter,
        loop_count=loop_count,
        master_gain=master_gain,
        extra_tail_sec=extra_tail_sec,
        progress_cb=progress_cb,
        block_size=block_size,
        fold=fold,
        fold_gain_db=fold_gain_db,
        xover_hz=xover_hz,
        whole_sample_delay=False,
        use_quad_xover=True,
    )


def render_hex_bed(
    tracks,
    sample_rate,
    scene=None,
    speakers=None,
    limiter=False,
    loop_count=1,
    master_gain=1.0,
    extra_tail_sec=1.5,
    progress_cb=None,
    block_size=RENDER_BLOCK,
):
    """Offline 6-speaker desk hex render: float32 `(frames, 6)` in logical order FL FR SL SR RL RR.

    Hex path rule (HEX_PLAN.md rule 4 & Phase H4): panner gains (smoothed linearly per block),
    per-speaker whole-sample delay and trim (`polarity * 10^(gain_db/20)`), master gain, and
    optional soft limiter. No EQ, crossover, bass fold or other filter.
    """
    return _render_speaker_bed(
        tracks,
        sample_rate,
        n_channels=6,
        expected_label="FL FR SL SR RL RR",
        scene=scene,
        speakers=speakers,
        limiter=limiter,
        loop_count=loop_count,
        master_gain=master_gain,
        extra_tail_sec=extra_tail_sec,
        progress_cb=progress_cb,
        block_size=block_size,
        fold=False,
        fold_gain_db=None,
        xover_hz=None,
        whole_sample_delay=True,
        use_quad_xover=False,
    )


def render_hex612_bed(
    tracks, sample_rate, scene=None, speakers=None, limiter=False,
    loop_count=1, master_gain=1.0, extra_tail_sec=1.5, progress_cb=None, block_size=RENDER_BLOCK,
):
    """Offline 8-speaker 6.1.2 dome render: float32 (frames, 8) in logical order FL FR SL SR RL RR TL TR (C13/P13a)."""
    if speakers is None and (scene is None or len(getattr(scene, "speakers", ())) != 8):
        import speaker_sets as ssets
        ps = getattr(scene, "params", None) if scene is not None else None
        speakers = ssets.make_desk_hex_612_preset(params=ps)
    return _render_speaker_bed(
        tracks, sample_rate, n_channels=8, expected_label="FL FR SL SR RL RR TL TR",
        scene=scene, speakers=speakers, limiter=limiter, loop_count=loop_count,
        master_gain=master_gain, extra_tail_sec=extra_tail_sec, progress_cb=progress_cb,
        block_size=block_size, fold=False, fold_gain_db=None, xover_hz=None,
        whole_sample_delay=True, use_quad_xover=False,
    )


def render_ambix(
    tracks, sample_rate, scene=None, order=1, loop_count=1,
    master_gain=1.0, extra_tail_sec=1.5, progress_cb=None, room_free=False,
):
    """Render AmbiX (ACN/SN3D) Ambisonics WAV array for order 1, 2, or 3 (4, 9, or 16 ch)."""
    ord_n = int(clamp(int(order), 1, 3))
    n_ch = (ord_n + 1) * (ord_n + 1)
    if not tracks:
        return np.zeros((sample_rate, n_ch), dtype=np.float32)
    from spatial_panner import sh_encode_sn3d, distance_gain
    sc = scene.clone() if scene is not None else SpatialScene()
    has_v3 = hasattr(sc, "params")
    active = _active_tracks(tracks)
    arr_len, loops, total_len = _arrangement_total(tracks, sample_rate, loop_count, extra_tail_sec)
    chains = [t.effects.clone() for t in active]
    prev_g = [None] * len(active)
    use_doppler = bool(has_v3 and sc.params["doppler_enabled"])
    if use_doppler:
        from spatial_propagation import PropagationProcessor
        prop_procs = [PropagationProcessor(sample_rate, sc.params, offline_sinc16=True) for _ in active]
    else:
        prop_procs = None
    lis = sc.listener if hasattr(sc, "listener") else None
    out = np.zeros((total_len, n_ch), dtype=np.float32)
    pos = 0
    while pos < total_len:
        n = min(RENDER_BLOCK, total_len - pos)
        block = np.zeros((n, n_ch), dtype=np.float32)
        t_mid = (pos + 0.5 * n) / float(sample_rate)
        ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
        for loop_idx in range(loops):
            timeline_pos = pos - loop_idx * arr_len
            if arr_len > 0 and (timeline_pos + n <= 0 or timeline_pos >= arr_len):
                continue
            for idx, (t, chain) in enumerate(zip(active, chains)):
                mono = _render_track_mono(t, chain, timeline_pos, n)
                if not np.any(mono):
                    continue
                x, y, z, _, _, dist = _track_3d_pos(t, t_mid, sc)
                p_loc = lis.world_to_listener((x, y, z)) if lis is not None else np.array([x, y, z], dtype=np.float64)
                if use_doppler and prop_procs is not None:
                    t_end = (pos + n) / float(sample_rate)
                    lis_pos = lis.position if lis is not None else (0.0, 0.0, 0.0)
                    mono, _ = prop_procs[idx].process_block(
                        mono, (x, y, z), listener_pos=lis_pos, params=sc.params,
                        apply_distance_gain=False, apply_air_absorption=True, t_end_sec=t_end,
                    )
                g_dist = distance_gain(float(np.linalg.norm(p_loc)), sc.params) if has_v3 else (1.0 / (1.0 + 0.30 * max(0.0, dist - 0.8)))
                g_new = (sh_encode_sn3d(ord_n, p_loc) * g_dist).astype(np.float32)
                g_old = prev_g[idx] if prev_g[idx] is not None else g_new
                prev_g[idx] = g_new
                for ch in range(n_ch):
                    g0, g1 = float(g_old[ch]), float(g_new[ch])
                    if abs(g0) < 1e-6 and abs(g1) < 1e-6:
                        continue
                    if abs(g1 - g0) < 1e-5:
                        block[:, ch] += mono * g1
                    else:
                        block[:, ch] += mono * (g0 + (g1 - g0) * ramp)
        out[pos:pos + n, :] = block * float(master_gain)
        pos += n
        if progress_cb is not None:
            progress_cb(min(1.0, pos / float(total_len)))
    if has_v3 and sc.params["panner"] != "legacy" and sc.params["limiter_enabled"]:
        from spatial_mastering import apply_true_peak_limiter
        out = apply_true_peak_limiter(out, sample_rate=sample_rate, params=sc.params)
    else:
        for ch in range(n_ch):
            out[:, ch] = soft_limit(out[:, ch])
    return out


def render_ambix_foa(
    tracks,
    sample_rate,
    scene=None,
    loop_count=1,
    master_gain=1.0,
    extra_tail_sec=1.5,
    progress_cb=None,
):
    """Render 4-channel First-Order Ambisonics (AmbiX ACN/SN3D: W, Y, Z, X)."""
    if not tracks:
        return np.zeros((sample_rate, 4), dtype=np.float32)

    sc = scene.clone() if scene is not None else SpatialScene()
    active = _active_tracks(tracks)
    arr_len, loops, total_len = _arrangement_total(tracks, sample_rate, loop_count, extra_tail_sec)
    chains = [t.effects.clone() for t in active]
    prev_g = [None] * len(active)

    out = np.zeros((total_len, 4), dtype=np.float32)
    pos = 0
    while pos < total_len:
        n = min(RENDER_BLOCK, total_len - pos)
        block = np.zeros((n, 4), dtype=np.float32)
        t_mid = (pos + 0.5 * n) / float(sample_rate)
        ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)

        for loop_idx in range(loops):
            timeline_pos = pos - loop_idx * arr_len
            if arr_len > 0 and (timeline_pos + n <= 0 or timeline_pos >= arr_len):
                continue
            for idx, (t, chain) in enumerate(zip(active, chains)):
                mono = _render_track_mono(t, chain, timeline_pos, n)
                if not np.any(mono):
                    continue
                x, y, z, _, _, _ = _track_3d_pos(t, t_mid, sc)
                g_new = ambix_foa_gains(x, y, z)
                g_old = prev_g[idx] if prev_g[idx] is not None else g_new
                prev_g[idx] = g_new
                for ch in range(4):
                    g0, g1 = g_old[ch], g_new[ch]
                    if abs(g1 - g0) < 1e-5:
                        block[:, ch] += mono * g1
                    else:
                        block[:, ch] += mono * (g0 + (g1 - g0) * ramp)

        out[pos:pos + n, :] = block * float(master_gain)
        pos += n
        if progress_cb is not None:
            progress_cb(min(1.0, pos / float(total_len)))

    for ch in range(4):
        out[:, ch] = soft_limit(out[:, ch])
    return out


# --------------------------------------------------------------------------- #
# Low-level 24-bit PCM WAV / RF64 Writer (supports bext, chna, axml chunks)
# --------------------------------------------------------------------------- #
def _float_to_pcm24_bytes(audio_2d):
    a = np.clip(np.asarray(audio_2d, dtype=np.float32), -1.0, 1.0)
    if a.ndim == 1:
        a = a[:, None]
    i32 = np.rint(a * 8388607.0).astype("<i4")
    raw4 = i32.view(np.uint8).reshape(-1, 4)
    return np.ascontiguousarray(raw4[:, :3]).tobytes()


def write_wav_pcm24(path, audio_2d, sample_rate, extra_chunks=None):
    """Write a standard 24-bit PCM WAV (or RF64 WAV automatically if >4 GB)
    with optional extra RIFF chunks (e.g. bext, chna, axml for Dolby Atmos ADM)."""
    arr = np.asarray(audio_2d, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[:, None]
    n_frames, n_ch = arr.shape
    sr = int(sample_rate)
    bytes_per_sample = 3
    block_align = n_ch * bytes_per_sample
    byte_rate = sr * block_align
    data_size = n_frames * block_align

    if n_ch <= 2:
        fmt_payload = struct.pack(
            "<HHIIHH",
            1,                  # WAVE_FORMAT_PCM
            n_ch,
            sr,
            byte_rate,
            block_align,
            24,
        )
    else:
        subformat_pcm = b"\x01\x00\x00\x00\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"
        ch_mask = 0x0000003F if n_ch == 6 else (0x0000063F if n_ch == 12 else 0)
        fmt_payload = struct.pack(
            "<HHIIHHHHI16s",
            0xFFFE,
            n_ch,
            sr,
            byte_rate,
            block_align,
            24,
            22,
            24,
            ch_mask,
            subformat_pcm,
        )

    chunks_before_data = []
    chunks_after_data = []
    if extra_chunks:
        for cid, payload in extra_chunks:
            if cid in (b"bext", b"chna"):
                chunks_before_data.append((cid, payload))
            else:
                chunks_after_data.append((cid, payload))

    def _chunk_len(payload):
        return 8 + len(payload) + (len(payload) & 1)

    total_body = (
        4
        + _chunk_len(fmt_payload)
        + sum(_chunk_len(p) for _, p in chunks_before_data)
        + 8 + data_size + (data_size & 1)
        + sum(_chunk_len(p) for _, p in chunks_after_data)
    )
    use_rf64 = (total_body >= RIFF_MAX_BYTES) or (data_size >= RIFF_MAX_BYTES)
    if use_rf64:
        ds64_size = 28
        total_body += 8 + ds64_size

    def _write_chunk(fh, cid, payload):
        fh.write(cid)
        fh.write(struct.pack("<I", len(payload)))
        fh.write(payload)
        if len(payload) & 1:
            fh.write(b"\x00")

    with open(path, "wb") as fh:
        if use_rf64:
            fh.write(b"RF64")
            fh.write(struct.pack("<I", 0xFFFFFFFF))
            fh.write(b"WAVE")
            ds64_payload = struct.pack("<QQQI", total_body, data_size, n_frames, 0)
            _write_chunk(fh, b"ds64", ds64_payload)
        else:
            fh.write(b"RIFF")
            fh.write(struct.pack("<I", total_body))
            fh.write(b"WAVE")

        for cid, payload in chunks_before_data:
            _write_chunk(fh, cid, payload)

        _write_chunk(fh, b"fmt ", fmt_payload)

        fh.write(b"data")
        fh.write(struct.pack("<I", 0xFFFFFFFF if use_rf64 else data_size))
        chunk_frames = max(1, (4 * 1024 * 1024) // max(block_align, 1))
        pos = 0
        while pos < n_frames:
            end = min(n_frames, pos + chunk_frames)
            fh.write(_float_to_pcm24_bytes(arr[pos:end]))
            pos = end
        if data_size & 1:
            fh.write(b"\x00")

        for cid, payload in chunks_after_data:
            _write_chunk(fh, cid, payload)


# --------------------------------------------------------------------------- #
# Dolby Atmos ADM BWF Builder (ITU-R BS.2076: bext + chna + axml)
# --------------------------------------------------------------------------- #
def _fmt_adm_time(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    rem = sec - h * 3600
    m = int(rem // 60)
    s = rem - m * 60
    return f"{h:02d}:{m:02d}:{s:08.5f}"


def _build_bext_chunk(description="Live Looper Pro 3D Atmos ADM Master",
                      originator="Live Looper Pro 2.0"):
    """Build a 602-byte EBU Tech 3285 Broadcast Audio Extension (bext) chunk."""
    now = datetime.datetime.now()
    date_str = now.strftime("%Y-%m-%d").encode("ascii")
    time_str = now.strftime("%H:%M:%S").encode("ascii")

    def _pad(s, length):
        b = s.encode("ascii", "replace")[:length]
        return b + b"\x00" * (length - len(b))

    return struct.pack(
        "<256s32s32s10s8sQH64s5H180s",
        _pad(description, 256),
        _pad(originator, 32),
        _pad("LLP3D_ADM_0001", 32),
        date_str,
        time_str,
        0,              # TimeReference (uint64)
        1,              # Version (uint16)
        b"\x00" * 64,   # UMID
        0, 0, 0, 0, 0,  # Loudness values (5x uint16)
        b"\x00" * 180,  # Reserved
    )


def _build_chna_chunk(n_objects):
    """Build ITU-R BS.2076 chna chunk mapping each WAV channel (1..N) to its
    audioTrackUID, audioTrackFormatID, and audioPackFormatID."""
    header = struct.pack("<HH", n_objects, n_objects)
    entries = []
    for idx in range(1, n_objects + 1):
        uid = f"ATU_{idx:08x}".encode("ascii")
        tf_id = f"AT_0003{idx:04x}_01".encode("ascii")
        pf_id = f"AP_0003{idx:04x}".encode("ascii")
        entries.append(struct.pack("<H12s14s11sx", idx, uid, tf_id, pf_id))
    return header + b"".join(entries)


def _adm_source_width_deg(track, scene):
    sp = getattr(track, "spatial", None)
    if sp is not None and getattr(sp, "width_deg_override", None) is not None:
        return float(clamp(float(sp.width_deg_override), 0.0, 360.0))
    reg_w = float(scene.params["width_deg"]) if (scene is not None and hasattr(scene, "params")) else 0.0
    spread_w = (float(sp.spread) * 90.0) if sp is not None else 0.0
    return float(clamp(max(reg_w, spread_w), 0.0, 360.0))


def _adm_room_metadata_lines(scene):
    if scene is None or not hasattr(scene, "room_b"):
        return []
    rb = scene.room_b
    has_p = hasattr(scene, "params")
    rb_en = bool(scene.params["room_b_enabled"]) if has_p else True
    wet = float(scene.params["wet"]) if has_p else float(getattr(scene, "room_wet", 0.0))
    try:
        import spatial_room as _srm
        rt_mid = _srm.analyze_room(rb, scene.params if has_p else None).rt60_mid_sec
    except Exception:
        rt_mid = 0.0
    return [
        f'          <audioProgrammeReferenceScreen/>',
        f'          <!-- aux2noteRoomMetadata shape="{rb.shape}" L="{rb.L:.2f}" W="{rb.W:.2f}" '
        f'H="{rb.H:.2f}" R="{rb.R:.2f}" rt60_mid_s="{rt_mid:.3f}" wet="{wet:.3f}" enabled="{int(rb_en)}" -->',
    ]


def _build_axml_chunk(tracks_used, scene, total_sec, keyframe_hz=15.0,
                      programme_name="Live Looper Pro 3D Mix"):
    """Generate ITU-R BS.2076 ADM XML with dynamic Cartesian 3D motion blocks
    for every track object."""
    n_obj = len(tracks_used)
    step = 1.0 / clamp(float(keyframe_hz), 1.0, 60.0)
    dur_str = _fmt_adm_time(total_sec)
    stage_r = scene.stage_radius if scene is not None else 5.0

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<ebuCoreMain xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns="urn:ebu:metadata-schema:ebuCore_2016">',
        '  <coreMetadata>',
        '    <format>',
        '      <audioFormatExtended version="ITU-R_BS.2076-2">',
        f'        <audioProgramme audioProgrammeID="APR_1001" '
        f'audioProgrammeName="{xml_escape.escape(programme_name)}" '
        f'start="00:00:00.00000" end="{dur_str}">',
        '          <audioContentIDRef>ACO_1001</audioContentIDRef>',
        *_adm_room_metadata_lines(scene),
        '        </audioProgramme>',
        '        <audioContent audioContentID="ACO_1001" audioContentName="3D Objects">',
    ]
    for idx in range(1, n_obj + 1):
        lines.append(f'          <audioObjectIDRef>AO_{0x1000 + idx:04x}</audioObjectIDRef>')
    lines.append('        </audioContent>')

    for idx, t in enumerate(tracks_used, 1):
        safe_name = xml_escape.escape(str(t.name or f"Track {idx}"))
        lines.append(
            f'        <audioObject audioObjectID="AO_{0x1000 + idx:04x}" '
            f'audioObjectName="{safe_name}" start="00:00:00.00000" duration="{dur_str}">'
        )
        lines.append(f'          <audioPackFormatIDRef>AP_0003{idx:04x}</audioPackFormatIDRef>')
        lines.append(f'          <audioTrackUIDRef>ATU_{idx:08x}</audioTrackUIDRef>')
        lines.append('        </audioObject>')

    for idx, t in enumerate(tracks_used, 1):
        safe_name = xml_escape.escape(str(t.name or f"Track {idx}"))
        lines.append(
            f'        <audioPackFormat audioPackFormatID="AP_0003{idx:04x}" '
            f'audioPackFormatName="{safe_name}" typeLabel="0003" typeDefinition="Objects">'
        )
        lines.append(f'          <audioChannelFormatIDRef>AC_0003{idx:04x}</audioChannelFormatIDRef>')
        lines.append('        </audioPackFormat>')

    for idx, t in enumerate(tracks_used, 1):
        safe_name = xml_escape.escape(str(t.name or f"Track {idx}"))
        sp = getattr(t, "spatial", None)
        is_moving = (
            sp is not None
            and sp.enabled
            and (
                sp.mode != "static"
                or (scene is not None and abs(scene.master_spin_rpm) > 1e-4)
            )
        )
        lines.append(
            f'        <audioChannelFormat audioChannelFormatID="AC_0003{idx:04x}" '
            f'audioChannelFormatName="{safe_name}" typeLabel="0003" typeDefinition="Objects">'
        )
        if not is_moving:
            x, y, z, _, _, _ = _track_3d_pos(t, 0.0, scene)
            ax, ay, az = cartesian_to_adm(x, y, z, stage_r)
            lines.append(
                f'          <audioBlockFormat audioBlockFormatID="AB_0003{idx:04x}_00000001" '
                f'rtime="00:00:00.00000" duration="{dur_str}">'
            )
            lines.append('            <cartesian>1</cartesian>')
            lines.append(f'            <position coordinate="X">{ax:.4f}</position>')
            lines.append(f'            <position coordinate="Y">{ay:.4f}</position>')
            lines.append(f'            <position coordinate="Z">{az:.4f}</position>')
            w_deg = _adm_source_width_deg(t, scene)
            if w_deg > 1e-3:
                lines.append(f'            <width>{w_deg:.2f}</width>')
            lines.append('          </audioBlockFormat>')
        else:
            t_cur = 0.0
            blk_idx = 1
            while t_cur < total_sec - 1e-5:
                t_next = min(total_sec, t_cur + step)
                dt = max(t_next - t_cur, 1e-5)
                x, y, z, _, _, _ = _track_3d_pos(t, t_cur + 0.5 * dt, scene)
                ax, ay, az = cartesian_to_adm(x, y, z, stage_r)
                lines.append(
                    f'          <audioBlockFormat audioBlockFormatID="AB_0003{idx:04x}_{blk_idx:08x}" '
                    f'rtime="{_fmt_adm_time(t_cur)}" duration="{_fmt_adm_time(dt)}">'
                )
                lines.append('            <cartesian>1</cartesian>')
                lines.append(f'            <position coordinate="X">{ax:.4f}</position>')
                lines.append(f'            <position coordinate="Y">{ay:.4f}</position>')
                lines.append(f'            <position coordinate="Z">{az:.4f}</position>')
                w_deg = _adm_source_width_deg(t, scene)
                if w_deg > 1e-3:
                    lines.append(f'            <width>{w_deg:.2f}</width>')
                lines.append('          </audioBlockFormat>')
                t_cur = t_next
                blk_idx += 1
        lines.append('        </audioChannelFormat>')

    for idx, t in enumerate(tracks_used, 1):
        safe_name = xml_escape.escape(str(t.name or f"Track {idx}"))
        lines.append(
            f'        <audioStreamFormat audioStreamFormatID="AS_0003{idx:04x}" '
            f'audioStreamFormatName="{safe_name}" formatLabel="0001" formatDefinition="PCM">'
        )
        lines.append(f'          <audioChannelFormatIDRef>AC_0003{idx:04x}</audioChannelFormatIDRef>')
        lines.append(f'          <audioTrackFormatIDRef>AT_0003{idx:04x}_01</audioTrackFormatIDRef>')
        lines.append('        </audioStreamFormat>')

        lines.append(
            f'        <audioTrackFormat audioTrackFormatID="AT_0003{idx:04x}_01" '
            f'audioTrackFormatName="{safe_name}" formatLabel="0001" formatDefinition="PCM">'
        )
        lines.append(f'          <audioStreamFormatIDRef>AS_0003{idx:04x}</audioStreamFormatIDRef>')
        lines.append('        </audioTrackFormat>')

        lines.append(
            f'        <audioTrackUID UID="ATU_{idx:08x}" sampleRate="48000" bitDepth="24">'
        )
        lines.append(f'          <audioTrackFormatIDRef>AT_0003{idx:04x}_01</audioTrackFormatIDRef>')
        lines.append(f'          <audioPackFormatIDRef>AP_0003{idx:04x}</audioPackFormatIDRef>')
        lines.append('        </audioTrackUID>')

    lines += [
        '      </audioFormatExtended>',
        '    </format>',
        '  </coreMetadata>',
        '</ebuCoreMain>',
        '',
    ]
    return "\n".join(lines).encode("utf-8")


def export_atmos_adm_bwf(
    path,
    tracks,
    sample_rate,
    scene=None,
    loop_count=1,
    master_gain=1.0,
    extra_tail_sec=1.5,
    keyframe_hz=15.0,
    programme_name="Live Looper Pro 3D Mix",
    progress_cb=None,
):
    """Render an ITU-R BS.2076 Dolby Atmos ADM BWF (.wav) file with one discrete
    mono object channel per active track (up to 118 objects) and full time-stamped
    3D Cartesian trajectory metadata."""
    sc = scene.clone() if scene is not None else SpatialScene()
    active = _active_tracks(tracks)
    if not active:
        arr = np.zeros((sample_rate, 1), dtype=np.float32)
        write_wav_pcm24(path, arr, sample_rate)
        return path

    objects = active[:MAX_ADM_OBJECTS]
    overflow = active[MAX_ADM_OBJECTS:]
    n_obj = len(objects)
    arr_len, loops, total_len = _arrangement_total(tracks, sample_rate, loop_count, extra_tail_sec)
    total_sec = total_len / float(sample_rate)

    chains_obj = [t.effects.clone() for t in objects]
    chains_ov = [t.effects.clone() for t in overflow]

    audio = np.zeros((total_len, n_obj), dtype=np.float32)
    pos = 0
    while pos < total_len:
        n = min(RENDER_BLOCK, total_len - pos)
        for loop_idx in range(loops):
            timeline_pos = pos - loop_idx * arr_len
            if arr_len > 0 and (timeline_pos + n <= 0 or timeline_pos >= arr_len):
                continue
            for i, (t, chain) in enumerate(zip(objects, chains_obj)):
                mono = _render_track_mono(t, chain, timeline_pos, n)
                if np.any(mono):
                    audio[pos:pos + n, i] += mono * float(master_gain)
            for t, chain in zip(overflow, chains_ov):
                mono = _render_track_mono(t, chain, timeline_pos, n)
                if np.any(mono):
                    audio[pos:pos + n, n_obj - 1] += mono * float(master_gain)
        pos += n
        if progress_cb is not None:
            progress_cb(min(0.85, 0.85 * pos / float(total_len)))

    for ch in range(n_obj):
        audio[:, ch] = soft_limit(audio[:, ch])

    bext = _build_bext_chunk(description=f"{programme_name} ({n_obj} 3D objects)")
    chna = _build_chna_chunk(n_obj)
    axml = _build_axml_chunk(objects, sc, total_sec, keyframe_hz=keyframe_hz,
                             programme_name=programme_name)
    if int(sample_rate) != 48000:
        axml = axml.replace(b'sampleRate="48000"', f'sampleRate="{int(sample_rate)}"'.encode("ascii"))

    write_wav_pcm24(
        path,
        audio,
        sample_rate,
        extra_chunks=[(b"bext", bext), (b"chna", chna), (b"axml", axml)],
    )
    if progress_cb is not None:
        progress_cb(1.0)
    return path


def export_stereo_mp3(path, stereo_float, sample_rate, bitrate=320):
    import lameenc

    pcm = np.clip(np.asarray(stereo_float, dtype=np.float32), -1.0, 1.0)
    pcm16 = (pcm * 32767.0).astype(np.int16)

    encoder = lameenc.Encoder()
    encoder.set_bit_rate(int(bitrate))
    encoder.set_in_sample_rate(int(sample_rate))
    encoder.set_channels(2)
    encoder.set_quality(2)

    mp3_data = encoder.encode(pcm16.tobytes())
    mp3_data += encoder.flush()

    with open(path, "wb") as f:
        f.write(mp3_data)
    return path


def export_batch(
    out_dir,
    base_name,
    formats,
    tracks,
    sample_rate,
    scene=None,
    loop_count=1,
    master_gain=1.0,
    master_fx=None,
    extra_tail_sec=1.5,
    mp3_bitrate=320,
    adm_keyframe_hz=15.0,
    progress_cb=None,
    parallel=True,
    max_workers=None,
    room_free=False,
):
    """Render all requested `formats` into `out_dir/<base_name><suffix>`.
    Groups stereo formats sharing the same listening mode so each mode is
    rendered once, and executes independent format jobs in parallel across
    CPU cores (OpenBLAS, SciPy, lameenc, and 24-bit WAV I/O all release the GIL).
    Returns list of (format_key, output_path, warning_or_None) in input order."""
    os.makedirs(out_dir, exist_ok=True)
    fmts = [k for k in formats if k in FORMAT_MAP]
    if not fmts:
        return []

    # Group jobs so headphones MP3+WAV share one render, laptop MP3+WAV share one render,
    # while Atmos ADM, 7.1.4, 5.1, and Ambisonics each run as independent parallel jobs.
    jobs = []
    hp_keys = [k for k in fmts if k in ("binaural_wav", "binaural_mp3")]
    lp_keys = [k for k in fmts if k in ("laptop_wav", "laptop_mp3")]
    if hp_keys:
        jobs.append(("stereo", "headphones", hp_keys))
    if lp_keys:
        jobs.append(("stereo", "laptop", lp_keys))
    for k in fmts:
        if k in ("atmos_adm", "bed_612", "bed_714", "surround_51", "ambix_foa", "ambix_soa", "ambix_toa"):
            jobs.append((k, k, [k]))

    prog_lock = threading.Lock()
    job_prog = [0.0] * len(jobs)

    def _report(j_idx, frac, msg):
        if progress_cb is None:
            return
        with prog_lock:
            job_prog[j_idx] = clamp(float(frac), 0.0, 1.0)
            overall = sum(job_prog) / float(max(len(jobs), 1))
        progress_cb(overall, msg)

    def _run_job(j_idx, kind, arg, keys):
        out = {}
        if kind == "stereo":
            label = "3D Binaural (Headphones)" if arg == "headphones" else "3D Laptop Speakers"
            _report(j_idx, 0.0, f"Rendering {label}...")
            stereo = render_spatial_stereo(
                tracks, sample_rate, scene=scene, listening_mode=arg,
                loop_count=loop_count, master_gain=master_gain,
                master_fx=master_fx, extra_tail_sec=extra_tail_sec,
                progress_cb=lambda f: _report(j_idx, f * 0.85, f"Rendering {label}..."),
                room_free=room_free,
            )
            for k in keys:
                flab, suf = FORMAT_MAP[k]
                out_path = os.path.join(out_dir, base_name + suf)
                if k.endswith("_mp3"):
                    try:
                        export_stereo_mp3(out_path, stereo, sample_rate, bitrate=mp3_bitrate)
                        out[k] = (k, out_path, None)
                    except ImportError:
                        fallback = os.path.splitext(out_path)[0] + ".wav"
                        write_wav_pcm24(fallback, stereo, sample_rate)
                        out[k] = (k, fallback, "lameenc not installed — wrote WAV instead")
                else:
                    write_wav_pcm24(out_path, stereo, sample_rate)
                    out[k] = (k, out_path, None)
            _report(j_idx, 1.0, f"Finished {label}")
            return out

        k = keys[0]
        flab, suf = FORMAT_MAP[k]
        out_path = os.path.join(out_dir, base_name + suf)
        _report(j_idx, 0.0, f"Rendering {flab}...")

        if kind == "atmos_adm":
            export_atmos_adm_bwf(
                out_path, tracks, sample_rate, scene=scene,
                loop_count=loop_count, master_gain=master_gain,
                extra_tail_sec=extra_tail_sec, keyframe_hz=adm_keyframe_hz,
                programme_name=base_name,
                progress_cb=lambda f: _report(j_idx, f, f"Rendering {flab}..."),
            )
        elif kind == "bed_612":
            multi = render_hex612_bed(
                tracks, sample_rate, scene=scene, limiter=True, loop_count=loop_count,
                master_gain=master_gain, extra_tail_sec=extra_tail_sec,
                progress_cb=lambda f: _report(j_idx, f * 0.9, f"Rendering {flab}..."),
            )
            write_wav_pcm24(out_path, multi, sample_rate)
        elif kind in ("bed_714", "surround_51"):
            lname = "7.1.4" if kind == "bed_714" else "5.1"
            multi = render_surround_bed(
                tracks, sample_rate, scene=scene, layout_name=lname,
                loop_count=loop_count, master_gain=master_gain,
                extra_tail_sec=extra_tail_sec,
                progress_cb=lambda f: _report(j_idx, f * 0.9, f"Rendering {flab}..."),
                room_free=room_free,
            )
            write_wav_pcm24(out_path, multi, sample_rate)
        elif kind in ("ambix_foa", "ambix_soa", "ambix_toa"):
            ord_n = {"ambix_foa": 1, "ambix_soa": 2, "ambix_toa": 3}[kind]
            if kind == "ambix_foa" and (scene is None or not hasattr(scene, "params") or scene.params["panner"] == "legacy"):
                ambi = render_ambix_foa(
                    tracks, sample_rate, scene=scene, loop_count=loop_count,
                    master_gain=master_gain, extra_tail_sec=extra_tail_sec,
                    progress_cb=lambda f: _report(j_idx, f * 0.9, f"Rendering {flab}..."),
                )
            else:
                ambi = render_ambix(
                    tracks, sample_rate, scene=scene, order=ord_n, loop_count=loop_count,
                    master_gain=master_gain, extra_tail_sec=extra_tail_sec,
                    progress_cb=lambda f: _report(j_idx, f * 0.9, f"Rendering {flab}..."),
                    room_free=room_free,
                )
            write_wav_pcm24(out_path, ambi, sample_rate)

        out[k] = (k, out_path, None)
        _report(j_idx, 1.0, f"Finished {flab}")
        return out

    result_map = {}
    workers = max_workers or min(len(jobs), max(1, os.cpu_count() or 2))
    if parallel and len(jobs) > 1 and workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_run_job, idx, kind, arg, keys)
                    for idx, (kind, arg, keys) in enumerate(jobs)]
            for fut in as_completed(futs):
                result_map.update(fut.result())
    else:
        for idx, (kind, arg, keys) in enumerate(jobs):
            result_map.update(_run_job(idx, kind, arg, keys))

    return [result_map[k] for k in fmts if k in result_map]
