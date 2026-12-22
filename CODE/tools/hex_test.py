"""Hexagon speaker test (Phase H3 thin wrapper over speaker_test + speaker_sets).

Usage: python tools/hex_test.py identify|noise|pairs|circle [--device N] [--list]
"""
import argparse
import json
import os
import sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import hex_layout as hx  # noqa: E402
import speaker_test as st  # noqa: E402
from speaker_sets import HEX_SET  # noqa: E402
from spatial_params import PARAM_BY_KEY  # noqa: E402
from output_router import OutputRouter  # noqa: E402

SR = 48000
CONFIG = os.path.join(ROOT, "hex_balance.json")
DEFAULT_LEVEL_DBFS = -14.0


def build(mode):
    """Build a 6-column float32 test array via the shared `speaker_test` module."""
    gain = float(10.0 ** (DEFAULT_LEVEL_DBFS / 20.0))
    if mode == "identify":
        sig = st.build_loop("T1", SR, speaker_set=HEX_SET) * gain
        return sig.astype(np.float32)
    if mode == "noise":
        # Shared noise waveform per ring position so every speaker has identical energy
        n = SR * 3
        noise = st.fade_edges(st.pink_noise(n, SR, 200.0, 8000.0, seed=11), int(0.05 * SR)) * gain
        gap = np.zeros((SR // 2, 6), dtype=np.float64)
        parts = []
        col_of = HEX_SET.column_of
        for sid in HEX_SET.ring:
            seg = np.zeros((n, 6), dtype=np.float64)
            seg[:, col_of[sid]] = noise
            parts += [seg, gap]
        return np.concatenate(parts, axis=0).astype(np.float32)
    if mode == "pairs":
        ring_pairs = tuple((HEX_SET.ring[i], HEX_SET.ring[(i + 1) % 6]) for i in range(6))
        parts = []
        gap = np.zeros((SR // 2, 6), dtype=np.float64)
        for pair in ring_pairs:
            parts.append(st.build_loop("T3", SR, speaker_set=HEX_SET, targets=pair, hold_s=3.0) * gain)
            parts.append(gap)
        return np.concatenate(parts, axis=0).astype(np.float32)
    if mode == "circle":
        sig = st.build_loop("T7", SR, speaker_set=HEX_SET, circle_period_s=8.0) * gain
        return np.concatenate([sig, sig], axis=0).astype(np.float32)
    raise ValueError(f"unknown mode {mode!r}")


def load_config(path=CONFIG):
    cfg = {"distance_m": {n: 1.0 for n in hx.NAMES}, "trim_db": {n: 0.0 for n in hx.NAMES}}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for key, val in json.load(fh).items():
                if key in cfg and isinstance(val, dict):
                    cfg[key].update(val)
    else:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2)
    return cfg


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="identify", choices=["identify", "noise", "pairs", "circle"])
    ap.add_argument("--device", type=int)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    import sounddevice as sd
    if a.list:
        print(sd.query_devices())
        return 0
    dev = a.device
    if dev is None:
        for api in sd.query_hostapis():
            if api["name"] == "Windows WASAPI":
                dev = api["default_output_device"]
    cfg = load_config()
    sig = hx.apply_balance(build(a.mode), *hx.balance(cfg["distance_m"], cfg["trim_db"], SR))
    # logical FL FR SL SR RL RR -> physical jacks (front pink, side green, rear blue)
    OutputRouter(len(sig)).route(sig, len(sig), PARAM_BY_KEY["dh_column_map"].default, n_channels=6)
    info = sd.query_devices(dev, "output")
    print("Device:", info["name"], "| channels:", info["max_output_channels"])
    if info["max_output_channels"] < 6:
        sys.exit("This device shows fewer than 6 channels. Set Windows speakers to 5.1, or pick --device.")
    print("Playing", a.mode, "- Ctrl+C stops")
    sd.play(sig, SR, device=dev, blocking=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
