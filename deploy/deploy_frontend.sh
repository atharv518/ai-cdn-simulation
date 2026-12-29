#!/usr/bin/env bash
# Stage 5: Build the React dashboard against the deployed Worker URL and deploy to Firebase Hosting.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FRONTEND_DIR="${ROOT_DIR}/frontend"
VITE_API_BASE_URL="${VITE_API_BASE_URL:?Set VITE_API_BASE_URL to the deployed Worker HTTPS URL}"
FIREBASE_PROJECT_ID="${FIREBASE_PROJECT_ID:?Set FIREBASE_PROJECT_ID to your Firebase project ID}"

echo "==> Building frontend against ${VITE_API_BASE_URL}..."
(
  cd "${FRONTEND_DIR}"
  npm ci
  VITE_API_BASE_URL="${VITE_API_BASE_URL}" npm run build
  echo "==> Deploying to Firebase Hosting (${FIREBASE_PROJECT_ID})..."
  npx --yes firebase-tools deploy --only hosting --project "${FIREBASE_PROJECT_ID}"
)
