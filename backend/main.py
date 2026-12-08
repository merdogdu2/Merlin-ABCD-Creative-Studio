"""FastAPI application for ABCD Creative Studio.

Serves the REST API for the 3-stage Pre-Production Loop:
  1. Script & Storyboard Pre-Audit (ABCD 2.0)
  2. Multi-Scene Veo 3.1 Animatic Generator + FFmpeg Stitcher
  3. Video ABCDs Detector Scorecard & Targeted Re-prompt Loop
Plus static SPA assets and generated media files.
"""

from __future__ import annotations

import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.config import BASE_DIR, MEDIA_DIR, estimate_veo_cost, runtime_config
from backend.demo_service import (
    DEMO_PRESETS,
    demo_assess_video,
    demo_audit_concept,
    demo_fix_concept_gap,
    demo_plan_remediated_scenes,
)
from backend.doc_parser import extract_text_from_file
from backend.schemas import (
    AssessVideoRequest,
    AssessVideoResponse,
    AuditConceptRequest,
    AuditConceptResponse,
    ConfigUpdateRequest,
    FixConceptGapRequest,
    FixConceptGapResponse,
    GenerateSceneRequest,
    GenerateSceneResponse,
    PlanRemediatedScenesRequest,
    PlanRemediatedScenesResponse,
    StitchAnimaticRequest,
    StitchAnimaticResponse,
)
from backend.storage import (
    list_recent_projects,
    load_project_snapshot,
    new_project_id,
    resolve_media_url_to_path,
    save_project_snapshot,
    save_uploaded_file,
    upload_to_gcs_if_configured,
)
from backend.vertex_service import (
    vertex_assess_video,
    vertex_audit_concept,
    vertex_extract_brief_from_pdf,
    vertex_fix_concept_gap,
    vertex_generate_scene_video,
    vertex_plan_remediated_scenes,
)
from backend.video_stitcher import probe_aspect_ratio, render_demo_scene_mp4, stitch_scene_clips

app = FastAPI(
    title="ABCD Creative Studio",
    description="Pre-Production Storyboard → Veo 3.1 Animatic → YouTube ABCDs Detector on Vertex AI",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def disable_static_cache(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
    return response

FRONTEND_DIR = BASE_DIR / "frontend"
app.mount("/media", StaticFiles(directory=str(MEDIA_DIR)), name="media")
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

# In-memory background job tracker for async Veo / animatic generation
_executor = ThreadPoolExecutor(max_workers=4)
_jobs: dict[str, dict[str, Any]] = {}


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "mode": runtime_config.mode,
        "gcp_project_id": runtime_config.gcp_project_id,
        "gcp_location": runtime_config.gcp_location,
    }


@app.get("/api/config")
def get_config() -> dict[str, Any]:
    return runtime_config.to_dict()


@app.post("/api/config")
def update_config(req: ConfigUpdateRequest) -> dict[str, Any]:
    if req.mode is not None:
        runtime_config.mode = req.mode
    if req.gcp_project_id is not None:
        runtime_config.gcp_project_id = req.gcp_project_id.strip()
    if req.gcp_location is not None:
        runtime_config.gcp_location = req.gcp_location.strip() or "us-central1"
    if req.gcs_bucket is not None:
        runtime_config.gcs_bucket = req.gcs_bucket.strip()
    if req.gemini_model is not None:
        runtime_config.gemini_model = req.gemini_model.strip()
    if req.veo_model is not None:
        runtime_config.veo_model = req.veo_model.strip()
    return runtime_config.to_dict()


@app.get("/api/presets")
def get_presets() -> dict[str, Any]:
    return {"presets": DEMO_PRESETS}


@app.get("/api/projects")
def get_projects() -> dict[str, Any]:
    return {"projects": list_recent_projects()}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str) -> dict[str, Any]:
    snap = load_project_snapshot(project_id)
    if not snap:
        raise HTTPException(status_code=404, detail="Project not found.")
    return snap


@app.get("/api/gcs-animatics")
def list_gcs_animatics() -> dict[str, Any]:
    """List recently stitched Veo animatics saved in the configured GCS bucket."""
    bucket_name = runtime_config.gcs_bucket.strip().removeprefix("gs://").strip("/")
    if not bucket_name or runtime_config.mode != "vertex":
        return {"animatics": []}
    try:
        from google.cloud import storage

        client = storage.Client(project=runtime_config.gcp_project_id or None)
        blobs = client.list_blobs(bucket_name, prefix="abcd-creative-studio/")
        items = []
        for b in blobs:
            if b.name.endswith("stitched_animatic.mp4"):
                parts = b.name.split("/")
                pid = parts[1] if len(parts) >= 3 else "project"
                gcs_uri = f"gs://{bucket_name}/{b.name}"
                items.append({
                    "project_id": pid,
                    "gcs_uri": gcs_uri,
                    "playback_url": f"/api/gcs-media?uri={gcs_uri}",
                    "updated": b.updated.isoformat() if b.updated else "",
                    "size_mb": round((b.size or 0) / (1024 * 1024), 1),
                })
        items.sort(key=lambda x: x["updated"], reverse=True)
        return {"animatics": items[:15]}
    except Exception as exc:
        logger.warning("Could not list GCS animatics: %s", exc)
        return {"animatics": []}


@app.get("/api/gcs-media")
def stream_gcs_media(uri: str = Query(...)) -> Response:
    """Proxy-stream a stitched MP4 from the configured GCS bucket for browser playback."""
    bucket_name = runtime_config.gcs_bucket.strip().removeprefix("gs://").strip("/")
    expected_prefix = f"gs://{bucket_name}/abcd-creative-studio/"
    if not bucket_name or not uri.startswith(expected_prefix) or not uri.endswith(".mp4"):
        raise HTTPException(status_code=400, detail="Invalid GCS media URI.")
    try:
        from google.cloud import storage

        blob_name = uri[len(f"gs://{bucket_name}/"):]
        client = storage.Client(project=runtime_config.gcp_project_id or None)
        blob = client.bucket(bucket_name).blob(blob_name)
        if not blob.exists():
            raise HTTPException(status_code=404, detail="GCS video not found.")
        return Response(content=blob.download_as_bytes(), media_type="video/mp4")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to stream GCS video: {exc}") from exc


@app.post("/api/upload")
async def upload_asset(
    file: UploadFile = File(...),
    project_id: str = Form(default=""),
) -> dict[str, Any]:
    pid = project_id.strip() or new_project_id()
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(content) > 80 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds 80MB upload limit.")
    dest, url = save_uploaded_file(pid, file.filename or "upload.bin", content)
    return {
        "project_id": pid,
        "filename": dest.name,
        "url": url,
        "size_bytes": len(content),
    }


@app.post("/api/extract-brief")
async def extract_brief_document(
    file: UploadFile = File(...),
    project_id: str = Form(default=""),
) -> dict[str, Any]:
    """Upload a PDF deck, Word (.docx) script, or .txt/.md brief and extract script & notes."""
    pid = project_id.strip() or new_project_id()
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded document is empty.")
    if len(content) > 40 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Document exceeds 40MB upload limit.")

    orig_name = file.filename or "brief.pdf"
    ext = Path(orig_name).suffix.lower()
    if ext not in (".pdf", ".docx", ".txt", ".md"):
        raise HTTPException(
            status_code=400,
            detail="Unsupported document format. Please upload a .pdf, .docx, .txt, or .md file.",
        )

    dest, url = save_uploaded_file(pid, orig_name, content)

    if ext == ".pdf":
        if runtime_config.mode == "vertex":
            try:
                extracted = vertex_extract_brief_from_pdf(dest)
                return {
                    "project_id": pid,
                    "filename": dest.name,
                    "url": url,
                    "file_type": "pdf",
                    "campaign_name": str(extracted.get("campaign_name") or "").strip(),
                    "brand_name": str(extracted.get("brand_name") or "").strip(),
                    "script_text": str(extracted.get("script_text") or "").strip(),
                    "storyboard_notes": str(extracted.get("storyboard_notes") or "").strip(),
                    "message": f"Extracted script & visual notes from {orig_name} via {runtime_config.gemini_model} (PDF also attached for audit).",
                }
            except Exception as exc:
                logger.warning("PDF extraction via Gemini failed (%s); attaching PDF directly.", exc)
                return {
                    "project_id": pid,
                    "filename": dest.name,
                    "url": url,
                    "file_type": "pdf",
                    "campaign_name": "",
                    "brand_name": "",
                    "script_text": "",
                    "storyboard_notes": "",
                    "message": f"Attached {orig_name} — Gemini will read it directly during the ABCD audit.",
                }
        return {
            "project_id": pid,
            "filename": dest.name,
            "url": url,
            "file_type": "pdf",
            "campaign_name": "",
            "brand_name": "",
            "script_text": "",
            "storyboard_notes": "",
            "message": f"Attached {orig_name}. Switch to Live Vertex AI mode to auto-extract slides/scripts from PDF decks.",
        }

    # .docx / .txt / .md — extract text locally via stdlib parser
    try:
        raw_text = extract_text_from_file(dest).strip()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse {orig_name}: {exc}") from exc

    if not raw_text:
        raise HTTPException(status_code=400, detail=f"No readable text found inside {orig_name}.")

    return {
        "project_id": pid,
        "filename": dest.name,
        "url": url,
        "file_type": ext.lstrip("."),
        "campaign_name": "",
        "brand_name": "",
        "script_text": raw_text,
        "storyboard_notes": "",
        "message": f"Imported {len(raw_text)} characters from {orig_name} into the script box.",
    }


@app.post("/api/audit-concept", response_model=AuditConceptResponse)
def audit_concept(req: AuditConceptRequest) -> AuditConceptResponse:
    project_id = req.project_id or new_project_id()
    try:
        if runtime_config.mode == "vertex":
            result = vertex_audit_concept(req, project_id)
        else:
            result = demo_audit_concept(req, project_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Pre-production audit failed: {exc}") from exc

    save_project_snapshot(
        project_id,
        {
            "project_id": project_id,
            "campaign_name": req.campaign_name,
            "brand_name": req.brand_name,
            "objective": req.objective,
            "aspect_ratio": req.aspect_ratio,
            "latest_score": result.overall_score,
            "pre_audit": result.model_dump(),
        },
    )
    return result


@app.post("/api/fix-concept-gap", response_model=FixConceptGapResponse)
def fix_concept_gap(req: FixConceptGapRequest) -> FixConceptGapResponse:
    """Surgically fix ONE specific ABCD gap in the Stage 1 script & storyboard notes."""
    try:
        if runtime_config.mode == "vertex":
            return vertex_fix_concept_gap(req)
        return demo_fix_concept_gap(req)
    except ValueError as exc:
        logger.exception("Single-gap fix validation error: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Single-gap fix failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Failed to fix gap: {exc}") from exc


def _run_scene_job(job_id: str, req: GenerateSceneRequest, mode: str) -> None:
    _jobs[job_id]["status"] = "generating"
    try:
        if mode == "vertex":
            out_path, gcs_uri = vertex_generate_scene_video(
                project_id=req.project_id,
                scene=req.scene,
                aspect_ratio=req.aspect_ratio,
                veo_model=req.veo_model,
                resolution=req.resolution,
                character_reference_image_urls=req.character_reference_image_urls,
            )
        else:
            # Brief realistic pause for visual progress feedback in Demo Mode
            time.sleep(0.5)
            ref_url = req.scene.reference_image_url or (
                req.character_reference_image_urls[0] if req.character_reference_image_urls else ""
            )
            ref_path = resolve_media_url_to_path(ref_url)
            out_path = render_demo_scene_mp4(
                project_id=req.project_id,
                scene=req.scene,
                aspect_ratio=req.aspect_ratio,
                brand_name=req.brand_name,
                campaign_name=req.campaign_name,
                reference_image_path=ref_path,
            )
            gcs_uri = None

        cache_bust = int(time.time() * 1000)
        video_url = f"/media/{req.project_id}/{out_path.name}?v={cache_bust}"
        _jobs[job_id].update(
            {
                "status": "ready",
                "video_url": video_url,
                "gcs_uri": gcs_uri,
                "error": None,
            }
        )
    except Exception as exc:
        _jobs[job_id].update({"status": "error", "error": str(exc)})


@app.post("/api/generate-scene", response_model=GenerateSceneResponse)
def generate_scene(req: GenerateSceneRequest) -> GenerateSceneResponse:
    mode = runtime_config.mode
    if mode == "vertex" and not runtime_config.gcp_project_id.strip():
        raise HTTPException(
            status_code=400,
            detail="GCP Project ID is required for Live Vertex AI mode. Configure it in Settings or switch to Demo Mode.",
        )

    job_id = f"job_{uuid.uuid4().hex[:10]}"
    effective_dur = 8 if (mode == "vertex" and req.character_reference_image_urls) else req.scene.duration_seconds
    est_cost = estimate_veo_cost(req.veo_model, effective_dur, req.resolution)

    _jobs[job_id] = {
        "job_id": job_id,
        "status": "queued",
        "scene_number": req.scene.scene_number,
        "video_url": None,
        "gcs_uri": None,
        "estimated_cost_usd": est_cost,
        "mode_used": mode,
        "error": None,
    }
    _executor.submit(_run_scene_job, job_id, req, mode)
    return GenerateSceneResponse(**_jobs[job_id])


@app.get("/api/jobs/{job_id}", response_model=GenerateSceneResponse)
def get_job_status(job_id: str) -> GenerateSceneResponse:
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return GenerateSceneResponse(**job)


@app.post("/api/stitch-animatic", response_model=StitchAnimaticResponse)
def stitch_animatic(req: StitchAnimaticRequest) -> StitchAnimaticResponse:
    clip_paths: list[Path] = []
    for scene in sorted(req.scenes, key=lambda s: s.scene_number):
        raw_url = (scene.generated_video_url or "").split("?")[0]
        p = resolve_media_url_to_path(raw_url)
        if not p:
            raise HTTPException(
                status_code=400,
                detail=f"Scene {scene.scene_number} does not have a generated clip yet. Generate all scenes first.",
            )
        clip_paths.append(p)

    try:
        out_path, total_dur = stitch_scene_clips(
            project_id=req.project_id,
            clip_paths=clip_paths,
            aspect_ratio=req.aspect_ratio,
            scenes=req.scenes,
            burn_supers=req.burn_supers,
        )
        gcs_uri = None
        if runtime_config.mode == "vertex" and runtime_config.gcs_bucket.strip():
            gcs_uri = upload_to_gcs_if_configured(
                out_path, f"abcd-creative-studio/{req.project_id}/stitched_animatic.mp4"
            )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"FFmpeg stitching failed: {exc}") from exc

    cache_bust = int(time.time() * 1000)
    stitched_url = f"/media/{req.project_id}/{out_path.name}?v={cache_bust}"
    save_project_snapshot(
        req.project_id,
        {
            "stitched_video_url": stitched_url,
            "stitched_gcs_uri": gcs_uri,
            "total_duration_seconds": total_dur,
            "scenes": [s.model_dump() for s in req.scenes],
        },
    )
    return StitchAnimaticResponse(
        project_id=req.project_id,
        stitched_video_url=stitched_url,
        total_duration_seconds=total_dur,
        scene_count=len(clip_paths),
        gcs_uri=gcs_uri,
    )


@app.post("/api/assess-video", response_model=AssessVideoResponse)
def assess_video(req: AssessVideoRequest) -> AssessVideoResponse:
    raw_url = req.video_url.split("?")[0]
    video_path = resolve_media_url_to_path(raw_url)
    snap = load_project_snapshot(req.project_id) or {}
    gcs_uri = req.gcs_uri or snap.get("stitched_gcs_uri")

    if not video_path and not gcs_uri:
        raise HTTPException(status_code=400, detail="Video file not found on server. Stitch or upload a video first.")

    history = snap.get("video_assessments", [])
    prev_score = history[-1]["overall_score"] if history else None

    try:
        if runtime_config.mode == "vertex":
            result = vertex_assess_video(req, video_path, previous_score=prev_score, gcs_uri=gcs_uri)
        else:
            result = demo_assess_video(req, previous_score=prev_score)
    except ValueError as exc:
        logger.exception("Video assessment validation/parsing error: %s", exc)
        raise HTTPException(status_code=400, detail=f"Video assessment error: {exc}") from exc
    except Exception as exc:
        logger.exception("Video assessment failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Video ABCDs assessment failed: {exc}") from exc

    history.append(result.model_dump())
    save_project_snapshot(
        req.project_id,
        {
            "latest_score": result.overall_score,
            "video_assessments": history,
        },
    )
    return result


@app.post("/api/plan-remediated-scenes", response_model=PlanRemediatedScenesResponse)
def plan_remediated_scenes(req: PlanRemediatedScenesRequest) -> PlanRemediatedScenesResponse:
    """Turn Stage 3 ABCD recommendations + uploaded/stitched video into 3 upgraded Veo 3.1 scenes."""
    raw_url = req.video_url.split("?")[0]
    video_path = resolve_media_url_to_path(raw_url)
    snap = load_project_snapshot(req.project_id) or {}
    gcs_uri = req.gcs_uri or snap.get("stitched_gcs_uri")

    if not video_path and not gcs_uri:
        raise HTTPException(status_code=400, detail="Source video not found. Upload or stitch a video first.")

    detected_aspect = probe_aspect_ratio(video_path, default=req.aspect_ratio)

    try:
        if runtime_config.mode == "vertex":
            result = vertex_plan_remediated_scenes(req, video_path, detected_aspect=detected_aspect, gcs_uri=gcs_uri)
        else:
            result = demo_plan_remediated_scenes(req, detected_aspect=detected_aspect)
    except ValueError as exc:
        logger.exception("Remediation planning validation error: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Remediation planning failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Failed to plan remediated scenes: {exc}") from exc

    save_project_snapshot(
        req.project_id,
        {
            "aspect_ratio": result.aspect_ratio,
            "scenes": [s.model_dump() for s in result.scenes],
        },
    )
    return result
