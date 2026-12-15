"""Add the Indian crop sets (india_sets.py) to an existing training cache.

    python model/multicrop/build_india.py --root DOWNLOADS --cache CACHE

Reads CACHE/manifest_base.csv (the cache build_dataset.py made; copied there from manifest.csv on the first run),
resizes every new photo into CACHE and writes CACHE/manifest.csv = base rows + new rows.

Public sets are full of copies: the same photo twice, a photo filed under two diseases, rotated and flipped copies,
and Roboflow exports with three edited copies of each photo. So before splitting:
- a photo filed under two different labels is dropped (we can't know which is right);
- exact copies under the same label are kept once;
- photos that are the same picture turned or flipped, and Roboflow copies of one photo, form one group, and a group
  goes to one split, so a test photo never has a twin in train.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import pathlib
import re
import shutil
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import india_sets as s  # noqa: E402
from build_dataset import SHORT_SIDE, bucket  # noqa: E402

EXT = (".jpg", ".jpeg", ".png", ".jfif", ".webp", ".bmp")
_RF = re.compile(r"(_(jpe?g|png|jfif))?\.rf\.[0-9a-f]+$", re.I)


def find(base: pathlib.Path, folder: str) -> list[pathlib.Path]:
    """Images under every directory below `base` named `folder` (any case), recursively."""
    want = folder.lower()
    dirs = [d for d in [base, *base.rglob("*")] if d.is_dir() and d.name.lower() == want and ".git" not in d.parts]
    files = {p for d in dirs for p in d.rglob("*") if p.is_file() and p.suffix.lower() in EXT}
    return sorted(files)


def plan(root: pathlib.Path) -> list[tuple[pathlib.Path, str, s.Source]]:
    rows = []
    for src in s.SOURCES:
        base = root / src.base
        if not base.is_dir():
            raise SystemExit(f"missing {base}")
        for folder, disease in src.folders.items():
            files = [p for p in find(base, folder) if not src.only_prefix or p.name.startswith(src.only_prefix)]
            if not files:
                raise SystemExit(f"{src.name}: no photos in {folder!r}")
            rows += [(p, f"{src.crop}___{disease}", src) for p in files]
    return rows


def dihedral_key(img: Image.Image) -> str:
    """Same for a photo and its turned or flipped copies (difference hash, smallest of the 8 orientations)."""
    # Resize in float: 8-bit rounding between PIL's two passes would give a turned copy a different key.
    g = np.asarray(img.convert("L").convert("F").resize((9, 9), Image.BILINEAR), dtype=np.float32)
    keys = []
    for k in range(4):
        for m in (g, g.T):
            r = np.rot90(m, k)
            keys.append(np.packbits((r[:, 1:] > r[:, :-1]).ravel()).tobytes().hex())
    return min(keys)


def resize(job: tuple[str, str]) -> tuple[str, str, str] | None:
    src, dst = job
    try:
        raw = pathlib.Path(src).read_bytes()
        img = Image.open(src)
        img.draft("RGB", (SHORT_SIDE * 2, SHORT_SIDE * 2))
        img = ImageOps.exif_transpose(img).convert("RGB")
        w, h = img.size
        sc = SHORT_SIDE / min(w, h)
        if sc < 1:
            img = img.resize((round(w * sc), round(h * sc)), Image.BILINEAR)
        if not pathlib.Path(dst).exists():
            img.save(dst, "JPEG", quality=92)
        return dst, hashlib.sha1(raw).hexdigest(), dihedral_key(img)
    except Exception as exc:  # a broken file in a public set is skipped, not fatal
        print(f"skip {src}: {exc}", file=sys.stderr)
        return None


class Groups:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def join(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def split_rows(rows, done):
    """-> [(cache name, label, source, split)] after the copy rules in the module docstring."""
    labels_of = defaultdict(set)
    for (_, label, _), d in zip(rows, done, strict=True):
        if d:
            labels_of[d[1]].add(label)
    seen, kept = set(), []
    for (p, label, src), d in zip(rows, done, strict=True):
        if not d or len(labels_of[d[1]]) > 1 or d[1] in seen:
            continue
        seen.add(d[1])
        kept.append((p, label, src, d))
    g = Groups()
    for p, label, src, (dst, sha, key) in kept:
        g.join("k" + key, "f" + sha)
        g.join("r" + src.name + "/" + _RF.sub("", p.stem), "f" + sha)
    out, per = [], defaultdict(int)
    for p, label, src, (dst, sha, key) in sorted(kept, key=lambda r: bucket(r[3][1])):
        b = bucket(g.find("f" + sha))
        split = src.split or ("train" if b < 0.70 else "val" if b < 0.85 else "test")
        if split == "train":
            per[(src.name, label)] += 1
            if per[(src.name, label)] > s.TRAIN_CAP:
                continue
        out.append((pathlib.Path(dst).name, label, src.name, split))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--cache", required=True)
    args = ap.parse_args()
    cache = pathlib.Path(args.cache)
    base = cache / "manifest_base.csv"
    if not base.exists():
        shutil.copy(cache / "manifest.csv", base)
    rows = plan(pathlib.Path(args.root))
    jobs = [(str(p), str(cache / (hashlib.sha1(str(p).encode()).hexdigest() + ".jpg"))) for p, *_ in rows]
    with ProcessPoolExecutor() as pool:
        done = list(pool.map(resize, jobs, chunksize=16))
    new = split_rows(rows, done)
    with open(base) as f:
        old = [r for r in csv.reader(f)]
    with open(cache / "manifest.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerows(old)
        w.writerows(new)
    print(f"{len(new)} new rows from {len(rows)} files ({sum(d is None for d in done)} unreadable)")


if __name__ == "__main__":
    main()
