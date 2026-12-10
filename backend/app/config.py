import base64
import binascii
import math
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PRODUCTION_FRONTEND_ORIGIN = "https://frontend-wheat-three-9uzn8ad5cx.vercel.app"
AUTH_SECRET_MIN_ENCODED_LENGTH = 43


def has_strong_production_auth_secret(secret: str) -> bool:
    if (
        len(secret) < AUTH_SECRET_MIN_ENCODED_LENGTH
        or len(secret) > 128
        or not re.fullmatch(r"[A-Za-z0-9_-]+", secret)
    ):
        return False
    if any(
        len(secret) % period == 0 and secret == secret[:period] * (len(secret) // period)
        for period in range(1, len(secret) // 2 + 1)
    ):
        return False

    try:
        secret_bytes = base64.urlsafe_b64decode(secret + "=" * (-len(secret) % 4))
    except (ValueError, binascii.Error):
        return False

    if len(secret_bytes) < 32 or len(set(secret_bytes)) < 20:
        return False

    frequencies = [secret_bytes.count(value) for value in set(secret_bytes)]
    entropy = -sum(
        (frequency / len(secret_bytes)) * math.log2(frequency / len(secret_bytes))
        for frequency in frequencies
    )
    return entropy >= 4.25


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,
    )

    app_env: str = "development"
    database_url: str = "sqlite:///./claimpilot.db"
    gemini_api_key: str = ""
    supabase_url: str = ""
    supabase_service_key: str = ""
    supabase_bucket: str = "claimpilot-docs"
    storage_backend: Literal["local", "supabase"] = "local"
    storage_request_timeout_seconds: float = Field(default=30.0, gt=0, le=60)
    upload_dir: str = "./storage"
    max_upload_bytes: int = 10 * 1024 * 1024
    auth_secret: str = "dev-claimpilot-secret-change-in-production"
    allow_demo_header: bool = False
    forwarded_allow_ips: str = ""
    approval_expiry_hours: int = 24
    max_agent_tool_calls: int = 16
    max_agent_tokens: int = 60000
    email_provider_configured: bool = False
    cors_origins: str = "http://localhost:5173"
    malware_scanner_host: str = ""
    malware_scanner_port: int = Field(default=3310, ge=1, le=65535)
    malware_scanner_timeout_seconds: float = Field(default=10.0, gt=0, le=60)

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        if self.app_env.strip().lower() == "production":
            if self.allow_demo_header:
                raise ValueError("Demo-header authentication must be disabled in production.")
            if not self.database_url.strip().lower().startswith(
                ("postgres://", "postgresql://", "postgresql+psycopg2://")
            ):
                raise ValueError("Production requires a shared PostgreSQL database for authentication rate limits.")
            trusted_proxies = [ip.strip() for ip in self.forwarded_allow_ips.split(",") if ip.strip()]
            if not trusted_proxies or "*" in trusted_proxies:
                raise ValueError("Production requires an explicit FORWARDED_ALLOW_IPS proxy allowlist.")
            if (
                self.auth_secret == "dev-claimpilot-secret-change-in-production"
                or self.auth_secret == "change-me-in-production"
                or not has_strong_production_auth_secret(self.auth_secret)
            ):
                raise ValueError(
                    "Production requires a generated URL-safe authentication secret representing at least 32 random bytes."
                )
            if not self.origins or "*" in self.origins:
                raise ValueError("Production requires explicit trusted CORS origins; wildcard origins are not allowed.")
            if any(not origin.startswith("https://") for origin in self.origins):
                raise ValueError("Production CORS origins must use HTTPS.")
            if PRODUCTION_FRONTEND_ORIGIN not in self.origins:
                raise ValueError("Production CORS origins must include the configured Vercel frontend origin.")
            if not self.malware_scanner_host.strip():
                raise ValueError("Production requires a configured private malware scanner endpoint.")
            storage_url = urlsplit(self.supabase_url.strip())
            if (
                self.storage_backend != "supabase"
                or storage_url.scheme != "https"
                or not storage_url.netloc
                or not self.supabase_service_key.strip()
                or not self.supabase_bucket.strip()
            ):
                raise ValueError("Production requires configured Supabase object storage; local storage is not durable.")
        return self

    @property
    def origins(self) -> list[str]:
        origins = [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]
        if "*" in origins:
            raise ValueError("Wildcard CORS origins are not allowed.")
        return origins


settings = Settings()
