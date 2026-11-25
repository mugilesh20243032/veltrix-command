import os
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional
class Settings(BaseSettings):
    PROJECT_NAME: str = "VELTRIX: AI Operating System for Autonomous Work"
    PRODUCT_NAME: str = "VELTRIX"
    PRODUCT_DISPLAY_NAME: str = "VELTRIX COMMAND"
    PRODUCT_TAGLINE: str = "AI Operating System for Autonomous Work"
    ORGANIZATION_NAME: str = "VELTRIX"
    VERSION: str = "2.0.0"
    API_PREFIX: str = "/api"
    
    # Environment & Host Config
    ENV: str = os.getenv("ENV", "development")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "autonomous_ai_org_secret_key_change_in_production")
    # off = local dev, nobody logs in | optional = a token identifies the user, anonymous allowed (demo) | required = hosted
    AUTH_MODE: str = os.getenv("AUTH_MODE", "off").lower()
    ACCESS_TOKEN_TTL_MINUTES: int = int(os.getenv("ACCESS_TOKEN_TTL_MINUTES", "1440"))
    # Who may create accounts. "false" closes sign-up (existing accounts keep working), e.g. for a private showcase.
    # The autonomous background routines (news, markets, geopolitics, AI releases, system audit every few minutes). They use the same
    # GPU as users and write into shared stores, so they are off unless you turn them on.
    # When the language model does not answer, the client can serve canned stand-in text. That is a test double: it reads like a
    # real reply, so with this off (the default) an agent says plainly that the model did not answer instead.
    ALLOW_CANNED_LLM_FALLBACK: bool = os.getenv("ALLOW_CANNED_LLM_FALLBACK", "false").lower() in {"1", "true", "yes", "on"}
    BACKGROUND_ROUTINES_ENABLED: bool = os.getenv("BACKGROUND_ROUTINES_ENABLED", "false").lower() in {"1", "true", "yes", "on"}
    ALLOW_REGISTRATION: bool = os.getenv("ALLOW_REGISTRATION", "true").lower() not in {"0", "false", "no", "off"}
    # Comma-separated emails that become the platform owner (plan "owner") when they register. Owners may use the admin
    # routes (self-improvement, governance, system telemetry); ordinary accounts may not.
    OWNER_EMAILS: str = os.getenv("OWNER_EMAILS", "")
    # Browser origins allowed to call the API (comma separated). Never "*": credentials are involved.
    CORS_ORIGINS: str = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173")
    
    # Database & Storage Settings (PostgreSQL + pgvector, Redis, Qdrant Vector DB)
    _raw_db: str = os.getenv("DATABASE_URL", "sqlite:///./ai_org.db")
    if not os.path.exists("/.dockerenv") and "@postgres:" in _raw_db:
        _raw_db = _raw_db.replace("@postgres:", "@localhost:")
    DATABASE_URL: str = _raw_db

    _raw_redis: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    if not os.path.exists("/.dockerenv") and "redis://redis:" in _raw_redis:
        _raw_redis = _raw_redis.replace("redis://redis:", "redis://localhost:")
    REDIS_URL: str = _raw_redis

    _raw_qdrant: str = os.getenv("QDRANT_URL", "http://localhost:6333")
    if not os.path.exists("/.dockerenv") and "://qdrant:" in _raw_qdrant:
        _raw_qdrant = _raw_qdrant.replace("://qdrant:", "://localhost:")
    QDRANT_URL: str = _raw_qdrant
    ROUTING_CONFIDENCE_THRESHOLD: float = float(os.getenv("ROUTING_CONFIDENCE_THRESHOLD", "0.60"))
    
    # LLM & GPU Inference Gateway Settings
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "litellm")  # litellm, sglang, ollama, local_gpu
    LITELLM_URL: str = os.getenv("LITELLM_URL", "http://localhost:4000")
    SGLANG_URL: str = os.getenv("SGLANG_URL", "http://localhost:30000")
    OLLAMA_URL: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "Qwen/Qwen2.5-7B-Instruct")
    MODELS_DIR: str = os.getenv("MODELS_DIR", "./models")
    
    # Search Gateway (SearXNG Metasearch Primary)
    SEARXNG_URL: str = os.getenv("SEARXNG_URL", "http://localhost:8080")
    SERPER_API_KEY: Optional[str] = os.getenv("SERPER_API_KEY", "")
    
    # Voice Services (faster-whisper & local TTS)
    VOICE_STT_MODE: str = os.getenv("VOICE_STT_MODE", "local_whisper")  # "browser_webspeech" or "local_whisper"
    STT_MODEL: str = os.getenv("STT_MODEL", "faster-distil-whisper-medium.en")
    STT_DEVICE: str = os.getenv("STT_DEVICE", "cuda")
    STT_COMPUTE_TYPE: str = os.getenv("STT_COMPUTE_TYPE", "float16")
    STT_MODEL_CACHE_DIR: str = os.getenv("STT_MODEL_CACHE_DIR", "./models/stt")
    WHISPER_MODEL: str = os.getenv("WHISPER_MODEL", "faster-distil-whisper-medium.en")
    WHISPER_DEVICE: str = os.getenv("WHISPER_DEVICE", "cuda")
    TTS_ENGINE: str = os.getenv("TTS_ENGINE", "kokoro")  # kokoro, piper, webspeech
    TTS_DEVICE: str = os.getenv("TTS_DEVICE", "cuda")
    
    # Observability & Tracing (OpenTelemetry & Langfuse)
    ENABLE_TELEMETRY: bool = os.getenv("ENABLE_TELEMETRY", "true").lower() == "true"
    P18_LANGFUSE: bool = os.getenv("P18_LANGFUSE", "false").lower() == "true"
    LANGFUSE_PUBLIC_KEY: Optional[str] = os.getenv("LANGFUSE_PUBLIC_KEY", "")
    LANGFUSE_SECRET_KEY: Optional[str] = os.getenv("LANGFUSE_SECRET_KEY", "")
    LANGFUSE_HOST: str = os.getenv("LANGFUSE_HOST") or os.getenv("LANGFUSE_BASE_URL") or "http://localhost:3001"
    LANGFUSE_BASE_URL: str = os.getenv("LANGFUSE_BASE_URL") or LANGFUSE_HOST
    LANGFUSE_UI_URL: str = os.getenv("LANGFUSE_UI_URL") or LANGFUSE_BASE_URL or "http://localhost:3001"
    LANGFUSE_INTERNAL_URL: str = os.getenv("LANGFUSE_INTERNAL_URL", "http://langfuse-web:3000")
    LANGFUSE_SAMPLE_RATE: float = float(os.getenv("LANGFUSE_SAMPLE_RATE", "1.0"))
    OTEL_EXPORTER_OTLP_ENDPOINT: str = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317")
    
    # Sandboxed Code Execution
    SANDBOX_TIMEOUT: int = int(os.getenv("SANDBOX_TIMEOUT", "30"))
    SANDBOX_MAX_MEMORY_MB: int = int(os.getenv("SANDBOX_MAX_MEMORY_MB", "512"))
    
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("DATABASE_URL", "REDIS_URL", "QDRANT_URL", mode="after")
    @classmethod
    def _validate_urls(cls, v: str) -> str:
        if not os.path.exists("/.dockerenv") and v:
            if "@postgres:" in v:
                return v.replace("@postgres:", "@localhost:")
            if "redis://redis:" in v:
                return v.replace("redis://redis:", "redis://localhost:")
            if "://qdrant:" in v:
                return v.replace("://qdrant:", "://localhost:")
        return v

DEFAULT_SECRET_KEY = "autonomous_ai_org_secret_key_change_in_production"
_VALID_AUTH_MODES = {"off", "optional", "required"}


def cors_origin_list(s: "Settings") -> list:
    return [o.strip() for o in s.CORS_ORIGINS.split(",") if o.strip() and o.strip() != "*"]


def validate_security_settings(s: "Settings") -> None:
    """Refuse to start with settings that would make a hosted deployment unsafe."""
    if s.AUTH_MODE not in _VALID_AUTH_MODES:
        raise RuntimeError(f"AUTH_MODE must be one of {sorted(_VALID_AUTH_MODES)}, got {s.AUTH_MODE!r}")
    hosted = s.ENV.lower() in {"production", "prod", "staging"} or s.AUTH_MODE != "off"
    if hosted and (s.SECRET_KEY == DEFAULT_SECRET_KEY or len(s.SECRET_KEY) < 32):
        raise RuntimeError(
            "SECRET_KEY must be a unique random value of at least 32 characters when AUTH_MODE is not 'off' "
            "or ENV is production. Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(48))\""
        )


settings = Settings()
