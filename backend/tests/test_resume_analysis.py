import base64
from io import BytesIO

import pytest
from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

import engine
from resume_analysis import analyze_resume


def _pdf_with_text(text):
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {NameObject("/F1"): writer._add_object(font)}
            )
        }
    )
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 72 250 Td ({text}) Tj ET".encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    result = BytesIO()
    writer.write(result)
    return result.getvalue()


def _docx_with_text():
    document = Document()
    document.add_heading("Skills", level=1)
    document.add_paragraph("React.js and Python")
    result = BytesIO()
    document.save(result)
    return result.getvalue()


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("resume.txt", b"Skills\nReact.js and Python"),
        ("resume.pdf", _pdf_with_text("React.js and Python")),
        ("resume.docx", _docx_with_text()),
    ],
    ids=["txt", "pdf", "docx"],
)
def test_extracts_supported_resume_formats(filename, content):
    result = analyze_resume(
        {
            "filename": filename,
            "content_base64": base64.b64encode(content).decode("ascii"),
        },
        "React and Python",
    )

    assert result["resume_filename"] == filename
    assert [match["skill"] for match in result["matched_skills"]] == ["React", "Python"]
    assert all(
        "React" in match["evidence"] or "Python" in match["evidence"]
        for match in result["matched_skills"]
    )


def test_compares_explicit_skills_and_extracts_evidence_and_sections():
    resume = """\
TECHNICAL SKILLS
React.js, Python, PostgreSQL
EDUCATION
B.S. Computer Science, Example University
EXPERIENCE
Software Engineer | 2021-2024
Built customer tools with React.js and Python.
PROJECTS
Inventory dashboard using React.js and PostgreSQL.
"""

    result = analyze_resume(
        resume,
        "Experience with React, Python, Docker, and PostgreSQL.",
    )

    assert result["required_skills"] == ["React", "Python", "Docker", "PostgreSQL"]
    assert [match["skill"] for match in result["matched_skills"]] == [
        "React",
        "Python",
        "PostgreSQL",
    ]
    assert all(match["evidence"] for match in result["matched_skills"])
    assert result["requirements_without_evidence"] == ["Docker"]
    assert result["education"] == ["B.S. Computer Science, Example University"]
    assert "Software Engineer | 2021-2024" in result["experience"]
    assert "Inventory dashboard using React.js and PostgreSQL." in result["projects"]
    assert result["interview_questions"][0]["skill"] == "Docker"
    assert "No score, ranking" in result["notice"]


def test_rejects_unsupported_or_malformed_resume_files():
    with pytest.raises(ValueError, match="PDF, DOCX, or TXT"):
        analyze_resume(
            {"filename": "resume.rtf", "content_base64": base64.b64encode(b"text").decode()},
            "Python",
        )
    with pytest.raises(ValueError, match="invalid base64"):
        analyze_resume({"filename": "resume.txt", "content_base64": "not base64!"}, "Python")


def test_resume_workflow_uses_local_analysis_with_separate_inputs(
    client, auth_headers, monkeypatch
):
    monkeypatch.setenv("FLOWPILOT_AI_PROVIDER", "gemini")

    def fail_if_gemini_is_called(*args, **kwargs):
        raise AssertionError(
            f"Unexpected Gemini call with {len(args)} positional and "
            f"{len(kwargs)} keyword arguments."
        )

    monkeypatch.setattr(engine, "_gemini_ai", fail_if_gemini_is_called)
    resume_text = "SKILLS\nReact.js\nEDUCATION\nB.S. Computer Science"
    template = next(
        item
        for item in client.get("/templates").json()
        if item["slug"] == "resume-screening"
    )
    workflow_id = client.post(
        "/workflows",
        headers=auth_headers,
        json={
            "name": template["name"],
            "nodes": template["nodes"],
            "edges": template["edges"],
        },
    ).json()["id"]
    response = client.post(
        f"/workflows/{workflow_id}/run",
        headers=auth_headers,
        json={
            "input": {
                "resume": {
                    "filename": "resume.txt",
                    "content_base64": base64.b64encode(resume_text.encode()).decode(),
                },
                "job_description": "React and Docker experience required.",
            }
        },
    )

    assert response.status_code == 202
    execution = client.get(
        f"/executions/{response.json()['id']}", headers=auth_headers
    ).json()

    assert execution["status"] == "succeeded"
    analysis = execution["output"]["analysis"]
    assert analysis["type"] == "resume_analysis"
    assert analysis["matched_skills"] == [{"skill": "React", "evidence": "React.js"}]
    assert analysis["requirements_without_evidence"] == ["Docker"]
    analysis_node = next(
        node for node in execution["nodes"] if node["node_id"] == "ai-1"
    )
    assert analysis_node["output"]["provider"] == "rule_based"
    assert analysis_node["output"]["simulated"] is False
    encoded_resume = execution["input"]["resume"]["content_base64"]
    assert all(encoded_resume not in str(node["input"]) for node in execution["nodes"])
