import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import Profile


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return base64.b64encode(salt + dk).decode("ascii")


def verify_password(password: str, stored: str) -> bool:
    try:
        raw = base64.b64decode(stored.encode("ascii"))
        salt, dk = raw[:16], raw[16:]
        check = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
        return hmac.compare_digest(dk, check)
    except Exception:
        return False


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64url(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode((s + pad).encode("ascii"))


def create_access_token(user_id: str, email: str = "", ttl_seconds: int = 86400) -> str:
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64url(
        json.dumps({"sub": user_id, "email": email, "exp": int(time.time()) + ttl_seconds}).encode()
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = _b64url(hmac.new(settings.auth_secret.encode("utf-8"), signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Malformed token")
        header_b, payload_b, sig_b = parts
        signing_input = f"{header_b}.{payload_b}".encode("ascii")
        expected = _b64url(
            hmac.new(settings.auth_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        )
        if not hmac.compare_digest(sig_b, expected):
            raise ValueError("Invalid signature")
        payload = json.loads(_unb64url(payload_b).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expired")
        if not payload.get("sub"):
            raise ValueError("Missing subject")
        return payload
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Invalid authentication token: {exc}") from exc


def ensure_profile(db: Session, user_id: str, email: str = "", full_name: str = "") -> Profile:
    prof = db.get(Profile, user_id)
    if not prof:
        prof = Profile(
            id=user_id,
            email=email or f"{user_id}@claimpilot.local",
            full_name=full_name or user_id,
        )
        db.add(prof)
        db.flush()
    return prof


def get_current_user(
    authorization: str | None = Header(default=None),
    x_user_id: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> str:
    """Authenticate via Bearer token (preferred) or dev X-User-Id header when enabled."""
    if authorization:
        if not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="Authorization header must use Bearer scheme")
        token = authorization.split(" ", 1)[1].strip()
        payload = decode_access_token(token)
        uid = str(payload["sub"])[:64]
        ensure_profile(db, uid, email=str(payload.get("email") or ""))
        return uid

    if settings.allow_demo_header:
        uid = (x_user_id or "demo").strip()[:64] or "demo"
        ensure_profile(db, uid)
        return uid

    raise HTTPException(status_code=401, detail="Authentication required")
