"""Turn a trained Keras checkpoint into the API's model: ONNX export, temperature, int8, and an honest evaluation.

    KERAS_BACKEND=torch python model/multicrop/finalize.py --checkpoint RUN/best.keras --cache CACHE --out model/

Every number here goes through the API's own path (app.preprocess.to_tensor, then the 0_255 rescale that
app.inference.OnnxClassifier applies), so what EVAL.md reports is what the server does. Temperature and the unsure
threshold are fitted on the val split; every reported accuracy is on test splits the model never trained or
calibrated on.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import pathlib
import sys
import time

os.environ.setdefault("KERAS_BACKEND", "torch")
import numpy as np  # noqa: E402
import onnxruntime as ort  # noqa: E402
from PIL import Image  # noqa: E402

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "api"))
import taxonomy as t  # noqa: E402
from app.preprocess import to_tensor  # noqa: E402

NAME = "agribot_multicrop_v1"
VERSION = "multicrop-mnv3-v1"
LABELS = list(t.LABELS)
CROPS = sorted({lab.split("___")[0] for lab in LABELS})
CROP_IDX = np.array([CROPS.index(lab.split("___")[0]) for lab in LABELS])
HEALTHY = np.array(["healthy" in lab.lower() for lab in LABELS])


def export(checkpoint: pathlib.Path, onnx_path: pathlib.Path) -> None:
    import keras
    model = keras.saving.load_model(checkpoint, compile=False)
    model(np.zeros((1, 224, 224, 3), np.float32))  # Keras only exports a model that has run once
    model.export(str(onnx_path), format="onnx", verbose=False)


def quantize(fp32: pathlib.Path, int8: pathlib.Path, calib: np.ndarray) -> None:
    """Static int8 with per-channel weights. The first conv and the depthwise convs stay float: quantising them cost
    MobileNetV3 25 to 35 points on a val sample, while leaving them out cost nothing measurable."""
    import onnx
    from onnxruntime.quantization import (CalibrationDataReader, CalibrationMethod, QuantFormat, QuantType,
                                          quantize_static)
    from onnxruntime.quantization.shape_inference import quant_pre_process

    prep = fp32.with_suffix(".prep.onnx")
    quant_pre_process(str(fp32), str(prep))
    name = ort.InferenceSession(str(prep), providers=["CPUExecutionProvider"]).get_inputs()[0].name
    convs = [n for n in onnx.load(str(prep)).graph.node if n.op_type == "Conv"]
    keep_float = [convs[0].name] + [n.name for n in convs if any(a.name == "group" and a.i > 1 for a in n.attribute)]

    class Reader(CalibrationDataReader):
        def __init__(self) -> None:
            self.it = iter(calib)

        def get_next(self):
            x = next(self.it, None)
            return None if x is None else {name: x[np.newaxis]}

    quantize_static(str(prep), str(int8), Reader(), quant_format=QuantFormat.QDQ, per_channel=True,
                    activation_type=QuantType.QUInt8, weight_type=QuantType.QInt8,
                    op_types_to_quantize=["Conv", "MatMul", "Gemm"], nodes_to_exclude=keep_float,
                    calibrate_method=CalibrationMethod.Percentile)
    prep.unlink()


def tensors(cache: pathlib.Path, rows: list[dict]) -> np.ndarray:
    """0..255 NHWC, built exactly as the API builds them (to_tensor gives [-1, 1]; the sidecar says 0_255)."""
    out = np.empty((len(rows), 224, 224, 3), np.float32)
    for i, r in enumerate(rows):
        out[i] = (to_tensor(Image.open(cache / r["path"]).convert("RGB"))[0] + 1.0) * 127.5
    return out


def logits_of(path: pathlib.Path, x: np.ndarray, batch: int = 64) -> np.ndarray:
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    s = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
    name = s.get_inputs()[0].name
    return np.concatenate([s.run(None, {name: x[i:i + batch]})[0] for i in range(0, len(x), batch)])


def softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def fit_temperature(z: np.ndarray, y: np.ndarray) -> float:
    grid = np.exp(np.linspace(np.log(0.3), np.log(5.0), 200))
    nll = [-np.log(softmax(z / T)[np.arange(len(y)), y] + 1e-12).mean() for T in grid]
    return float(grid[int(np.argmin(nll))])


def ece(p: np.ndarray, y: np.ndarray, bins: int = 10) -> float:
    conf, pred = p.max(1), p.argmax(1)
    edges = np.linspace(0, 1, bins + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            total += m.mean() * abs((pred[m] == y[m]).mean() - conf[m].mean())
    return float(total)


def judge(p: np.ndarray, y: np.ndarray, min_conf: float, min_margin: float = 0.15, min_crop: float = 0.5) -> dict:
    """The field map's rules (app.fieldmap.unsure) with the season's crop known, i.e. the true label's crop."""
    crop = CROP_IDX[y]
    own = CROP_IDX[None, :] == crop[:, None]
    total = (p * own).sum(1)
    within = np.where(own, p, 0) / np.maximum(total, 1e-12)[:, None]
    srt = np.sort(within, 1)
    top, second = srt[:, -1], srt[:, -2]
    pred = within.argmax(1)
    commit = (total >= min_crop) & (top >= min_conf) & (top - second >= min_margin)
    right = pred == y
    outcome_right = HEALTHY[pred] == HEALTHY[y]
    return {
        "n": int(len(y)),
        "coverage": float(commit.mean()),
        "precision": float(right[commit].mean()) if commit.any() else None,
        "outcome_precision": float(outcome_right[commit].mean()) if commit.any() else None,
        "crop_given_top1": float(right.mean()),
    }


def report(p: np.ndarray, y: np.ndarray, min_conf: float) -> dict:
    return {"top1_31way": float((p.argmax(1) == y).mean()), "ece": ece(p, y), **judge(p, y, min_conf)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--target-precision", type=float, default=0.9)
    ap.add_argument("--name", default=NAME, help="file stem, e.g. agribot_multicrop_v2")
    ap.add_argument("--version", default=VERSION, help="MODEL_VERSION string, e.g. multicrop-mnv3-v2")
    args = ap.parse_args()
    name, version = args.name, args.version
    cache, out = pathlib.Path(args.cache), pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    fp32, int8 = out / f"{name}.fp32.onnx", out / f"{name}.onnx"

    rows = list(csv.DictReader(open(cache / "manifest.csv")))
    val = [r for r in rows if r["split"] == "val"]
    # Crop photos only, so v1 and v2 numbers compare; the Other class is scored on its own below.
    tests = {src: [r for r in rows if r["source"] == src and r["split"] in ("test", "lab_test") and r["label"] != t.OTHER]
             for src in ("plantdoc", "chilli", "cotton", "groundnut", "plantvillage")}
    other_tests = [r for r in rows if r["label"] == t.OTHER and r["split"] in ("test", "lab_test")]

    t0 = time.time()
    export(pathlib.Path(args.checkpoint), fp32)
    print(f"exported in {time.time() - t0:.0f}s", flush=True)

    xv = tensors(cache, val)
    yv = np.array([LABELS.index(r["label"]) for r in val])
    rng = np.random.default_rng(7)
    train_rows = [r for r in rows if r["split"] == "train"]
    # Percentile calibration keeps every activation value in memory: 100 frames fit in 15 GB, 300 did not.
    calib = tensors(cache, [train_rows[i] for i in rng.choice(len(train_rows), 100, replace=False)])
    quantize(fp32, int8, calib)
    print("quantised", flush=True)

    result: dict = {"version": version, "labels": len(LABELS), "models": {}}
    for tag, path in (("fp32", fp32), ("int8", int8)):
        zv = logits_of(path, xv)
        T = fit_temperature(zv, yv)
        pv = softmax(zv / T)
        # Lowest confidence threshold whose committed calls reach the target precision on field val.
        grid = np.round(np.arange(0.40, 0.99, 0.01), 2)
        crop_rows = np.array([LABELS[i] != t.OTHER for i in yv])
        ok = [c for c in grid if (j := judge(pv[crop_rows], yv[crop_rows], c))["precision"]
              and j["precision"] >= args.target_precision]
        thr = float(ok[0]) if ok else 0.9
        entry = {"temperature": T, "min_confidence": thr, "size_mb": round(path.stat().st_size / 1e6, 2),
                 "val": report(pv, yv, thr), "val_uncalibrated_ece": ece(softmax(zv), yv), "test": {}}
        for src, trs in tests.items():
            x = tensors(cache, trs)
            y = np.array([LABELS.index(r["label"]) for r in trs])
            entry["test"][src] = report(softmax(logits_of(path, x) / T), y, thr)
            if src == "plantdoc":  # the same tomato field photos the current model scored 24.6% on
                m = np.array([r["label"].startswith("Tomato") for r in trs])
                entry["test"]["plantdoc_tomato"] = report(softmax(logits_of(path, x[m]) / T), y[m], thr)
        if other_tests and t.OTHER in LABELS:  # held-out photos of plants AgriBot does not grow
            po = softmax(logits_of(path, tensors(cache, other_tests)) / T)
            entry["test"]["other_plants_top1_is_other"] = float((po.argmax(1) == LABELS.index(t.OTHER)).mean())
        result["models"][tag] = entry
        print(tag, json.dumps(entry, indent=1), flush=True)

    fp, q = result["models"]["fp32"], result["models"]["int8"]
    keep_int8 = q["test"]["plantdoc"]["crop_given_top1"] >= fp["test"]["plantdoc"]["crop_given_top1"] - 0.02
    if not keep_int8:  # int8 cost more than 2 points on field photos: ship fp32 under the API's file name
        int8.unlink()
        fp32.rename(int8)
    chosen = q if keep_int8 else fp
    result["shipped"] = "int8" if keep_int8 else "fp32"
    sidecar = {"version": version, "labels": LABELS, "input": "0_255", "output": "logits",
               "temperature": round(chosen["temperature"], 4)}
    (out / f"{name}.json").write_text(json.dumps(sidecar, indent=1) + "\n")
    (out / f"{name}.eval.json").write_text(json.dumps(result, indent=1) + "\n")
    print("shipped", result["shipped"], "threshold", chosen["min_confidence"])


if __name__ == "__main__":
    main()
