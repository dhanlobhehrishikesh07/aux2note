"""Hexagon speaker test.  python tools/hex_test.py identify|noise|pairs|circle [--device N] [--list]"""
import argparse, json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hex_layout as hx

SR = 48000
CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hex_balance.json")


def pink(n, rms_db=-20.0, seed=1):
    spec = np.fft.rfft(np.random.default_rng(seed).standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    spec *= np.where(f >= 20, 1 / np.sqrt(np.maximum(f, 20)), 0)
    x = np.fft.irfft(spec, n)
    x *= 10 ** (rms_db / 20) / np.sqrt(np.mean(x ** 2))
    fade = min(480, n // 2)
    x[:fade] *= np.linspace(0, 1, fade)
    x[-fade:] *= np.linspace(1, 0, fade)
    return np.clip(x, -0.99, 0.99)


def build(mode):
    gap = np.zeros((SR // 2, 6))
    parts = []
    if mode == "identify":                       # FL 1 beep ... RR 6 beeps
        beep = 0.2 * np.sin(2 * np.pi * 880 * np.arange(SR // 8) / SR) * np.hanning(SR // 8)
        for k in range(6):
            one = np.concatenate([beep, np.zeros(SR // 8)])
            seg = np.zeros((len(one) * (k + 1), 6))
            seg[:, k] = np.tile(one, k + 1)
            parts += [seg, gap]
    elif mode in ("noise", "pairs"):
        noise = pink(SR * 3)
        for i in range(6):
            seg = np.zeros((len(noise), 6))
            seg[:, hx.NAMES.index(hx.RING[i])] = noise
            if mode == "pairs":
                seg[:, hx.NAMES.index(hx.RING[(i + 1) % 6])] = noise
            parts += [seg, gap]
    else:                                        # circle: two turns, 8 s each, clockwise
        noise = pink(SR * 16)
        block = 256
        az = -30 + 360 * np.arange(0, len(noise) + block, block) / (SR * 8)
        g = np.array([hx.pan_gains(a) for a in az])
        t = np.arange(len(noise)) / block
        gains = np.stack([np.interp(t, np.arange(len(g)), g[:, k]) for k in range(6)], axis=1)
        parts = [gains * noise[:, None]]
    return np.concatenate(parts).astype(np.float32)


def load_config(path=CONFIG):
    cfg = {"distance_m": {n: 1.0 for n in hx.NAMES}, "trim_db": {n: 0.0 for n in hx.NAMES}}
    if os.path.exists(path):
        with open(path) as fh:
            for key, val in json.load(fh).items():
                cfg[key].update(val)
    else:
        with open(path, "w") as fh:
            json.dump(cfg, fh, indent=2)
    return cfg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="identify", choices=["identify", "noise", "pairs", "circle"])
    ap.add_argument("--device", type=int)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    import sounddevice as sd
    if a.list:
        print(sd.query_devices())
        return
    dev = a.device
    if dev is None:
        for api in sd.query_hostapis():
            if api["name"] == "Windows WASAPI":
                dev = api["default_output_device"]
    cfg = load_config()
    sig = hx.apply_balance(build(a.mode), *hx.balance(cfg["distance_m"], cfg["trim_db"], SR))
    info = sd.query_devices(dev, "output")
    print("Device:", info["name"], "| channels:", info["max_output_channels"])
    if info["max_output_channels"] < 6:
        sys.exit("This device shows fewer than 6 channels. Set Windows speakers to 5.1, or pick --device.")
    print("Playing", a.mode, "- Ctrl+C stops")
    sd.play(sig, SR, device=dev, blocking=True)


if __name__ == "__main__":
    main()
