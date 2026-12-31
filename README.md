# FlowPilot

FlowPilot is a self-hostable visual workflow builder based on the original Pipeline Builder React Flow canvas. It now includes a local FastAPI service for account authentication, user-owned workflow persistence, graph validation, version snapshots, and recorded executions.

## What works today

- Register, sign in, refresh a signed access token, update a profile, and isolate workflow and execution data by account.
- Create, search, edit, duplicate, delete, import, and export workflow JSON.
- Drag or keyboard-add nodes, configure their values, connect them, zoom, inspect a minimap, and use undo/redo plus copy/paste.
- Autosave workflows and keep graph/name snapshots when changes are saved.
- Validate directed acyclic graphs and reject cycles or unknown edge endpoints.
- Execute independent DAG layers concurrently, pass node outputs along edges, record node status/input/output/duration, retry a failing node, and reuse an idempotency key.
- Run mock AI tasks without paid credentials. Mock output is labeled as simulated. Gemini can be opted into with environment variables.
- Use sample templates for customer support, resume screening, sales qualification, email drafting, and document summaries. Email is a draft only; it is never sent.
- The Resume Screening Assistant compares a pasted or uploaded PDF, DOCX, or TXT resume with a separate job description using a local skill catalogue; it shows text evidence, requirements without evidence, and interview questions, and downloads a report without scoring or ranking candidates.
- Run local development on frontend port 5173 and API port 8000. The default database is a local SQLite file.

## Local setup (Windows PowerShell)

Use two terminals. These steps do not need Docker, PostgreSQL, Redis, or an API key.

**Terminal 1 — API**

```powershell
Set-Location C:\Users\HP\Pipeline_Builder
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements-dev.txt
$env:FLOWPILOT_JWT_SECRET = (python -c "import secrets; print(secrets.token_urlsafe(48))")
Set-Location backend
python -m uvicorn main:app --reload --port 8000
```

**Terminal 2 — frontend**

```powershell
Set-Location C:\Users\HP\Pipeline_Builder\frontend
Copy-Item .env.example .env.local
npm install
npm start
```

Open [http://localhost:5173](http://localhost:5173). The React app calls the API at `http://localhost:8000`; interactive API documentation is at [http://localhost:8000/docs](http://localhost:8000/docs). The database is stored at `backend\flowpilot.db`.

To keep the signing key across API restarts, set a stable, private `FLOWPILOT_JWT_SECRET` in that terminal or in a local `.env` file. Do not commit secrets.

## Tests and migrations

```powershell
Set-Location C:\Users\HP\Pipeline_Builder
python -m pytest backend\tests -q
Set-Location frontend
npm test -- --watchAll=false
npm run build
```

For the initial schema migration, run from the backend directory:

```powershell
Set-Location C:\Users\HP\Pipeline_Builder\backend
alembic upgrade head
```

The API also creates missing tables on startup for a convenient first run. For an existing installation, use Alembic before deploying schema changes.

## Docker

With Docker Desktop running:

```powershell
Set-Location C:\Users\HP\Pipeline_Builder
Copy-Item .env.example .env
$env:FLOWPILOT_JWT_SECRET = (python -c "import secrets; print(secrets.token_urlsafe(48))")
docker compose up --build
```

Open [http://localhost:5173](http://localhost:5173). The compose default stores SQLite data in a named volume and does not bind PostgreSQL's usual host port 5432. The optional PostgreSQL service uses host port 5433; see [DEPLOYMENT.md](./DEPLOYMENT.md) before enabling it.

## Node behavior

| Node | Local behavior |
| --- | --- |
| Manual trigger / input | Reads the run input or the configured sample value |
| Text input | Renders `{{variable}}` tokens using connected values |
| AI agent | Mock generation, email classification, customer support replies, sentiment, summary, or extraction; resume analysis runs locally with explicit skill evidence; Gemini is opt-in for supported AI tasks |
| HTTP request | Simulated unless a hostname is explicitly allowlisted; HTTPS/public-IP checks apply |
| If / else | Evaluates a small comparison expression and skips the unselected branch |
| Transform | Trim, uppercase, lowercase, JSON parse, or text length |
| Delay | Waits up to two seconds |
| Approval | Records an explicitly simulated approval (not a human review queue) |
| Email draft | Produces a simulated draft; never sends |
| Output | Exposes the connected value in the run result |

## Current limitations

This is a production-oriented **local demonstrator**, not a completed production service. Execution uses FastAPI in-process background tasks, not Celery/Redis; queued work is lost if the process stops. The UI polls the execution API; WebSockets, cancellation, durable pause/resume/recovery, and real human approval are not implemented. The database schema has normalized core entities, but credentials are not yet exposed through an encrypted integration-management API. Gemini integration and allowlisted outbound HTTP are opt-in and need deployment-specific testing. Frontend source remains JavaScript and uses the existing CSS/React Flow/Zustand stack; TypeScript, Tailwind/shadcn, TanStack Query, and Recharts have not been introduced. See [ARCHITECTURE.md](./ARCHITECTURE.md) for decisions and gaps.

## Project docs

- [Architecture and implementation boundaries](./ARCHITECTURE.md)
- [Database schema](./DATABASE.md)
- [API reference](./API_DOCUMENTATION.md)
- [Deployment guide](./DEPLOYMENT.md)
- [Interview preparation](./INTERVIEW_PREPARATION.md)
