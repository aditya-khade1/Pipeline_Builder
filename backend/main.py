import json
import re
from contextlib import asynccontextmanager
from typing import Any

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import (
    AuditLog,
    Base,
    Execution,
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
from security import create_token, decode_token, hash_password, verify_password

@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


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


def _audit(db: Session, owner_id: int, action: str, resource_type: str, resource_id: int) -> None:
    db.add(AuditLog(owner_id=owner_id, action=action, resource_type=resource_type, resource_id=str(resource_id)))


def _templates() -> list[dict]:
    samples = [
        ("ai-customer-support", "AI Customer Support Automation", "Classify a sample customer message and draft a support response.", "classify_email"),
        ("resume-screening", "Resume Screening Assistant", "Summarize a resume and produce a simulated screening note.", "summarize"),
        ("sales-lead-qualification", "Sales Lead Qualification", "Analyze a sample lead and return a simulated qualification.", "extract"),
        ("automated-email-drafting", "Automated Email Drafting", "Create a draft email from a sample request. No email is sent.", "generate"),
        ("document-summarization", "Document Summarization", "Summarize sample document text using simulated AI.", "summarize"),
    ]
    result = []
    for slug, name, description, task in samples:
        result.append(
            {
                "slug": slug,
                "name": name,
                "description": description,
                "nodes": [
                    {"id": "input-1", "type": "customInput", "position": {"x": 80, "y": 160}, "data": {"inputName": "input", "sampleValue": f"Sample data for {name}"}},
                    {"id": "ai-1", "type": "llm", "position": {"x": 360, "y": 160}, "data": {"task": task, "prompt": "{{input}}"}},
                    {"id": "output-1", "type": "customOutput", "position": {"x": 660, "y": 160}, "data": {"outputName": "result"}},
                ],
                "edges": [
                    {"id": "input-ai", "source": "input-1", "target": "ai-1", "sourceHandle": "input-1-value", "targetHandle": "ai-1-prompt", "type": "smoothstep", "animated": True},
                    {"id": "ai-output", "source": "ai-1", "target": "output-1", "sourceHandle": "ai-1-response", "targetHandle": "output-1-value", "type": "smoothstep", "animated": True},
                ],
            }
        )
    return result
