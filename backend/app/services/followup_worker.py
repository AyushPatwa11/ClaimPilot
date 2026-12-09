import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Action, AuditLog, Case, FollowupJob, Notification

log = logging.getLogger("claimpilot.worker")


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


def process_due_followup_jobs(db: Session, now: datetime | None = None) -> int:
    """Process all due persistent follow-up jobs. Survives backend restarts."""
    current = now or datetime.now(timezone.utc)
    jobs = db.scalars(
        select(FollowupJob).where(FollowupJob.status.in_(["scheduled", "retrying"]))
    ).all()

    processed = 0
    for job in jobs:
        due_time = _as_utc(job.next_retry_at if job.status == "retrying" and job.next_retry_at else job.scheduled_for)
        if due_time > current:
            continue

        try:
            case = db.get(Case, job.case_id)
            if not case:
                job.status = "cancelled"
                continue

            # Create notification
            notif = Notification(
                user_id=job.user_id,
                case_id=case.id,
                kind="followup_due",
                title=f"Follow-up Due: {case.code}",
                message=f"Reminder '{job.title}' is due. A follow-up draft is ready for your review and approval.",
                data={"job_id": job.id, "deadline_kind": job.deadline_kind},
            )
            db.add(notif)

            # Prepare a follow-up draft Action (requires separate explicit approval to send)
            draft_content = (
                f"Subject: Follow-up on {case.product} ({case.code})\n\n"
                f"Dear {case.seller or 'Support Team'},\n\n"
                f"This is a follow-up regarding my complaint ({case.code}) for {case.product}. "
                f"Please provide an update on my requested outcome ({case.desired_outcome or 'Resolution'})."
            )
            draft = Action(
                case_id=case.id,
                kind="followup_message",
                title=f"Follow-up Draft ({job.title})",
                content=draft_content,
                permission_tier="PREPARATORY",
                approval_status="draft",
                execution_status="not_executed",
                idempotency_key=f"act_fup_{job.id}",
            )
            db.add(draft)

            job.status = "due"
            job.completed_at = current
            db.add(
                AuditLog(
                    case_id=case.id,
                    event_type="followup_due",
                    message=f"Follow-up reminder '{job.title}' became due; notification & draft prepared.",
                    data={"job_id": job.id},
                )
            )
            processed += 1
        except Exception as exc:
            log.exception("Followup job %s failed", job.id)
            job.retry_count += 1
            job.last_error = str(exc)
            if job.retry_count >= job.max_retries:
                job.status = "failed"
            else:
                job.status = "retrying"
                job.next_retry_at = current + timedelta(minutes=2 * job.retry_count)

    db.flush()
    return processed
