from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    Action,
    Approval,
    Case,
    CaseQuestion,
    ComplaintResponse,
    ComplaintSubmission,
    Contradiction,
    Document,
    FollowupJob,
    PolicyClause,
)
from .document_visibility import clean_policy_clause_filter


def compute_next_best_action(db: Session, case: Case) -> dict[str, Any]:
    """Deterministic Next Best Action engine. Gemini may explain it, never override it."""
    docs = db.scalars(
        select(Document).where(Document.case_id == case.id, Document.scan_status == "clean")
    ).all()
    doc_types = {d.doc_type for d in docs}
    clauses = db.scalars(
        select(PolicyClause).where(
            PolicyClause.case_id == case.id,
            clean_policy_clause_filter(case.id),
        )
    ).all()
    open_cs = db.scalars(
        select(Contradiction).where(Contradiction.case_id == case.id, Contradiction.status == "open")
    ).all()
    open_qs = db.scalars(
        select(CaseQuestion).where(CaseQuestion.case_id == case.id, CaseQuestion.status == "open")
    ).all()
    actions = db.scalars(select(Action).where(Action.case_id == case.id)).all()
    approvals = db.scalars(select(Approval).where(Approval.case_id == case.id)).all()
    submissions = db.scalars(select(ComplaintSubmission).where(ComplaintSubmission.case_id == case.id)).all()
    responses = db.scalars(
        select(ComplaintResponse).where(ComplaintResponse.case_id == case.id).order_by(ComplaintResponse.received_at.desc())
    ).all()
    due_jobs = db.scalars(
        select(FollowupJob).where(FollowupJob.case_id == case.id, FollowupJob.status == "due")
    ).all()

    # 1. User-confirmed resolution / closed
    if case.status in {"RESOLVED", "CLOSED"}:
        return {
            "rule": "user_confirmed_resolution",
            "title": "Case resolved",
            "action": "Close case or archive records" if case.status == "RESOLVED" else "Case closed",
            "priority": "low",
            "reason": "The consumer confirmed resolution.",
        }

    # 2. Due follow-up reminder
    if due_jobs:
        return {
            "rule": "reminder_due",
            "title": "Follow-up reminder is due",
            "action": f"Review and approve follow-up draft for '{due_jobs[0].title}'",
            "priority": "high",
            "reason": "A scheduled user reminder is due and requires review before sending.",
        }

    # 3. Rejection / Response received
    if responses:
        latest = responses[0]
        if latest.outcome_detected in {"rejected", "denied"}:
            return {
                "rule": "rejection_received",
                "title": "Company rejected the claim",
                "action": "Prepare escalation draft (NCH / e-Jagriti) and request approval",
                "priority": "high",
                "reason": f"Latest response from {latest.sender} indicates rejection.",
            }
        if case.status == "RESPONSE_ANALYSIS" or latest.outcome_detected == "unclear":
            return {
                "rule": "response_received",
                "title": "Company response received",
                "action": "Review response analysis and choose follow-up or escalation",
                "priority": "high",
                "reason": f"Response received from {latest.sender}.",
            }

    # 4. Submission awaiting approval
    pending_appr = [a for a in approvals if a.status == "pending"]
    if pending_appr:
        return {
            "rule": "submission_awaiting_approval",
            "title": "Consequential action awaiting approval",
            "action": "Review exact payload, recipient, and attachments in Approval Centre",
            "priority": "high",
            "reason": f"{len(pending_appr)} consequential action(s) require explicit human approval.",
        }

    # 5. Unresolved contradiction
    if open_cs:
        return {
            "rule": "unresolved_contradiction",
            "title": "Unresolved contradiction across documents",
            "action": f"Clarify conflict '{open_cs[0].topic}' in Policy & Conflicts",
            "priority": "high",
            "reason": f"{len(open_cs)} contradiction(s) must be resolved by the user.",
        }

    # 6. Missing invoice
    if "invoice" not in doc_types:
        return {
            "rule": "missing_invoice",
            "title": "Purchase invoice missing",
            "action": "Upload the purchase invoice or order receipt",
            "priority": "high",
            "reason": "Proof of purchase date, seller, and amount is missing.",
        }

    # 7. Unverified / missing policy
    if "warranty_policy" not in doc_types and not clauses:
        return {
            "rule": "unverified_policy",
            "title": "Warranty or return policy missing",
            "action": "Upload the actual warranty or return policy document",
            "priority": "high",
            "reason": "Eligibility cannot be verified without the applicable policy document.",
        }

    # 8. Missing service diagnosis (for warranty/defect/repair complaints)
    if case.complaint_type in {"warranty", "defective_product", "repeated_repair"} and "service_report" not in doc_types:
        return {
            "rule": "missing_service_diagnosis",
            "title": "Service center diagnosis missing",
            "action": "Upload an authorized service center report or answer inspection questions",
            "priority": "medium",
            "reason": "Most warranty policies require an authorized service diagnosis before replacement/refund.",
        }

    # 9. Missing complaint reference after submission
    missing_ref_sub = [s for s in submissions if not s.reference_number.strip()]
    if missing_ref_sub:
        return {
            "rule": "missing_complaint_reference",
            "title": "Complaint reference number missing",
            "action": "Record the complaint/ticket reference number in Complaint Tracking",
            "priority": "medium",
            "reason": "A submission was started without a recorded provider reference number.",
        }

    # 10. Open user questions
    if open_qs:
        return {
            "rule": "needs_user_input",
            "title": "Clarifying questions need your answer",
            "action": f"Answer {len(open_qs)} open question(s) in Evidence & Gaps",
            "priority": "medium",
            "reason": "Answering open factual gaps improves preparation score and claim accuracy.",
        }

    # 11. Unverified package / no drafts
    has_drafts = any(a.kind == "claim_request" and a.content.strip() for a in actions)
    if not has_drafts:
        return {
            "rule": "unverified_package",
            "title": "Resolution package not yet generated",
            "action": "Click Generate Resolution and Verify Package",
            "priority": "medium",
            "reason": "Evidence is ready; draft and verify the claim package next.",
        }

    # 12. Package ready
    if not submissions:
        return {
            "rule": "package_ready",
            "title": "Resolution package ready for submission",
            "action": "Prepare submission / request approval or submit via guided manual channel",
            "priority": "medium",
            "reason": "Resolution package is drafted and verified.",
        }

    return {
        "rule": "tracking_active",
        "title": "Tracking submitted complaint",
        "action": "Monitor response or schedule a follow-up reminder",
        "priority": "low",
        "reason": f"{len(submissions)} submission(s) recorded.",
    }
