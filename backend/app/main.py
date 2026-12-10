import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models  # noqa: F401  (register tables)
from .config import settings
from .db import Base, SessionLocal, engine, get_db
from .middleware import MULTIPART_OVERHEAD_BYTES, UploadRequestBodyLimitMiddleware
from .routers import auth, cases, documents, workflow
from .services.auth import ensure_profile, get_current_user
from .services.followup_worker import process_due_followup_jobs

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("claimpilot")


async def _followup_loop():
    while True:
        try:
            with SessionLocal() as db:
                processed = process_due_followup_jobs(db)
                if processed:
                    log.info("Processed %d due follow-up job(s)", processed)
        except Exception:
            log.exception("Follow-up worker loop error")
        await asyncio.sleep(15)


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    if settings.app_env.strip().lower() != "production":
        with SessionLocal() as db:
            ensure_profile(db, "demo", email="demo@claimpilot.local", full_name="Demo Consumer")
            count = db.scalar(select(func.count()).select_from(models.Case)) or 0
            if count == 0:
                demo = models.Case(
                    code="CP-001",
                    user_id="demo",
                    title="Poco M4 Pro 5G - warranty",
                    complaint_type="warranty",
                    product="Poco M4 Pro 5G",
                    seller="Xiaomi",
                    purchase_date="2026-11-29",
                    amount=12200.0,
                    description="Battery problem: phone battery drains rapidly and shuts down unexpectedly. Seeking new same-model replacement.",
                    desired_outcome="New same-model replacement",
                    status="CASE_CREATED",
                )
                db.add(demo)
                db.flush()
                db.add(
                    models.AuditLog(
                        case_id=demo.id,
                        event_type="case_created",
                        message="Synthetic demo case CP-001 initialized for Poco M4 Pro 5G",
                        data={"type": "warranty", "synthetic": True},
                    )
                )
            db.commit()

    worker_task = asyncio.create_task(_followup_loop())
    try:
        yield
    finally:
        worker_task.cancel()


app = FastAPI(title="ClaimPilot API", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    UploadRequestBodyLimitMiddleware,
    max_body_bytes=settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES,
)


def install_cors_middleware(application: FastAPI, origins: list[str] | None = None) -> None:
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins if origins is None else origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        allow_credentials=False,
    )


install_cors_middleware(app)
app.include_router(auth.router)
app.include_router(cases.router)
app.include_router(documents.router)
app.include_router(workflow.router)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "gemini_configured": bool(settings.gemini_api_key),
        "email_provider_configured": settings.email_provider_configured,
    }


@app.get("/api/notifications")
def list_notifications(user_id: str = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(models.Notification)
        .where(models.Notification.user_id == user_id)
        .order_by(models.Notification.created_at.desc())
    ).all()
    return [
        {
            "id": n.id,
            "case_id": n.case_id,
            "kind": n.kind,
            "title": n.title,
            "message": n.message,
            "read": n.read,
            "created_at": n.created_at,
        }
        for n in rows
    ]


@app.post("/api/notifications/{notif_id}/read")
def mark_notification_read(
    notif_id: str, user_id: str = Depends(get_current_user), db: Session = Depends(get_db)
):
    n = db.get(models.Notification, notif_id)
    if not n or n.user_id != user_id:
        raise HTTPException(status_code=404, detail="Notification not found")
    n.read = True
    db.commit()
    return {"id": n.id, "read": True}


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):
    log.exception("Unhandled error")
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})
