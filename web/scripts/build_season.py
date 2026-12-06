"""Build the REPLAY demo season: PlantVillage photos on a scripted 4-week timeline, judged by the real model.

    C:\\Users\\Ritvik\\.venvs\\agribot-api\\Scripts\\python web/scripts/build_season.py

What is scripted: which real leaf (by its PlantVillage ground-truth class) appears in which bed on which day.
The story: four healthy beds, late blight shows up in bed-2, spreads to three beds, is sprayed on day -10,
then eases. What is NOT scripted: every verdict comes from the real ONNX model with the API's preprocessing,
wrong calls included. Leaves are taken in file order per class, never picked by whether the model got them
right. The dashboard labels all of this as demo data whenever Replay is on.

Writes web/public/replay/season/: small JPEGs + season.json.
"""
from __future__ import annotations

import io
import json
import pathlib
import sys
from collections import defaultdict

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "api"))
from app.inference import OnnxClassifier  # noqa: E402
from app.preprocess import decode, leaf_fraction, to_tensor  # noqa: E402

OUT = REPO / "web" / "public" / "replay" / "season"
PLANTVILLAGE = REPO / "model" / "data" / "plantvillage"
SOURCE = "PlantVillage dataset (lab photo) · demo season"

H, LB, EB, SEP, LM = "healthy", "late_blight", "early_blight", "septoria_leaf_spot", "leaf_mold"
# (days before today, {bed: ground-truth class}), oldest first.
SCENARIO: list[tuple[int, dict[str, str]]] = [
    (27, {"bed-1": H, "bed-2": H, "bed-3": H, "bed-4": H}),
    (23, {"bed-1": H, "bed-2": H, "bed-3": H}),
    (19, {"bed-1": H, "bed-2": LB, "bed-4": H}),
    (16, {"bed-2": LB, "bed-3": EB, "bed-4": H}),
    (13, {"bed-1": SEP, "bed-2": LB, "bed-3": LB, "bed-4": H}),
    (10, {"bed-1": LB, "bed-2": LB, "bed-3": LB, "bed-4": H}),  # the grower sprays after this patrol
    (7, {"bed-1": H, "bed-2": LB, "bed-3": LB, "bed-4": H}),
    (4, {"bed-1": H, "bed-2": H, "bed-3": LB, "bed-4": H}),
    (1, {"bed-1": H, "bed-2": H, "bed-3": LM, "bed-4": H}),
]


def verdict(confidence: float, leaf: float) -> str:
    return "no_leaf" if leaf < 0.10 else "uncertain" if confidence < 0.6 else "confident"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.jpg"):
        old.unlink()
    classifier = OnnxClassifier(REPO / "api" / "model" / "agribot_tomato_v1.onnx")
    used: dict[str, int] = defaultdict(int)
    items = []
    for day, beds in SCENARIO:
        for bed, truth in beds.items():
            files = sorted(p for p in (PLANTVILLAGE / truth).iterdir() if p.suffix.lower() == ".jpg")
            path = files[used[truth]]  # next leaf of that class, in file order
            used[truth] += 1
            img = decode(path.read_bytes(), min_side=96)
            ranked = classifier.predict(to_tensor(img))
            label, confidence = ranked[0]
            leaf = leaf_fraction(img)
            name = f"d{day:02d}-{bed}-{truth}.jpg"
            thumb = img.copy()
            thumb.thumbnail((384, 384))
            buf = io.BytesIO()
            thumb.save(buf, "JPEG", quality=80, optimize=True)
            (OUT / name).write_bytes(buf.getvalue())
            items.append({
                "file": f"season/{name}", "label": label, "confidence": round(confidence, 4),
                "verdict": verdict(confidence, leaf), "leaf_fraction": round(leaf, 4),
                "top3": [{"label": k, "confidence": round(p, 4)} for k, p in ranked[:3]],
                "truth": truth, "source": SOURCE, "day": day, "bed": bed,
            })
            hit = "ok " if label == truth else "WRONG"
            print(f"day -{day:2d} {bed}  truth={truth:20s} -> {label:24s} {confidence:.2f} {items[-1]['verdict']:9s} {hit}")
    (OUT / "season.json").write_text(json.dumps(items, indent=1))
    right = sum(i["label"] == i["truth"] for i in items)
    print(f"{len(items)} leaves, model right on {right}")


if __name__ == "__main__":
    main()
