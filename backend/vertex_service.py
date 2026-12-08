"""Live Vertex AI / Gemini Enterprise Agent Platform integration (Gemini + Veo 3.1 + GCS)."""

from __future__ import annotations

import json
import logging
import mimetypes
import re
import time
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

from google import genai
from google.genai import types

from backend.abcd_rubric import compute_scores, get_features_for_format
from backend.config import MEDIA_DIR, estimate_veo_cost, runtime_config
from backend.schemas import (
    ABCDFeatureResult,
    AssessVideoRequest,
    AssessVideoResponse,
    AuditConceptRequest,
    AuditConceptResponse,
    ScenePlan,
)
from backend.storage import resolve_media_url_to_path, upload_to_gcs_if_configured


def _get_vertex_client() -> genai.Client:
    project = runtime_config.gcp_project_id.strip()
    if not project:
        raise ValueError(
            "GCP_PROJECT_ID is not configured. Open Settings in the top bar and enter your "
            "Google Cloud Project ID (with Vertex AI API enabled), or switch to Demo Mode."
        )
    return genai.Client(
        vertexai=True,
        project=project,
        location=runtime_config.gcp_location or "us-central1",
    )


def _download_gcs_uri_to_file(gcs_uri: str, dest: Path) -> Path:
    from google.cloud import storage

    if not gcs_uri.startswith("gs://"):
        raise ValueError(f"Expected gs:// URI, got: {gcs_uri}")
    rest = gcs_uri[5:]
    bucket_name, blob_name = rest.split("/", 1)
    client = storage.Client(project=runtime_config.gcp_project_id or None)
    blob = client.bucket(bucket_name).blob(blob_name)
    blob.download_to_filename(str(dest))
    return dest


def _extract_json_payload(raw_text: str) -> dict:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            return json.loads(cleaned[start : end + 1])
        raise


def _normalize_status(val: Any) -> str:
    s = str(val or "PARTIAL").strip().upper()
    if s in ("PASS", "PASSED", "YES", "TRUE"):
        return "PASS"
    if s in ("FAIL", "FAILED", "NO", "FALSE"):
        return "FAIL"
    return "PARTIAL"


def _parse_scene_num(val: Any) -> Optional[int]:
    if val is None or val == "":
        return None
    if isinstance(val, int):
        return val if val > 0 else None
    m = re.search(r"(\d+)", str(val))
    return int(m.group(1)) if m else None


def _opt_str(val: Any) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip()
    return s if s and s.lower() != "null" else None


def _build_feature_results(raw_features: list[dict], features_spec: list) -> list[ABCDFeatureResult]:
    spec_map = {f.feature_id: f for f in features_spec}
    feature_objs: list[ABCDFeatureResult] = []
    seen_ids: set[str] = set()
    for rf in raw_features or []:
        if not isinstance(rf, dict):
            continue
        fid = str(rf.get("feature_id", "")).strip()
        if fid in spec_map and fid not in seen_ids:
            seen_ids.add(fid)
            spec = spec_map[fid]
            feature_objs.append(
                ABCDFeatureResult(
                    feature_id=fid,
                    name=spec.name,
                    pillar=spec.pillar,  # type: ignore[arg-type]
                    status=_normalize_status(rf.get("status")),  # type: ignore[arg-type]
                    first_5s_critical=spec.first_5s_critical,
                    timestamp=_opt_str(rf.get("timestamp")),
                    evidence=str(rf.get("evidence") or "Evaluated against ABCD 2.0 rubric."),
                    recommendation=str(rf.get("recommendation") or "Maintain current execution."),
                    target_scene_number=_parse_scene_num(rf.get("target_scene_number")),
                    suggested_prompt_patch=_opt_str(rf.get("suggested_prompt_patch")),
                    suggested_super_patch=_opt_str(rf.get("suggested_super_patch")),
                )
            )

    for spec in features_spec:
        if spec.feature_id not in seen_ids:
            feature_objs.append(
                ABCDFeatureResult(
                    feature_id=spec.feature_id,
                    name=spec.name,
                    pillar=spec.pillar,  # type: ignore[arg-type]
                    status="PARTIAL",
                    first_5s_critical=spec.first_5s_critical,
                    evidence="Signal not explicitly detailed by evaluator.",
                    recommendation=f"Review {spec.name.lower()} before final production.",
                    target_scene_number=1,
                )
            )
    return feature_objs


def vertex_audit_concept(req: AuditConceptRequest, project_id: str) -> AuditConceptResponse:
    """Stage 1: Evaluate raw script + storyboard images against Google's ABCD 2.0 rubric via Vertex AI Gemini."""
    client = _get_vertex_client()
    features_spec = get_features_for_format(req.aspect_ratio)
    rubric_lines = [
        f"- {f.feature_id} | {f.pillar} | {f.name} | First5sCritical={f.first_5s_critical} | Q: {f.evaluation_question}"
        for f in features_spec
    ]

    prompt = f"""You are a Google YouTube Creative Effectiveness & ABCDs Detector specialist evaluating a pre-production video ad concept BEFORE filming.

CAMPAIGN CONTEXT:
- Campaign Name: {req.campaign_name}
- Brand Name: {req.brand_name}
- Marketing Objective: {req.objective}
- Aspect Ratio / Format: {req.aspect_ratio} ({'YouTube Shorts' if req.aspect_ratio == '9:16' else 'YouTube In-Stream'})
- Target Duration: ~{req.target_duration_seconds} seconds

RAW SCRIPT:
{req.script_text}

STORYBOARD NOTES:
{req.storyboard_notes or 'None provided.'}

EVALUATE EVERY SINGLE ONE OF THESE OFFICIAL ABCDs DETECTOR FEATURES:
{chr(10).join(rubric_lines)}

Return ONLY valid JSON matching this exact structure (no markdown fences):
{{
  "executive_summary": "2-sentence sharp executive assessment of pre-production readiness",
  "top_priority_fixes": ["Fix 1", "Fix 2", "Fix 3"],
  "improved_script": "Full rewritten script preserving brand intent while fixing all failed/partial ABCD gaps",
  "features": [
    {{
      "feature_id": "<exact feature_id from rubric above>",
      "name": "<feature name>",
      "pillar": "ATTENTION|BRANDING|CONNECTION|DIRECTION",
      "status": "PASS|PARTIAL|FAIL",
      "first_5s_critical": true|false,
      "timestamp": "00:00-00:05",
      "evidence": "Specific evidence from the script/storyboard",
      "recommendation": "Actionable pre-production fix",
      "target_scene_number": 1,
      "suggested_prompt_patch": "Optional short Veo 3.1 prompt amendment if status != PASS, else null",
      "suggested_super_patch": "Optional short 3-5 word on-screen super if needed, else null"
    }}
  ],
  "scenes": [
    {{
      "scene_number": 1,
      "title": "Short beat title",
      "time_range": "00:00–00:06",
      "duration_seconds": 6,
      "visual_description": "Clear visual description for marketers",
      "veo_prompt": "Rich cinematic Veo 3.1 prompt (avoid quotation marks around spoken lines; use 'says: ...')",
      "audio_direction": "Voiceover, music, SFX cues",
      "on_screen_super": "Short bold on-screen super text or empty string",
      "abcd_focus": ["Attention · Hook", "Branding · First 5s"]
    }}
  ]
}}

Rules for scenes:
- Produce 3 or 4 scenes whose duration_seconds are each strictly 4, 6, or 8 seconds (Veo 3.1 supported lengths) summing close to {req.target_duration_seconds}s.
- Keep the scenes faithful to the user's CURRENT script/storyboard (do not silently auto-fix everything in the initial scene plan, so the user sees the real baseline and can apply fixes deliberately).
"""

    contents: list = [prompt]
    for url in req.storyboard_image_urls[:4]:
        img_path = resolve_media_url_to_path(url)
        if img_path and img_path.exists():
            mime = mimetypes.guess_type(str(img_path))[0] or "image/png"
            contents.append(types.Part.from_bytes(data=img_path.read_bytes(), mime_type=mime))

    response = client.models.generate_content(
        model=runtime_config.gemini_model,
        contents=contents,
        config=types.GenerateContentConfig(
            temperature=0.2,
            max_output_tokens=8192,
            response_mime_type="application/json",
        ),
    )
    payload = _extract_json_payload(response.text or "{}")
    feature_objs = _build_feature_results(payload.get("features", []), features_spec)

    overall, pillar_scores, verdict = compute_scores([f.model_dump() for f in feature_objs])

    raw_scenes = payload.get("scenes", [])
    scenes: list[ScenePlan] = []
    for idx, rs in enumerate(raw_scenes):
        dur = int(rs.get("duration_seconds", 6))
        if dur not in (4, 6, 8):
            dur = 6 if dur > 5 else 4
        ref_img = req.storyboard_image_urls[idx] if idx < len(req.storyboard_image_urls) else None
        scenes.append(
            ScenePlan(
                scene_number=idx + 1,
                title=rs.get("title", f"Scene {idx + 1}"),
                time_range=rs.get("time_range", f"00:{idx*dur:02d}–00:{(idx+1)*dur:02d}"),
                duration_seconds=dur,
                visual_description=rs.get("visual_description", ""),
                veo_prompt=rs.get("veo_prompt", ""),
                audio_direction=rs.get("audio_direction", ""),
                on_screen_super=rs.get("on_screen_super", "") or "",
                abcd_focus=rs.get("abcd_focus", []),
                reference_image_url=ref_img,
            )
        )

    total_secs = sum(s.duration_seconds for s in scenes)
    cost = estimate_veo_cost(req.veo_model, total_secs, resolution="720p")

    return AuditConceptResponse(
        project_id=project_id,
        mode_used="vertex",
        model_used=runtime_config.gemini_model,
        overall_score=overall,
        verdict=verdict,  # type: ignore[arg-type]
        pillar_scores=pillar_scores,
        executive_summary=payload.get("executive_summary", ""),
        top_priority_fixes=payload.get("top_priority_fixes", []),
        features=feature_objs,
        scenes=scenes,
        improved_script=payload.get("improved_script", req.script_text),
        estimated_veo_cost_usd=cost,
    )


def vertex_generate_scene_video(
    project_id: str,
    scene: ScenePlan,
    aspect_ratio: str,
    veo_model: str,
    resolution: str = "720p",
) -> tuple[Path, Optional[str]]:
    """Stage 2: Generate a single 4-8s scene clip via Veo 3.1 on Vertex AI."""
    client = _get_vertex_client()

    dur = int(scene.duration_seconds)
    if dur not in (4, 6, 8):
        dur = 6

    prompt_full = scene.veo_prompt.strip()
    if scene.audio_direction.strip():
        prompt_full = f"{prompt_full} Audio: {scene.audio_direction.strip()}"

    config_kwargs: dict = {
        "number_of_videos": 1,
        "duration_seconds": dur,
        "aspect_ratio": aspect_ratio,
        "resolution": resolution,
        "enhance_prompt": True,
        "generate_audio": True,
    }
    bucket_name = runtime_config.gcs_bucket.strip().removeprefix("gs://").strip("/")
    if bucket_name:
        config_kwargs["output_gcs_uri"] = f"gs://{bucket_name}/abcd-creative-studio/{project_id}/scene_{scene.scene_number:02d}/"

    image_arg = None
    if scene.reference_image_url:
        ref_path = resolve_media_url_to_path(scene.reference_image_url)
        if ref_path and ref_path.exists():
            mime = mimetypes.guess_type(str(ref_path))[0] or "image/png"
            image_arg = types.Image(image_bytes=ref_path.read_bytes(), mime_type=mime)

    operation = client.models.generate_videos(
        model=veo_model,
        prompt=prompt_full,
        image=image_arg,
        config=types.GenerateVideosConfig(**config_kwargs),
    )

    # Poll until Veo LRO finishes (max ~6 minutes)
    deadline = time.time() + 360
    while not operation.done:
        if time.time() > deadline:
            raise TimeoutError("Veo 3.1 generation timed out after 6 minutes.")
        time.sleep(8)
        operation = client.operations.get(operation)

    if getattr(operation, "error", None):
        raise RuntimeError(f"Veo generation failed: {operation.error}")

    resp = getattr(operation, "response", None) or getattr(operation, "result", None)
    gen_videos = getattr(resp, "generated_videos", None) if resp else None
    if not gen_videos:
        raise RuntimeError("Veo completed without returning generated videos (check safety filters or prompt).")

    vid = gen_videos[0].video
    proj_media = MEDIA_DIR / project_id
    proj_media.mkdir(parents=True, exist_ok=True)
    out_path = proj_media / f"scene_{scene.scene_number:02d}.mp4"
    gcs_uri = getattr(vid, "uri", None)

    if getattr(vid, "video_bytes", None):
        out_path.write_bytes(vid.video_bytes)
        if not gcs_uri and bucket_name:
            gcs_uri = upload_to_gcs_if_configured(
                out_path, f"abcd-creative-studio/{project_id}/scene_{scene.scene_number:02d}.mp4"
            )
    elif gcs_uri and gcs_uri.startswith("gs://"):
        _download_gcs_uri_to_file(gcs_uri, out_path)
    else:
        raise RuntimeError("Generated video contained neither video_bytes nor a gs:// URI.")

    return out_path, gcs_uri


def vertex_assess_video(
    req: AssessVideoRequest,
    video_path: Optional[Path],
    previous_score: Optional[int] = None,
    gcs_uri: Optional[str] = None,
) -> AssessVideoResponse:
    """Stage 3: Run multimodal YouTube ABCDs Detector evaluation on the actual rendered/uploaded MP4."""
    client = _get_vertex_client()
    features_spec = get_features_for_format(req.aspect_ratio)
    rubric_lines = [
        f"- {f.feature_id} | {f.pillar} | {f.name} | First5sCritical={f.first_5s_critical} | Q: {f.evaluation_question}"
        for f in features_spec
    ]
    scene_map_txt = "\n".join(
        f"Scene {s.scene_number} ({s.time_range}): {s.title} | Super: '{s.on_screen_super}'"
        for s in req.scenes
    )

    prompt = f"""You are the official Google & YouTube ABCDs Detector evaluating this rendered video advertisement.
Watch BOTH the visuals and listen to the audio track carefully, paying strict attention to exact timestamps (especially 00:00–00:05).

CAMPAIGN: {req.campaign_name}
BRAND: {req.brand_name}
OBJECTIVE: {req.objective}
FORMAT: {req.aspect_ratio}

KNOWN SCENE BREAKDOWN (if animatic):
{scene_map_txt or 'Uploaded standalone video.'}

EVALUATE EVERY SINGLE FEATURE BELOW WITH TIMESTAMPED EVIDENCE:
{chr(10).join(rubric_lines)}

Return ONLY valid JSON (no markdown fences):
{{
  "executive_summary": "2-sentence verdict referencing what actually happened in the video",
  "production_readiness_note": "Clear next step for the marketing & creative production team",
  "features": [
    {{
      "feature_id": "<exact feature_id>",
      "name": "<feature name>",
      "pillar": "ATTENTION|BRANDING|CONNECTION|DIRECTION",
      "status": "PASS|PARTIAL|FAIL",
      "first_5s_critical": true|false,
      "timestamp": "00:00-00:04",
      "evidence": "Concrete concise visual/audio observation from the video",
      "recommendation": "Specific concise actionable creative fix",
      "target_scene_number": 1,
      "suggested_prompt_patch": "Short Veo 3.1 prompt addition to fix this scene if status != PASS, else null",
      "suggested_super_patch": "Short 3-5 word super if needed, else null"
    }}
  ]
}}
"""

    effective_gcs_uri = gcs_uri or req.gcs_uri
    if not effective_gcs_uri and video_path and runtime_config.gcs_bucket.strip():
        try:
            effective_gcs_uri = upload_to_gcs_if_configured(
                video_path,
                f"abcd-creative-studio/{req.project_id}/assess_{video_path.name}",
            )
        except Exception as exc:
            logger.warning("GCS upload fallback to inline bytes: %s", exc)

    if effective_gcs_uri and effective_gcs_uri.startswith("gs://"):
        logger.info("Running Vertex AI video ABCDs assessment via GCS URI: %s", effective_gcs_uri)
        video_part = types.Part.from_uri(file_uri=effective_gcs_uri, mime_type="video/mp4")
    elif video_path and video_path.exists():
        logger.info("Running Vertex AI video ABCDs assessment via inline bytes (%d bytes)", video_path.stat().st_size)
        video_part = types.Part.from_bytes(data=video_path.read_bytes(), mime_type="video/mp4")
    else:
        raise ValueError("Video file not found on server or GCS. Stitch or upload a video first.")

    response = client.models.generate_content(
        model=runtime_config.gemini_model,
        contents=[video_part, prompt],
        config=types.GenerateContentConfig(
            temperature=0.1,
            max_output_tokens=8192,
            response_mime_type="application/json",
        ),
    )
    payload = _extract_json_payload(response.text or "{}")
    feature_objs = _build_feature_results(payload.get("features", []), features_spec)
    overall, pillar_scores, verdict = compute_scores([f.model_dump() for f in feature_objs])

    return AssessVideoResponse(
        project_id=req.project_id,
        iteration=req.iteration,
        mode_used="vertex",
        model_used=runtime_config.gemini_model,
        overall_score=overall,
        verdict=verdict,  # type: ignore[arg-type]
        pillar_scores=pillar_scores,
        executive_summary=str(payload.get("executive_summary") or f"Video scored {overall}/100 against YouTube ABCDs."),
        production_readiness_note=str(payload.get("production_readiness_note") or "Review flagged criteria below before finalizing production."),
        features=feature_objs,
        previous_score=previous_score,
    )
