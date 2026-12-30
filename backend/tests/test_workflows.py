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
