#!/usr/bin/env bash
set -euo pipefail

# One-command Cloud Run deployment for ABCD Creative Studio
# Usage: ./deploy.sh <GCP_PROJECT_ID> [REGION] [GCS_BUCKET]

PROJECT_ID="${1:-${GCP_PROJECT_ID:-}}"
REGION="${2:-us-central1}"
GCS_BUCKET="${3:-${GCS_BUCKET:-}}"
SERVICE_NAME="abcd-creative-studio"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "Usage: ./deploy.sh <GCP_PROJECT_ID> [REGION] [GCS_BUCKET]"
  exit 1
fi

echo "Deploying ${SERVICE_NAME} to project=${PROJECT_ID}, region=${REGION}..."

gcloud run deploy "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --source=. \
  --memory=2Gi \
  --cpu=2 \
  --timeout=600 \
  --max-instances=1 \
  --session-affinity \
  --set-env-vars="STUDIO_MODE=vertex,GCP_PROJECT_ID=${PROJECT_ID},GCP_LOCATION=${REGION},GCS_BUCKET=${GCS_BUCKET},GEMINI_MODEL=gemini-4-argon,VEO_MODEL=veo-3.1-fast-generate-001" \
  --no-allow-unauthenticated

echo ""
echo "Deployment complete!"
echo "Next steps:"
echo "  1. Ensure the Cloud Run service account has roles/aiplatform.user (and roles/storage.objectAdmin if using GCS)."
echo "  2. Enable Cloud Run IAP for browser SSO: gcloud beta run services update ${SERVICE_NAME} --region=${REGION} --project=${PROJECT_ID} --iap"
echo "  3. Or test locally via proxy: gcloud run services proxy ${SERVICE_NAME} --region=${REGION} --project=${PROJECT_ID}"
