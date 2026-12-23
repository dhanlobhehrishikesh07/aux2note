"""
tools/fetch_ai_models.py  (Live Looper Pro v2.0 — Phase B2: 1-Click Open-Source ONNX Model Fetcher)

Downloads MIT-licensed Silero VAD v5 ONNX (~2 MB) into `aux2note/CODE/models/`
and prints instructions for dropping any custom causal streaming ONNX separator
(`.onnx` + `.json` sidecar) into `CODE/models/`.
"""

import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS_DIR = os.path.join(ROOT, "models")

CATALOG = [
    {
        "filename": "silero_vad_v5.onnx",
        "url": "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx",
        "desc": "Silero VAD v5 (MIT, ~2 MB) — Model 1 0 ms Speech Gate for AI Scene Conductor",
    },
]


def fetch_all(models_dir: str = MODELS_DIR) -> int:
    os.makedirs(models_dir, exist_ok=True)
    ok = 0
    for item in CATALOG:
        dst = os.path.join(models_dir, item["filename"])
        if os.path.isfile(dst) and os.path.getsize(dst) > 100_000:
            print(f"[AI-MODELS] Already present: {dst}")
            ok += 1
            continue
        print(f"[AI-MODELS] Downloading {item['desc']} ...")
        try:
            urllib.request.urlretrieve(item["url"], dst)
            sz_kb = os.path.getsize(dst) / 1024.0
            print(f"[AI-MODELS] Saved {dst} ({sz_kb:.1f} KB)")
            ok += 1
        except Exception as exc:
            print(f"[AI-MODELS] Download failed for {item['filename']}: {exc}")
    print(
        "\n[AI-MODELS] Built-in causal 2-stem & 4-stem separators work with ZERO downloads.\n"
        f"[AI-MODELS] To add any custom causal ONNX separator (RT-STT / HS-TasNet / BSRNN), "
        f"place `<name>.onnx` + `<name>.json` into: {models_dir}"
    )
    return ok


if __name__ == "__main__":
    fetch_all()
