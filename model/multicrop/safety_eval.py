"""Safety numbers for a farmer: how often the model raises a false alarm, misses a disease, or names the wrong one.

    KERAS_BACKEND=torch python model/multicrop/safety_eval.py --model model/agribot_multicrop_v1.onnx \
        --cache CACHE --plantdoc PLANTDOC --out model/multicrop/safety.json [--tta] \
        [--thresholds T.json | --fit-target 0.95]

Every photo goes through the API's own path (finalize.tensors) and the field map's unsure rules with the season's
crop known. A frame the model is unsure about goes to a person, so it is neither a false alarm nor a miss: it is
counted separately as "sent to a person".

Outcomes for a committed answer:
  false alarm     the plant is healthy and the model names a disease (wasted spray, wasted money)
  missed disease  the plant is diseased and the model says healthy (the farmer does nothing; the crop suffers)
  wrong disease   the plant is diseased and the model names another disease (wrong treatment)

"Other plants" are field photos of plants AgriBot doesn't know (apple, grape, squash...), standing in for weeds and
border plants. For each season crop we count how often one of them gets a disease name for that crop. "Unseen plants"
(blueberry, raspberry, strawberry) are never trained on, by any version, so they are the honest weed test; "other
plants" are held-out photos of the families the Other class learns from.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import pathlib
import sys

import numpy as np
from PIL import Image

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
import finalize as f  # noqa: E402  (sets up the api import path and the API's preprocessing)
import india_sets  # noqa: E402
import taxonomy as t  # noqa: E402

# Photos taken where the crop grows (or web photos of real plants). Lab sets (leaves picked onto a sheet) are never
# scored: a crop that only has lab photos cannot show it is safe in a field, so it never earns disease names.
FIELD_SOURCES = ("plantdoc", "chilli", "cotton", "groundnut",
                 *(s.name for s in india_sets.SOURCES if s.kind in ("field", "web")))
# PlantDoc test folders of plants AgriBot has no labels for.
OTHER_PLANTDOC = ("Apple Scab Leaf", "Apple leaf", "Apple rust leaf", "Blueberry leaf", "Cherry leaf", "Peach leaf",
                  "Raspberry leaf", "Squash Powdery mildew leaf", "Strawberry leaf", "grape leaf",
                  "grape leaf black rot")
SEASON_CROPS = t.CROPS_FOR_SEASON
# The bar a crop must clear before the app names its diseases (docs/SAFETY.md): at least this many committed answers
# on held-out field photos, and the Wilson 95% lower bound of "the committed answer was right" at least this high.
BAR_MIN_COMMITTED = 50
BAR_WILSON_LOW = 0.75


def wilson_low(right: int, n: int, z: float = 1.96) -> float:
    """Lower end of the Wilson 95% interval for right/n: what we can claim with confidence, not the lucky average."""
    if not n:
        return 0.0
    p = right / n
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - spread) / (1 + z * z / n)


def passes_bar(right: int, committed: int) -> bool:
    return committed >= BAR_MIN_COMMITTED and wilson_low(right, committed) >= BAR_WILSON_LOW


def load_model(path: pathlib.Path) -> tuple[list[str], float]:
    side = json.loads(path.with_suffix(".json").read_text())
    return side["labels"], float(side.get("temperature", 1.0))


def raw_tensors(paths: list[pathlib.Path]) -> np.ndarray:
    out = np.empty((len(paths), 224, 224, 3), np.float32)
    for i, p in enumerate(paths):
        out[i] = (f.to_tensor(Image.open(p).convert("RGB"))[0] + 1.0) * 127.5
    return out


def probs(model: pathlib.Path, x: np.ndarray, temperature: float, tta: bool) -> np.ndarray:
    p = f.softmax(f.logits_of(model, x) / temperature)
    if tta:
        p = (p + f.softmax(f.logits_of(model, x[:, :, ::-1, :].copy()) / temperature)) / 2
    return p


class Judge:
    """app.fieldmap.unsure's rules, crop given. min_conf may differ per crop."""

    def __init__(self, labels: list[str], min_conf: dict[str, float] | float, min_margin: float = 0.15,
                 min_crop: float = 0.5) -> None:
        self.labels = labels
        self.crop_of = np.array([lab.split("___")[0] for lab in labels])
        self.healthy = np.array([lab.endswith("___healthy") for lab in labels])
        self.min_conf, self.min_margin, self.min_crop = min_conf, min_margin, min_crop

    def conf_for(self, crop: str) -> float:
        if isinstance(self.min_conf, dict):
            return float(self.min_conf.get(crop, self.min_conf.get("default", 0.6)))
        return float(self.min_conf)

    def __call__(self, p: np.ndarray, crop: str) -> tuple[int, float, str | None]:
        """(label index, within-crop confidence, None if committed else the unsure reason)."""
        own = self.crop_of == crop
        total = float(p[own].sum())
        within = np.where(own, p, 0.0) / max(total, 1e-12)
        order = np.argsort(within)[::-1]
        top, second = float(within[order[0]]), float(within[order[1]])
        if total < self.min_crop:
            return int(order[0]), top, "wrong_crop"
        if top < self.conf_for(crop):
            return int(order[0]), top, "low_confidence"
        if top - second < self.min_margin:
            return int(order[0]), top, "close_call"
        return int(order[0]), top, None


def crop_table(labels: list[str], judge: Judge, p: np.ndarray, y: np.ndarray,
               src: list[str]) -> tuple[dict, dict, list]:
    by_crop: dict[str, dict] = {}
    by_label: dict[str, dict] = {}
    worst = []
    for i in range(len(y)):
        true = labels[y[i]]
        crop = true.split("___")[0]
        pred, conf, reason = judge(p[i], crop)
        c = by_crop.setdefault(crop, {"n": 0, "healthy": 0, "diseased": 0, "sent_to_person": 0, "false_alarm": 0,
                                      "missed_disease": 0, "wrong_disease": 0, "right": 0, "committed": 0})
        lab = by_label.setdefault(true, {"n": 0, "right": 0, "sent_to_person": 0, "wrong": {}})
        c["n"] += 1
        lab["n"] += 1
        true_healthy = bool(judge.healthy[y[i]])
        c["healthy" if true_healthy else "diseased"] += 1
        if reason is not None:
            c["sent_to_person"] += 1
            lab["sent_to_person"] += 1
            continue
        c["committed"] += 1
        if pred == y[i]:
            c["right"] += 1
            lab["right"] += 1
            continue
        kind = ("false_alarm" if true_healthy else
                "missed_disease" if judge.healthy[pred] else "wrong_disease")
        c[kind] += 1
        lab["wrong"][labels[pred]] = lab["wrong"].get(labels[pred], 0) + 1
        worst.append({"true": true, "said": labels[pred], "confidence": round(conf, 3), "kind": kind,
                      "source": src[i]})
    for c in by_crop.values():
        c["wilson_low"] = wilson_low(c["right"], c["committed"])
        c["passes_bar"] = passes_bar(c["right"], c["committed"])
        c["false_alarm_rate"] = c["false_alarm"] / c["healthy"] if c["healthy"] else None
        c["missed_disease_rate"] = c["missed_disease"] / c["diseased"] if c["diseased"] else None
        c["wrong_disease_rate"] = c["wrong_disease"] / c["diseased"] if c["diseased"] else None
        c["sent_to_person_rate"] = c["sent_to_person"] / c["n"]
        c["precision_when_committed"] = c["right"] / c["committed"] if c["committed"] else None
    worst.sort(key=lambda w: -w["confidence"])
    return by_crop, by_label, worst


def fit_thresholds(labels: list[str], p: np.ndarray, y: np.ndarray, target: float = 0.95,
                   grid: np.ndarray | None = None) -> dict[str, float]:
    """Per crop, the lowest confidence bar whose committed answers on VALIDATION photos are right at least `target`
    of the time (0.98 if none is). Picked on val, scored on test, so the test numbers stay honest."""
    grid = np.round(np.arange(0.60, 0.99, 0.01), 2) if grid is None else grid
    crops = sorted({labels[i].split("___")[0] for i in y} - {"Other"})
    thr: dict[str, float] = {"default": 0.6}
    for crop in crops:
        mine = [i for i in range(len(y)) if labels[y[i]].split("___")[0] == crop]
        thr[crop] = 0.98
        for c in grid:
            judge = Judge(labels, float(c))
            verdicts = [(judge(p[i], crop), y[i]) for i in mine]
            committed = [(pred, true) for (pred, _, reason), true in verdicts if reason is None]
            if committed and sum(pred == true for pred, true in committed) / len(committed) >= target:
                thr[crop] = float(c)
                break
    return thr


def other_plants(judge: Judge, p: np.ndarray) -> dict:
    out = {}
    for crop in SEASON_CROPS:
        verdicts = [judge(row, crop) for row in p]
        disease = sum(1 for idx, _, reason in verdicts if reason is None and not judge.healthy[idx])
        healthy = sum(1 for idx, _, reason in verdicts if reason is None and judge.healthy[idx])
        out[crop] = {"n": len(p), "given_a_disease_name": disease, "called_healthy_crop": healthy,
                     "sent_to_person": len(p) - disease - healthy,
                     "given_a_disease_name_rate": disease / len(p) if len(p) else None}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--plantdoc", required=True, help="PlantDoc root (with train/ and test/)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tta", action="store_true", help="also average with a horizontally flipped copy")
    ap.add_argument("--thresholds", help="JSON {crop: min_conf, 'default': x}; default 0.6 for every crop")
    ap.add_argument("--fit-target", type=float,
                    help="instead of --thresholds: per crop, the lowest bar whose val precision reaches this")
    args = ap.parse_args()
    model = pathlib.Path(args.model)
    labels, temperature = load_model(model)
    cache = pathlib.Path(args.cache)
    def field_rows(split: str) -> list[dict]:
        return [r for r in csv.DictReader(open(cache / "manifest.csv")) if r["split"] == split
                and r["source"] in FIELD_SOURCES and r["label"] in labels and r["label"] != t.OTHER]
    rows = field_rows("test")
    p = probs(model, f.tensors(cache, rows), temperature, args.tta)
    y = np.array([labels.index(r["label"]) for r in rows])
    if args.fit_target:
        val = field_rows("val")
        pv = probs(model, f.tensors(cache, val), temperature, args.tta)
        min_conf = fit_thresholds(labels, pv, np.array([labels.index(r["label"]) for r in val]), args.fit_target)
    else:
        min_conf = json.loads(pathlib.Path(args.thresholds).read_text()) if args.thresholds else 0.6
    judge = Judge(labels, min_conf)
    by_crop, by_label, worst = crop_table(labels, judge, p, y, [r["source"] for r in rows])

    pd = pathlib.Path(args.plantdoc) / "test"
    seen = [d for d in OTHER_PLANTDOC if d not in t.UNSEEN_PLANTDOC]  # held-out photos of families v2 trains on
    other_paths = [q for d in seen for q in sorted((pd / d).glob("*"))
                   if q.suffix.lower() in (".jpg", ".jpeg", ".png")]
    po = probs(model, raw_tensors(other_paths), temperature, args.tta)
    # Plants of a kind no model version ever trained on, from both PlantDoc splits: the fairest stand-in for a weed.
    unseen_paths = [q for split in ("train", "test") for d in t.UNSEEN_PLANTDOC
                    for q in sorted((pd.parent / split / d).glob("*")) if q.suffix.lower() in (".jpg", ".jpeg", ".png")]
    pu = probs(model, raw_tensors(unseen_paths), temperature, args.tta)
    result = {"model": model.name, "tta": args.tta, "thresholds": min_conf, "field_photos": len(rows),
              "by_crop": by_crop, "by_label": by_label, "worst_mistakes": worst[:20],
              "other_plants": other_plants(judge, po), "unseen_plants": other_plants(judge, pu)}
    pathlib.Path(args.out).write_text(json.dumps(result, indent=1))

    def pct(v):
        return "  -" if v is None else f"{100 * v:5.1f}%"
    print(f"{'crop':<20}{'n':>5}{'false alarm':>13}{'missed':>9}{'wrong dis.':>12}{'to person':>11}{'precision':>11}"
          f"{'right/committed':>17}{'wilson':>8}  bar")
    for crop, c in sorted(by_crop.items()):
        print(f"{crop:<20}{c['n']:>5}{pct(c['false_alarm_rate']):>13}{pct(c['missed_disease_rate']):>9}"
              f"{pct(c['wrong_disease_rate']):>12}{pct(c['sent_to_person_rate']):>11}"
              f"{pct(c['precision_when_committed']):>11}{c['right']:>9}/{c['committed']:<7}{c['wilson_low']:>8.3f}"
              f"  {'PASS' if c['passes_bar'] else 'no'}")
    print("unseen plants given a disease name:",
          {k: f"{v['given_a_disease_name']}/{v['n']}" for k, v in result["unseen_plants"].items()})
    print("other plants given a disease name:",
          {k: f"{v['given_a_disease_name']}/{v['n']}" for k, v in result["other_plants"].items()})


if __name__ == "__main__":
    main()
