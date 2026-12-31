import base64
import csv
import io
import os

import pytest
from openpyxl import load_workbook

import website_monitor
from invoice_processor import generate_sample_invoice_pdf, process_invoice_pdf


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://localhost:8000/health",
        "http://127.0.0.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/",
        "ftp://example.com/file",
        "https://user:pass@example.com/",
        "https://example.com:8443/",
    ],
)
def test_website_monitor_blocks_unsafe_or_private_urls(bad_url):
    with pytest.raises(ValueError):
        website_monitor.validate_public_url(bad_url)


def test_website_monitor_enforces_approved_domains(monkeypatch):
    monkeypatch.setattr(
        website_monitor.socket,
        "getaddrinfo",
        lambda host, port, type=None: [(2, 1, 6, "", ("93.184.216.34", port))],
    )
    url, *_ = website_monitor.validate_public_url("https://status.example.com/ping", approved_domains="example.com")
    assert url == "https://status.example.com/ping"
    with pytest.raises(ValueError, match="approved domains"):
        website_monitor.validate_public_url("https://other.org/", approved_domains="example.com")


def test_website_monitor_retries_and_manages_incidents_and_uptime(client, auth_headers, monkeypatch):
    monkeypatch.setenv("FLOWPILOT_DISABLE_SCHEDULER", "1")
    monkeypatch.setattr(
        website_monitor.socket,
        "getaddrinfo",
        lambda host, port, type=None: [(2, 1, 6, "", ("93.184.216.34", port))],
    )
    monkeypatch.setattr(website_monitor.time, "sleep", lambda _s: None)

    responses = iter([
        (503, 120.0),
        (502, 130.0),
        (200, 85.5),
    ])
    monkeypatch.setattr(
        website_monitor,
        "_perform_single_http_check",
        lambda *_args, **_kwargs: next(responses),
    )

    # First run: fails twice, recovers on attempt 3 -> UP
    check_ok = website_monitor.check_website_with_retries("https://example.com", max_retries=3)
    assert check_ok["is_up"] is True
    assert check_ok["status_code"] == 200
    assert check_ok["attempts"] == 3

    # Create workflow from template and run DOWN -> opens incident & creates alert draft
    template = next(
        item for item in client.get("/templates").json() if item["slug"] == "website-uptime-monitoring"
    )
    workflow_id = client.post(
        "/workflows",
        headers=auth_headers,
        json={"name": template["name"], "nodes": template["nodes"], "edges": template["edges"]},
    ).json()["id"]

    # Always 503 -> exhausts 3 retries (4 attempts) -> DOWN
    monkeypatch.setattr(
        website_monitor,
        "_perform_single_http_check",
        lambda *_args, **_kwargs: (503, 210.0),
    )
    down_id = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"url": "https://example.com", "alert_email": "ops@example.test"}},
    ).json()["id"]
    down_exec = client.get(f"/executions/{down_id}", headers=auth_headers).json()
    assert down_exec["status"] == "succeeded"
    report_down = down_exec["output"]["monitor_report"]
    assert report_down["is_up"] is False
    assert report_down["attempts"] == 4
    assert report_down["uptime_percentage"] == 0.0
    assert report_down["open_incidents_count"] == 1
    assert report_down["alert_draft"]["sent"] is False
    assert "503" in report_down["alert_draft"]["email"]["subject"]
    # Alert node executed when DOWN
    node_statuses_down = {n["node_id"]: n["status"] for n in down_exec["nodes"]}
    assert node_statuses_down["alert-1"] == "succeeded"

    # Recovery: 200 OK -> resolves incident, uptime becomes 50.0%
    monkeypatch.setattr(
        website_monitor,
        "_perform_single_http_check",
        lambda *_args, **_kwargs: (200, 95.0),
    )
    up_id = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"url": "https://example.com"}},
    ).json()["id"]
    up_exec = client.get(f"/executions/{up_id}", headers=auth_headers).json()
    report_up = up_exec["output"]["monitor_report"]
    assert report_up["is_up"] is True
    assert report_up["uptime_percentage"] == 50.0
    assert report_up["open_incidents_count"] == 0
    assert report_up["incidents"][0]["status"] == "resolved"
    # Alert branch skipped when UP
    node_statuses_up = {n["node_id"]: n["status"] for n in up_exec["nodes"]}
    assert node_statuses_up["alert-1"] == "skipped"

    # Schedule CRUD
    sched = client.post(
        "/monitors/schedules",
        headers=auth_headers,
        json={"workflow_id": workflow_id, "url": "https://example.com", "interval_seconds": 60, "max_retries": 3},
    )
    assert sched.status_code == 201
    sched_id = sched.json()["id"]
    assert len(client.get("/monitors/schedules", headers=auth_headers).json()) == 1
    paused = client.patch(f"/monitors/schedules/{sched_id}", headers=auth_headers, json={"enabled": False})
    assert paused.json()["enabled"] is False
    summary = client.get("/monitors/summary?url=https://example.com/", headers=auth_headers).json()
    assert summary["total_checks"] == 2
    assert summary["uptime_percentage"] == 50.0
    assert len(summary["history"]) == 2
    assert client.delete(f"/monitors/schedules/{sched_id}", headers=auth_headers).status_code == 204


def test_invoice_pymupdf_extraction_validation_duplicates_review_and_exports(client, auth_headers):
    samples = client.get("/invoices/samples").json()
    assert {s["id"] for s in samples} == {"valid-gst", "math-mismatch", "duplicate-check"}

    template = next(
        item for item in client.get("/templates").json() if item["slug"] == "automated-invoice-processing"
    )
    workflow_id = client.post(
        "/workflows",
        headers=auth_headers,
        json={"name": template["name"], "nodes": template["nodes"], "edges": template["edges"]},
    ).json()["id"]

    # 1. Valid GST invoice
    valid_pdf, valid_name = generate_sample_invoice_pdf("valid-gst")
    run1_id = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"invoice_pdf": {"filename": valid_name, "content_base64": base64.b64encode(valid_pdf).decode()}}},
    ).json()["id"]
    run1 = client.get(f"/executions/{run1_id}", headers=auth_headers).json()
    assert run1["status"] == "succeeded"
    inv1 = run1["output"]["invoice_result"]
    assert inv1["invoice_number"] == "ZCS-2026-1042"
    assert "Zenith Cloud Services" in inv1["vendor"]
    assert inv1["gstin"] == "29AABCU9603R1ZM"
    assert inv1["subtotal"] == 50000.0
    assert inv1["tax_amount"] == 9000.0
    assert inv1["tax_rate"] == 18.0
    assert inv1["total_amount"] == 59000.0
    assert inv1["calculation_valid"] is True
    assert inv1["is_duplicate"] is False
    assert inv1["review_status"] == "pending_review"

    # 2. Calculation mismatch invoice
    bad_pdf, bad_name = generate_sample_invoice_pdf("math-mismatch")
    run2_id = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"invoice_pdf": {"filename": bad_name, "content_base64": base64.b64encode(bad_pdf).decode()}}},
    ).json()["id"]
    inv2 = client.get(f"/executions/{run2_id}", headers=auth_headers).json()["output"]["invoice_result"]
    assert inv2["calculation_valid"] is False
    assert inv2["calculated_total"] == 35400.0
    assert inv2["total_amount"] == 36900.0
    assert inv2["difference"] == 1500.0

    # 3. Duplicate invoice (same vendor + invoice number as inv1)
    dup_pdf, dup_name = generate_sample_invoice_pdf("duplicate-check")
    run3_id = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"invoice_pdf": {"filename": dup_name, "content_base64": base64.b64encode(dup_pdf).decode()}}},
    ).json()["id"]
    inv3 = client.get(f"/executions/{run3_id}", headers=auth_headers).json()["output"]["invoice_result"]
    assert inv3["is_duplicate"] is True
    assert inv3["duplicate_of_id"] == inv1["invoice_id"]

    # Manual review & approval persisted in DB
    approved = client.post(
        f"/invoices/{inv1['invoice_id']}/review",
        headers=auth_headers,
        json={"status": "approved", "notes": "Verified against PO."},
    )
    assert approved.status_code == 200
    assert approved.json()["review_status"] == "approved"
    assert approved.json()["review_notes"] == "Verified against PO."

    rejected = client.post(
        f"/invoices/{inv2['invoice_id']}/review",
        headers=auth_headers,
        json={"status": "rejected", "notes": "Total off by 1500 INR."},
    )
    assert rejected.json()["review_status"] == "rejected"

    # CSV export
    csv_resp = client.get("/invoices/export.csv", headers=auth_headers)
    assert csv_resp.status_code == 200
    csv_rows = list(csv.reader(io.StringIO(csv_resp.text)))
    assert len(csv_rows) == 4  # header + 3 invoices
    assert "GSTIN" in csv_rows[0]

    # Excel (.xlsx) export
    xlsx_resp = client.get("/invoices/export.xlsx", headers=auth_headers)
    assert xlsx_resp.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_resp.content))
    ws = wb["Invoices"]
    assert ws.max_row == 4
    assert ws.cell(row=1, column=3).value == "Invoice Number"
    wb.close()

    # Sample PDF download endpoint works
    pdf_dl = client.get("/invoices/samples/valid-gst.pdf")
    assert pdf_dl.status_code == 200
    assert pdf_dl.headers["content-type"] == "application/pdf"
    assert pdf_dl.content.startswith(b"%PDF")

    # User isolation
    other = client.post(
        "/auth/register",
        json={"email": "other-inv@example.test", "name": "Other", "password": "safe-password-123"},
    ).json()
    assert client.get("/invoices", headers={"Authorization": f"Bearer {other['access_token']}"}).json() == []
    assert client.post(
        f"/invoices/{inv1['invoice_id']}/review",
        headers={"Authorization": f"Bearer {other['access_token']}"},
        json={"status": "approved"},
    ).status_code == 404


def test_invoice_rejects_invalid_uploads():
    with pytest.raises(ValueError, match=r"\.pdf"):
        process_invoice_pdf({"filename": "note.txt", "content_base64": base64.b64encode(b"hi").decode()})
    with pytest.raises(ValueError, match="invalid base64"):
        process_invoice_pdf({"filename": "inv.pdf", "content_base64": "!!!not-base64!!!"})
