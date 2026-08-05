"""Application settings loaded from environment."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    google_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"

    supabase_db_url: str = ""
    supabase_url: str = ""
    supabase_service_role_key: str = ""

    # Optional S3-compatible credentials (unused when service-role REST storage is configured)
    supabase_s3_endpoint: str = ""
    supabase_s3_region: str = "eu-west-3"
    supabase_s3_access_key: str = ""
    supabase_s3_secret_key: str = ""
    supabase_storage_bucket: str = "spec-pdfs"

    worker_concurrency: int = 3
    worker_max_attempts: int = 3
    worker_visibility_timeout_seconds: int = 120
    worker_heartbeat_interval_seconds: int = 40
    worker_poll_interval_seconds: float = 1.0

    max_upload_size_bytes: int = 104_857_600  # 100 MB
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    log_level: str = "INFO"
    queue_name: str = "document_processing"

    # Agentic Gemini extraction
    extraction_max_tool_calls: int = 6
    extraction_min_text_chars: int = 200

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def storage_api_base(self) -> str:
        if not self.supabase_url:
            raise RuntimeError("SUPABASE_URL is required for Storage REST access")
        return self.supabase_url.rstrip("/") + "/storage/v1"


@lru_cache
def get_settings() -> Settings:
    return Settings()
