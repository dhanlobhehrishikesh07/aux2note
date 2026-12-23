"""
Makes the project importable on machines with no sound card library
(CI, sandboxes). If the real `sounddevice` / `soundfile` imports fine it is left alone.
Import this module BEFORE importing audio_engine or project_io.
"""
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    import sounddevice  # noqa: F401
except Exception:
    sd = types.ModuleType("sounddevice")

    class PortAudioError(Exception):
        pass

    class Stream:
        def __init__(self, *a, **k):
            raise PortAudioError("sounddevice stub: no audio hardware in tests")

    sd.Stream = Stream
    sd.OutputStream = Stream
    sd.InputStream = Stream
    sd.PortAudioError = PortAudioError
    sd.query_devices = lambda *a, **k: []
    sd.query_hostapis = lambda *a, **k: []
    sd.default = types.SimpleNamespace(device=(None, None))
    sys.modules["sounddevice"] = sd

try:
    import soundfile  # noqa: F401
except Exception:
    import numpy as _np
    from scipy.io import wavfile as _wavfile

    sf = types.ModuleType("soundfile")

    def _sf_write(file, data, samplerate, subtype=None, format=None, **kw):
        arr = _np.asarray(data, dtype=_np.float32)
        if hasattr(file, "write"):
            _wavfile.write(file, int(round(float(samplerate))), arr)
        else:
            _wavfile.write(str(file), int(round(float(samplerate))), arr)

    def _sf_read(file, dtype="float64", always_2d=False, **kw):
        if hasattr(file, "read"):
            sr, arr = _wavfile.read(file)
        else:
            sr, arr = _wavfile.read(str(file))
        if _np.issubdtype(arr.dtype, _np.integer):
            info = _np.iinfo(arr.dtype)
            arr = arr.astype(_np.float64) / float(max(abs(info.min), abs(info.max)))
        arr = arr.astype(dtype, copy=False)
        if always_2d and arr.ndim == 1:
            arr = arr[:, None]
        return arr, int(sr)

    def _sf_info(file, **kw):
        arr, sr = _sf_read(file, dtype="float32", always_2d=False)
        frames = int(arr.shape[0])
        ch = int(arr.shape[1]) if arr.ndim > 1 else 1
        return types.SimpleNamespace(
            samplerate=sr, channels=ch, frames=frames,
            duration=frames / float(sr) if sr > 0 else 0.0,
        )

    sf.write = _sf_write
    sf.read = _sf_read
    sf.info = _sf_info
    sys.modules["soundfile"] = sf
