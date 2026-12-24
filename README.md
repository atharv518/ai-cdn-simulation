# AI-Driven CDN Simulation and Intelligent Content Routing System

Repository structure for the **AI-Driven CDN Simulation and Intelligent Content Routing System** major project.

> **Status:** Repository structure initialized (frontend template present; backend, worker, and deployment modules scaffolded as structure-only placeholders awaiting implementation).

## Repository Layout

- **`Backend/`** — Planned Python Flask services and shared domain modules:
  - `modules/` — Core domain modules (`config`, `auth`, `validation`, `cache_manager`, `routing_engine`, `ai_prediction`, `anomaly_detection`, `simulation_engine`, `scenarios`, `failover`, `telemetry`).
  - `ai/` — Random Forest Regression and Isolation Forest model training (`train_models.py`) and `artifacts/`.
  - `services/` — Independent Cloud Run services (`origin/`, `edge/`, `orchestrator/`).
  - `tests/` — Backend test suite.
  - `scripts/` — Evaluation scripts (`run_evaluation.py`).
  - Root config templates (`cloudbuild.yaml`, `requirements-*.txt`, `.env.example`).
- **`CloudflareWorker/`** — Planned global gateway, geolocation, and regional failover worker (`src/index.js`, `wrangler.toml`, `tests/worker.test.mjs`).
- **`frontend/`** — Existing React + Vite dashboard application.
- **`deploy/`** — Planned deployment scripts and Firestore configuration (`deploy_gcp.sh`, `deploy_worker.sh`, `deploy_frontend.sh`, `firestore.rules`, `firestore.indexes.json`, `teardown.sh`).

## Planned Architecture & Target Infrastructure

- **Google Cloud Run** — Independent `origin`, `edge`, and `orchestrator` services deployed in **Mumbai (`asia-south1`)** and **Singapore (`asia-southeast1`)** *(additional topology nodes in simulations such as Frankfurt or Iowa are simulated nodes only, not deployed cloud infrastructure)*.
- **Cloudflare Workers & KV** — Global gateway, request geolocation, and regional failover.
- **Google Cloud Firestore** — State, telemetry, and configuration storage.
- **Firebase Hosting** — Frontend React dashboard hosting.
- **Google Cloud Storage** *(optional)* — Artifact/asset storage.
