# FlowPilot database

## Runtime configuration

`FLOWPILOT_DATABASE_URL` selects the SQLAlchemy database. When unset, the app uses `backend/flowpilot.db` (SQLite). PostgreSQL URLs use the included `psycopg` driver, for example:

```text
postgresql+psycopg://<user>:<password>@<host>:5432/<database>
```

The local database file is ignored by Git. `Base.metadata.create_all()` creates missing tables on startup for a first-run demo. The initial Alembic migration is in `backend/migrations/versions/001_initial_schema.py`; use `alembic upgrade head` for migration-led setup and future schema upgrades.

## Entity relationships

```text
User 1 ─── * Workflow 1 ─── * WorkflowNode
  │                 ├────── * WorkflowEdge
  │                 ├────── * WorkflowVersion
  │                 └────── * Execution 1 ─── * NodeExecution
  ├────── * Credential
  └────── * AuditLog
Execution 1 ─── * ApprovalRequest
```

| Table | Important fields and purpose |
| --- | --- |
| `users` | Unique indexed email, PBKDF2 hash, display name, role, creation time |
| `workflows` | Owner FK, name/description, created/updated times; owner/update index |
| `workflow_nodes` | Workflow FK, unique `(workflow_id, node_id)`, type, JSON data and position |
| `workflow_edges` | Workflow FK, unique `(workflow_id, edge_id)`, source/target node IDs and handle IDs |
| `workflow_versions` | Workflow FK, unique workflow/version pair, full JSON snapshot and timestamp |
| `executions` | Workflow and owner FKs, optional idempotency key, lifecycle status, input/output JSON, error, duration and timestamps |
| `node_executions` | Execution FK, node ID, status, input/output JSON, error, duration, attempts |
| `approval_requests` | Execution FK, node ID, decision state and creation time; model reserved for real approval flow |
| `credentials` | Owner FK, name and ciphertext field; no API writes credentials in this release |
| `audit_logs` | Optional owner FK, action, resource identity, outcome, timestamp |

Foreign keys use cascade behavior where child data belongs to a parent; SQLite enables foreign-key enforcement on each connection. The ORM persists workflow graph components as separate rows. A version snapshot is intentionally denormalized JSON so it represents the complete graph at a point in time.

## Integrity, indexes, and transactions

- User email is unique; email input is trimmed and lowercased before insert.
- Node, edge, and version identifiers are unique within their owning workflow.
- Graph validation rejects duplicate node IDs, duplicate edge-handle tuples, unresolved endpoints, and cycles before writes.
- Owner-scoped reads are part of the query predicate, not a later UI filter.
- Workflow create/update, graph replacement, version insertion, and audit event are committed in a database transaction.
- Execution and node status/output updates are committed as execution proceeds so a client can inspect progress. The current in-process queue is not durable across process termination.
- Indexes cover workflow owner/update time, workflow-owned graph rows, workflow version ordering, user executions by creation time, node executions by parent execution, and owner lookup for credentials/audit records.

## Security notes

Passwords are salted hashes, not reversible encryption. There is currently no endpoint for integration secrets; the `credentials.ciphertext` column is only a schema reservation and must not be treated as an implemented encryption feature. Before storing real secrets, add envelope encryption with a key managed outside the database, rotate keys, redact logs, restrict access, and test restore procedures.

Back up SQLite by copying it only when the service is stopped or by using SQLite's online backup API. For PostgreSQL, configure managed backups and restore drills. Do not commit database files, connection strings, or secret values.
