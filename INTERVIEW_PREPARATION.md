# FlowPilot interview preparation

## Complete project explanation

FlowPilot is a visual workflow automation prototype built by extending an existing React Flow pipeline editor. A user registers, creates a graph from draggable nodes, configures node data, connects steps, and saves the graph to a FastAPI service. The server stores each graph in normalized SQLAlchemy tables, validates it as a directed acyclic graph, snapshots meaningful edits, and executes a run against the saved version. Execution results are persisted both at workflow level and per node, so the UI can show status, timing, input/output, and errors.

The project is intentionally optimized for a no-cost local demonstration: SQLite is the default, AI is simulated unless a Gemini key and provider setting are explicitly supplied, and emails are always drafts. This is a complete vertical slice of login → workflow creation → persistence → graph execution → displayed result. It is not a claim that the distributed production platform is finished: Celery/Redis, WebSockets, human decision queues, cancellation/resume, encrypted credential management, frontend TypeScript, and browser E2E tests remain future work.

## Architecture decisions and trade-offs

- **Keep the existing React Flow editor:** preserves working custom nodes and makes the upgrade incremental. The cost is retaining JavaScript and bespoke CSS instead of migrating immediately to TypeScript, Tailwind, shadcn, TanStack Query, and Recharts.
- **FastAPI + SQLAlchemy:** typed request validation and a conventional relational persistence layer provide a clear service boundary. The API remains synchronous for DB work to keep SQLite use simple.
- **SQLite by default, PostgreSQL supported by URL:** zero service setup and low memory usage for the stated Windows laptop. PostgreSQL needs deployment configuration and its optional Compose profile; production behavior has not been load-tested.
- **Normalized graph rows plus version JSON snapshots:** node/edge rows can be queried and constraints/indexes applied; a full snapshot makes each workflow revision self-contained. JSON graph fields need explicit schema evolution when node settings change.
- **Topological layers and bounded thread pools:** dependencies are respected while independent node evaluators can run concurrently. A thread pool is not a durable distributed queue and all execution is lost if the API process exits.
- **REST polling for run progress:** no additional infrastructure or long-lived connection is needed for a demo. It costs repeated requests and is not a substitute for WebSockets at scale.
- **Mock AI default:** deterministic task-shaped responses allow demos and tests without paid accounts. `simulated: true` is included in outputs to prevent mock responses being mistaken for model results.
- **No arbitrary code node:** nodes are a fixed allowlisted set of built-in operations. Conditions parse a small expression grammar rather than calling `eval`.
- **Safe external-action defaults:** email is never sent. HTTP is simulated unless an exact host is allowlisted and passes HTTPS/public-address checks.

## Database schema explanation

`users` stores normalized unique email, password hash, role, and profile name. `workflows` belongs to one owner. `workflow_nodes` and `workflow_edges` store the graph in separate rows and enforce identifiers unique within a workflow. `workflow_versions` stores an ordered, immutable JSON snapshot. `executions` records owner, workflow, input, output, status, idempotency key, timing, and error. `node_executions` records each node's state and attempts. `approval_requests`, `credentials`, and `audit_logs` are modeled for future growth, but approval is simulated and the credential table is not exposed as an encrypted secrets API.

Important indexes support owner-scoped workflow listing, execution history, graph lookup, version ordering, and child execution lookup. Foreign keys cascade dependent data and SQLite foreign-key enforcement is enabled. Workflow replacement and version/audit insertion are committed in the same transaction. Execution state is committed incrementally to make progress observable.

## Execution engine explanation

`graph_layers` first checks non-empty unique node IDs, edge endpoints, duplicate handles, and cycles. Kahn's algorithm repeatedly collects zero-indegree nodes as a layer. Each layer's nodes are submitted to a thread pool with a maximum of four workers; the next layer waits for all current results. Incoming edges select a predecessor output handle and map it to the destination handle name. Conditional outputs select a branch and unselected paths are marked skipped.

`_run_node` implements known operations only: input, text interpolation, task-oriented mock/Gemini AI, safe comparison conditions, transformations, capped delay, optionally allowlisted HTTPS, simulated approval/email, and output. `_run_node_with_retry` honors a bounded retry setting (at most three retries) and persists attempts. An exception marks the run failed and records the failing node. Each successful node writes its input, output, and duration to `node_executions`.

`run_execution` currently runs as a FastAPI in-process `BackgroundTasks` callback. The HTTP response is asynchronous from the browser's point of view, but the job is not durable or distributed. A real deployment should move scheduling and retry ownership to Celery/Redis, persist checkpoints/leases, make side effects idempotent, and recover queued/running jobs after worker restart.

## Frontend-to-backend data flow

1. `App.js` handles account state, dashboard data, templates, workflow actions, and profile/theme controls.
2. `api.js` builds authenticated JSON requests and stores access/refresh tokens in browser local storage for this demo.
3. `Editor.js` loads workflow graph/version history, uses Zustand-backed autosave, starts test runs, polls them, and supports JSON import/export and undo/redo.
4. `ui.js` renders React Flow, custom node types, drag/drop, zoom/minimap, and cycle-aware connections.
5. Node components use `useNodeField.js` or the existing text-node store updates so edits become graph data rather than transient component state.
6. FastAPI authorizes the owner, validates and writes the graph, then returns run status. The browser requests `/executions/{id}` until completion.

## Important functions and responsibilities

| Function or symbol | Responsibility |
| --- | --- |
| `current_user` (`backend/main.py`) | Verifies access-token claims and resolves the active user |
| `_owned_workflow` (`backend/main.py`) | Applies owner filtering for workflow resource access |
| `_replace_graph` (`backend/main.py`) | Replaces normalized node/edge rows during an update |
| `_save_version` (`backend/main.py`) | Appends a complete snapshot for a meaningful workflow revision |
| `start_execution` (`backend/main.py`) | Enforces workflow ownership/idempotency and schedules a persisted run |
| `graph_layers` (`backend/engine.py`) | Validates graph structure and returns topological execution layers |
| `run_execution` (`backend/engine.py`) | Runs layers, records node states, catches execution errors, and closes the run |
| `_run_node_with_retry` (`backend/engine.py`) | Applies the configured retry limit and measures node runtime |
| `_run_node` (`backend/engine.py`) | Dispatches only known, built-in node types |
| `_public_http_request` (`backend/engine.py`) | Enforces explicit hostname allowlisting, public IP resolution, TLS, and bounded reads |
| `hash_password` / `verify_password` (`backend/security.py`) | Salt and verify PBKDF2 password hashes |
| `create_token` / `decode_token` (`backend/security.py`) | Sign and verify short-lived access and refresh JWTs |
| `request` (`frontend/src/api.js`) | Adds bearer auth, parses API errors, and sends requests to configured API URL |
| `canConnectWithoutCycle` (`frontend/src/graph.js`) | Rejects self-loops and edges that would create a cycle in the canvas |
| `useNodeField` (`frontend/src/nodes/useNodeField.js`) | Keeps node settings in the shared graph state for persistence |
| Zustand `undo` / `redo` (`frontend/src/store.js`) | Restores the previous/next node-edge snapshot |

## 50 technical interview questions with answers

### Product and architecture

1. **What problem does FlowPilot solve?**  
   It lets a user express a small automation as connected nodes instead of writing a bespoke integration for every sequence. The prototype demonstrates the whole path from visual editing to durable workflow and execution records.

2. **Why preserve the original Pipeline Builder instead of rewriting it?**  
   The starting React Flow canvas and custom nodes already worked, so preserving them reduced migration risk and let the feature work focus on persistence and execution. The trade-off is that the frontend remains JavaScript and has styling/tooling debt.

3. **What are the main services?**  
   There is one React browser app and one FastAPI service backed by SQLAlchemy. The local default has no separate queue, cache, or AI service.

4. **Why is the local stack intentionally small?**  
   The stated laptop has 8 GB RAM and local demonstration should not require paid services. SQLite, one API process, and simulated AI make the initial path inexpensive and easy to reproduce.

5. **Which requirements are not complete?**  
   Celery/Redis, WebSockets, true human approvals, cancellation/resume/recovery, encrypted credential management, a TypeScript migration, component/E2E suites, and production hardening are explicitly incomplete. I would not describe the current in-process runner as a durable production queue.

6. **How would you evolve this to multiple API replicas?**  
   Move execution scheduling to a durable broker and workers, move data to managed PostgreSQL, make all operations owner-scoped, and publish run events through a shared broker. Add rate limits, quotas, worker leases, observability, and deployment migrations.

7. **Why REST polling instead of WebSockets?**  
   Polling is simpler to secure and operate in a small local demo and works with the current REST resources. It is less efficient at high concurrency, so server-sent events or authenticated WebSockets are a natural follow-up.

8. **Why use a mock AI provider?**  
   The mock provider makes the sample workflows useful without exposing keys or incurring API charges. Its outputs are explicitly marked simulated; it is not intended to measure model quality.

9. **Why are emails not sent?**  
   A workflow can create a sample draft, but no mail integration exists. This prevents a template from causing a real external side effect without explicit confirmation and credential handling.

10. **What is the main architectural trade-off?**  
    The project favors a complete, inspectable local vertical slice over infrastructure breadth. That choice makes the app demoable today but leaves queue durability and production controls for the next phase.

### Authentication and security

11. **How are passwords stored?**  
    Passwords are never stored as plaintext. The implementation uses a random salt and PBKDF2-HMAC-SHA256 with 310,000 iterations, then compares the derived digest with a constant-time comparison.

12. **How does a JWT work here?**  
    The server signs a compact HS256 token containing subject, role, token type, and expiry. Access and refresh types are checked separately so a refresh token cannot be used as an API access token.

13. **What happens if no JWT secret is configured?**  
    A random process-local secret is generated so a new local install still runs. Tokens become invalid after restart; deployments should configure a stable random secret through a secret manager.

14. **How is user data isolated?**  
    Authenticated IDs are used in the SQL predicates for workflow and execution reads. Requests for resources owned by another user return 404 rather than returning the data or revealing the owner's identity.

15. **Is role-based access control complete?**  
    The user and role are stored and the role is included in signed claims, but no privileged administrative endpoints have been added. The current app is a single-owner personal workspace, not a multi-role organization product.

16. **What are the risks of browser local storage for tokens?**  
    Any script executing in the origin could read the token. A production version should prefer Secure, HttpOnly, SameSite cookies, add CSRF protection where needed, enforce CSP, and carefully control third-party scripts.

17. **How do you reduce SSRF risk in HTTP nodes?**  
    Outbound calls are disabled by default. When enabled they require an exact host allowlist, HTTPS/443, public DNS answers only, IP-pinned connection, TLS host verification, no redirect following, and bounded response reads.

18. **Can a user run arbitrary code in a node?**  
    No. There is no code node and no call to `eval`; conditions use a restricted comparison grammar, and the executor dispatches a fixed set of node types.

19. **Are integration credentials encrypted?**  
    Not yet. A schema field is reserved, but the app has no credential API or encryption implementation. Before real integrations, use envelope encryption with a key manager and add rotation, redaction, and audit controls.

20. **What other auth protections would a public deployment need?**  
    Add login/registration rate limiting, email verification, password reset, secure cookie policy, key rotation, audit retention, account lockout policy, and monitoring for abuse. Also review dependency updates and security headers.

### Data and persistence

21. **Why a relational database?**  
    Users, workflows, executions, and audit records have clear ownership and lifecycle relationships, and transactional updates matter. JSON columns/snapshots are used only for flexible node configuration and immutable graph history.

22. **Why SQLite locally and PostgreSQL in deployment?**  
    SQLite avoids another local service and port conflict for the demo. SQLAlchemy permits a PostgreSQL URL for deployment, but PostgreSQL-specific behavior still needs integration testing before claiming production certification.

23. **Why store nodes and edges separately?**  
    Separate rows enable indexes, constraints, and direct graph loading while a workflow revision can be queried as a normalized object. Node config and positions remain JSON because node types have different settings.

24. **Why also save a JSON version snapshot?**  
    A version should be a self-contained historical graph. Reconstructing an old version from mutable node and edge rows would otherwise be impossible.

25. **What happens during workflow update?**  
    The API validates first, remembers the current graph/name, replaces node and edge rows, appends a version if something changed, writes an audit record, and commits the transaction. A validation or database error prevents a partial graph replacement.

26. **How is duplicate execution prevented?**  
    The caller may supply an idempotency key. A database uniqueness constraint scopes it to the owner and workflow, and the API returns the existing execution when a duplicate arrives.

27. **What indexes matter most?**  
    Owner plus workflow update time supports the dashboard list; owner plus execution time supports history; workflow IDs index node/edge/version rows; execution IDs index node runs. These match the common ownership and parent lookup paths.

28. **How is schema change handled?**  
    Alembic is configured with an initial schema migration. The app also runs metadata `create_all` for a first local start; subsequent production changes should be authored as explicit migrations and applied in a release step.

29. **How should the SQLite file be backed up?**  
    Use SQLite's online backup mechanism or stop writes before copying the file. For production, use PostgreSQL-managed backup/point-in-time recovery and test restores rather than relying on a developer workstation.

30. **What is missing from version history?**  
    Versions are listed and persisted, but the UI does not yet inspect diffs or restore a previous snapshot. A next version should add immutable audit semantics, retention, and an explicit restore operation.

### Execution engine and AI

31. **How does the executor determine node order?**  
    Kahn's topological algorithm tracks in-degrees and emits all currently ready nodes as a layer. If the number processed is smaller than the node count, the graph has a cycle and is rejected.

32. **How are parallel steps handled?**  
    Nodes in a topological layer have no unmet dependencies on one another, so the runner evaluates them concurrently using a bounded thread pool. It waits for that layer to finish before using outputs in the next one.

33. **How does data move over an edge?**  
    The source handle selects an output key, and the target handle (with the node ID prefix removed) names an input key. The node evaluator receives those values along with the top-level run input.

34. **How does branching work?**  
    A condition returns boolean `true` and `false` outputs. The executor checks the edge's branch handle and marks the unselected branch and dependent descendants as skipped.

35. **How are retries limited?**  
    Each node can request retries in its data, clamped to at most three retries after the first attempt. Failures are recorded on the node and execution; external effects should still be idempotent before retrying them.

36. **Are node timeouts configurable?**  
    Not as a general per-node setting. Gemini and outbound HTTP have fixed request timeouts, and delay is capped at two seconds; a production worker should apply explicit per-node deadlines and cancellation.

37. **What does idempotency guarantee?**  
    It prevents duplicate run records when the same scoped key is reused, including concurrent requests due to a unique constraint. It does not make third-party side effects exactly-once; such integrations need their own idempotency strategy.

38. **What happens on a node failure?**  
    The runner stops downstream scheduling, persists the failing node's error and attempts, marks other still-running records skipped, and closes the execution as failed. A future distributed runner must also recover from worker/process loss.

39. **How is mock AI output distinguished from real AI?**  
    Mock node output includes `provider: "mock"` and `simulated: true`, and the UI displays the simulated tag. Gemini is selected only by `FLOWPILOT_AI_PROVIDER=gemini` with `GEMINI_API_KEY` configured.

40. **What AI usage tracking exists?**  
    When Gemini responds, prompt/completion/total token counts are attached to its persisted node output. The project does not yet aggregate usage across accounts or enforce budgets.

### Frontend, testing, and operations

41. **Why Zustand?**  
    The existing graph already used Zustand and the node editor needs shared node/edge state without threading props through each component. It also makes undo/redo and node field updates straightforward.

42. **How does the UI prevent circular connections?**  
    Before adding an edge, `canConnectWithoutCycle` traverses from the proposed target through existing outgoing edges. If it can reach the source, or the source equals the target, the connection is rejected.

43. **How does autosave behave?**  
    Graph/name changes reset a short debounce timer and save to the workflow API after the user pauses. Save state is visible; failed writes raise a toast and leave the workflow available for retry.

44. **What frontend tests exist?**  
    A focused Jest test covers cycle rejection and valid connections, and the build verifies the app compiles. There are no full React component, browser, or end-to-end suites yet.

45. **What backend tests exist?**  
    Pytest with FastAPI's TestClient covers registration/login/refresh/profile, ownership isolation, version snapshots, DAG failures, run output/idempotency, branching, and retries. It uses a temporary SQLite database.

46. **How can local startup avoid port conflicts?**  
    Use React on 5173 and FastAPI on 8000. The default app does not require PostgreSQL; the optional Compose PostgreSQL profile binds host port 5433 rather than 5432.

47. **What is in the Docker setup?**  
    A Python API image and a multi-stage React/Nginx frontend, with Compose health checks and a named SQLite data volume. PostgreSQL is an optional profile; Redis/Celery are not in the shipped runtime.

48. **How does CI validate changes?**  
    GitHub Actions installs Python development requirements and runs pytest, then installs frontend packages, runs Jest without watch mode, and creates a production build. It does not deploy or certify a live cloud stack.

49. **What operational failure cases should be tested next?**  
    Worker restart during a run, DB connection loss, concurrent duplicate requests, expired refresh tokens, schema upgrade rollback, Gemini quota/network failure, DNS/allowlist rejection, oversized HTTP response, and user deletion/cascade behavior.

50. **What would you implement next?**  
    Add durable Celery workers with Redis, a recovery/checkpoint model, true approval pause/resume and cancellation, then WebSocket/SSE updates. Next, move to explicit production migrations, encrypted credentials, security hardening, TypeScript conversion, component/E2E coverage, and load testing.

## Common failures and troubleshooting

| Symptom | Likely cause | Check |
| --- | --- | --- |
| Browser says API is unreachable | API is not listening on 8000 or wrong `REACT_APP_API_URL` | Open `http://localhost:8000/health`; inspect `frontend/.env.local` and restart React |
| Login token fails after API restart | Signing key was generated temporarily | Set the same `FLOWPILOT_JWT_SECRET` before each API start |
| Frontend page is unavailable | Port 5173 is occupied or npm dependencies are missing | Check terminal output; free the port intentionally or use the Docker option |
| Workflow save returns 422 | Invalid/duplicate node ID, cyclic graph, or unknown edge endpoint | Inspect graph JSON and the API error detail |
| Run fails at a node | Invalid condition/configuration, unsupported node type, disabled HTTP host, or provider failure | Open the execution detail panel and inspect node error/input |
| AI run says key is missing | Gemini was selected without its key | Restore `FLOWPILOT_AI_PROVIDER=mock` or set `GEMINI_API_KEY` securely |
| HTTP node remains simulated | No outbound allowlist is configured | This is the safe default; set an exact HTTPS host allowlist only when needed |
| Compose PostgreSQL won't start | Placeholder password or invalid DB URL | Set `POSTGRES_PASSWORD` and URL-encode special characters in the SQLAlchemy URL |
| Migration cannot find modules | Alembic launched from the wrong working directory | Run `alembic upgrade head` from `backend` |
| SQLite says database locked | Multiple processes are writing to the same file | Use one local API process; move concurrent workloads to PostgreSQL |

## Five-minute project demonstration

1. **0:00–0:35 — Problem and boundary.** Introduce FlowPilot as a visual workflow builder and state that this demo uses local SQLite and simulated AI/email by default.
2. **0:35–1:05 — Authentication/dashboard.** Register a demo account. Point out the workflow/run statistics and empty-state guidance.
3. **1:05–1:40 — Start from a template.** Choose “AI Customer Support Automation” and explain that the template creates a real persisted graph, not a static mockup.
4. **1:40–2:35 — Inspect the canvas.** Open the template, show drag/drop node palette, editable node settings, handles, animated edges, minimap, zoom, and cycle-aware connections. Change a prompt and let autosave finish.
5. **2:35–3:25 — Run the workflow.** Enter sample input and click Run. Explain the topological layers, parallel independent work, input/output records, and visible simulated AI marker.
6. **3:25–4:00 — Inspect history.** Show node statuses, duration, output, and workflow version count. Mention that the app polls REST and does not yet use a durable task queue.
7. **4:00–4:30 — Safety.** Show the simulated email draft / no-send behavior and explain that real HTTP requires an explicit allowlist and Gemini is opt-in.
8. **4:30–5:00 — Architecture and next steps.** Summarize FastAPI, SQLAlchemy, SQLite/PostgreSQL URL support, and the next production steps: Celery/Redis, durable recovery, approvals, WebSockets, encrypted credentials, and E2E validation.
