"""
VELTRIX P1.8 — Evaluation Package (Phase 4A + Phase 4B)
"""

from backend.app.evaluation.config import is_evaluation_enabled
from backend.app.evaluation.constants import (
    DEFAULT_EVALUATOR_VERSION,
    PLACEHOLDER_EXPLANATION,
    PLACEHOLDER_METRIC_FAMILY,
    PLACEHOLDER_METRIC_ID,
    PLACEHOLDER_STATUS,
)
from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.engine import EvaluationEngine, global_evaluation_engine
from backend.app.evaluation.registry import EvaluatorRegistry, global_evaluator_registry
from backend.app.evaluation.service import EvaluationService, global_evaluation_service

__all__ = [
    "DEFAULT_EVALUATOR_VERSION",
    "PLACEHOLDER_METRIC_ID",
    "PLACEHOLDER_METRIC_FAMILY",
    "PLACEHOLDER_STATUS",
    "PLACEHOLDER_EXPLANATION",
    "is_evaluation_enabled",
    "EvaluationContext",
    "EvaluationEngine",
    "global_evaluation_engine",
    "EvaluatorRegistry",
    "global_evaluator_registry",
    "EvaluationService",
    "global_evaluation_service",
]
