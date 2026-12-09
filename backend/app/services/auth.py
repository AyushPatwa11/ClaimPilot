import base64
import hashlib
import hmac
import time
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import Profile

_password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1, hash_len=32, salt_len=16)
_LEGACY_PBKDF2_ITERATIONS = 100_000
_LEGACY_SALT_BYTES = 16
_LEGACY_DIGEST_BYTES = 32
_MAX_ACCESS_TOKEN_TTL_SECONDS = 24 * 60 * 60
_TOKEN_LEEWAY_SECONDS = 0


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, stored: str) -> bool:
    if stored.startswith("$argon2id$"):
        try:
            return _password_hasher.verify(stored, password)
        except (VerifyMismatchError, InvalidHashError, VerificationError, UnicodeEncodeError):
            return False

    try:
        raw = base64.b64decode(stored.encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError):
        return False
    if len(raw) != _LEGACY_SALT_BYTES + _LEGACY_DIGEST_BYTES:
        return False
    salt, expected = raw[:_LEGACY_SALT_BYTES], raw[_LEGACY_SALT_BYTES:]
    try:
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, _LEGACY_PBKDF2_ITERATIONS
        )
    except UnicodeEncodeError:
        return False
    return hmac.compare_digest(expected, actual)


def needs_password_rehash(stored: str) -> bool:
    if not stored.startswith("$argon2id$"):
        return True
    try:
        return _password_hasher.check_needs_rehash(stored)
    except InvalidHashError:
        return False


def create_access_token(user_id: str, email: str = "", ttl_seconds: int = 86400) -> str:
    if not isinstance(user_id, str) or not user_id.strip() or len(user_id) > 64:
        raise ValueError("A valid user id is required to create an access token.")
    if not isinstance(email, str):
        raise ValueError("A valid email is required to create an access token.")
    if type(ttl_seconds) is not int or not 0 < ttl_seconds <= _MAX_ACCESS_TOKEN_TTL_SECONDS:
        raise ValueError("Access-token lifetime is outside the permitted range.")
    now = int(time.time())
    return jwt.encode(
        {"sub": user_id, "email": email, "iat": now, "exp": now + ttl_seconds},
        settings.auth_secret,
        algorithm="HS256",
        headers={"typ": "JWT"},
    )


def decode_access_token(token: str) -> dict:
    def invalid_token() -> HTTPException:
        return HTTPException(status_code=401, detail="Invalid authentication token")

    if not isinstance(token, str) or not token:
        raise invalid_token()
    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise invalid_token() from exc
    if set(header) != {"alg", "typ"} or header.get("alg") != "HS256" or header.get("typ") != "JWT":
        raise invalid_token()

    try:
        payload = jwt.decode(
            token,
            settings.auth_secret,
            algorithms=["HS256"],
            options={
                "require": ["sub", "email", "iat", "exp"],
                "verify_iat": True,
                "verify_exp": True,
                "verify_sub": True,
            },
            leeway=_TOKEN_LEEWAY_SECONDS,
        )
    except jwt.InvalidTokenError as exc:
        raise invalid_token() from exc

    now = int(time.time())
    if (
        not isinstance(payload.get("sub"), str)
        or not payload["sub"].strip()
        or len(payload["sub"]) > 64
        or not isinstance(payload.get("email"), str)
        or type(payload.get("iat")) is not int
        or type(payload.get("exp")) is not int
        or payload["exp"] <= payload["iat"]
        or payload["exp"] - payload["iat"] > _MAX_ACCESS_TOKEN_TTL_SECONDS
        or payload["iat"] > now
    ):
        raise invalid_token()
    return payload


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
        parts = authorization.split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise HTTPException(status_code=401, detail="Authorization header must use Bearer scheme")
        payload = decode_access_token(parts[1])
        uid = payload["sub"]
        if not db.get(Profile, uid):
            raise HTTPException(status_code=401, detail="Invalid authentication token")
        return uid

    if settings.allow_demo_header:
        uid = (x_user_id or "demo").strip()[:64] or "demo"
        if db.get(Profile, uid):
            return uid

    raise HTTPException(status_code=401, detail="Authentication required")
