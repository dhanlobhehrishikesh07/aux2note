"""Split test. Cable: green (Speakers) -> blue (Line In). Windows volume LOW.

Plays a 1 kHz tone on one stream and records on a SEPARATE stream.
Tries 4 combinations of shared / exclusive and counts clicks (rough number,
only good for comparing the 4 rows with each other).

Usage: python tools\\split_test.py [rate] [block] [out_dev] [in_dev] [dtype]
Default: 48000 256 8 9 int16   (WASAPI Speakers = 8, WASAPI Line In = 9)
dtype can be int16, int32 or float32.
"""
import sys
import time
import numpy as np
import sounddevice as sd

rate = int(sys.argv[1]) if len(sys.argv) > 1 else 48000
block = int(sys.argv[2]) if len(sys.argv) > 2 else 256
out_dev = int(sys.argv[3]) if len(sys.argv) > 3 else 8
in_dev = int(sys.argv[4]) if len(sys.argv) > 4 else 9
dtype = sys.argv[5] if len(sys.argv) > 5 else 'int16'
SECONDS = 120


def to_float(a):
    a = a[:, 0].astype(np.float64)
    if dtype == 'int16':
        return a / 32768.0
    if dtype == 'int32':
        return a / 2147483648.0
    return a


def make_out(frames, ph0):
    inc = 2 * np.pi * 1000.0 / rate
    x = 0.3 * np.sin(ph0 + inc * np.arange(frames))
    if dtype == 'int16':
        y = (x * 32767).astype(np.int16)
    elif dtype == 'int32':
        y = (x * 2147483647).astype(np.int32)
    else:
        y = x.astype(np.float32)
    return y, (ph0 + inc * frames) % (2 * np.pi)


def count_clicks(x):
    x = x[rate:]  # drop first second
    if len(x) < rate:
        return None, 0.0
    level = float(np.max(np.abs(x)))
    d2 = np.abs(np.diff(x, 2))
    thr = 6.0 * float(np.median(d2))
    idx = np.where(d2 > thr)[0]
    events = 0
    last = -10 ** 9
    gap = int(0.005 * rate)
    for i in idx:
        if i - last > gap:
            events += 1
        last = i
    minutes = len(x) / rate / 60.0
    return events / minutes, level


def run(out_excl, in_excl):
    chunks = []
    state = {'ph': 0.0, 'flags': 0}

    def out_cb(outdata, frames, t, status):
        if status:
            state['flags'] += 1
        y, state['ph'] = make_out(frames, state['ph'])
        outdata[:] = y[:, None]

    def in_cb(indata, frames, t, status):
        if status:
            state['flags'] += 1
        chunks.append(to_float(indata).copy())

    s_in = sd.InputStream(samplerate=rate, blocksize=block, device=in_dev,
                          channels=2, dtype=dtype, latency='low',
                          extra_settings=sd.WasapiSettings(exclusive=in_excl),
                          callback=in_cb)
    s_out = sd.OutputStream(samplerate=rate, blocksize=block, device=out_dev,
                            channels=2, dtype=dtype, latency='low',
                            extra_settings=sd.WasapiSettings(exclusive=out_excl),
                            callback=out_cb)
    s_in.start()
    s_out.start()
    time.sleep(SECONDS)
    s_out.stop()
    s_in.stop()
    s_out.close()
    s_in.close()
    x = np.concatenate(chunks)
    cpm, level = count_clicks(x)
    return cpm, level, state['flags']


def run_duplex(excl):
    chunks = []
    state = {'ph': 0.0, 'flags': 0}

    def cb(indata, outdata, frames, t, status):
        if status:
            state['flags'] += 1
        y, state['ph'] = make_out(frames, state['ph'])
        outdata[:] = y[:, None]
        chunks.append(to_float(indata).copy())

    ws = sd.WasapiSettings(exclusive=excl)
    s = sd.Stream(samplerate=rate, blocksize=block, device=(in_dev, out_dev),
                  channels=2, dtype=dtype, latency='low',
                  extra_settings=(ws, ws), callback=cb)
    s.start()
    time.sleep(SECONDS)
    s.stop()
    s.close()
    x = np.concatenate(chunks)
    cpm, level = count_clicks(x)
    return cpm, level, state['flags']


print("rate %d, block %d, out dev %d, in dev %d, dtype %s"
      % (rate, block, out_dev, in_dev, dtype))
for excl in (False, True):
    name = "ONE duplex stream %-9s            " % (
        "EXCLUSIVE" if excl else "shared")
    try:
        cpm, level, flags = run_duplex(excl)
        print("%s -> clicks/min %.0f, level %.3f, status flags %d"
              % (name, cpm, level, flags))
    except Exception as e:
        print("%s -> FAILED: %s" % (name, e))
    time.sleep(1.0)
for out_excl, in_excl in ((False, False), (True, False),
                          (False, True), (True, True)):
    name = "output %-9s input %-9s" % (
        "EXCLUSIVE" if out_excl else "shared",
        "EXCLUSIVE" if in_excl else "shared")
    try:
        cpm, level, flags = run(out_excl, in_excl)
        warn = "  (signal very low!)" if level < 0.01 else ""
        print("%s -> clicks/min %.0f, level %.3f, status flags %d%s"
              % (name, cpm, level, flags, warn))
    except Exception as e:
        print("%s -> FAILED: %s" % (name, e))
    time.sleep(1.0)
