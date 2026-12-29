#!/usr/bin/env bash
# Delete Cloud Run services in Mumbai and Singapore to stop recurring charges.
set -euo pipefail

PROJECT_ID="${PROJECT_ID:?Set PROJECT_ID to your Google Cloud project ID}"
REGIONS=("asia-south1" "asia-southeast1")
SERVICES=("cdn-orchestrator" "cdn-edge" "cdn-origin")

for region in "${REGIONS[@]}"; do
  for service in "${SERVICES[@]}"; do
    echo "==> Deleting ${service} in ${region}..."
    gcloud run services delete "${service}" \
      --project="${PROJECT_ID}" \
      --region="${region}" \
      --quiet || true
  done
done

echo "Cloud Run services deleted. Verify remaining Artifact Registry, Firestore, or Cloudflare resources in their consoles if desired."
