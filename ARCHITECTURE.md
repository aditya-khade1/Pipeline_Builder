# FlowPilot architecture

## System shape

```text
Browser (React 18, React Flow, Zustand)
  ├─ authentication and dashboard
  ├─ visual workflow editor, autosave, import/export
  └─ REST requests + execution polling
             │ HTTP / bearer JWT
             ▼
FastAPI (Pydantic request validation)
  ├─ authentication/profile
  ├─ owner-scoped workflow CRUD and version snapshots
  ├─ DAG validation
  └─ BackgroundTasks → layered workflow runner
             │ SQLAlchemy
             ▼
SQLite by default ── optional PostgreSQL URL / Docker profile
```

The browser remains a single React application and the server is a single FastAPI process. This keeps the default installation small enough for a Windows laptop with limited memory. The original JavaScript/React Flow node components are retained rather than replaced with a second editor implementation.

## Request and data flow

1. Registration hashes the password with PBKDF2-HMAC-SHA256 and stores only the hash. Login returns a short-lived signed access token and a longer-lived refresh token.
2. The browser attaches the access token to API requests. Protected endpoints resolve its subject to a user. Workflow, execution, and profile queries are scoped to that user's ID; an unknown or other user's workflow returns 404.
3. The editor loads nodes and edges from the API into the Zustand store. Node settings update the graph data directly. A short debounce sends graph and name changes to the workflow update endpoint.
4. On run, the editor saves first, then requests an execution with an idempotency key. The API persists a queued execution, schedules the runner in-process, and returns its ID.
5. The runner loads the persisted graph, computes topological layers, and evaluates up to four independent nodes concurrently per layer. Each node reads predecessor outputs and run input; the runner persists node input/output, status, retry count, and duration.
6. The UI polls the execution resource until it reaches a terminal state and displays node-level results. AI results from the mock provider include `simulated: true`.

## Backend boundaries

- `backend/main.py`: FastAPI routes, request validation, user scoping, versioning, response serialization, and template data.
- `backend/database.py`: SQLAlchemy engine/session and normalized model declarations.
- `backend/security.py`: PBKDF2 password hashing and minimal HS256 JWT signing/verification.
- `backend/engine.py`: graph validation, topological layers, node evaluation, retry handling, mock/Gemini calls, and safe outbound HTTP policy.
- `backend/tests/`: integration tests for auth, versioning, isolation, DAGs, execution/idempotency, branches, and retries.

## Execution semantics

The graph must have unique string node IDs, known edge endpoints, and no directed cycle. Kahn's algorithm builds layers. Edges are value dependencies: the target handle names the input key, and the source handle selects an output key. A conditional node emits `true` and `false`; edges from the unselected branch are skipped, along with descendants that depend on skipped nodes.

Independent nodes in the same layer run in a bounded thread pool. Current node implementations are deterministic local transformations, a capped delay, mock or opted-in Gemini AI, and simulated email/approval actions. Errors fail the execution and persist an error on the failing node. `retries` is capped at three retries (four attempts total).

The HTTP node is simulated unless `FLOWPILOT_HTTP_ALLOWLIST` explicitly lists the exact host. Real calls require HTTPS on port 443, resolve only public IPs, pin the TCP connection to a resolved IP, use TLS hostname verification, do not follow redirects, and cap response reads. This is a defensive baseline, not a substitute for a hardened egress proxy in a public multi-tenant service.

## Authentication and isolation

- Passwords use per-password random salts and 310,000 PBKDF2-HMAC-SHA256 iterations.
- HS256 tokens carry subject, role, token type, and expiry. The access token lifetime is 15 minutes; refresh token lifetime is seven days.
- Configure a random, stable `FLOWPILOT_JWT_SECRET` in any persistent deployment. If unset, a random process-local secret is generated and a warning is printed; tokens then stop working after a restart.
- All workflow and execution fetches filter by the authenticated owner. The role is stored and signed, but there are no privileged administrative routes yet.
- Browser tokens are stored in local storage in this demo. A hardened deployment should use Secure, HttpOnly, SameSite cookies, CSRF protections, CSP, rate limits, and a managed signing key.

## Deliberate trade-offs and incomplete infrastructure

| Concern | Current implementation | Production follow-up |
| --- | --- | --- |
| Database | SQLite default; SQLAlchemy models; one initial Alembic migration; PostgreSQL driver/URL support | Run migrations as a release job; validate PostgreSQL behavior and backups |
| Work queue | FastAPI in-process `BackgroundTasks` | Celery/Redis, durable leases, dead-letter handling, recovery |
| Parallelism | Bounded thread pool for each independent DAG layer | Distributed task scheduling, per-workflow quotas, back-pressure |
| Live state | REST polling | Authenticated WebSocket/SSE fan-out |
| Human approval | Demo-only simulated approval | Persisted pending approvals, authenticated decision UI, resume from checkpoint |
| Credentials | Table reserves encrypted payload storage; no user-facing integration API | KMS/envelope encryption, rotation, audit and redaction |
| AI | Free mock default, optional Gemini API | Provider abstraction, budgets, prompt/version tracking, retention controls |
| UI | React, JavaScript, React Flow, Zustand, handcrafted CSS | Gradual TypeScript migration and adopted component/data/chart libraries |
| Deployment | Docker, compose, Nginx, CI sample | Secrets manager, TLS, DB backups, observability, staged release process |

The default app deliberately does not start PostgreSQL or Redis. It uses SQLite and one API process to reduce RAM use and avoid colliding with local ports 3000 and 5432. Optional PostgreSQL is exposed on host port 5433 in Docker Compose. No Docker container or existing database is removed by the setup instructions.
