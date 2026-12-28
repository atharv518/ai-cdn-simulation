# AI-Driven CDN Simulation and Intelligent Content Routing System

Mumbai University final-year engineering project. **Phase 4 is ready for local review.**
The gateway selects a regional Orchestrator and supports automatic failover and manual preferences.
The Orchestrator supports AI-assisted routing, anomaly detection and 12 bounded simulation scenarios.
Training and evaluation used synthetic data. Cloud verification remains pending.

**The current development budget is ₹0.** Use local development and testing
for now. GCP and paid API usage are planned for later stages. Review pricing and
get approval from the project owner before enabling billable services.

## Project references

- [Original project specification](docs/sources/Project.txt)
- [Original implementation plan, version 2](docs/sources/Implementation_Plan.txt)
- [Phase 1 review, test evidence and limitations](docs/phase-1-review.md)
- [Phase 2 model results, routing example and limitations](docs/phase-2-review.md)
- [Phase 3 experiments, API examples and test results](docs/phase-3-review.md)
- [Phase 4 gateway, failover controls and local test results](docs/phase-4-review.md)
- [Credentials and configuration by phase](docs/credentials.md)
- [Backend configuration template](Backend/.env.example)

Use the implementation plan's numbering. Setup and planning precede Phase 1. At the end of each phase, stop to review the implementation and test results before starting the next phase.

## What runs today

```text
GET /content/<object_id>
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

The Orchestrator filters unhealthy regions. Traditional routing uses geographic distance when a simulated client location is configured and otherwise starts with the preferred or local region. AI-assisted routing ranks healthy regions using weighted scores and predicted response times. Both modes can retry a failed content GET in another region. Each response includes the attempted regions and measured HTTP times. Measured durations can include any artificial delay configured at Origin.

The planned Cloud Run targets are Mumbai (`asia-south1`) and Singapore (`asia-southeast1`). Frankfurt and Iowa are simulation examples only. The test regions A and B run on the same Docker host.

## Run the Phase 4 gateway locally

Use Node.js 24 and the existing Python environment from the test setup below.
The Worker needs no npm install. From the repository root in PowerShell, run

```powershell
node --test CloudflareWorker/tests/worker.test.mjs
Push-Location Backend
.\.venv\Scripts\python.exe -m scripts.gateway_demo
Pop-Location
```

This runs an automated end-to-end check and stops the servers. To explore the system yourself, run

```powershell
Push-Location Backend
.\.venv\Scripts\python.exe -m scripts.gateway_demo --serve
Pop-Location
```

Open the printed gateway URL with `/content/demo` or `/api/topology` appended. Press Ctrl+C to stop.
The demo uses a temporary admin token, synthetic Mumbai client metadata, in-memory KV and six
loopback Flask services. It needs no Docker, Wrangler, cloud account or deployment credentials.
See the [manual routing commands](docs/phase-4-review.md#try-manual-routing).

## Try all 12 simulations offline

After the Python setup below, run these PowerShell commands from the repository root.

```powershell
Push-Location Backend
.\.venv\Scripts\python.exe -m scripts.local_demo
Pop-Location
```

The demo calls the Orchestrator in-process and prints simulated latency, cache hit ratio and regional delivery counts. It needs no Docker, API keys, network connections or cloud account. For live service-to-service testing, use the Docker check below.

## Run locally from VS Code

Open the repository folder and start two PowerShell terminals at the repository root. The frontend currently shows the React starter page. You can check the backend separately by opening the Origin API in your browser.

### Terminal 1 · Frontend

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Run `npm.cmd ci` on first setup and after dependency changes. Open the URL printed by Vite, usually [http://localhost:5173](http://localhost:5173).

### Terminal 2 · Backend

If you need to create the Python environment first, use the setup commands in [Run the tests](#run-the-tests). From the repository root, start the Origin service.

```powershell
Set-Location Backend
$env:REGION = "local"
$env:INTERNAL_SERVICE_TOKEN = "local-demo-only"
.\.venv\Scripts\python.exe -m flask --app services.origin.app:create_app run --port 8080
```

Open [the health endpoint](http://127.0.0.1:8080/health) or [a sample CDN object](http://127.0.0.1:8080/origin/content/demo) to see the JSON response. Use `Ctrl+C` in either terminal to stop that server.

For reusable local values, copy `Backend/.env.example` to `Backend/.env` and fill in the relevant settings. Flask loads the file when you start it from `Backend` after installing the current requirements. Start in a fresh terminal so old environment overrides do not take precedence. See the [credential guide](docs/credentials.md#using-any-ide) for the IDE setup.

For the complete Origin, Edge and Orchestrator flow, start Docker Desktop and run the [Docker integration test](#run-the-tests). It exercises caching, AI routing and failover, and removes the temporary test containers afterward.

## Run the tests

From the repository root with Python 3.11 to 3.14, using PowerShell on Windows

```powershell
python -m venv Backend/.venv
Backend/.venv/Scripts/python.exe -m pip install -r Backend/requirements.txt
Backend/.venv/Scripts/python.exe -m pytest -q Backend/tests
```

From a Linux shell, including Cloud Shell, use `python3` to create the environment and `Backend/.venv/bin/python` for the remaining commands. The Python tests use Flask test clients. They require no cloud credentials, deployed services or listening ports.

To reproduce the saved models locally, run `Backend/.venv/Scripts/python.exe Backend/ai/train_models.py`. The included bundle is ready to use. Rebuild the Orchestrator image after retraining.

With a running Docker engine, build from the repository root and test the packaged services.

```sh
docker build -t ai-cdn-origin:phase1 -f Backend/services/origin/Dockerfile Backend
docker build -t ai-cdn-edge:phase1 -f Backend/services/edge/Dockerfile Backend
docker build -t ai-cdn-orchestrator:phase4 -f Backend/services/orchestrator/Dockerfile Backend
python Backend/tests/docker_smoke.py
```

The smoke test creates a temporary internal Docker network and volume, runs two Origins, two Edges and an Orchestrator, then removes the test resources. It publishes no ports. It also runs all 12 scenarios plus a maximum-load experiment under a 512 MiB limit per container. Images remain available for repeat tests. Expect traditional delivery through A, B and A, followed by AI-assisted selection of B, an anomaly alert and successful delivery through A when B stops.

Optional GCS image check in PowerShell:

```powershell
docker build --build-arg ENABLE_GCS=true -t ai-cdn-origin:phase1-gcs -f Backend/services/origin/Dockerfile Backend
Get-Content -Raw Backend/tests/storage_smoke.py | docker run --rm --network none -i ai-cdn-origin:phase1-gcs python -
```

## Scope

The active backend lives in `Backend/modules`, `Backend/services` and `Backend/ai`. The simulator and REST APIs run in the Orchestrator. The gateway lives in `CloudflareWorker/src/index.js`. The React dashboard, Cloud Build and deployment scripts remain future phases. The current `frontend/` directory contains the starter application.
