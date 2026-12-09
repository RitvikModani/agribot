"""Build the REPLAY demo season: PlantVillage photos on a scripted 4-week field grid, judged by the real model.

    C:\\Users\\Ritvik\\.venvs\\agribot-api\\Scripts\\python web/scripts/build_season.py

The field is a grid: beds A-D are rows, and each bed's run is cut into stretches 1-5, so "B3" is bed B,
stretch 3 (the same cell codes the Map tab reads from the bed tag). Every patrol checks all 20 cells.

What is scripted: which real leaf (by its PlantVillage ground-truth class) appears in which cell on which day.
The story: a healthy field, late blight shows up in B2, spreads along bed B and into bed C, is sprayed after
the day -10 patrol, then eases back to one cell; early blight, septoria and leaf mold pop up on their own.
What is NOT scripted: every verdict comes from the real ONNX model with the API's preprocessing, wrong and
unsure calls included. Leaves are taken in file order per class, never picked by whether the model got them
right. There are only 20 photos per class, so after the 20th the same leaves come back rotated or mirrored
(8 views each): still the real model judging a real leaf, but say so if anyone asks. The dashboard labels all
of this as demo data whenever Replay is on.

Writes web/public/replay/season/: small JPEGs + season.json.
"""
from __future__ import annotations

import io
import json
import pathlib
import sys
from collections import defaultdict

from PIL import Image

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "api"))
from app.inference import OnnxClassifier  # noqa: E402
from app.preprocess import decode, leaf_fraction, to_tensor  # noqa: E402

OUT = REPO / "web" / "public" / "replay" / "season"
PLANTVILLAGE = REPO / "model" / "data" / "plantvillage"
SOURCE = "PlantVillage dataset (lab photo) · demo season"

H, LB, EB, SEP, LM = "healthy", "late_blight", "early_blight", "septoria_leaf_spot", "leaf_mold"
ROWS, STRETCHES = "ABCD", 5
CELLS = [f"{r}{c}" for r in ROWS for c in range(1, STRETCHES + 1)]
# (days before today, {cell: ground-truth class}); every other cell is a healthy leaf. Oldest first.
SCENARIO: list[tuple[int, dict[str, str]]] = [
    (26, {}),
    (22, {"B2": LB}),
    (18, {"B2": LB, "B3": LB, "C2": LB, "C4": EB}),
    (14, {"B1": LB, "B2": LB, "B3": LB, "B4": LB, "C2": LB, "C3": LB, "A2": LB, "A5": SEP}),
    (10, {"B1": LB, "B2": LB, "B3": LB, "B4": LB, "C1": LB, "C2": LB, "C3": LB, "A2": LB, "A3": LB, "D2": LB,
          "A5": SEP}),  # the grower sprays after this patrol
    (6, {"B2": LB, "B3": LB, "C2": LB, "C3": LB}),
    (2, {"C3": LB, "D4": LM}),
]
# Rotations and mirror images, used in this order once a class runs out of fresh photos.
VIEWS = [None, Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_180, Image.Transpose.ROTATE_270,
         Image.Transpose.FLIP_LEFT_RIGHT, Image.Transpose.TRANSPOSE, Image.Transpose.FLIP_TOP_BOTTOM,
         Image.Transpose.TRANSVERSE]


def verdict(confidence: float, leaf: float) -> str:
    return "no_leaf" if leaf < 0.10 else "uncertain" if confidence < 0.6 else "confident"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.jpg"):
        old.unlink()
    classifier = OnnxClassifier(REPO / "api" / "model" / "agribot_tomato_v1.onnx")
    used: dict[str, int] = defaultdict(int)
    items = []
    for day, cells in SCENARIO:
        for bed in CELLS:
            truth = cells.get(bed, H)
            files = sorted(p for p in (PLANTVILLAGE / truth).iterdir() if p.suffix.lower() == ".jpg")
            k = used[truth]  # next leaf of that class, in file order, then the next view of each
            used[truth] += 1
            path, view = files[k % len(files)], k // len(files)
            img = decode(path.read_bytes(), min_side=96)
            if VIEWS[view] is not None:
                img = img.transpose(VIEWS[view])
            ranked = classifier.predict(to_tensor(img))
            label, confidence = ranked[0]
            leaf = leaf_fraction(img)
            name = f"d{day:02d}-{bed}-{truth}.jpg"
            thumb = img.copy()
            thumb.thumbnail((320, 320))
            buf = io.BytesIO()
            thumb.save(buf, "JPEG", quality=76, optimize=True)
            (OUT / name).write_bytes(buf.getvalue())
            items.append({
                "file": f"season/{name}", "label": label, "confidence": round(confidence, 4),
                "verdict": verdict(confidence, leaf), "leaf_fraction": round(leaf, 4),
                "top3": [{"label": k, "confidence": round(p, 4)} for k, p in ranked[:3]],
                "truth": truth, "source": SOURCE, "day": day, "bed": bed, "view": view,
            })
            hit = "ok " if label == truth else "WRONG"
            print(f"day -{day:2d} {bed:3s} v{view} truth={truth:20s} -> {label:24s} {confidence:.2f} {items[-1]['verdict']:9s} {hit}")
    (OUT / "season.json").write_text(json.dumps(items, indent=1))
    right = sum(i["label"] == i["truth"] for i in items)
    print(f"{len(items)} leaves, model right on {right}")


if __name__ == "__main__":
    main()
