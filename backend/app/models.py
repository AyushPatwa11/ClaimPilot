import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _id() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class Profile(Base, Timestamped):
    __tablename__ = "profiles"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    email: Mapped[str] = mapped_column(String, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String, default="")
    password_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    timezone: Mapped[str] = mapped_column(String, default="Asia/Kolkata")


class AuthRateLimit(Base):
    __tablename__ = "auth_rate_limits"
    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    request_count: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Case(Base, Timestamped):
    __tablename__ = "cases"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    code: Mapped[str] = mapped_column(String, unique=True, index=True)
    user_id: Mapped[str] = mapped_column(String, index=True)
    title: Mapped[str] = mapped_column(String)
    complaint_type: Mapped[str] = mapped_column(String)
    product: Mapped[str] = mapped_column(String)
    seller: Mapped[str] = mapped_column(String, default="")
    purchase_date: Mapped[str | None] = mapped_column(String, nullable=True)
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    description: Mapped[str] = mapped_column(Text)
    desired_outcome: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String, default="CASE_CREATED")
    previous_status: Mapped[str | None] = mapped_column(String, nullable=True)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    serial_number: Mapped[str | None] = mapped_column(String, nullable=True)
    readiness: Mapped[int] = mapped_column(Integer, default=0)
    plan_version: Mapped[int] = mapped_column(Integer, default=0)
    plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    documents = relationship("Document", cascade="all, delete-orphan", order_by="Document.created_at")
    audit_logs = relationship("AuditLog", cascade="all, delete-orphan", order_by="AuditLog.created_at")


class Document(Base, Timestamped):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String)
    mime_type: Mapped[str] = mapped_column(String)
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String, default="")
    doc_type: Mapped[str] = mapped_column(String, default="other")
    storage_path: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="uploaded")
    scan_status: Mapped[str] = mapped_column(String, default="pending", index=True)
    scan_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scan_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    extraction_method: Mapped[str | None] = mapped_column(String, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    pages_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    quality: Mapped[float | None] = mapped_column(Float, nullable=True)


class Evidence(Base, Timestamped):
    __tablename__ = "evidence"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    field_name: Mapped[str] = mapped_column(String, default="general")
    source_filename: Mapped[str] = mapped_column(String, default="")
    text: Mapped[str] = mapped_column(Text)
    value: Mapped[str | None] = mapped_column(String, nullable=True)
    category: Mapped[str] = mapped_column(String)
    origin: Mapped[str] = mapped_column(String, default="extracted")
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    verification: Mapped[str] = mapped_column(String, default="unverified")
    user_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class PolicyClause(Base, Timestamped):
    __tablename__ = "policy_clauses"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    source_filename: Mapped[str] = mapped_column(String, default="")
    clause_ref: Mapped[str] = mapped_column(String, default="")
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String, default="coverage")
    relevance: Mapped[str] = mapped_column(Text, default="")
    uncertainty: Mapped[str] = mapped_column(Text, default="")
    supports_claim: Mapped[str] = mapped_column(String, default="uncertain")


class CaseQuestion(Base, Timestamped):
    __tablename__ = "case_questions"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    question_key: Mapped[str] = mapped_column(String, default="")
    question: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text, default="")
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String, default="open")


class Contradiction(Base, Timestamped):
    __tablename__ = "contradictions"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    topic: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(Text)
    source_a: Mapped[str] = mapped_column(String)
    value_a: Mapped[str] = mapped_column(Text)
    source_b: Mapped[str] = mapped_column(String)
    value_b: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String, default="open")
    chosen_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class PlanVersion(Base, Timestamped):
    __tablename__ = "plan_versions"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    trigger_event: Mapped[str] = mapped_column(String, default="initial")
    reason_for_change: Mapped[str] = mapped_column(Text, default="")
    plan_data: Mapped[dict] = mapped_column(JSON)
    diff_summary: Mapped[list] = mapped_column(JSON, default=list)


class AgentRun(Base, Timestamped):
    __tablename__ = "agent_runs"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String, index=True)
    trigger_event: Mapped[str] = mapped_column(String, default="manual_run")
    status: Mapped[str] = mapped_column(String, default="queued")
    mode: Mapped[str] = mapped_column(String, default="live")
    tool_calls_count: Mapped[int] = mapped_column(Integer, default=0)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)
    tools_executed: Mapped[list] = mapped_column(JSON, default=list)
    summary: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentTask(Base, Timestamped):
    __tablename__ = "agent_tasks"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("agent_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    tool: Mapped[str] = mapped_column(String)
    permission_tier: Mapped[str] = mapped_column(String, default="READ_ONLY")
    rationale: Mapped[str] = mapped_column(Text, default="")
    input_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    output_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String, default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class Action(Base, Timestamped):
    __tablename__ = "actions"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String)
    subject: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[str] = mapped_column(Text, default="")
    permission_tier: Mapped[str] = mapped_column(String, default="PREPARATORY")
    recipient: Mapped[str] = mapped_column(String, default="")
    channel: Mapped[str] = mapped_column(String, default="guided_manual")
    payload_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    payload_hash: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String, nullable=True, unique=True)
    attachment_versions: Mapped[list[dict[str, str] | str]] = mapped_column(JSON, default=list)
    approval_status: Mapped[str] = mapped_column(String, default="draft")
    execution_status: Mapped[str] = mapped_column(String, default="not_executed")
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_ref: Mapped[str | None] = mapped_column(String, nullable=True)


class Approval(Base, Timestamped):
    __tablename__ = "approvals"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(String, index=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    action_id: Mapped[str] = mapped_column(ForeignKey("actions.id", ondelete="CASCADE"), index=True)
    payload_hash: Mapped[str] = mapped_column(String, index=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    attachment_versions: Mapped[list[dict[str, str] | str]] = mapped_column(JSON, default=list)
    idempotency_key: Mapped[str] = mapped_column(String, unique=True)
    status: Mapped[str] = mapped_column(String, default="pending")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class ComplaintSubmission(Base, Timestamped):
    __tablename__ = "complaint_submissions"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    action_id: Mapped[str | None] = mapped_column(ForeignKey("actions.id", ondelete="SET NULL"), nullable=True)
    channel: Mapped[str] = mapped_column(String)
    mode: Mapped[str] = mapped_column(String, default="guided_manual")
    recipient: Mapped[str] = mapped_column(String, default="")
    reference_number: Mapped[str] = mapped_column(String, default="")
    status: Mapped[str] = mapped_column(String, default="submitted")
    notes: Mapped[str] = mapped_column(Text, default="")
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ComplaintResponse(Base, Timestamped):
    __tablename__ = "complaint_responses"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    sender: Mapped[str] = mapped_column(String)
    channel: Mapped[str] = mapped_column(String, default="email")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    raw_text: Mapped[str] = mapped_column(Text)
    sentiment: Mapped[str] = mapped_column(String, default="neutral")
    outcome_detected: Mapped[str] = mapped_column(String, default="unclear")
    analysis_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class FollowupJob(Base, Timestamped):
    __tablename__ = "followup_jobs"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String, index=True)
    title: Mapped[str] = mapped_column(String)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    timezone: Mapped[str] = mapped_column(String, default="Asia/Kolkata")
    deadline_kind: Mapped[str] = mapped_column(String, default="user_configured_reminder")
    status: Mapped[str] = mapped_column(String, default="scheduled", index=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=3)
    idempotency_key: Mapped[str] = mapped_column(String, unique=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Notification(Base, Timestamped):
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(String, index=True)
    case_id: Mapped[str | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String, default="reminder")
    title: Mapped[str] = mapped_column(String)
    message: Mapped[str] = mapped_column(Text)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    data: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class ReadinessScore(Base, Timestamped):
    __tablename__ = "readiness_scores"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    overall: Mapped[int] = mapped_column(Integer)
    components: Mapped[dict] = mapped_column(JSON)
    recommendations: Mapped[list] = mapped_column(JSON, default=list)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String)
    message: Mapped[str] = mapped_column(Text)
    data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
