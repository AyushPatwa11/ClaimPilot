from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    @model_validator(mode="after")
    def validate_production_auth(self) -> "Settings":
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
                or len(self.auth_secret.encode("utf-8")) < 32
            ):
                raise ValueError("Production requires an externally supplied strong authentication secret.")
        return self

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
