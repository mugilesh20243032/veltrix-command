"""
VELTRIX P1.8 — Phase 4A Evaluation Feature Configuration
Controls activation of the autonomous evaluation subsystem.
"""

import os
from backend.app.config import settings


def is_evaluation_enabled() -> bool:
    """
    Returns True if P1.8 autonomous evaluation is enabled.
    Checks environment variable P18_EVALUATION first, then settings.
    Default: True unless explicitly disabled.
    """
    env_val = os.getenv("P18_EVALUATION")
    if env_val is not None:
        return env_val.strip().lower() in ("true", "1", "yes", "on")
    return getattr(settings, "P18_EVALUATION", True)
