"""
stream_config.py  (Live Looper Pro v2.0, Phase 1)

Pure-Python description of "how to open the audio stream" plus the fallback
ladder. It does NOT import sounddevice, so it is trivially testable.

The ladder (each step is tried in order until one opens):
    1. WASAPI exclusive at the chosen rate
    2. WASAPI exclusive at the other rate (44100 <-> 48000)
    3. Shared mode at 48000 Hz (or at the engine's current rate if tracks
       already exist, because tracks cache the sample rate)
    4. Fail with a clear message

Desk Quad (Phase C): when more than 2 output channels are asked for (4 = FL FR RL RR),
steps 1 - 3 are tried with all channels first and then the same steps again with 2 channels
(stereo, the rear speakers stay silent). Losing the rear pair is worse than a little latency,
so a 4-channel shared stream is preferred over a 2-channel exclusive one. The engine logs
the step-down. With 2 channels the ladder is exactly the old one.

Rate-change rule: the engine rate may only change while NO tracks exist.
"""

from dataclasses import dataclass, replace
from typing import List, Optional

DEFAULT_RATE = 48000
DEFAULT_BLOCK = 64
SUPPORTED_RATES = (44100, 48000)
SUPPORTED_OUT_CHANNELS = (2, 4, 6)       # 2 = stereo, 4 = quad, 6 = hex (5.1)
DEFAULT_OUT_CHANNELS = 2
WASAPI_NAME = "Windows WASAPI"


@dataclass(frozen=True)
class StreamConfig:
    api: str = WASAPI_NAME          # host API name the devices must belong to
    exclusive: bool = True          # WASAPI exclusive mode
    sample_rate: int = DEFAULT_RATE
    block_size: int = DEFAULT_BLOCK
    latency: str = "low"            # passed to sounddevice ("low" or seconds)
    in_device: Optional[int] = None
    out_device: Optional[int] = None
    channels_in: int = 1
    channels_out: int = 2
    split: bool = False             # exclusive: separate input + output streams (see split_stream.py)

    @property
    def output_only(self) -> bool:
        """True when the stream has no input channel (`channels_in == 0`)."""
        return int(self.channels_in) <= 0

    def _channels_suffix(self) -> str:
        """Empty for stereo duplex so every old label and log line stays exactly as it was."""
        parts = []
        if self.channels_out != DEFAULT_OUT_CHANNELS:
            parts.append(f"{self.channels_out}ch")
        if self.output_only:
            parts.append("out-only")
        return (" " + " ".join(parts)) if parts else ""

    def mode_label(self) -> str:
        mode = "WASAPI EXCLUSIVE" if self.exclusive else "SHARED"
        if self.exclusive and self.split:
            mode += " SPLIT"
        return f"{mode} {self.sample_rate} Hz / {self.block_size}{self._channels_suffix()}"

    def short_label(self) -> str:
        """Used in the 'Trying ...' log line, e.g. 'exclusive 48000/64'."""
        mode = "exclusive" if self.exclusive else "shared"
        if self.exclusive and self.split:
            mode += "-split"
        return f"{mode} {self.sample_rate}/{self.block_size}{self._channels_suffix()}"


def other_rate(rate: int) -> int:
    return 44100 if rate == 48000 else 48000


def build_ladder(cfg: StreamConfig, tracks_exist: bool,
                 current_rate: int) -> List[StreamConfig]:
    """Return the ordered, de-duplicated list of configs to try."""
    steps: List[StreamConfig] = []

    if cfg.output_only and cfg.split:
        cfg = replace(cfg, split=False)

    if cfg.exclusive:
        steps.append(cfg)
        if not tracks_exist:
            steps.append(replace(cfg, sample_rate=other_rate(cfg.sample_rate)))
        shared_rate = current_rate if tracks_exist else DEFAULT_RATE
        steps.append(replace(cfg, exclusive=False, split=False, sample_rate=shared_rate))
    else:
        steps.append(cfg)

    # Desk Quad: after every multi-channel step, the same steps with 2 channels.
    if cfg.channels_out > DEFAULT_OUT_CHANNELS:
        steps = steps + [replace(s, channels_out=DEFAULT_OUT_CHANNELS) for s in steps]

    unique: List[StreamConfig] = []
    for s in steps:
        if s not in unique:
            unique.append(s)
    return unique


def check_out_channels(cfg: StreamConfig, devices) -> Optional[str]:
    """None if the output device can open `cfg.channels_out` channels (or if we cannot tell,
    in which case PortAudio decides), otherwise a human-readable reason.
    `devices` is the list from sd.query_devices()."""
    try:
        have = int(devices[cfg.out_device]["max_output_channels"])
    except Exception:
        return None
    if cfg.channels_out > have:
        if cfg.channels_out >= 6:
            hint = "(Windows: Sound > Speakers > Configure > 5.1 Surround on the 3 analog jacks)"
        else:
            hint = "(Windows: Sound > Speakers > Configure > Quadraphonic, and the blue jack as Rear speakers)"
        return f"the output device offers {have} channel(s), but {cfg.channels_out} were asked for {hint}"
    return None


def check_same_hostapi(cfg: StreamConfig, devices, hostapis) -> Optional[str]:
    """Exclusive mode needs input AND output on the WASAPI host API.
    Returns None if fine, otherwise a human-readable reason.
    `devices` / `hostapis` are the lists from sd.query_devices()/query_hostapis().
    """
    def api_of(idx):
        dev = devices[idx]
        return hostapis[dev["hostapi"]]["name"]

    try:
        out_api = api_of(cfg.out_device)
        in_api = None if cfg.output_only else api_of(cfg.in_device)
    except Exception as e:  # unknown device index etc.
        return f"could not look up device host API ({e})"

    if cfg.output_only:
        if out_api != cfg.api:
            return (f"exclusive mode needs the output device on '{cfg.api}', "
                    f"but output is on '{out_api}'")
    elif in_api != cfg.api or out_api != cfg.api:
        return (f"exclusive mode needs both devices on '{cfg.api}', but input is on "
                f"'{in_api}' and output is on '{out_api}'")
    return None
