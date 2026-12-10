import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AuditLog, Case
from ..schemas import CaseCreate, CaseOut, EventOut
from ..services.auth import get_current_user

router = APIRouter(prefix="/api/cases", tags=["cases"])


def current_user(user_id: str = Depends(get_current_user)) -> str:
    return user_id


def get_owned_case(db: Session, case_id: str, user_id: str) -> Case:
    case = db.get(Case, case_id)
    if not case or case.user_id != user_id:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


def log(db: Session, case_id: str, event_type: str, message: str, data: dict | None = None):
    db.add(AuditLog(case_id=case_id, event_type=event_type, message=message, data=data))


@router.post("", response_model=CaseOut, status_code=201)
def create_case(body: CaseCreate, db: Session = Depends(get_db), user: str = Depends(current_user)):
    for _ in range(5):
        code = f"CP-{uuid.uuid4().hex[:12].upper()}"
        case = Case(
            code=code,
            user_id=user,
            title=f"{body.product} - {body.complaint_type.replace('_', ' ')}",
            status="CASE_CREATED",
            **body.model_dump(),
        )
        db.add(case)
        try:
            db.flush()
            break
        except IntegrityError:
            db.rollback()
            if db.scalar(select(Case.id).where(Case.code == code)) is None:
                raise
    else:
        raise HTTPException(status_code=503, detail="Could not allocate a unique case code.")

    log(db, case.id, "case_created", f"Case {case.code} created", {"type": body.complaint_type})
    db.commit()
    return case


@router.get("", response_model=list[CaseOut])
def list_cases(db: Session = Depends(get_db), user: str = Depends(current_user)):
    return db.scalars(select(Case).where(Case.user_id == user).order_by(Case.created_at.desc())).all()


@router.get("/{case_id}", response_model=CaseOut)
def get_case(case_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    return get_owned_case(db, case_id, user)


@router.get("/{case_id}/events", response_model=list[EventOut])
def get_events(case_id: str, db: Session = Depends(get_db), user: str = Depends(current_user)):
    get_owned_case(db, case_id, user)
    return db.scalars(
        select(AuditLog).where(AuditLog.case_id == case_id).order_by(AuditLog.created_at)
    ).all()
