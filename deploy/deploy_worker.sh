#!/usr/bin/env bash
# Stage 4: Provision/bind Cloudflare KV namespace, set ADMIN_API_TOKEN secret, and deploy Worker.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORKER_DIR="${ROOT_DIR}/CloudflareWorker"
MUMBAI_ORCHESTRATOR_URL="${MUMBAI_ORCHESTRATOR_URL:?Set MUMBAI_ORCHESTRATOR_URL from deploy_gcp.sh output}"
SINGAPORE_ORCHESTRATOR_URL="${SINGAPORE_ORCHESTRATOR_URL:?Set SINGAPORE_ORCHESTRATOR_URL from deploy_gcp.sh output}"
FIREBASE_ORIGIN="${FIREBASE_ORIGIN:?Set FIREBASE_ORIGIN (e.g. https://<project>.web.app)}"
ADMIN_API_TOKEN="${ADMIN_API_TOKEN:?Set ADMIN_API_TOKEN matching Orchestrator}"
KV_NAMESPACE_ID="${KV_NAMESPACE_ID:-}"

if [ -z "${KV_NAMESPACE_ID}" ]; then
  echo "==> Creating Cloudflare KV namespace CDN_ROUTING_KV..."
  KV_OUTPUT="$(cd "${WORKER_DIR}" && npx --yes wrangler kv namespace create CDN_ROUTING_KV)"
  echo "${KV_OUTPUT}"
  KV_NAMESPACE_ID="$(echo "${KV_OUTPUT}" | grep -Eo '[0-9a-f]{32}' | head -n 1 || true)"
  if [ -z "${KV_NAMESPACE_ID}" ]; then
    echo "Could not parse KV_NAMESPACE_ID automatically. Re-run with KV_NAMESPACE_ID=<id>." >&2
    exit 1
  fi
fi

REGIONS_JSON="{\"asia-south1\":{\"orchestrator_url\":\"${MUMBAI_ORCHESTRATOR_URL}\",\"location\":{\"latitude\":19.08,\"longitude\":72.88}},\"asia-southeast1\":{\"orchestrator_url\":\"${SINGAPORE_ORCHESTRATOR_URL}\",\"location\":{\"latitude\":1.35,\"longitude\":103.82}}}"

TMP_TOML="$(mktemp "${WORKER_DIR}/wrangler.deploy.XXXXXX.toml")"
trap 'rm -f "${TMP_TOML}"' EXIT

cat > "${TMP_TOML}" <<EOF
name = "ai-cdn-gateway"
main = "src/index.js"
compatibility_date = "2026-01-01"
workers_dev = true

[vars]
UPSTREAM_TIMEOUT_MS = "10000"
FIREBASE_ORIGIN = "${FIREBASE_ORIGIN}"
DEV_ORIGIN = ""
REGIONS_JSON = '${REGIONS_JSON}'

[[kv_namespaces]]
binding = "CDN_ROUTING_KV"
id = "${KV_NAMESPACE_ID}"
EOF

echo "==> Setting ADMIN_API_TOKEN secret and deploying Cloudflare Worker..."
(
  cd "${WORKER_DIR}"
  printf '%s' "${ADMIN_API_TOKEN}" | npx --yes wrangler secret put ADMIN_API_TOKEN --config "$(basename "${TMP_TOML}")"
  npx --yes wrangler deploy --config "$(basename "${TMP_TOML}")"
)
