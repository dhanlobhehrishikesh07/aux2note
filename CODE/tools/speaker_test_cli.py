"""
Desk Quad / Desk Hex speaker tests from the command line (Phase B -> Phase H3).

  python tools/speaker_test_cli.py --list-devices
  python tools/speaker_test_cli.py --device 5 --test T1
  python tools/speaker_test_cli.py --device 5 --channels 6 --test T1
  python tools/speaker_test_cli.py --offline --channels 6 --test T1
  python tools/speaker_test_cli.py --offline --channels 6 --test T6 --targets SL+SR --column-map 0,1,3,2,4,5
"""
import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

import speaker_test as st  # noqa: E402
from desk_quad import CASIO_ORIENTATIONS, ORIENT_BACK  # noqa: E402
from output_router import OutputRouter  # noqa: E402
from spatial_params import PARAM_BY_KEY  # noqa: E402
from speaker_sets import HEX_SET, QUAD_SET, speaker_set_for_channels  # noqa: E402


def parse_targets(text):
    if not text:
        return None
    return tuple(t.strip().upper() for t in text.replace("+", ",").split(",") if t.strip())


def _speaker_set_for_args(args):
    if getattr(args, "hex", False) or int(args.channels) >= 6:
        return HEX_SET
    return QUAD_SET


def _mapping_for_args(args, sset):
    col_map = getattr(args, "column_map", None)
    if col_map:
        return col_map
    if sset.n_channels == 4:
        return args.orientation
    return PARAM_BY_KEY["dh_column_map"].default if sset.n_channels == 6 else sset.identity_map


def build_signal(args):
    sset = _speaker_set_for_args(args)
    opts = {"speaker_set": sset}
    t = parse_targets(args.targets)
    if t:
        opts["targets"] = t
    if args.hold is not None:
        opts["hold_s"] = args.hold
    return st.MultiChannelTestSignal(
        args.test.upper(),
        args.rate,
        level_dbfs=args.level,
        column_map=sset.identity_map,
        **opts,
    )


def run_offline(sig, seconds, channels, block, orientation=ORIENT_BACK, column_map=None):
    """Feed the signal through the router to a fake stream; returns the peak per column."""
    router = OutputRouter(block, max_channels=max(8, channels))
    n_ch = sig.n_channels
    mapping = column_map if column_map is not None else (orientation if n_ch == 4 else PARAM_BY_KEY["dh_column_map"].default if n_ch == 6 else sig.speaker_set.identity_map)
    n = int(seconds * sig.sr) // block
    peak = np.zeros(channels)
    for _ in range(n):
        out = np.zeros((block, channels), dtype=np.float32)
        sig.process(out, block)
        router.route(out, block, mapping, n_channels=n_ch)
        peak = np.maximum(peak, np.abs(out).max(axis=0))
    return peak


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list-devices", action="store_true", help="list output devices and exit")
    ap.add_argument("--device", help="output device index or part of its name")
    ap.add_argument("--test", default="T1", help="T1 .. T10 (default T1)")
    ap.add_argument("--targets", help="speakers, e.g. RL or FL+RR or SL+SR")
    ap.add_argument("--orientation", default=ORIENT_BACK, choices=CASIO_ORIENTATIONS)
    ap.add_argument("--column-map", default=None, help="explicit output column map, e.g. 0,1,2,3,4,5")
    ap.add_argument("--hex", action="store_true", help="shortcut for --channels 6 (Desk Hex)")
    ap.add_argument("--level", type=float, default=None, help="RMS level in dBFS (-60 .. -6, default -20)")
    ap.add_argument("--hold", type=float, default=None, help="seconds per speaker in cycling tests")
    ap.add_argument("--seconds", type=float, default=30.0, help="how long to play (default 30)")
    ap.add_argument("--rate", type=int, default=48000)
    ap.add_argument("--block", type=int, default=512)
    ap.add_argument("--channels", type=int, default=4)
    ap.add_argument("--offline", action="store_true", help="no sound card; report the peak per column")
    args = ap.parse_args(argv)

    if args.hex and args.channels < 6:
        args.channels = 6

    if args.list_devices:
        import sounddevice as sd
        apis = sd.query_hostapis()
        for i, d in enumerate(sd.query_devices()):
            if d["max_output_channels"] > 0:
                print(f"{i:3d}  {d['max_output_channels']} ch  {apis[d['hostapi']]['name']:<18} {d['name']}")
        return 0

    sset = _speaker_set_for_args(args)
    mapping = _mapping_for_args(args, sset)
    try:
        sig = build_signal(args)
    except ValueError as e:
        print(f"error: {e}")
        return 2
    cmap = OutputRouter.column_map(mapping, n_channels=sset.n_channels)
    print(f"{sig.test_id} {sig.title}: {sig.hint}")
    print(f"set {sset.name} ({sset.n_channels}ch); speakers {', '.join(sig.active_speakers)}; "
          f"level {sig.effective_level_dbfs:.1f} dBFS RMS; output columns {cmap}")

    if args.offline:
        peak = run_offline(sig, min(args.seconds, 30.0), args.channels, args.block,
                           orientation=args.orientation, column_map=args.column_map)
        for c, p in enumerate(peak):
            lbl = sset.speaker_ids[c] if c < len(sset.speaker_ids) else "-"
            print(f"  column {c} ({lbl}): peak {p:.4f}")
        return 0

    import sounddevice as sd
    device = args.device
    if device is not None and device.isdigit():
        device = int(device)

    router = OutputRouter(args.block, max_channels=max(8, args.channels))

    def callback(outdata, frames, time_info, status):
        if status:
            print(f"  [{status}]")
        sig.process(outdata, frames)
        router.route(outdata, frames, mapping, n_channels=sset.n_channels)

    try:
        with sd.OutputStream(samplerate=args.rate, blocksize=args.block, device=device,
                             channels=args.channels, dtype="float32", callback=callback):
            end = time.time() + args.seconds
            try:
                while time.time() < end:
                    time.sleep(0.1)
            except KeyboardInterrupt:
                pass
            sig.stop()
            time.sleep(0.1)
    except Exception as e:
        print(f"Could not open {args.channels} output channels: {e}")
        if args.channels >= 6:
            print("Check Windows: Speakers > Configure > 5.1 Surround, and try --device from --list-devices.")
        else:
            print("Check Windows: blue jack = Rear speakers, setup = Quadraphonic, "
                  "and try --device with a WASAPI shared device from --list-devices.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
