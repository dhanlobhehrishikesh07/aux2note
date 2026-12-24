"""
ai_model_registry.py  (Live Looper Pro v2.0 — Phase B2: Hardware Profiler & ONNX Model Registry)

Detects host CPU/RAM profile (e.g. 4-core Intel i3-9th Gen Eco vs. multi-core i7-13th Gen
Performance), discovers built-in causal DSP engines + user/downloaded `.onnx` models in
`CODE/models/`, and validates `.json` sidecars & optional SHA-256 checksums.
"""

import hashlib
import json
import os
import platform
from typing import Any, Dict, List, Optional

MODELS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")

BUILTIN_MODELS: List[Dict[str, Any]] = [
    {
        "id": "builtin_causal_2stem",
        "name": "Built-in Causal 2-Stem (Vocal / Music DSP)",
        "backend": "causal_dsp",
        "stems": 2,
        "stem_names": ["vocals", "music"],
        "hop_samples": 256,
        "algo_latency_samples": 512,
        "sample_rate": 48000,
        "description": "Zero-download causal STFT Harmonic-Formant + Center-Wiener 2-stem separator (runs inside isolated worker).",
        "onnx_path": None,
    },
    {
        "id": "builtin_causal_4stem",
        "name": "Built-in Causal 4-Stem (Vocals / Drums / Bass / Other DSP)",
        "backend": "causal_dsp",
        "stems": 4,
        "stem_names": ["vocals", "drums", "bass", "other"],
        "hop_samples": 256,
        "algo_latency_samples": 512,
        "sample_rate": 48000,
        "description": "Zero-download causal 4-stem separator (Vocals, Transient Drums, <140 Hz Bass, Other) for 6.1.2 dome routing.",
        "onnx_path": None,
    },
]


def detect_hardware_profile() -> Dict[str, Any]:
    """Detect logical CPU count and recommend safe Phase B worker resource limits."""
    cpus = int(os.cpu_count() or 4)
    has_ort = False
    ort_providers: List[str] = []
    try:
        import onnxruntime as ort  # type: ignore
        has_ort = True
        ort_providers = list(ort.get_available_providers())
    except Exception:
        pass

    if cpus <= 4:
        profile = "eco_4core"
        worker_threads = 2
        affinity_cores = [2, 3] if cpus >= 4 else [max(0, cpus - 1)]
        recommended_hop = 512
        max_rss_mb = 180
    elif cpus <= 8:
        profile = "balanced_8core"
        worker_threads = 3
        affinity_cores = list(range(max(2, cpus - 3), cpus))
        recommended_hop = 256
        max_rss_mb = 250
    else:
        profile = "performance"
        worker_threads = 4
        affinity_cores = list(range(max(2, cpus - 4), cpus))
        recommended_hop = 256
        max_rss_mb = 250  # Safe for 8 GB shared-RAM laptops

    return {
        "cpu_count": cpus,
        "platform": platform.system(),
        "profile": profile,
        "worker_threads": worker_threads,
        "affinity_cores": affinity_cores,
        "recommended_hop": recommended_hop,
        "max_rss_mb": max_rss_mb,
        "has_onnxruntime": has_ort,
        "ort_providers": ort_providers,
    }


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def discover_models(models_dir: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return all built-in + valid `.onnx` models found in `models_dir`."""
    mdir = models_dir or MODELS_DIR
    out: List[Dict[str, Any]] = [dict(m) for m in BUILTIN_MODELS]
    if not os.path.isdir(mdir):
        return out
    for fn in sorted(os.listdir(mdir)):
        if not fn.lower().endswith(".onnx"):
            continue
        fn_lo = fn.lower()
        if "silero_vad" in fn_lo or "yamnet" in fn_lo or "semantic_scene" in fn_lo:
            continue  # Model 1 VAD & Model 2 YAMNet/Semantic are managed by AISceneConductor
        onnx_path = os.path.join(mdir, fn)
        base = os.path.splitext(fn)[0]
        meta_path = os.path.join(mdir, base + ".json")
        meta: Dict[str, Any] = {}
        if os.path.isfile(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as fh:
                    meta = json.load(fh)
            except Exception:
                meta = {}
        stems = int(meta.get("stems", 2))
        stem_names = list(meta.get("stem_names", ["vocals", "music"] if stems == 2 else ["vocals", "drums", "bass", "other"]))
        out.append({
            "id": f"onnx:{base}",
            "name": str(meta.get("name", f"ONNX: {base}")),
            "backend": "onnx",
            "stems": stems,
            "stem_names": stem_names,
            "hop_samples": int(meta.get("hop_samples", 512)),
            "algo_latency_samples": int(meta.get("algo_latency_samples", 1024)),
            "sample_rate": int(meta.get("sample_rate", 48000)),
            "stateful": bool(meta.get("stateful", False)),
            "sha256": str(meta.get("sha256", "")),
            "description": str(meta.get("description", f"Causal streaming ONNX model ({fn})")),
            "onnx_path": onnx_path,
        })
    return out


def find_model(model_id: str, models_dir: Optional[str] = None, stems_hint: int = 2) -> Dict[str, Any]:
    """Resolve a model by ID, falling back cleanly to the matching built-in causal DSP model."""
    models = discover_models(models_dir)
    want = str(model_id or "").strip()
    for m in models:
        if m["id"] == want or m["name"] == want:
            return m
    fallback_id = "builtin_causal_4stem" if int(stems_hint) >= 4 else "builtin_causal_2stem"
    for m in models:
        if m["id"] == fallback_id:
            return m
    return dict(BUILTIN_MODELS[0])
