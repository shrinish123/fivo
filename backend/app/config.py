from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # `extra="ignore"` is critical: pydantic-settings 2.13.x defaults to
    # `forbid`, so any env var present in .env but not declared here
    # (e.g. GOOGLE_CLIENT_SECRET — used by other services downstream but
    # not by this backend yet) crashes import on those older versions.
    # 2.14+ changed the default to `allow`, but pinning the behavior
    # here makes the contract explicit and survives version drift.
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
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
    # Web-flow OAuth secret. Not used by the current /auth/google path
    # (which validates id_tokens directly), but kept declared so the .env
    # entry has a home for when we add server-side authorization code
    # exchange (Google web SSO follow-up).
    google_client_secret: str = ""

    # Monitoring (Sentry). When `sentry_dsn` is empty the SDK no-ops, so
    # local dev / tests work offline without polluting the prod project.
    # `sentry_environment` is what shows up in the Sentry UI as the env
    # tag — keeps prod / preview / dev errors visually separated.
    sentry_dsn: str = ""
    sentry_environment: str = "development"
    # 1.0 = trace every request, 0.0 = no traces. Tuned per-environment
    # since traces count against the same free-tier quota as errors.
    sentry_traces_sample_rate: float = 0.1

    # AI
    anthropic_api_key: str = ""
    # Groq (free tier — used for chat completions + whisper STT, OpenAI-compatible API)
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_chat_model: str = "openai/gpt-oss-120b"
    # Short user-facing replies after the planning round — speed over depth.
    groq_reply_model: str = "openai/gpt-oss-20b"
    groq_whisper_model: str = "whisper-large-v3-turbo"
    # Multimodal model used for receipt / bill image parsing. Llama 4 Scout
    # is the cheapest Groq vision option as of 2026 (~$0.11/M input tokens).
    groq_vision_model: str = "meta-llama/llama-4-scout-17b-16e-instruct"
    # xAI Grok (reserved for voice transcription path)
    xai_api_key: str = ""
    xai_base_url: str = "https://api.x.ai/v1"
    voyage_api_key: str = ""
    voyage_model: str = "voyage-finance-2"
    # More model providers, used through the model gateway (app/gateway).
    gemini_api_key: str = ""
    cloudflare_api_token: str = ""
    cloudflare_account_id: str = ""

    # Model gateway. Off: every call site uses its old direct Groq client.
    # On: calls go through the gateway's routes, with failover between
    # providers and one llm_calls row per attempt.
    gateway_enabled: bool = False
    # "redis" (shared across processes, falls back to memory) or "memory".
    gateway_state: str = "redis"
    gateway_ledger_enabled: bool = True
    # True once real customers are on: skips providers whose free tier
    # may log or train on inputs (catalogue data_use != customer_safe).
    gateway_customer_safe_only: bool = False
    # Admin endpoints (/admin/gateway). Empty -> they answer 404.
    admin_token: str = ""

    # Bolna (voice-call agent). Empty api key/agent id → dialing is disabled
    # and the scheduler no-ops; the tool endpoints still work for testing.
    bolna_api_key: str = ""
    bolna_api_base: str = "https://api.bolna.ai"
    bolna_agent_id: str = ""
    # Shared secret Bolna sends on every tool call (`api_token` in the
    # custom-function config) and on the post-call webhook (`?token=`).
    # Empty → the endpoints refuse all requests.
    bolna_tool_token: str = ""
    # Off by default so local dev / tests never place real calls.
    daily_call_scheduler_enabled: bool = False

    # "Try Fivo" demo accounts (demo_service). The caps keep a public demo
    # from running up Bolna minutes or filling the database.
    demo_enabled: bool = True
    demo_ttl_hours: int = 24
    demo_accounts_per_hour: int = 60
    demo_web_calls_per_account: int = 3
    demo_web_calls_per_day: int = 50
    # The lender side (early-warning board, "See the lender board", the
    # 40-borrower demo branch and its consent request to demo users) is
    # parked while Fivo is a personal-finance app. Code stays; flip to bring
    # it back.
    lender_demo_enabled: bool = False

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
