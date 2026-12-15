"""How often is Gemini right on the crops AgriBot can't speak for? The same held-out photos and bar as safety_eval.py.

    GEMINI_API_KEY=... python model/multicrop/gemini_eval.py --cache CACHE --out gemini_eval.json --dry-run
    GEMINI_API_KEY=... python model/multicrop/gemini_eval.py --cache CACHE --out gemini_eval.json

CACHE is the folder build_dataset.py and build_india.py write (manifest.csv and the photos). The key is read from the
environment and goes nowhere else. --dry-run says how many photos it would send, and needs no key.

Gemini is asked through the API's own code (app.diagnosis), so this scores what a farmer would see: the same prompt,
nothing said about the crop, and the worst finding as the answer. Scoring is strict on purpose:
- Naming another plant is wrong, even with the right disease.
- The disease must match the photo's label or a known other name for it (ALIASES). "Blight" or "leaf spot" alone is
  wrong. Names that matched nothing are listed in the output: read them before trusting a fail.
- "Unclear", no plant, or "diseased" with nothing named is no answer, like a photo our own model sends to a person.

Passing this bar would be evidence, not permission: what a farmer sees changes only through docs/SAFETY.md section 5.
The cached photos are 288 px on the short side, smaller than the rover's, so Gemini may do a little better live.

Every answer is saved as it arrives (OUT.MODEL.answers.jsonl), so a run stopped by the quota carries on where it was.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import pathlib
import re
import sys
import time
from datetime import datetime

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
import safety_eval as se  # noqa: E402  (sets up the api import path)
import taxonomy as t  # noqa: E402
from app.config import Settings  # noqa: E402
from app.diagnosis import DiagnosisError, GeminiDiagnosis  # noqa: E402
from app.fieldmap import plantvillage as pv  # noqa: E402

PLACE = "Telangana, India"
RANK = {"mild": 1, "moderate": 2, "severe": 3}
KINDS = ("right", "wrong_disease", "wrong_plant", "missed_disease", "false_alarm", "no_answer")
GIVE_UP_AFTER = 5  # failures in a row

# Other names for the same problem. Only true synonyms or the cause of exactly that label: a looser name would
# mark a wrong answer right.
ALIASES: dict[str, tuple[str, ...]] = {
    "Tomato___Bacterial_spot": ("xanthomonas",),
    "Tomato___Early_blight": ("alternaria solani",),
    "Tomato___Late_blight": ("phytophthora infestans", "phytophthora blight"),
    "Tomato___Leaf_Mold": ("passalora fulva", "cladosporium fulvum"),
    "Tomato___Septoria_leaf_spot": ("septoria",),
    "Tomato___Spider_mites Two-spotted_spider_mite": ("spider mite", "red spider mite", "mite damage"),
    "Tomato___Target_Spot": ("corynespora",),
    "Tomato___Tomato_Yellow_Leaf_Curl_Virus": ("tylcv", "leaf curl virus", "yellow leaf curl"),
    "Tomato___Tomato_mosaic_virus": ("mosaic virus", "tmv", "tomv"),
    "Potato___Early_blight": ("alternaria solani",),
    "Potato___Late_blight": ("phytophthora infestans", "phytophthora blight"),
    "Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot": ("gray leaf spot", "cercospora leaf spot"),
    "Corn_(maize)___Common_rust_": ("puccinia sorghi",),
    "Corn_(maize)___Northern_Leaf_Blight": ("turcicum leaf blight", "exserohilum turcicum"),
    "Mango___Bacterial_canker": ("bacterial black spot", "bacterial leaf spot", "bacterial spot"),
    "Mango___Cutting_weevil_(pest)": ("leaf cutting weevil", "leaf cutter weevil"),
    "Mango___Die_back": ("dieback",),
    "Mango___Gall_midge_(pest)": ("leaf gall", "gall fly"),
    "Mango___Sooty_mould": ("capnodium",),
    "Tea___Algal_leaf_spot": ("red rust", "cephaleuros"),
    "Tea___Grey_blight": ("pestalotiopsis",),
    "Tea___Helopeltis_(pest)": ("tea mosquito bug", "mosquito bug"),
    "Citrus___Black_spot": ("citrus black spot",),
    "Citrus___Canker": ("citrus canker", "bacterial canker"),
    "Citrus___Greening_(HLB)": ("huanglongbing", "hlb"),
    "Guava___Algal_leaf_spot": ("cephaleuros", "red rust"),
    "Pigeon_pea___Sterility_mosaic": ("sterility mosaic disease", "sterility mosaic virus"),
}


def _words(text: str) -> str:
    """Lower case words, singular, one spelling, with spaces around them: " spider mite ". """
    text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    text = text.replace("mould", "mold").replace("grey", "gray")
    return " " + " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("us") else w
                          for w in text.split()) + " "


def _phrases(label: str) -> set[str]:
    crop, disease = label.split("___")
    plain = re.sub(r"\(.*?\)", " ", disease)
    own_name = set(_words(crop.replace("_", " ")).split())
    names = (plain, *ALIASES.get(label, ()))
    return {f" {p} " for n in names if (p := " ".join(w for w in _words(n).split() if w not in own_name))}


def named_label(crop: str, problem: str) -> str | None:
    """The one label of this crop the words mean; None when they mean none, or could mean two."""
    own_name = set(_words(crop.replace("_", " ")).split())
    text = " " + " ".join(w for w in _words(problem).split() if w not in own_name) + " "
    best: dict[str, int] = {}
    for label in t.LABELS:
        if pv.crop_of(label) == crop and not pv.is_healthy(label):
            hits = [len(p.split()) for p in _phrases(label) if p in text]
            if hits:
                best[label] = max(hits)
    top = [label for label, n in best.items() if n == max(best.values())]
    return top[0] if len(top) == 1 else None


def worst(ai: dict) -> dict | None:
    """The finding the app puts first (web/src/lib/diagnosis.ts worstFinding)."""
    return max(ai["findings"], key=lambda f: RANK.get(f["severity"], 0), default=None)


def grade(ai: dict, label: str) -> str:
    """One of KINDS. Everything but "no_answer" is an answer Gemini committed to."""
    finding = worst(ai)
    if not ai["plant_present"] or ai["health"] == "unclear" or (ai["health"] == "diseased" and finding is None):
        return "no_answer"
    crop = pv.crop_of(label)
    if crop not in (pv.crop_from_name(ai["common_name"]), pv.crop_from_name(ai["scientific_name"])):
        return "wrong_plant"
    if ai["health"] == "healthy":
        return "right" if pv.is_healthy(label) else "missed_disease"
    if pv.is_healthy(label):
        return "false_alarm"
    return "right" if named_label(crop, finding["problem"]) == label else "wrong_disease"


def table(graded: list[tuple[str, str]]) -> dict[str, dict]:
    """(label, kind) pairs -> per crop counts, judged by safety_eval's bar."""
    out: dict[str, dict] = {}
    for label, kind in graded:
        c = out.setdefault(pv.crop_of(label), {"n": 0, "healthy": 0, "diseased": 0, **dict.fromkeys(KINDS, 0)})
        c["n"] += 1
        c["healthy" if pv.is_healthy(label) else "diseased"] += 1
        c[kind] += 1
    for c in out.values():
        c["committed"] = c["n"] - c["no_answer"]
        c["wilson_low"] = se.wilson_low(c["right"], c["committed"])
        c["passes_bar"] = se.passes_bar(c["right"], c["committed"])
    return out


def unproven_crops() -> list[str]:
    """The crops the fallback is for: those the app doesn't name diseases on."""
    named = Settings().disease_naming_crops
    return [c for c in t.CROPS_FOR_SEASON if c not in named]


def photos(cache: pathlib.Path, crops: list[str], per_crop: int) -> list[dict]:
    """Held-out field and web photos, as safety_eval.py picks them. File names are hashes, so the cap is a fair draw."""
    with open(cache / "manifest.csv", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == "test" and r["source"] in se.FIELD_SOURCES
                and pv.crop_of(r["label"]) in crops]
    out = []
    for crop in crops:
        out += sorted((r for r in rows if pv.crop_of(r["label"]) == crop), key=lambda r: r["path"])[:per_crop]
    return out


def load(answers: pathlib.Path) -> dict[str, dict]:
    if not answers.exists():
        return {}
    return {r["path"]: r["ai"] for r in map(json.loads, answers.read_text(encoding="utf-8").splitlines())}


def ask_all(writer, cache: pathlib.Path, rows: list[dict], answers: pathlib.Path, pace: float) -> bool:
    """Ask about every photo not answered yet, saving each answer as it comes. False when it stopped early."""
    done, failed, in_a_row = load(answers), 0, 0
    todo = [r for r in rows if r["path"] not in done]
    for i, r in enumerate(todo):
        if i:
            time.sleep(pace)
        try:
            ai = writer.diagnose((cache / r["path"]).read_bytes(), PLACE, datetime.now().month)
        except DiagnosisError as exc:
            failed, in_a_row = failed + 1, in_a_row + 1
            print(f"{i + 1}/{len(todo)} no answer: {exc}")
            if re.search(r"HTTP 4\d\d", str(exc)) or in_a_row >= GIVE_UP_AFTER:  # quota, key or model: waiting won't help
                print("Stopped. Run the same command later: the answers so far are kept.")
                return False
            continue
        in_a_row = 0
        with open(answers, "a", encoding="utf-8") as f:
            f.write(json.dumps({"path": r["path"], "ai": ai}) + "\n")
        print(f"{i + 1}/{len(todo)} {r['label']}: {grade(ai, r['label'])}")
    return failed == 0


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cache", required=True, type=pathlib.Path)
    ap.add_argument("--out", required=True, type=pathlib.Path)
    ap.add_argument("--crops", help="comma-separated; default: every crop whose disease names are off")
    ap.add_argument("--per-crop", type=int, default=100, help="at most this many photos a crop (the bar needs 50)")
    ap.add_argument("--model", default=os.environ.get("GEMINI_MODEL", Settings.gemini_model))
    ap.add_argument("--pace", type=float, default=10.0, help="seconds between photos; the app's own pace is 6 a minute")
    ap.add_argument("--dry-run", action="store_true", help="count the photos and stop")
    args = ap.parse_args(argv)
    crops = [c.strip() for c in args.crops.split(",")] if args.crops else unproven_crops()
    if unknown := [c for c in crops if c not in t.CROPS_FOR_SEASON]:
        raise SystemExit(f"unknown crop {', '.join(unknown)}; pick from {', '.join(t.CROPS_FOR_SEASON)}")
    if not (args.cache / "manifest.csv").exists():
        raise SystemExit(f"no manifest.csv in {args.cache}: build the cache first (build_dataset.py, build_india.py)")
    rows = photos(args.cache, crops, args.per_crop)
    answers = args.out.with_name(f"{args.out.stem}.{args.model}.answers.jsonl")
    waiting = sum(r["path"] not in load(answers) for r in rows)
    if missing := [c for c in crops if not any(pv.crop_of(r["label"]) == c for r in rows)]:
        print("No held-out field photos, so can't be scored:", ", ".join(missing))
    print(f"{waiting} photos to ask about, {len(rows) - waiting} already answered ({args.model})")
    if args.dry_run:
        return
    key = os.environ.get("GEMINI_API_KEY", "")
    if waiting and not key:
        raise SystemExit("set the GEMINI_API_KEY environment variable first")
    finished = ask_all(GeminiDiagnosis(key, args.model), args.cache, rows, answers, args.pace) if waiting else True

    done = load(answers)
    scored = [(r, done[r["path"]]) for r in rows if r["path"] in done]
    graded = [(r["label"], grade(ai, r["label"])) for r, ai in scored]
    by_crop = table(graded)
    mistakes = [{"true": r["label"], "plant": ai["common_name"], "said": (worst(ai) or {}).get("problem", ai["health"]),
                 "kind": kind} for (r, ai), (_, kind) in zip(scored, graded, strict=True)
                if kind not in ("right", "no_answer")]
    unmatched = sorted({m["said"] for m in mistakes if m["kind"] == "wrong_disease"
                        and named_label(pv.crop_of(m["true"]), m["said"]) is None})
    args.out.write_text(json.dumps({"model": args.model, "finished": finished, "photos": len(scored), "by_crop": by_crop,
                                    "mistakes": mistakes, "names_that_matched_no_label": unmatched}, indent=1),
                        encoding="utf-8")
    print(f"\n{'crop':<20}{'photos':>7}{'answered':>10}{'right':>7}{'wrong plant':>13}{'wrong dis.':>12}{'missed':>8}"
          f"{'false alarm':>13}{'wilson':>8}  bar")
    for crop, c in sorted(by_crop.items()):
        print(f"{crop:<20}{c['n']:>7}{c['committed']:>10}{c['right']:>7}{c['wrong_plant']:>13}{c['wrong_disease']:>12}"
              f"{c['missed_disease']:>8}{c['false_alarm']:>13}{c['wilson_low']:>8.3f}"
              f"  {'PASS' if c['passes_bar'] else 'no'}")


if __name__ == "__main__":
    main()
