"""Pydantic v2 data schemas for ABCD Creative Studio."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


class ScenePlan(BaseModel):
    scene_number: int
    title: str
    time_range: str  # e.g. "00:00–00:06"
    duration_seconds: int = Field(default=6, ge=4, le=8)
    visual_description: str
    veo_prompt: str
    audio_direction: str
    on_screen_super: str = ""
    abcd_focus: list[str] = Field(default_factory=list)
    reference_image_url: Optional[str] = None
    generated_video_url: Optional[str] = None
    generation_status: Literal["idle", "queued", "generating", "ready", "error"] = "idle"
    generation_error: Optional[str] = None
    veo_model_used: Optional[str] = None
    gcs_uri: Optional[str] = None


class ABCDFeatureResult(BaseModel):
    feature_id: str
    name: str
    pillar: Literal["ATTENTION", "BRANDING", "CONNECTION", "DIRECTION"]
    status: Literal["PASS", "PARTIAL", "FAIL"]
    first_5s_critical: bool = False
    timestamp: Optional[str] = None  # e.g. "00:00–00:04"
    evidence: str
    recommendation: str
    target_scene_number: Optional[int] = None
    suggested_prompt_patch: Optional[str] = None
    suggested_super_patch: Optional[str] = None


class AuditConceptRequest(BaseModel):
    project_id: Optional[str] = None
    campaign_name: str = Field(..., min_length=1)
    brand_name: str = Field(..., min_length=1)
    objective: Literal["Awareness", "Consideration", "Action"] = "Awareness"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    target_duration_seconds: int = Field(default=18, ge=8, le=36)
    script_text: str = Field(..., min_length=10)
    storyboard_notes: str = ""
    storyboard_image_urls: list[str] = Field(default_factory=list)
    document_urls: list[str] = Field(default_factory=list)
    character_reference_image_urls: list[str] = Field(default_factory=list)
    veo_model: str = "veo-3.1-fast-generate-001"


class AuditConceptResponse(BaseModel):
    project_id: str
    mode_used: Literal["demo", "vertex"]
    model_used: str
    overall_score: int
    verdict: Literal["READY_FOR_PRODUCTION", "NEEDS_TARGETED_FIXES", "HIGH_RISK_REWORK"]
    pillar_scores: dict[str, int]
    executive_summary: str
    top_priority_fixes: list[str]
    features: list[ABCDFeatureResult]
    scenes: list[ScenePlan]
    improved_script: str
    improved_storyboard_notes: str = ""
    estimated_veo_cost_usd: float


class FixConceptGapRequest(BaseModel):
    campaign_name: str
    brand_name: str
    objective: Literal["Awareness", "Consideration", "Action"] = "Awareness"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    script_text: str
    storyboard_notes: str = ""
    feature: ABCDFeatureResult


class FixConceptGapResponse(BaseModel):
    mode_used: Literal["demo", "vertex"]
    updated_script: str
    updated_storyboard_notes: str
    change_summary: str


class GenerateSceneRequest(BaseModel):
    project_id: str
    scene: ScenePlan
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    veo_model: str = "veo-3.1-fast-generate-001"
    resolution: Literal["720p", "1080p"] = "720p"
    brand_name: str = ""
    campaign_name: str = ""
    character_reference_image_urls: list[str] = Field(default_factory=list)


class GenerateSceneResponse(BaseModel):
    job_id: str
    status: Literal["queued", "generating", "ready", "error"]
    scene_number: int
    video_url: Optional[str] = None
    gcs_uri: Optional[str] = None
    estimated_cost_usd: float
    mode_used: Literal["demo", "vertex"]
    error: Optional[str] = None


class StitchAnimaticRequest(BaseModel):
    project_id: str
    campaign_name: str = "Animatic"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    burn_supers: bool = True
    scenes: list[ScenePlan]


class StitchAnimaticResponse(BaseModel):
    project_id: str
    stitched_video_url: str
    total_duration_seconds: float
    scene_count: int
    gcs_uri: Optional[str] = None


class AssessVideoRequest(BaseModel):
    project_id: str
    campaign_name: str
    brand_name: str
    objective: Literal["Awareness", "Consideration", "Action"] = "Awareness"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    video_url: str
    gcs_uri: Optional[str] = None
    scenes: list[ScenePlan] = Field(default_factory=list)
    iteration: int = 1


class AssessVideoResponse(BaseModel):
    project_id: str
    iteration: int
    mode_used: Literal["demo", "vertex"]
    model_used: str
    overall_score: int
    verdict: Literal["READY_FOR_PRODUCTION", "NEEDS_TARGETED_FIXES", "HIGH_RISK_REWORK"]
    pillar_scores: dict[str, int]
    executive_summary: str
    production_readiness_note: str
    features: list[ABCDFeatureResult]
    previous_score: Optional[int] = None


class PlanRemediatedScenesRequest(BaseModel):
    project_id: str
    campaign_name: str = "Campaign"
    brand_name: str = "Brand"
    objective: Literal["Awareness", "Consideration", "Action"] = "Awareness"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    video_url: str
    gcs_uri: Optional[str] = None
    existing_scenes: list[ScenePlan] = Field(default_factory=list)
    features: list[ABCDFeatureResult] = Field(default_factory=list)
    custom_instructions: str = ""
    veo_model: str = "veo-3.1-fast-generate-001"


class PlanRemediatedScenesResponse(BaseModel):
    project_id: str
    mode_used: Literal["demo", "vertex"]
    model_used: str
    aspect_ratio: Literal["16:9", "9:16"]
    applied_fixes_summary: list[str]
    scenes: list[ScenePlan]
    estimated_veo_cost_usd: float


class ConfigUpdateRequest(BaseModel):
    mode: Optional[Literal["demo", "vertex"]] = None
    gcp_project_id: Optional[str] = None
    gcp_location: Optional[str] = None
    gcs_bucket: Optional[str] = None
    gemini_model: Optional[str] = None
    veo_model: Optional[str] = None
