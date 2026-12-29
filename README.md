# AI-Driven CDN Simulation and Intelligent Content Routing System

Mumbai University final-year engineering project. **Phase 5 is ready for local review.**
The [ten-page dashboard](#run-locally-from-vs-code) runs with the full local stack: a Cloudflare Worker gateway, two regional Orchestrators, two Edge caches, and two Origin servers. Training and evaluation used synthetic data. Cloud verification remains pending.

**The current development budget is ₹0.** Use local development and testing
for now. GCP and paid API usage are planned for later stages. Review pricing and
get approval from the project owner before enabling billable services.

---

## Tech stack

- **Frontend:** React 19, Vite 8, Tailwind CSS v4, React Router, Recharts, Leaflet (bundled Natural Earth topology)
- **Gateway:** Cloudflare Workers (`CloudflareWorker/src/index.js`) and Workers KV (in-memory KV emulation locally)
- **Backend services:** Python 3.11–3.14, Flask 3, Gunicorn, `requests`
- **AI / ML:** scikit-learn (50-tree Random Forest Regressor for latency prediction, Isolation Forest + `StandardScaler` for anomaly detection), `joblib`, `numpy`
- **Planned cloud targets (Phase 6+):** Google Cloud Run (`asia-south1` Mumbai, `asia-southeast1` Singapore), Google Cloud Firestore, Firebase Hosting, optional Google Cloud Storage

## Prerequisites

- **Python** `3.11`–`3.14` (with `venv` and `pip`)
- **Node.js** `24+` (with `npm`)
- **Optional:** **Docker** (for the multi-container TLS integration test) and **Google Chrome** or **Microsoft Edge** (for the headless Playwright dashboard check)

## Repository structure

```text
.
├── .github/workflows/       # GitHub Actions CI (pytest, Worker tests, frontend lint & build)
├── Backend/
│   ├── ai/                  # Training script (train_models.py) and saved joblib/JSON artifacts
│   ├── modules/             # Shared domain logic (routing, AI, anomalies, cache, failover, telemetry, simulator)
│   ├── scripts/             # Launchers & evaluation (gateway_demo.py, local_demo.py, run_evaluation.py)
│   ├── services/            # Independent Cloud Run Flask services (origin/, edge/, orchestrator/)
│   ├── tests/               # Pytest unit/integration suite, Docker smoke test, GCS smoke check
│   ├── .env.example         # Environment configuration template
│   ├── cloudbuild.yaml      # Cloud Build config for Origin, Edge, and Orchestrator images
│   ├── requirements-base.txt         # Minimal runtime deps for Origin & Edge images
│   ├── requirements-orchestrator.txt # Orchestrator runtime deps (base + AI + Firestore)
│   └── requirements.txt              # Full local dev/test deps (-r requirements-orchestrator.txt + pytest)
├── CloudflareWorker/
│   ├── src/index.js         # Global gateway, geolocation headers, KV preference, GET failover
│   ├── tests/               # Node test suite and local loopback runner
│   ├── package.json         # Worker dev/test scripts
│   └── wrangler.toml        # Worker configuration
├── frontend/                # 10-page React + Vite Edgeflow dashboard + firebase.json
├── deploy/                  # Staged Cloud Shell deploy scripts (deploy_gcp.sh, deploy_worker.sh, deploy_frontend.sh, teardown.sh) & Firestore config
├── docker-compose.yml       # Local multi-container TLS stack on published localhost ports
└── docs/                    # Architecture sources, credentials guide, and phase reviews
```

## Architecture & request lifecycle

```text
React dashboard or GET /content/<object_id>
           |
     Worker gateway ---- approximate location / manual KV preference
           |
     Orchestrator  ---- health probes ----> configured regional services
           |       ---- best effort -----> Firestore / instance memory
           v
     Healthy Edge  ---- cache hit -------> return cached object
           |
       cache miss
           v
     Regional Origin  ---- generated content or optional GCS read
```

The Orchestrator filters unhealthy regions. Traditional routing uses geographic distance when a simulated client location is configured and otherwise starts with the preferred or local region. AI-assisted routing ranks healthy regions using weighted scores and predicted response times. Both modes can retry a failed content `GET` in another region. Each response includes the attempted regions and measured HTTP times. Measured durations can include any artificial delay configured at Origin.

The planned Cloud Run targets are Mumbai (`asia-south1`) and Singapore (`asia-southeast1`). Frankfurt (`europe-west3`) and Iowa (`us-central1`) are simulation examples only. The Docker test regions `a` and `b` run on the same Docker host.

## Project references

- [Original project specification](docs/sources/Project.txt)
- [Original implementation plan, version 2](docs/sources/Implementation_Plan.txt)
- [Phase 1 review, test evidence and limitations](docs/phase-1-review.md)
- [Phase 2 model results, routing example and limitations](docs/phase-2-review.md)
- [Phase 3 experiments, API examples and test results](docs/phase-3-review.md)
- [Phase 4 gateway, failover controls and local test results](docs/phase-4-review.md)
- [Phase 5 dashboard, lab walkthrough and test results](docs/phase-5-review.md)
- [Credentials and configuration by phase](docs/credentials.md)
- [Backend configuration template](Backend/.env.example)

Use the implementation plan's numbering. Setup and planning precede Phase 1. At the end of each phase, stop to review the implementation and test results before starting the next phase.

---

## First-time setup

Run these one-time installation steps from the repository root before launching the dashboard, demos, or tests.

**Windows (PowerShell):**
```powershell
python -m venv Backend/.venv
Backend/.venv/Scripts/python.exe -m pip install -r Backend/requirements.txt
npm.cmd ci --prefix frontend
```

**macOS / Linux (bash):**
```bash
python3 -m venv Backend/.venv
Backend/.venv/bin/python -m pip install -r Backend/requirements.txt
npm ci --prefix frontend
```

*(The Cloudflare Worker requires no `npm install`.)*

---

## Run locally from VS Code

After completing [First-time setup](#first-time-setup), run the combined local launcher in one terminal from the repository root to start the Worker gateway, six regional Flask services (2 Origins, 2 Edges, 2 Orchestrators), and the React dashboard.

**Windows (PowerShell):**
```powershell
Push-Location Backend
.\.venv\Scripts\python.exe -m scripts.gateway_demo --dashboard --sample
Pop-Location
```

**macOS / Linux (bash):**
```bash
(cd Backend && ./.venv/bin/python -m scripts.gateway_demo --dashboard --sample)
```

Open [the dashboard](http://localhost:5173) when Vite is ready. Select **Admin access** and paste the temporary token printed by the launcher to unlock the lab, cache changes, failover controls, and history. Leave this terminal running while exploring, and press `Ctrl+C` to stop all local services. Use **End admin session** before reconnecting to a restarted demo.

The launcher sets the gateway URL automatically using loopback ports, in-memory stores, and synthetic Mumbai location metadata. The optional `--sample` flag sends 24 real local requests to populate traffic charts (omit it for an empty instance). No cloud account, Docker, paid API, external map server, or permanent credentials are needed for the dashboard. For separate IDE processes see [frontend configuration](frontend/README.md).

### Run the Phase 4 gateway only

From the repository root, run the automated Worker unit tests and loopback gateway check:

**Windows (PowerShell):**
```powershell
node --test CloudflareWorker/tests/worker.test.mjs
Push-Location Backend
.\.venv\Scripts\python.exe -m scripts.gateway_demo
Pop-Location
```

**macOS / Linux (bash):**
```bash
node --test CloudflareWorker/tests/worker.test.mjs
(cd Backend && ./.venv/bin/python -m scripts.gateway_demo)
```

To keep the gateway running without the frontend dashboard so you can query endpoints manually:

**Windows (PowerShell):**
```powershell
Push-Location Backend
.\.venv\Scripts\python.exe -m scripts.gateway_demo --serve
Pop-Location
```

**macOS / Linux (bash):**
```bash
(cd Backend && ./.venv/bin/python -m scripts.gateway_demo --serve)
```

Open the printed gateway URL with `/content/demo` or `/api/topology` appended (`Ctrl+C` to stop). See the [manual routing commands](docs/phase-4-review.md#try-manual-routing).

### Try all 12 simulations offline

Runs all 12 scenarios in-process against the Orchestrator and prints simulated latency, cache hit ratio, and regional delivery counts (no Docker or network needed):

**Windows (PowerShell):**
```powershell
Push-Location Backend
.\.venv\Scripts\python.exe -m scripts.local_demo
Pop-Location
```

**macOS / Linux (bash):**
```bash
(cd Backend && ./.venv/bin/python -m scripts.local_demo)
```

### Standalone Origin service

To run just the Origin Flask service standalone (note that Edge and Orchestrator require `https://` upstream URLs per `Backend/modules/config.py`, so use the launcher above or Docker below for the full 3-tier stack):

**Windows (PowerShell):**
```powershell
Set-Location Backend
$env:REGION = "local"
$env:INTERNAL_SERVICE_TOKEN = "local-demo-only"
.\.venv\Scripts\python.exe -m flask --app services.origin.app:create_app run --port 8080
```

**macOS / Linux (bash):**
```bash
cd Backend
REGION=local INTERNAL_SERVICE_TOKEN=local-demo-only ./.venv/bin/python -m flask --app services.origin.app:create_app run --port 8080
```

Open [the health endpoint](http://127.0.0.1:8080/health) or [a sample CDN object](http://127.0.0.1:8080/origin/content/demo) to see the JSON response (`Ctrl+C` to stop).

For reusable local values, copy `Backend/.env.example` to `Backend/.env` and fill in the relevant settings. Flask loads the file automatically when started from `Backend`. Start in a fresh terminal so old environment overrides do not take precedence. See the [credential guide](docs/credentials.md#using-any-ide) for IDE setup.

---

## Run the tests

### Unit, worker, and frontend checks

**Windows (PowerShell):**
```powershell
Backend/.venv/Scripts/python.exe -m pytest -q Backend/tests
node --test CloudflareWorker/tests/worker.test.mjs
npm.cmd run lint --prefix frontend
npm.cmd run build --prefix frontend
```

**macOS / Linux (bash):**
```bash
Backend/.venv/bin/python -m pytest -q Backend/tests
node --test CloudflareWorker/tests/worker.test.mjs
npm run lint --prefix frontend
npm run build --prefix frontend
```

The Python tests use Flask test clients and require no cloud credentials, deployed services, or listening ports.

### Browser UI verification

Requires an installed Chrome browser (or set `TEST_BROWSER` to `"msedge"` for Microsoft Edge):

**Windows (PowerShell):**
```powershell
Push-Location Backend
.\.venv\Scripts\python.exe -m scripts.gateway_demo --browser-test
Pop-Location
```

**macOS / Linux (bash):**
```bash
(cd Backend && ./.venv/bin/python -m scripts.gateway_demo --browser-test)
```

The browser test builds into a temporary folder, exercises all ten routes, and saves desktop and mobile screenshots in `frontend/test-results/`.

### Retrain AI models (optional)

The bundled models in `Backend/ai/artifacts/` are ready to use. To regenerate them from synthetic data locally (rebuild the Orchestrator Docker image afterward if retraining):

- **Windows (PowerShell):** `Backend/.venv/Scripts/python.exe Backend/ai/train_models.py`
- **macOS / Linux (bash):** `Backend/.venv/bin/python Backend/ai/train_models.py`

### Comparative evaluation (Traditional vs AI-assisted)

Run the reproducible evaluation script across all 12 scenarios (optionally pass `--json-out` and `--md-out` to save reports):

- **Windows (PowerShell):** `Backend/.venv/Scripts/python.exe Backend/scripts/run_evaluation.py`
- **macOS / Linux (bash):** `Backend/.venv/bin/python Backend/scripts/run_evaluation.py`

### Docker Compose (local multi-container stack)

To run two Origins, two Edges, and an Orchestrator locally over internal TLS with published ports (`https://localhost:8443` for Orchestrator, `8441`/`8442` for Edges, `8444`/`8445` for Origins):

```bash
docker compose up --build
```

Press `Ctrl+C` and run `docker compose down -v` to stop and remove containers and generated dev certificates.

### Docker integration test

With a running Docker engine, build from the repository root and test the packaged services over an isolated TLS Docker network:

```bash
docker build -t ai-cdn-origin:phase1 -f Backend/services/origin/Dockerfile Backend
docker build -t ai-cdn-edge:phase1 -f Backend/services/edge/Dockerfile Backend
docker build -t ai-cdn-orchestrator:phase5 -f Backend/services/orchestrator/Dockerfile Backend
```

Then run the smoke test:
- **Windows (PowerShell):** `Backend/.venv/Scripts/python.exe Backend/tests/docker_smoke.py`
- **macOS / Linux (bash):** `Backend/.venv/bin/python Backend/tests/docker_smoke.py`

The smoke test runs two Origins, two Edges, and an Orchestrator (plus all 12 scenarios and maximum load under a 512 MiB container limit), then removes the temporary test containers, network, and volume.

Optional GCS image check:

**Windows (PowerShell):**
```powershell
docker build --build-arg ENABLE_GCS=true -t ai-cdn-origin:phase1-gcs -f Backend/services/origin/Dockerfile Backend
Get-Content -Raw Backend/tests/storage_smoke.py | docker run --rm --network none -i ai-cdn-origin:phase1-gcs python -
```

**macOS / Linux (bash):**
```bash
docker build --build-arg ENABLE_GCS=true -t ai-cdn-origin:phase1-gcs -f Backend/services/origin/Dockerfile Backend
docker run --rm --network none -i ai-cdn-origin:phase1-gcs python - < Backend/tests/storage_smoke.py
```

---

## API endpoints summary

| Component | Endpoint | Auth | Purpose |
| --- | --- | --- | --- |
| All services | `GET /health` | Public | Service identity, region, and status |
| Gateway | `GET`, `POST /api/failover/preference`, `POST /api/failover/restore` | `POST`: Admin | Inspect or switch manual/automatic regional Orchestrator preference in KV |
| Orchestrator | `GET /content/<object_id>` | Public | Route request via healthy Edge -> Origin with trace and anomaly monitoring |
| Orchestrator | `GET /api/topology`, `/api/servers`, `/api/metrics`, `/api/cache/stats` | Public | Network topology, regional health probes, instance metrics, and Edge cache stats |
| Orchestrator | `POST /api/routing/decision`, `GET /api/ai/predictions`, `GET /api/ai/anomalies` | Public | Preview traditional/AI routing scores, inspect model metadata, view anomaly alerts |
| Orchestrator | `POST /api/cache/warm`, `POST /api/cache/invalidate`, `GET /api/events` | Admin | Warm/invalidate Edge cache and read instance event feed |
| Orchestrator | `GET /api/simulation/scenarios`, `history`, `results/<run_id>` | Public | List 12 scenarios and inspect simulation runs |
| Orchestrator | `GET`/`POST /api/simulation/config`, `profiles`; `POST /api/simulation/run`, `stop`, `reset`, `failure`, `recovery` | Admin (`POST`) | Configure simulation variables, save profiles, run experiments, inject failures |
| Edge | `GET /edge/content/<object_id>`, `GET /edge/stats` | Public | Serve cached object / fetch from Origin and report cache counters |
| Edge | `POST /edge/admin/config`, `warm`, `invalidate` | Internal | Configure capacity/TTL, warm, or invalidate Edge LRU cache |
| Origin | `GET /origin/content/<object_id>`, `POST /origin/admin/config` | `POST`: Internal | Serve generated/GCS object and configure simulated `origin_delay_ms` |

*(Protected endpoints expect `Authorization: Bearer <token>` with `ADMIN_API_TOKEN` for Admin or `INTERNAL_SERVICE_TOKEN` for Internal.)*

---

## Scope & Cloud Deployment

The active backend lives in `Backend/modules`, `Backend/services`, and `Backend/ai`. The simulator and REST APIs run in the Orchestrator. The gateway lives in `CloudflareWorker/src/index.js`, and the dashboard lives in `frontend/src`.

For Cloud Shell deployment (when approved beyond the ₹0 local phase), run the staged scripts in order:
1. `deploy/deploy_gcp.sh` — builds images via [Backend/cloudbuild.yaml](Backend/cloudbuild.yaml) and deploys `origin` → `edge` → `orchestrator` to Cloud Run (`asia-south1`, `asia-southeast1`) plus Firestore rules/indexes.
2. `deploy/deploy_worker.sh` — creates/binds `CDN_ROUTING_KV`, sets `ADMIN_API_TOKEN`, and deploys `CloudflareWorker`.
3. `deploy/deploy_frontend.sh` — builds `frontend/` against the Worker URL and deploys to Firebase Hosting using [frontend/firebase.json](frontend/firebase.json).
4. `deploy/teardown.sh` — deletes Cloud Run services in both regions to stop recurring charges.
