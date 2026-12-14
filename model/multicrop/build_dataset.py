"""Collect the open datasets into one resized cache + manifest for training and evaluation.

    python model/multicrop/build_dataset.py --plantvillage PV/raw/color --plantdoc PLANTDOC \
        --chilli CHILLI/chillies --cotton COTTON/Datasets --groundnut GROUNDNUT/image_plant --out CACHE

Writes CACHE/<sha1>.jpg (short side 288) and CACHE/manifest.csv: path,label,source,split.
Splits: train / val (calibration and threshold) / test (reported). PlantDoc's own test split is the field benchmark.
Images are never committed to the repo; see model/multicrop/DATA.md for sources and licences.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

from PIL import Image, ImageOps

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import taxonomy as t  # noqa: E402

SHORT_SIDE = 288
PV_TRAIN_CAP = 700  # PlantVillage is near-duplicate leaves on one table; more of it adds lab bias, not knowledge
PV_HOLDOUT_CAP = 120
OTHER_PV_TRAIN_CAP = 100  # per folder: 14 folders of "Other", one class
OTHER_PV_HOLDOUT = 20
EXT = (".jpg", ".jpeg", ".png")


def bucket(name: str) -> float:
    """Stable 0..1 from a file name: the same file always lands in the same split."""
    return int(hashlib.sha1(name.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def images(folder: pathlib.Path) -> list[pathlib.Path]:
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in EXT) if folder.is_dir() else []


def plan(args: argparse.Namespace) -> list[tuple[pathlib.Path, str, str, str]]:
    rows: list[tuple[pathlib.Path, str, str, str]] = []
    pv = pathlib.Path(args.plantvillage)
    for folder, label in t.PLANTVILLAGE.items():
        files = sorted(images(pv / folder), key=lambda p: bucket(p.name))
        train = [p for p in files if bucket(p.name) < 0.85][:PV_TRAIN_CAP]
        held = [p for p in files if bucket(p.name) >= 0.85][:PV_HOLDOUT_CAP]
        rows += [(p, label, "plantvillage", "train") for p in train]
        rows += [(p, label, "plantvillage", "lab_test") for p in held]
    for folder in t.OTHER_PLANTVILLAGE:
        files = sorted(images(pv / folder), key=lambda p: bucket(p.name))
        rows += [(p, t.OTHER, "plantvillage", "train") for p in files if bucket(p.name) < 0.85][:OTHER_PV_TRAIN_CAP]
        rows += [(p, t.OTHER, "plantvillage", "lab_test") for p in files if bucket(p.name) >= 0.85][:OTHER_PV_HOLDOUT]
    pd = pathlib.Path(args.plantdoc)
    for folder in t.OTHER_PLANTDOC:
        for p in images(pd / "train" / folder):
            rows.append((p, t.OTHER, "plantdoc", "val" if bucket(p.name) < 0.15 else "train"))
        rows += [(p, t.OTHER, "plantdoc", "test") for p in images(pd / "test" / folder)]
    for folder, label in t.PLANTDOC.items():
        for p in images(pd / "train" / folder):
            rows.append((p, label, "plantdoc", "val" if bucket(p.name) < 0.15 else "train"))
        rows += [(p, label, "plantdoc", "test") for p in images(pd / "test" / folder)]
    ch = pathlib.Path(args.chilli)
    for folder, label in t.CHILLI.items():
        for p in images(ch / folder / "images"):
            b = bucket(p.name)
            rows.append((p, label, "chilli", "train" if b < 0.70 else "val" if b < 0.85 else "test"))
    co = pathlib.Path(args.cotton)
    for folder, label in t.COTTON.items():
        for p in images(co / "train" / folder):
            rows.append((p, label, "cotton", "val" if bucket(p.name) < 0.15 else "train"))
        rows += [(p, label, "cotton", "test") for p in images(co / "val" / folder) + images(co / "test" / folder)]
    gn = pathlib.Path(args.groundnut)
    for folder, label in t.GROUNDNUT.items():
        for split in ("train", "val", "test"):
            rows += [(p, label, "groundnut", split) for p in images(gn / split / folder)]
    return rows


def resize(job: tuple[str, str]) -> str | None:
    src, dst = job
    if pathlib.Path(dst).exists():
        return dst
    try:
        img = Image.open(src)
        img.draft("RGB", (SHORT_SIDE * 2, SHORT_SIDE * 2))  # JPEG decodes straight to a smaller scale: much faster
        img = ImageOps.exif_transpose(img).convert("RGB")
        w, h = img.size
        s = SHORT_SIDE / min(w, h)
        if s < 1:
            img = img.resize((round(w * s), round(h * s)), Image.BILINEAR)
        img.save(dst, "JPEG", quality=92)
        return dst
    except Exception as exc:  # a broken file in a public set is skipped, not fatal
        print(f"skip {src}: {exc}", file=sys.stderr)
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    for name in ("plantvillage", "plantdoc", "chilli", "cotton", "groundnut", "out"):
        ap.add_argument(f"--{name}", required=True)
    args = ap.parse_args()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = plan(args)
    jobs = [(str(p), str(out / (hashlib.sha1(str(p).encode()).hexdigest() + ".jpg"))) for p, *_ in rows]
    with ProcessPoolExecutor() as pool:
        done = list(pool.map(resize, jobs, chunksize=32))
    with open(out / "manifest.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["path", "label", "source", "split"])
        for (src, label, source, split), dst in zip(rows, done):
            if dst:
                w.writerow([pathlib.Path(dst).name, label, source, split])
    print(f"{sum(d is not None for d in done)} of {len(rows)} images cached in {out}")


if __name__ == "__main__":
    main()
