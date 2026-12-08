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
    FixConceptGapRequest,
    FixConceptGapResponse,
    PlanRemediatedScenesRequest,
    PlanRemediatedScenesResponse,
    ScenePlan,
)
from backend.storage import resolve_media_url_to_path, upload_to_gcs_if_configured


def _gemini_location_for_model(model_name: str, configured_location: str) -> str:
    """Gemini 3.x and 4.x models on Vertex AI run on the 'global' endpoint; 2.5 runs regionally."""
    m = (model_name or "").strip().lower()
    if m.startswith(("gemini-3", "gemini-4")):
        return "global"
    return configured_location or "us-central1"


def _get_vertex_client(for_veo: bool = False) -> genai.Client:
    project = runtime_config.gcp_project_id.strip()
    if not project:
        raise ValueError(
            "GCP_PROJECT_ID is not configured. Open Settings in the top bar and enter your "
            "Google Cloud Project ID (with Vertex AI API enabled), or switch to Demo Mode."
        )
    configured_loc = (runtime_config.gcp_location or "us-central1").strip()
    if for_veo:
        location = "us-central1" if configured_loc.lower() == "global" else configured_loc
    else:
        location = _gemini_location_for_model(runtime_config.gemini_model, configured_loc)
    return genai.Client(
        vertexai=True,
        project=project,
        location=location,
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
  "improved_storyboard_notes": "Updated frame-by-frame storyboard visual direction aligned with improved_script (removing any slow/wide contradictions and specifying brand palette, framing, and CTA card)",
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
- Produce {"5" if req.target_duration_seconds >= 26 else "3 or 4"} scenes whose duration_seconds are each strictly 4, 6, or 8 seconds (Veo 3.1 supported lengths) summing close to {req.target_duration_seconds}s.
- Keep the scenes faithful to the user's CURRENT script/storyboard (do not silently auto-fix everything in the initial scene plan, so the user sees the real baseline and can apply fixes deliberately).
- If character or brand reference images are attached, explicitly describe the consistent character/brand subject across scenes so Veo 3.1 maintains visual continuity.
- IP-SAFE VEO PROMPTS: Never put trademarked third-party entertainment franchise, movie, toy, or copyrighted character names directly inside `veo_prompt` (Veo 3.1 blocks third-party IP names with support code 35561575). Describe their exact visual appearance generically instead (e.g., 'colorful interlocking plastic brick minifigure in a wizard robe with round glasses'), while keeping the real brand/campaign text in `on_screen_super` (overlaid cleanly by FFmpeg after video generation).
"""

    contents: list = [prompt]
    for url in req.storyboard_image_urls[:6]:
        img_path = resolve_media_url_to_path(url)
        if img_path and img_path.exists():
            mime = mimetypes.guess_type(str(img_path))[0] or "image/png"
            contents.append(types.Part.from_bytes(data=img_path.read_bytes(), mime_type=mime))
    for url in req.character_reference_image_urls[:3]:
        img_path = resolve_media_url_to_path(url)
        if img_path and img_path.exists():
            mime = mimetypes.guess_type(str(img_path))[0] or "image/png"
            contents.append(types.Part.from_bytes(data=img_path.read_bytes(), mime_type=mime))
    for url in req.document_urls[:3]:
        doc_path = resolve_media_url_to_path(url)
        if doc_path and doc_path.exists() and doc_path.suffix.lower() == ".pdf":
            contents.append(types.Part.from_bytes(data=doc_path.read_bytes(), mime_type="application/pdf"))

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
        improved_storyboard_notes=payload.get("improved_storyboard_notes", req.storyboard_notes),
        estimated_veo_cost_usd=cost,
    )


def vertex_fix_concept_gap(req: FixConceptGapRequest) -> FixConceptGapResponse:
    """Surgically update script & storyboard notes to fix ONE specific ABCD gap."""
    client = _get_vertex_client()
    f = req.feature
    prompt = f"""You are a Google YouTube Creative Director making a surgical pre-production edit to fix ONE specific ABCD gap.

CAMPAIGN: {req.campaign_name} | BRAND: {req.brand_name} | OBJECTIVE: {req.objective} | FORMAT: {req.aspect_ratio}

CURRENT SCRIPT:
{req.script_text}

CURRENT STORYBOARD NOTES:
{req.storyboard_notes or '(none)'}

TARGET GAP TO FIX (fix THIS specific issue cleanly without discarding unrelated parts of the concept):
- Feature: {f.name} ({f.pillar})
- Status: {f.status}
- Evidence: {f.evidence}
- Recommendation: {f.recommendation}

IMPORTANT: Update BOTH `updated_script` AND `updated_storyboard_notes` so they stay 100% consistent with each other (no contradictions between Frame 1 notes and script beats!).

Return ONLY valid JSON (no markdown fences):
{{
  "updated_script": "Full updated script with this specific gap resolved",
  "updated_storyboard_notes": "Full updated storyboard notes aligned with the fix",
  "change_summary": "1-sentence description of the exact edit made"
}}
"""
    response = client.models.generate_content(
        model=runtime_config.gemini_model,
        contents=[prompt],
        config=types.GenerateContentConfig(
            temperature=0.2,
            max_output_tokens=4096,
            response_mime_type="application/json",
        ),
    )
    payload = _extract_json_payload(response.text or "{}")
    return FixConceptGapResponse(
        mode_used="vertex",
        updated_script=str(payload.get("updated_script") or req.script_text),
        updated_storyboard_notes=str(payload.get("updated_storyboard_notes") or req.storyboard_notes),
        change_summary=str(payload.get("change_summary") or f"Applied fix for {f.name}."),
    )


def vertex_extract_brief_from_pdf(pdf_path: Path) -> dict:
    """Use Gemini 2.5 Pro natively on an uploaded PDF deck/storyboard to extract script & visual notes."""
    client = _get_vertex_client()
    prompt = """Read this agency campaign PDF (slides, script, and/or storyboard) and extract its content cleanly for pre-production YouTube ABCD evaluation.

Return ONLY valid JSON (no markdown fences):
{
  "campaign_name": "Inferred campaign title or empty string",
  "brand_name": "Inferred brand name or empty string",
  "script_text": "Clean beat-by-beat script with timing markers like [00:00-00:06] if inferable, preserving all dialogue, VO, and supers",
  "storyboard_notes": "Concise visual direction, character notes, framing, and scene descriptions extracted from the slides"
}
"""
    pdf_part = types.Part.from_bytes(data=pdf_path.read_bytes(), mime_type="application/pdf")
    response = client.models.generate_content(
        model=runtime_config.gemini_model,
        contents=[pdf_part, prompt],
        config=types.GenerateContentConfig(
            temperature=0.1,
            max_output_tokens=4096,
            response_mime_type="application/json",
        ),
    )
    return _extract_json_payload(response.text or "{}")


def _is_veo_third_party_ip_error(err: object) -> bool:
    """Detect Veo 3.1 third-party content provider / IP filter rejections (e.g. code 35561575)."""
    msg = str(err or "").lower()
    return (
        "third-party content providers" in msg
        or "35561575" in msg
        or "intellectual property" in msg
        or "copyright" in msg
    )


def _sanitize_prompt_for_veo_ip(client: genai.Client, raw_prompt: str) -> str:
    """Rewrite a Veo prompt via Gemini to remove trademarked 3P IP names while keeping visuals faithful."""
    sanitize_instruction = f"""Rewrite the following Veo 3.1 video generation prompt so it passes Google Veo's third-party intellectual property safety filter (support code 35561575).

RULES:
- Replace ALL trademarked third-party entertainment franchises, toy brands, movie/TV titles, copyrighted character names, and famous brand names with vivid, visually faithful generic descriptions (for example: replace a famous brick toy brand with "colorful interlocking plastic toy bricks", replace a famous boy wizard with "a cheerful young wizard figurine with round glasses and a dark robe", replace named theme park IP with "a vibrant fantasy theme park ride").
- Also replace trademarked names inside any spoken voiceover / Audio cues with generic exciting phrasing (the app's FFmpeg stitcher separately burns the official on-screen Supers & CTA).
- Preserve ALL camera movements, framing, bright high-contrast lighting, pacing, action beats, and cinematic style.
- Return ONLY the rewritten prompt as plain text (no markdown, no explanation, no quotes around the whole response).

ORIGINAL PROMPT:
{raw_prompt}
"""
    response = client.models.generate_content(
        model=runtime_config.gemini_model,
        contents=[sanitize_instruction],
        config=types.GenerateContentConfig(
            temperature=0.1,
            max_output_tokens=1024,
        ),
    )
    cleaned = (response.text or "").strip().strip('"').strip("'")
    return cleaned or raw_prompt


def vertex_generate_scene_video(
    project_id: str,
    scene: ScenePlan,
    aspect_ratio: str,
    veo_model: str,
    resolution: str = "720p",
    character_reference_image_urls: Optional[list[str]] = None,
) -> tuple[Path, Optional[str]]:
    """Stage 2: Generate a single 4-8s scene clip via Veo 3.1 on Vertex AI."""
    client = _get_vertex_client(for_veo=True)

    dur = int(scene.duration_seconds)
    if dur not in (4, 6, 8):
        dur = 6

    prompt_full = scene.veo_prompt.strip()
    if scene.audio_direction.strip():
        prompt_full = f"{prompt_full} Audio: {scene.audio_direction.strip()}"

    ref_images_list: list[types.VideoGenerationReferenceImage] = []
    for url in (character_reference_image_urls or [])[:3]:
        ref_path = resolve_media_url_to_path(url)
        if ref_path and ref_path.exists():
            mime = mimetypes.guess_type(str(ref_path))[0] or "image/png"
            ref_images_list.append(
                types.VideoGenerationReferenceImage(
                    image=types.Image(image_bytes=ref_path.read_bytes(), mime_type=mime),
                    reference_type=types.VideoGenerationReferenceType.ASSET,
                )
            )

    # Veo 3.1 reference_images requires duration_seconds=8 and does not combine with first-frame image=
    if ref_images_list:
        dur = 8

    config_kwargs: dict = {
        "number_of_videos": 1,
        "duration_seconds": dur,
        "aspect_ratio": aspect_ratio,
        "resolution": resolution,
        "enhance_prompt": True,
        "generate_audio": True,
    }
    if ref_images_list:
        config_kwargs["reference_images"] = ref_images_list

    bucket_name = runtime_config.gcs_bucket.strip().removeprefix("gs://").strip("/")
    if bucket_name:
        config_kwargs["output_gcs_uri"] = f"gs://{bucket_name}/abcd-creative-studio/{project_id}/scene_{scene.scene_number:02d}/"

    image_arg = None
    if not ref_images_list and scene.reference_image_url:
        ref_path = resolve_media_url_to_path(scene.reference_image_url)
        if ref_path and ref_path.exists():
            mime = mimetypes.guess_type(str(ref_path))[0] or "image/png"
            image_arg = types.Image(image_bytes=ref_path.read_bytes(), mime_type=mime)

    def _submit_and_poll(prompt_text: str):
        op = client.models.generate_videos(
            model=veo_model,
            prompt=prompt_text,
            image=image_arg,
            config=types.GenerateVideosConfig(**config_kwargs),
        )
        deadline = time.time() + 360
        while not op.done:
            if time.time() > deadline:
                raise TimeoutError("Veo 3.1 generation timed out after 6 minutes.")
            time.sleep(8)
            op = client.operations.get(op)
        if getattr(op, "error", None):
            raise RuntimeError(f"Veo generation failed: {op.error}")
        return op

    try:
        operation = _submit_and_poll(prompt_full)
    except Exception as first_err:
        if not _is_veo_third_party_ip_error(first_err):
            raise
        logger.warning(
            "Veo 3.1 blocked Scene %d prompt due to third-party IP filter (%s); auto-sanitizing via Gemini and retrying.",
            scene.scene_number,
            first_err,
        )
        sanitized_prompt = _sanitize_prompt_for_veo_ip(_get_vertex_client(for_veo=False), prompt_full)
        try:
            operation = _submit_and_poll(sanitized_prompt)
        except Exception as second_err:
            if _is_veo_third_party_ip_error(second_err):
                raise RuntimeError(
                    "Veo 3.1 blocked this scene due to third-party IP content filtering even after auto-sanitizing the prompt. "
                    "Describe the visuals generically in the Veo prompt (keeping brand/franchise names in On-Screen Super instead) "
                    "or remove trademarked logos from any attached reference image."
                ) from second_err
            raise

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


def vertex_plan_remediated_scenes(
    req: PlanRemediatedScenesRequest,
    video_path: Optional[Path],
    detected_aspect: str,
    gcs_uri: Optional[str] = None,
) -> PlanRemediatedScenesResponse:
    """Watch the uploaded/stitched video + all ABCD recommendations and produce 3 upgraded Veo 3.1 scenes."""
    client = _get_vertex_client()

    issues = [f for f in req.features if f.status != "PASS"]
    issues_txt = "\n".join(
        f"- [{f.pillar} · {f.status}] {f.name} ({f.timestamp or 'overall'}): {f.evidence} -> FIX: {f.recommendation}"
        for f in issues
    ) or "- Enhance pacing, early 0-5s branding, voiceover, supers, and clear closing CTA."

    existing_txt = "\n".join(
        f"Scene {s.scene_number} ({s.time_range}): {s.veo_prompt} | Audio: {s.audio_direction} | Super: {s.on_screen_super}"
        for s in req.existing_scenes
    )

    custom_notes = (req.custom_instructions or "").strip()
    custom_block = (
        f"\nCUSTOM DIRECTOR NOTES / LAST-SECOND CHANGES (HIGHEST PRIORITY — STRICTLY OBEY EVERY DETAIL):\n{custom_notes}\n"
        if custom_notes
        else ""
    )

    prompt = f"""You are a Google YouTube Creative Director & Veo 3.1 prompt engineer.
Watch the attached video carefully and re-imagine it into 3 cohesive 6-second Veo 3.1 scenes (total 18s, aspect ratio {detected_aspect}) that preserve the original video's characters, visual world, brand identity, and story WHILE FIXING EVERY SINGLE ABCD RECOMMENDATION AND CUSTOM DIRECTOR NOTE BELOW.

CAMPAIGN / BRAND CONTEXT:
- Campaign: {req.campaign_name}
- Brand (infer the actual brand shown in the video if different from placeholder, unless overridden by Custom Director Notes): {req.brand_name}
- Objective: {req.objective}
- Aspect Ratio: {detected_aspect}
{custom_block}
ABCD RECOMMENDATIONS TO APPLY (MUST FIX ALL OF THESE):
{issues_txt}

EXISTING SCENE PROMPTS (if any):
{existing_txt or 'None — this was an uploaded standalone MP4 video; faithfully recreate and upgrade its visual world & story.'}

CRITICAL VEO 3.1 + ABCD RULES:
1. Scene 1 (00:00–00:06) MUST open IMMEDIATELY at 00:00 on bright, high-contrast kinetic action (NO dark/slow fade-in!), show the brand/product/hero clearly inside 00:00–00:03, AND include an upbeat spoken voiceover mentioning the brand name right in the opening seconds (use `Voiceover says: ...` without quotation marks around speech).
2. Scene 2 (00:06–00:12) MUST highlight relatable human emotion / character joy in tight framing with conversational voiceover and matching on-screen super.
3. Scene 3 (00:12–00:18) MUST deliver a bright climax + brand lockup + explicit spoken Call-to-Action voiceover AND a punchy 3–5 word CTA in `on_screen_super` (which our stitcher will burn crisply onto the final video).
4. EVERY scene MUST have a concise, punchy `on_screen_super` (3–5 words, uppercase) that syncs with the spoken voiceover.
5. IP-SAFE VEO PROMPTS: Never put trademarked third-party entertainment franchise, movie, toy, or copyrighted character names inside `veo_prompt` or `audio_direction` (Veo 3.1 rejects third-party IP names with support code 35561575). Describe those visuals generically (e.g., colorful interlocking plastic brick minifigure in a dark wizard robe casting golden sparks) while placing the real brand/campaign text in `on_screen_super` (which FFmpeg overlays cleanly after Veo renders).
6. NO GARBLED AI TEXT & STRICT CHARACTER CONTINUITY: Explicitly include 'no text, no letters, no floating captions or watermarks in the video frame' in every `veo_prompt` (so FFmpeg handles all Supers cleanly), and keep the exact same hero character appearance (identical skin tone, hair, outfit, and colors) visible across all 3 scenes.

Return ONLY valid JSON (no markdown fences):
{{
  "applied_fixes_summary": ["Short bullet 1 of fix applied", "Short bullet 2", "Short bullet 3"],
  "scenes": [
    {{
      "scene_number": 1,
      "title": "Opening Hook (0–5s Window)",
      "time_range": "00:00–00:06",
      "duration_seconds": 6,
      "visual_description": "Concise human summary of the upgraded shot",
      "veo_prompt": "Rich cinematic Veo 3.1 prompt in {detected_aspect} (bright lighting, immediate action, brand visible, no quotation marks around spoken lines)",
      "audio_direction": "Voiceover says: ... plus energetic SFX and music",
      "on_screen_super": "CONCISE 3-5 WORD SUPER",
      "abcd_focus": ["Attention · 0-5s Hook", "Branding · See & Say"]
    }}
  ]
}}
"""

    effective_gcs_uri = gcs_uri or req.gcs_uri
    if not effective_gcs_uri and video_path and runtime_config.gcs_bucket.strip():
        try:
            effective_gcs_uri = upload_to_gcs_if_configured(
                video_path,
                f"abcd-creative-studio/{req.project_id}/source_{video_path.name}",
            )
        except Exception as exc:
            logger.warning("GCS upload fallback for remediation planning: %s", exc)

    if effective_gcs_uri and effective_gcs_uri.startswith("gs://"):
        video_part = types.Part.from_uri(file_uri=effective_gcs_uri, mime_type="video/mp4")
    elif video_path and video_path.exists():
        video_part = types.Part.from_bytes(data=video_path.read_bytes(), mime_type="video/mp4")
    else:
        raise ValueError("Source video not found to plan remediated scenes.")

    response = client.models.generate_content(
        model=runtime_config.gemini_model,
        contents=[video_part, prompt],
        config=types.GenerateContentConfig(
            temperature=0.3,
            max_output_tokens=8192,
            response_mime_type="application/json",
        ),
    )
    payload = _extract_json_payload(response.text or "{}")

    raw_scenes = payload.get("scenes", [])
    scenes: list[ScenePlan] = []
    for idx, rs in enumerate(raw_scenes[:4]):
        dur = int(rs.get("duration_seconds", 6))
        if dur not in (4, 6, 8):
            dur = 6
        scenes.append(
            ScenePlan(
                scene_number=idx + 1,
                title=str(rs.get("title") or f"Upgraded Scene {idx + 1}"),
                time_range=str(rs.get("time_range") or f"00:{idx*dur:02d}–00:{(idx+1)*dur:02d}"),
                duration_seconds=dur,
                visual_description=str(rs.get("visual_description") or ""),
                veo_prompt=str(rs.get("veo_prompt") or ""),
                audio_direction=str(rs.get("audio_direction") or ""),
                on_screen_super=str(rs.get("on_screen_super") or ""),
                abcd_focus=list(rs.get("abcd_focus") or ["ABCD Remediated"]),
            )
        )

    if not scenes:
        raise ValueError("Gemini did not return any remediated scenes.")

    total_secs = sum(s.duration_seconds for s in scenes)
    cost = estimate_veo_cost(req.veo_model, total_secs, resolution="720p")

    return PlanRemediatedScenesResponse(
        project_id=req.project_id,
        mode_used="vertex",
        model_used=runtime_config.gemini_model,
        aspect_ratio=detected_aspect,  # type: ignore[arg-type]
        applied_fixes_summary=[str(x) for x in payload.get("applied_fixes_summary", [])][:6],
        scenes=scenes,
        estimated_veo_cost_usd=cost,
    )
