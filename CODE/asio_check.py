"""asio_check.py - is ASIO4ALL installed and can it be opened?  (standalone, changes nothing)

Run on the Windows PC:   python asio_check.py
Before you run it: close the looper app (UNMOUNT first) and any other audio program.
Send me the whole text it prints.
"""
import os
import sys
import time

os.environ["SD_ENABLE_ASIO"] = "1"   # same switch the app uses (main.py)

try:
    import sounddevice as sd
except Exception as e:  # noqa: BLE001
    print("FAIL: cannot import sounddevice:", e)
    sys.exit(1)

print("sounddevice", sd.__version__)
apis = sd.query_hostapis()
print("Host APIs:", [a["name"] for a in apis])
asio_idx = [i for i, a in enumerate(apis) if "ASIO" in a["name"].upper()]
if not asio_idx:
    print("RESULT: no ASIO host API in this PortAudio build -> ASIO cannot be used from here.")
    sys.exit(2)

devs = [(i, d) for i, d in enumerate(sd.query_devices()) if d["hostapi"] in asio_idx]
if not devs:
    print("RESULT: ASIO host API exists but no ASIO driver is installed/registered.")
    sys.exit(3)

for i, d in devs:
    print("ASIO device ID %d: %s | in %d out %d | default rate %.0f | "
          "low latency in/out %.1f / %.1f ms" % (
              i, d["name"], d["max_input_channels"], d["max_output_channels"],
              d["default_samplerate"], d["default_low_input_latency"] * 1000,
              d["default_low_output_latency"] * 1000))

dev_id, dev = devs[0]
n_in = max(1, min(2, dev["max_input_channels"]))
n_out = max(1, min(2, dev["max_output_channels"]))
print()
print("Trying to open device %d (%s) for 2 s each. Enable Line In + Speakers in the "
      "ASIO4ALL panel first, otherwise opening can fail." % (dev_id, dev["name"]))

ok_any = False
for rate in (48000, 44100):
    for block in (128, 160, 256, 512):
        label = "%d Hz / block %d" % (rate, block)
        try:
            def cb(indata, outdata, frames, t, status):
                outdata.fill(0)
                if status:
                    cb.flags += 1
            cb.flags = 0
            s = sd.Stream(device=(dev_id, dev_id), samplerate=rate, blocksize=block,
                          channels=(n_in, n_out), dtype="float32", callback=cb)
            s.start()
            time.sleep(2.0)
            lat = s.latency
            s.stop()
            s.close()
            ok_any = True
            print("  OK    %-22s latency in/out %.1f / %.1f ms, status flags %d" % (
                label, lat[0] * 1000, lat[1] * 1000, cb.flags))
        except Exception as e:  # noqa: BLE001
            print("  FAIL  %-22s %s" % (label, str(e).replace("\n", " ")[:160]))

print()
print("RESULT:", "ASIO4ALL opens (see OK lines above)." if ok_any else
      "ASIO4ALL is listed but did NOT open at any setting.")
