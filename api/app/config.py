from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .fieldmap import plantvillage as pv
from .fieldmap.unsure import UnsureRules

# Rover photos are kept for PHOTO_KEEP_DAYS, then deleted. The rule covers photos taken from this moment on (when
# photos briefly stopped being kept at all, 9 Dec 2026); older ones stay until someone moves PHOTO_EXPIRY_FROM back.
PHOTO_RULE_FROM = datetime(2026, 12, 9, 14, 29, 39, tzinfo=timezone.utc)


def _crop_models(value: str) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """CROP_MODELS="Chilli,Cotton=model/a.onnx@version; Rice=model/b.onnx@version". Empty: one model for all."""
    out = []
    for part in value.split(";"):
        if not part.strip():
            continue
        crops, _, target = part.partition("=")
        path, _, version = target.partition("@")
        names = tuple(c.strip() for c in crops.split(",") if c.strip())
        if not names or not path.strip() or not version.strip():
            raise ValueError(f"CROP_MODELS entry needs crops=path@version, got {part.strip()!r}")
        out.append((path.strip(), version.strip(), names))
    return tuple(out)


def _utc(value: str) -> datetime:
    t = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _known_crops(name: str, value: str) -> tuple[str, ...]:
    """A safety list that blocks something: a misspelt crop must stop the server, not quietly lift the block."""
    crops = tuple(c.strip() for c in value.split(",") if c.strip())
    if unknown := [c for c in crops if c not in pv.CROPS]:
        raise ValueError(f"{name}: unknown crop {', '.join(unknown)}")
    return crops


@dataclass(frozen=True)
class Settings:
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    # The all-India model (25 crops) answers for every crop except those in crop_models.
    model_path: str = "model/agribot_multicrop_v4.onnx"  # rollback: model/agribot_multicrop_v1.onnx
    model_version: str = "multicrop-mnv3-v4"  # rollback: multicrop-mnv3-v1
    # (path, version, crops): these crops keep an older model whose field record is better. Chilli fails the bar
    # on v4 but passes on v1, and v1 is also the safer cotton model (docs/SAFETY.md, round 4). Env CROP_MODELS.
    crop_models: tuple[tuple[str, str, tuple[str, ...]], ...] = (
        ("model/agribot_multicrop_v1.onnx", "multicrop-mnv3-v1", ("Chilli", "Cotton", "Groundnut")),
    )
    low_confidence: float = 0.6
    # Crops whose disease names a farmer may see. Elsewhere a disease verdict goes to a person first.
    # A crop earns its place when the lower 95% bound of "named disease was right" is at least 0.75 on at least
    # 50 named field photos (docs/SAFETY.md). Round 4 adds the 13 Indian crops that passed on the all-India model.
    # Tomato, maize, potato, mango, tea, citrus, guava and pigeon pea fail that bar today.
    disease_naming_crops: tuple[str, ...] = (
        "Chilli", "Cotton", "Groundnut",
        "Rice", "Wheat", "Sugarcane", "Brinjal", "Banana", "Bean", "Black_gram", "Cabbage_cauliflower",
        "Cassava", "Cucumber", "Papaya", "Snake_gourd", "Soybean",
    )
    # Crops where the model's "healthy" isn't shown either: a person looks instead. Tea: the all-India model called
    # 148 of 303 sick leaves from the Nilgiris healthy (docs/SAFETY.md, round 5).
    no_healthy_crops: tuple[str, ...] = ("Tea",)
    min_leaf_fraction: float = 0.10
    max_upload_bytes: int = 2 * 1024 * 1024
    min_side: int = 96
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    allowed_origins: tuple[str, ...] = ("http://localhost:5288",)
    # Maps grounding is paid-tier only; set MAPS_GROUNDING=off on a free (no billing) Gemini key.
    maps_grounding: bool = True
    # Whole-plant diagnoses per device per day; beyond it captures keep the fast tomato verdict only.
    ai_daily_limit: int = 200
    # Field map. The rover has no GPS or wheel encoders yet: position = speed x time, corrected at each row end.
    rover_speed_mps: float = 0.3
    unsure_rules: UnsureRules = field(default_factory=UnsureRules)  # UNSURE_MIN_* env vars
    fieldmap_dir: str = "fieldmaps-local"  # where maps go when the API runs without Supabase
    photo_keep_days: int = 15  # a rover photo is deleted this many days after it was taken; its diagnosis stays
    photo_expiry_from: datetime = PHOTO_RULE_FROM  # photos taken before this are left alone

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ
        keep_days = int(env.get("PHOTO_KEEP_DAYS", cls.photo_keep_days))
        if keep_days < 1:
            raise ValueError("PHOTO_KEEP_DAYS must be at least 1")
        return cls(
            photo_keep_days=keep_days,
            photo_expiry_from=_utc(env["PHOTO_EXPIRY_FROM"]) if env.get("PHOTO_EXPIRY_FROM") else PHOTO_RULE_FROM,
            supabase_url=env.get("SUPABASE_URL", ""),
            supabase_service_role_key=env.get("SUPABASE_SERVICE_ROLE_KEY", ""),
            model_path=env.get("MODEL_PATH", cls.model_path),
            model_version=env.get("MODEL_VERSION", cls.model_version),
            crop_models=_crop_models(env["CROP_MODELS"]) if "CROP_MODELS" in env else cls.crop_models,
            low_confidence=float(env.get("LOW_CONFIDENCE_THRESHOLD", cls.low_confidence)),
            disease_naming_crops=(tuple(c.strip() for c in env["DISEASE_NAMING_CROPS"].split(",") if c.strip())
                                  if "DISEASE_NAMING_CROPS" in env else cls.disease_naming_crops),
            no_healthy_crops=(_known_crops("NO_HEALTHY_CROPS", env["NO_HEALTHY_CROPS"]) if "NO_HEALTHY_CROPS" in env
                              else cls.no_healthy_crops),
            min_leaf_fraction=float(env.get("MIN_LEAF_FRACTION", cls.min_leaf_fraction)),
            gemini_api_key=env.get("GEMINI_API_KEY", ""),
            gemini_model=env.get("GEMINI_MODEL", cls.gemini_model),
            allowed_origins=tuple(o.strip() for o in env.get("ALLOWED_ORIGINS", ",".join(cls.allowed_origins)).split(",") if o.strip()),
            maps_grounding=env.get("MAPS_GROUNDING", "on").strip().lower() != "off",
            ai_daily_limit=int(env.get("AI_DAILY_LIMIT", cls.ai_daily_limit)),
            rover_speed_mps=float(env.get("ROVER_SPEED_MPS", cls.rover_speed_mps)),
            unsure_rules=UnsureRules.from_env(),
            fieldmap_dir=env.get("FIELDMAP_DIR", cls.fieldmap_dir),
        )
