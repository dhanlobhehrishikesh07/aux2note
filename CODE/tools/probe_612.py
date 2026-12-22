"""
tools/probe_612.py  (PLAN_612 Phase P00a)

Measures primary 6-channel Realtek output and secondary 2-channel USB dongle
output together at 48000 Hz so 6.1.2 calibration uses real hardware numbers.

Subcommands:
    python tools/probe_612.py list-devices
    python tools/probe_612.py run [--realtek ID] [--usb ID] [--duration 1800]
    python tools/probe_612.py analyze logs/probe_612_YYYYMMDD_HHMMSS.csv

Audio-thread safety: preallocated NumPy trace arrays, zero allocation/locks/IO
inside callbacks; CSV and JSON metadata are written only after both streams stop.
"""

import argparse
import csv
import datetime
import json
import math
import os
import sys
import time
from dataclasses import asdict, dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

from output_router import OutputRouter  # noqa: E402
from stream_config import DEFAULT_RATE, WASAPI_NAME  # noqa: E402

try:
    import spatial_params as _sp
    DEFAULT_COLUMN_MAP = str(_sp.PARAM_BY_KEY["dh_column_map"].default)
except Exception:
    DEFAULT_COLUMN_MAP = "2,3,0,1,5,4"

DEFAULT_BLOCK_SIZE = 256
DEFAULT_DURATION_S = 1800.0
DEFAULT_CLICK_PERIOD_S = 2.0
DEFAULT_TL_OFFSET_MS = 250.0
DEFAULT_LEAD_S = 1.0
DEFAULT_CLICK_MS = 3.0
DEFAULT_CLICK_PEAK = 0.5
FL_CLICK_HZ = 2000.0
TL_CLICK_HZ = 4000.0

STATUS_INPUT_UNDERFLOW = 1 << 0
STATUS_INPUT_OVERFLOW = 1 << 1
STATUS_OUTPUT_UNDERFLOW = 1 << 2
STATUS_OUTPUT_OVERFLOW = 1 << 3
STATUS_PRIMING_OUTPUT = 1 << 4
STATUS_OTHER = 1 << 5

_STATUS_NAMES = (
    (STATUS_INPUT_UNDERFLOW, "input_underflow"),
    (STATUS_INPUT_OVERFLOW, "input_overflow"),
    (STATUS_OUTPUT_UNDERFLOW, "output_underflow"),
    (STATUS_OUTPUT_OVERFLOW, "output_overflow"),
    (STATUS_PRIMING_OUTPUT, "priming_output"),
    (STATUS_OTHER, "other_status"),
)

CSV_COLUMNS = (
    "device", "frames", "outputBufferDacTime", "currentTime", "perf_counter", "status", "click_id",
)


def encode_status(status: Any) -> int:
    if not status:
        return 0
    bits = 0
    if getattr(status, "input_underflow", False): bits |= STATUS_INPUT_UNDERFLOW
    if getattr(status, "input_overflow", False): bits |= STATUS_INPUT_OVERFLOW
    if getattr(status, "output_underflow", False): bits |= STATUS_OUTPUT_UNDERFLOW
    if getattr(status, "output_overflow", False): bits |= STATUS_OUTPUT_OVERFLOW
    if getattr(status, "priming_output", False): bits |= STATUS_PRIMING_OUTPUT
    return bits if bits else STATUS_OTHER


def decode_status(bits: int) -> str:
    b = int(bits)
    if b == 0:
        return ""
    parts = [name for mask, name in _STATUS_NAMES if b & mask]
    return "|".join(parts) if parts else "other_status"


def make_click_waveform(sample_rate: int, freq_hz: float, duration_ms: float = DEFAULT_CLICK_MS, peak: float = DEFAULT_CLICK_PEAK) -> np.ndarray:
    n = max(8, int(round(float(duration_ms) * 1e-3 * int(sample_rate))))
    t = np.arange(n, dtype=np.float64) / float(sample_rate)
    sig = np.sin(2.0 * math.pi * float(freq_hz) * t) * np.hanning(n)
    mx = float(np.max(np.abs(sig)))
    if mx > 0.0:
        sig = sig * (float(peak) / mx)
    return sig.astype(np.float32)


def get_devices_table(sd_module: Any) -> List[Dict[str, Any]]:
    devices = list(sd_module.query_devices())
    hostapis = list(sd_module.query_hostapis())
    rows: List[Dict[str, Any]] = []
    for idx, dev in enumerate(devices):
        ha_idx = int(dev.get("hostapi", -1))
        ha_name = str(hostapis[ha_idx].get("name", f"api_{ha_idx}")) if 0 <= ha_idx < len(hostapis) else "unknown"
        rows.append({
            "id": idx, "name": str(dev.get("name", "")), "hostapi": ha_name, "hostapi_index": ha_idx,
            "max_input_channels": int(dev.get("max_input_channels", 0)),
            "max_output_channels": int(dev.get("max_output_channels", 0)),
            "default_samplerate": float(dev.get("default_samplerate", 0.0)),
            "default_low_input_latency_ms": float(dev.get("default_low_input_latency", 0.0)) * 1000.0,
            "default_high_input_latency_ms": float(dev.get("default_high_input_latency", 0.0)) * 1000.0,
            "default_low_output_latency_ms": float(dev.get("default_low_output_latency", 0.0)) * 1000.0,
            "default_high_output_latency_ms": float(dev.get("default_high_output_latency", 0.0)) * 1000.0,
        })
    return rows


def format_device_table(rows: Sequence[Dict[str, Any]], hostapi_filter: Optional[str] = None) -> str:
    filtered = [r for r in rows if not hostapi_filter or hostapi_filter.lower() in r["hostapi"].lower()]
    lines = [
        f"{'ID':>3}  {'Host API':<18}  {'In':>2} {'Out':>3}  {'SR':>6}  {'OutLow':>7} {'OutHi':>7}  {'InLow':>7}  Name",
        "-" * 96,
    ]
    for r in filtered:
        lines.append(
            f"{r['id']:>3}  {r['hostapi'][:18]:<18}  {r['max_input_channels']:>2} {r['max_output_channels']:>3}  "
            f"{int(round(r['default_samplerate'])):>6}  {r['default_low_output_latency_ms']:>6.1f}m "
            f"{r['default_high_output_latency_ms']:>6.1f}m  {r['default_low_input_latency_ms']:>6.1f}m  {r['name']}"
        )
    return "\n".join(lines)


def _match_device(rows, spec, min_out_channels, preferred_hostapi, name_hints, exclude_ids=()):
    excl = set(exclude_ids)
    if spec is not None and str(spec).strip() != "":
        s = str(spec).strip()
        if s.isdigit():
            tid = int(s)
            for r in rows:
                if r["id"] == tid:
                    if r["max_output_channels"] < min_out_channels:
                        raise ValueError(f"Device {tid} ({r['name']}) only has {r['max_output_channels']} output channels; need >= {min_out_channels}.")
                    return r
            raise ValueError(f"Device ID {tid} not found.")
        low = s.lower()
        matches = [r for r in rows if low in r["name"].lower() and r["max_output_channels"] >= min_out_channels and r["id"] not in excl]
        if preferred_hostapi:
            ha_m = [r for r in matches if preferred_hostapi.lower() in r["hostapi"].lower()]
            if ha_m: return ha_m[0]
        if matches: return matches[0]
        raise ValueError(f"No output device matching {spec!r} with >= {min_out_channels} channels.")

    cand = [r for r in rows if r["max_output_channels"] >= min_out_channels and r["id"] not in excl]
    if preferred_hostapi:
        ha_c = [r for r in cand if preferred_hostapi.lower() in r["hostapi"].lower()]
        if ha_c: cand = ha_c
    for hint in name_hints:
        h = hint.lower()
        hm = [r for r in cand if h in r["name"].lower()]
        if hm: return hm[0]
    return cand[0] if cand else None


def resolve_devices(rows, realtek_spec=None, usb_spec=None, hostapi=WASAPI_NAME):
    realtek = _match_device(rows, realtek_spec, 6, hostapi, ("realtek", "speakers"))
    if realtek is None:
        raise ValueError("Could not find a 6-channel Realtek output device. Pass --realtek <id>.")
    usb = _match_device(rows, usb_spec, 2, hostapi, ("ab17x", "usb", "headphones"), exclude_ids=(realtek["id"],))
    if usb is None:
        raise ValueError("Could not find a 2-channel USB output device. Pass --usb <id>.")
    return realtek, usb


class StreamProbeChannel:
    def __init__(self, label, channels, click_col, click_waveform, capacity, click_period_s, first_click_perf, clock=time.perf_counter):
        self.label = str(label); self.channels = int(channels); self.click_col = int(click_col)
        self._click_buf = np.ascontiguousarray(click_waveform, dtype=np.float32)
        self._click_len = int(len(self._click_buf))
        self.capacity = max(16, int(capacity))
        self.click_period_s = float(click_period_s)
        self._next_click_perf = float(first_click_perf)
        self._clock = clock
        self._frames = np.zeros(self.capacity, dtype=np.int32)
        self._dac = np.full(self.capacity, np.nan, dtype=np.float64)
        self._cur = np.full(self.capacity, np.nan, dtype=np.float64)
        self._perf = np.zeros(self.capacity, dtype=np.float64)
        self._status = np.zeros(self.capacity, dtype=np.int32)
        self._click_id = np.full(self.capacity, -1, dtype=np.int32)
        self.count = self.dropped = self.total_frames = self.clicks_played = self._next_click_id = 0
        self._click_pos = -1

    def callback(self, outdata, frames, time_info, status):
        perf_t = self._clock()
        if time_info is not None:
            try: dac_t = float(time_info.outputBufferDacTime)
            except Exception: dac_t = float("nan")
            try: cur_t = float(time_info.currentTime)
            except Exception: cur_t = float("nan")
        else:
            dac_t = cur_t = float("nan")
        st_bits = encode_status(status)
        outdata.fill(0.0)
        cid = -1
        if self.click_period_s > 0.0 and perf_t >= self._next_click_perf:
            cid = self._next_click_id; self._next_click_id = cid + 1; self.clicks_played += 1; self._click_pos = 0
            self._next_click_perf += self.click_period_s
            while self._next_click_perf <= perf_t:
                self._next_click_perf += self.click_period_s
        pos = self._click_pos
        if pos >= 0:
            rem = self._click_len - pos
            chunk = frames if frames < rem else rem
            if chunk > 0 and 0 <= self.click_col < outdata.shape[1]:
                outdata[:chunk, self.click_col] = self._click_buf[pos:pos + chunk]
            pos += chunk
            self._click_pos = pos if pos < self._click_len else -1
        self.total_frames += int(frames)
        idx = self.count
        if idx < self.capacity:
            self._frames[idx] = int(frames); self._dac[idx] = dac_t; self._cur[idx] = cur_t
            self._perf[idx] = perf_t; self._status[idx] = st_bits; self._click_id[idx] = cid
            self.count = idx + 1
        else:
            self.dropped += 1


@dataclass
class ProbeConfig:
    realtek_id: int
    usb_id: int
    realtek_name: str = ""
    usb_name: str = ""
    realtek_hostapi: str = ""
    usb_hostapi: str = ""
    sample_rate: int = DEFAULT_RATE
    block_size: int = DEFAULT_BLOCK_SIZE
    usb_block_size: Optional[int] = None
    latency: Any = "low"
    exclusive: bool = False
    duration_s: float = DEFAULT_DURATION_S
    click_period_s: float = DEFAULT_CLICK_PERIOD_S
    tl_offset_ms: float = DEFAULT_TL_OFFSET_MS
    lead_s: float = DEFAULT_LEAD_S
    column_map: str = DEFAULT_COLUMN_MAP
    out_csv: Optional[str] = None


def estimate_capacity(duration_s: float, sample_rate: int, block_size: int) -> int:
    blocks = math.ceil(max(1.0, float(duration_s)) * float(sample_rate) / max(1, int(block_size)))
    return max(4096, int(math.ceil(blocks * 1.25)) + 2048)


def _parse_latency(val):
    if isinstance(val, (int, float)): return float(val)
    s = str(val).strip().lower()
    return s if s in ("low", "high") else float(s)


def _build_extra_settings(sd_module, exclusive, hostapi_name):
    if not exclusive or WASAPI_NAME.lower() not in str(hostapi_name).lower(): return None
    ws = getattr(sd_module, "WasapiSettings", None)
    return ws(exclusive=True) if ws is not None else None


def write_probe_csv(csv_path, channels):
    os.makedirs(os.path.dirname(os.path.abspath(csv_path)), exist_ok=True)
    order = [(float(ch._perf[i]), s_idx, i) for s_idx, ch in enumerate(channels) for i in range(ch.count)]
    order.sort(key=lambda item: (item[0], item[1], item[2]))
    with open(csv_path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh); writer.writerow(CSV_COLUMNS)
        for _, s_idx, i in order:
            ch = channels[s_idx]; dac = float(ch._dac[i]); cur = float(ch._cur[i])
            writer.writerow((
                ch.label, int(ch._frames[i]),
                f"{dac:.9f}" if math.isfinite(dac) else "",
                f"{cur:.9f}" if math.isfinite(cur) else "",
                f"{float(ch._perf[i]):.9f}",
                decode_status(int(ch._status[i])),
                int(ch._click_id[i]),
            ))
    return len(order)


def _linear_fit_rate(t_s, cum_frames):
    if len(t_s) < 2: return float("nan"), float("nan")
    dt = t_s - t_s[0]
    if float(dt[-1] - dt[0]) <= 0.0: return float("nan"), float("nan")
    dt_mean = float(np.mean(dt)); f_mean = float(np.mean(cum_frames))
    dx = dt - dt_mean; dy = cum_frames - f_mean; denom = float(np.dot(dx, dx))
    if denom <= 0.0: return float("nan"), float("nan")
    slope = float(np.dot(dx, dy) / denom); intercept = f_mean - slope * dt_mean
    resid_ms = ((cum_frames - (slope * dt + intercept)) / max(1.0, abs(slope))) * 1000.0
    return slope, float(np.std(resid_ms))


def analyze_csv(csv_path, nominal_sr=float(DEFAULT_RATE)):
    per_dev = {}
    with open(csv_path, "r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            d = per_dev.setdefault(row["device"], {"frames": [], "dac": [], "cur": [], "perf": [], "status": [], "click_id": []})
            d["frames"].append(int(row["frames"]))
            d["dac"].append(float(row["outputBufferDacTime"]) if row["outputBufferDacTime"] != "" else float("nan"))
            d["cur"].append(float(row["currentTime"]) if row["currentTime"] != "" else float("nan"))
            d["perf"].append(float(row["perf_counter"]))
            d["status"].append(row["status"])
            d["click_id"].append(int(row["click_id"]) if row.get("click_id", "") != "" else -1)

    summary = {"csv_path": csv_path, "nominal_sr": float(nominal_sr), "devices": {}}
    for dev, d in per_dev.items():
        frames = np.asarray(d["frames"], dtype=np.float64); perf = np.asarray(d["perf"], dtype=np.float64)
        dac = np.asarray(d["dac"], dtype=np.float64); cur = np.asarray(d["cur"], dtype=np.float64)
        click_ids = np.asarray(d["click_id"], dtype=np.int64); n = len(perf)
        cum_frames = np.cumsum(frames) - frames
        duration_s = float(perf[-1] - perf[0]) if n >= 2 else 0.0
        rate_perf_hz, resid_ms = _linear_fit_rate(perf, cum_frames)
        ppm_vs_nom = ((rate_perf_hz - nominal_sr) / nominal_sr * 1e6) if math.isfinite(rate_perf_hz) else float("nan")
        if n >= 2:
            diffs_ms = np.diff(perf) * 1000.0; med_dt = float(np.median(diffs_ms))
            jitter = np.abs(diffs_ms - med_dt)
            p95_jit, p99_jit, max_jit = float(np.percentile(jitter, 95)), float(np.percentile(jitter, 99)), float(np.max(jitter))
        else:
            med_dt = p95_jit = p99_jit = max_jit = float("nan")
        finite_dac = dac[np.isfinite(dac)]
        dac_usable = bool(len(finite_dac) >= 2 and np.any(finite_dac != 0.0) and np.all(np.diff(finite_dac) >= -1e-9))
        dac_rate_hz = _linear_fit_rate(dac, cum_frames)[0] if (dac_usable and len(finite_dac) == len(cum_frames)) else float("nan")
        both_finite = np.isfinite(dac) & np.isfinite(cur)
        dac_minus_cur_ms = float(np.median((dac[both_finite] - cur[both_finite]) * 1000.0)) if np.any(both_finite) else float("nan")
        click_map = {int(c): float(p) for c, p in zip(click_ids, perf) if c >= 0}
        summary["devices"][dev] = {
            "callbacks": n, "total_frames": int(np.sum(frames)) if n else 0, "duration_s": round(duration_s, 4),
            "measured_sr_perf_hz": round(rate_perf_hz, 4) if math.isfinite(rate_perf_hz) else None,
            "ppm_vs_nominal": round(ppm_vs_nom, 3) if math.isfinite(ppm_vs_nom) else None,
            "fit_residual_std_ms": round(resid_ms, 4) if math.isfinite(resid_ms) else None,
            "median_cb_interval_ms": round(med_dt, 4) if math.isfinite(med_dt) else None,
            "jitter_p95_ms": round(p95_jit, 4) if math.isfinite(p95_jit) else None,
            "jitter_p99_ms": round(p99_jit, 4) if math.isfinite(p99_jit) else None,
            "jitter_max_ms": round(max_jit, 4) if math.isfinite(max_jit) else None,
            "dac_time_usable": dac_usable,
            "measured_sr_dac_hz": round(dac_rate_hz, 4) if math.isfinite(dac_rate_hz) else None,
            "median_dac_minus_cur_ms": round(dac_minus_cur_ms, 4) if math.isfinite(dac_minus_cur_ms) else None,
            "status_events": sum(1 for s in d["status"] if s), "clicks": len(click_map),
            "_click_perf": click_map, "_perf": perf, "_dac": dac,
        }

    if "realtek" in summary["devices"] and "usb" in summary["devices"]:
        r = summary["devices"]["realtek"]; u = summary["devices"]["usb"]
        r_sr, u_sr = r["measured_sr_perf_hz"], u["measured_sr_perf_hz"]
        if r_sr and u_sr:
            rel_ppm = (u_sr - r_sr) / r_sr * 1e6
            summary["relative_drift_ppm"] = round(rel_ppm, 3)
            summary["relative_drift_ms_per_min"] = round(rel_ppm * 0.06, 4)
        else:
            summary["relative_drift_ppm"] = summary["relative_drift_ms_per_min"] = None
        r_valid = np.isfinite(r["_dac"]) & (r["_dac"] != 0.0); u_valid = np.isfinite(u["_dac"]) & (u["_dac"] != 0.0)
        if np.any(r_valid) and np.any(u_valid):
            tb_diff_ms = (float(np.median(u["_dac"][u_valid] - u["_perf"][u_valid])) - float(np.median(r["_dac"][r_valid] - r["_perf"][r_valid]))) * 1000.0
            summary["dac_timebase_diff_ms"] = round(tb_diff_ms, 4)
            summary["dac_shared_timebase_likely"] = bool(abs(tb_diff_ms) < 500.0)
        else:
            summary["dac_timebase_diff_ms"] = None; summary["dac_shared_timebase_likely"] = False
        common = sorted(set(r["_click_perf"]).intersection(u["_click_perf"]))
        if common:
            diffs_ms = [(u["_click_perf"][k] - r["_click_perf"][k]) * 1000.0 for k in common]
            summary["matched_clicks"] = len(common)
            summary["click_cb_usb_minus_realtek_ms_median"] = round(float(np.median(diffs_ms)), 4)
            summary["click_cb_usb_minus_realtek_ms_std"] = round(float(np.std(diffs_ms)), 4)
        else:
            summary["matched_clicks"] = 0
            summary["click_cb_usb_minus_realtek_ms_median"] = summary["click_cb_usb_minus_realtek_ms_std"] = None

    for dev in summary["devices"].values():
        dev.pop("_click_perf", None); dev.pop("_perf", None); dev.pop("_dac", None)
    return summary


def run_probe(cfg, sd_module, clock=time.perf_counter, sleep_fn=time.sleep):
    cmap = OutputRouter.column_map(cfg.column_map, n_channels=6)
    fl_col = int(cmap[0]); tl_col = 0; usb_block = int(cfg.usb_block_size or cfg.block_size)
    t_anchor = clock() + max(0.0, float(cfg.lead_s))
    realtek_ch = StreamProbeChannel("realtek", 6, fl_col, make_click_waveform(cfg.sample_rate, FL_CLICK_HZ),
                                    estimate_capacity(cfg.duration_s, cfg.sample_rate, cfg.block_size),
                                    cfg.click_period_s, t_anchor, clock=clock)
    usb_ch = StreamProbeChannel("usb", 2, tl_col, make_click_waveform(cfg.sample_rate, TL_CLICK_HZ),
                                estimate_capacity(cfg.duration_s, cfg.sample_rate, usb_block),
                                cfg.click_period_s, t_anchor + float(cfg.tl_offset_ms) * 1e-3, clock=clock)
    lat = _parse_latency(cfg.latency)
    r_kw = dict(device=cfg.realtek_id, samplerate=int(cfg.sample_rate), blocksize=int(cfg.block_size), channels=6, dtype="float32", latency=lat, callback=realtek_ch.callback)
    u_kw = dict(device=cfg.usb_id, samplerate=int(cfg.sample_rate), blocksize=usb_block, channels=2, dtype="float32", latency=lat, callback=usb_ch.callback)
    r_ex = _build_extra_settings(sd_module, cfg.exclusive, cfg.realtek_hostapi)
    u_ex = _build_extra_settings(sd_module, cfg.exclusive, cfg.usb_hostapi)
    if r_ex is not None: r_kw["extra_settings"] = r_ex
    if u_ex is not None: u_kw["extra_settings"] = u_ex
    r_stream = u_stream = None; interrupted = False; t_run_start = clock()
    try:
        r_stream = sd_module.OutputStream(**r_kw); u_stream = sd_module.OutputStream(**u_kw)
        r_stream.start(); u_stream.start()
        r_sr = float(getattr(r_stream, "samplerate", cfg.sample_rate)); u_sr = float(getattr(u_stream, "samplerate", cfg.sample_rate))
        r_lat = float(getattr(r_stream, "latency", float("nan"))); u_lat = float(getattr(u_stream, "latency", float("nan")))
        deadline = clock() + max(0.0, float(cfg.duration_s))
        try:
            while True:
                rem = deadline - clock()
                if rem <= 0.0: break
                sleep_fn(min(0.25, rem))
        except KeyboardInterrupt:
            interrupted = True
    finally:
        for st in (u_stream, r_stream):
            if st is not None:
                for fn in (st.stop, st.close):
                    try: fn()
                    except Exception: pass
    csv_path = cfg.out_csv or os.path.join(ROOT, "logs", f"probe_612_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
    rows_written = write_probe_csv(csv_path, (realtek_ch, usb_ch))
    analysis = analyze_csv(csv_path, nominal_sr=float(cfg.sample_rate))
    meta = {
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"), "config": asdict(cfg),
        "column_map_resolved": list(cmap), "fl_physical_col": fl_col, "tl_physical_col": tl_col,
        "interrupted": interrupted, "elapsed_s": round(clock() - t_run_start, 4), "rows_written": rows_written,
        "dropped_rows": {"realtek": realtek_ch.dropped, "usb": usb_ch.dropped},
        "actual_stream": {
            "realtek_samplerate": r_sr if r_stream is not None else None,
            "usb_samplerate": u_sr if u_stream is not None else None,
            "realtek_latency_ms": round(r_lat * 1000.0, 3) if (r_stream is not None and math.isfinite(r_lat)) else None,
            "usb_latency_ms": round(u_lat * 1000.0, 3) if (u_stream is not None and math.isfinite(u_lat)) else None,
        },
        "analysis": analysis,
    }
    meta_path = os.path.splitext(csv_path)[0] + "_meta.json"
    with open(meta_path, "w", encoding="utf-8") as fh: json.dump(meta, fh, indent=2)
    meta["csv_path"] = csv_path; meta["meta_path"] = meta_path
    return meta


def build_parser():
    p = argparse.ArgumentParser(prog="probe_612.py", description="P00a two-device timing & click probe.")
    sub = p.add_subparsers(dest="cmd")
    p_l = sub.add_parser("list-devices"); p_l.add_argument("--hostapi", default=None)
    p_r = sub.add_parser("run")
    p_r.add_argument("--realtek", default=None); p_r.add_argument("--usb", default=None)
    p_r.add_argument("--hostapi", default=WASAPI_NAME); p_r.add_argument("--sample-rate", type=int, default=DEFAULT_RATE)
    p_r.add_argument("--block-size", type=int, default=DEFAULT_BLOCK_SIZE); p_r.add_argument("--usb-block-size", type=int, default=None)
    p_r.add_argument("--latency", default="low"); p_r.add_argument("--exclusive", action="store_true")
    p_r.add_argument("--duration", type=float, default=DEFAULT_DURATION_S); p_r.add_argument("--click-period", type=float, default=DEFAULT_CLICK_PERIOD_S)
    p_r.add_argument("--tl-offset-ms", type=float, default=DEFAULT_TL_OFFSET_MS); p_r.add_argument("--lead", type=float, default=DEFAULT_LEAD_S)
    p_r.add_argument("--column-map", default=DEFAULT_COLUMN_MAP); p_r.add_argument("--out", default=None)
    p_a = sub.add_parser("analyze"); p_a.add_argument("csv_path"); p_a.add_argument("--sample-rate", type=float, default=float(DEFAULT_RATE))
    return p


def main(argv=None, sd_module=None):
    parser = build_parser(); args = parser.parse_args(argv)
    if not args.cmd: parser.print_help(); return 0
    if args.cmd == "analyze": print(json.dumps(analyze_csv(args.csv_path, nominal_sr=args.sample_rate), indent=2)); return 0
    if sd_module is None: import sounddevice as sd_module
    rows = get_devices_table(sd_module)
    if args.cmd == "list-devices":
        print(format_device_table(rows, hostapi_filter=args.hostapi))
        try:
            r_dev, u_dev = resolve_devices(rows, hostapi=args.hostapi or WASAPI_NAME)
            print(f"\nAuto-detected Realtek 6ch: [{r_dev['id']}] {r_dev['name']} ({r_dev['hostapi']})")
            print(f"Auto-detected USB 2ch    : [{u_dev['id']}] {u_dev['name']} ({u_dev['hostapi']})")
        except ValueError as e:
            print(f"\nAuto-detect note: {e}")
        return 0
    if args.cmd == "run":
        r_dev, u_dev = resolve_devices(rows, realtek_spec=args.realtek, usb_spec=args.usb, hostapi=args.hostapi)
        cfg = ProbeConfig(
            realtek_id=r_dev["id"], usb_id=u_dev["id"], realtek_name=r_dev["name"], usb_name=u_dev["name"],
            realtek_hostapi=r_dev["hostapi"], usb_hostapi=u_dev["hostapi"], sample_rate=args.sample_rate,
            block_size=args.block_size, usb_block_size=args.usb_block_size, latency=args.latency,
            exclusive=bool(args.exclusive), duration_s=args.duration, click_period_s=args.click_period,
            tl_offset_ms=args.tl_offset_ms, lead_s=args.lead, column_map=args.column_map, out_csv=args.out,
        )
        meta = run_probe(cfg, sd_module)
        print(f"Saved CSV : {meta['csv_path']} ({meta['rows_written']} rows)")
        print(f"Saved meta: {meta['meta_path']}")
        print(json.dumps(meta["analysis"], indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
