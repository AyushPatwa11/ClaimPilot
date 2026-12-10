import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from ..models import Action, AuditLog, Case, FollowupJob, Notification

log = logging.getLogger("claimpilot.worker")
CLAIM_LEASE = timedelta(minutes=5)
CLAIM_BATCH_SIZE = 100


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def schedule_followup_job(
    db: Session,
    case: Case,
    user_id: str,
    title: str,
    scheduled_for: datetime,
    tz_name: str = "Asia/Kolkata",
    deadline_kind: str = "user_configured_reminder",
) -> FollowupJob:
    job = FollowupJob(
        case_id=case.id,
        user_id=user_id,
        title=title.strip(),
        scheduled_for=_as_utc(scheduled_for),
        timezone=tz_name or "Asia/Kolkata",
        deadline_kind=deadline_kind,
        status="scheduled",
        idempotency_key=f"fup_{uuid.uuid4().hex}",
    )
    db.add(job)
    db.add(
        AuditLog(
            case_id=case.id,
            event_type="followup_scheduled",
            message=f"Scheduled {deadline_kind}: '{job.title}' for {job.scheduled_for.isoformat()}",
            data={"job_id": job.id, "deadline_kind": deadline_kind},
        )
    )
    db.flush()
    return job


def _claim_due_jobs(
    db: Session,
    current: datetime,
    case_id: str | None = None,
    user_id: str | None = None,
) -> list[str]:
    if (case_id is None) != (user_id is None):
        raise ValueError("Case-scoped follow-up processing requires both case_id and user_id.")

    due = or_(
        and_(FollowupJob.status == "scheduled", FollowupJob.scheduled_for <= current),
        and_(
            FollowupJob.status == "retrying",
            FollowupJob.next_retry_at.is_not(None),
            FollowupJob.next_retry_at <= current,
        ),
        and_(
            FollowupJob.status == "processing",
            FollowupJob.claimed_at.is_not(None),
            FollowupJob.claimed_at <= current - CLAIM_LEASE,
        ),
    )
    query = select(FollowupJob).where(due)
    if case_id is not None and user_id is not None:
        query = query.where(
            FollowupJob.case_id == case_id,
            FollowupJob.user_id == user_id,
            FollowupJob.case_id.in_(select(Case.id).where(Case.user_id == user_id)),
        )
    candidates = db.scalars(
        query.order_by(FollowupJob.scheduled_for, FollowupJob.id)
        .limit(CLAIM_BATCH_SIZE)
        .with_for_update(skip_locked=True)
    ).all()

    claimed_ids: list[str] = []
    for job in candidates:
        claim_filter = [FollowupJob.id == job.id, FollowupJob.status == job.status]
        if job.status == "processing":
            claim_filter.extend(
                [
                    FollowupJob.claimed_at.is_not(None),
                    FollowupJob.claimed_at <= current - CLAIM_LEASE,
                ]
            )
        elif job.status == "scheduled":
            claim_filter.append(FollowupJob.scheduled_for <= current)
        else:
            claim_filter.extend(
                [
                    FollowupJob.next_retry_at.is_not(None),
                    FollowupJob.next_retry_at <= current,
                ]
            )

        claimed_id = db.scalar(
            update(FollowupJob)
            .where(*claim_filter)
            .values(status="processing", claimed_at=current)
            .execution_options(synchronize_session=False)
            .returning(FollowupJob.id)
        )
        if claimed_id is not None:
            claimed_ids.append(claimed_id)
    db.commit()
    return claimed_ids


def _process_due_followups(
    db: Session,
    current: datetime,
    case_id: str | None = None,
    user_id: str | None = None,
) -> int:
    claimed_ids = _claim_due_jobs(db, current, case_id, user_id)
    processed = 0

    for job_id in claimed_ids:
        job = db.get(FollowupJob, job_id)
        if not job or job.status != "processing":
            continue
        try:
            case = db.get(Case, job.case_id)
            if not case:
                job.status = "cancelled"
                job.claimed_at = None
                db.commit()
                continue

            db.add(
                Notification(
                    user_id=job.user_id,
                    case_id=case.id,
                    kind="followup_due",
                    title=f"Follow-up Due: {case.code}",
                    message=f"Reminder '{job.title}' is due. A follow-up draft is ready for your review and approval.",
                    data={"job_id": job.id, "deadline_kind": job.deadline_kind},
                )
            )

            draft_content = (
                f"Subject: Follow-up on {case.product} ({case.code})\n\n"
                f"Dear {case.seller or 'Support Team'},\n\n"
                f"This is a follow-up regarding my complaint ({case.code}) for {case.product}. "
                f"Please provide an update on my requested outcome ({case.desired_outcome or 'Resolution'})."
            )
            db.add(
                Action(
                    case_id=case.id,
                    kind="followup_message",
                    title=f"Follow-up Draft ({job.title})",
                    content=draft_content,
                    permission_tier="PREPARATORY",
                    approval_status="draft",
                    execution_status="not_executed",
                    idempotency_key=f"act_fup_{job.id}",
                )
            )
            job.status = "due"
            job.completed_at = current
            job.claimed_at = None
            db.add(
                AuditLog(
                    case_id=case.id,
                    event_type="followup_due",
                    message=f"Follow-up reminder '{job.title}' became due; notification & draft prepared.",
                    data={"job_id": job.id},
                )
            )
            db.commit()
            processed += 1
        except Exception as exc:
            db.rollback()
            log.exception("Followup job %s failed", job_id)
            job = db.get(FollowupJob, job_id)
            if not job:
                continue
            job.retry_count += 1
            job.last_error = str(exc)
            job.claimed_at = None
            if job.retry_count >= job.max_retries:
                job.status = "failed"
            else:
                job.status = "retrying"
                job.next_retry_at = current + timedelta(minutes=2 * job.retry_count)
            db.commit()
            processed += 1
    return processed


def process_due_followup_jobs(db: Session, now: datetime | None = None) -> int:
    """Claim and process due jobs for the trusted scheduled background worker."""
    return _process_due_followups(db, now or datetime.now(timezone.utc))


def process_due_followups_for_case(
    db: Session,
    case_id: str,
    user_id: str,
    now: datetime | None = None,
) -> int:
    """Process only due jobs belonging to an explicitly authorized case and user."""
    return _process_due_followups(db, now or datetime.now(timezone.utc), case_id, user_id)
