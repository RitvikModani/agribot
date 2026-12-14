"""Fine-tune MobileNetV3-Large (ImageNet weights) on the multicrop cache. CPU is enough (about an hour, 4 cores).

    KERAS_BACKEND=torch python model/multicrop/train.py --cache CACHE --out OUTDIR

Phase 1 trains the new head on a frozen backbone; phase 2 unfreezes the top of the backbone (BatchNorm stays
frozen). Field photos (PlantDoc, chilli, cotton, groundnut) count 3x a PlantVillage photo: the rover sees fields.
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
import keras  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402
from torchvision.transforms import v2 as T  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import taxonomy as t  # noqa: E402

SIZE = 224
FIELD_WEIGHT = 3.0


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


def sample_weights(rows: list[dict]) -> np.ndarray:
    y = np.array([t.LABELS.index(r["label"]) for r in rows])
    counts = np.bincount(y, minlength=len(t.LABELS)).astype(float)
    w = 1.0 / np.sqrt(np.maximum(counts[y], 1))
    w *= np.array([FIELD_WEIGHT if r["source"] != "plantvillage" else 1.0 for r in rows])
    return (w / w.mean()).astype(np.float32)


def build() -> tuple[keras.Model, keras.Model]:
    base = keras.applications.MobileNetV3Large(input_shape=(SIZE, SIZE, 3), include_top=False, weights="imagenet",
                                               pooling="avg", include_preprocessing=True)
    x = keras.layers.Dropout(0.3)(base.output)
    out = keras.layers.Dense(len(t.LABELS), name="logits")(x)  # logits: softmax and temperature live at inference
    return keras.Model(base.input, out), base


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
    args = ap.parse_args()
    torch.set_num_threads(4)
    keras.utils.set_random_seed(7)
    cache, out = pathlib.Path(args.cache), pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(open(cache / "manifest.csv")))
    train_rows = [r for r in rows if r["split"] == "train"]
    val_rows = [r for r in rows if r["split"] == "val"]
    train = loader(Folder(cache, train_rows, True, sample_weights(train_rows)), True)
    val = loader(Folder(cache, val_rows, False), False, 64)
    model, base = build()
    loss = keras.losses.SparseCategoricalCrossentropy(from_logits=True)
    log = []

    base.trainable = False
    model.compile(keras.optimizers.AdamW(1e-3, weight_decay=1e-4), loss, metrics=["accuracy"])
    t0 = time.time()
    h = model.fit(train, validation_data=val, epochs=args.head_epochs, verbose=2)
    log.append({"phase": "head", "history": h.history, "minutes": (time.time() - t0) / 60})

    base.trainable = True
    cut = int(len(base.layers) * args.unfreeze_from)
    for i, layer in enumerate(base.layers):
        layer.trainable = i >= cut and not isinstance(layer, keras.layers.BatchNormalization)
    steps = args.tune_epochs * len(train)
    lr = keras.optimizers.schedules.CosineDecay(2e-4, steps, alpha=0.05)
    model.compile(keras.optimizers.AdamW(lr, weight_decay=1e-4), loss, metrics=["accuracy"])
    best = keras.callbacks.ModelCheckpoint(str(out / "best.keras"), monitor="val_accuracy", save_best_only=True)
    t0 = time.time()
    h = model.fit(train, validation_data=val, epochs=args.tune_epochs, verbose=2, callbacks=[best])
    log.append({"phase": "tune", "history": h.history, "minutes": (time.time() - t0) / 60, "frozen_layers": cut,
                "backbone_layers": len(base.layers)})
    model.save(out / "last.keras")
    (out / "train_log.json").write_text(json.dumps(log, indent=1, default=float))
    (out / "labels.json").write_text(json.dumps(list(t.LABELS), indent=1))


if __name__ == "__main__":
    main()
