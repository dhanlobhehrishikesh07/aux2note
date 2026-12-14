"""One-click: route all Windows audio through widening + XTC to the laptop speakers."""
import ctypes
import os
import time

from live_xtc import BLOCK, SR, Fifo, Processor, design_xtc

# ---- settings ----
SPACING_CM, DISTANCE_CM = 28.0, 50.0
WIDTH = 1.3      # stereo widening, 1.0 = none
SPREAD = 0.25    # all-pass phase-shift widening, 0 = off
GAIN_DB = -4.0

SAVED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "previous_output.txt")


def is_cable(name):
    return "cable" in name.lower()


def pick_speaker(devices, current_id, saved_id):
    """devices: {id: name} of active outputs. Returns the id of the real output."""
    for i in (current_id, saved_id):
        if i in devices and not is_cable(devices[i]):
            return i
    real = [i for i, n in devices.items() if not is_cable(n)]
    real.sort(key=lambda i: "speaker" not in devices[i].lower())
    if not real:
        raise SystemExit("No real speaker found.")
    return real[0]


def find_stream_device(sd, name, key):
    apis = sd.query_hostapis()
    for i, d in enumerate(sd.query_devices()):
        if "WASAPI" in apis[d["hostapi"]]["name"] and d[key] > 0 and d["name"].startswith(name):
            return i
    raise SystemExit(f"Audio device not found: {name}")


def main():
    import comtypes
    import sounddevice as sd
    from pycaw.constants import DEVICE_STATE, EDataFlow, ERole
    from pycaw.utils import AudioUtilities as AU

    active = DEVICE_STATE.ACTIVE.value
    outputs = {d.id: d.FriendlyName for d in AU.GetAllDevices(EDataFlow.eRender.value, active)}
    inputs = [d.FriendlyName for d in AU.GetAllDevices(EDataFlow.eCapture.value, active)]
    cable_in = next((i for i, n in outputs.items() if n.startswith("CABLE Input")), None)
    cable_out = next((n for n in inputs if n.startswith("CABLE Output")), None)
    if not cable_in or not cable_out:
        raise SystemExit("VB-CABLE is missing. Install it from https://vb-audio.com/Cable and restart.")

    current = AU.GetDeviceEnumerator().GetDefaultAudioEndpoint(0, 1).GetId()
    saved = open(SAVED).read().strip() if os.path.exists(SAVED) else None
    speaker = pick_speaker(outputs, current, saved)
    with open(SAVED, "w") as f:
        f.write(speaker)
    if "head" in outputs[speaker].lower():
        print("WARNING: this looks like headphones. XTC is made for speakers.")

    proc = Processor(design_xtc(SPACING_CM, DISTANCE_CM), WIDTH, SPREAD, GAIN_DB)
    fifo = Fifo()

    def capture(indata, frames, t, status):
        fifo.push(indata.astype(float))

    def play(outdata, frames, t, status):
        outdata[:] = proc.process(fifo.pop(frames))

    common = dict(samplerate=SR, blocksize=BLOCK, channels=2, dtype="float32",
                  latency="low", extra_settings=sd.WasapiSettings(auto_convert=True))
    roles = [ERole.eConsole, ERole.eMultimedia, ERole.eCommunications]

    def restore():
        AU.SetDefaultDevice(speaker, roles)

    # also restore when the window is closed with the X button
    def on_close(event):
        comtypes.CoInitialize()
        restore()
        return False

    handler = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)(on_close)
    ctypes.windll.kernel32.SetConsoleCtrlHandler(handler, True)

    with sd.InputStream(device=find_stream_device(sd, cable_out, "max_input_channels"),
                        callback=capture, **common), \
         sd.OutputStream(device=find_stream_device(sd, outputs[speaker], "max_output_channels"),
                         callback=play, **common):
        try:
            AU.SetDefaultDevice(cable_in, roles)
            print(f"XTC is ON -> {outputs[speaker]}\nPress Ctrl+C to stop.")
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            restore()
            print("Windows output restored.")


if __name__ == "__main__":
    main()
