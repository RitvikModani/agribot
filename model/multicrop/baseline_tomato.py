"""How the current Teachable Machine tomato model does on the multicrop test sets (tomato rows only).

    python model/multicrop/baseline_tomato.py CACHE
"""
from __future__ import annotations

import csv
import json
import pathlib
import sys
import time

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

ROOT = pathlib.Path(__file__).resolve().parents[1]
KEYS = [e["key"] for e in json.loads((ROOT / "labels.json").read_text())]
TO_PV = {"bacterial_spot": "Tomato___Bacterial_spot", "early_blight": "Tomato___Early_blight",
         "healthy": "Tomato___healthy", "late_blight": "Tomato___Late_blight", "leaf_mold": "Tomato___Leaf_Mold",
         "mosaic_virus": "Tomato___Tomato_mosaic_virus", "septoria_leaf_spot": "Tomato___Septoria_leaf_spot",
         "spider_mites": "Tomato___Spider_mites Two-spotted_spider_mite", "target_spot": "Tomato___Target_Spot",
         "yellow_leaf_curl_virus": "Tomato___Tomato_Yellow_Leaf_Curl_Virus"}


def tensor(img: Image.Image) -> np.ndarray:  # same as api/app/preprocess.to_tensor
    img = ImageOps.fit(img.convert("RGB"), (224, 224), Image.LANCZOS)
    return (np.asarray(img, dtype=np.float32) / 127.5 - 1.0)[None]


def main() -> None:
    cache = pathlib.Path(sys.argv[1])
    sess = ort.InferenceSession(str(ROOT / "agribot_tomato_v1.onnx"), providers=["CPUExecutionProvider"])
    name = sess.get_inputs()[0].name
    rows = [r for r in csv.DictReader(open(cache / "manifest.csv")) if r["label"].startswith("Tomato___")]
    for split in ("lab_test", "test"):
        part = [r for r in rows if r["split"] == split]
        right, times = 0, []
        for r in part:
            x = tensor(Image.open(cache / r["path"]))
            t0 = time.perf_counter()
            p = sess.run(None, {name: x})[0][0]
            times.append((time.perf_counter() - t0) * 1000)
            right += TO_PV[KEYS[int(np.argmax(p))]] == r["label"]
        print(f"{split}: {right}/{len(part)} = {right / len(part):.1%}  median model ms {np.median(times):.1f}")


if __name__ == "__main__":
    main()
