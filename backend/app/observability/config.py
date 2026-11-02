"""
VELTRIX P1.8 — Phase 5 Langfuse Configuration
Explicit, non-blocking configuration for Langfuse observability integration.
"""

from dataclasses import dataclass
import os
from typing import Optional

from backend.app.config import settings


def is_langfuse_enabled() -> bool:
    """
    Authoritative check for Langfuse observability enablement.
    Controlled by P18_LANGFUSE environment variable.
    Completely decoupled from P18_EVALUATION.
    """
    flag = os.getenv("P18_LANGFUSE")
    if flag is not None:
        return flag.strip().lower() in ("true", "1", "yes", "on", "enabled")
    # Fallback to settings if configured
    return getattr(settings, "P18_LANGFUSE", False) or getattr(settings, "ENABLE_TELEMETRY", False) and bool(os.getenv("LANGFUSE_PUBLIC_KEY"))


@dataclass(frozen=True)
class LangfuseConfig:
    """Immutable configuration snapshot for Langfuse observability exporter."""
    enabled: bool
    host: str
    public_key: str
    secret_key: str
    environment: str
    release: str
    sample_rate: float
    timeout_seconds: float
    max_retries: int
    flush_interval_seconds: float

    @classmethod
    def load(cls) -> "LangfuseConfig":
        """Loads configuration from environment and application settings."""
        enabled = is_langfuse_enabled()
        # Determine host url based on runtime environment (container vs host)
        if os.path.exists("/.dockerenv") and (os.getenv("LANGFUSE_INTERNAL_URL") or getattr(settings, "LANGFUSE_INTERNAL_URL", None)):
            host = os.getenv("LANGFUSE_INTERNAL_URL") or getattr(settings, "LANGFUSE_INTERNAL_URL", "http://langfuse-web:3000")
        else:
            host = os.getenv("LANGFUSE_HOST") or os.getenv("LANGFUSE_BASE_URL") or os.getenv("LANGFUSE_UI_URL") or getattr(settings, "LANGFUSE_HOST", "http://localhost:3001")

        if host.endswith("/"):
            host = host[:-1]

        public_key = os.getenv("LANGFUSE_PUBLIC_KEY") or getattr(settings, "LANGFUSE_PUBLIC_KEY", "") or ""
        secret_key = os.getenv("LANGFUSE_SECRET_KEY") or getattr(settings, "LANGFUSE_SECRET_KEY", "") or ""
        environment = os.getenv("LANGFUSE_ENV") or os.getenv("ENV") or getattr(settings, "ENV", "development")
        release = os.getenv("LANGFUSE_RELEASE") or getattr(settings, "VERSION", "2.0.0")

        try:
            sample_rate = float(os.getenv("LANGFUSE_SAMPLE_RATE", "1.0"))
            sample_rate = max(0.0, min(1.0, sample_rate))
        except ValueError:
            sample_rate = 1.0

        try:
            timeout_s = float(os.getenv("LANGFUSE_TIMEOUT_SECONDS", "3.0"))
        except ValueError:
            timeout_s = 3.0

        try:
            max_retries = int(os.getenv("LANGFUSE_MAX_RETRIES", "2"))
        except ValueError:
            max_retries = 2

        try:
            flush_interval = float(os.getenv("LANGFUSE_FLUSH_INTERVAL_SECONDS", "0.25"))
        except ValueError:
            flush_interval = 0.25

        return cls(
            enabled=enabled,
            host=host,
            public_key=public_key,
            secret_key=secret_key,
            environment=environment,
            release=release,
            sample_rate=sample_rate,
            timeout_seconds=timeout_s,
            max_retries=max_retries,
            flush_interval_seconds=flush_interval,
        )
