from sqlalchemy.orm import Session

from ..models import AuditLog, Case

WORKFLOW_STATES = {
    "CASE_CREATED",
    "EVIDENCE_COLLECTION",
    "INVESTIGATION",
    "GAP_ANALYSIS",
    "NEEDS_USER_INPUT",
    "RESOLUTION_PREPARATION",
    "PACKAGE_VERIFICATION",
    "AWAITING_APPROVAL",
    "AWAITING_USER_SUBMISSION",
    "SUBMISSION",
    "TRACKING",
    "RESPONSE_ANALYSIS",
    "FOLLOW_UP",
    "ESCALATION",
    "RESOLVED",
    "CLOSED",
    "PAUSED",
    "FAILED",
    "CANCELLED",
}

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "CASE_CREATED": {"EVIDENCE_COLLECTION", "INVESTIGATION", "PAUSED", "CANCELLED"},
    "EVIDENCE_COLLECTION": {"INVESTIGATION", "GAP_ANALYSIS", "RESOLUTION_PREPARATION", "PAUSED", "CANCELLED"},
    "INVESTIGATION": {"GAP_ANALYSIS", "NEEDS_USER_INPUT", "RESOLUTION_PREPARATION", "PAUSED", "FAILED", "CANCELLED"},
    "GAP_ANALYSIS": {"NEEDS_USER_INPUT", "RESOLUTION_PREPARATION", "INVESTIGATION", "PAUSED", "FAILED", "CANCELLED"},
    "NEEDS_USER_INPUT": {"EVIDENCE_COLLECTION", "INVESTIGATION", "GAP_ANALYSIS", "RESOLUTION_PREPARATION", "PAUSED", "CANCELLED"},
    "RESOLUTION_PREPARATION": {"PACKAGE_VERIFICATION", "INVESTIGATION", "NEEDS_USER_INPUT", "PAUSED", "FAILED", "CANCELLED"},
    "PACKAGE_VERIFICATION": {"AWAITING_APPROVAL", "AWAITING_USER_SUBMISSION", "SUBMISSION", "RESOLUTION_PREPARATION", "NEEDS_USER_INPUT", "PAUSED", "FAILED", "CANCELLED"},
    "AWAITING_APPROVAL": {"AWAITING_USER_SUBMISSION", "SUBMISSION", "TRACKING", "RESOLUTION_PREPARATION", "FOLLOW_UP", "ESCALATION", "PAUSED", "CANCELLED"},
    "AWAITING_USER_SUBMISSION": {"TRACKING", "AWAITING_APPROVAL", "FAILED", "PAUSED", "CANCELLED"},
    "SUBMISSION": {"TRACKING", "AWAITING_APPROVAL", "FAILED", "PAUSED", "CANCELLED"},
    "TRACKING": {"RESPONSE_ANALYSIS", "FOLLOW_UP", "ESCALATION", "RESOLVED", "PAUSED", "CANCELLED"},
    "RESPONSE_ANALYSIS": {"FOLLOW_UP", "ESCALATION", "RESOLVED", "AWAITING_APPROVAL", "TRACKING", "PAUSED", "CANCELLED"},
    "FOLLOW_UP": {"AWAITING_APPROVAL", "TRACKING", "RESPONSE_ANALYSIS", "ESCALATION", "RESOLVED", "PAUSED", "CANCELLED"},
    "ESCALATION": {"AWAITING_APPROVAL", "TRACKING", "RESPONSE_ANALYSIS", "RESOLVED", "PAUSED", "CANCELLED"},
    "RESOLVED": {"CLOSED", "TRACKING"},
    "CLOSED": set(),
    "PAUSED": WORKFLOW_STATES - {"CLOSED"},
    "FAILED": {"INVESTIGATION", "EVIDENCE_COLLECTION", "RESOLUTION_PREPARATION", "PAUSED", "CANCELLED"},
    "CANCELLED": set(),
}


def transition_case_status(
    db: Session,
    case: Case,
    target_status: str,
    reason: str = "",
    force: bool = False,
) -> str:
    """Enforce backend workflow state transitions and record an audit log."""
    target = target_status.upper()
    if target not in WORKFLOW_STATES:
        raise ValueError(f"Invalid workflow state: {target_status}")

    current = (case.status or "CASE_CREATED").upper()
    if current == target:
        return current

    allowed = ALLOWED_TRANSITIONS.get(current, set())
    if not force and target not in allowed:
        raise ValueError(f"Invalid state transition: {current} -> {target}")

    if target == "PAUSED" and current != "PAUSED":
        case.previous_status = current

    case.status = target
    db.add(
        AuditLog(
            case_id=case.id,
            event_type="status_transition",
            message=f"Workflow: {current} -> {target}" + (f" ({reason})" if reason else ""),
            data={"from": current, "to": target, "reason": reason},
        )
    )
    db.flush()
    return target
