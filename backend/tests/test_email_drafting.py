from urllib.parse import parse_qs, urlsplit

import pytest

import engine
from email_drafting import EMAIL_CATEGORIES, EMAIL_TONES, draft_email, list_email_templates


CATEGORY_CASES = [
    (
        "job_application",
        "Applying for Backend Engineer role at Northstar Cloud. Name: Maya Kapoor. "
        "I have 4 years of experience in Python and FastAPI. "
        "Skills: Python, FastAPI, PostgreSQL, Docker. "
        "Portfolio: https://github.com/example-maya",
        ("Backend Engineer", "Northstar Cloud", "Maya Kapoor", "Python"),
    ),
    (
        "follow_up",
        "Follow up with Rohan Verma at Meridian Labs regarding the API integration rollout. "
        "Recipient email: rohan@meridian.test. Sender: Dev Sharma. "
        "Key points: share timeline estimate; confirm staging access.",
        ("Rohan", "API integration rollout", "Dev Sharma"),
    ),
    (
        "sales_outreach",
        "Sales outreach to Cedar Retail about automating order tracking workflows. "
        "Sender: Kavya Iyer. My company: StreamOps. "
        "Key points: cut manual dispatch checks; real-time alerts.",
        ("Cedar Retail", "StreamOps", "Kavya Iyer"),
    ),
    (
        "customer_support",
        "Customer support reply to Daniel Park. Issue: unable to download monthly GST invoice from billing portal. "
        "Timeline: within 24 hours. Sender: Support Lead.",
        ("Daniel", "GST invoice", "24 hours"),
    ),
    (
        "meeting_request",
        "Meeting request to Neha Joshi about Q2 product roadmap review. "
        "Date: Tuesday at 3:00 PM IST. Duration: 30 minutes. "
        "Agenda: finalize priorities; assign owners. Sender: Amit Rao.",
        ("Neha", "Q2 product roadmap", "Tuesday at 3:00 PM IST", "Amit Rao"),
    ),
    (
        "business_proposal",
        "Business proposal for Verve Logistics regarding warehouse workflow automation. "
        "Budget: ₹18 lakh. Timeline: 8 weeks. "
        "Deliverables: intake automation; ERP sync; ops dashboard. Sender: Kiran Patel.",
        ("Verve Logistics", "₹18 lakh", "8 weeks", "Kiran Patel"),
    ),
    (
        "internship_application",
        "Internship application for Data Science Intern role at Helios Analytics. "
        "Name: Riya Sen. Education: final-year B.Tech in Computer Science. "
        "Skills: Python, SQL, Machine Learning. "
        "Project: customer churn analysis dashboard. "
        "Portfolio: https://github.com/example-riya",
        ("Data Science", "Helios Analytics", "Riya Sen", "B.Tech"),
    ),
    (
        "thank_you",
        "Thank you email to Siddharth Nair at Oakridge Tech after the Product Analyst interview. "
        "Key points: loved discussing experimentation; excited about the team culture. "
        "Sender: Tanvi Desai.",
        ("Siddharth", "Product Analyst", "Tanvi Desai"),
    ),
]


@pytest.mark.parametrize(("expected_category", "prompt", "expected_snippets"), CATEGORY_CASES)
def test_all_eight_email_categories_auto_detect_and_personalize(
    expected_category, prompt, expected_snippets
):
    result = draft_email(prompt)

    assert result["type"] == "email_draft"
    assert result["engine"] == "jinja2_template"
    assert result["ai_generated"] is False
    assert result["template_generated"] is True
    assert result["sent"] is False
    assert result["auto_sent"] is False
    assert result["category"] == expected_category
    assert result["category_label"] == EMAIL_CATEGORIES[expected_category]

    subject = result["email"]["subject"]
    body = result["email"]["body"]
    assert subject.strip()
    assert body.strip()
    assert "Simulated AI response" not in subject
    assert "Simulated AI response" not in body
    assert "{{" not in body and "}}" not in body
    assert "None" not in body

    combined = f"{subject}\n{body}"
    for snippet in expected_snippets:
        assert snippet in combined, f"Expected '{snippet}' in generated {expected_category} email"

    # Gmail compose link contains properly encoded parameters
    parsed = urlsplit(result["gmail_compose_url"])
    assert parsed.scheme == "https"
    assert parsed.netloc == "mail.google.com"
    query = parse_qs(parsed.query)
    assert query["view"] == ["cm"]
    assert query["su"] == [subject]
    assert query["body"][0].startswith(body[:100])


def test_all_four_tones_produce_distinct_styles():
    prompt = (
        "Meeting request to Meera Rao about quarterly review. "
        "Date: Thursday at 11:00 AM. Sender: Sanjay Menon."
    )
    bodies = {}
    for tone in EMAIL_TONES:
        result = draft_email(prompt, category="meeting_request", tone=tone)
        assert result["tone"] == tone
        bodies[tone] = result["email"]["body"]

    assert len(set(bodies.values())) == 4
    assert "Dear Meera Rao," in bodies["formal"]
    assert "Sincerely," in bodies["formal"]
    assert "Hi Meera," in bodies["friendly"]
    assert "Warm regards," in bodies["friendly"]
    assert "Best," in bodies["concise"]
    assert len(bodies["concise"]) < len(bodies["professional"])


def test_multiple_templates_exist_and_rotate_per_category():
    catalog = list_email_templates()
    assert len(catalog["categories"]) == 8
    assert set(catalog["tones"]) == set(EMAIL_TONES)

    for cat_id in EMAIL_CATEGORIES:
        first = draft_email(f"Topic: project launch update. Sender: Alex.", category=cat_id, template_index=0)
        second = draft_email(f"Topic: project launch update. Sender: Alex.", category=cat_id, template_index=1)
        assert len(first["available_templates"]) >= 2
        assert first["template_id"] != second["template_id"]
        assert first["email"]["body"] != second["email"]["body"]
        # Wrapping works cleanly
        wrapped = draft_email(f"Topic: project launch update. Sender: Alex.", category=cat_id, template_index=2)
        assert wrapped["template_id"] == first["template_id"]


def test_handles_missing_information_gracefully_without_fake_data():
    empty = draft_email("", category="job_application")
    assert empty["email"]["subject"]
    assert empty["email"]["body"]
    assert "Dear Hiring Team," in empty["email"]["body"]
    assert "Simulated" not in empty["email"]["body"]
    assert "[Name]" not in empty["email"]["body"]
    assert "None" not in empty["email"]["body"]
    missing_keys = {item["field"] for item in empty["missing_fields"]}
    assert {"role_title", "recipient_company", "sender_name"}.issubset(missing_keys)


def test_user_input_jinja_expressions_are_not_executed():
    result = draft_email("Topic: {{ 7 * 7 }}\nSender: Test User", category="follow_up")
    assert "{{ 7 * 7 }}" in result["email"]["subject"]
    assert "49" not in result["email"]["subject"]


def test_end_to_end_email_draft_workflow_no_gemini_and_saved_in_history(
    client, auth_headers, monkeypatch
):
    monkeypatch.setenv("FLOWPILOT_AI_PROVIDER", "gemini")

    def fail_if_gemini_called(*_args, **_kwargs):
        raise AssertionError("Gemini must not be called for template-based email drafting.")

    monkeypatch.setattr(engine, "_gemini_ai", fail_if_gemini_called)

    # Catalog endpoint works
    meta = client.get("/email-templates").json()
    assert len(meta["categories"]) == 8

    # Template uses email_draft without hardcoded sample customer/candidate info
    template = next(
        item for item in client.get("/templates").json() if item["slug"] == "automated-email-drafting"
    )
    llm_node = next(node for node in template["nodes"] if node["type"] == "llm")
    input_node = next(node for node in template["nodes"] if node["type"] == "customInput")
    assert llm_node["data"]["task"] == "email_draft"
    assert input_node["data"]["sampleValue"] == ""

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

    prompt_text = (
        "To: hiring@example-corp.test\n"
        "Recipient: Aditi Shah\n"
        "Company: Example Corp\n"
        "Role: Software Engineer\n"
        "Skills: React, Python, SQL\n"
        "Sender: Arjun Verma"
    )

    first_id = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"input": prompt_text, "category": "job_application", "tone": "friendly", "template_index": 0}},
    ).json()["id"]
    first_exec = client.get(f"/executions/{first_id}", headers=auth_headers).json()

    assert first_exec["status"] == "succeeded"
    draft = first_exec["output"]["draft"]
    assert isinstance(draft, dict)  # NOT double-encoded JSON
    assert draft["type"] == "email_draft"
    assert draft["template_generated"] is True
    assert draft["ai_generated"] is False
    assert draft["sent"] is False
    assert draft["email"]["to"] == "hiring@example-corp.test"
    assert "Hi Aditi," in draft["email"]["body"]
    assert "Simulated AI response" not in draft["email"]["body"]

    ai_node = next(node for node in first_exec["nodes"] if node["node_id"] == "ai-1")
    assert ai_node["output"]["provider"] == "template_engine"
    assert ai_node["output"]["simulated"] is False

    # Regenerate with second template
    second_id = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={"input": {"input": prompt_text, "category": "job_application", "tone": "friendly", "template_index": 1}},
    ).json()["id"]
    second_exec = client.get(f"/executions/{second_id}", headers=auth_headers).json()
    assert second_exec["output"]["draft"]["template_id"] != draft["template_id"]

    # Both saved in execution history
    history_ids = {item["id"] for item in client.get("/executions?limit=20", headers=auth_headers).json()}
    assert {first_id, second_id}.issubset(history_ids)
