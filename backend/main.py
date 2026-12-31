import base64
import json
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from database import (
    AuditLog,
    Base,
    Execution,
    InvoiceRecord,
    MonitorCheck,
    MonitorIncident,
    MonitorSchedule,
    NodeExecution,
    SessionLocal,
    User,
    Workflow,
    WorkflowEdge,
    WorkflowNode,
    WorkflowVersion,
    engine,
)
from engine import WorkflowValidationError, graph_layers, run_execution
from email_drafting import list_email_templates
from invoice_processor import (
    generate_sample_invoice_pdf,
    invoices_to_csv,
    invoices_to_xlsx,
    list_sample_invoices,
    serialize_invoice,
)
from lead_qualification import DEFAULT_SCORING_CONFIG, lead_results_to_csv
from security import create_token, decode_token, hash_password, verify_password
from website_monitor import (
    MonitorScheduler,
    serialize_incident,
    serialize_schedule,
    validate_public_url,
)

monitor_scheduler = MonitorScheduler(poll_seconds=15.0)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    monitor_scheduler.start()
    try:
        yield
    finally:
        monitor_scheduler.stop()


app = FastAPI(title="FlowPilot API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
bearer = HTTPBearer(auto_error=False)
SUPPORTED_NODE_TYPES = {
    "customInput",
    "customOutput",
    "text",
    "llm",
    "condition",
    "filter",
    "delay",
    "api",
    "email",
    "approval",
    "merge",
    "websiteMonitor",
    "invoiceProcessor",
}


class Registration(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class Login(BaseModel):
    email: str
    password: str


class ProfileUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class WorkflowPayload(BaseModel):
    name: str = Field(default="Untitled workflow", min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    nodes: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    edges: list[dict[str, Any]] = Field(default_factory=list, max_length=1000)


class RunPayload(BaseModel):
    input: dict[str, Any] = Field(default_factory=dict)


class PipelinePayload(BaseModel):
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)


class MonitorSchedulePayload(BaseModel):
    workflow_id: int
    url: str = Field(min_length=4, max_length=2048)
    approved_domains: str = Field(default="", max_length=2000)
    interval_seconds: int = Field(default=300, ge=30, le=86400)
    timeout_seconds: float = Field(default=8.0, ge=1.0, le=20.0)
    max_retries: int = Field(default=3, ge=0, le=3)
    enabled: bool = True


class MonitorSchedulePatch(BaseModel):
    interval_seconds: int | None = Field(default=None, ge=30, le=86400)
    enabled: bool | None = None
    approved_domains: str | None = None
    max_retries: int | None = Field(default=None, ge=0, le=3)


class InvoiceReviewPayload(BaseModel):
    status: str
    notes: str = Field(default="", max_length=2000)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    try:
        claims = decode_token(credentials.credentials)
        user = db.get(User, int(claims["sub"]))
    except (ValueError, KeyError, TypeError):
        user = None
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired access token.")
    return user


def _user_json(user: User) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name, "role": user.role}


def _tokens(user: User) -> dict:
    return {
        "access_token": create_token(user.id, user.role, "access", 900),
        "refresh_token": create_token(user.id, user.role, "refresh", 604800),
        "token_type": "bearer",
    }


@app.get("/")
def read_root():
    return {"name": "FlowPilot API", "status": "ok"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/auth/register", status_code=201)
def register(payload: Registration, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    user = User(email=email, name=payload.name.strip(), password_hash=hash_password(payload.password))
    if not user.name:
        raise HTTPException(status_code=422, detail="Name cannot be blank.")
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
    db.refresh(user)
    db.add(AuditLog(owner_id=user.id, action="user.registered", resource_type="user", resource_id=str(user.id)))
    db.commit()
    return {**_tokens(user), "user": _user_json(user)}


@app.post("/auth/login")
def login(payload: Login, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    return {**_tokens(user), "user": _user_json(user)}


@app.post("/auth/refresh")
def refresh_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Refresh token required.")
    try:
        claims = decode_token(credentials.credentials, "refresh")
        user = db.get(User, int(claims["sub"]))
    except (ValueError, KeyError, TypeError):
        user = None
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token.")
    return _tokens(user)


@app.get("/auth/me")
def get_profile(user: User = Depends(current_user)):
    return _user_json(user)


@app.patch("/auth/me")
def update_profile(payload: ProfileUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.name = payload.name.strip()
    if not user.name:
        raise HTTPException(status_code=422, detail="Name cannot be blank.")
    db.commit()
    return _user_json(user)


@app.get("/templates")
def list_templates():
    return _templates()


@app.get("/email-templates")
def get_email_templates():
    return list_email_templates()


# ---------------------------------------------------------------------------
# Website Uptime Monitoring Endpoints
# ---------------------------------------------------------------------------

@app.get("/monitors/schedules")
def list_monitor_schedules(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(MonitorSchedule)
        .where(MonitorSchedule.owner_id == user.id)
        .order_by(desc(MonitorSchedule.created_at))
    ).all()
    return [serialize_schedule(row) for row in rows]


@app.post("/monitors/schedules", status_code=201)
def create_or_update_monitor_schedule(
    payload: MonitorSchedulePayload,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _owned_workflow(db, payload.workflow_id, user.id)
    try:
        normalized_url, *_ = validate_public_url(payload.url, payload.approved_domains)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    existing = db.scalar(
        select(MonitorSchedule).where(
            MonitorSchedule.owner_id == user.id,
            MonitorSchedule.workflow_id == payload.workflow_id,
            MonitorSchedule.url == normalized_url,
        )
    )
    now = datetime.now(timezone.utc)
    if existing:
        existing.approved_domains = payload.approved_domains
        existing.interval_seconds = payload.interval_seconds
        existing.timeout_seconds = payload.timeout_seconds
        existing.max_retries = payload.max_retries
        existing.enabled = payload.enabled
        existing.next_check_at = now + timedelta(seconds=payload.interval_seconds) if payload.enabled else None
        db.commit()
        db.refresh(existing)
        return serialize_schedule(existing)

    schedule = MonitorSchedule(
        owner_id=user.id,
        workflow_id=payload.workflow_id,
        url=normalized_url,
        approved_domains=payload.approved_domains,
        interval_seconds=payload.interval_seconds,
        timeout_seconds=payload.timeout_seconds,
        max_retries=payload.max_retries,
        enabled=payload.enabled,
        next_check_at=now + timedelta(seconds=payload.interval_seconds) if payload.enabled else None,
    )
    db.add(schedule)
    db.commit()
    db.refresh(schedule)
    return serialize_schedule(schedule)


@app.patch("/monitors/schedules/{schedule_id}")
def update_monitor_schedule(
    schedule_id: int,
    payload: MonitorSchedulePatch,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    schedule = db.scalar(
        select(MonitorSchedule).where(MonitorSchedule.id == schedule_id, MonitorSchedule.owner_id == user.id)
    )
    if not schedule:
        raise HTTPException(status_code=404, detail="Monitor schedule not found.")
    if payload.interval_seconds is not None:
        schedule.interval_seconds = payload.interval_seconds
    if payload.approved_domains is not None:
        schedule.approved_domains = payload.approved_domains
    if payload.max_retries is not None:
        schedule.max_retries = payload.max_retries
    if payload.enabled is not None:
        schedule.enabled = payload.enabled
        schedule.next_check_at = (
            datetime.now(timezone.utc) + timedelta(seconds=schedule.interval_seconds)
            if payload.enabled
            else None
        )
    db.commit()
    db.refresh(schedule)
    return serialize_schedule(schedule)


@app.delete("/monitors/schedules/{schedule_id}", status_code=204)
def delete_monitor_schedule(
    schedule_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    schedule = db.scalar(
        select(MonitorSchedule).where(MonitorSchedule.id == schedule_id, MonitorSchedule.owner_id == user.id)
    )
    if not schedule:
        raise HTTPException(status_code=404, detail="Monitor schedule not found.")
    db.delete(schedule)
    db.commit()


@app.get("/monitors/incidents")
def list_monitor_incidents(
    url: str | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    query = select(MonitorIncident).where(MonitorIncident.owner_id == user.id)
    if url:
        query = query.where(MonitorIncident.url == url)
    rows = db.scalars(query.order_by(desc(MonitorIncident.started_at)).limit(100)).all()
    return [serialize_incident(row) for row in rows]


@app.get("/monitors/summary")
def monitor_summary(
    url: str | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    query = select(MonitorCheck).where(MonitorCheck.owner_id == user.id)
    if url:
        query = query.where(MonitorCheck.url == url)
    checks = db.scalars(query.order_by(desc(MonitorCheck.checked_at)).limit(200)).all()
    total = len(checks)
    up_count = sum(1 for c in checks if c.is_up)
    latencies = [c.response_time_ms for c in checks]
    inc_query = select(MonitorIncident).where(MonitorIncident.owner_id == user.id)
    if url:
        inc_query = inc_query.where(MonitorIncident.url == url)
    incidents = db.scalars(inc_query.order_by(desc(MonitorIncident.started_at)).limit(30)).all()
    return {
        "url": url,
        "total_checks": total,
        "successful_checks": up_count,
        "failed_checks": total - up_count,
        "uptime_percentage": round((up_count / total) * 100, 2) if total else 0.0,
        "avg_response_time_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
        "history": [
            {
                "id": c.id,
                "url": c.url,
                "checked_at": c.checked_at.isoformat(),
                "response_time_ms": c.response_time_ms,
                "status_code": c.status_code,
                "is_up": c.is_up,
                "attempts": c.attempts,
                "error": c.error,
            }
            for c in reversed(checks[:30])
        ],
        "incidents": [serialize_incident(inc) for inc in incidents],
    }


# ---------------------------------------------------------------------------
# Automated Invoice Processing Endpoints
# ---------------------------------------------------------------------------

@app.get("/invoices")
def list_invoices(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(InvoiceRecord)
        .where(InvoiceRecord.owner_id == user.id)
        .order_by(desc(InvoiceRecord.created_at))
        .limit(200)
    ).all()
    return [serialize_invoice(row) for row in rows]


@app.post("/invoices/{invoice_id}/review")
def review_invoice(
    invoice_id: int,
    payload: InvoiceReviewPayload,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    status = payload.status.strip().lower()
    if status not in {"approved", "rejected", "pending_review"}:
        raise HTTPException(status_code=422, detail="Review status must be 'approved', 'rejected', or 'pending_review'.")
    row = db.scalar(
        select(InvoiceRecord).where(InvoiceRecord.id == invoice_id, InvoiceRecord.owner_id == user.id)
    )
    if not row:
        raise HTTPException(status_code=404, detail="Invoice record not found.")
    row.review_status = status
    row.review_notes = payload.notes.strip() or None
    row.reviewed_at = datetime.now(timezone.utc)
    _audit(db, user.id, f"invoice.{status}", "invoice", row.id)
    db.commit()
    db.refresh(row)
    return serialize_invoice(row)


@app.delete("/invoices/{invoice_id}", status_code=204)
def delete_invoice(invoice_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.scalar(
        select(InvoiceRecord).where(InvoiceRecord.id == invoice_id, InvoiceRecord.owner_id == user.id)
    )
    if not row:
        raise HTTPException(status_code=404, detail="Invoice record not found.")
    db.delete(row)
    db.commit()


@app.get("/invoices/export.csv")
def export_invoices_csv(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(InvoiceRecord)
        .where(InvoiceRecord.owner_id == user.id)
        .order_by(desc(InvoiceRecord.created_at))
        .limit(500)
    ).all()
    csv_text = invoices_to_csv([serialize_invoice(r) for r in rows])
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="flowpilot-invoices.csv"'},
    )


@app.get("/invoices/export.xlsx")
def export_invoices_xlsx(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(InvoiceRecord)
        .where(InvoiceRecord.owner_id == user.id)
        .order_by(desc(InvoiceRecord.created_at))
        .limit(500)
    ).all()
    xlsx_bytes = invoices_to_xlsx([serialize_invoice(r) for r in rows])
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="flowpilot-invoices.xlsx"'},
    )


@app.get("/invoices/samples")
def get_sample_invoices():
    return list_sample_invoices()


@app.get("/invoices/samples/{sample_id}.pdf")
def download_sample_invoice_pdf(sample_id: str):
    try:
        pdf_bytes, filename = generate_sample_invoice_pdf(sample_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/invoices/samples/{sample_id}/base64")
def get_sample_invoice_base64(sample_id: str):
    try:
        pdf_bytes, filename = generate_sample_invoice_pdf(sample_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "filename": filename,
        "content_base64": base64.b64encode(pdf_bytes).decode("ascii"),
    }


@app.get("/workflows")
def list_workflows(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Workflow).where(Workflow.owner_id == user.id).order_by(Workflow.updated_at.desc())).all()
    return [_workflow_json(db, row) for row in rows]


@app.post("/workflows", status_code=201)
def create_workflow(payload: WorkflowPayload, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _validate_graph(payload.nodes, payload.edges)
    workflow = Workflow(owner_id=user.id, name=payload.name.strip(), description=payload.description)
    if not workflow.name:
        raise HTTPException(status_code=422, detail="Workflow name cannot be blank.")
    db.add(workflow)
    db.flush()
    _replace_graph(db, workflow, payload.nodes, payload.edges)
    _save_version(db, workflow, payload.nodes, payload.edges)
    _audit(db, user.id, "workflow.created", "workflow", workflow.id)
    db.commit()
    return _workflow_json(db, workflow)


@app.get("/workflows/{workflow_id}")
def get_workflow(workflow_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _workflow_json(db, _owned_workflow(db, workflow_id, user.id))


@app.put("/workflows/{workflow_id}")
def update_workflow(workflow_id: int, payload: WorkflowPayload, user: User = Depends(current_user), db: Session = Depends(get_db)):
    workflow = _owned_workflow(db, workflow_id, user.id)
    _validate_graph(payload.nodes, payload.edges)
    old_nodes, old_edges = _workflow_graph(db, workflow.id)
    version_edges = [
        {key: edge.get(key) for key in ("id", "source", "target", "sourceHandle", "targetHandle", "type", "animated")}
        for edge in old_edges
    ]
    name_changed = workflow.name != payload.name.strip() or workflow.description != payload.description
    workflow.name = payload.name.strip()
    if not workflow.name:
        raise HTTPException(status_code=422, detail="Workflow name cannot be blank.")
    workflow.description = payload.description
    _replace_graph(db, workflow, payload.nodes, payload.edges)
    if name_changed or old_nodes != payload.nodes or version_edges != payload.edges:
        _save_version(db, workflow, payload.nodes, payload.edges)
    _audit(db, user.id, "workflow.updated", "workflow", workflow.id)
    db.commit()
    return _workflow_json(db, workflow)


@app.post("/workflows/{workflow_id}/duplicate", status_code=201)
def duplicate_workflow(workflow_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    source = _owned_workflow(db, workflow_id, user.id)
    nodes, edges = _workflow_graph(db, source.id)
    duplicate = Workflow(owner_id=user.id, name=f"{source.name} copy", description=source.description)
    db.add(duplicate)
    db.flush()
    _replace_graph(db, duplicate, nodes, edges)
    _save_version(db, duplicate, nodes, edges)
    _audit(db, user.id, "workflow.duplicated", "workflow", duplicate.id)
    db.commit()
    return _workflow_json(db, duplicate)


@app.delete("/workflows/{workflow_id}", status_code=204)
def delete_workflow(workflow_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    workflow = _owned_workflow(db, workflow_id, user.id)
    _audit(db, user.id, "workflow.deleted", "workflow", workflow.id)
    db.delete(workflow)
    db.commit()


@app.get("/workflows/{workflow_id}/versions")
def workflow_versions(workflow_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    workflow = _owned_workflow(db, workflow_id, user.id)
    rows = db.scalars(
        select(WorkflowVersion).where(WorkflowVersion.workflow_id == workflow.id).order_by(WorkflowVersion.version.desc())
    ).all()
    return [{"version": row.version, "created_at": row.created_at.isoformat()} for row in rows]


@app.post("/workflows/{workflow_id}/run", status_code=202)
def start_execution(
    workflow_id: int,
    payload: RunPayload,
    background_tasks: BackgroundTasks,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    workflow = _owned_workflow(db, workflow_id, user.id)
    if idempotency_key and len(idempotency_key) > 160:
        raise HTTPException(status_code=422, detail="Idempotency-Key must be at most 160 characters.")
    if idempotency_key:
        existing = db.scalar(
            select(Execution).where(
                Execution.owner_id == user.id,
                Execution.workflow_id == workflow.id,
                Execution.idempotency_key == idempotency_key,
            )
        )
        if existing:
            return _execution_json(db, existing)
    execution = Execution(
        workflow_id=workflow.id,
        owner_id=user.id,
        idempotency_key=idempotency_key,
        status="queued",
        input_data=json.dumps(payload.input),
    )
    db.add(execution)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if idempotency_key:
            existing = db.scalar(
                select(Execution).where(
                    Execution.owner_id == user.id,
                    Execution.workflow_id == workflow.id,
                    Execution.idempotency_key == idempotency_key,
                )
            )
            if existing:
                return _execution_json(db, existing)
        raise HTTPException(status_code=409, detail="Execution could not be created.")
    _audit(db, user.id, "execution.started", "execution", execution.id)
    db.commit()
    db.refresh(execution)
    background_tasks.add_task(run_execution, execution.id)
    return _execution_json(db, execution)


@app.get("/executions")
def list_executions(
    limit: int = 20,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Execution).where(Execution.owner_id == user.id).order_by(Execution.created_at.desc()).limit(min(max(limit, 1), 100))
    ).all()
    return [_execution_json(db, row) for row in rows]


@app.get("/executions/leads/export.csv")
def export_all_leads_csv(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Execution)
        .where(Execution.owner_id == user.id, Execution.status == "succeeded")
        .order_by(Execution.created_at.desc())
        .limit(500)
    ).all()
    records = []
    for execution in rows:
        lead_result = _extract_lead_qualification_output(execution)
        if not lead_result:
            continue
        workflow = db.get(Workflow, execution.workflow_id)
        records.append({
            "execution_id": execution.id,
            "workflow_name": workflow.name if workflow else "Deleted workflow",
            "created_at": execution.created_at.isoformat(),
            "result": lead_result,
        })
    csv_text = lead_results_to_csv(records)
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="flowpilot-lead-qualifications.csv"'},
    )


@app.get("/executions/{execution_id}/export.csv")
def export_execution_lead_csv(
    execution_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    execution = db.scalar(
        select(Execution).where(Execution.id == execution_id, Execution.owner_id == user.id)
    )
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution not found.")
    lead_result = _extract_lead_qualification_output(execution)
    if not lead_result:
        raise HTTPException(status_code=400, detail="This execution does not contain a lead qualification result.")
    workflow = db.get(Workflow, execution.workflow_id)
    csv_text = lead_results_to_csv([{
        "execution_id": execution.id,
        "workflow_name": workflow.name if workflow else "Deleted workflow",
        "created_at": execution.created_at.isoformat(),
        "result": lead_result,
    }])
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="flowpilot-lead-{execution.id}.csv"'},
    )


@app.get("/executions/{execution_id}")
def get_execution(execution_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    execution = db.scalar(select(Execution).where(Execution.id == execution_id, Execution.owner_id == user.id))
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution not found.")
    return _execution_json(db, execution)


@app.get("/dashboard/stats")
def dashboard_stats(user: User = Depends(current_user), db: Session = Depends(get_db)):
    workflows = db.scalars(select(Workflow).where(Workflow.owner_id == user.id)).all()
    executions = db.scalars(select(Execution).where(Execution.owner_id == user.id)).all()
    succeeded = [run for run in executions if run.status == "succeeded"]
    durations = [run.duration_ms for run in succeeded if run.duration_ms is not None]
    return {
        "workflow_count": len(workflows),
        "execution_count": len(executions),
        "successful_executions": len(succeeded),
        "failed_executions": sum(run.status == "failed" for run in executions),
        "average_duration_ms": round(sum(durations) / len(durations)) if durations else 0,
        "success_rate": round(len(succeeded) / len(executions) * 100) if executions else 0,
    }


@app.get("/pipelines/parse")
def parse_help():
    return {"detail": "POST nodes and edges to validate a workflow graph."}


@app.post("/pipelines/parse")
def parse_pipeline(payload: PipelinePayload):
    try:
        graph_layers(payload.nodes, payload.edges)
        is_dag = True
        error = None
    except WorkflowValidationError as exc:
        is_dag = False
        error = str(exc)
    return {
        "num_nodes": len(payload.nodes),
        "num_edges": len(payload.edges),
        "is_dag": is_dag,
        "error": error,
    }


def _validate_graph(nodes: list[dict], edges: list[dict]) -> None:
    for node in nodes:
        if node.get("type") not in SUPPORTED_NODE_TYPES:
            raise HTTPException(status_code=422, detail=f"Unsupported node type: {node.get('type')}.")
        if not isinstance(node.get("data", {}), dict):
            raise HTTPException(status_code=422, detail=f"Node {node.get('id')} data must be an object.")
        if not isinstance(node.get("position", {}), dict):
            raise HTTPException(status_code=422, detail=f"Node {node.get('id')} position must be an object.")
    try:
        graph_layers(nodes, edges)
    except WorkflowValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _owned_workflow(db: Session, workflow_id: int, owner_id: int) -> Workflow:
    workflow = db.scalar(select(Workflow).where(Workflow.id == workflow_id, Workflow.owner_id == owner_id))
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    return workflow


def _workflow_graph(db: Session, workflow_id: int) -> tuple[list[dict], list[dict]]:
    nodes = db.scalars(select(WorkflowNode).where(WorkflowNode.workflow_id == workflow_id)).all()
    edges = db.scalars(select(WorkflowEdge).where(WorkflowEdge.workflow_id == workflow_id)).all()
    return (
        [{"id": node.node_id, "type": node.node_type, "data": json.loads(node.data), "position": json.loads(node.position)} for node in nodes],
        [
            {
                "id": edge.edge_id,
                "source": edge.source,
                "target": edge.target,
                "sourceHandle": edge.source_handle,
                "targetHandle": edge.target_handle,
                "type": edge.edge_type,
                "animated": edge.animated,
                "markerEnd": {"type": "arrowclosed", "height": 20, "width": 20},
            }
            for edge in edges
        ],
    )


def _replace_graph(db: Session, workflow: Workflow, nodes: list[dict], edges: list[dict]) -> None:
    db.query(WorkflowNode).filter(WorkflowNode.workflow_id == workflow.id).delete()
    db.query(WorkflowEdge).filter(WorkflowEdge.workflow_id == workflow.id).delete()
    for node in nodes:
        db.add(
            WorkflowNode(
                workflow_id=workflow.id,
                node_id=node["id"],
                node_type=node.get("type", ""),
                data=json.dumps(node.get("data", {})),
                position=json.dumps(node.get("position", {"x": 0, "y": 0})),
            )
        )
    for index, edge in enumerate(edges):
        db.add(
            WorkflowEdge(
                workflow_id=workflow.id,
                edge_id=edge.get("id") or f"edge-{index}",
                source=edge["source"],
                target=edge["target"],
                edge_type=edge.get("type", "smoothstep"),
                animated=edge.get("animated", True),
                source_handle=edge.get("sourceHandle"),
                target_handle=edge.get("targetHandle"),
            )
        )


def _save_version(db: Session, workflow: Workflow, nodes: list[dict], edges: list[dict]) -> None:
    current = db.scalar(
        select(WorkflowVersion).where(WorkflowVersion.workflow_id == workflow.id).order_by(WorkflowVersion.version.desc())
    )
    db.add(
        WorkflowVersion(
            workflow_id=workflow.id,
            version=(current.version + 1) if current else 1,
            snapshot=json.dumps({"name": workflow.name, "description": workflow.description, "nodes": nodes, "edges": edges}),
        )
    )


def _workflow_json(db: Session, workflow: Workflow) -> dict:
    nodes, edges = _workflow_graph(db, workflow.id)
    run_count = db.query(Execution).filter(Execution.workflow_id == workflow.id).count()
    return {
        "id": workflow.id,
        "name": workflow.name,
        "description": workflow.description,
        "nodes": nodes,
        "edges": edges,
        "execution_count": run_count,
        "created_at": workflow.created_at.isoformat(),
        "updated_at": workflow.updated_at.isoformat(),
    }


def _execution_json(db: Session, execution: Execution) -> dict:
    records = db.scalars(
        select(NodeExecution).where(NodeExecution.execution_id == execution.id).order_by(NodeExecution.id)
    ).all()
    workflow = db.get(Workflow, execution.workflow_id)
    return {
        "id": execution.id,
        "workflow_id": execution.workflow_id,
        "workflow_name": workflow.name if workflow else "Deleted workflow",
        "status": execution.status,
        "input": json.loads(execution.input_data),
        "output": json.loads(execution.output_data),
        "error": execution.error,
        "duration_ms": execution.duration_ms,
        "created_at": execution.created_at.isoformat(),
        "nodes": [
            {
                "node_id": record.node_id,
                "status": record.status,
                "input": json.loads(record.input_data),
                "output": json.loads(record.output_data),
                "error": record.error,
                "duration_ms": record.duration_ms,
                "attempts": record.attempts,
            }
            for record in records
        ],
    }


def _extract_lead_qualification_output(execution: Execution) -> dict[str, Any] | None:
    try:
        output = json.loads(execution.output_data or "{}")
    except json.JSONDecodeError:
        return None
    if not isinstance(output, dict):
        return None
    for value in output.values():
        if isinstance(value, dict) and value.get("type") == "lead_qualification":
            return value
    return None


def _audit(db: Session, owner_id: int, action: str, resource_type: str, resource_id: int) -> None:
    db.add(AuditLog(owner_id=owner_id, action=action, resource_type=resource_type, resource_id=str(resource_id)))


def _templates() -> list[dict]:
    samples = [
        ("ai-customer-support", "AI Customer Support Automation", "Classify a sample customer message and draft a support response.", "classify_email"),
        ("resume-screening", "Resume Screening Assistant", "Compare explicitly stated resume evidence with a job description using transparent, rule-based analysis.", "resume_analysis"),
        ("sales-lead-qualification", "Sales Lead Qualification", "Qualify sales leads with transparent, rule-based BANT extraction, configurable 100-point scoring, Indian currency support, and CSV export.", "lead_qualification"),
        ("automated-email-drafting", "Automated Email Drafting", "Generate personalized, editable email drafts across 8 categories and 4 tones using Python & Jinja2 templates. Never sends emails automatically.", "email_draft"),
        ("document-summarization", "Document Summarization", "Summarize sample document text using simulated AI.", "summarize"),
    ]
    result = []
    for slug, name, description, task in samples:
        input_name = "resume" if slug == "resume-screening" else "lead" if slug == "sales-lead-qualification" else "input"
        output_name = "analysis" if slug == "resume-screening" else "qualification" if slug == "sales-lead-qualification" else "draft" if slug == "automated-email-drafting" else "result"
        sample_value = (
            "Name: Ananya Rao\n"
            "Company: FinEdge Systems Pvt. Ltd.\n"
            "Location: Bengaluru, India\n"
            "Designation: VP of Sales\n"
            "Company Size: 250 employees\n"
            "Budget: ₹18 lakh approved\n"
            "Purchase Timeline: Within 30 days\n"
            "Authority: Part of final buying committee and budget owner\n"
            "Requirements: We need workflow automation for lead qualification, CRM integration, and analytics dashboards to stop losing leads from manual follow-ups.\n"
            "Interest: High - please schedule a demo this week."
            if slug == "sales-lead-qualification"
            else ""
            if slug == "automated-email-drafting"
            else f"Sample data for {name}"
        )
        llm_data = {"task": task, "prompt": "{{input}}"}
        if slug == "sales-lead-qualification":
            llm_data["scoringConfig"] = DEFAULT_SCORING_CONFIG
        elif slug == "automated-email-drafting":
            llm_data.update({"category": "auto", "tone": "professional", "templateIndex": 0})
        nodes = [
            {"id": "input-1", "type": "customInput", "position": {"x": 80, "y": 160}, "data": {"inputName": input_name, "sampleValue": sample_value}},
            {"id": "ai-1", "type": "llm", "position": {"x": 360, "y": 160}, "data": llm_data},
            {"id": "output-1", "type": "customOutput", "position": {"x": 660, "y": 160}, "data": {"outputName": output_name}},
        ]
        edges = [
            {"id": "input-ai", "source": "input-1", "target": "ai-1", "sourceHandle": "input-1-value", "targetHandle": "ai-1-prompt", "type": "smoothstep", "animated": True},
            {"id": "ai-output", "source": "ai-1", "target": "output-1", "sourceHandle": "ai-1-response", "targetHandle": "output-1-value", "type": "smoothstep", "animated": True},
        ]
        if slug == "resume-screening":
            nodes[0]["position"] = {"x": 80, "y": 120}
            nodes[1]["position"] = {"x": 360, "y": 220}
            nodes[2]["position"] = {"x": 660, "y": 220}
            nodes.append(
                {
                    "id": "job-description-1",
                    "type": "customInput",
                    "position": {"x": 80, "y": 320},
                    "data": {
                        "inputName": "job_description",
                        "sampleValue": "Add a job description to compare with the resume.",
                    },
                }
            )
            edges.append(
                {
                    "id": "job-description-ai",
                    "source": "job-description-1",
                    "target": "ai-1",
                    "sourceHandle": "job-description-1-value",
                    "targetHandle": "ai-1-job_description",
                    "type": "smoothstep",
                    "animated": True,
                }
            )
        if slug == "ai-customer-support":
            nodes.extend(
                [
                    {"id": "reply-1", "type": "llm", "position": {"x": 360, "y": 360}, "data": {"task": "support_reply", "prompt": "{{input}}"}},
                    {"id": "reply-output-1", "type": "customOutput", "position": {"x": 660, "y": 360}, "data": {"outputName": "reply"}},
                ]
            )
            edges.extend(
                [
                    {"id": "input-reply", "source": "input-1", "target": "reply-1", "sourceHandle": "input-1-value", "targetHandle": "reply-1-prompt", "type": "smoothstep", "animated": True},
                    {"id": "reply-output", "source": "reply-1", "target": "reply-output-1", "sourceHandle": "reply-1-response", "targetHandle": "reply-output-1-value", "type": "smoothstep", "animated": True},
                ]
            )
        result.append(
            {
                "slug": slug,
                "name": name,
                "description": description,
                "nodes": nodes,
                "edges": edges,
            }
        )

    # 6. Website Uptime Monitoring and Alert System
    result.append(
        {
            "slug": "website-uptime-monitoring",
            "name": "Website Uptime Monitoring and Alert System",
            "description": "Monitor approved public websites with real HTTP status & latency checks, retries, uptime %, incident history, response time graphs, and downtime alert drafts.",
            "nodes": [
                {
                    "id": "input-1",
                    "type": "customInput",
                    "position": {"x": 60, "y": 180},
                    "data": {"inputName": "url", "sampleValue": "https://example.com"},
                },
                {
                    "id": "monitor-1",
                    "type": "websiteMonitor",
                    "position": {"x": 330, "y": 160},
                    "data": {
                        "url": "https://example.com",
                        "approvedDomains": "",
                        "intervalSeconds": 300,
                        "maxRetries": 3,
                        "timeoutSeconds": 8,
                        "alertEmail": "",
                    },
                },
                {
                    "id": "cond-1",
                    "type": "condition",
                    "position": {"x": 640, "y": 290},
                    "data": {"expression": "is_up == false"},
                },
                {
                    "id": "alert-1",
                    "type": "email",
                    "position": {"x": 920, "y": 290},
                    "data": {"to": "", "subject": "Website Downtime Alert"},
                },
                {
                    "id": "output-1",
                    "type": "customOutput",
                    "position": {"x": 640, "y": 120},
                    "data": {"outputName": "monitor_report"},
                },
                {
                    "id": "alert-output-1",
                    "type": "customOutput",
                    "position": {"x": 1190, "y": 290},
                    "data": {"outputName": "alert_draft"},
                },
            ],
            "edges": [
                {"id": "wm-in-mon", "source": "input-1", "target": "monitor-1", "sourceHandle": "input-1-value", "targetHandle": "monitor-1-url", "type": "smoothstep", "animated": True},
                {"id": "wm-mon-out", "source": "monitor-1", "target": "output-1", "sourceHandle": "monitor-1-value", "targetHandle": "output-1-value", "type": "smoothstep", "animated": True},
                {"id": "wm-mon-cond", "source": "monitor-1", "target": "cond-1", "sourceHandle": "monitor-1-is_up", "targetHandle": "cond-1-is_up", "type": "smoothstep", "animated": True},
                {"id": "wm-cond-alert", "source": "cond-1", "target": "alert-1", "sourceHandle": "cond-1-true", "targetHandle": "alert-1-body", "type": "smoothstep", "animated": True},
                {"id": "wm-alert-out", "source": "alert-1", "target": "alert-output-1", "sourceHandle": "alert-1-value", "targetHandle": "alert-output-1-value", "type": "smoothstep", "animated": True},
            ],
        }
    )

    # 7. Automated Invoice Processing System
    result.append(
        {
            "slug": "automated-invoice-processing",
            "name": "Automated Invoice Processing System",
            "description": "Upload PDF invoices to extract fields via PyMuPDF, validate GST math, detect duplicates, approve/reject manually, store in DB, and export to CSV or Excel.",
            "nodes": [
                {
                    "id": "input-1",
                    "type": "customInput",
                    "position": {"x": 60, "y": 180},
                    "data": {"inputName": "invoice_pdf", "sampleValue": ""},
                },
                {
                    "id": "invoice-1",
                    "type": "invoiceProcessor",
                    "position": {"x": 340, "y": 160},
                    "data": {"tolerance": 1.0, "checkDuplicates": True},
                },
                {
                    "id": "approval-1",
                    "type": "approval",
                    "position": {"x": 650, "y": 290},
                    "data": {"reviewer": "Finance team"},
                },
                {
                    "id": "output-1",
                    "type": "customOutput",
                    "position": {"x": 650, "y": 120},
                    "data": {"outputName": "invoice_result"},
                },
                {
                    "id": "review-output-1",
                    "type": "customOutput",
                    "position": {"x": 930, "y": 290},
                    "data": {"outputName": "review_status"},
                },
            ],
            "edges": [
                {"id": "inv-in-proc", "source": "input-1", "target": "invoice-1", "sourceHandle": "input-1-value", "targetHandle": "invoice-1-invoice_pdf", "type": "smoothstep", "animated": True},
                {"id": "inv-proc-out", "source": "invoice-1", "target": "output-1", "sourceHandle": "invoice-1-value", "targetHandle": "output-1-value", "type": "smoothstep", "animated": True},
                {"id": "inv-proc-app", "source": "invoice-1", "target": "approval-1", "sourceHandle": "invoice-1-value", "targetHandle": "approval-1-input", "type": "smoothstep", "animated": True},
                {"id": "inv-app-out", "source": "approval-1", "target": "review-output-1", "sourceHandle": "approval-1-value", "targetHandle": "review-output-1-value", "type": "smoothstep", "animated": True},
            ],
        }
    )
    return result
