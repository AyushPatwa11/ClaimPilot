from datetime import datetime
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    Action,
    AgentRun,
    AgentTask,
    Approval,
    AuditLog,
    CaseQuestion,
    ComplaintResponse,
    ComplaintSubmission,
    Contradiction,
    Document,
    Evidence,
    FollowupJob,
    Notification,
    PlanVersion,
    PolicyClause,
    ReadinessScore,
)
from ..services.agent import create_agent_run, run_agent_investigation, run_agent_investigation_by_id
from ..services.document_visibility import clean_evidence_filter, clean_policy_clause_filter
from ..services.approvals import (
    decide_approval,
    execute_approved_action,
    invalidate_approvals_for_action,
    record_and_analyse_response,
    record_manual_submission,
    request_approval,
)
from ..services.followup_worker import process_due_followups_for_case, schedule_followup_job
from ..services.next_best_action import compute_next_best_action
from ..services.readiness import compute_readiness
from ..services.resolution import export_case_pdf, generate_resolution_package, verify_resolution_package
from ..services.state_machine import transition_case_status
from .cases import current_user, get_owned_case, log

router = APIRouter(prefix="/api/cases/{case_id}", tags=["workflow"])


class EvidencePatch(BaseModel):
    verification: str = Field(pattern=r"^(confirmed|corrected|flagged|unverified)$")
    value: str | None = None
    text: str | None = None
    user_note: str | None = None


class QuestionAnswer(BaseModel):
    answer: str = Field(min_length=1, max_length=3000)


class ContradictionResolve(BaseModel):
    chosen_value: str = Field(min_length=1, max_length=2000)
    resolution_note: str = Field(default="", max_length=2000)


class ActionPatch(BaseModel):
    content: str = Field(min_length=1)
    subject: str | None = Field(default=None, max_length=300)
    recipient: str | None = None
    approval_status: str = Field(default="edited")


class SelectSolutionBody(BaseModel):
    desired_outcome: str = Field(min_length=2, max_length=300)


class ApprovalRequestBody(BaseModel):
    action_id: str
    recipient: str = Field(min_length=1, max_length=200)
    channel: str = Field(default="guided_manual", max_length=60)
    subject: str = Field(default="", max_length=300)
    attachment_ids: list[str] = Field(default_factory=list, max_length=20)
    expires_in_hours: int | None = Field(default=None, ge=1, le=168)


class ApprovalDecisionBody(BaseModel):
    decision: str = Field(pattern=r"^(approve|reject)$")
    note: str = Field(default="", max_length=1000)


class SubmissionBody(BaseModel):
    channel: str = Field(min_length=1, max_length=100)
    recipient: str = Field(default="", max_length=200)
    reference_number: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=2000)
    action_id: str | None = None


class ResponseBody(BaseModel):
    sender: str = Field(min_length=1, max_length=200)
    channel: str = Field(default="email", max_length=60)
    raw_text: str = Field(min_length=3, max_length=15000)


class FollowupCreateBody(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    scheduled_for: datetime
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    deadline_kind: str = Field(
        default="user_configured_reminder",
        pattern=r"^(user_configured_reminder|company_deadline|legal_deadline)$",
    )


@router.get("/workspace")
def get_workspace(case_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    case = get_owned_case(db, case_id, user)
    docs = db.scalars(select(Document).where(Document.case_id == case.id).order_by(Document.created_at)).all()
    ev = db.scalars(
        select(Evidence)
        .where(Evidence.case_id == case.id, clean_evidence_filter(case.id))
        .order_by(Evidence.created_at)
    ).all()
    clauses = db.scalars(
        select(PolicyClause)
        .where(PolicyClause.case_id == case.id, clean_policy_clause_filter(case.id))
        .order_by(PolicyClause.created_at)
    ).all()
    questions = db.scalars(select(CaseQuestion).where(CaseQuestion.case_id == case.id).order_by(CaseQuestion.created_at)).all()
    contradictions = db.scalars(select(Contradiction).where(Contradiction.case_id == case.id).order_by(Contradiction.created_at)).all()
    plans = db.scalars(select(PlanVersion).where(PlanVersion.case_id == case.id).order_by(PlanVersion.version.desc())).all()
    runs = db.scalars(select(AgentRun).where(AgentRun.case_id == case.id).order_by(AgentRun.created_at.desc())).all()
    tasks = db.scalars(select(AgentTask).where(AgentTask.case_id == case.id).order_by(AgentTask.created_at.desc())).all()
    actions = db.scalars(select(Action).where(Action.case_id == case.id).order_by(Action.created_at)).all()
    approvals = db.scalars(select(Approval).where(Approval.case_id == case.id).order_by(Approval.created_at.desc())).all()
    submissions = db.scalars(select(ComplaintSubmission).where(ComplaintSubmission.case_id == case.id).order_by(ComplaintSubmission.submitted_at.desc())).all()
    responses = db.scalars(select(ComplaintResponse).where(ComplaintResponse.case_id == case.id).order_by(ComplaintResponse.received_at.desc())).all()
    followups = db.scalars(select(FollowupJob).where(FollowupJob.case_id == case.id).order_by(FollowupJob.scheduled_for)).all()
    notifs = db.scalars(select(Notification).where(Notification.case_id == case.id).order_by(Notification.created_at.desc())).all()
    latest_rs = db.scalar(
        select(ReadinessScore).where(ReadinessScore.case_id == case.id).order_by(ReadinessScore.created_at.desc())
    )
    events = db.scalars(select(AuditLog).where(AuditLog.case_id == case.id).order_by(AuditLog.created_at)).all()
    nba = compute_next_best_action(db, case)

    return {
        "case": {
            "id": case.id,
            "code": case.code,
            "title": case.title,
            "complaint_type": case.complaint_type,
            "product": case.product,
            "seller": case.seller,
            "purchase_date": case.purchase_date,
            "amount": case.amount,
            "description": case.description,
            "desired_outcome": case.desired_outcome,
            "status": case.status,
            "paused": case.paused,
            "serial_number": case.serial_number,
            "readiness": case.readiness,
            "plan_version": case.plan_version,
            "plan": case.plan,
            "created_at": case.created_at,
            "updated_at": case.updated_at,
        },
        "next_best_action": nba,
        "documents": [
            {
                "id": d.id,
                "filename": d.filename,
                "mime_type": d.mime_type,
                "doc_type": d.doc_type,
                "size_bytes": d.size_bytes,
                "sha256": d.sha256,
                "status": d.status,
                "scan_status": d.scan_status,
                "scan_started_at": d.scan_started_at,
                "scan_completed_at": d.scan_completed_at,
                "extraction_method": d.extraction_method,
                "page_count": d.page_count,
                "quality": d.quality,
                "created_at": d.created_at,
            }
            for d in docs
        ],
        "evidence": [
            {
                "id": e.id,
                "document_id": e.document_id,
                "field_name": e.field_name,
                "source_filename": e.source_filename,
                "category": e.category,
                "value": e.value,
                "text": e.text,
                "origin": e.origin,
                "page": e.page,
                "confidence": e.confidence,
                "verification": e.verification,
                "user_note": e.user_note,
            }
            for e in ev
        ],
        "policy_clauses": [
            {
                "id": c.id,
                "document_id": c.document_id,
                "source_filename": c.source_filename,
                "clause_ref": c.clause_ref,
                "kind": c.kind,
                "text": c.text,
                "page": c.page,
                "relevance": c.relevance,
                "uncertainty": c.uncertainty,
                "supports_claim": c.supports_claim,
            }
            for c in clauses
        ],
        "questions": [
            {
                "id": q.id,
                "question_key": q.question_key,
                "question": q.question,
                "reason": q.reason,
                "answer": q.answer,
                "status": q.status,
            }
            for q in questions
        ],
        "contradictions": [
            {
                "id": c.id,
                "topic": c.topic,
                "description": c.description,
                "source_a": c.source_a,
                "value_a": c.value_a,
                "source_b": c.source_b,
                "value_b": c.value_b,
                "status": c.status,
                "chosen_value": c.chosen_value,
                "resolution_note": c.resolution_note,
            }
            for c in contradictions
        ],
        "plan_versions": [
            {
                "id": p.id,
                "version": p.version,
                "trigger_event": p.trigger_event,
                "reason_for_change": p.reason_for_change,
                "plan_data": p.plan_data,
                "diff_summary": p.diff_summary,
                "created_at": p.created_at,
            }
            for p in plans
        ],
        "agent_runs": [
            {
                "id": r.id,
                "trigger_event": r.trigger_event,
                "status": r.status,
                "mode": r.mode,
                "tool_calls_count": r.tool_calls_count,
                "tokens_used": r.tokens_used,
                "tools_executed": r.tools_executed,
                "summary": r.summary,
                "error": r.error,
                "created_at": r.created_at,
                "finished_at": r.finished_at,
            }
            for r in runs
        ],
        "agent_tasks": [
            {
                "id": t.id,
                "run_id": t.run_id,
                "tool": t.tool,
                "permission_tier": t.permission_tier,
                "rationale": t.rationale,
                "status": t.status,
                "output_summary": t.output_summary,
                "error": t.error,
                "created_at": t.created_at,
            }
            for t in tasks
        ],
        "readiness_detail": (
            {
                "overall": latest_rs.overall,
                "label": "Case Preparation Score",
                "components": latest_rs.components,
                "recommendations": latest_rs.recommendations,
                "disclaimer": "Case Preparation Score: measures documentation and verification readiness, not probability of winning.",
            }
            if latest_rs
            else None
        ),
        "actions": [
            {
                "id": a.id,
                "kind": a.kind,
                "title": a.title,
                "subject": a.subject,
                "content": a.content,
                "permission_tier": a.permission_tier,
                "recipient": a.recipient,
                "channel": a.channel,
                "payload_hash": a.payload_hash,
                "approval_status": a.approval_status,
                "execution_status": a.execution_status,
            }
            for a in actions
        ],
        "approvals": [
            {
                "id": ap.id,
                "action_id": ap.action_id,
                "payload_hash": ap.payload_hash,
                "attachment_versions": ap.attachment_versions,
                "status": ap.status,
                "expires_at": ap.expires_at,
                "decided_at": ap.decided_at,
                "decision_note": ap.decision_note,
                "created_at": ap.created_at,
            }
            for ap in approvals
        ],
        "submissions": [
            {
                "id": s.id,
                "channel": s.channel,
                "mode": s.mode,
                "recipient": s.recipient,
                "reference_number": s.reference_number,
                "status": s.status,
                "notes": s.notes,
                "submitted_at": s.submitted_at,
            }
            for s in submissions
        ],
        "responses": [
            {
                "id": r.id,
                "sender": r.sender,
                "channel": r.channel,
                "received_at": r.received_at,
                "raw_text": r.raw_text,
                "sentiment": r.sentiment,
                "outcome_detected": r.outcome_detected,
                "analysis_json": r.analysis_json,
            }
            for r in responses
        ],
        "followup_jobs": [
            {
                "id": j.id,
                "title": j.title,
                "scheduled_for": j.scheduled_for,
                "timezone": j.timezone,
                "deadline_kind": j.deadline_kind,
                "status": j.status,
                "retry_count": j.retry_count,
                "last_error": j.last_error,
            }
            for j in followups
        ],
        "notifications": [
            {
                "id": n.id,
                "kind": n.kind,
                "title": n.title,
                "message": n.message,
                "read": n.read,
                "created_at": n.created_at,
            }
            for n in notifs
        ],
        "events": [
            {
                "id": ev_item.id,
                "event_type": ev_item.event_type,
                "message": ev_item.message,
                "data": ev_item.data,
                "created_at": ev_item.created_at,
            }
            for ev_item in events
        ],
    }


@router.post("/investigate")
def investigate_case(
    case_id: str,
    background_tasks: BackgroundTasks,
    response: Response,
    sync: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    if case.paused:
        case.paused = False
    run = create_agent_run(db, case, user, trigger_event="manual_investigation")
    if sync:
        return run_agent_investigation(db, case, trigger_event="manual_investigation", existing_run=run)
    response.status_code = 202
    background_tasks.add_task(run_agent_investigation_by_id, run.id)
    return {"run_id": run.id, "status": run.status, "case_id": case.id}


@router.post("/reanalyse")
def reanalyse_case(
    case_id: str,
    background_tasks: BackgroundTasks,
    response: Response,
    sync: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    case.paused = False
    docs = db.scalars(select(Document).where(Document.case_id == case.id)).all()
    for d in docs:
        if d.scan_status == "clean":
            d.status = "uploaded"
    db.commit()
    run = create_agent_run(db, case, user, trigger_event="reanalyse_with_new_evidence")
    if sync:
        return run_agent_investigation(db, case, trigger_event="reanalyse_with_new_evidence", existing_run=run)
    response.status_code = 202
    background_tasks.add_task(run_agent_investigation_by_id, run.id)
    return {"run_id": run.id, "status": run.status, "case_id": case.id}


@router.get("/agent-runs/{run_id}")
def get_agent_run(case_id: str, run_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    get_owned_case(db, case_id, user)
    run = db.get(AgentRun, run_id)
    if not run or run.case_id != case_id:
        raise HTTPException(status_code=404, detail="Agent run not found")
    return {
        "id": run.id,
        "case_id": run.case_id,
        "status": run.status,
        "mode": run.mode,
        "trigger_event": run.trigger_event,
        "tool_calls_count": run.tool_calls_count,
        "tokens_used": run.tokens_used,
        "tools_executed": run.tools_executed,
        "summary": run.summary,
        "error": run.error,
        "created_at": run.created_at,
        "finished_at": run.finished_at,
    }


@router.post("/pause")
def pause_case(case_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    case = get_owned_case(db, case_id, user)
    case.paused = True
    transition_case_status(db, case, "PAUSED", "Paused by user", force=True)
    db.commit()
    return {"status": "PAUSED", "paused": True}


@router.post("/resume")
def resume_case(
    case_id: str,
    background_tasks: BackgroundTasks,
    response: Response,
    sync: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    case.paused = False
    log(db, case.id, "investigation_resumed", "Investigation resumed by user")
    db.commit()
    run = create_agent_run(db, case, user, trigger_event="resumed")
    if sync:
        return run_agent_investigation(db, case, trigger_event="resumed", existing_run=run)
    response.status_code = 202
    background_tasks.add_task(run_agent_investigation_by_id, run.id)
    return {"run_id": run.id, "status": run.status, "case_id": case.id}


@router.patch("/evidence/{evidence_id}")
def update_evidence(
    case_id: str,
    evidence_id: str,
    body: EvidencePatch,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    ev = db.get(Evidence, evidence_id)
    if not ev or ev.case_id != case.id:
        raise HTTPException(status_code=404, detail="Evidence item not found")
    ev.verification = body.verification
    if body.value is not None:
        ev.value = body.value
    if body.text is not None:
        ev.text = body.text
    if body.user_note is not None:
        ev.user_note = body.user_note
    log(
        db,
        case.id,
        "evidence_updated",
        f"Marked '{ev.field_name}' as {ev.verification}",
        {"evidence_id": ev.id, "verification": ev.verification},
    )
    rs = compute_readiness(db, case)
    db.commit()
    return {"id": ev.id, "verification": ev.verification, "readiness": rs["overall"]}


@router.post("/questions/{question_id}/answer")
def answer_question(
    case_id: str,
    question_id: str,
    body: QuestionAnswer,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    q = db.get(CaseQuestion, question_id)
    if not q or q.case_id != case.id:
        raise HTTPException(status_code=404, detail="Question not found")
    q.answer = body.answer.strip()
    q.status = "answered"
    log(
        db,
        case.id,
        "question_answered",
        f"Answered: {q.question}",
        {"question_id": q.id, "answer": q.answer},
    )
    rs = compute_readiness(db, case)
    db.commit()
    return {"id": q.id, "status": q.status, "answer": q.answer, "readiness": rs["overall"]}


@router.post("/contradictions/{contradiction_id}/resolve")
def resolve_contradiction(
    case_id: str,
    contradiction_id: str,
    body: ContradictionResolve,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    c = db.get(Contradiction, contradiction_id)
    if not c or c.case_id != case.id:
        raise HTTPException(status_code=404, detail="Contradiction not found")
    c.chosen_value = body.chosen_value.strip()
    c.resolution_note = body.resolution_note.strip()
    c.status = "resolved"
    log(
        db,
        case.id,
        "contradiction_resolved",
        f"Resolved contradiction '{c.topic}': {c.chosen_value}",
        {"contradiction_id": c.id},
    )
    rs = compute_readiness(db, case)
    db.commit()
    return {"id": c.id, "status": c.status, "readiness": rs["overall"]}


@router.post("/resolution/generate")
def generate_resolution(case_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    case = get_owned_case(db, case_id, user)
    res = generate_resolution_package(db, case)
    transition_case_status(db, case, "RESOLUTION_PREPARATION", "Generated resolution package", force=True)
    log(db, case.id, "resolution_generated", f"Generated resolution package ({len(res['sections'])} sections)")
    db.commit()
    return res


@router.post("/select-solution")
def select_solution(
    case_id: str,
    body: SelectSolutionBody,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    case.desired_outcome = body.desired_outcome.strip()
    res = generate_resolution_package(db, case)
    log(
        db,
        case.id,
        "solution_selected",
        f"User selected desired solution: {case.desired_outcome}",
        {"desired_outcome": case.desired_outcome},
    )
    db.commit()
    return {"desired_outcome": case.desired_outcome, "sections": res["sections"]}


@router.patch("/resolution/{action_id}")
def update_resolution_section(
    case_id: str,
    action_id: str,
    body: ActionPatch,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    act = db.get(Action, action_id)
    if not act or act.case_id != case.id:
        raise HTTPException(status_code=404, detail="Resolution section not found")
    act.content = body.content
    if body.subject is not None:
        act.subject = body.subject.strip()
    if body.recipient is not None:
        act.recipient = body.recipient
    act.approval_status = body.approval_status
    invalidated = invalidate_approvals_for_action(db, act, "Content or recipient modified after approval request")
    log(db, case.id, "resolution_edited", f"Edited '{act.title}' (invalidated {invalidated} prior approval(s))")
    db.commit()
    return {
        "id": act.id,
        "content": act.content,
        "subject": act.subject,
        "approval_status": act.approval_status,
        "invalidated_approvals": invalidated,
    }


@router.post("/resolution/verify")
def verify_resolution(case_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    case = get_owned_case(db, case_id, user)
    res = verify_resolution_package(db, case)
    if res["verified"]:
        transition_case_status(db, case, "PACKAGE_VERIFICATION", "Package verified", force=True)
    log(db, case.id, "package_verified", f"Package verification: {'passed' if res['verified'] else 'blocked'}", res)
    db.commit()
    return res


@router.get("/resolution/pdf")
def download_resolution_pdf(case_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    case = get_owned_case(db, case_id, user)
    verification = verify_resolution_package(db, case)
    if not verification["can_export"]:
        raise HTTPException(status_code=400, detail="; ".join(verification["blockers"]))
    pdf_path = export_case_pdf(db, case)
    log(db, case.id, "pdf_exported", f"Exported resolution PDF ({pdf_path.name})")
    db.commit()
    return FileResponse(pdf_path, media_type="application/pdf", filename=pdf_path.name)


@router.post("/approvals/request", status_code=201)
def create_approval_request(
    case_id: str,
    body: ApprovalRequestBody,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    appr = request_approval(
        db,
        case,
        user,
        body.action_id,
        body.recipient,
        body.channel,
        subject=body.subject,
        attachment_ids=body.attachment_ids,
        expires_in_hours=body.expires_in_hours,
    )
    db.commit()
    return {
        "id": appr.id,
        "action_id": appr.action_id,
        "payload_hash": appr.payload_hash,
        "status": appr.status,
        "expires_at": appr.expires_at,
    }


@router.post("/approvals/{approval_id}/decide")
def decide_approval_endpoint(
    case_id: str,
    approval_id: str,
    body: ApprovalDecisionBody,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    appr = decide_approval(db, case, approval_id, user, body.decision, body.note)
    db.commit()
    return {"id": appr.id, "status": appr.status, "decided_at": appr.decided_at}


@router.post("/approvals/{approval_id}/execute")
def execute_approval_endpoint(
    case_id: str,
    approval_id: str,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    res = execute_approved_action(db, case, approval_id, user)
    db.commit()
    return res


@router.post("/submissions", status_code=201)
def create_submission(
    case_id: str,
    body: SubmissionBody,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    sub = record_manual_submission(
        db, case, body.channel, body.recipient, body.reference_number, body.notes, body.action_id
    )
    db.commit()
    return {
        "id": sub.id,
        "channel": sub.channel,
        "reference_number": sub.reference_number,
        "status": sub.status,
        "submitted_at": sub.submitted_at,
    }


@router.post("/responses", status_code=201)
def create_response(
    case_id: str,
    body: ResponseBody,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    cr = record_and_analyse_response(db, case, body.sender, body.channel, body.raw_text)
    db.commit()
    return {
        "id": cr.id,
        "sender": cr.sender,
        "sentiment": cr.sentiment,
        "outcome_detected": cr.outcome_detected,
        "analysis_json": cr.analysis_json,
    }


@router.post("/followups", status_code=201)
def create_followup(
    case_id: str,
    body: FollowupCreateBody,
    db: Session = Depends(get_db),
    user: str = Depends(current_user),
):
    case = get_owned_case(db, case_id, user)
    job = schedule_followup_job(
        db, case, user, body.title, body.scheduled_for, body.timezone, body.deadline_kind
    )
    db.commit()
    return {
        "id": job.id,
        "title": job.title,
        "scheduled_for": job.scheduled_for,
        "timezone": job.timezone,
        "deadline_kind": job.deadline_kind,
        "status": job.status,
    }


@router.post("/followups/{job_id}/pause")
def pause_followup(case_id: str, job_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    get_owned_case(db, case_id, user)
    job = db.get(FollowupJob, job_id)
    if not job or job.case_id != case_id:
        raise HTTPException(status_code=404, detail="Follow-up job not found")
    job.status = "paused"
    db.commit()
    return {"id": job.id, "status": job.status}


@router.post("/followups/{job_id}/resume")
def resume_followup(case_id: str, job_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    get_owned_case(db, case_id, user)
    job = db.get(FollowupJob, job_id)
    if not job or job.case_id != case_id:
        raise HTTPException(status_code=404, detail="Follow-up job not found")
    job.status = "scheduled"
    db.commit()
    return {"id": job.id, "status": job.status}


@router.post("/followups/{job_id}/cancel")
def cancel_followup(case_id: str, job_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    get_owned_case(db, case_id, user)
    job = db.get(FollowupJob, job_id)
    if not job or job.case_id != case_id:
        raise HTTPException(status_code=404, detail="Follow-up job not found")
    job.status = "cancelled"
    db.commit()
    return {"id": job.id, "status": job.status}


@router.post("/followups/run-due")
def run_due_followups(case_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    case = get_owned_case(db, case_id, user)
    count = process_due_followups_for_case(db, case.id, user)
    return {"processed": count}


@router.post("/resolve")
def resolve_case(case_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    case = get_owned_case(db, case_id, user)
    transition_case_status(db, case, "RESOLVED", "Consumer confirmed resolution", force=True)
    db.commit()
    return {"status": case.status}


@router.post("/close")
def close_case(case_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    case = get_owned_case(db, case_id, user)
    transition_case_status(db, case, "CLOSED", "Case closed", force=True)
    db.commit()
    return {"status": case.status}
