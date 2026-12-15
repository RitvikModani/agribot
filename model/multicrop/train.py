"""Fine-tune MobileNetV3-Large (ImageNet weights) on the multicrop cache. CPU is enough (about an hour, 4 cores).

    KERAS_BACKEND=torch python model/multicrop/train.py --cache CACHE --out OUTDIR

With --init OLD.keras the backbone starts from an earlier AgriBot model instead of ImageNet (the label list grew).
Phase 1 trains the new head on a frozen backbone; phase 2 unfreezes the top of the backbone (BatchNorm stays
frozen). Field photos count 3x a lab photo (PlantVillage, or picked leaves on a sheet): the rover sees fields.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import pathlib
import sys
import time

os.environ.setdefault("KERAS_BACKEND", "torch")
import keras  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402
from torchvision.transforms import v2 as T  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import india_sets  # noqa: E402
import taxonomy as t  # noqa: E402

SIZE = 224
FIELD_WEIGHT = 3.0
# Photos of leaves picked and laid on a sheet look like PlantVillage, not like a field: no field bonus for them.
LAB_SOURCES = frozenset({"plantvillage"} | {s.name for s in india_sets.SOURCES if s.kind == "lab"})


class FieldConditions:
    """What a rover camera does to a leaf that a lab photo never shows: sun glare, shade from the canopy, dust on the
    lens, motion blur from a moving rover, heavy JPEG compression and a low-resolution sensor. Each happens on its own
    with probability p, so most training frames get one or two of them."""

    def __init__(self, p: float = 0.25) -> None:
        self.p = p
        self._pid, self._rng = None, None

    def rng(self) -> np.random.Generator:
        # DataLoader workers are forked copies: give each its own stream, or they all draw the same "random" glare.
        if self._pid != os.getpid():
            self._pid, self._rng = os.getpid(), np.random.default_rng()
        return self._rng

    def __call__(self, img: Image.Image) -> Image.Image:
        r = self.rng()
        a = np.asarray(img, dtype=np.float32)
        h, w = a.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        if r.random() < self.p:  # glare: a bright, washed-out blob
            cy, cx, rad = r.uniform(0, h), r.uniform(0, w), r.uniform(0.15, 0.5) * min(h, w)
            g = np.exp(-((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * rad ** 2))[..., None]
            a = a + g * r.uniform(80, 200)
        if r.random() < self.p:  # shade: one side of the frame darker
            ang = r.uniform(0, 2 * np.pi)
            ramp = (np.cos(ang) * xx / w + np.sin(ang) * yy / h)
            ramp = (ramp - ramp.min()) / max(np.ptp(ramp), 1e-6)
            a = a * (r.uniform(0.35, 0.7) + (1 - r.uniform(0.35, 0.7)) * ramp)[..., None]
        if r.random() < self.p:  # dust and sensor noise
            a = a + r.normal(0, r.uniform(4, 14), a.shape)
            n = int(r.uniform(0.0005, 0.004) * h * w)
            ys, xs = r.integers(0, h, n), r.integers(0, w, n)
            a[ys, xs] = r.uniform(120, 220, (n, 1))
        img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        if r.random() < self.p:  # motion blur along the row (5-pixel horizontal smear)
            img = img.filter(ImageFilter.Kernel((5, 5), [1 if i // 5 == 2 else 0 for i in range(25)], scale=5))
        if r.random() < self.p:  # low-resolution sensor
            s = r.uniform(0.3, 0.6)
            small = img.resize((max(16, int(img.width * s)), max(16, int(img.height * s))), Image.BILINEAR)
            img = small.resize(img.size, Image.BILINEAR)
        if r.random() < self.p:  # the ESP32 encodes JPEG hard
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=int(r.integers(20, 60)))
            img = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
        return img


class Folder(torch.utils.data.Dataset):
    def __init__(self, cache: pathlib.Path, rows: list[dict], train: bool, weights: np.ndarray | None = None):
        self.cache, self.rows, self.weights = cache, rows, weights
        self.y = np.array([t.LABELS.index(r["label"]) for r in rows])
        if train:
            self.tf = T.Compose([
                T.RandomResizedCrop(SIZE, scale=(0.3, 1.0), ratio=(0.75, 1.33)),
                T.RandomHorizontalFlip(), T.RandomVerticalFlip(), T.RandomRotation(25),
                T.ColorJitter(0.4, 0.4, 0.4, 0.04),
                T.RandomApply([T.GaussianBlur(5, sigma=(0.1, 2.0))], p=0.3),
                FieldConditions(),
            ])
        else:
            self.tf = T.Compose([T.Resize(SIZE), T.CenterCrop(SIZE)])

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, i: int):
        img = Image.open(self.cache / self.rows[i]["path"]).convert("RGB")
        x = np.asarray(self.tf(img), dtype=np.float32)  # HWC, 0..255: the Keras model rescales itself
        if self.weights is None:
            return x, self.y[i]
        return x, self.y[i], np.float32(self.weights[i])


def sample_weights(rows: list[dict], field_weight: float = FIELD_WEIGHT) -> np.ndarray:
    y = np.array([t.LABELS.index(r["label"]) for r in rows])
    counts = np.bincount(y, minlength=len(t.LABELS)).astype(float)
    w = 1.0 / np.sqrt(np.maximum(counts[y], 1))
    w *= np.array([1.0 if r["source"] in LAB_SOURCES else field_weight for r in rows])
    return (w / w.mean()).astype(np.float32)


def build() -> tuple[keras.Model, keras.Model]:
    base = keras.applications.MobileNetV3Large(input_shape=(SIZE, SIZE, 3), include_top=False, weights="imagenet",
                                               pooling="avg", include_preprocessing=True)
    x = keras.layers.Dropout(0.3)(base.output)
    out = keras.layers.Dense(len(t.LABELS), name="logits")(x)  # logits: softmax and temperature live at inference
    return keras.Model(base.input, out), base


def new_head(old: keras.Model) -> tuple[keras.Model, list]:
    """Keep a trained model's backbone (everything before Dropout and the logits layer) and give it a fresh head
    with one output per label in today's taxonomy. Used when the label list grows."""
    backbone = old.layers[:-2]
    x = keras.layers.Dropout(0.3)(old.layers[-3].output)
    out = keras.layers.Dense(len(t.LABELS), name="logits")(x)
    return keras.Model(old.input, out), backbone


def loader(ds: Folder, shuffle: bool, batch: int = 32) -> torch.utils.data.DataLoader:
    return torch.utils.data.DataLoader(ds, batch_size=batch, shuffle=shuffle, num_workers=3, drop_last=shuffle,
                                       persistent_workers=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--head-epochs", type=int, default=3)
    ap.add_argument("--tune-epochs", type=int, default=7)
    ap.add_argument("--unfreeze-from", type=float, default=0.55, help="fraction of backbone layers kept frozen")
    ap.add_argument("--field-weight", type=float, default=FIELD_WEIGHT, help="how much more a field photo counts")
    ap.add_argument("--resume", help="a .keras checkpoint to keep fine-tuning (skips the head phase)")
    ap.add_argument("--init", help="a .keras model whose backbone starts training (new head, for a new label list)")
    ap.add_argument("--lr", type=float, default=2e-4, help="peak fine-tune learning rate")
    args = ap.parse_args()
    torch.set_num_threads(4)
    keras.utils.set_random_seed(7)
    cache, out = pathlib.Path(args.cache), pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(open(cache / "manifest.csv")))
    train_rows = [r for r in rows if r["split"] == "train"]
    val_rows = [r for r in rows if r["split"] == "val"]
    train = loader(Folder(cache, train_rows, True, sample_weights(train_rows, args.field_weight)), True)
    val = loader(Folder(cache, val_rows, False), False, 64)
    loss = keras.losses.SparseCategoricalCrossentropy(from_logits=True)
    log = []
    if args.resume:
        model = keras.saving.load_model(args.resume, compile=False)
        backbone = model.layers[:-2]  # a saved model is flat: everything before Dropout and the logits layer
        args.head_epochs = 0
    elif args.init:
        model, backbone = new_head(keras.saving.load_model(args.init, compile=False))
    else:
        model, base = build()
        backbone = base.layers

    for layer in backbone:
        layer.trainable = False
    model.compile(keras.optimizers.AdamW(1e-3, weight_decay=1e-4), loss, metrics=["accuracy"])
    t0 = time.time()
    h = model.fit(train, validation_data=val, epochs=args.head_epochs, verbose=2) if args.head_epochs else None
    log.append({"phase": "head", "history": h.history if h else {}, "minutes": (time.time() - t0) / 60})

    cut = int(len(backbone) * args.unfreeze_from)
    for i, layer in enumerate(backbone):
        layer.trainable = i >= cut and not isinstance(layer, keras.layers.BatchNormalization)
    steps = args.tune_epochs * len(train)
    lr = keras.optimizers.schedules.CosineDecay(args.lr, steps, alpha=0.05)
    model.compile(keras.optimizers.AdamW(lr, weight_decay=1e-4), loss, metrics=["accuracy"])
    best = keras.callbacks.ModelCheckpoint(str(out / "best.keras"), monitor="val_accuracy", save_best_only=True)
    # Every epoch too: overall val accuracy is mostly lab photos, so the shipped epoch is picked on field safety later.
    every = keras.callbacks.ModelCheckpoint(str(out / "epoch{epoch:02d}.keras"))
    t0 = time.time()
    h = model.fit(train, validation_data=val, epochs=args.tune_epochs, verbose=2, callbacks=[best, every])
    log.append({"phase": "tune", "history": h.history, "minutes": (time.time() - t0) / 60, "frozen_layers": cut,
                "backbone_layers": len(backbone)})
    model.save(out / "last.keras")
    (out / "train_log.json").write_text(json.dumps(log, indent=1, default=float))
    (out / "labels.json").write_text(json.dumps(list(t.LABELS), indent=1))


if __name__ == "__main__":
    main()
