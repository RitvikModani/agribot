from __future__ import annotations

import os
from dataclasses import dataclass, field

from .fieldmap.unsure import UnsureRules


@dataclass(frozen=True)
class Settings:
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    model_path: str = "model/agribot_tomato_v1.onnx"
    model_version: str = "tomato-tm-v1"
    low_confidence: float = 0.6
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

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ
        return cls(
            supabase_url=env.get("SUPABASE_URL", ""),
            supabase_service_role_key=env.get("SUPABASE_SERVICE_ROLE_KEY", ""),
            model_path=env.get("MODEL_PATH", cls.model_path),
            model_version=env.get("MODEL_VERSION", cls.model_version),
            low_confidence=float(env.get("LOW_CONFIDENCE_THRESHOLD", cls.low_confidence)),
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
