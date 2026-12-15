"""The weed veto, measured: does the all-India model's "unknown plant" keep v1 from naming diseases on weeds, and does
any of the three crops that run on v1 pay for it? (docs/SAFETY.md, "The weed veto"; api CropRouter, WEED_VETO)

    python model/multicrop/veto_eval.py --cache CACHE --plantdoc PLANTDOC --out model/multicrop/results/weed_veto.json \
        [--weeds okra=FOLDER ...]

Same photos, same rules and same limits as safety_eval.py. The cut-off is 0.5, fixed before looking at any result
(round 3 used the same one for v2); the validation photos are scored only to show the test numbers aren't a fluke.
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib

import numpy as np
import safety_eval as s

f, t = s.f, s.t
ROOT = s.HERE.parent
CROPS = ("Chilli", "Cotton", "Groundnut")  # config.crop_models: the crops that keep v1
LIMITS = {"default": 0.6, "Chilli": 0.75}  # UnsureRules, for those crops
VETO = 0.5
PHOTOS = (".jpg", ".jpeg", ".png")


def veto(labels: list[str], p: np.ndarray, at: float = VETO) -> np.ndarray:
    """One True per photo the general model calls an unknown plant."""
    return p[:, labels.index(t.OTHER)] >= at


def crops_with_veto(labels: list[str], judge: s.Judge, p: np.ndarray, y: np.ndarray, src: list[str],
                    stopped: np.ndarray) -> dict:
    """safety_eval's table, where a vetoed photo goes to a person (a row of zeros always reads as unsure)."""
    table, _, _ = s.crop_table(labels, judge, np.where(stopped[:, None], 0.0, p), y, src)
    return {c: table[c] for c in CROPS if c in table}


def weeds_named(judge: s.Judge, p: np.ndarray, stopped: np.ndarray) -> dict:
    out = {"photos": len(p)}
    for crop in CROPS:
        said = [judge(row, crop) for row in p[~stopped]]
        out[crop] = {"given_a_disease_name": sum(r is None and not judge.healthy[i] for i, _, r in said),
                     "called_healthy_crop": sum(r is None and bool(judge.healthy[i]) for i, _, r in said)}
    out["given_a_disease_name"] = sum(out[c]["given_a_disease_name"] for c in CROPS)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--plantdoc", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--weeds", nargs="*", default=[], metavar="NAME=FOLDER", help="more plants neither model knows")
    args = ap.parse_args()
    models = {v: (ROOT / f"agribot_multicrop_{v}.onnx") for v in ("v1", "v4")}
    sides = {v: s.load_model(m) for v, m in models.items()}

    def both(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return tuple(s.probs(models[v], x, sides[v][1], False) for v in ("v1", "v4"))

    labels = sides["v1"][0]
    judge = s.Judge(labels, LIMITS)
    cache = pathlib.Path(args.cache)
    manifest = [r for r in csv.DictReader(open(cache / "manifest.csv")) if r["source"] in s.FIELD_SOURCES
                and r["label"] in labels and r["label"].split("___")[0] in CROPS]
    result = {"veto_at": VETO, "limits": LIMITS, "models": [m.name for m in models.values()], "crops": {}, "weeds": {}}
    for split in ("val", "test"):
        rows = [r for r in manifest if r["split"] == split]
        old, new = both(f.tensors(cache, rows))
        y, src = np.array([labels.index(r["label"]) for r in rows]), [r["source"] for r in rows]
        stop = veto(sides["v4"][0], new)
        result["crops"][split] = {"without": crops_with_veto(labels, judge, old, y, src, np.zeros(len(y), bool)),
                                  "with": crops_with_veto(labels, judge, old, y, src, stop)}
    plantdoc = pathlib.Path(args.plantdoc)
    sets = {"unseen_plantdoc": [plantdoc / a / d for a in ("train", "test") for d in t.UNSEEN_PLANTDOC]}
    sets |= {n: [pathlib.Path(d)] for n, _, d in (w.partition("=") for w in args.weeds)}
    for name, folders in sets.items():
        paths = [q for d in folders for q in sorted(d.rglob("*")) if q.suffix.lower() in PHOTOS]
        parts = [both(s.raw_tensors(paths[i:i + 256])) for i in range(0, len(paths), 256)]
        old, new = (np.concatenate(p) for p in zip(*parts))
        result["weeds"][name] = {"without": weeds_named(judge, old, np.zeros(len(old), bool)),
                                 "with": weeds_named(judge, old, veto(sides["v4"][0], new))}
    pathlib.Path(args.out).write_text(json.dumps(result, indent=1) + "\n")

    for split, sides_ in result["crops"].items():
        for when, table in sides_.items():
            for crop, c in table.items():
                print(f"{split:<5}{when:<9}{crop:<10}{c['right']}/{c['committed']} right, wilson {c['wilson_low']:.3f}, "
                      f"false alarms {c['false_alarm']}, missed {c['missed_disease']}, wrong {c['wrong_disease']}")
    for name, w in result["weeds"].items():
        print(f"{name}: {w['without']['given_a_disease_name']} -> {w['with']['given_a_disease_name']} disease names "
              f"on {w['with']['photos']} photos")


if __name__ == "__main__":
    main()
