from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # App
    app_env: str = "development"
    app_debug: bool = False
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    # Database
    database_url: str = "postgresql+asyncpg://fivo:fivo@localhost:5432/fivo"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Auth
    jwt_secret_key: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 15
    jwt_refresh_token_expire_days: int = 30

    # Google OAuth (optional — `/auth/google` returns 503 if unset)
    google_client_id: str = ""

    # AI
    anthropic_api_key: str = ""
    # Groq (free tier — used for chat completions + whisper STT, OpenAI-compatible API)
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_chat_model: str = "llama-3.3-70b-versatile"
    groq_whisper_model: str = "whisper-large-v3-turbo"
    # xAI Grok (reserved for voice transcription path)
    xai_api_key: str = ""
    xai_base_url: str = "https://api.x.ai/v1"
    voyage_api_key: str = ""
    voyage_model: str = "voyage-finance-2"

    # Storage
    # Region: "us-east-1" for MinIO local; "auto" for Cloudflare R2.
    s3_endpoint_url: str = "http://localhost:9000"
    s3_public_url: str = ""  # if empty, falls back to s3_endpoint_url
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket_name: str = "fivo-uploads"
    s3_region_name: str = "us-east-1"

    # CORS
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:8081"]

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"


settings = Settings()
