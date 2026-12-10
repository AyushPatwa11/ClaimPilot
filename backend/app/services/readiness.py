from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Case, CaseQuestion, Contradiction, Document, Evidence, PolicyClause, ReadinessScore
from .document_visibility import clean_evidence_filter, clean_policy_clause_filter


def compute_readiness(db: Session, case: Case) -> dict[str, Any]:
    """Compute Python-based readiness score: R = 0.30E + 0.25P + 0.20I + 0.15C + 0.10D."""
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

    recommendations: list[str] = []

    # 1. E = Evidence completeness (0..100)
    doc_types = {d.doc_type for d in docs}
    e_score = 0.0
    if "invoice" in doc_types:
        e_score += 30
    else:
        recommendations.append("Upload the purchase invoice or order receipt.")
    if "warranty_policy" in doc_types:
        e_score += 25
    else:
        recommendations.append("Upload the warranty or return policy document.")
    if "service_report" in doc_types:
        e_score += 25
    else:
        recommendations.append("Upload an authorized service center report or inspection note if available.")
    if len(ev) >= 4:
        e_score += 10
    elif len(ev) > 0:
        e_score += 5
    confirmed_ev = [x for x in ev if x.verification == "confirmed"]
    if ev:
        e_score += 10 * (len(confirmed_ev) / len(ev))
        if len(confirmed_ev) < len(ev):
            recommendations.append("Review and confirm extracted facts in the Evidence tab.")
    E = round(min(100.0, e_score), 1)

    # 2. P = Policy support (0..100)
    if not clauses:
        P = 0.0
        recommendations.append("Extract and analyze policy clauses before finalizing the claim.")
    else:
        supports = sum(1 for c in clauses if c.supports_claim == "supports")
        excludes = sum(1 for c in clauses if c.supports_claim == "excludes")
        uncertain = sum(1 for c in clauses if c.supports_claim == "uncertain")
        base_p = 40.0 + min(45.0, supports * 20.0) - (excludes * 20.0) - (uncertain * 5.0)
        if supports > 0 and excludes == 0 and uncertain <= 1:
            base_p += 15.0
        P = round(max(10.0, min(100.0, base_p)), 1)
        if uncertain > 0:
            recommendations.append("Clarify uncertain policy conditions (e.g., damage/inspection requirements).")

    # 3. I = Information completeness (0..100)
    core_fields = [
        bool(case.product),
        bool(case.seller),
        bool(case.purchase_date),
        case.amount is not None,
        bool(case.description and len(case.description) >= 15),
        bool(case.desired_outcome),
    ]
    field_ratio = sum(core_fields) / len(core_fields)
    if questions:
        resolved_q = sum(1 for q in questions if q.status != "open")
        q_ratio = resolved_q / len(questions)
        I = round((field_ratio * 50.0) + (q_ratio * 50.0), 1)
        if resolved_q < len(questions):
            recommendations.append(f"Answer the {len(questions) - resolved_q} open investigation question(s).")
    else:
        I = round(field_ratio * 85.0, 1)

    # 4. C = Consistency (0..100)
    open_contr = sum(1 for c in contradictions if c.status == "open")
    flagged_ev = sum(1 for x in ev if x.verification == "flagged")
    C = round(max(0.0, 100.0 - (open_contr * 30.0) - (flagged_ev * 10.0)), 1)
    if open_contr > 0:
        recommendations.append(f"Resolve {open_contr} open contradiction(s) across documents.")

    # 5. D = Document quality (0..100)
    if not docs:
        D = 0.0
    else:
        quals = [(d.quality if d.quality is not None else 0.5) for d in docs]
        D = round((sum(quals) / len(quals)) * 100.0, 1)

    overall = int(round(0.30 * E + 0.25 * P + 0.20 * I + 0.15 * C + 0.10 * D))
    overall = max(0, min(100, overall))

    components = {
        "E": {"label": "Evidence completeness", "weight": 0.30, "score": E},
        "P": {"label": "Policy support", "weight": 0.25, "score": P},
        "I": {"label": "Information completeness", "weight": 0.20, "score": I},
        "C": {"label": "Consistency", "weight": 0.15, "score": C},
        "D": {"label": "Document quality", "weight": 0.10, "score": D},
    }

    rs = ReadinessScore(
        case_id=case.id,
        overall=overall,
        components=components,
        recommendations=recommendations,
    )
    db.add(rs)
    case.readiness = overall
    db.flush()

    return {
        "overall": overall,
        "label": "Case Preparation Score",
        "components": components,
        "recommendations": recommendations,
        "disclaimer": "Case Preparation Score: measures documentation and verification readiness, not probability of winning.",
    }
