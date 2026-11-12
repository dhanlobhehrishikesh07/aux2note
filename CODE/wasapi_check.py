"""wasapi_check.py - tests WASAPI exclusive mode latency (standalone, changes nothing)

Run on the Windows PC:   python wasapi_check.py
Before you run it: close the looper app and any other audio program.
Send me the whole text it prints.
"""
import time
import sys

try:
    import sounddevice as sd
except Exception as e:  # noqa: BLE001
    print("FAIL: cannot import sounddevice:", e)
    sys.exit(1)

print("sounddevice", sd.__version__)

apis = sd.query_hostapis()
idx = [i for i, a in enumerate(apis) if a["name"] == "Windows WASAPI"]
if not idx:
    print("RESULT: no WASAPI host API found.")
    sys.exit(2)

h = apis[idx[0]]
din, dout = h["default_input_device"], h["default_output_device"]
if din < 0 or dout < 0:
    print("RESULT: WASAPI has no default input or output device.")
    sys.exit(3)

di, do = sd.query_devices(din), sd.query_devices(dout)
print("Input :", di["name"], "| max in ch", di["max_input_channels"])
print("Output:", do["name"], "| max out ch", do["max_output_channels"])
print()

n_in = max(1, min(2, di["max_input_channels"]))
n_out = max(1, min(2, do["max_output_channels"]))
ex = sd.WasapiSettings(exclusive=True)

ok_any = False
for rate in (48000, 44100):
    for block in (64, 128, 256):
        label = "%d Hz / block %d" % (rate, block)
        flags = [0]

        def cb(indata, outdata, frames, t, status):
            outdata.fill(0)
            if status:
                flags[0] += 1

        try:
            s = sd.Stream(device=(din, dout), samplerate=rate, blocksize=block,
                          channels=(n_in, n_out), dtype="float32",
                          extra_settings=(ex, ex), callback=cb)
            s.start()
            time.sleep(2.0)
            lat = s.latency
            s.stop()
            s.close()
            ok_any = True
            print("  OK    %-20s latency in/out %.1f / %.1f ms, status flags %d" % (
                label, lat[0] * 1000, lat[1] * 1000, flags[0]))
        except Exception as e:  # noqa: BLE001
            print("  FAIL  %-20s %s" % (label, str(e).replace("\n", " ")[:160]))

print()
print("RESULT:", "WASAPI exclusive opens (see OK lines above)." if ok_any else
      "WASAPI exclusive did NOT open at any setting.")
