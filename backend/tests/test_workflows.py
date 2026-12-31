from types import SimpleNamespace

import httpx
import pytest
from google.genai import errors

import engine


def test_registration_login_refresh_and_profile(client):
    registered = client.post(
        "/auth/register",
        json={"email": "Person@Example.test", "name": "Person", "password": "test-password-123"},
    )
    assert registered.status_code == 201
    tokens = registered.json()
    assert "password_hash" not in tokens["user"]
    logged_in = client.post("/auth/login", json={"email": "person@example.test", "password": "test-password-123"})
    assert logged_in.status_code == 200
    refresh = client.post(
        "/auth/refresh",
        headers={"Authorization": f"Bearer {tokens['refresh_token']}"},
    )
    assert refresh.status_code == 200
    updated = client.patch(
        "/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
        json={"name": "Updated"},
    )
    assert updated.json()["name"] == "Updated"


def test_workflows_are_isolated_and_versions_are_saved(client, auth_headers):
    other = client.post(
        "/auth/register",
        json={"email": "other@example.test", "name": "Other", "password": "test-password-123"},
    ).json()
    graph = {
        "name": "Greeting",
        "nodes": [{"id": "input", "type": "customInput", "position": {"x": 0, "y": 0}, "data": {"sampleValue": "hello"}}],
        "edges": [],
    }
    created = client.post("/workflows", headers=auth_headers, json=graph)
    assert created.status_code == 201
    workflow_id = created.json()["id"]
    unchanged = client.put(f"/workflows/{workflow_id}", headers=auth_headers, json=graph)
    assert unchanged.status_code == 200
    assert len(client.get(f"/workflows/{workflow_id}/versions", headers=auth_headers).json()) == 1
    unauthorized = client.get(
        f"/workflows/{workflow_id}",
        headers={"Authorization": f"Bearer {other['access_token']}"},
    )
    assert unauthorized.status_code == 404
    updated_graph = {**graph, "name": "Greeting v2"}
    assert client.put(f"/workflows/{workflow_id}", headers=auth_headers, json=updated_graph).status_code == 200
    versions = client.get(f"/workflows/{workflow_id}/versions", headers=auth_headers).json()
    assert [version["version"] for version in versions] == [2, 1]


def test_execution_persists_outputs_and_idempotency(client, auth_headers):
    workflow = {
        "name": "Summarize",
        "nodes": [
            {"id": "input", "type": "customInput", "position": {"x": 0, "y": 0}, "data": {"inputName": "input"}},
            {"id": "ai", "type": "llm", "position": {"x": 1, "y": 0}, "data": {"task": "summarize", "prompt": "{{input}}"}},
            {"id": "output", "type": "customOutput", "position": {"x": 2, "y": 0}, "data": {"outputName": "summary"}},
        ],
        "edges": [
            {"id": "one", "source": "input", "target": "ai", "sourceHandle": "input-value", "targetHandle": "ai-prompt"},
            {"id": "two", "source": "ai", "target": "output", "sourceHandle": "ai-response", "targetHandle": "output-value"},
        ],
    }
    workflow_id = client.post("/workflows", headers=auth_headers, json=workflow).json()["id"]
    headers = {**auth_headers, "Idempotency-Key": "request-123"}
    first = client.post(
        f"/workflows/{workflow_id}/run",
        headers=headers,
        json={"input": {"input": "A sample document."}},
    )
    second = client.post(f"/workflows/{workflow_id}/run", headers=headers, json={"input": {"input": "A sample document."}})
    assert first.status_code == 202
    assert first.json()["id"] == second.json()["id"]
    execution = client.get(f"/executions/{first.json()['id']}", headers=auth_headers).json()
    assert execution["status"] == "succeeded"
    assert execution["output"]["summary"].startswith("Simulated summary:")
    assert all(node["status"] == "succeeded" for node in execution["nodes"])
    assert execution["nodes"][1]["output"]["simulated"] is True


@pytest.mark.parametrize(
    ("message", "category"),
    [
        ("Please send me an invoice for my latest payment.", "billing"),
        ("I would like a refund and my money back.", "refund"),
        ("I cannot log in because the app keeps showing an error.", "technical_support"),
        ("I am disappointed with this unacceptable service.", "complaint"),
        ("Can I schedule a demo to discuss pricing?", "sales"),
        ("What are your office hours this week?", "general"),
    ],
)
def test_email_classification_uses_input_and_all_categories(client, auth_headers, monkeypatch, message, category):
    monkeypatch.setenv("FLOWPILOT_AI_PROVIDER", "mock")
    workflow = {
        "name": "Email classification",
        "nodes": [
            {"id": "input", "type": "customInput", "data": {"inputName": "input"}},
            {"id": "ai", "type": "llm", "data": {"task": "classify_email", "prompt": "{{input}}"}},
            {"id": "output", "type": "customOutput", "data": {"outputName": "classification"}},
        ],
        "edges": [
            {"id": "input-ai", "source": "input", "target": "ai", "sourceHandle": "input-value", "targetHandle": "ai-prompt"},
            {"id": "ai-output", "source": "ai", "target": "output", "sourceHandle": "ai-response", "targetHandle": "output-value"},
        ],
    }
    workflow_id = client.post("/workflows", headers=auth_headers, json=workflow).json()["id"]
    created = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"input": message}},
    ).json()
    execution = client.get(f"/executions/{created['id']}", headers=auth_headers).json()

    assert execution["status"] == "succeeded"
    assert execution["nodes"][1]["input"]["prompt"] == message
    assert execution["output"]["classification"] == {"category": category, "simulated": True}
    assert execution["nodes"][1]["output"]["provider"] == "mock"


def test_gemini_workflow_returns_real_support_reply_and_usage(client, auth_headers, monkeypatch):
    monkeypatch.setenv("FLOWPILOT_AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    monkeypatch.setenv("FLOWPILOT_GEMINI_MODEL", "gemini-3.5-flash-lite")
    sdk_calls = []

    class FakeClient:
        def __init__(self, *, api_key, http_options):
            assert api_key == "test-only-key"
            assert http_options.timeout == 30_000

        def __enter__(self):
            self.models = self
            return self

        def __exit__(self, *_args):
            return False

        def generate_content(self, **kwargs):
            sdk_calls.append(kwargs)
            return SimpleNamespace(
                text="I’m sorry you’re having trouble. I can help investigate this.",
                usage_metadata=SimpleNamespace(
                    prompt_token_count=18,
                    candidates_token_count=14,
                    total_token_count=32,
                ),
            )

    monkeypatch.setattr(engine.genai, "Client", FakeClient)
    workflow = {
        "name": "Gemini support reply",
        "nodes": [
            {"id": "input", "type": "customInput", "data": {"inputName": "input"}},
            {"id": "ai", "type": "llm", "data": {"task": "support_reply", "prompt": "{{input}}"}},
            {"id": "output", "type": "customOutput", "data": {"outputName": "reply"}},
        ],
        "edges": [
            {"id": "input-ai", "source": "input", "target": "ai", "sourceHandle": "input-value", "targetHandle": "ai-prompt"},
            {"id": "ai-output", "source": "ai", "target": "output", "sourceHandle": "ai-response", "targetHandle": "output-value"},
        ],
    }
    workflow_id = client.post("/workflows", headers=auth_headers, json=workflow).json()["id"]
    created = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"input": "My account is locked."}},
    ).json()
    execution = client.get(f"/executions/{created['id']}", headers=auth_headers).json()

    assert execution["status"] == "succeeded"
    assert execution["output"]["reply"] == "I’m sorry you’re having trouble. I can help investigate this."
    ai_output = execution["nodes"][1]["output"]
    assert ai_output["provider"] == "gemini"
    assert ai_output["model"] == "gemini-3.5-flash-lite"
    assert ai_output["simulated"] is False
    assert ai_output["token_usage"] == {"prompt": 18, "completion": 14, "total": 32}
    assert ai_output["duration_ms"] >= 0
    assert sdk_calls[0]["contents"] == "My account is locked."
    assert "empathetic customer support reply" in sdk_calls[0]["config"].system_instruction


def test_gemini_classification_uses_json_schema_and_all_categories(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    monkeypatch.setenv("FLOWPILOT_GEMINI_MODEL", "gemini-3.5-flash-lite")
    sdk_calls = []

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            self.models = self
            return self

        def __exit__(self, *_args):
            return False

        def generate_content(self, **kwargs):
            sdk_calls.append(kwargs)
            return SimpleNamespace(
                text='{"category":"refund"}',
                usage_metadata=SimpleNamespace(),
            )

    monkeypatch.setattr(engine.genai, "Client", FakeClient)
    result = engine._gemini_ai("I want my money back", "classify_email")

    assert result["value"] == {"category": "refund"}
    assert result["simulated"] is False
    assert sdk_calls[0]["config"].response_mime_type == "application/json"
    assert sdk_calls[0]["config"].response_schema["properties"]["category"]["enum"] == [
        "billing",
        "refund",
        "technical_support",
        "complaint",
        "sales",
        "general",
    ]


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (errors.APIError(401, {}), "rejected the API key"),
        (errors.APIError(429, {}), "quota or rate limit"),
        (httpx.TimeoutException("timeout"), "timed out"),
    ],
)
def test_gemini_api_failures_are_explicit_and_never_fall_back(monkeypatch, failure, message):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")

    class FailingClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            self.models = self
            return self

        def __exit__(self, *_args):
            return False

        def generate_content(self, **_kwargs):
            raise failure

    monkeypatch.setattr(engine.genai, "Client", FailingClient)
    with pytest.raises(ValueError, match=message):
        engine._gemini_ai("A customer message", "support_reply")


def test_customer_support_template_includes_reply_workflow(client):
    templates = client.get("/templates").json()
    template = next(item for item in templates if item["slug"] == "ai-customer-support")

    assert {node["data"].get("task") for node in template["nodes"] if node["type"] == "llm"} == {
        "classify_email",
        "support_reply",
    }
    assert {node["data"].get("outputName") for node in template["nodes"] if node["type"] == "customOutput"} == {
        "result",
        "reply",
    }


def test_resume_screening_template_uses_local_analysis_inputs(client):
    templates = client.get("/templates").json()
    template = next(item for item in templates if item["slug"] == "resume-screening")

    assert {
        node["data"]["inputName"]
        for node in template["nodes"]
        if node["type"] == "customInput"
    } == {"resume", "job_description"}
    assert next(node for node in template["nodes"] if node["type"] == "llm")["data"]["task"] == "resume_analysis"
    assert next(node for node in template["nodes"] if node["type"] == "customOutput")["data"]["outputName"] == "analysis"


def test_dag_rejects_cycles_and_invalid_edges(client):
    cycle = {
        "nodes": [{"id": "a"}, {"id": "b"}],
        "edges": [{"source": "a", "target": "b"}, {"source": "b", "target": "a"}],
    }
    parsed = client.post("/pipelines/parse", json=cycle).json()
    assert parsed["is_dag"] is False
    assert "circular" in parsed["error"]
    invalid = client.post("/pipelines/parse", json={"nodes": [{"id": "a"}], "edges": [{"source": "a", "target": "missing"}]}).json()
    assert invalid["is_dag"] is False


def test_invalid_condition_fails_workflow(client, auth_headers):
    workflow = {
        "name": "Invalid branch",
        "nodes": [{"id": "if", "type": "condition", "data": {"expression": "__import__('os')"}}],
        "edges": [],
    }
    workflow_id = client.post("/workflows", headers=auth_headers, json=workflow).json()["id"]
    execution = client.post(f"/workflows/{workflow_id}/run", headers=auth_headers, json={}).json()
    result = client.get(f"/executions/{execution['id']}", headers=auth_headers).json()
    assert result["status"] == "failed"
    assert "Condition must use" in result["error"]


def test_condition_skips_unselected_branch(client, auth_headers):
    workflow = {
        "name": "Conditional branch",
        "nodes": [
            {"id": "condition", "type": "condition", "data": {"expression": "score > 0.5"}},
            {"id": "accepted", "type": "customOutput", "data": {"outputName": "accepted"}},
            {"id": "rejected", "type": "customOutput", "data": {"outputName": "rejected"}},
        ],
        "edges": [
            {"id": "yes", "source": "condition", "target": "accepted", "sourceHandle": "condition-true"},
            {"id": "no", "source": "condition", "target": "rejected", "sourceHandle": "condition-false"},
        ],
    }
    workflow_id = client.post("/workflows", headers=auth_headers, json=workflow).json()["id"]
    created = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"score": 0.9}},
    ).json()
    result = client.get(f"/executions/{created['id']}", headers=auth_headers).json()
    statuses = {node["node_id"]: node["status"] for node in result["nodes"]}
    assert statuses == {"condition": "succeeded", "accepted": "succeeded", "rejected": "skipped"}


def test_node_retries_are_bounded_and_recorded(client, auth_headers):
    workflow = {
        "name": "Retry limit",
        "nodes": [{"id": "condition", "type": "condition", "data": {"expression": "bad", "retries": 2}}],
        "edges": [],
    }
    workflow_id = client.post("/workflows", headers=auth_headers, json=workflow).json()["id"]
    created = client.post(f"/workflows/{workflow_id}/run", headers=auth_headers, json={}).json()
    result = client.get(f"/executions/{created['id']}", headers=auth_headers).json()
    assert result["nodes"][0]["status"] == "failed"
    assert result["nodes"][0]["attempts"] == 3


def test_unchanged_connected_graph_does_not_create_version(client, auth_headers):
    graph = {
        "name": "Stable graph",
        "nodes": [
            {"id": "start", "type": "customInput", "position": {"x": 10, "y": 20}, "data": {}},
            {"id": "finish", "type": "customOutput", "position": {"x": 200, "y": 20}, "data": {}},
        ],
        "edges": [
            {
                "id": "stable-edge",
                "source": "start",
                "target": "finish",
                "sourceHandle": "start-value",
                "targetHandle": "finish-value",
                "type": "smoothstep",
                "animated": True,
            }
        ],
    }
    workflow_id = client.post("/workflows", headers=auth_headers, json=graph).json()["id"]
    saved = client.put(f"/workflows/{workflow_id}", headers=auth_headers, json=graph)
    assert saved.status_code == 200
    versions = client.get(f"/workflows/{workflow_id}/versions", headers=auth_headers).json()
    assert len(versions) == 1


def test_selected_condition_branch_can_flow_through_a_merge(client, auth_headers):
    graph = {
        "name": "Branch merge",
        "nodes": [
            {"id": "condition", "type": "condition", "data": {"expression": "score > 0.5"}},
            {"id": "yes", "type": "text", "data": {"text": "approved"}},
            {"id": "no", "type": "text", "data": {"text": "rejected"}},
            {"id": "merge", "type": "merge", "data": {"mode": "concat"}},
            {"id": "output", "type": "customOutput", "data": {"outputName": "result"}},
        ],
        "edges": [
            {"id": "condition-yes", "source": "condition", "target": "yes", "sourceHandle": "condition-true"},
            {"id": "condition-no", "source": "condition", "target": "no", "sourceHandle": "condition-false"},
            {"id": "yes-merge", "source": "yes", "target": "merge", "sourceHandle": "yes-output", "targetHandle": "merge-a"},
            {"id": "no-merge", "source": "no", "target": "merge", "sourceHandle": "no-output", "targetHandle": "merge-b"},
            {"id": "merge-output", "source": "merge", "target": "output", "sourceHandle": "merge-out", "targetHandle": "output-value"},
        ],
    }
    workflow_id = client.post("/workflows", headers=auth_headers, json=graph).json()["id"]
    created = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"score": 0.9}},
    ).json()
    result = client.get(f"/executions/{created['id']}", headers=auth_headers).json()
    statuses = {node["node_id"]: node["status"] for node in result["nodes"]}
    assert result["status"] == "succeeded"
    assert statuses["no"] == "skipped"
    assert statuses["merge"] == "succeeded"
    assert result["output"]["result"] == "approved"
