import ipaddress
import os
import socket
import ssl
import threading
import time
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection, HTTPSConnection
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import desc, select

from database import Execution, MonitorCheck, MonitorIncident, MonitorSchedule, SessionLocal


_MAX_RESPONSE_BYTES = 16_384  # Read at most 16 KB to keep memory tiny on 8 GB laptops
_MIN_INTERVAL_SECONDS = 30
_MAX_INTERVAL_SECONDS = 86_400


def parse_approved_domains(raw: Any) -> set[str]:
    if not raw:
        return set()
    if isinstance(raw, (list, tuple, set)):
        items = raw
    else:
        items = str(raw).replace("\n", ",").split(",")
    domains: set[str] = set()
    for item in items:
        host = str(item).strip().lower()
        if not host:
            continue
        if "://" in host:
            parsed = urlsplit(host)
            host = (parsed.hostname or "").lower()
        host = host.strip(".").lstrip("*.")
        if host:
            domains.add(host)
    return domains


def _host_matches_allowlist(hostname: str, allowlist: set[str]) -> bool:
    for allowed in allowlist:
        if hostname == allowed or hostname.endswith(f".{allowed}"):
            return True
    return False


def validate_public_url(url: str, approved_domains: Any = None) -> tuple[str, str, str, int, list[str]]:
    """Validate URL scheme, optional approved-domain allowlist, and public global IP resolution."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("A website URL is required for uptime monitoring.")
    cleaned = url.strip()
    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Only http:// and https:// public website URLs are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("URLs must not contain embedded credentials.")
    hostname = (parsed.hostname or "").lower().strip(".")
    if not hostname:
        raise ValueError("Enter a valid website hostname.")
    if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".local"):
        raise ValueError("Localhost and internal hostnames are blocked for security.")

    port = parsed.port
    default_port = 443 if parsed.scheme == "https" else 80
    if port is not None and port not in {80, 443}:
        raise ValueError("Only standard HTTP (80) and HTTPS (443) ports are permitted.")
    resolved_port = port or default_port

    env_allowlist = parse_approved_domains(os.getenv("FLOWPILOT_MONITOR_ALLOWLIST", ""))
    node_allowlist = parse_approved_domains(approved_domains)
    if env_allowlist and not _host_matches_allowlist(hostname, env_allowlist):
        raise ValueError(
            f"Host '{hostname}' is not in FLOWPILOT_MONITOR_ALLOWLIST."
        )
    if node_allowlist and not _host_matches_allowlist(hostname, node_allowlist):
        raise ValueError(
            f"Host '{hostname}' is not in the approved domains list ({', '.join(sorted(node_allowlist))})."
        )

    try:
        results = socket.getaddrinfo(hostname, resolved_port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve hostname '{hostname}': {exc}") from exc

    addresses = sorted({res[4][0] for res in results})
    if not addresses:
        raise ValueError(f"Hostname '{hostname}' did not resolve to any IP address.")
    for address in addresses:
        ip_obj = ipaddress.ip_address(address)
        if not ip_obj.is_global:
            raise ValueError(
                f"Blocked non-public destination IP ({address}) for '{hostname}'."
            )

    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    normalized_url = f"{parsed.scheme}://{hostname}{'' if resolved_port == default_port else f':{resolved_port}'}{path}"
    return normalized_url, parsed.scheme, hostname, resolved_port, addresses


def _perform_single_http_check(
    scheme: str,
    hostname: str,
    port: int,
    path: str,
    addresses: list[str],
    timeout_seconds: float,
) -> tuple[int, float]:
    """Perform a single SSRF-pinned HTTP/HTTPS GET request and return (status_code, latency_ms)."""
    target_ip = addresses[0]
    started = time.perf_counter()
    connection = None
    try:
        if scheme == "https":
            ctx = ssl.create_default_context()

            class PinnedHTTPS(HTTPSConnection):
                def connect(self):
                    raw = socket.create_connection((target_ip, port), self.timeout, self.source_address)
                    self.sock = self._context.wrap_socket(raw, server_hostname=hostname)

            connection = PinnedHTTPS(hostname, port=port, timeout=timeout_seconds, context=ctx)
        else:
            class PinnedHTTP(HTTPConnection):
                def connect(self):
                    self.sock = socket.create_connection((target_ip, port), self.timeout, self.source_address)

            connection = PinnedHTTP(hostname, port=port, timeout=timeout_seconds)

        connection.request(
            "GET",
            path,
            headers={
                "Host": hostname,
                "User-Agent": "FlowPilot-UptimeMonitor/1.0",
                "Accept": "*/*",
                "Connection": "close",
            },
        )
        response = connection.getresponse()
        # Drain small slice only to keep memory tiny
        response.read(_MAX_RESPONSE_BYTES)
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        return int(response.status), latency_ms
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


def check_website_with_retries(
    url: str,
    approved_domains: Any = None,
    max_retries: int = 3,
    timeout_seconds: float = 8.0,
) -> dict[str, Any]:
    """Validate public URL and perform a real HTTP check with up to 3 retries."""
    retries = min(max(int(max_retries), 0), 3)
    timeout = min(max(float(timeout_seconds), 1.0), 20.0)
    normalized_url, scheme, hostname, port, addresses = validate_public_url(url, approved_domains)
    parsed = urlsplit(normalized_url)
    path = f"{parsed.path or '/'}{'?' + parsed.query if parsed.query else ''}"

    last_status: int | None = None
    last_error: str | None = None
    last_latency_ms: float = 0.0
    total_attempts = retries + 1

    for attempt in range(1, total_attempts + 1):
        started = time.perf_counter()
        try:
            status_code, latency_ms = _perform_single_http_check(
                scheme, hostname, port, path, addresses, timeout
            )
            last_status = status_code
            last_latency_ms = latency_ms
            if 200 <= status_code < 400:
                return {
                    "url": normalized_url,
                    "is_up": True,
                    "status_code": status_code,
                    "response_time_ms": latency_ms,
                    "attempts": attempt,
                    "max_retries": retries,
                    "error": None,
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                }
            last_error = f"HTTP {status_code} returned by {hostname}"
        except Exception as exc:
            last_latency_ms = round((time.perf_counter() - started) * 1000, 1)
            last_error = str(exc) or exc.__class__.__name__

        if attempt < total_attempts:
            time.sleep(min(0.25 * attempt, 0.75))

    return {
        "url": normalized_url,
        "is_up": False,
        "status_code": last_status,
        "response_time_ms": last_latency_ms,
        "attempts": total_attempts,
        "max_retries": retries,
        "error": last_error or "Website check failed.",
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def _build_alert_draft(
    url: str,
    status_code: int | None,
    error: str | None,
    attempts: int,
    uptime_percentage: float,
    checked_at_iso: str,
    recipient_email: str = "",
) -> dict[str, Any]:
    reason = f"HTTP {status_code}" if status_code is not None else (error or "Connection failure")
    subject = f"[ALERT] Website Unavailable: {url} ({reason})"
    body = (
        f"Website Uptime Alert\n\n"
        f"Monitored URL: {url}\n"
        f"Status: DOWN / Unavailable\n"
        f"HTTP Status: {status_code if status_code is not None else 'No response'}\n"
        f"Error: {error or 'Non-2xx/3xx status returned'}\n"
        f"Attempts made: {attempts}\n"
        f"Observed uptime: {uptime_percentage:.2f}%\n"
        f"Checked at (UTC): {checked_at_iso}\n\n"
        f"Recommended checks:\n"
        f"- Verify server health, process status, and reverse proxy logs.\n"
        f"- Check DNS resolution and TLS certificate validity.\n"
        f"- Inspect recent deployments or upstream dependency outages.\n\n"
        f"This alert draft was generated automatically by FlowPilot's rule-based monitor "
        f"and has NOT been sent."
    )
    return {
        "type": "email_draft",
        "template_generated": True,
        "sent": False,
        "auto_sent": False,
        "category_label": "Outage alert",
        "tone": "concise",
        "template_name": "Downtime alert draft",
        "email": {
            "to": recipient_email,
            "to_name": "",
            "subject": subject,
            "body": body,
        },
        "extracted": {"url": url, "status_code": status_code, "attempts": attempts},
        "missing_fields": [],
        "available_templates": [],
        "notice": "Alert draft generated from real HTTP failure data. Emails are NEVER sent automatically.",
    }


def record_check_and_build_report(
    *,
    owner_id: int | None,
    workflow_id: int | None,
    execution_id: int | None,
    schedule_id: int | None,
    check_result: dict[str, Any],
    alert_email: str = "",
) -> dict[str, Any]:
    """Persist check + update incident lifecycle in DB and return full live report."""
    url = check_result["url"]
    now = datetime.now(timezone.utc)
    if owner_id is None:
        uptime_pct = 100.0 if check_result["is_up"] else 0.0
        alert_draft = (
            _build_alert_draft(
                url,
                check_result["status_code"],
                check_result["error"],
                check_result["attempts"],
                uptime_pct,
                check_result["checked_at"],
                alert_email,
            )
            if not check_result["is_up"]
            else None
        )
        return {
            "type": "website_monitor",
            "method": "Real HTTP/HTTPS check with pinned public IP validation",
            "simulated": False,
            **check_result,
            "uptime_percentage": uptime_pct,
            "total_checks": 1,
            "successful_checks": 1 if check_result["is_up"] else 0,
            "failed_checks": 0 if check_result["is_up"] else 1,
            "avg_response_time_ms": check_result["response_time_ms"],
            "min_response_time_ms": check_result["response_time_ms"],
            "max_response_time_ms": check_result["response_time_ms"],
            "history": [
                {
                    "checked_at": check_result["checked_at"],
                    "response_time_ms": check_result["response_time_ms"],
                    "status_code": check_result["status_code"],
                    "is_up": check_result["is_up"],
                    "error": check_result["error"],
                }
            ],
            "incidents": [],
            "open_incidents_count": 0 if check_result["is_up"] else 1,
            "alert_draft": alert_draft,
        }

    with SessionLocal() as db:
        record = MonitorCheck(
            owner_id=owner_id,
            workflow_id=workflow_id,
            schedule_id=schedule_id,
            execution_id=execution_id,
            url=url,
            is_up=check_result["is_up"],
            status_code=check_result["status_code"],
            response_time_ms=check_result["response_time_ms"],
            attempts=check_result["attempts"],
            error=check_result["error"],
            checked_at=now,
        )
        db.add(record)
        db.flush()

        # Recompute real uptime & latency metrics for this owner + URL
        all_checks = db.scalars(
            select(MonitorCheck)
            .where(MonitorCheck.owner_id == owner_id, MonitorCheck.url == url)
            .order_by(desc(MonitorCheck.checked_at))
            .limit(200)
        ).all()
        total_checks = len(all_checks)
        successful_checks = sum(1 for item in all_checks if item.is_up)
        failed_checks = total_checks - successful_checks
        uptime_pct = round((successful_checks / total_checks) * 100, 2) if total_checks else 0.0
        latencies = [item.response_time_ms for item in all_checks if item.response_time_ms is not None]
        avg_ms = round(sum(latencies) / len(latencies), 1) if latencies else 0.0
        min_ms = round(min(latencies), 1) if latencies else 0.0
        max_ms = round(max(latencies), 1) if latencies else 0.0

        # Manage incident lifecycle
        open_incident = db.scalar(
            select(MonitorIncident)
            .where(
                MonitorIncident.owner_id == owner_id,
                MonitorIncident.url == url,
                MonitorIncident.status == "open",
            )
            .order_by(desc(MonitorIncident.started_at))
        )
        alert_draft = None
        if not check_result["is_up"]:
            alert_draft = _build_alert_draft(
                url,
                check_result["status_code"],
                check_result["error"],
                check_result["attempts"],
                uptime_pct,
                check_result["checked_at"],
                alert_email,
            )
            if open_incident is None:
                db.add(
                    MonitorIncident(
                        owner_id=owner_id,
                        workflow_id=workflow_id,
                        url=url,
                        status="open",
                        started_at=now,
                        failure_count=1,
                        last_status_code=check_result["status_code"],
                        last_error=check_result["error"],
                        alert_subject=alert_draft["email"]["subject"],
                        alert_body=alert_draft["email"]["body"],
                    )
                )
            else:
                open_incident.failure_count += 1
                open_incident.last_status_code = check_result["status_code"]
                open_incident.last_error = check_result["error"]
                open_incident.alert_subject = alert_draft["email"]["subject"]
                open_incident.alert_body = alert_draft["email"]["body"]
        elif open_incident is not None:
            open_incident.status = "resolved"
            open_incident.resolved_at = now

        if schedule_id is not None:
            schedule = db.get(MonitorSchedule, schedule_id)
            if schedule is not None:
                schedule.last_checked_at = now
                schedule.next_check_at = now + timedelta(seconds=max(_MIN_INTERVAL_SECONDS, schedule.interval_seconds))

        db.commit()

        incidents = db.scalars(
            select(MonitorIncident)
            .where(MonitorIncident.owner_id == owner_id, MonitorIncident.url == url)
            .order_by(desc(MonitorIncident.started_at))
            .limit(20)
        ).all()

        history_points = [
            {
                "id": item.id,
                "checked_at": item.checked_at.isoformat(),
                "response_time_ms": item.response_time_ms,
                "status_code": item.status_code,
                "is_up": item.is_up,
                "attempts": item.attempts,
                "error": item.error,
            }
            for item in reversed(all_checks[:30])
        ]

        incident_rows = [serialize_incident(inc) for inc in incidents]

    return {
        "type": "website_monitor",
        "method": "Real HTTP/HTTPS check with pinned public IP validation",
        "simulated": False,
        **check_result,
        "uptime_percentage": uptime_pct,
        "total_checks": total_checks,
        "successful_checks": successful_checks,
        "failed_checks": failed_checks,
        "avg_response_time_ms": avg_ms,
        "min_response_time_ms": min_ms,
        "max_response_time_ms": max_ms,
        "history": history_points,
        "incidents": incident_rows,
        "open_incidents_count": sum(1 for row in incident_rows if row["status"] == "open"),
        "alert_draft": alert_draft,
    }


def serialize_incident(inc: MonitorIncident) -> dict[str, Any]:
    return {
        "id": inc.id,
        "workflow_id": inc.workflow_id,
        "url": inc.url,
        "status": inc.status,
        "started_at": inc.started_at.isoformat(),
        "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
        "failure_count": inc.failure_count,
        "last_status_code": inc.last_status_code,
        "last_error": inc.last_error,
        "alert_subject": inc.alert_subject,
        "alert_body": inc.alert_body,
    }


def serialize_schedule(schedule: MonitorSchedule) -> dict[str, Any]:
    return {
        "id": schedule.id,
        "workflow_id": schedule.workflow_id,
        "url": schedule.url,
        "approved_domains": schedule.approved_domains,
        "interval_seconds": schedule.interval_seconds,
        "timeout_seconds": schedule.timeout_seconds,
        "max_retries": schedule.max_retries,
        "enabled": schedule.enabled,
        "last_checked_at": schedule.last_checked_at.isoformat() if schedule.last_checked_at else None,
        "next_check_at": schedule.next_check_at.isoformat() if schedule.next_check_at else None,
        "created_at": schedule.created_at.isoformat(),
    }


def run_due_scheduled_checks() -> int:
    """Execute any enabled monitor schedules that are due right now (single-pass, low memory)."""
    now = datetime.now(timezone.utc)
    due_ids: list[int] = []
    with SessionLocal() as db:
        due_rows = db.scalars(
            select(MonitorSchedule).where(MonitorSchedule.enabled.is_(True))
        ).all()
        for row in due_rows:
            next_at = row.next_check_at
            if next_at is not None and next_at.tzinfo is None:
                next_at = next_at.replace(tzinfo=timezone.utc)
            if next_at is None or next_at <= now:
                due_ids.append(row.id)

    executed = 0
    for schedule_id in due_ids:
        with SessionLocal() as db:
            schedule = db.get(MonitorSchedule, schedule_id)
            if not schedule or not schedule.enabled:
                continue
            owner_id = schedule.owner_id
            workflow_id = schedule.workflow_id
            url = schedule.url
            approved = schedule.approved_domains
            interval = max(_MIN_INTERVAL_SECONDS, min(_MAX_INTERVAL_SECONDS, schedule.interval_seconds))
            timeout = schedule.timeout_seconds
            retries = schedule.max_retries
            # Advance next_check_at upfront so overlapping ticks never duplicate a run
            schedule.next_check_at = now + timedelta(seconds=interval)
            execution = Execution(
                workflow_id=workflow_id,
                owner_id=owner_id,
                status="running",
                input_data=f'{{"url": "{url}", "scheduled": true}}',
            )
            db.add(execution)
            db.commit()
            execution_id = execution.id

        try:
            check_result = check_website_with_retries(
                url,
                approved_domains=approved,
                max_retries=retries,
                timeout_seconds=timeout,
            )
            report = record_check_and_build_report(
                owner_id=owner_id,
                workflow_id=workflow_id,
                execution_id=execution_id,
                schedule_id=schedule_id,
                check_result=check_result,
            )
            import json
            with SessionLocal() as db:
                ex = db.get(Execution, execution_id)
                if ex:
                    ex.status = "succeeded"
                    ex.output_data = json.dumps({"monitor_report": report}, default=str)
                    ex.duration_ms = int(round(check_result.get("response_time_ms", 0)))
                    ex.finished_at = datetime.now(timezone.utc)
                    db.commit()
            executed += 1
        except Exception as exc:
            with SessionLocal() as db:
                ex = db.get(Execution, execution_id)
                if ex:
                    ex.status = "failed"
                    ex.error = str(exc)
                    ex.finished_at = datetime.now(timezone.utc)
                    db.commit()
    return executed


class MonitorScheduler:
    """Tiny single-thread background polling loop suitable for 8 GB laptops."""

    def __init__(self, poll_seconds: float = 15.0):
        self._poll_seconds = poll_seconds
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if os.getenv("FLOWPILOT_DISABLE_SCHEDULER") == "1":
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="flowpilot-monitor-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                run_due_scheduled_checks()
            except Exception:
                pass
            self._stop_event.wait(self._poll_seconds)
