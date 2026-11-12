"""Round trip latency test. Cable: green (Speakers) -> blue (Line In). Volume LOW.

Plays a short chirp, records it back, finds the delay with cross-correlation.
Usage: python tools\\latency_loop.py [rate] [block] [out_dev] [in_dev]
Default: 48000 256 8 9  (WASAPI Speakers = 8, WASAPI Line In = 9)
"""
import sys
import numpy as np
import sounddevice as sd

rate = int(sys.argv[1]) if len(sys.argv) > 1 else 48000
block = int(sys.argv[2]) if len(sys.argv) > 2 else 256
out_dev = int(sys.argv[3]) if len(sys.argv) > 3 else 8
in_dev = int(sys.argv[4]) if len(sys.argv) > 4 else 9

# chirp 2 kHz -> 8 kHz, 20 ms, with fade
n = int(0.02 * rate)
t = np.arange(n) / rate
chirp = np.sin(2 * np.pi * (2000 * t + (6000 / (2 * 0.02)) * t ** 2))
chirp *= np.hanning(n)
chirp = (0.5 * chirp).astype(np.float32)

total = int(1.5 * rate)
play = np.zeros((total, 2), dtype=np.float32)
start = int(0.5 * rate)
play[start:start + n, 0] = chirp
play[start:start + n, 1] = chirp

results = []
for trial in range(5):
    try:
        rec = sd.playrec(play, samplerate=rate, channels=2,
                         device=(in_dev, out_dev), blocksize=block,
                         dtype='float32', latency='low')
        sd.wait()
    except Exception as e:
        print("OPEN FAILED:", e)
        sys.exit(1)
    best = None
    for ch in (0, 1):
        x = rec[:, ch]
        c = np.correlate(x, chirp, mode='valid')
        i = int(np.argmax(np.abs(c)))
        peak = float(np.abs(c[i]))
        if best is None or peak > best[1]:
            best = (i, peak)
    delay = (best[0] - start) / rate * 1000.0
    results.append(delay)
    print("trial %d: round trip = %.1f ms (signal strength %.2f)"
          % (trial + 1, delay, best[1]))

print("MEDIAN round trip: %.1f ms  (rate %d, block %d)"
      % (float(np.median(results)), rate, block))
