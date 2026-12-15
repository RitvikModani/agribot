"""Can a crop that fails the bar earn its disease names from new field photos? Tested on collections it never saw.

    python model/multicrop/unseen_eval.py --root ROOT --work WORK --out model/multicrop/results/unseen_round5.json

For each crop: freeze the all-India model (v4), train a small last layer on the new photos, and score it with
safety_eval's own rules (Judge, fit_thresholds, crop_table, passes_bar). Two tests, same bar on both:

  held out   photos from the same collections, split by bursts of neighbouring shots. The bar as written.
  unseen     a whole collection the last layer never trained on: other farms, other cameras, other people.

The second test is extra. It can only keep a crop off the list, never put one on. It exists because the first one is
far too kind: tomato gets 9 in 10 right on its own collection and fewer than half right on other people's photos.

Every photo in an unseen collection counts, including diseases the layer was never taught: naming those is wrong.
--work holds the v4 features (f_v4_<set>.npz), so a second run takes a minute. Needs torch, and onnx the first time.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import re

import numpy as np
import safety_eval as s
from field_sets import SETS, UNNAMED_SICK, FieldSet

MODEL = s.HERE.parent / "agribot_multicrop_v4.onnx"
OTHER = s.t.OTHER
# PlantDoc leaves the head learns as "not this crop", so it can say wrong_crop. The unseen weeds stay out of it.
OTHER_LEAVES = ("Apple Scab Leaf", "Apple leaf", "Apple rust leaf", "Cherry leaf", "Peach leaf", "grape leaf",
                "grape leaf black rot", "Soyabean leaf", "Bell_pepper leaf", "Bell_pepper leaf spot")
L2 = (3e-4, 1e-3, 3e-3, 1e-2, 3e-2)
BURST = 20  # photo numbers this close are treated as shots of the same plant


# ---- features -------------------------------------------------------------------------------------------------------
def feature_session(work: pathlib.Path):
    """v4 with the input of its last layer as the only output (960 numbers per photo)."""
    import onnxruntime as ort
    path = work / "v4_features.onnx"
    if not path.exists():
        import onnx
        g = onnx.load(str(MODEL))
        last = [n for n in g.graph.node if n.op_type == "MatMul"][-1].input[0]
        del g.graph.output[:]
        g.graph.output.append(onnx.helper.make_tensor_value_info(last, onnx.TensorProto.FLOAT, [None, 960]))
        onnx.save(g, str(path))
    return ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])


def features(root: pathlib.Path, work: pathlib.Path, name: str) -> dict:
    """{f: features, m: features of the mirrored photo, p: "set/folder/file"}, computed once per collection."""
    cached = work / f"f_v4_{name}.npz"
    if not cached.exists():
        paths = sorted(q for q in (root / name).rglob("*") if q.suffix.lower() in (".jpg", ".jpeg", ".png"))
        run = feature_session(work)
        key, f, m = run.get_inputs()[0].name, [], []
        for i in range(0, len(paths), 64):
            x = s.raw_tensors(paths[i:i + 64])
            f.append(run.run(None, {key: x})[0])
            m.append(run.run(None, {key: x[:, :, ::-1].copy()})[0])
        np.savez(cached, f=np.concatenate(f), m=np.concatenate(m),
                 p=[f"{name}/{q.relative_to(root / name).as_posix()}" for q in paths])
    d = np.load(cached)
    return {"f": d["f"], "m": d["m"], "p": [str(p) for p in d["p"]]}


def read(root: pathlib.Path, work: pathlib.Path, fs: FieldSet) -> dict:
    d = features(root, work, fs.name)
    folder = [p.split("/", 1)[1].rsplit("/", 1)[0] for p in d["p"]]
    keep = [i for i, k in enumerate(folder) if k in fs.folders and "__" not in d["p"][i].rsplit("/", 1)[1]]
    return {"set": fs, "f": d["f"][keep], "m": d["m"][keep], "p": [d["p"][i] for i in keep],
            "y": [f"{fs.crop}___{fs.folders[folder[i]]}" for i in keep]}


# ---- splits ---------------------------------------------------------------------------------------------------------
def burst(path: str) -> str:
    """Photos of one folder taken within ten minutes, or numbered within the same 20, are one burst."""
    folder, _, name = path.rpartition("/")
    stem = pathlib.PurePosixPath(name).stem
    stamp = re.search(r"(20\d{6})_?(\d{4})", stem)
    if stamp:
        return f"{folder}/{stamp[1]}{stamp[2][:3]}"
    number = re.search(r"\d+", stem)
    return f"{folder}/{int(number[0]) // BURST}" if number else f"{folder}/{stem}"


def split_of(path: str) -> str:
    u = int(hashlib.sha1(burst(path).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "train" if u < 0.70 else "val" if u < 0.85 else "test"


# ---- the last layer -------------------------------------------------------------------------------------------------
def fit(x: np.ndarray, y: np.ndarray, k: int, l2: float) -> tuple[np.ndarray, np.ndarray]:
    import torch
    torch.manual_seed(7)
    mean, sd = x.mean(0), x.std(0) + 1e-3
    xt, yt = torch.tensor((x - mean) / sd), torch.tensor(y)
    weight = torch.tensor(np.sqrt(len(y) / (k * np.maximum(np.bincount(y, minlength=k), 1))), dtype=torch.float32)
    w, b = torch.zeros(x.shape[1], k, requires_grad=True), torch.zeros(k, requires_grad=True)
    opt = torch.optim.LBFGS([w, b], max_iter=300, line_search_fn="strong_wolfe")

    def step():
        opt.zero_grad()
        loss = torch.nn.functional.cross_entropy(xt @ w + b, yt, weight=weight) + l2 * (w ** 2).sum()
        loss.backward()
        return loss
    opt.step(step)
    w, b = w.detach().numpy(), b.detach().numpy()
    return w / sd[:, None], b - (mean / sd) @ w


def nll(z: np.ndarray, y: np.ndarray) -> float:
    return float(-np.log(s.f.softmax(z)[np.arange(len(y)), y] + 1e-12).mean())


class Head:
    """Trained on the train bursts; strength, temperature and confidence limit all picked on the val bursts."""

    def __init__(self, teach: list[dict], other: np.ndarray) -> None:
        self.labels = sorted({lab for c in teach for lab in c["y"]}) + [OTHER]
        part = {w: [(c["f"][i], c["m"][i], c["y"][i]) for c in teach for i, p in enumerate(c["p"])
                    if split_of(p) == w] for w in ("train", "val")}
        x = np.concatenate([np.stack([a for a, _, _ in part["train"]]), np.stack([m for _, m, _ in part["train"]]), other])
        y = np.array([self.labels.index(lab) for _, _, lab in part["train"]] * 2 + [len(self.labels) - 1] * len(other))
        xv, yv = np.stack([a for a, _, _ in part["val"]]), np.array([self.labels.index(lab) for *_, lab in part["val"]])
        best = None
        for l2 in L2:
            w, b = fit(x, y, len(self.labels), l2)
            z = xv @ w + b
            temp = min(np.exp(np.linspace(math.log(0.3), math.log(5), 120)), key=lambda t: nll(z / t, yv))
            if best is None or nll(z / temp, yv) < best[0]:
                best = (nll(z / temp, yv), w / temp, b / temp)
        _, self.w, self.b = best
        crop = self.labels[0].split("___")[0]
        self.limit = s.fit_thresholds(self.labels, self.probs(xv), yv)[crop]

    def probs(self, f: np.ndarray) -> np.ndarray:
        return s.f.softmax(f @ self.w + self.b)


# ---- scoring --------------------------------------------------------------------------------------------------------
def by_burst(named: list[bool], right: list[bool], paths: list[str]) -> dict:
    """One vote per burst, so fifty shots of one bush don't count as fifty plants."""
    groups: dict[str, list[bool]] = {}
    for n, r, p in zip(named, right, paths):
        if n:
            groups.setdefault(burst(p), []).append(r)
    votes = sum(sum(g) / len(g) for g in groups.values())
    return {"bursts": len(groups), "wilson_low": s.wilson_low(votes, len(groups))}


def score(head: Head, f: np.ndarray, y: list[str], paths: list[str]) -> dict:
    labels = head.labels + sorted(set(y) - set(head.labels))  # a disease never taught gets a column of zeros
    p = np.pad(head.probs(f), ((0, 0), (0, len(labels) - len(head.labels))))
    judge, want = s.Judge(labels, head.limit), np.array([labels.index(lab) for lab in y])
    table, by_label, _ = s.crop_table(labels, judge, p, want, ["" for _ in y])
    [c] = table.values()
    said = [judge(row, y[0].split("___")[0]) for row in p]
    named = [r is None for _, _, r in said]
    right = [n and i == w for n, (i, _, _), w in zip(named, said, want)]
    short = {lab.split("___")[1]: {"n": v["n"], "right": v["right"], "unsure": v["sent_to_person"],
                                   "wrong": {k.split("___")[1]: n for k, n in v["wrong"].items()}}
             for lab, v in sorted(by_label.items())}
    keys = ("n", "healthy", "diseased", "committed", "right", "wilson_low", "passes_bar", "false_alarm",
            "missed_disease", "wrong_disease")
    return {k: c[k] for k in keys} | {"one_vote_per_burst": by_burst(named, right, paths), "by_label": short}


def verdict(held_out: dict, unseen: dict[str, dict]) -> dict:
    """Both tests, same bar. A collection with too few named photos can't pass anything, but doesn't fail the crop."""
    big = [u for u in unseen.values() if u["committed"] >= s.BAR_MIN_COMMITTED]
    return {"held_out": bool(held_out and held_out["passes_bar"]),
            "unseen": bool(big) and all(u["passes_bar"] for u in big)}


def crop_result(crop: str, root: pathlib.Path, work: pathlib.Path, other: np.ndarray) -> dict:
    data = [read(root, work, fs) for fs in SETS if fs.crop == crop]
    teach = [c for c in data if c["set"].use == "teach"]
    unseen = {}
    for c in data:
        if c["set"].kind != "field":
            continue
        rest = [x for x in teach if x is not c]
        if not rest or len({lab for x in rest for lab in x["y"]} & set(c["y"])) < 1:
            continue
        head = Head(rest, other)
        unseen[c["set"].name] = {"taught_on": [x["set"].name for x in rest], "limit": head.limit,
                                 **score(head, c["f"], c["y"], c["p"])}
    head, held = Head(teach, other), [(c["f"][i], lab, p) for c in teach if c["set"].kind == "field"
                                      for i, (lab, p) in enumerate(zip(c["y"], c["p"])) if split_of(p) == "test"]
    own = {"limit": head.limit, **score(head, np.stack([h[0] for h in held]), [h[1] for h in held],
                                        [h[2] for h in held])} if held else {}
    out = {"passes": verdict(own, unseen), "held_out": own, "unseen": unseen}
    if crop in UNNAMED_SICK:
        out["sick_leaves_of_no_named_disease"] = unnamed(head, crop, features(root, work, UNNAMED_SICK[crop][0]))
    return out


def unnamed(head: Head, crop: str, d: dict) -> dict:
    name, folder = UNNAMED_SICK[crop]
    judge, said = s.Judge(head.labels, head.limit), {}
    for row in head.probs(d["f"][[i for i, p in enumerate(d["p"]) if p.split("/")[1] == folder]]):
        i, _, reason = judge(row, crop)
        key = "unsure" if reason else head.labels[i].split("___")[1]
        said[key] = said.get(key, 0) + 1
    return {"set": name, "n": sum(said.values()), "said": said}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="one folder per collection (field_sets.py)")
    ap.add_argument("--work", required=True, help="where features are kept between runs")
    ap.add_argument("--out", required=True)
    ap.add_argument("--crops", nargs="*", default=sorted({fs.crop for fs in SETS}))
    args = ap.parse_args()
    root, work = pathlib.Path(args.root), pathlib.Path(args.work)
    pd = features(root, work, "plantdoc")
    other = pd["f"][[i for i, p in enumerate(pd["p"]) if p.split("/")[1] == "train" and p.split("/")[2] in OTHER_LEAVES]]
    out = {"model": MODEL.name, "bar": {"named": s.BAR_MIN_COMMITTED, "wilson_low": s.BAR_WILSON_LOW}, "crops": {}}
    for crop in args.crops:
        r = out["crops"][crop] = crop_result(crop, root, work, other)
        print(f"{crop}: held out {'PASS' if r['passes']['held_out'] else 'no'}, "
              f"unseen {'PASS' if r['passes']['unseen'] else 'no'}", flush=True)
        for name, c in ([("held out", r["held_out"])] if r["held_out"] else []) + list(r["unseen"].items()):
            print(f"   {name:<18}{c['right']}/{c['committed']} right of named ({c['n']} photos), wilson "
                  f"{c['wilson_low']:.3f} {'PASS' if c['passes_bar'] else 'no':<5} per burst "
                  f"{c['one_vote_per_burst']['wilson_low']:.3f} of {c['one_vote_per_burst']['bursts']}, false alarms "
                  f"{c['false_alarm']}/{c['healthy']}, sick called healthy {c['missed_disease']}/{c['diseased']}")
        if "sick_leaves_of_no_named_disease" in r:
            print("   sick, disease not named:", r["sick_leaves_of_no_named_disease"])
    pathlib.Path(args.out).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
