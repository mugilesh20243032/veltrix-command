"""
VELTRIX P1.8 — Phase 4B Base Evaluator
Authoritative abstract base class for all deterministic evaluators.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from backend.app.evaluation.constants import DEFAULT_EVALUATOR_VERSION
from backend.app.evaluation.context import EvaluationContext
from backend.app.schemas.p18_contracts import (
    EvaluationStatus,
    MetricFamily,
    MetricResult,
    Severity,
    utc_now,
)


class BaseEvaluator(ABC):
    """
    Abstract deterministic evaluator.
    Must be pure function of EvaluationContext, side-effect free, and version-aware.
    """

    metric_id: str
    name: str
    family: MetricFamily
    description: str
    evaluator_version: str = DEFAULT_EVALUATOR_VERSION
    severity: Severity = Severity.MEDIUM
    required_evidence: List[str] = []

    @abstractmethod
    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        """Analyze trajectory evidence snapshot and return deterministic MetricResult."""
        pass

    def pass_result(
        self,
        explanation: str,
        observed_value: Any = None,
        expected_value: Any = None,
        numeric_value: Optional[float] = None,
        text_value: Optional[str] = None,
        evidence_references: Optional[List[str]] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> MetricResult:
        """Construct a validated PASS result."""
        return MetricResult(
            metric_id=self.metric_id,
            metric_version="1.0.0",
            status=EvaluationStatus.PASS,
            severity=self.severity,
            numeric_value=numeric_value,
            text_value=text_value or (str(observed_value) if observed_value is not None else None),
            expected_value=expected_value,
            observed_value=observed_value,
            evidence_references=evidence_references or [],
            details={"explanation": explanation, **(details or {})},
            evaluated_at=utc_now(),
            evaluator_version=self.evaluator_version,
        )

    def fail_result(
        self,
        explanation: str,
        observed_value: Any = None,
        expected_value: Any = None,
        numeric_value: Optional[float] = None,
        text_value: Optional[str] = None,
        evidence_references: Optional[List[str]] = None,
        details: Optional[Dict[str, Any]] = None,
        severity: Optional[Severity] = None,
    ) -> MetricResult:
        """Construct a validated FAIL result with clear failure semantics."""
        return MetricResult(
            metric_id=self.metric_id,
            metric_version="1.0.0",
            status=EvaluationStatus.FAIL,
            severity=severity or self.severity,
            numeric_value=numeric_value,
            text_value=text_value or (str(observed_value) if observed_value is not None else None),
            expected_value=expected_value,
            observed_value=observed_value,
            evidence_references=evidence_references or [],
            details={"explanation": explanation, **(details or {})},
            evaluated_at=utc_now(),
            evaluator_version=self.evaluator_version,
        )

    def not_applicable_result(
        self,
        explanation: str,
        evidence_references: Optional[List[str]] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> MetricResult:
        """Construct a NOT_APPLICABLE result when the metric condition does not apply."""
        return MetricResult(
            metric_id=self.metric_id,
            metric_version="1.0.0",
            status=EvaluationStatus.NOT_APPLICABLE,
            severity=Severity.INFO,
            numeric_value=None,
            text_value=None,
            expected_value=None,
            observed_value=None,
            evidence_references=evidence_references or [],
            details={"explanation": explanation, **(details or {})},
            evaluated_at=utc_now(),
            evaluator_version=self.evaluator_version,
        )

    def unavailable_result(
        self,
        missing_evidence: str,
        evidence_references: Optional[List[str]] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> MetricResult:
        """
        Construct an UNAVAILABLE result when required evidence is missing.
        Always formats explanation as: 'required evidence unavailable: <missing_evidence>'
        """
        explanation = f"required evidence unavailable: {missing_evidence}"
        return MetricResult(
            metric_id=self.metric_id,
            metric_version="1.0.0",
            status=EvaluationStatus.UNAVAILABLE,
            severity=Severity.LOW,
            numeric_value=None,
            text_value=None,
            expected_value=missing_evidence,
            observed_value=None,
            evidence_references=evidence_references or [],
            details={"explanation": explanation, "missing_evidence": missing_evidence, **(details or {})},
            evaluated_at=utc_now(),
            evaluator_version=self.evaluator_version,
        )
