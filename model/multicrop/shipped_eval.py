"""What the app tells a farmer today, on photos no model version trained on. Round 5 (docs/SAFETY.md).

    python model/multicrop/shipped_eval.py --root ROOT --out model/multicrop/results/shipped_tea_off.json

shipped_round5.json is the run before "healthy" was switched off on tea; shipped_tea_off.json is the run after.

Runs the server's own code from photo to verdict (preprocess, build_classifier, capture_verdict) with the default
settings and the season's crop set. Two questions:

  digigreen   434 photos farmers sent in (the crops that name diseases, out of 989), mostly India, each with an
              expert's diagnosis (CC BY 4.0). Mostly whole plants, not single leaves, so closer to a rover's view than
              the close-ups every model here learned from.
  healthy     how often is a sick leaf called healthy? "Healthy" needs no proven crop, so this is the one answer the
              app gives for crops that fail the bar. Asked twice: with the season's crop set, as in a field, and
              without it, when the model has to guess the crop too.
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).parent
REPO = HERE.parent.parent
sys.path.insert(0, str(REPO / "api"))
from app.config import Settings  # noqa: E402
from app.main import build_classifier  # noqa: E402
from app.preprocess import decode_small, leaf_fraction, to_tensor  # noqa: E402
from app.safety import capture_verdict  # noqa: E402

# DigiGreen folder -> season crop, and which of our labels an expert's words match. Anything else we say is wrong.
CROPS = {
    "Chilli": ("Chilli", {"Leaf Curl Virus": "Leaf_curl_(mites_thrips)", "Mites": "Leaf_curl_(mites_thrips)",
                          "Thrips": "Leaf_curl_(mites_thrips)", "Nitrogen Deficiency": "Nutrient_deficiency"}),
    "Groundnut": ("Groundnut", {"Leaf Spot": ("Leaf_spot_(early_and_late)", "Alternaria_leaf_spot")}),
    "Cotton": ("Cotton", {}),  # the label is only "Diseased": right on any sick plant
    "Brinjal": ("Brinjal", {"Mites": "Mite_damage_(pest)", "Wilt": "Wilt"}),
    "Banana": ("Banana", {"Sigatoka Leaf Spot": "Sigatoka", "Panama Wilt": "Fusarium_wilt",
                          "Banana Weevil": "Insect_pest_damage", "Banana Aphid": "Insect_pest_damage"}),
    "Bean": ("Bean", {}),
    "Cabbage": ("Cabbage_cauliflower", {"Black Rot": "Black_rot", "Downy Mildew": "Downy_mildew",
                                        "Aphids": "Aphids_(pest)"}),
    "Cauliflower": ("Cabbage_cauliflower", {"Black Rot": "Black_rot", "Downy Mildew": "Downy_mildew"}),
    "Papaya": ("Papaya", {"Anthracnose": "Anthracnose", "Papaya Ring Spot Virus": "Ring_spot_virus"}),
    "Rice": ("Rice", {"Blast": "Blast", "Brown Spot": "Brown_spot", "Stem Borer": "Dead_heart_(stem_borer)"}),
    "Paddy": ("Rice", {"Blast": "Blast", "Brown Spot": "Brown_spot", "Stem Borer": "Dead_heart_(stem_borer)"}),
    "Wheat": ("Wheat", {"Stripe Rust": "Yellow_rust", "Loose Smut": "Loose_smut"}),
    "Cucumber": ("Cucumber", {"Powdery Mildew": "Powdery_mildew", "Downy Mildew": "Downy_mildew"}),
}
# collection -> (season crop, folder holding healthy leaves); every other folder is a sick leaf.
HEALTHY = {
    "tea_nilgiris": ("Tea", "Healthy"), "tea_china": ("Tea", "Healthy"), "tea_field": ("Tea", "Healthy_Leaf"),
    "tomato_plantcity": ("Tomato", "tomato_healthy_leaf"), "tomato_slif": ("Tomato", "Healthy"),
    "potato_java": ("Potato", "Healthy"), "potato_peru": ("Potato", "Health"),
    "maize_mahindi": ("Corn_(maize)", "Healthy Maize"), "mango_kruthi/Diseased-Anthracnose": ("Mango", None),
}


def right(said: str, expert: str, words: dict) -> bool:
    """Did our label match any of the problems the expert listed (folder names join them with "_ ")?"""
    if said == "Diseased":
        return True
    match = [words.get(e, ()) for e in expert.split("_ ")]
    return any(said == m or (isinstance(m, tuple) and said in m) for m in match)


def server():
    s = Settings()
    s = dataclasses.replace(s, model_path=str(REPO / s.model_path),
                            crop_models=tuple((str(REPO / p), v, c) for p, v, c in s.crop_models))
    route = build_classifier(s).route

    def ask(path: pathlib.Path, crop: str | None) -> str:
        """The disease (or "healthy") the app would show, or "unsure"."""
        img = decode_small(path.read_bytes(), s.min_side)
        v = capture_verdict(route(to_tensor(img), crop)[0], leaf_fraction(img), s, crop)
        return v.label.split("___")[-1] if v.verdict == "confident" else "unsure"
    return ask


def digigreen(ask, root: pathlib.Path) -> dict:
    out = {}
    for folder, (crop, words) in CROPS.items():
        c = out.setdefault(crop, collections.Counter())
        for d in sorted((root / "digigreen" / folder).iterdir()):
            for p in sorted(d.glob("*.jpg")):
                said, sick = ask(p, crop), d.name != "Healthy"
                c["photos"] += 1
                c["sick" if sick else "healthy"] += 1
                if said == "unsure":
                    c["unsure"] += 1
                elif said == "healthy":
                    c["sick_called_healthy" if sick else "healthy_called_healthy"] += 1
                else:
                    c["named"] += 1
                    c["named_right" if sick and right(said, d.name, words) else
                      "named_wrong" if sick else "healthy_given_a_disease"] += 1
    return {k: dict(v) for k, v in out.items()}


def healthy(ask, root: pathlib.Path) -> dict:
    out = {}
    for name, (crop, fine) in HEALTHY.items():
        c = collections.Counter()
        for p in sorted((root / name).rglob("*.jpg")):
            if fine is None or p.relative_to(root / name).parts[0] != fine:
                c["sick"] += 1
                c["called_healthy"] += ask(p, crop) == "healthy"
                c["called_healthy_crop_not_set"] += ask(p, None) == "healthy"
        out[name] = {"crop": crop, **c}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    ask, root = server(), pathlib.Path(args.root)
    result = {"settings": "defaults", "digigreen": digigreen(ask, root), "sick_leaves_called_healthy": healthy(ask, root)}
    pathlib.Path(args.out).write_text(json.dumps(result, indent=1) + "\n")
    for crop, c in result["digigreen"].items():
        print(f"{crop:<20}", c)
    for name, c in result["sick_leaves_called_healthy"].items():
        print(f"{name:<34}{c['called_healthy']}/{c['sick']} sick leaves called healthy, "
              f"{c['called_healthy_crop_not_set']} with no crop set ({c['crop']})")


if __name__ == "__main__":
    main()
