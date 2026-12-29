# Credentials and configuration by phase

We can implement the simulator, gateway, dashboard and deployment scripts before the team has cloud access. Local tests use generated content, synthetic AI training data, in-memory state and test credentials. A full hosted deployment and checks against real cloud services require account access and resources in Phase 6. Phase 7 can run local evaluations first and add live measurements after deployment.

## What to prepare and when

| Phase | What we need | When and where it goes |
| --- | --- | --- |
| 1 · Backend | `INTERNAL_SERVICE_TOKEN` and `ADMIN_API_TOKEN` | Use throwaway values locally. The internal token is shared by Origin, Edge and Orchestrator. The admin token is a separate value used by Orchestrator to authorize administrative API requests. Automated smoke tests generate their own tokens. |
| 2 · AI | No external AI API key | Random Forest and Isolation Forest train and run locally. Training from real Firestore records is optional and uses Google credentials with read access when that data exists. |
| 3 · Simulator and APIs | The existing admin token | Use the local admin token for simulation controls and experiment mutations. Local development and testing need no cloud account. |
| 4 · Cloudflare gateway | Local admin token for protected Worker routes | The [gateway demo](phase-4-review.md) creates a temporary admin token and in-memory KV automatically. For separate Wrangler development, copy `CloudflareWorker/.dev.vars.example` to `CloudflareWorker/.dev.vars`, match the local Orchestrators' admin token and set both service URLs. A live Worker and KV namespace need Cloudflare access in Phase 6. |
| 5 · Dashboard | `VITE_API_BASE_URL` and optional admin access | The dashboard launcher passes the public gateway URL to Vite and prints a temporary admin token for the session drawer. For a separate frontend process, copy `frontend/.env.example` to `frontend/.env.local` and enter only public configuration. Never put a token in VITE variables. |
| 6 · Cloud deployment | Google Cloud and Firebase project access, Cloudflare account access and fresh deployment tokens | Team members sign in with their own accounts. Use Cloud Run service identities for Firestore and optional storage. Store deployment bearer tokens in Google Secret Manager and the Worker admin token as a Cloudflare Worker secret. Use Wrangler OAuth for interactive deployment or a scoped Cloudflare API token for automation. Firebase Hosting can use the teammate's Google login through the Firebase CLI. |
| 7 · Verification | Deployed endpoints and test admin access for live checks | Run automated tests and synthetic benchmarks locally. Cloud performance, Firestore persistence and live regional failover are verified after the infrastructure is deployed. |

Google Cloud client libraries on Cloud Run use the service's attached identity through Application Default Credentials. Grant that identity access to the Firestore data it needs. If optional Cloud Storage is enabled, grant Origin read access to the dedicated demo bucket and set `GCS_BUCKET_NAME`. Keep private content out of that bucket because Origin can serve its objects through the content API. The project needs no downloaded service-account key for this setup. [Cloud Run service identity](https://docs.cloud.google.com/run/docs/securing/service-identity) · [Cloud Run secrets](https://docs.cloud.google.com/run/docs/configuring/services/secrets)

Cloudflare deployment credentials authorize Wrangler to deploy. The Worker runtime admin token authorizes admin requests to the CDN. Store it as a Worker secret when deploying. [Wrangler login](https://developers.cloudflare.com/workers/wrangler/commands/general/#wrangler-login) · [Worker secrets](https://developers.cloudflare.com/workers/configuration/secrets/) · [Firebase CLI login](https://firebase.google.com/docs/cli)

## Using any IDE

1. Copy [Backend/.env.example](../Backend/.env.example) to `Backend/.env` using the IDE's file explorer or terminal. For the Origin demo, set `REGION=local` and give `INTERNAL_SERVICE_TOKEN` a local-only value. Leave `GCS_BUCKET_NAME` blank to serve generated content and `FIRESTORE_PROJECT_ID` blank to use in-memory state.
2. Select the project's Python virtual environment and install the current `Backend/requirements.txt`. Run the Flask development command in the [README](../README.md#standalone-origin-service) from `Backend`. Flask loads `.env` with the installed dotenv support. If an IDE is supplying environment values directly, use the same names there. Existing process environment values take precedence over the file.
3. For a debugger that runs Flask, set the working directory to `Backend`, run module `flask` and supply arguments `--app services.origin.app:create_app run --port 8080`. Add the other services' settings when testing them. The full Docker smoke test prepares its own settings and credentials.
4. Keep real deployment values in the cloud secret stores. Local files use separate development values. Teammates can share access through individual account invites and a shared password manager for the app's deployment tokens. Keep tokens, passwords and service-account key files out of Git, chat and screenshots. The repo ignores local env files, Worker secret files and any `.secrets/` directory.

`FIRESTORE_PROJECT_ID`, GCP region names, Cloudflare account and KV namespace IDs, bucket names and ordinary service URLs are configuration identifiers. Bearer tokens, deployment API tokens, credentials files and signed URLs are confidential. Vite exposes `VITE_*` values to the browser, so keep them to public configuration. [Vite environment variables](https://vite.dev/guide/env-and-mode)

## What to discuss with your teammate now

- Decide who will own the shared GCP/Firebase project, Cloudflare account and any billing approvals. Plan to invite each other with individual access.
- Confirm whether the demo needs uploaded objects. The generated Origin payloads work without Cloud Storage.
- Set up a secure place to share the app's deployment tokens later. You can exchange project IDs and names separately once chosen. The current local development budget is ₹0.
