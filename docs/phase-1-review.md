# Phase 1 review · Core backend and three services

**Review result — local checks passed.** No cloud resources were deployed. Pause here for project review before beginning Phase 2.

## Starting point

The initial repository at `35314a0` had empty backend modules, service directories containing only placeholders, an unmodified Vite starter and empty Worker and deployment files. No existing service URLs, AI implementation or test suite were present. The specification and plan in [sources](sources/) were copied byte for byte and verified by SHA-256.

## Verification record

| Check | Result | What was observed |
| --- | --- | --- |
| Python 3.14.6, pytest | 48 passed | Bounds, invalid inputs, distinct token roles, cache expiry, concurrency, invalidation, health transitions, routing and database outages |
| Python 3.11 slim, Gunicorn | Passed | Three service images built and started as non-root users with an injected port |
| Isolated Docker network with TLS | Passed | An initial miss fetched content, the next request hit cache, anonymous invalidation returned 401 and the admin command removed the entry |
| Edge failure and recovery | Passed | Stopping Edge A redirected delivery to B. Restarting A restored delivery to A. The smoke test uses one successful or failed check per transition |
| Firestore adapter | Passed with mock commits | The installed SDK prepared writes and server timestamps for all eight collections, including a request summary update. No remote commit was attempted |
| Optional GCS Origin | Passed with mock reads | Verified base64 payload, 16 KiB limit, missing object and unavailable storage responses |

See the [README](../README.md) for repeatable commands. Test files are [core](../Backend/tests/test_core.py), [service integration](../Backend/tests/test_services.py), [Docker](../Backend/tests/docker_smoke.py) and [optional storage](../Backend/tests/storage_smoke.py).

## What can be exercised

Configure each service with its relevant entries from [the environment template](../Backend/.env.example). Inject actual secrets at runtime. Keep the administrator token separate from the service token. Cloud Run supplies `PORT`. The Docker test creates its own environment.

| Service | Request | Access and effect |
| --- | --- | --- |
| All three | `GET /health` | Service identity and region |
| Origin | `GET /origin/content/<object_id>` | Generated demo object, or a bounded read from a dedicated GCS bucket if enabled |
| Origin | `POST /origin/admin/config` | Internal bearer token. Set `origin_delay_ms` from 0 to 5000. A cached response bypasses Origin |
| Edge | `GET /edge/content/<object_id>`, `GET /edge/stats` | Cached delivery and per-instance counters |
| Edge | `POST /edge/admin/config` | Internal token. Change `capacity` or `ttl_s`. Setting TTL clears existing entries |
| Edge | `POST /edge/admin/warm`, `POST /edge/admin/invalidate` | Internal token. Warm one `object_id`. Invalidate one object or send `{}` to clear the instance |
| Orchestrator | `GET /content/<object_id>` | Regional delivery with request trace and cache outcome |
| Orchestrator | `GET /api/servers`, `GET /api/metrics` | Probe results and instance counters. Simulated nodes have no live probes |
| Orchestrator | `GET` or `POST /api/simulation/config` | Admin bearer token. Only `preferred_region` is enabled in this phase. It must name a configured, deployed region |
| Orchestrator | `POST /api/cache/invalidate` | Admin token. Supply `region` and optionally `object_id`. Forwards one command to Edge using the internal token |

## Interpretation and limitations

- Probes run on demand when content or server status is requested. Failure and recovery times measure the interval from the first consecutive observation to the configured threshold. They exclude idle time before the first observation. Single-check thresholds can produce zero milliseconds. No geographic latency or availability claim follows from this local test.
- The Edge LRU cache, Origin delay, health counters and local telemetry are instance-specific. Restarting or scaling to zero clears them. Invalidation reaches one Edge instance. A successful command does not guarantee invalidation across replicas.
- With `FIRESTORE_PROJECT_ID` unset, the Orchestrator uses memory. Shared configuration has a five-second read cache. A failed write returns instance scope. Local fallback data can be superseded when storage recovers and is not automatically replayed. The instance metrics endpoint does not aggregate across regions.
- Only public demo content belongs in the optional bucket. Reads by object name are exposed through the content path. The default Origin image needs no storage account.
- Before production use, verify Cloud Run IAM, regional service URLs and cold starts, Firestore permissions and cross-instance state propagation, and optional GCS access in a controlled cloud environment. Monitor reads, writes and egress before increasing traffic. The monthly budget target is unverified.
- The next planned phase covers AI models. No models were trained, and the current routing decision uses preference and service health.
