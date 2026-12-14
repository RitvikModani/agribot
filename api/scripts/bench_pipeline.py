"""How long the server spends on one rover frame, before and after the multicrop upgrade. CPU only, no network.

    python scripts/bench_pipeline.py --images DIR [--runs 200]

DIR holds any leaf photos (PlantDoc's test folder works). Each is re-encoded as the ESP32-CAM sends it (VGA 640x480,
and HD 1280x720 for the high-res mode), then timed through the same calls app.main.analyse makes: decode, model
tensor, model, leaf check and frame quality. Prints the median and 90th percentile per step, in milliseconds.
The leaf check is the current one on both sides; the commit that shrank it measured 2.9 ms -> 0.8 ms on its own.
"""
from __future__ import annotations

import argparse
import io
import os
import pathlib
import statistics
import sys
import time

API = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))

from PIL import Image  # noqa: E402

from app.fieldmap.unsure import frame_quality  # noqa: E402
from app.inference import OnnxClassifier  # noqa: E402
from app.preprocess import decode, decode_small, leaf_fraction, to_tensor  # noqa: E402

OLD = API / "model" / "agribot_tomato_v1.onnx"
NEW = API / "model" / "agribot_multicrop_v1.onnx"


def frames(folder: pathlib.Path, size: tuple[int, int], n: int) -> list[bytes]:
    out = []
    for p in sorted(folder.rglob("*")):
        if p.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            continue
        try:
            img = Image.open(p).convert("RGB").resize(size, Image.Resampling.BILINEAR)
        except OSError:
            continue
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=80)
        out.append(buf.getvalue())
        if len(out) == n:
            break
    return out


def timed(fn, items, runs: int) -> list[float]:
    ms = []
    for i in range(runs):
        t = time.perf_counter()
        fn(items[i % len(items)])
        ms.append((time.perf_counter() - t) * 1000)
    return ms


def show(name: str, ms: list[float]) -> float:
    med = statistics.median(ms)
    p90 = statistics.quantiles(ms, n=10)[-1]
    print(f"  {name:<46} median {med:7.1f}   p90 {p90:7.1f}")
    return med


def prep(decoder):
    def run(body: bytes) -> None:
        img = decoder(body, 224)
        to_tensor(img)
        leaf_fraction(img)
        frame_quality(img)
    return run


def pipeline(decoder, model: OnnxClassifier):
    def run(body: bytes) -> None:
        img = decoder(body, 224)
        model.predict(to_tensor(img))
        leaf_fraction(img)
        frame_quality(img)
    return run


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", required=True)
    ap.add_argument("--runs", type=int, default=200)
    ap.add_argument("--threads", type=int, default=int(os.environ.get("MODEL_THREADS", "1")))
    args = ap.parse_args()
    old = OnnxClassifier(OLD, threads=args.threads)
    new = OnnxClassifier(NEW, threads=args.threads)
    print(f"threads={args.threads} runs={args.runs}")
    for label, size in (("VGA 640x480", (640, 480)), ("HD 1280x720", (1280, 720))):
        bodies = frames(pathlib.Path(args.images), size, 40)
        full = [decode(b, 224) for b in bodies]
        small = [decode_small(b, 224) for b in bodies]
        print(f"{label}: {len(bodies)} frames, {statistics.mean(len(b) for b in bodies) / 1000:.0f} KB average")
        show("decode, full size (before)", timed(lambda b: decode(b, 224), bodies, args.runs))
        show("decode_small (after)", timed(lambda b: decode_small(b, 224), bodies, args.runs))
        show("to_tensor on full-size image (before)", timed(to_tensor, full, args.runs))
        show("to_tensor on small image (after)", timed(to_tensor, small, args.runs))
        x = [to_tensor(i) for i in small]
        show("tomato model (before)", timed(old.predict, x, args.runs))
        show("multicrop model (after)", timed(new.predict, x, args.runs))
        show("leaf check + frame quality, full size", timed(lambda i: (leaf_fraction(i), frame_quality(i)),
                                                            full, args.runs))
        show("leaf check + frame quality, small", timed(lambda i: (leaf_fraction(i), frame_quality(i)),
                                                        small, args.runs))
        prep_before = show("preprocessing, full-size decode", timed(prep(decode), bodies, args.runs))
        prep_after = show("preprocessing, decode_small", timed(prep(decode_small), bodies, args.runs))
        show("WHOLE FRAME, full-size decode + tomato model", timed(pipeline(decode, old), bodies, args.runs))
        show("WHOLE FRAME, decode_small + multicrop model", timed(pipeline(decode_small, new), bodies, args.runs))
        print(f"  -> preprocessing {prep_before / prep_after:.1f}x faster; the multicrop model is the rest\n")


if __name__ == "__main__":
    main()
