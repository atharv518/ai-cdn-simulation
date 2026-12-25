# AI-Driven CDN Simulation and Intelligent Content Routing System

Mumbai University final-year engineering project. **Phase 1 is ready for local review.**
The three Python services passed local tests. Cloud deployment and live database verification remain pending.

**The current development budget is ₹0.** Use local development and testing
for now. GCP and paid API usage are planned for later stages. Review pricing and
get approval from the project owner before enabling billable services.

## Project references

- [Original project specification](docs/sources/Project.txt)
- [Original implementation plan, version 2](docs/sources/Implementation_Plan.txt)
- [Phase 1 review, test evidence and limitations](docs/phase-1-review.md)
- [Backend configuration template](Backend/.env.example)

Use the implementation plan's numbering. Setup and planning precede Phase 1. At the end of each phase, stop to review the implementation and test results before starting the next phase.

## What runs today

```text
GET /content/<object_id>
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

The Orchestrator tries the preferred or local region first. If a request fails with an upstream server error or timeout, it can try the other eligible region. Each response includes the attempted regions and measured HTTP times. Measured durations can include any artificial delay configured at Origin.

The planned Cloud Run targets are Mumbai (`asia-south1`) and Singapore (`asia-southeast1`). Frankfurt and Iowa are simulation examples only. The test regions A and B run on the same Docker host.

## Run the tests

From the repository root with Python 3.11 or newer, using PowerShell on Windows:

```powershell
python -m venv Backend/.venv
Backend/.venv/Scripts/python.exe -m pip install -r Backend/requirements-dev.txt
Backend/.venv/Scripts/python.exe -m pytest -q Backend/tests
```

From a Linux shell, including Cloud Shell, use `python3` to create the environment and `Backend/.venv/bin/python` for the remaining commands. The Python tests use Flask test clients. They require no cloud credentials, deployed services or listening ports.

With a running Docker engine, build from the repository root and test the packaged services:

```sh
docker build -t ai-cdn-origin:phase1 -f Backend/services/origin/Dockerfile Backend
docker build -t ai-cdn-edge:phase1 -f Backend/services/edge/Dockerfile Backend
docker build -t ai-cdn-orchestrator:phase1 -f Backend/services/orchestrator/Dockerfile Backend
python Backend/tests/docker_smoke.py
```

The smoke test creates a temporary internal Docker network and volume, runs two Origins, two Edges and an Orchestrator, then removes the test resources. It publishes no ports. Images remain available for repeat tests. Expect successful service in region A, then B, then A again.

Optional GCS image check in PowerShell:

```powershell
docker build --build-arg ENABLE_GCS=true -t ai-cdn-origin:phase1-gcs -f Backend/services/origin/Dockerfile Backend
Get-Content -Raw Backend/tests/storage_smoke.py | docker run --rm --network none -i ai-cdn-origin:phase1-gcs python -
```

## Scope

The active backend lives in `Backend/modules` and `Backend/services`. AI training, the simulator, the complete REST API, Cloudflare Worker, React dashboard, Cloud Build and deployment scripts are future phases. The current `frontend/` directory contains the starter application. The empty build and deployment files are placeholders.
