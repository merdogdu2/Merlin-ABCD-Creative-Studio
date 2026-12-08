"""Local project state persistence and optional GCS upload helper."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from backend.config import MEDIA_DIR, PROJECTS_DIR, runtime_config


def new_project_id() -> str:
    return f"proj_{uuid.uuid4().hex[:10]}"


def save_uploaded_file(project_id: str, filename: str, content: bytes) -> tuple[Path, str]:
    """Save an uploaded storyboard image or video locally and return (path, public_url)."""
    proj_dir = MEDIA_DIR / project_id / "uploads"
    proj_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{uuid.uuid4().hex[:8]}_{Path(filename).name.replace(' ', '_')}"
    dest = proj_dir / safe_name
    dest.write_bytes(content)
    return dest, f"/media/{project_id}/uploads/{safe_name}"


def resolve_media_url_to_path(url: str) -> Optional[Path]:
    """Convert a local /media/... URL safely back to a filesystem Path."""
    if not url or not url.startswith("/media/"):
        return None
    rel = url[len("/media/"):].lstrip("/")
    candidate = (MEDIA_DIR / rel).resolve()
    if MEDIA_DIR.resolve() not in candidate.parents and candidate != MEDIA_DIR.resolve():
        return None
    return candidate if candidate.exists() else None


def save_project_snapshot(project_id: str, data: dict[str, Any]) -> None:
    path = PROJECTS_DIR / f"{project_id}.json"
    existing = load_project_snapshot(project_id) or {}
    existing.update(data)
    existing["updated_at"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(existing, indent=2), encoding="utf-8")


def load_project_snapshot(project_id: str) -> Optional[dict[str, Any]]:
    path = PROJECTS_DIR / f"{project_id}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def list_recent_projects(limit: int = 12) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for p in sorted(PROJECTS_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:limit]:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            items.append({
                "project_id": p.stem,
                "campaign_name": data.get("campaign_name", "Untitled"),
                "brand_name": data.get("brand_name", ""),
                "overall_score": data.get("latest_score"),
                "updated_at": data.get("updated_at"),
            })
        except (OSError, json.JSONDecodeError):
            continue
    return items


def upload_to_gcs_if_configured(local_path: Path, gcs_object_name: str) -> Optional[str]:
    """Upload artifact to GCS when gcs_bucket is configured in Live Vertex AI mode."""
    bucket_name = runtime_config.gcs_bucket.strip().removeprefix("gs://").strip("/")
    if not bucket_name:
        return None
    from google.cloud import storage

    client = storage.Client(project=runtime_config.gcp_project_id or None)
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(gcs_object_name)
    blob.upload_from_filename(str(local_path))
    return f"gs://{bucket_name}/{gcs_object_name}"
