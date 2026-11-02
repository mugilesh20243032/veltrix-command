"""
VELTRIX P1.8 — Phase 4A Evaluation Constants
Central, authoritative definitions for evaluation subsystem.
"""

from backend.app.schemas.p18_contracts import EvaluationStatus

# Authoritative default evaluator version for Phase 4 deterministic pipeline
DEFAULT_EVALUATOR_VERSION = "deterministic-v1"

# Phase 4A infrastructure placeholder metric definitions
PLACEHOLDER_METRIC_ID = "M-SYS-00"
PLACEHOLDER_METRIC_FAMILY = "SYSTEM"
PLACEHOLDER_STATUS = EvaluationStatus.NOT_CHECKED
PLACEHOLDER_EXPLANATION = "Phase 4A evaluation infrastructure verification: no evaluators registered."
