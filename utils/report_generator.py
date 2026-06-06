"""
utils/report_generator.py
Builds the final patient PDF report entirely in memory using ReportLab.
Returns a BytesIO stream ready to be sent via Flask's send_file().

Layout sections (in order):
  1. Institutional header banner
  2. Patient data card
  3. Abnormal results table
  4. Plain-English Breakdown
  5. Overall Urgency Level
  6. Consultation Recommendations
  7. Lifestyle & Diet Adjustments
  8. Doctor Follow-up Questions
  9. Legal Disclaimer footer
"""

import re
from io import BytesIO
from datetime import datetime

from reportlab.lib          import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles   import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units    import mm
from reportlab.platypus     import (
    BaseDocTemplate, Frame, PageTemplate,
    Paragraph, Spacer, Table, TableStyle, HRFlowable,
)
from reportlab.lib.enums    import TA_CENTER, TA_LEFT, TA_JUSTIFY


# ── Colour palette ────────────────────────────────────────────────────────────
_NAVY        = colors.HexColor("#0D1B3E")
_TEAL        = colors.HexColor("#0A7EA4")
_LIGHT_TEAL  = colors.HexColor("#E8F4F8")
_CRITICAL_BG = colors.HexColor("#FFF0F0")
_ABNORMAL_BG = colors.HexColor("#FFF8E8")
_CRITICAL_FG = colors.HexColor("#C0392B")
_ABNORMAL_FG = colors.HexColor("#E67E22")
_NORMAL_FG   = colors.HexColor("#27AE60")
_GREY_LIGHT  = colors.HexColor("#F4F6F8")
_GREY_MID    = colors.HexColor("#BDC3C7")
_TEXT_DARK   = colors.HexColor("#2C3E50")
_WHITE       = colors.white


# ── Style registry ────────────────────────────────────────────────────────────
def _build_styles() -> dict:
    base = getSampleStyleSheet()
    def S(name, **kw):
        return ParagraphStyle(name, **kw)

    return {
        "title": S(
            "imf_title",
            fontName="Helvetica-Bold", fontSize=22,
            textColor=_WHITE, alignment=TA_CENTER, spaceAfter=2,
        ),
        "subtitle": S(
            "imf_subtitle",
            fontName="Helvetica", fontSize=10,
            textColor=colors.HexColor("#B0C4D8"),
            alignment=TA_CENTER, spaceAfter=0,
        ),
        "section_header": S(
            "imf_section_header",
            fontName="Helvetica-Bold", fontSize=11,
            textColor=_NAVY, spaceBefore=8, spaceAfter=4,
        ),
        "body": S(
            "imf_body",
            fontName="Helvetica", fontSize=9,
            textColor=_TEXT_DARK, leading=14,
            alignment=TA_JUSTIFY, spaceAfter=4,
        ),
        "bullet": S(
            "imf_bullet",
            fontName="Helvetica", fontSize=9,
            textColor=_TEXT_DARK, leading=14,
            leftIndent=12, spaceAfter=3,
        ),
        "card_label": S(
            "imf_card_label",
            fontName="Helvetica-Bold", fontSize=8,
            textColor=_TEAL, spaceAfter=1,
        ),
        "card_value": S(
            "imf_card_value",
            fontName="Helvetica", fontSize=10,
            textColor=_NAVY, spaceAfter=0,
        ),
        "disclaimer": S(
            "imf_disclaimer",
            fontName="Helvetica-Oblique", fontSize=7.5,
            textColor=colors.HexColor("#7F8C8D"),
            alignment=TA_CENTER, leading=11,
        ),
        "urgency_high": S(
            "imf_urgency_high",
            fontName="Helvetica-Bold", fontSize=11,
            textColor=_CRITICAL_FG,
        ),
        "urgency_moderate": S(
            "imf_urgency_moderate",
            fontName="Helvetica-Bold", fontSize=11,
            textColor=_ABNORMAL_FG,
        ),
        "urgency_low": S(
            "imf_urgency_low",
            fontName="Helvetica-Bold", fontSize=11,
            textColor=_NORMAL_FG,
        ),
        "table_header": S(
            "imf_table_header",
            fontName="Helvetica-Bold", fontSize=8,
            textColor=_WHITE, alignment=TA_CENTER,
        ),
        "table_cell": S(
            "imf_table_cell",
            fontName="Helvetica", fontSize=8,
            textColor=_TEXT_DARK, alignment=TA_CENTER,
        ),
        "table_cell_left": S(
            "imf_table_cell_left",
            fontName="Helvetica", fontSize=8,
            textColor=_TEXT_DARK, alignment=TA_LEFT,
        ),
    }


# ── Header / Footer drawn on every page ──────────────────────────────────────
def _make_page_decorator(doc_ref: list):
    """
    Returns an onPage callback that draws the top banner and page footer.
    doc_ref[0] holds the BaseDocTemplate so we can access page count.
    """
    def _decorate(canvas, doc):
        W, H = A4
        canvas.saveState()

        # ── Top banner ────────────────────────────────────────────────
        canvas.setFillColor(_NAVY)
        canvas.rect(0, H - 38*mm, W, 38*mm, fill=1, stroke=0)

        # Logo placeholder circle
        canvas.setFillColor(_TEAL)
        canvas.circle(22*mm, H - 19*mm, 10*mm, fill=1, stroke=0)
        canvas.setFillColor(_WHITE)
        canvas.setFont("Helvetica-Bold", 11)
        canvas.drawCentredString(22*mm, H - 22*mm, "IMF")

        # Title
        canvas.setFillColor(_WHITE)
        canvas.setFont("Helvetica-Bold", 18)
        canvas.drawString(38*mm, H - 17*mm, "Intelligent Medical Facilitator")
        canvas.setFont("Helvetica", 9)
        canvas.setFillColor(colors.HexColor("#B0C4D8"))
        canvas.drawString(38*mm, H - 25*mm, "AI-Assisted Lab Report Interpretation System")

        # Report date (top-right)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#B0C4D8"))
        date_str = datetime.now().strftime("%d %B %Y  %H:%M")
        canvas.drawRightString(W - 12*mm, H - 17*mm, date_str)
        canvas.drawRightString(W - 12*mm, H - 25*mm, "CONFIDENTIAL — FOR PATIENT USE ONLY")

        # ── Footer ────────────────────────────────────────────────────
        canvas.setFillColor(_GREY_LIGHT)
        canvas.rect(0, 0, W, 12*mm, fill=1, stroke=0)
        canvas.setFillColor(_GREY_MID)
        canvas.rect(0, 12*mm, W, 0.3*mm, fill=1, stroke=0)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#7F8C8D"))
        canvas.drawCentredString(
            W / 2, 4.5*mm,
            "Intelligent Medical Facilitator  |  Educational AI Tool  |  "
            "Not a substitute for professional medical diagnosis"
        )
        canvas.drawRightString(W - 12*mm, 4.5*mm, f"Page {doc.page}")

        canvas.restoreState()

    return _decorate


# ── Section divider helper ────────────────────────────────────────────────────
def _section(title: str, styles: dict) -> list:
    return [
        Spacer(1, 4*mm),
        HRFlowable(width="100%", thickness=0.5, color=_TEAL, spaceAfter=2),
        Paragraph(title.upper(), styles["section_header"]),
    ]


# ── Synthesis text parser ─────────────────────────────────────────────────────
def _parse_synthesis(synthesis: str) -> dict:
    """
    Split the synthesizer output into its labelled sections.
    Returns a dict keyed by normalised section title.
    """
    sections = {}
    current_key = None
    current_lines = []

    for line in synthesis.splitlines():
        stripped = line.strip()
        if stripped.startswith("##"):
            if current_key is not None:
                sections[current_key] = "\n".join(current_lines).strip()
            current_key   = stripped.lstrip("#").strip().lower()
            current_lines = []
        elif current_key is not None:
            current_lines.append(line)

    if current_key is not None:
        sections[current_key] = "\n".join(current_lines).strip()

    return sections


def _urgency_style(text: str, styles: dict) -> ParagraphStyle:
    t = text.strip().lower()
    if "high" in t:
        return styles["urgency_high"]
    if "moderate" in t:
        return styles["urgency_moderate"]
    return styles["urgency_low"]


def _render_section_text(raw: str, styles: dict) -> list:
    """
    Convert a section's raw text into Paragraph flowables.
    Lines starting with '•' become bullet paragraphs; everything else is body.
    """
    flowables = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            flowables.append(Spacer(1, 2*mm))
            continue
        if stripped.startswith("•"):
            flowables.append(Paragraph(stripped, styles["bullet"]))
        else:
            flowables.append(Paragraph(stripped, styles["body"]))
    return flowables


# ── Main public function ──────────────────────────────────────────────────────
def build(result: dict) -> BytesIO:
    """
    Build the complete PDF report in memory.

    Args:
        result: the unified dict returned by pipeline.run_manual or pipeline.run_pdf.
                Keys: patient, findings, synthesis, all_normal.

    Returns:
        BytesIO stream containing the complete PDF bytes, seeked to position 0.
    """
    patient   = result["patient"]
    findings  = result["findings"]
    synthesis = result.get("synthesis", "")
    all_normal = result.get("all_normal", False)

    styles   = _build_styles()
    buffer   = BytesIO()
    doc_ref  = [None]   # mutable container so the callback can reference doc

    # ── Document setup ────────────────────────────────────────────────────────
    doc = BaseDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=15*mm,  rightMargin=15*mm,
        topMargin=45*mm,   bottomMargin=18*mm,
        title="IMF Lab Report",
        author="Intelligent Medical Facilitator",
    )
    doc_ref[0] = doc

    frame = Frame(
        doc.leftMargin, doc.bottomMargin,
        doc.width, doc.height,
        id="main",
    )
    template = PageTemplate(
        id="main_template",
        frames=[frame],
        onPage=_make_page_decorator(doc_ref),
    )
    doc.addPageTemplates([template])

    story = []

    # ── Patient data card ─────────────────────────────────────────────────────
    story += _section("Patient Information", styles)

    card_data = [
        [
            Paragraph("FIRST NAME",    styles["card_label"]),
            Paragraph("LAST NAME",     styles["card_label"]),
            Paragraph("AGE",           styles["card_label"]),
            Paragraph("SEX CATEGORY",  styles["card_label"]),
        ],
        [
            Paragraph(patient["first_name"],   styles["card_value"]),
            Paragraph(patient["last_name"],    styles["card_value"]),
            Paragraph(str(patient["age"]),     styles["card_value"]),
            Paragraph(patient["sex_category"], styles["card_value"]),
        ],
    ]
    card_table = Table(card_data, colWidths=[45*mm, 45*mm, 30*mm, 55*mm])
    card_table.setStyle(TableStyle([
        ("BACKGROUND",  (0, 0), (-1, 0), _LIGHT_TEAL),
        ("BACKGROUND",  (0, 1), (-1, 1), _WHITE),
        ("BOX",         (0, 0), (-1, -1), 0.5, _GREY_MID),
        ("INNERGRID",   (0, 0), (-1, -1), 0.3, _GREY_MID),
        ("TOPPADDING",  (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING",(0, 0), (-1, -1), 6),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [_WHITE]),
    ]))
    story.append(card_table)

    # ── All-normal early exit ─────────────────────────────────────────────────
    if all_normal:
        story += _section("Analysis Result", styles)
        story.append(Spacer(1, 4*mm))
        story.append(Paragraph(
            "✓  All submitted parameters are within normal reference ranges "
            "for your demographic. No abnormalities detected.",
            ParagraphStyle(
                "all_normal", fontName="Helvetica-Bold", fontSize=11,
                textColor=_NORMAL_FG, alignment=TA_CENTER,
            ),
        ))
        story += _disclaimer_block(styles)
        doc.build(story)
        buffer.seek(0)
        return buffer

    # ── Abnormal results table ────────────────────────────────────────────────
    story += _section("Detected Abnormalities", styles)

    col_headers = ["Parameter", "Panel", "Value", "Unit", "Reference Range", "Flag", "Direction"]
    col_widths  = [38*mm, 32*mm, 16*mm, 16*mm, 34*mm, 22*mm, 18*mm]

    table_rows = [[
        Paragraph(h, styles["table_header"]) for h in col_headers
    ]]

    for f in findings:
        ref_range = f"{f['low']} – {f['high']}"
        flag      = f["flag"]
        flag_color = _CRITICAL_FG if flag == "Critical Alert" else _ABNORMAL_FG
        row_bg     = _CRITICAL_BG if flag == "Critical Alert" else _ABNORMAL_BG

        flag_style = ParagraphStyle(
            f"flag_{flag}", fontName="Helvetica-Bold",
            fontSize=7.5, textColor=flag_color, alignment=TA_CENTER,
        )
        table_rows.append([
            Paragraph(f["parameter"], styles["table_cell_left"]),
            Paragraph(f["panel"],     styles["table_cell_left"]),
            Paragraph(str(f["value"]), styles["table_cell"]),
            Paragraph(f["unit"],       styles["table_cell"]),
            Paragraph(ref_range,       styles["table_cell"]),
            Paragraph(flag,            flag_style),
            Paragraph(f["direction"],  styles["table_cell"]),
        ])

    results_table = Table(table_rows, colWidths=col_widths, repeatRows=1)

    # Build per-row background commands
    row_styles = [
        ("BACKGROUND",   (0, 0), (-1, 0), _NAVY),
        ("BOX",          (0, 0), (-1, -1), 0.5, _GREY_MID),
        ("INNERGRID",    (0, 0), (-1, -1), 0.3, _GREY_MID),
        ("TOPPADDING",   (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
        ("LEFTPADDING",  (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [_WHITE, _GREY_LIGHT]),
    ]
    for i, f in enumerate(findings, start=1):
        bg = _CRITICAL_BG if f["flag"] == "Critical Alert" else _ABNORMAL_BG
        row_styles.append(("BACKGROUND", (0, i), (-1, i), bg))

    results_table.setStyle(TableStyle(row_styles))
    story.append(results_table)

    # ── Synthesis sections ────────────────────────────────────────────────────
    if synthesis:
        sections = _parse_synthesis(synthesis)

        # 1. Plain-English Breakdown
        breakdown_key = next(
            (k for k in sections if "breakdown" in k or "plain" in k), None
        )
        if breakdown_key:
            story += _section("Plain-English Breakdown", styles)
            story += _render_section_text(sections[breakdown_key], styles)

        # 2. Urgency Level
        urgency_key = next(
            (k for k in sections if "urgency" in k), None
        )
        if urgency_key:
            story += _section("Overall Urgency Level", styles)
            urgency_text = sections[urgency_key]
            first_line   = urgency_text.splitlines()[0].strip() if urgency_text else ""
            rest_lines   = "\n".join(urgency_text.splitlines()[1:]).strip()

            story.append(Paragraph(first_line, _urgency_style(first_line, styles)))
            if rest_lines:
                story.append(Spacer(1, 2*mm))
                story += _render_section_text(rest_lines, styles)

        # 3. Consultation Recommendations
        consult_key = next(
            (k for k in sections if "consult" in k or "recommendation" in k), None
        )
        if consult_key:
            story += _section("Consultation Recommendations", styles)
            story += _render_section_text(sections[consult_key], styles)

        # 4. Lifestyle & Diet
        lifestyle_key = next(
            (k for k in sections if "lifestyle" in k or "diet" in k), None
        )
        if lifestyle_key:
            story += _section("Lifestyle & Diet Adjustments", styles)
            story += _render_section_text(sections[lifestyle_key], styles)

        # 5. Doctor Follow-up Questions
        followup_key = next(
            (k for k in sections if "follow" in k or "question" in k or "doctor" in k), None
        )
        if followup_key:
            story += _section("Doctor Follow-up Questions", styles)
            story += _render_section_text(sections[followup_key], styles)

    # ── Legal disclaimer ──────────────────────────────────────────────────────
    story += _disclaimer_block(styles)

    doc.build(story)
    buffer.seek(0)
    return buffer


def _disclaimer_block(styles: dict) -> list:
    return [
        Spacer(1, 6*mm),
        HRFlowable(width="100%", thickness=1, color=_NAVY, spaceAfter=3),
        Paragraph("LEGAL DISCLAIMER", styles["section_header"]),
        Paragraph(
            "This document has been generated by the Intelligent Medical Facilitator (IMF), "
            "an automated AI-assisted text translation tool designed solely for educational "
            "and informational support. IMF is NOT a licensed medical device, does NOT "
            "constitute a clinical diagnosis, and does NOT replace the assessment of a "
            "qualified healthcare professional. No medication, treatment, or clinical "
            "intervention is prescribed herein. All findings, urgency classifications, "
            "and recommendations are algorithmically generated and must be reviewed and "
            "validated by a licensed physician before any health-related decision is made. "
            "Reliance on this document without professional consultation is at the user's "
            "own risk. If you are experiencing a medical emergency, contact emergency "
            "services immediately.",
            styles["disclaimer"],
        ),
    ]
