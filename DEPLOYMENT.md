# Deployment

## Supported local setup

The lowest-resource setup uses the React development server, one FastAPI process, and SQLite. It requires no Docker services, PostgreSQL, Redis, or third-party AI key. The exact Windows steps are in [README.md](./README.md).

## Docker Compose

Requirements: Docker Desktop with Compose v2. Default compose starts one API and one Nginx-served frontend; SQLite persists in the `flowpilot-data` named volume.

```powershell
Set-Location C:\Users\HP\Pipeline_Builder
Copy-Item .env.example .env
$env:FLOWPILOT_JWT_SECRET = (python -c "import secrets; print(secrets.token_urlsafe(48))")
docker compose up --build
```

- Frontend: `http://localhost:5173`
- API and health: `http://localhost:8000`, `http://localhost:8000/health`
- API docs: `http://localhost:8000/docs`

PostgreSQL is optional and binds to host port **5433**, not 5432. To use it, replace the placeholder `POSTGRES_PASSWORD` in `.env`, use the Compose DNS hostname in the backend URL, then start the profile:

```powershell
$env:FLOWPILOT_DATABASE_URL = "postgresql+psycopg://flowpilot:<URL-ENCODED-PASSWORD>@postgres:5432/flowpilot"
docker compose --profile postgres up --build
```

Run a schema migration when needed:

```powershell
docker compose exec backend alembic upgrade head
```

PostgreSQL in Compose is a lightweight development service, not a recommendation for storing production user data on a laptop. Do not run `docker compose down -v` if you need to retain named-volume data; the app setup does not delete existing containers, volumes, or databases.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `FLOWPILOT_DATABASE_URL` | Local SQLite file | SQLAlchemy URL; PostgreSQL support uses `postgresql+psycopg://...` |
| `FLOWPILOT_JWT_SECRET` | Random process-local key | HS256 signing key; configure a long random stable value for deployments |
| `FLOWPILOT_AI_PROVIDER` | `mock` | `mock` or `gemini` |
| `FLOWPILOT_GEMINI_MODEL` | `gemini-3.5-flash-lite` | Stable Gemini text model when the provider is enabled |
| `GEMINI_API_KEY` | Unset | Required only when explicitly selecting Gemini |
| `FLOWPILOT_HTTP_ALLOWLIST` | Empty | Comma-separated exact hostnames permitted for outbound HTTPS nodes |
| `POSTGRES_USER` | `flowpilot` | Optional Compose PostgreSQL profile user |
| `POSTGRES_PASSWORD` | No safe production default | Required by the Compose file before its PostgreSQL profile is enabled |
| `REACT_APP_API_URL` | `http://localhost:8000` | Browser-visible API URL, compiled into the frontend bundle |

Keep real values in an untracked `.env` or a managed secret store. A frontend `REACT_APP_*` value is public once built and must never contain credentials.

The local backend loads the repository-root `.env` with `python-dotenv`; Docker Compose passes the same values into the container. Gemini uses the official `google-genai` SDK. API errors, including invalid credentials, timeouts, and quota limits, fail the workflow instead of falling back to mock output.

## GitHub Actions

`.github/workflows/ci.yml` runs pytest, the frontend component/unit test runner, and a production frontend build on pushes and pull requests. It does not deploy automatically. Add a protected deployment job only after supplying cloud credentials via repository/environment secrets and defining a release policy.

## AWS EC2 deployment outline

1. Create a small Ubuntu LTS EC2 instance sized for the expected single-process demo workload. Restrict SSH to a trusted source; allow only 80/443 from the internet. Do not expose port 8000, PostgreSQL, or Redis publicly.
2. Install Docker Engine and the Compose plugin using AWS's current Ubuntu instructions. Add a deployment user to the Docker group only if its privilege implications are accepted.
3. Clone the repository over SSH, create an instance-local `.env`, and set a random stable `FLOWPILOT_JWT_SECRET`. Do not put secrets in the repository or image.
4. Build/run the Compose stack and verify `/health` and the frontend. Use an HTTPS reverse proxy or an AWS load balancer with a managed certificate; the sample Nginx container serves HTTP and is not a TLS termination configuration.
5. Use PostgreSQL on a private subnet or a managed database for persistent multi-user use. Configure backups, security groups, TLS, least-privilege DB access, and restore tests. Do not expose Compose's optional DB port to the internet.
6. Configure logging/metrics and alerts, rotate secrets, review outbound HTTP allowlists, and set resource limits before accepting external traffic.
7. Before each release, take a database backup, deploy a tested image, run Alembic migrations as a controlled step, verify health, and maintain a rollback plan.

The code currently has no hardened EC2 deployment automation, TLS setup, production user management, durable Celery queue, WebSocket scaling, centralized logs, or metrics. The steps above are an operational outline, not a claim that production launch has been validated.
