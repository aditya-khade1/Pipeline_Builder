import base64
import binascii
import csv
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy import select

from database import InvoiceRecord, SessionLocal


_MAX_PDF_BYTES = 10 * 1024 * 1024
_GSTIN_RE = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
_DATE_RE = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}|"
    r"\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\s+\d{4})\b",
    re.IGNORECASE,
)


def extract_pdf_text_pymupdf(pdf_bytes: bytes) -> str:
    """Extract text from a PDF strictly in memory using PyMuPDF and release immediately."""
    if not pdf_bytes:
        raise ValueError("Uploaded PDF file is empty.")
    if len(pdf_bytes) > _MAX_PDF_BYTES:
        raise ValueError("Invoice PDF files must be 10 MB or smaller.")

    doc = None
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        if doc.is_encrypted:
            raise ValueError("Encrypted PDF invoices are not supported.")
        pages = [page.get_text("text") or "" for page in doc]
        return "\n".join(pages).strip()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Could not read invoice PDF with PyMuPDF: {exc}") from exc
    finally:
        if doc is not None:
            doc.close()


def _decode_pdf_input(invoice_input: Any) -> tuple[bytes, str]:
    if isinstance(invoice_input, dict):
        filename = invoice_input.get("filename") or "invoice.pdf"
        encoded = invoice_input.get("content_base64")
        if not isinstance(encoded, str) or not encoded.strip():
            raise ValueError("Uploaded invoice PDF must include base64 content.")
        if len(encoded) > (_MAX_PDF_BYTES * 4 // 3) + 16:
            raise ValueError("Invoice PDF files must be 10 MB or smaller.")
        if not str(filename).lower().endswith(".pdf"):
            raise ValueError("Only PDF invoice files (.pdf) are supported.")
        try:
            content = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("Uploaded invoice contains invalid base64 data.") from exc
        return content, Path(str(filename)).name
    raise ValueError("Please upload a PDF invoice file.")


def _parse_money(raw: str | None) -> float | None:
    if not raw:
        return None
    cleaned = raw.replace(",", "").replace("₹", "").strip()
    match = re.search(r"-?\d+(?:\.\d{1,2})?", cleaned)
    if not match:
        return None
    try:
        return round(float(match.group(0)), 2)
    except ValueError:
        return None


def _normalize_key(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def parse_invoice_fields(text: str) -> dict[str, Any]:
    """Deterministically extract structured GST invoice fields from PDF text."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    # Invoice number
    invoice_number = None
    inv_patterns = (
        r"(?:tax\s+invoice|invoice|bill)\s*(?:no\.?|number|#)\s*[:\-]?\s*([A-Z0-9][A-Z0-9/\-_]{1,40})",
        r"\binv\s*(?:no\.?|#)\s*[:\-]?\s*([A-Z0-9][A-Z0-9/\-_]{1,40})",
    )
    for pat in inv_patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip(" .,:;")
            if any(ch.isdigit() for ch in candidate):
                invoice_number = candidate
                break

    # Vendor name
    vendor = None
    vendor_match = re.search(
        r"(?:vendor|supplier|billed\s+by|seller|from)\s*[:\-]\s*([^\n]{2,120})",
        text,
        re.IGNORECASE,
    )
    if vendor_match:
        vendor = vendor_match.group(1).strip(" .,:;")
    else:
        for line in lines[:5]:
            if re.search(r"^(?:tax\s+invoice|invoice|original|duplicate|page\s+\d+|date|gstin)\b", line, re.IGNORECASE):
                continue
            if len(line) >= 3 and not re.fullmatch(r"[\d\s\-/:.,]+", line):
                vendor = line
                break

    # Invoice date
    invoice_date = None
    date_label_match = re.search(
        r"(?:invoice\s+date|bill\s+date|date\s+of\s+issue|date)\s*[:\-]?\s*([^\n]{6,32})",
        text,
        re.IGNORECASE,
    )
    if date_label_match:
        dm = _DATE_RE.search(date_label_match.group(1))
        if dm:
            invoice_date = dm.group(1).strip()
    if not invoice_date:
        dm = _DATE_RE.search(text)
        if dm:
            invoice_date = dm.group(1).strip()

    # Indian GSTIN
    gstin_match = _GSTIN_RE.search(text.upper())
    gstin = gstin_match.group(1) if gstin_match else None

    # Currency detection
    currency = "INR"
    if re.search(r"(?:\$|USD)", text) and not re.search(r"(?:₹|Rs\.?|INR|GSTIN|CGST|SGST|IGST)", text, re.IGNORECASE):
        currency = "USD"
    elif re.search(r"(?:€|EUR)", text) and not re.search(r"(?:₹|Rs\.?|INR|GSTIN)", text, re.IGNORECASE):
        currency = "EUR"

    # Monetary amounts (subtotal, tax components, total)
    money_tok = r"(?:(?:₹|Rs\.?|INR|\$|USD|€|EUR)\s*)?(\d{1,3}(?:,\d{2})*(?:,\d{3})(?:\.\d{1,2})?|\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"

    subtotal = _extract_amount(text, (
        rf"(?:sub\s*[-\s]?total|taxable\s+(?:value|amount)|base\s+amount|net\s+amount)\s*[:\-]?\s*{money_tok}",
    ))

    # Tax: prefer explicit CGST + SGST sum if both appear
    cgst = _extract_amount(text, (rf"\bcgst(?:\s*\([^)]*\))?\s*(?:@\s*\d+(?:\.\d+)?%?)?\s*[:\-]?\s*{money_tok}",))
    sgst = _extract_amount(text, (rf"\bsgst(?:\s*\([^)]*\))?\s*(?:@\s*\d+(?:\.\d+)?%?)?\s*[:\-]?\s*{money_tok}",))
    igst = _extract_amount(text, (rf"\bigst(?:\s*\([^)]*\))?\s*(?:@\s*\d+(?:\.\d+)?%?)?\s*[:\-]?\s*{money_tok}",))
    total_tax_line = _extract_amount(text, (
        rf"(?:total\s+(?:gst|tax)|gst\s+amount|tax\s+amount|gst(?:\s*\([^)]*\))?(?:\s*@\s*\d+(?:\.\d+)?%)?|tax(?:\s*\([^)]*\))?(?:\s*@\s*\d+(?:\.\d+)?%)?)\s*[:\-]?\s*{money_tok}",
    ))

    tax_amount = None
    if cgst is not None and sgst is not None:
        tax_amount = round(cgst + sgst, 2)
    elif igst is not None:
        tax_amount = igst
    elif total_tax_line is not None:
        tax_amount = total_tax_line

    # Tax rate (%)
    tax_rate = None
    cgst_rate = re.search(r"cgst[^\n%]{0,20}?(\d+(?:\.\d+)?)\s*%", text, re.IGNORECASE)
    sgst_rate = re.search(r"sgst[^\n%]{0,20}?(\d+(?:\.\d+)?)\s*%", text, re.IGNORECASE)
    if cgst_rate and sgst_rate:
        tax_rate = round(float(cgst_rate.group(1)) + float(sgst_rate.group(1)), 2)
    else:
        rate_m = re.search(r"(?:igst|gst|tax)[^\n%]{0,20}?(\d+(?:\.\d+)?)\s*%", text, re.IGNORECASE)
        if rate_m:
            tax_rate = round(float(rate_m.group(1)), 2)

    total_amount = _extract_amount(text, (
        rf"(?:grand\s+total|total\s+payable|amount\s+due|invoice\s+total|total\s+amount|net\s+payable|total)\s*[:\-]?\s*{money_tok}",
    ))

    return {
        "invoice_number": invoice_number,
        "vendor": vendor,
        "invoice_date": invoice_date,
        "gstin": gstin,
        "currency": currency,
        "subtotal": subtotal,
        "tax_amount": tax_amount,
        "tax_rate": tax_rate,
        "total_amount": total_amount,
        "cgst": cgst,
        "sgst": sgst,
        "igst": igst,
    }


def _extract_amount(text: str, patterns: tuple[str, ...]) -> float | None:
    for pat in patterns:
        matches = list(re.finditer(pat, text, re.IGNORECASE))
        if matches:
            # Prefer last match for totals / first reliable match
            for m in reversed(matches):
                val = _parse_money(m.group(1))
                if val is not None:
                    return val
    return None


def validate_invoice_calculations(fields: dict[str, Any], tolerance: float = 1.0) -> tuple[bool, float | None, float | None, list[str]]:
    notes: list[str] = []
    subtotal = fields.get("subtotal")
    tax_amount = fields.get("tax_amount")
    total_amount = fields.get("total_amount")
    tax_rate = fields.get("tax_rate")

    if subtotal is None or total_amount is None:
        notes.append("Subtotal or total amount missing; calculation could not be verified.")
        return False, None, None, notes

    effective_tax = tax_amount if tax_amount is not None else 0.0
    calculated_total = round(subtotal + effective_tax, 2)
    difference = round(total_amount - calculated_total, 2)

    calc_ok = abs(difference) <= max(0.0, float(tolerance))
    if calc_ok:
        notes.append(
            f"Subtotal ({subtotal:,.2f}) + Tax ({effective_tax:,.2f}) = {calculated_total:,.2f} matches Total ({total_amount:,.2f})."
        )
    else:
        notes.append(
            f"Mismatch: Subtotal ({subtotal:,.2f}) + Tax ({effective_tax:,.2f}) = {calculated_total:,.2f}, "
            f"but stated Total is {total_amount:,.2f} (difference: {difference:+,.2f})."
        )

    if tax_rate is not None and tax_amount is not None:
        expected_tax = round(subtotal * (tax_rate / 100.0), 2)
        tax_diff = round(tax_amount - expected_tax, 2)
        if abs(tax_diff) <= max(1.0, float(tolerance)):
            notes.append(f"Tax ({tax_amount:,.2f}) matches {tax_rate:g}% of Subtotal ({expected_tax:,.2f}).")
        else:
            notes.append(
                f"Tax rate check warning: {tax_rate:g}% of {subtotal:,.2f} is {expected_tax:,.2f}, "
                f"but stated Tax is {tax_amount:,.2f} (difference: {tax_diff:+,.2f})."
            )

    if fields.get("gstin"):
        notes.append(f"Valid 15-character GSTIN format detected ({fields['gstin']}).")
    else:
        notes.append("No GSTIN found on invoice.")

    return calc_ok, calculated_total, difference, notes


def process_invoice_pdf(
    invoice_input: Any,
    *,
    owner_id: int | None = None,
    workflow_id: int | None = None,
    execution_id: int | None = None,
    tolerance: float = 1.0,
    check_duplicates: bool = True,
) -> dict[str, Any]:
    """Extract PDF invoice text with PyMuPDF, validate math, detect duplicates, and persist record."""
    pdf_bytes, filename = _decode_pdf_input(invoice_input)
    text = extract_pdf_text_pymupdf(pdf_bytes)
    if not text.strip():
        raise ValueError("No readable text found in the uploaded PDF invoice.")

    fields = parse_invoice_fields(text)
    calc_valid, calc_total, diff, notes = validate_invoice_calculations(fields, tolerance=tolerance)

    missing_fields = [
        label
        for key, label in (
            ("invoice_number", "Invoice number"),
            ("vendor", "Vendor"),
            ("invoice_date", "Invoice date"),
            ("gstin", "GSTIN"),
            ("subtotal", "Subtotal"),
            ("tax_amount", "Tax amount"),
            ("total_amount", "Total amount"),
        )
        if fields.get(key) is None
    ]

    vendor_norm = _normalize_key(fields.get("vendor"))
    inv_norm = _normalize_key(fields.get("invoice_number"))
    is_duplicate = False
    duplicate_of_id = None
    invoice_id = None

    text_preview = text[:2000]
    review_status = "pending_review"

    if owner_id is not None:
        with SessionLocal() as db:
            if check_duplicates and vendor_norm and inv_norm:
                existing = db.scalar(
                    select(InvoiceRecord).where(
                        InvoiceRecord.owner_id == owner_id,
                        InvoiceRecord.vendor_normalized == vendor_norm,
                        InvoiceRecord.invoice_number_normalized == inv_norm,
                    ).order_by(InvoiceRecord.created_at.asc())
                )
                if existing is not None:
                    is_duplicate = True
                    duplicate_of_id = existing.id
                    notes.append(
                        f"Duplicate detected: matches existing Invoice #{existing.id} "
                        f"({existing.vendor} / {existing.invoice_number})."
                    )

            record = InvoiceRecord(
                owner_id=owner_id,
                workflow_id=workflow_id,
                execution_id=execution_id,
                filename=filename,
                invoice_number=fields.get("invoice_number"),
                invoice_number_normalized=inv_norm,
                vendor=fields.get("vendor"),
                vendor_normalized=vendor_norm,
                invoice_date=fields.get("invoice_date"),
                gstin=fields.get("gstin"),
                currency=fields.get("currency", "INR"),
                subtotal=fields.get("subtotal"),
                tax_amount=fields.get("tax_amount"),
                tax_rate=fields.get("tax_rate"),
                total_amount=fields.get("total_amount"),
                calculated_total=calc_total,
                difference=diff,
                calculation_valid=calc_valid,
                validation_notes=json.dumps(notes),
                is_duplicate=is_duplicate,
                duplicate_of_id=duplicate_of_id,
                review_status=review_status,
                extracted_text_preview=text_preview,
                raw_fields_json=json.dumps(fields),
                created_at=datetime.now(timezone.utc),
            )
            db.add(record)
            db.commit()
            db.refresh(record)
            invoice_id = record.id

    return {
        "type": "invoice_processing",
        "method": "PyMuPDF (fitz) deterministic invoice extraction",
        "simulated": False,
        "invoice_id": invoice_id,
        "filename": filename,
        **fields,
        "calculated_total": calc_total,
        "difference": diff,
        "calculation_valid": calc_valid,
        "validation_notes": notes,
        "is_duplicate": is_duplicate,
        "duplicate_of_id": duplicate_of_id,
        "review_status": review_status,
        "missing_fields": missing_fields,
        "extracted_text_preview": text_preview,
    }


def serialize_invoice(row: InvoiceRecord) -> dict[str, Any]:
    try:
        notes = json.loads(row.validation_notes or "[]")
    except json.JSONDecodeError:
        notes = []
    return {
        "id": row.id,
        "workflow_id": row.workflow_id,
        "execution_id": row.execution_id,
        "filename": row.filename,
        "invoice_number": row.invoice_number,
        "vendor": row.vendor,
        "invoice_date": row.invoice_date,
        "gstin": row.gstin,
        "currency": row.currency,
        "subtotal": row.subtotal,
        "tax_amount": row.tax_amount,
        "tax_rate": row.tax_rate,
        "total_amount": row.total_amount,
        "calculated_total": row.calculated_total,
        "difference": row.difference,
        "calculation_valid": row.calculation_valid,
        "validation_notes": notes,
        "is_duplicate": row.is_duplicate,
        "duplicate_of_id": row.duplicate_of_id,
        "review_status": row.review_status,
        "review_notes": row.review_notes,
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "extracted_text_preview": row.extracted_text_preview,
        "created_at": row.created_at.isoformat(),
    }


_EXPORT_HEADERS = [
    "ID", "Filename", "Invoice Number", "Vendor", "Invoice Date", "GSTIN",
    "Currency", "Subtotal", "Tax Amount", "Tax Rate (%)", "Total Amount",
    "Calculated Total", "Difference", "Calculation Valid", "Duplicate",
    "Duplicate Of ID", "Review Status", "Review Notes", "Created At",
]


def _csv_safe(value: Any) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def _invoice_row_values(inv: dict[str, Any]) -> list[Any]:
    return [
        inv.get("id", ""),
        inv.get("filename", ""),
        inv.get("invoice_number") or "Not found",
        inv.get("vendor") or "Not found",
        inv.get("invoice_date") or "Not found",
        inv.get("gstin") or "Not found",
        inv.get("currency", "INR"),
        inv.get("subtotal"),
        inv.get("tax_amount"),
        inv.get("tax_rate"),
        inv.get("total_amount"),
        inv.get("calculated_total"),
        inv.get("difference"),
        "Valid" if inv.get("calculation_valid") else "Invalid",
        "Yes" if inv.get("is_duplicate") else "No",
        inv.get("duplicate_of_id") or "",
        inv.get("review_status", "pending_review"),
        inv.get("review_notes") or "",
        inv.get("created_at", ""),
    ]


def invoices_to_csv(invoices: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(_EXPORT_HEADERS)
    for inv in invoices:
        writer.writerow([_csv_safe(v) for v in _invoice_row_values(inv)])
    return buf.getvalue()


def invoices_to_xlsx(invoices: list[dict[str, Any]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Invoices"

    header_fill = PatternFill(start_color="5B4FD6", end_color="5B4FD6", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=10)
    ws.append(_EXPORT_HEADERS)
    for col_idx in range(1, len(_EXPORT_HEADERS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for inv in invoices:
        vals = _invoice_row_values(inv)
        safe_vals = [
            _csv_safe(v) if isinstance(v, str) else v
            for v in vals
        ]
        ws.append(safe_vals)

    for col_idx, header in enumerate(_EXPORT_HEADERS, start=1):
        max_len = len(header)
        for row_idx in range(2, ws.max_row + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                max_len = max(max_len, min(len(str(val)), 40))
        ws.column_dimensions[get_column_letter(col_idx)].width = max_len + 3

    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    wb.close()
    return out.getvalue()


# ---------------------------------------------------------------------------
# Real ReportLab PDF sample invoices for testing (generated on demand)
# ---------------------------------------------------------------------------

SAMPLE_INVOICES: dict[str, dict[str, Any]] = {
    "valid-gst": {
        "id": "valid-gst",
        "filename": "sample-valid-gst-invoice.pdf",
        "title": "Sample 1: Valid GST Invoice",
        "description": "Balanced Indian GST invoice (CGST 9% + SGST 9% = 18%) with valid GSTIN format.",
        "vendor": "Zenith Cloud Services Pvt. Ltd.",
        "gstin": "29AABCU9603R1ZM",
        "invoice_number": "ZCS-2026-1042",
        "invoice_date": "2026-12-15",
        "items": [
            ("Annual Cloud Hosting & Compute", 40000.00),
            ("Automated Backup & Monitoring Add-on", 10000.00),
        ],
        "subtotal": 50000.00,
        "cgst": 4500.00,
        "sgst": 4500.00,
        "total": 59000.00,
    },
    "math-mismatch": {
        "id": "math-mismatch",
        "filename": "sample-mismatch-invoice.pdf",
        "title": "Sample 2: Calculation Mismatch Invoice",
        "description": "Intentional total mismatch so validation flags the arithmetic error.",
        "vendor": "Apex Office Supplies LLP",
        "gstin": "27AADFA1234B1Z5",
        "invoice_number": "AOS-2026-2088",
        "invoice_date": "2026-12-18",
        "items": [
            ("Ergonomic Office Chairs (x4)", 24000.00),
            ("Standing Desk Converters (x2)", 6000.00),
        ],
        "subtotal": 30000.00,
        "cgst": 2700.00,
        "sgst": 2700.00,
        "total": 36900.00,  # Intentional ₹1,500 overcharge (correct is 35,400.00)
    },
    "duplicate-check": {
        "id": "duplicate-check",
        "filename": "sample-duplicate-invoice.pdf",
        "title": "Sample 3: Duplicate Detection Test",
        "description": "Same vendor and invoice number as Sample 1 to test duplicate detection.",
        "vendor": "Zenith Cloud Services Pvt. Ltd.",
        "gstin": "29AABCU9603R1ZM",
        "invoice_number": "ZCS-2026-1042",
        "invoice_date": "2026-12-15",
        "items": [
            ("Annual Cloud Hosting & Compute", 40000.00),
            ("Automated Backup & Monitoring Add-on", 10000.00),
        ],
        "subtotal": 50000.00,
        "cgst": 4500.00,
        "sgst": 4500.00,
        "total": 59000.00,
    },
}


def list_sample_invoices() -> list[dict[str, str]]:
    return [
        {
            "id": item["id"],
            "filename": item["filename"],
            "title": item["title"],
            "description": item["description"],
        }
        for item in SAMPLE_INVOICES.values()
    ]


def generate_sample_invoice_pdf(sample_id: str) -> tuple[bytes, str]:
    spec = SAMPLE_INVOICES.get(sample_id)
    if not spec:
        raise ValueError(f"Unknown sample invoice '{sample_id}'.")

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    y = height - 60

    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, y, "TAX INVOICE")
    y -= 28

    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, y, f"Vendor: {spec['vendor']}")
    y -= 18
    c.setFont("Helvetica", 10)
    c.drawString(50, y, f"GSTIN: {spec['gstin']}")
    y -= 16
    c.drawString(50, y, f"Invoice Number: {spec['invoice_number']}")
    y -= 16
    c.drawString(50, y, f"Invoice Date: {spec['invoice_date']}")
    y -= 28

    c.line(50, y, width - 50, y)
    y -= 20
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y, "Description")
    c.drawRightString(width - 50, y, "Amount (INR)")
    y -= 12
    c.line(50, y, width - 50, y)
    y -= 20

    c.setFont("Helvetica", 10)
    for desc, amount in spec["items"]:
        c.drawString(50, y, desc)
        c.drawRightString(width - 50, y, f"INR {amount:,.2f}")
        y -= 18

    y -= 10
    c.line(50, y, width - 50, y)
    y -= 22

    c.drawString(300, y, "Subtotal:")
    c.drawRightString(width - 50, y, f"INR {spec['subtotal']:,.2f}")
    y -= 18
    c.drawString(300, y, "CGST (9%):")
    c.drawRightString(width - 50, y, f"INR {spec['cgst']:,.2f}")
    y -= 18
    c.drawString(300, y, "SGST (9%):")
    c.drawRightString(width - 50, y, f"INR {spec['sgst']:,.2f}")
    y -= 22

    c.setFont("Helvetica-Bold", 11)
    c.drawString(300, y, "Grand Total:")
    c.drawRightString(width - 50, y, f"INR {spec['total']:,.2f}")

    y -= 45
    c.setFont("Helvetica-Oblique", 9)
    c.drawString(50, y, "Note: Generated sample PDF for testing FlowPilot's PyMuPDF invoice processing workflow.")

    c.showPage()
    c.save()
    return buf.getvalue(), spec["filename"]
