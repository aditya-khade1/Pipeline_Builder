import csv
import io
import pytest

import engine
from lead_qualification import qualify_lead, resolve_scoring_config


HOT_PROSE_LEAD = """\
Hi team,

I am Priya Deshmukh, CTO at Crestline Fintech Pvt. Ltd., based in Bengaluru, India.
We have 450 employees and our manual lead qualification and billing workflows are
creating serious bottlenecks and causing us to lose deals every week.

We need workflow automation with CRM integration, API webhooks, and analytics dashboards.
We have an approved budget of ₹35 lakh and need to go live within 30 days.
I am the final decision maker and ready to sign once we review the demo.

Please schedule a demo this week.

Best regards,
Priya Deshmukh
CTO
Crestline Fintech Pvt. Ltd.
"""

WARM_LEAD = """\
Name: Vikram Mehta
Company: Horizon Logistics LLP
Location: Pune, India
Designation: Operations Manager
Company Size: 120 employees
Budget: ₹8–12 lakh estimated
Purchase Timeline: Within 2 months
Authority: Leading the evaluation and will recommend options to leadership
Requirements: We are looking to automate shipment onboarding and improve reporting dashboards.
Interest: Moderate - evaluating a few vendors
"""

COLD_LEAD = """\
Hi,
I am Arjun, a student researcher in Jaipur looking at tools for an academic project.
We have no budget allocated and no immediate timeline. Just browsing to learn more,
not the decision maker and not looking to buy right now.
"""

INCOMPLETE_LEAD = """\
Hi, can someone share more information about your platform? Thanks!
"""


def test_hot_lead_prose_extraction_and_scoring():
    result = qualify_lead(HOT_PROSE_LEAD)

    assert result["type"] == "lead_qualification"
    assert result["engine"] == "rule_based"
    assert result["ai_generated"] is False
    assert result["classification"] == "Hot"
    assert 80 <= result["lead_score"] <= 100

    customer = result["customer"]
    assert customer["customer_name"] == "Priya Deshmukh"
    assert customer["company_name"] == "Crestline Fintech Pvt. Ltd"
    assert customer["location"] == "Bengaluru, India"
    assert customer["designation"] == "CTO"
    assert "450" in customer["company_size"]
    assert customer["budget"] == "₹35 lakh"
    assert customer["decision_making_authority"] == "Final Decision Maker"
    assert customer["business_requirements"]
    assert customer["interest_level"] == "High"

    assert result["budget_details"]["currency"] == "INR"
    assert result["budget_details"]["normalized_inr"] == 3_500_000.0
    assert result["budget_details"]["approval_status"] == "approved"

    for dim in ("budget", "authority", "need", "timeline"):
        assert result["scoring_breakdown"][dim]["max_score"] == 25
        assert result["scoring_breakdown"][dim]["reason"]
        assert result["scoring_breakdown"][dim]["score"] > 0

    assert result["follow_up_email"]["sent"] is False
    assert result["follow_up_email"]["generated_by"] == "rule_based_template"
    assert "Priya" in result["follow_up_email"]["body"]
    assert len(result["recommended_actions"]) >= 2


def test_warm_lead_structured_key_value():
    result = qualify_lead(WARM_LEAD)

    assert result["classification"] == "Warm"
    assert 50 <= result["lead_score"] <= 79
    customer = result["customer"]
    assert customer["customer_name"] == "Vikram Mehta"
    assert customer["company_name"] == "Horizon Logistics LLP"
    assert customer["location"] == "Pune, India"
    assert customer["designation"] == "Operations Manager"
    assert "120" in customer["company_size"]
    assert result["budget_details"]["is_range"] is True
    assert result["budget_details"]["amount_min"] == 800_000.0
    assert result["budget_details"]["amount_max"] == 1_200_000.0
    assert result["budget_details"]["normalized_inr"] == 1_000_000.0
    assert customer["interest_level"] == "Moderate"
    assert result["data_completeness"]["extracted"] == 10
    assert result["missing_fields"] == []


def test_cold_lead_scores_low_with_explicit_reasons():
    result = qualify_lead(COLD_LEAD)

    assert result["classification"] == "Cold"
    assert 0 <= result["lead_score"] <= 49
    assert result["scoring_breakdown"]["budget"]["score"] == 0
    assert "no budget" in result["scoring_breakdown"]["budget"]["reason"].lower()
    assert result["customer"]["interest_level"] == "Low"
    assert result["scoring_breakdown"]["authority"]["score"] <= 10


def test_incomplete_and_empty_leads_report_missing_fields_explicitly():
    result = qualify_lead(INCOMPLETE_LEAD)

    assert result["classification"] == "Cold"
    assert result["lead_score"] < 50
    missing_keys = {item["field"] for item in result["missing_fields"]}
    for required in (
        "customer_name",
        "company_name",
        "location",
        "designation",
        "company_size",
        "budget",
        "purchase_timeline",
        "decision_making_authority",
        "business_requirements",
    ):
        assert required in missing_keys
        assert result["customer"][required] is None
    assert result["data_completeness"]["percentage"] < 20
    # Follow-up email must not fabricate names or companies
    assert "Hi there," in result["follow_up_email"]["body"]

    empty = qualify_lead("")
    assert empty["lead_score"] == 0
    assert empty["classification"] == "Cold"
    assert len(empty["missing_fields"]) == 10


@pytest.mark.parametrize(
    ("raw_budget", "expected_currency", "expected_inr", "expected_range"),
    [
        ("Budget: ₹15 lakh", "INR", 1_500_000.0, False),
        ("Budget: Rs. 15 lakhs", "INR", 1_500_000.0, False),
        ("Budget: INR 12 lac", "INR", 1_200_000.0, False),
        ("Budget: ₹15L", "INR", 1_500_000.0, False),
        ("Budget: ₹2 crore", "INR", 20_000_000.0, False),
        ("Budget: Rs. 1.5 Cr", "INR", 15_000_000.0, False),
        ("Budget: ₹12,50,000", "INR", 1_250_000.0, False),
        ("Budget: ₹1,25,00,000", "INR", 12_500_000.0, False),
        ("Budget: ₹10–15 lakh", "INR", 1_250_000.0, True),
        ("Budget: Rs. 1-2 Cr", "INR", 15_000_000.0, True),
        ("Budget: $50,000", "USD", 4_200_000.0, False),
        ("Budget: $100k", "USD", 8_400_000.0, False),
    ],
)
def test_indian_and_international_currency_parsing(
    raw_budget, expected_currency, expected_inr, expected_range
):
    result = qualify_lead(raw_budget)
    details = result["budget_details"]
    assert details is not None
    assert details["currency"] == expected_currency
    assert details["normalized_inr"] == pytest.approx(expected_inr)
    assert details["is_range"] is expected_range


def test_non_budget_numbers_are_not_misread_as_currency():
    result = qualify_lead("We have 500 employees and want to launch in 30 days in 2026.")
    assert result["budget_details"] is None
    assert result["customer"]["budget"] is None
    assert result["scoring_breakdown"]["budget"]["score"] == 0


def test_negated_authority_overrides_senior_title():
    lead = (
        "Name: Sneha Kulkarni\n"
        "Designation: Director of IT\n"
        "Authority: Not the final decision maker; need approval from CFO and board\n"
    )
    result = qualify_lead(lead)
    assert result["scoring_breakdown"]["authority"]["score"] < 20


def test_configurable_scoring_thresholds_and_weights():
    custom_config = {
        "weights": {"budget": 40, "authority": 20, "need": 20, "timeline": 20},
        "classification_thresholds": {"hot_min": 90, "warm_min": 60},
        "budget_thresholds_inr": {"minimal": 1, "low": 500_000, "medium": 2_000_000, "high": 5_000_000},
    }
    result = qualify_lead(WARM_LEAD, scoring_config=custom_config)
    assert result["scoring_breakdown"]["budget"]["max_score"] == 40
    assert result["scoring_breakdown"]["authority"]["max_score"] == 20
    assert result["scoring_config"]["classification_thresholds"] == {"hot_min": 90, "warm_min": 60}

    with pytest.raises(ValueError, match="sum to 100"):
        resolve_scoring_config({"weights": {"budget": 50, "authority": 25, "need": 25, "timeline": 25}})
    with pytest.raises(ValueError, match="warm_min < hot_min"):
        resolve_scoring_config({"classification_thresholds": {"hot_min": 50, "warm_min": 70}})


def test_template_uses_rule_based_lead_qualification():
    from main import _templates

    template = next(item for item in _templates() if item["slug"] == "sales-lead-qualification")
    assert "rule-based" in template["description"].lower()
    assert "bant" in template["description"].lower()
    input_node = next(node for node in template["nodes"] if node["type"] == "customInput")
    llm_node = next(node for node in template["nodes"] if node["type"] == "llm")
    output_node = next(node for node in template["nodes"] if node["type"] == "customOutput")
    assert input_node["data"]["inputName"] == "lead"
    assert llm_node["data"]["task"] == "lead_qualification"
    assert llm_node["data"]["scoringConfig"]["weights"] == {"budget": 25, "authority": 25, "need": 25, "timeline": 25}
    assert output_node["data"]["outputName"] == "qualification"


def test_end_to_end_workflow_history_no_double_encoding_and_csv_export(
    client, auth_headers, monkeypatch
):
    monkeypatch.setenv("FLOWPILOT_AI_PROVIDER", "gemini")

    def fail_if_gemini_called(*_args, **_kwargs):
        raise AssertionError("Gemini must not be called for rule-based lead qualification.")

    monkeypatch.setattr(engine, "_gemini_ai", fail_if_gemini_called)

    template = next(
        item for item in client.get("/templates").json() if item["slug"] == "sales-lead-qualification"
    )
    workflow_id = client.post(
        "/workflows",
        headers=auth_headers,
        json={
            "name": template["name"],
            "description": template["description"],
            "nodes": template["nodes"],
            "edges": template["edges"],
        },
    ).json()["id"]

    cases = [
        (HOT_PROSE_LEAD, "Hot"),
        (WARM_LEAD, "Warm"),
        (COLD_LEAD, "Cold"),
        (INCOMPLETE_LEAD, "Cold"),
    ]
    execution_ids = []
    for text, expected_class in cases:
        started = client.post(
            f"/workflows/{workflow_id}/run",
            headers=auth_headers,
            json={"input": {"lead": text}},
        )
        assert started.status_code == 202
        exec_id = started.json()["id"]
        execution_ids.append(exec_id)

        execution = client.get(f"/executions/{exec_id}", headers=auth_headers).json()
        assert execution["status"] == "succeeded"
        qual = execution["output"]["qualification"]
        # Must be a real JSON object (dict), NOT a double-encoded JSON string
        assert isinstance(qual, dict)
        assert qual["type"] == "lead_qualification"
        assert qual["classification"] == expected_class
        assert qual["ai_generated"] is False

        ai_node = next(node for node in execution["nodes"] if node["node_id"] == "ai-1")
        assert ai_node["output"]["provider"] == "rule_based"
        assert ai_node["output"]["simulated"] is False

    # Verify stored in execution history
    history = client.get("/executions?limit=20", headers=auth_headers).json()
    history_ids = {item["id"] for item in history}
    assert set(execution_ids).issubset(history_ids)

    # Single execution CSV export
    single_csv = client.get(f"/executions/{execution_ids[0]}/export.csv", headers=auth_headers)
    assert single_csv.status_code == 200
    assert single_csv.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(single_csv.text)))
    assert len(rows) == 2
    assert "Classification" in rows[0]
    assert "Lead Score" in rows[0]
    class_idx = rows[0].index("Classification")
    assert rows[1][class_idx] == "Hot"

    # Bulk CSV export
    bulk_csv = client.get("/executions/leads/export.csv", headers=auth_headers)
    assert bulk_csv.status_code == 200
    bulk_rows = list(csv.reader(io.StringIO(bulk_csv.text)))
    assert len(bulk_rows) == 5  # header + 4 runs
    classes = [r[class_idx] for r in bulk_rows[1:]]
    assert classes.count("Hot") == 1
    assert classes.count("Warm") == 1
    assert classes.count("Cold") == 2

    # User isolation: another user cannot export someone else's execution CSV
    other = client.post(
        "/auth/register",
        json={"email": "other-lead@example.test", "name": "Other", "password": "safe-password-123"},
    ).json()
    forbidden = client.get(
        f"/executions/{execution_ids[0]}/export.csv",
        headers={"Authorization": f"Bearer {other['access_token']}"},
    )
    assert forbidden.status_code == 404


def test_csv_export_neutralizes_formula_injection(client, auth_headers):
    template = next(
        item for item in client.get("/templates").json() if item["slug"] == "sales-lead-qualification"
    )
    workflow_id = client.post(
        "/workflows",
        headers=auth_headers,
        json={"name": template["name"], "nodes": template["nodes"], "edges": template["edges"]},
    ).json()["id"]
    exec_id = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"lead": "Company: =HYPERLINK(\"http://evil\",\"click\")\nBudget: ₹5 lakh"}},
    ).json()["id"]
    response = client.get(f"/executions/{exec_id}/export.csv", headers=auth_headers)
    rows = list(csv.reader(io.StringIO(response.text)))
    company_idx = rows[0].index("Company Name")
    assert rows[1][company_idx].startswith("'=HYPERLINK")


def test_csv_export_rejects_non_lead_execution(client, auth_headers):
    workflow_id = client.post(
        "/workflows",
        headers=auth_headers,
        json={
            "name": "Simple summarize",
            "nodes": [
                {"id": "input", "type": "customInput", "data": {"inputName": "input"}},
                {"id": "ai", "type": "llm", "data": {"task": "summarize", "prompt": "{{input}}"}},
                {"id": "output", "type": "customOutput", "data": {"outputName": "result"}},
            ],
            "edges": [
                {"id": "e1", "source": "input", "target": "ai", "sourceHandle": "input-value", "targetHandle": "ai-prompt"},
                {"id": "e2", "source": "ai", "target": "output", "sourceHandle": "ai-response", "targetHandle": "output-value"},
            ],
        },
    ).json()["id"]
    exec_id = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"input": "Hello world"}},
    ).json()["id"]
    response = client.get(f"/executions/{exec_id}/export.csv", headers=auth_headers)
    assert response.status_code == 400
