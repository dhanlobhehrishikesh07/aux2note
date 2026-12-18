"""
Desk Quad speaker tests from the command line (Phase B).  No project needed.

  python tools/speaker_test_cli.py --list-devices
  python tools/speaker_test_cli.py --device 5 --test T1
  python tools/speaker_test_cli.py --device 5 --test T1 --orientation keys_to_listener
  python tools/speaker_test_cli.py --device 5 --test T2 --targets RL --level -24
  python tools/speaker_test_cli.py --offline --test T1          (no sound card: checks the signal)

Tests: T1 identify, T2 solo, T3 pairs, T4 level, T5 click, T6 polarity, T7 circle,
T8 bass, T9 clip, T10 all four (docs/DESK_QUAD_PLAN.md section 8).

Needs a 4-channel output: set the blue jack to "Rear speakers" and the speaker setup
to Quadraphonic in Windows first (plan section 5).  Output column order is
0 FL, 1 FR, 2 RL, 3 RR.  `--orientation` swaps the Casio pair (plan section 12).
Start with a low `--level` (default -20 dBFS RMS); the Casio speakers are only 2 W.
Stop with Ctrl+C (the sound fades out first).

This tool opens its own stream (no project needed).  Since Phase C the signal writes
logical columns FL FR RL RR and `output_router.OutputRouter` applies the Casio orientation,
the same code the live engine uses.  It has been tested only with a fake stream, never on
a real sound card.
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
from desk_quad import casio_column_map, CASIO_ORIENTATIONS, ORIENT_BACK  # noqa: E402
from output_router import OutputRouter  # noqa: E402


def parse_targets(text):
    if not text:
        return None
    return tuple(t.strip().upper() for t in text.replace("+", ",").split(",") if t.strip())


def build_signal(args):
    opts = {}
    t = parse_targets(args.targets)
    if t:
        opts["targets"] = t
    if args.hold is not None:
        opts["hold_s"] = args.hold
    # Logical columns (FL FR RL RR = 0..3); the router applies the Casio orientation.
    return st.MultiChannelTestSignal(args.test.upper(), args.rate, level_dbfs=args.level,
                                     column_map=(0, 1, 2, 3), **opts)


def run_offline(sig, seconds, channels, block, orientation=ORIENT_BACK):
    """Feed the signal through the router to a fake stream; returns the peak per column."""
    router = OutputRouter(block)
    n = int(seconds * sig.sr) // block
    peak = np.zeros(channels)
    for _ in range(n):
        out = np.zeros((block, channels), dtype=np.float32)
        sig.process(out, block)
        router.route(out, block, orientation)
        peak = np.maximum(peak, np.abs(out).max(axis=0))
    return peak


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list-devices", action="store_true", help="list output devices and exit")
    ap.add_argument("--device", help="output device index or part of its name")
    ap.add_argument("--test", default="T1", help="T1 .. T10 (default T1)")
    ap.add_argument("--targets", help="speakers, e.g. RL or FL+RR (meaning depends on the test)")
    ap.add_argument("--orientation", default=ORIENT_BACK, choices=CASIO_ORIENTATIONS)
    ap.add_argument("--level", type=float, default=None, help="RMS level in dBFS (-60 .. -6, default -20)")
    ap.add_argument("--hold", type=float, default=None, help="seconds per speaker in cycling tests")
    ap.add_argument("--seconds", type=float, default=30.0, help="how long to play (default 30)")
    ap.add_argument("--rate", type=int, default=48000)
    ap.add_argument("--block", type=int, default=512)
    ap.add_argument("--channels", type=int, default=4)
    ap.add_argument("--offline", action="store_true", help="no sound card; report the peak per column")
    args = ap.parse_args(argv)

    if args.list_devices:
        import sounddevice as sd
        apis = sd.query_hostapis()
        for i, d in enumerate(sd.query_devices()):
            if d["max_output_channels"] > 0:
                print(f"{i:3d}  {d['max_output_channels']} ch  {apis[d['hostapi']]['name']:<18} {d['name']}")
        return 0

    try:
        sig = build_signal(args)
    except ValueError as e:
        print(f"error: {e}")
        return 2
    print(f"{sig.test_id} {sig.title}: {sig.hint}")
    print(f"speakers {', '.join(sig.active_speakers)}; level {sig.effective_level_dbfs:.1f} dBFS RMS; "
          f"Casio {args.orientation}; output columns {casio_column_map(args.orientation)}")

    if args.offline:
        peak = run_offline(sig, min(args.seconds, 30.0), args.channels, args.block, args.orientation)
        for c, p in enumerate(peak):
            print(f"  column {c} ({('FL', 'FR', 'RL', 'RR')[c] if c < 4 else '-'}): peak {p:.4f}")
        return 0

    import sounddevice as sd
    device = args.device
    if device is not None and device.isdigit():
        device = int(device)

    router = OutputRouter(args.block)

    def callback(outdata, frames, time_info, status):
        if status:
            print(f"  [{status}]")
        sig.process(outdata, frames)
        router.route(outdata, frames, args.orientation)

    try:
        with sd.OutputStream(samplerate=args.rate, blocksize=args.block, device=device,
                             channels=args.channels, dtype="float32", callback=callback):
            end = time.time() + args.seconds
            try:
                while time.time() < end:
                    time.sleep(0.1)
            except KeyboardInterrupt:
                pass
            sig.stop()                       # fade out before the stream closes
            time.sleep(0.1)
    except Exception as e:                   # PortAudioError and friends
        print(f"Could not open {args.channels} output channels: {e}")
        print("Check Windows: blue jack = Rear speakers, setup = Quadraphonic, "
              "and try --device with a WASAPI shared device from --list-devices.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
