"""Runtime configuration and Vertex AI / Veo 3.1 pricing metadata."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
MEDIA_DIR = DATA_DIR / "media"
PROJECTS_DIR = DATA_DIR / "projects"

load_dotenv(BASE_DIR / ".env")

MEDIA_DIR.mkdir(parents=True, exist_ok=True)
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)

# Verified Vertex AI / Gemini Enterprise Agent Platform Veo 3.1 pricing (USD / output second, with audio)
VEO_MODELS: dict[str, dict] = {
    "veo-3.1-fast-generate-001": {
        "label": "Veo 3.1 Fast",
        "tier": "Rapid Prototyping (Recommended)",
        "price_per_sec_720p": 0.10,
        "price_per_sec_1080p": 0.12,
        "durations": [4, 6, 8],
        "supports_audio": True,
        "notes": "Best cost/speed balance for pre-production animatics.",
    },
    "veo-3.1-generate-001": {
        "label": "Veo 3.1 Standard",
        "tier": "High-Fidelity Production",
        "price_per_sec_720p": 0.40,
        "price_per_sec_1080p": 0.40,
        "durations": [4, 6, 8],
        "supports_audio": True,
        "notes": "Highest cinematic fidelity & physics with native audio.",
    },
    "veo-3.1-lite-generate-001": {
        "label": "Veo 3.1 Lite",
        "tier": "Economy Bulk Testing",
        "price_per_sec_720p": 0.05,
        "price_per_sec_1080p": 0.08,
        "durations": [4, 6, 8],
        "supports_audio": True,
        "notes": "Lowest cost per second for high-volume concept A/B testing.",
    },
}

GEMINI_MODELS: list[dict[str, str]] = [
    {
        "id": "gemini-4-argon",
        "label": "Gemini 4 Argon (Default)",
        "notes": "Latest frontier multimodal reasoning model (global endpoint) for deep script, PDF & video ABCD scoring.",
    },
    {
        "id": "gemini-4-neon",
        "label": "Gemini 4 Neon",
        "notes": "Production-grade Gemini 4 analytical reasoning balancing depth and speed (global endpoint).",
    },
    {
        "id": "gemini-3.5-flash",
        "label": "Gemini 3.5 Flash",
        "notes": "GA ultra-fast multimodal model on global endpoint.",
    },
    {
        "id": "gemini-3.1-pro-preview",
        "label": "Gemini 3.1 Pro (Preview)",
        "notes": "Gemini 3.1 deep reasoning model (global endpoint).",
    },
    {
        "id": "gemini-2.5-pro",
        "label": "Gemini 2.5 Pro",
        "notes": "Regional GA multimodal fallback model.",
    },
]


@dataclass
class RuntimeConfig:
    mode: str = field(default_factory=lambda: os.getenv("STUDIO_MODE", "demo"))
    gcp_project_id: str = field(default_factory=lambda: os.getenv("GCP_PROJECT_ID", ""))
    gcp_location: str = field(default_factory=lambda: os.getenv("GCP_LOCATION", "us-central1"))
    gcs_bucket: str = field(default_factory=lambda: os.getenv("GCS_BUCKET", ""))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-4-argon"))
    veo_model: str = field(default_factory=lambda: os.getenv("VEO_MODEL", "veo-3.1-fast-generate-001"))

    def to_dict(self) -> dict:
        return {
            "mode": self.mode,
            "gcp_project_id": self.gcp_project_id,
            "gcp_location": self.gcp_location,
            "gcs_bucket": self.gcs_bucket,
            "gemini_model": self.gemini_model,
            "veo_model": self.veo_model,
            "veo_models": VEO_MODELS,
            "gemini_models": GEMINI_MODELS,
        }


runtime_config = RuntimeConfig()


def estimate_veo_cost(veo_model: str, total_seconds: int, resolution: str = "720p") -> float:
    info = VEO_MODELS.get(veo_model, VEO_MODELS["veo-3.1-fast-generate-001"])
    rate = info["price_per_sec_1080p"] if resolution == "1080p" else info["price_per_sec_720p"]
    return round(total_seconds * rate, 2)
