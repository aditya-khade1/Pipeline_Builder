import json
import ipaddress
import os
import re
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.client import HTTPSConnection
from typing import Any
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from sqlalchemy import select
from database import Execution, NodeExecution, Workflow, WorkflowEdge, WorkflowNode


class WorkflowValidationError(ValueError):
    pass


class NodeExecutionFailure(RuntimeError):
    def __init__(self, node_id: str, message: str, attempts: int = 1):
        super().__init__(message)
        self.node_id = node_id
        self.message = message
        self.attempts = attempts


def graph_layers(nodes: list[dict], edges: list[dict]) -> list[list[str]]:
    node_ids = [node.get("id") for node in nodes]
    if any(not isinstance(node_id, str) or not node_id for node_id in node_ids):
        raise WorkflowValidationError("Every node must have a non-empty string id.")
    if len(node_ids) != len(set(node_ids)):
        raise WorkflowValidationError("Node ids must be unique.")
    known = set(node_ids)
    indegree = {node_id: 0 for node_id in node_ids}
    outgoing = {node_id: [] for node_id in node_ids}
    seen_edges = set()
    for edge in edges:
        source, target = edge.get("source"), edge.get("target")
        if not isinstance(source, str) or not isinstance(target, str) or source not in known or target not in known:
            raise WorkflowValidationError("Every edge must connect existing nodes.")
        source_handle, target_handle = edge.get("sourceHandle"), edge.get("targetHandle")
        if source_handle is not None and not isinstance(source_handle, str):
            raise WorkflowValidationError("Edge source handles must be strings.")
        if target_handle is not None and not isinstance(target_handle, str):
            raise WorkflowValidationError("Edge target handles must be strings.")
        edge_key = (source, target, source_handle, target_handle)
        if edge_key in seen_edges:
            raise WorkflowValidationError("Duplicate edges are not allowed.")
        seen_edges.add(edge_key)
        outgoing[source].append(target)
        indegree[target] += 1

    ready = sorted(node_id for node_id, count in indegree.items() if count == 0)
    layers = []
    processed = 0
    while ready:
        layer = ready
        layers.append(layer)
        processed += len(layer)
        next_ready = []
        for node_id in layer:
            for target in outgoing[node_id]:
                indegree[target] -= 1
                if indegree[target] == 0:
                    next_ready.append(target)
        ready = sorted(next_ready)
    if processed != len(node_ids):
        raise WorkflowValidationError("Workflow contains a circular dependency.")
    return layers


def run_execution(execution_id: int) -> None:
    with _session() as db:
        execution = db.get(Execution, execution_id)
        if execution is None:
            return
        workflow = db.get(Workflow, execution.workflow_id)
        if workflow is None:
            execution.status = "failed"
            execution.error = "Workflow was deleted before execution started."
            execution.finished_at = datetime.now(timezone.utc)
            db.commit()
            return
        nodes = [
            {"id": node.node_id, "type": node.node_type, "data": json.loads(node.data)}
            for node in db.scalars(select(WorkflowNode).where(WorkflowNode.workflow_id == workflow.id))
        ]
        edges = [
            {
                "id": edge.edge_id,
                "source": edge.source,
                "target": edge.target,
                "sourceHandle": edge.source_handle,
                "targetHandle": edge.target_handle,
            }
            for edge in db.scalars(select(WorkflowEdge).where(WorkflowEdge.workflow_id == workflow.id))
        ]
        layer_plan = graph_layers(nodes, edges)
        node_map = {node["id"]: node for node in nodes}
        edge_map = {node_id: [edge for edge in edges if edge["target"] == node_id] for node_id in node_map}
        execution.status = "running"
        db.commit()
        started = time.perf_counter()
        outputs: dict[str, Any] = {}
        external_input = json.loads(execution.input_data)

        try:
            for layer in layer_plan:
                jobs = {}
                for node_id in layer:
                    node = node_map[node_id]
                    incoming = edge_map[node_id]
                    values = {}
                    active_inputs = 0
                    for edge in incoming:
                        upstream = outputs[edge["source"]]
                        if upstream.get("_skipped"):
                            continue
                        target_handle = edge.get("targetHandle") or "input"
                        if target_handle.startswith(f"{node_id}-"):
                            target_handle = target_handle[len(node_id) + 1 :]
                        source_handle = edge.get("sourceHandle") or "output"
                        if source_handle.startswith(f"{edge['source']}-"):
                            source_handle = source_handle[len(edge["source"]) + 1 :]
                        if node_map[edge["source"]]["type"] == "condition" and source_handle in {"true", "false"}:
                            if not upstream.get(source_handle, False):
                                continue
                        value = upstream.get(source_handle, upstream.get("value")) if isinstance(upstream, dict) else upstream
                        values[target_handle] = value
                        active_inputs += 1
                    should_skip = bool(incoming) and active_inputs == 0
                    if node["type"] != "merge":
                        for key, value in external_input.items():
                            values.setdefault(key, value)

                    record = db.scalar(
                        select(NodeExecution).where(
                            NodeExecution.execution_id == execution_id,
                            NodeExecution.node_id == node_id,
                        )
                    )
                    if record is None:
                        record = NodeExecution(execution_id=execution_id, node_id=node_id)
                        db.add(record)
                    if should_skip:
                        record.status = "skipped"
                        record.input_data = json.dumps(values, default=str)
                        record.output_data = "{}"
                        record.attempts = 0
                        outputs[node_id] = {"value": None, "_skipped": True}
                        db.commit()
                        continue
                    record.status = "running"
                    record.input_data = json.dumps(values, default=str)
                    db.commit()
                    jobs[node_id] = (node, values, record.id)

                if jobs:
                    with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as pool:
                        futures = {
                            node_id: pool.submit(_run_node_with_retry, job[0], job[1])
                            for node_id, job in jobs.items()
                        }
                        results = {}
                        for node_id, future in futures.items():
                            try:
                                results[node_id] = future.result()
                            except Exception as exc:
                                if isinstance(exc, NodeExecutionFailure):
                                    raise
                                raise NodeExecutionFailure(node_id, str(exc)) from exc
                else:
                    results = {}

                for node_id, result in results.items():
                    record = db.get(NodeExecution, jobs[node_id][2])
                    record.duration_ms = result.pop("_duration_ms")
                    record.attempts = result.pop("_attempts")
                    outputs[node_id] = result
                    record.output_data = json.dumps(result, default=str)
                    record.status = "succeeded"
                    db.commit()

            execution.status = "succeeded"
            execution.output_data = json.dumps(
                {node["data"].get("outputName", node_id): outputs[node_id].get("value") for node_id, node in node_map.items() if node["type"] == "customOutput"},
                default=str,
            )
        except Exception as exc:
            db.rollback()
            execution = db.get(Execution, execution_id)
            execution.status = "failed"
            execution.error = str(exc)
            failed_node = None
            if isinstance(exc, NodeExecutionFailure):
                failed_node = db.scalar(
                    select(NodeExecution).where(
                        NodeExecution.execution_id == execution_id,
                        NodeExecution.node_id == exc.node_id,
                    )
                )
            if failed_node is None:
                failed_node = next((record for record in db.scalars(select(NodeExecution).where(NodeExecution.execution_id == execution_id)) if record.status == "running"), None)
            if failed_node:
                failed_node.status = "failed"
                failed_node.error = exc.message if isinstance(exc, NodeExecutionFailure) else str(exc)
                failed_node.attempts = exc.attempts if isinstance(exc, NodeExecutionFailure) else failed_node.attempts
            for record in db.scalars(select(NodeExecution).where(NodeExecution.execution_id == execution_id, NodeExecution.status == "running")):
                if record is not failed_node:
                    record.status = "skipped"
            db.commit()
        finally:
            execution = db.get(Execution, execution_id)
            execution.duration_ms = int((time.perf_counter() - started) * 1000)
            execution.finished_at = datetime.now(timezone.utc)
            db.commit()


def _run_node_with_retry(node: dict, values: dict) -> dict:
    attempts = min(max(int(node["data"].get("retries", 0)), 0), 3) + 1
    started = time.perf_counter()
    for attempt in range(attempts):
        try:
            result = _run_node(node["type"], node["data"], values)
            result["_duration_ms"] = int((time.perf_counter() - started) * 1000)
            result["_attempts"] = attempt + 1
            return result
        except Exception as exc:
            if attempt + 1 == attempts:
                raise NodeExecutionFailure(node["id"], str(exc), attempt + 1) from exc
    raise RuntimeError("Node exhausted retries.")


def _run_node(node_type: str, data: dict, values: dict) -> dict:
    value = next(iter(values.values()), "")
    if node_type == "customInput":
        name = data.get("inputName", "input")
        return {"value": values.get(name, values.get("value", data.get("sampleValue", "Hello from FlowPilot")))}
    if node_type == "text":
        template = data.get("text", "{{input}}")
        available = {**values, "input": value}
        rendered = re.sub(
            r"\{\{\s*([a-zA-Z_$][a-zA-Z0-9_$]*)\s*\}\}",
            lambda match: str(available.get(match.group(1), "")),
            template,
        )
        return {"value": rendered}
    if node_type == "llm":
        prompt = data.get("prompt") or str(value)
        prompt = prompt.replace("{{input}}", str(value))
        task = data.get("task", "generate")
        provider = os.getenv("FLOWPILOT_AI_PROVIDER", "mock").lower()
        if provider == "gemini":
            return _gemini_ai(prompt, task)
        if provider != "mock":
            raise ValueError("FLOWPILOT_AI_PROVIDER must be 'mock' or 'gemini'.")
        return {"value": _mock_ai(prompt, task), "provider": "mock", "simulated": True, "task": task}
    if node_type == "condition":
        expression = data.get("expression", "")
        match = re.fullmatch(r"\s*([a-zA-Z_][\w.]*)\s*(==|!=|>=|<=|>|<|contains)\s*(.*?)\s*", expression)
        if not match:
            raise ValueError("Condition must use field ==, !=, >, >=, <, <=, or contains value.")
        left = values.get(match.group(1), value)
        right_text = match.group(3).strip().strip("'\"")
        try:
            right = float(right_text)
            left = float(left)
        except (TypeError, ValueError):
            right = right_text
        operator = match.group(2)
        if operator == "==":
            passed = left == right
        elif operator == "!=":
            passed = left != right
        elif operator == "contains":
            passed = right in str(left)
        elif operator == ">":
            passed = left > right
        elif operator == ">=":
            passed = left >= right
        elif operator == "<":
            passed = left < right
        else:
            passed = left <= right
        return {"value": passed, "true": passed, "false": not passed}
    if node_type == "filter":
        operation = data.get("operation", "trim")
        text = str(value)
        operations = {
            "trim": lambda: text.strip(),
            "uppercase": lambda: text.upper(),
            "lowercase": lambda: text.lower(),
            "length": lambda: len(text),
        }
        if operation == "json_parse":
            return {"value": json.loads(text)}
        if operation not in operations:
            raise ValueError(f"Unsupported transformation operation: {operation}")
        return {"value": operations[operation]()}
    if node_type == "merge":
        incoming = list(values.values())
        mode = data.get("mode", "concat")
        if mode == "concat":
            merged = " ".join(str(item) for item in incoming)
        elif mode == "zip":
            merged = list(zip(*incoming)) if incoming and all(isinstance(item, list) for item in incoming) else incoming
        elif mode == "union":
            unique = {json.dumps(item, sort_keys=True, default=str): item for item in incoming}
            merged = list(unique.values())
        else:
            raise ValueError(f"Unsupported merge mode: {mode}")
        return {"value": merged}
    if node_type == "delay":
        time.sleep(min(max(float(data.get("seconds", 0)), 0), 2))
        return {"value": value}
    if node_type == "api":
        if not os.getenv("FLOWPILOT_HTTP_ALLOWLIST"):
            return {"value": value, "simulated": True, "message": "Configure FLOWPILOT_HTTP_ALLOWLIST to enable this request."}
        return _public_http_request(data, values, value)
    if node_type == "email":
        return {
            "value": {"to": data.get("to", ""), "subject": data.get("subject", "Draft"), "body": str(value)},
            "simulated": True,
            "sent": False,
        }
    if node_type == "approval":
        return {"value": value, "simulated": True, "approved": True}
    if node_type == "customOutput":
        return {"value": value}
    raise ValueError(f"Unsupported node type: {node_type}")


def _mock_ai(prompt: str, task: str) -> str:
    clean = " ".join(prompt.split())
    if task == "classify_email":
        text = clean.lower()
        category = "support" if any(term in text for term in ("help", "issue", "problem", "error")) else "general"
        return json.dumps({"category": category, "simulated": True})
    if task == "sentiment":
        text = clean.lower()
        sentiment = "positive" if any(word in text for word in ("great", "love", "excellent", "thanks")) else "negative" if any(word in text for word in ("bad", "broken", "angry", "hate")) else "neutral"
        return json.dumps({"sentiment": sentiment, "simulated": True})
    if task == "summarize":
        return f"Simulated summary: {clean[:240]}{'...' if len(clean) > 240 else ''}"
    if task == "extract":
        return json.dumps({"text": clean[:240], "simulated": True})
    return f"Simulated AI response: {clean[:400]}"


def _gemini_ai(prompt: str, task: str) -> dict:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is required when FLOWPILOT_AI_PROVIDER=gemini.")
    instruction = {
        "classify_email": "Classify the email as support, sales, or general. Return a concise JSON object.",
        "sentiment": "Analyze the sentiment and return a concise JSON object.",
        "summarize": "Summarize the provided text faithfully and concisely.",
        "extract": "Extract key information from the provided text as a concise JSON object.",
    }.get(task, "Answer the prompt helpfully and concisely.")
    model = os.getenv("FLOWPILOT_GEMINI_MODEL", "gemini-2.5-flash")
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    request = Request(
        f"{endpoint}?{urlencode({'key': api_key})}",
        data=json.dumps({"contents": [{"parts": [{"text": f"{instruction}\n\n{prompt}"}]}]}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=20) as response:
        result = json.loads(response.read(1_000_000))
    candidates = result.get("candidates", [])
    if not candidates:
        raise ValueError("Gemini returned no response candidates.")
    text = "".join(part.get("text", "") for part in candidates[0].get("content", {}).get("parts", []))
    usage = result.get("usageMetadata", {})
    return {
        "value": text,
        "provider": "gemini",
        "simulated": False,
        "task": task,
        "token_usage": {
            "prompt": usage.get("promptTokenCount", 0),
            "completion": usage.get("candidatesTokenCount", 0),
            "total": usage.get("totalTokenCount", 0),
        },
    }


def _public_http_request(data: dict, values: dict, value: Any) -> dict:
    url = data.get("url", "")
    parsed = urlsplit(url)
    allowlist = {host.strip().lower() for host in os.getenv("FLOWPILOT_HTTP_ALLOWLIST", "").split(",") if host.strip()}
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in allowlist or parsed.username or parsed.password:
        raise ValueError("HTTP node requires an HTTPS URL whose hostname is in FLOWPILOT_HTTP_ALLOWLIST.")
    if parsed.port not in {None, 443}:
        raise ValueError("HTTP node only permits the standard HTTPS port.")
    method = data.get("method", "GET").upper()
    if method not in {"GET", "POST", "PUT"}:
        raise ValueError("HTTP node only permits GET, POST, and PUT.")
    addresses = {
        result[4][0]
        for result in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    }
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise ValueError("HTTP node destination must resolve exclusively to public IP addresses.")

    class PinnedHTTPSConnection(HTTPSConnection):
        def connect(self):
            address = sorted(addresses)[0]
            raw_socket = socket.create_connection((address, 443), self.timeout, self.source_address)
            self.sock = self._context.wrap_socket(raw_socket, server_hostname=self.host)

    connection = PinnedHTTPSConnection(host, timeout=8, context=ssl.create_default_context())
    body = data.get("body", values.get("body", value))
    encoded_body = json.dumps(body).encode() if body is not None else None
    connection.request(
        method,
        f"{parsed.path or '/'}{'?' + parsed.query if parsed.query else ''}",
        body=encoded_body,
        headers={"Host": host, "Content-Type": "application/json"},
    )
    response = connection.getresponse()
    content = response.read(1_000_000)
    connection.close()
    try:
        content_value = json.loads(content)
    except (ValueError, UnicodeDecodeError):
        content_value = content.decode("utf-8", errors="replace")
    if response.status >= 400:
        raise ValueError(f"HTTP request failed with status {response.status}.")
    return {"value": content_value, "status": response.status, "simulated": False}


def _session():
    from database import SessionLocal

    return SessionLocal()
