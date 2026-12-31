# FlowPilot API

Base URL for local development: `http://localhost:8000`. Interactive OpenAPI docs: `/docs`. Protected endpoints require `Authorization: Bearer <access_token>`. Bodies and responses use JSON unless noted.

## Health and graph validation

### `GET /` and `GET /health`

Return service identity/status and a lightweight health response.

### `POST /pipelines/parse`

Preserved compatibility endpoint from the original project. Example:

```json
{
  "nodes": [{"id": "input"}, {"id": "output"}],
  "edges": [{"source": "input", "target": "output"}]
}
```

Returns `num_nodes`, `num_edges`, `is_dag`, and `error` (null when valid). Cycles, duplicate IDs, and unknown endpoints return `is_dag: false`.

## Authentication

### `POST /auth/register`

```json
{"email":"person@example.test","name":"Person","password":"at-least-8-characters"}
```

Returns `201` with `access_token`, `refresh_token`, `token_type`, and a safe user object. Duplicate email returns `409`.

### `POST /auth/login`

```json
{"email":"person@example.test","password":"..."}
```

Returns the same token/user shape. Incorrect credentials return `401`.

### `POST /auth/refresh`

Send the refresh token in the bearer header. Returns a fresh access and refresh token pair.

### `GET /auth/me`, `PATCH /auth/me`

Fetch the current profile or update its display name with `{"name":"New name"}`.

## Workflows

### `GET /workflows`

Lists only workflows owned by the authenticated user.

### `POST /workflows`

Creates a workflow and version 1. Body:

```json
{
  "name":"Example",
  "description":"A short description",
  "nodes":[{"id":"start","type":"customInput","position":{"x":50,"y":80},"data":{"inputName":"input"}}],
  "edges":[]
}
```

Limits are 500 nodes, 1000 edges, 160-character names and 4000-character descriptions.

### `GET /workflows/{id}`, `PUT /workflows/{id}`

Fetch or replace a workflow. Update persists a new version snapshot when the graph, name, or description changes. Other users receive `404`.

### `POST /workflows/{id}/duplicate`

Creates an owned copy with its own initial version.

### `DELETE /workflows/{id}`

Deletes a workflow and its dependent graph/version/execution records. Returns `204`.

### `GET /workflows/{id}/versions`

Lists version numbers and timestamps in descending order. Snapshot restore is not exposed yet.

### `GET /templates`

Returns five sample templates; AI and email actions are safe simulated defaults.

## Executions

### `POST /workflows/{id}/run`

Starts a workflow. Optional `Idempotency-Key` header scopes duplicate prevention to the owner and workflow. Body:

```json
{"input":{"input":"Example text","score":0.8}}
```

Returns `202` with the execution resource. This service currently uses an in-process background task; the endpoint is not backed by Celery.

### `GET /executions?limit=20`

Lists the caller's latest executions. `limit` is clamped to 1–100.

### `GET /executions/{id}`

Returns status, input/output, error, duration, workflow name, and node-level status/input/output/error/duration/attempt count. Other users receive `404`.

### `GET /dashboard/stats`

Returns workflow count, total/success/failed execution counts, average successful duration in milliseconds, and success percentage. These values are computed from stored execution rows; no performance estimates are fabricated.

## Status codes

- `200`: successful read/update
- `201`: account/workflow created
- `202`: execution queued
- `204`: workflow deleted
- `401`: missing/invalid/expired token or invalid credentials
- `404`: resource absent or not owned by the current user
- `409`: duplicate account email
- `422`: Pydantic or graph validation error

## Known API gaps

Cancellation, pause/resume, approval decisions, WebSockets, credential management, password reset, role administration, pagination cursors, and rate limiting are not implemented. OpenAPI describes only the shipped routes.
