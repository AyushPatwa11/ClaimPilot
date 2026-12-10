import json
import logging
from pathlib import Path
from typing import Any

from google.genai import types
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Action, Case, CaseQuestion, Contradiction, Document, Evidence, PolicyClause
from .document_visibility import clean_evidence_filter, clean_policy_clause_filter
from .gemini_client import MODEL_NAME, get_client, is_gemini_configured
from .readiness import compute_readiness

log = logging.getLogger("claimpilot.resolution")


def _upsert_action(db: Session, case_id: str, kind: str, title: str, content: str) -> Action:
    existing = db.scalar(select(Action).where(Action.case_id == case_id, Action.kind == kind))
    if existing:
        existing.title = title
        existing.content = content
        db.flush()
        return existing
    act = Action(case_id=case_id, kind=kind, title=title, content=content, approval_status="draft")
    db.add(act)
    db.flush()
    return act


def generate_resolution_package(db: Session, case: Case) -> dict[str, Any]:
    """Generate the structured resolution package from actual persisted case state."""
    docs = db.scalars(
        select(Document).where(Document.case_id == case.id, Document.scan_status == "clean")
    ).all()
    ev = db.scalars(
        select(Evidence).where(Evidence.case_id == case.id, clean_evidence_filter(case.id))
    ).all()
    clauses = db.scalars(
        select(PolicyClause).where(
            PolicyClause.case_id == case.id,
            clean_policy_clause_filter(case.id),
        )
    ).all()
    questions = db.scalars(select(CaseQuestion).where(CaseQuestion.case_id == case.id)).all()
    contradictions = db.scalars(select(Contradiction).where(Contradiction.case_id == case.id)).all()
    readiness = compute_readiness(db, case)

    open_qs = [q for q in questions if q.status == "open"]
    open_cs = [c for c in contradictions if c.status == "open"]

    context = {
        "case": {
            "code": case.code,
            "product": case.product,
            "seller": case.seller,
            "purchase_date": case.purchase_date,
            "amount": case.amount,
            "description": case.description,
            "desired_outcome": case.desired_outcome,
            "serial_number": case.serial_number,
        },
        "documents": [d.filename for d in docs],
        "facts": [
            {"field": e.field_name, "value": e.value, "source": e.source_filename, "page": e.page, "verification": e.verification}
            for e in ev
        ],
        "clauses": [
            {"ref": c.clause_ref, "kind": c.kind, "text": c.text, "source": c.source_filename, "page": c.page, "supports": c.supports_claim}
            for c in clauses
        ],
        "open_questions": [q.question for q in open_qs],
        "answered_questions": [{"q": q.question, "a": q.answer} for q in questions if q.answer],
        "open_contradictions": [{"topic": c.topic, "a": c.value_a, "b": c.value_b} for c in open_cs],
        "readiness": readiness["overall"],
    }

    if is_gemini_configured():
        prompt = f"""You are drafting a formal, accurate consumer resolution package for Case {case.code}.
Use ONLY the verified facts, uploaded documents, and policy clauses in the context below.
NEVER invent clause numbers, dates, amounts, or evidence that is not present.
If information is missing or uncertain, state it honestly.

Context:
{json.dumps(context, indent=2)[:24000]}

Return valid JSON with these exact string fields:
{{
  "case_summary": "Concise factual summary of the dispute, product, purchase details, and defect.",
  "evidence_summary": "Bulleted summary of uploaded documents and key extracted facts with source citations.",
  "policy_summary": "Summary of relevant uploaded policy clauses and how they apply (or note if no policy was uploaded).",
  "missing_info_summary": "Summary of any remaining open questions or unverified items.",
  "contradictions_summary": "Summary of any open or resolved contradictions across documents.",
  "recommended_actions": "Numbered list of practical next steps for the consumer.",
  "claim_request": "Formal refund/repair/replacement request letter addressed to the seller/manufacturer.",
  "followup_message": "Short polite-but-firm follow-up email/chat message referencing the case and attached evidence.",
  "escalation_draft": "Formal escalation draft suitable for National Consumer Helpline (1915) / e-Jagriti if unresolved."
}}"""
        client = get_client()
        resp = client.models.generate_content(
            model=MODEL_NAME,
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2),
        )
        try:
            drafts = json.loads((resp.text or "{}").strip())
        except json.JSONDecodeError:
            drafts = {}
    else:
        drafts = {
            "case_summary": f"Case {case.code}: {case.product} purchased from {case.seller or 'seller'} on {case.purchase_date or 'unknown date'} for {case.amount or 'unknown amount'}. Issue: {case.description}",
            "evidence_summary": "\n".join(f"- {e.field_name}: {e.value} ({e.source_filename} p.{e.page or '?'})" for e in ev) or "No facts extracted.",
            "policy_summary": "\n".join(f"- {c.clause_ref}: {c.text} ({c.source_filename} p.{c.page or '?'})" for c in clauses) or "No policy uploaded.",
            "missing_info_summary": "\n".join(f"- {q.question}" for q in open_qs) or "None.",
            "contradictions_summary": "\n".join(f"- {c.description}" for c in open_cs) or "None.",
            "recommended_actions": "\n".join(f"- {r}" for r in readiness["recommendations"]) or "Review and export PDF.",
            "claim_request": f"Subject: Formal {case.desired_outcome or 'Resolution'} Request for {case.product} ({case.code})\n\nDear {case.seller or 'Customer Support'},\n\nI am writing regarding my {case.product} experiencing: {case.description}. Requested resolution: {case.desired_outcome or 'Refund/Replacement'}.",
            "followup_message": f"Following up on my {case.product} complaint ({case.code}). Please confirm next steps for my {case.desired_outcome or 'resolution'} request.",
            "escalation_draft": f"Consumer Grievance Escalation ({case.code}) against {case.seller or 'Seller'} regarding {case.product}.",
        }

    titles = {
        "case_summary": "Case Summary",
        "evidence_summary": "Evidence Summary",
        "policy_summary": "Relevant Policy Clauses",
        "missing_info_summary": "Missing Information",
        "contradictions_summary": "Contradictions",
        "recommended_actions": "Recommended Next Actions",
        "claim_request": "Formal Claim / Refund Request",
        "followup_message": "Follow-Up Message",
        "escalation_draft": "Escalation Draft (NCH / e-Jagriti)",
    }

    saved: list[dict[str, Any]] = []
    for kind, title in titles.items():
        content = str(drafts.get(kind) or "").strip()
        act = _upsert_action(db, case.id, kind, title, content)
        saved.append({
            "id": act.id,
            "kind": act.kind,
            "title": act.title,
            "content": act.content,
            "approval_status": act.approval_status,
        })

    db.flush()
    return {"case_code": case.code, "sections": saved}


def verify_resolution_package(db: Session, case: Case) -> dict[str, Any]:
    """Verify package completeness, citations, and open blockers before PDF export."""
    docs = db.scalars(
        select(Document).where(Document.case_id == case.id, Document.scan_status == "clean")
    ).all()
    ev = db.scalars(
        select(Evidence).where(Evidence.case_id == case.id, clean_evidence_filter(case.id))
    ).all()
    clauses = db.scalars(
        select(PolicyClause).where(
            PolicyClause.case_id == case.id,
            clean_policy_clause_filter(case.id),
        )
    ).all()
    questions = db.scalars(select(CaseQuestion).where(CaseQuestion.case_id == case.id)).all()
    contradictions = db.scalars(select(Contradiction).where(Contradiction.case_id == case.id)).all()
    actions = db.scalars(select(Action).where(Action.case_id == case.id)).all()

    checks: list[dict[str, Any]] = []
    blockers: list[str] = []
    warnings: list[str] = []

    has_docs = len(docs) > 0
    checks.append({"name": "Documents attached", "passed": has_docs, "detail": f"{len(docs)} document(s)"})
    if not has_docs:
        blockers.append("No supporting documents attached.")

    has_drafts = len(actions) >= 5 and any(a.kind == "claim_request" and a.content.strip() for a in actions)
    checks.append({"name": "Resolution drafts generated", "passed": has_drafts, "detail": f"{len(actions)} section(s)"})
    if not has_drafts:
        blockers.append("Resolution drafts have not been generated yet.")

    open_c = [c for c in contradictions if c.status == "open"]
    checks.append({"name": "Contradictions resolved", "passed": len(open_c) == 0, "detail": f"{len(open_c)} open"})
    if open_c:
        warnings.append(f"{len(open_c)} unresolved contradiction(s) remain; they will be noted in the PDF.")

    open_q = [q for q in questions if q.status == "open"]
    checks.append({"name": "Missing info addressed", "passed": len(open_q) == 0, "detail": f"{len(open_q)} open question(s)"})
    if open_q:
        warnings.append(f"{len(open_q)} open question(s) remain unanswered.")

    has_policy = len(clauses) > 0
    checks.append({"name": "Policy clauses cited", "passed": has_policy, "detail": f"{len(clauses)} clause(s)"})
    if not has_policy:
        warnings.append("No policy clauses extracted.")

    unverified_ev = [e for e in ev if e.verification == "unverified"]
    if unverified_ev:
        warnings.append(f"{len(unverified_ev)} extracted fact(s) are still unverified by the user.")

    ready_for_export = len(blockers) == 0
    return {
        "verified": ready_for_export,
        "can_export": ready_for_export,
        "checks": checks,
        "blockers": blockers,
        "warnings": warnings,
    }


def _safe_xml(text: str) -> str:
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )


def export_case_pdf(db: Session, case: Case) -> Path:
    """Build a real downloadable PDF package using ReportLab."""
    actions = db.scalars(select(Action).where(Action.case_id == case.id)).all()
    if not actions:
        generate_resolution_package(db, case)
        actions = db.scalars(select(Action).where(Action.case_id == case.id)).all()

    docs = db.scalars(
        select(Document).where(Document.case_id == case.id, Document.scan_status == "clean")
    ).all()
    ev = db.scalars(
        select(Evidence).where(Evidence.case_id == case.id, clean_evidence_filter(case.id))
    ).all()
    clauses = db.scalars(
        select(PolicyClause).where(
            PolicyClause.case_id == case.id,
            clean_policy_clause_filter(case.id),
        )
    ).all()
    readiness = compute_readiness(db, case)

    root = Path(settings.upload_dir).resolve() / case.id
    root.mkdir(parents=True, exist_ok=True)
    pdf_path = root / f"{case.code}_resolution_package.pdf"

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"ClaimPilot Resolution Package - {case.code}",
    )

    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("CPH1", parent=styles["Heading1"], fontSize=16, textColor=colors.HexColor("#101828"), spaceAfter=6)
    h2 = ParagraphStyle("CPH2", parent=styles["Heading2"], fontSize=12, textColor=colors.HexColor("#2563eb"), spaceBefore=12, spaceAfter=4)
    body = ParagraphStyle("CPBody", parent=styles["Normal"], fontSize=9.5, leading=13.5, textColor=colors.HexColor("#1e293b"))
    muted = ParagraphStyle("CPMuted", parent=styles["Normal"], fontSize=8.5, textColor=colors.HexColor("#64748b"))

    story: list[Any] = [
        Paragraph(f"ClaimPilot Consumer Resolution Package — {case.code}", h1),
        Paragraph(f"<b>{ _safe_xml(case.title) }</b> | Status: {case.status} | Readiness: {readiness['overall']}/100", muted),
        Spacer(1, 8),
    ]

    meta_rows = [
        ["Product", case.product, "Seller", case.seller or "—"],
        ["Purchase Date", case.purchase_date or "—", "Amount", f"INR {case.amount:,.2f}" if case.amount is not None else "—"],
        ["Complaint Type", case.complaint_type, "Desired Outcome", case.desired_outcome or "—"],
    ]
    tbl = Table(meta_rows, colWidths=[30 * mm, 58 * mm, 32 * mm, 54 * mm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f5f9")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#f1f5f9")),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([tbl, Spacer(1, 10)])

    by_kind = {a.kind: a for a in actions}
    order = [
        "case_summary",
        "evidence_summary",
        "policy_summary",
        "missing_info_summary",
        "contradictions_summary",
        "recommended_actions",
        "claim_request",
        "followup_message",
        "escalation_draft",
    ]
    for kind in order:
        act = by_kind.get(kind)
        if act and act.content.strip():
            story.append(Paragraph(_safe_xml(act.title), h2))
            story.append(Paragraph(_safe_xml(act.content), body))

    if ev:
        story.append(Paragraph("Verified & Extracted Evidence Log", h2))
        for e in ev[:20]:
            pg = f"p.{e.page}" if e.page else "p.?"
            story.append(
                Paragraph(
                    f"• <b>{_safe_xml(e.field_name)}</b>: {_safe_xml(e.value or e.text)} "
                    f"<i>[{_safe_xml(e.source_filename)} {pg} | {e.verification}]</i>",
                    body,
                )
            )

    if clauses:
        story.append(Paragraph("Cited Policy Clauses", h2))
        for c in clauses[:15]:
            pg = f"p.{c.page}" if c.page else "p.?"
            story.append(
                Paragraph(
                    f"• <b>{_safe_xml(c.clause_ref or c.kind)}</b> ({_safe_xml(c.source_filename)} {pg}, {c.supports_claim}): "
                    f"{_safe_xml(c.text)}",
                    body,
                )
            )

    story.append(Spacer(1, 10))
    story.append(Paragraph(f"Attached Documents ({len(docs)}): " + ", ".join(d.filename for d in docs), muted))
    story.append(Paragraph("Note: Readiness score measures case preparation, not probability of winning.", muted))

    doc.build(story)
    return pdf_path
