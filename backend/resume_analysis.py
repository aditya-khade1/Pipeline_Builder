import base64
import binascii
import re
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, PdfReadError, PdfStreamError


_MAX_FILE_BYTES = 10 * 1024 * 1024
_SKILLS = (
    ("Python", ("Python",)),
    ("Java", ("Java",)),
    ("C#", ("C#", "C Sharp")),
    ("C++", ("C++",)),
    ("JavaScript", ("JavaScript", "JS")),
    ("TypeScript", ("TypeScript", "TS")),
    ("React", ("React.js", "ReactJS", "React")),
    ("Node.js", ("Node.js", "NodeJS")),
    ("Angular", ("Angular",)),
    ("Vue.js", ("Vue.js", "Vue")),
    ("Next.js", ("Next.js", "NextJS")),
    ("HTML", ("HTML",)),
    ("CSS", ("CSS",)),
    ("SQL", ("SQL",)),
    ("PostgreSQL", ("PostgreSQL", "Postgres")),
    ("MySQL", ("MySQL",)),
    ("MongoDB", ("MongoDB",)),
    ("Redis", ("Redis",)),
    ("Django", ("Django",)),
    ("Flask", ("Flask",)),
    ("FastAPI", ("FastAPI",)),
    ("Spring Boot", ("Spring Boot",)),
    (".NET", (".NET", "ASP.NET")),
    ("Docker", ("Docker",)),
    ("Kubernetes", ("Kubernetes", "K8s")),
    ("AWS", ("AWS", "Amazon Web Services")),
    ("Azure", ("Azure",)),
    ("Google Cloud", ("Google Cloud Platform", "Google Cloud", "GCP")),
    ("Git", ("Git",)),
    ("Linux", ("Linux",)),
    ("REST API", ("REST APIs", "REST API")),
    ("GraphQL", ("GraphQL",)),
    ("Kafka", ("Kafka",)),
    ("Terraform", ("Terraform",)),
    ("Jenkins", ("Jenkins",)),
    ("Pytest", ("Pytest",)),
    ("Playwright", ("Playwright",)),
    ("Selenium", ("Selenium",)),
    ("Machine Learning", ("Machine Learning",)),
    ("Data Analysis", ("Data Analysis",)),
    ("Power BI", ("Power BI",)),
    ("Tableau", ("Tableau",)),
    ("Excel", ("Excel",)),
)

_SECTIONS = {
    "summary": {"summary", "professional summary", "profile", "objective"},
    "skills": {"skills", "technical skills", "core competencies", "technologies"},
    "education": {"education", "academic background"},
    "experience": {"experience", "work experience", "professional experience", "employment history", "work history"},
    "projects": {"projects", "project experience", "selected projects"},
    "certifications": {"certifications", "certificates"},
    "awards": {"awards", "honors"},
    "publications": {"publications"},
    "references": {"references"},
}

_DEGREE_PATTERN = re.compile(
    r"\b(?:B\.?\s?(?:A|S|E|Tech)|M\.?\s?(?:A|S|E|Tech)|Ph\.?\s?D|Bachelor|Master|Doctorate|Associate)\b",
    re.IGNORECASE,
)
_DATE_OR_DURATION_PATTERN = re.compile(
    r"\b(?:19|20)\d{2}\b|\b\d+\+?\s+years?\b", re.IGNORECASE
)


def analyze_resume(resume: Any, job_description: Any) -> dict[str, Any]:
    """Extract explicit resume evidence and compare it with stated job skills."""
    if not isinstance(job_description, str) or not job_description.strip():
        raise ValueError("A job description is required for resume analysis.")

    resume_text, filename = _extract_resume_text(resume)
    if not resume_text.strip():
        raise ValueError("No readable text was found in the resume.")

    resume_matches = _find_skills(resume_text)
    required_matches = _find_skills(job_description)
    resume_evidence = {
        match["skill"]: match["evidence"] for match in resume_matches
    }
    resume_skills = set(resume_evidence)
    required_skills = [match["skill"] for match in required_matches]
    matched_skills = [
        {"skill": match["skill"], "evidence": resume_evidence[match["skill"]]}
        for match in required_matches
        if match["skill"] in resume_skills
    ]
    missing_skills = [
        skill for skill in required_skills if skill not in resume_skills
    ]

    return {
        "type": "resume_analysis",
        "method": "Rule-based extraction and explicit skill matching",
        "resume_filename": filename,
        "resume_skills": [match["skill"] for match in resume_matches],
        "required_skills": required_skills,
        "matched_skills": matched_skills,
        "requirements_without_evidence": missing_skills,
        "education": _extract_section(resume_text, "education", _DEGREE_PATTERN),
        "experience": _extract_section(
            resume_text, "experience", _DATE_OR_DURATION_PATTERN
        ),
        "projects": _extract_section(
            resume_text, "projects", re.compile(r"\bproject\b", re.IGNORECASE)
        ),
        "interview_questions": [
            {
                "skill": skill,
                "question": (
                    f"Can you describe how you would apply {skill} to a project "
                    "relevant to this role?"
                ),
            }
            for skill in missing_skills
        ],
        "notice": (
            "This analysis checks skills in its local catalogue and reports text "
            "evidence only. Missing evidence does not "
            "establish that a candidate lacks a skill. No score, ranking, or "
            "recommendation is generated."
        ),
    }


def _extract_resume_text(resume: Any) -> tuple[str, str | None]:
    if isinstance(resume, str):
        return resume, None
    if not isinstance(resume, dict):
        raise ValueError("Resume must be text or an uploaded file object.")

    filename = resume.get("filename")
    encoded = resume.get("content_base64")
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError("Uploaded resume must include a filename.")
    if not isinstance(encoded, str) or not encoded:
        raise ValueError("Uploaded resume must include base64 file content.")
    if len(encoded) > (_MAX_FILE_BYTES * 4 // 3) + 8:
        raise ValueError("Resume files must be 10 MB or smaller.")

    try:
        content = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError("Uploaded resume contains invalid base64 data.") from error
    if len(content) > _MAX_FILE_BYTES:
        raise ValueError("Resume files must be 10 MB or smaller.")

    extension = Path(filename).suffix.lower()
    if extension == ".pdf":
        text = _extract_pdf_text(content)
    elif extension == ".docx":
        text = _extract_docx_text(content)
    elif extension == ".txt":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValueError("The uploaded TXT resume must use UTF-8 encoding.") from error
    else:
        raise ValueError("Resume files must be PDF, DOCX, or TXT.")
    return text, Path(filename).name


def _extract_pdf_text(content: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(content), strict=False)
        if reader.is_encrypted:
            raise ValueError("Encrypted PDF resumes are not supported.")
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except (PdfReadError, PdfStreamError, FileNotDecryptedError, OSError) as error:
        raise ValueError("The uploaded PDF resume is invalid or unreadable.") from error


def _extract_docx_text(content: bytes) -> str:
    try:
        document = Document(BytesIO(content))
    except (BadZipFile, PackageNotFoundError, ValueError) as error:
        raise ValueError("The uploaded DOCX resume is invalid or unreadable.") from error

    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def _find_skills(text: str) -> list[dict[str, str]]:
    matches: list[tuple[int, dict[str, str]]] = []
    for canonical, aliases in _SKILLS:
        skill_match: tuple[int, re.Match[str]] | None = None
        for alias in aliases:
            pattern = re.compile(
                rf"(?<![A-Za-z0-9+#]){re.escape(alias)}(?![A-Za-z0-9+#])",
                re.IGNORECASE,
            )
            found = pattern.search(text)
            if found and (skill_match is None or found.start() < skill_match[0]):
                skill_match = (found.start(), found)
        if skill_match:
            start, found = skill_match
            matches.append(
                (
                    start,
                    {
                        "skill": canonical,
                        "evidence": _evidence(text, found.start(), found.end()),
                    },
                )
            )
    return [match for _, match in sorted(matches, key=lambda item: item[0])]


def _evidence(text: str, start: int, end: int) -> str:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end == -1:
        line_end = len(text)
    line = text[line_start:line_end].strip()
    if len(line) <= 300:
        return line

    match_start = start - line_start
    match_end = end - line_start
    snippet_start = max(0, match_start - 120)
    snippet_end = min(len(line), match_end + 120)
    prefix = "…" if snippet_start else ""
    suffix = "…" if snippet_end < len(line) else ""
    return f"{prefix}{line[snippet_start:snippet_end]}{suffix}"


def _extract_section(
    text: str, section: str, fallback_pattern: re.Pattern[str]
) -> list[str]:
    lines: list[str] = []
    active = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        heading = _section_heading(line)
        if heading:
            active = heading == section
            continue
        if active:
            lines.append(line)

    if not lines:
        lines = [
            line.strip()
            for line in text.splitlines()
            if fallback_pattern.search(line)
        ]
    return _unique(lines)[:12]


def _section_heading(line: str) -> str | None:
    cleaned = re.sub(r"^[#\-\s•]+|[:\s]+$", "", line).lower()
    cleaned = re.sub(r"\s+", " ", cleaned)
    for section, names in _SECTIONS.items():
        if cleaned in names:
            return section
    return None


def _unique(lines: list[str]) -> list[str]:
    seen: set[str] = set()
    unique_lines = []
    for line in lines:
        if line not in seen:
            seen.add(line)
            unique_lines.append(line)
    return unique_lines
