import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..db import get_db, insert_on_conflict
from ..models import Profile
from ..services.auth import (
    create_access_token,
    get_current_user,
    hash_password,
    needs_password_rehash,
    verify_password,
)
from ..services.rate_limit import enforce_auth_rate_limit

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterBody(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=12, max_length=200)
    full_name: str = Field(default="", max_length=200)


class LoginBody(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


@router.post("/register", status_code=202)
def register(body: RegisterBody, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    enforce_auth_rate_limit("register", email, request, db)
    password_hash = hash_password(body.password)
    try:
        insert = insert_on_conflict(db)
        db.execute(
            insert(Profile)
            .values(
                id=str(uuid.uuid4()),
                email=email,
                full_name=body.full_name.strip() or email.split("@")[0],
                password_hash=password_hash,
            )
            .on_conflict_do_nothing(index_elements=[Profile.email])
        )
        db.commit()
    except NotImplementedError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Authentication is temporarily unavailable.",
        ) from exc
    except SQLAlchemyError:
        db.rollback()
        raise
    return {"detail": "Request received. If this address can be registered, you can now sign in."}


@router.post("/login")
def login(body: LoginBody, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    enforce_auth_rate_limit("login", email, request, db)
    prof = db.scalar(select(Profile).where(Profile.email == email))
    if not prof or not prof.password_hash:
        hash_password(body.password)
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not verify_password(body.password, prof.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if needs_password_rehash(prof.password_hash):
        prof.password_hash = hash_password(body.password)
        db.commit()
    token = create_access_token(prof.id, prof.email)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": prof.id, "email": prof.email, "full_name": prof.full_name},
    }


@router.get("/me")
def me(user_id: str = Depends(get_current_user), db: Session = Depends(get_db)):
    prof = db.get(Profile, user_id)
    if not prof:
        raise HTTPException(status_code=404, detail="Profile not found")
    return {"id": prof.id, "email": prof.email, "full_name": prof.full_name, "timezone": prof.timezone}
