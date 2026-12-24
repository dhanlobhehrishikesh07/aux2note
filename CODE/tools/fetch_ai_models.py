"""
tools/fetch_ai_models.py  (Live Looper Pro v2.0 — Phase C2: 1-Click Open-Source ONNX Model Fetcher)

Downloads:
  1. Silero VAD v5 ONNX (~2 MB, MIT) — Model 1 (0 ms Speech Gate)
  2. Google YAMNet ONNX (~14.9 MB, Apache 2.0) — Model 2 (521-Class AudioSet Semantic 3D Scene Brain)
  3. yamnet_class_map.csv (~14 KB, CC-BY 4.0) — AudioSet 521 class index-to-label map
"""

import os
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS_DIR = os.path.join(ROOT, "models")

CATALOG = [
    {
        "filename": "silero_vad_v5.onnx",
        "min_bytes": 100_000,
        "urls": [
            "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx",
        ],
        "desc": "Silero VAD v5 (MIT, ~2 MB) — Model 1 0 ms Speech Gate",
    },
    {
        "filename": "yamnet.onnx",
        "min_bytes": 2_000_000,
        "urls": [
            "https://huggingface.co/bragigmbh/yamnet-onnx/resolve/main/yamnet.onnx",
            "https://huggingface.co/audiomagic/yamnet-onnx/resolve/main/yamnet.onnx",
        ],
        "desc": "Google YAMNet ONNX (Apache 2.0, ~15 MB) — Model 2 521-Class Semantic 3D Scene Brain",
    },
    {
        "filename": "yamnet_class_map.csv",
        "min_bytes": 5_000,
        "urls": [
            "https://raw.githubusercontent.com/tensorflow/models/master/research/audioset/yamnet/yamnet_class_map.csv",
            "https://huggingface.co/audiomagic/yamnet-onnx/resolve/main/yamnet_class_map.csv",
            "https://huggingface.co/bragigmbh/yamnet-onnx/resolve/main/yamnet_class_map.csv",
        ],
        "desc": "AudioSet 521-Class Ontology CSV (~14 KB) for YAMNet Semantic 6.1.2 Placement",
    },
]


def _download_with_mirrors(urls, dst, min_bytes):
    last_exc = None
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "LiveLooperPro/2.0"})
            with urllib.request.urlopen(req, timeout=60) as resp, open(dst + ".part", "wb") as out:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)
            sz = os.path.getsize(dst + ".part")
            if sz < min_bytes:
                raise RuntimeError(f"Downloaded file too small ({sz} bytes < {min_bytes})")
            os.replace(dst + ".part", dst)
            return sz
        except Exception as exc:
            last_exc = exc
            try:
                if os.path.exists(dst + ".part"):
                    os.remove(dst + ".part")
            except Exception:
                pass
    raise RuntimeError(f"All mirrors failed: {last_exc}")


def fetch_all(models_dir: str = MODELS_DIR) -> int:
    os.makedirs(models_dir, exist_ok=True)
    ok = 0
    for item in CATALOG:
        dst = os.path.join(models_dir, item["filename"])
        min_b = int(item.get("min_bytes", 1000))
        if os.path.isfile(dst) and os.path.getsize(dst) >= min_b:
            print(f"[AI-MODELS] Already present: {dst} ({os.path.getsize(dst) / 1024.0:.1f} KB)")
            ok += 1
            continue
        print(f"[AI-MODELS] Downloading {item['desc']} ...")
        try:
            sz = _download_with_mirrors(item["urls"], dst, min_b)
            print(f"[AI-MODELS] Saved {dst} ({sz / 1024.0:.1f} KB)")
            ok += 1
        except Exception as exc:
            print(f"[AI-MODELS] Download failed for {item['filename']}: {exc}")
    print(
        "\n[AI-MODELS] Silero VAD v5 (Model 1) + YAMNet 521-Class ONNX (Model 2) + Built-in Causal 2S/4S + 360° DOA ready.\n"
        f"[AI-MODELS] Models folder: {models_dir}"
    )
    return ok


if __name__ == "__main__":
    fetch_all()
