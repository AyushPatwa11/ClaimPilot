from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./claimpilot.db"
    gemini_api_key: str = ""
    supabase_url: str = ""
    supabase_service_key: str = ""
    supabase_bucket: str = "claimpilot-docs"
    upload_dir: str = "./storage"
    max_upload_bytes: int = 10 * 1024 * 1024
    auth_secret: str = "dev-claimpilot-secret-change-in-production"
    allow_demo_header: bool = True
    approval_expiry_hours: int = 24
    max_agent_tool_calls: int = 16
    max_agent_tokens: int = 60000
    email_provider_configured: bool = False
    cors_origins: str = "http://localhost:5173"

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
