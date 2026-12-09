import hashlib
import hmac
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request
from sqlalchemy import case, delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..config import settings
from ..db import insert_on_conflict
from ..models import AuthRateLimit

log = logging.getLogger("claimpilot.auth.rate_limit")


@dataclass(frozen=True)
class RateLimitPolicy:
    max_requests: int
    window_seconds: int


AUTH_RATE_LIMITS = {
    "login": {
        "email": RateLimitPolicy(max_requests=5, window_seconds=15 * 60),
        "ip": RateLimitPolicy(max_requests=60, window_seconds=15 * 60),
    },
    "register": {
        "email": RateLimitPolicy(max_requests=3, window_seconds=60 * 60),
        "ip": RateLimitPolicy(max_requests=20, window_seconds=60 * 60),
    },
}


def _key_hash(action: str, dimension: str, identity: str) -> str:
    value = f"{action}\0{dimension}\0{identity}".encode("utf-8")
    return hmac.new(settings.auth_secret.encode("utf-8"), value, hashlib.sha256).hexdigest()


def enforce_auth_rate_limit(action: str, email: str, request: Request, db: Session) -> None:
    policies = AUTH_RATE_LIMITS.get(action)
    if policies is None:
        raise ValueError(f"Unknown authentication rate-limit action: {action}")

    client_ip = request.client.host if request.client else "unknown"
    identities = {"email": email, "ip": client_ip}
    retry_after = 0

    try:
        now = db.scalar(select(func.current_timestamp()))
        if not isinstance(now, datetime):
            raise RuntimeError("The database did not return its current time.")
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)

        db.execute(delete(AuthRateLimit).where(AuthRateLimit.expires_at <= now))
        insert = insert_on_conflict(db)
        for dimension, policy in policies.items():
            key_hash = _key_hash(action, dimension, identities[dimension])
            expires_at = now + timedelta(seconds=policy.window_seconds)
            expired = AuthRateLimit.expires_at <= now
            statement = insert(AuthRateLimit).values(
                key_hash=key_hash,
                request_count=1,
                expires_at=expires_at,
            )
            statement = statement.on_conflict_do_update(
                index_elements=[AuthRateLimit.key_hash],
                set_={
                    "request_count": case(
                        (expired, 1),
                        else_=AuthRateLimit.request_count + 1,
                    ),
                    "expires_at": case(
                        (expired, expires_at),
                        else_=AuthRateLimit.expires_at,
                    ),
                },
            )
            db.execute(statement)
            count, bucket_expires_at = db.execute(
                select(AuthRateLimit.request_count, AuthRateLimit.expires_at).where(
                    AuthRateLimit.key_hash == key_hash
                )
            ).one()
            if count > policy.max_requests:
                if bucket_expires_at.tzinfo is None:
                    bucket_expires_at = bucket_expires_at.replace(tzinfo=timezone.utc)
                retry_after = max(
                    retry_after,
                    math.ceil((bucket_expires_at - now).total_seconds()),
                )

        db.commit()
    except (NotImplementedError, SQLAlchemyError) as exc:
        db.rollback()
        if isinstance(exc, SQLAlchemyError):
            log.exception("Authentication rate-limit storage failed")
        raise HTTPException(
            status_code=503,
            detail="Authentication is temporarily unavailable.",
        ) from exc

    if retry_after:
        raise HTTPException(
            status_code=429,
            detail="Too many authentication attempts. Try again later.",
            headers={"Retry-After": str(max(1, retry_after))},
        )
