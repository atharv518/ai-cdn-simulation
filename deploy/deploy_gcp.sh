#!/usr/bin/env bash
# Stages 1-3: Build images and deploy Origin -> Edge -> Orchestrator to Mumbai & Singapore Cloud Run.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROJECT_ID="${PROJECT_ID:?Set PROJECT_ID to your Google Cloud project ID}"
AR_LOCATION="${AR_LOCATION:-asia-south1}"
AR_REPO="${AR_REPO:-ai-cdn-simulation}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
ENABLE_GCS="${ENABLE_GCS:-false}"
GCS_BUCKET_NAME="${GCS_BUCKET_NAME:-}"
INTERNAL_SERVICE_TOKEN="${INTERNAL_SERVICE_TOKEN:?Set INTERNAL_SERVICE_TOKEN (distinct from ADMIN_API_TOKEN)}"
ADMIN_API_TOKEN="${ADMIN_API_TOKEN:?Set ADMIN_API_TOKEN (distinct from INTERNAL_SERVICE_TOKEN)}"
FIRESTORE_PROJECT_ID="${FIRESTORE_PROJECT_ID:-$PROJECT_ID}"

if [ "$INTERNAL_SERVICE_TOKEN" = "$ADMIN_API_TOKEN" ]; then
  echo "Error: INTERNAL_SERVICE_TOKEN and ADMIN_API_TOKEN must be distinct." >&2
  exit 1
fi

REGIONS=("asia-south1" "asia-southeast1")
ORIGIN_IMG="${AR_LOCATION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/cdn-origin:${IMAGE_TAG}"
EDGE_IMG="${AR_LOCATION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/cdn-edge:${IMAGE_TAG}"
ORCH_IMG="${AR_LOCATION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/cdn-orchestrator:${IMAGE_TAG}"

COMMON_FLAGS=(
  --platform=managed
  --allow-unauthenticated
  --min-instances=0
  --max-instances=2
  --cpu=1
  --memory=512Mi
  --concurrency=80
  --timeout=60
)

echo "==> Ensuring Artifact Registry repository ${AR_REPO} exists in ${AR_LOCATION}..."
gcloud artifacts repositories describe "${AR_REPO}" \
  --project="${PROJECT_ID}" --location="${AR_LOCATION}" >/dev/null 2>&1 || \
  gcloud artifacts repositories create "${AR_REPO}" \
    --project="${PROJECT_ID}" --location="${AR_LOCATION}" --repository-format=docker

echo "==> Building Origin, Edge, and Orchestrator images via Cloud Build..."
gcloud builds submit "${ROOT_DIR}/Backend" \
  --project="${PROJECT_ID}" \
  --config="${ROOT_DIR}/Backend/cloudbuild.yaml" \
  --substitutions="_AR_LOCATION=${AR_LOCATION},_AR_REPO=${AR_REPO},_TAG=${IMAGE_TAG},_ENABLE_GCS=${ENABLE_GCS}"

declare -A ORIGIN_URLS
declare -A EDGE_URLS
declare -A ORCH_URLS

echo "==> Stage 1: Deploying Origin services..."
for region in "${REGIONS[@]}"; do
  env_vars="REGION=${region},INTERNAL_SERVICE_TOKEN=${INTERNAL_SERVICE_TOKEN},ORIGIN_DELAY_MS=0"
  if [ -n "${GCS_BUCKET_NAME}" ]; then
    env_vars="${env_vars},GCS_BUCKET_NAME=${GCS_BUCKET_NAME}"
  fi
  gcloud run deploy cdn-origin \
    --project="${PROJECT_ID}" --region="${region}" --image="${ORIGIN_IMG}" \
    "${COMMON_FLAGS[@]}" --set-env-vars="${env_vars}"
  ORIGIN_URLS["${region}"]="$(gcloud run services describe cdn-origin --project="${PROJECT_ID}" --region="${region}" --format='value(status.url)')"
done

echo "==> Stage 2: Deploying Edge services..."
for region in "${REGIONS[@]}"; do
  gcloud run deploy cdn-edge \
    --project="${PROJECT_ID}" --region="${region}" --image="${EDGE_IMG}" \
    "${COMMON_FLAGS[@]}" \
    --set-env-vars="REGION=${region},ORIGIN_URL=${ORIGIN_URLS[${region}]},INTERNAL_SERVICE_TOKEN=${INTERNAL_SERVICE_TOKEN},CACHE_CAPACITY=100,CACHE_TTL_S=60,UPSTREAM_TIMEOUT_S=15"
  EDGE_URLS["${region}"]="$(gcloud run services describe cdn-edge --project="${PROJECT_ID}" --region="${region}" --format='value(status.url)')"
done

REGIONS_JSON=$(cat <<EOF
{"asia-south1":{"label":"Mumbai","deployment_type":"deployed","location":{"latitude":19.08,"longitude":72.88},"edge_url":"${EDGE_URLS[asia-south1]}","origin_url":"${ORIGIN_URLS[asia-south1]}"},"asia-southeast1":{"label":"Singapore","deployment_type":"deployed","location":{"latitude":1.35,"longitude":103.82},"edge_url":"${EDGE_URLS[asia-southeast1]}","origin_url":"${ORIGIN_URLS[asia-southeast1]}"},"europe-west3":{"label":"Frankfurt","deployment_type":"simulated","location":{"latitude":50.11,"longitude":8.68}},"us-central1":{"label":"Iowa","deployment_type":"simulated","location":{"latitude":41.26,"longitude":-95.86}}}
EOF
)

echo "==> Stage 3: Deploying Orchestrator services..."
for region in "${REGIONS[@]}"; do
  gcloud run deploy cdn-orchestrator \
    --project="${PROJECT_ID}" --region="${region}" --image="${ORCH_IMG}" \
    "${COMMON_FLAGS[@]}" \
    --set-env-vars="^@^REGION=${region}@INTERNAL_SERVICE_TOKEN=${INTERNAL_SERVICE_TOKEN}@ADMIN_API_TOKEN=${ADMIN_API_TOKEN}@FIRESTORE_PROJECT_ID=${FIRESTORE_PROJECT_ID}@FAILURE_THRESHOLD=2@RECOVERY_THRESHOLD=2@PROBE_INTERVAL_S=15@PROBE_TIMEOUT_S=3@UPSTREAM_TIMEOUT_S=15@REGIONS_JSON=${REGIONS_JSON}"
  ORCH_URLS["${region}"]="$(gcloud run services describe cdn-orchestrator --project="${PROJECT_ID}" --region="${region}" --format='value(status.url)')"
done

if command -v npx >/dev/null 2>&1; then
  echo "==> Deploying Firestore rules and indexes (if Firebase project is initialized)..."
  npx --yes firebase-tools deploy --only firestore --project="${FIRESTORE_PROJECT_ID}" \
    --config="${ROOT_DIR}/frontend/firebase.json" || \
    echo "Skipped automatic Firestore deploy; deploy deploy/firestore.rules and deploy/firestore.indexes.json via Firebase CLI once initialized."
fi

echo ""
echo "Deployment complete. Export these URLs for Stage 4 (deploy_worker.sh):"
echo "  export MUMBAI_ORCHESTRATOR_URL=\"${ORCH_URLS[asia-south1]}\""
echo "  export SINGAPORE_ORCHESTRATOR_URL=\"${ORCH_URLS[asia-southeast1]}\""
