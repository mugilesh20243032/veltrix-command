"""
VELTRIX P1.8 — Phase 4B Understanding Evaluators
Deterministic evaluators for input reception, normalization, intent interpretation, and completeness.
"""

from typing import List

from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.evaluators.base import BaseEvaluator
from backend.app.schemas.p18_contracts import (
    MetricFamily,
    MetricResult,
    P18EventType,
    Severity,
)


class RequestReceivedEvaluator(BaseEvaluator):
    """
    M-UND-01: Request Received
    PASS if trajectory has valid request.received evidence or non-empty raw_input.
    UNAVAILABLE otherwise.
    """
    metric_id = "M-UND-01"
    name = "Request Received"
    family = MetricFamily.UNDERSTANDING
    description = "Verifies deterministic evidence of initial user request reception."
    severity = Severity.HIGH
    required_evidence = ["request.received event or raw_input"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        req_events = ctx.get_events_by_type(P18EventType.REQUEST_RECEIVED)
        if not req_events:
            req_events = [e for e in ctx.events if e.get("raw_input") or e.get("input_text")]

        if req_events:
            ev = req_events[0]
            raw_text = ev.get("raw_input") or ev.get("input_text") or ctx.raw_input
            if raw_text and str(raw_text).strip():
                ev_id = ev.get("event_id", "req_ev")
                return self.pass_result(
                    explanation="User request successfully received with structured payload.",
                    observed_value=str(raw_text)[:100],
                    expected_value="non-empty request text",
                    evidence_references=[ev_id],
                )

        if ctx.raw_input and ctx.raw_input.strip():
            return self.pass_result(
                explanation="User request present in trajectory summary record.",
                observed_value=ctx.raw_input[:100],
                expected_value="non-empty request text",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.unavailable_result(
            missing_evidence="request.received event or raw_input",
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class NormalizationCompletedEvaluator(BaseEvaluator):
    """
    M-UND-02: Normalization Completed
    PASS if normalization.completed exists or normalized_input is recorded.
    FAIL if normalization was expected but explicitly failed.
    UNAVAILABLE if the trajectory has no normalization stage.
    """
    metric_id = "M-UND-02"
    name = "Normalization Completed"
    family = MetricFamily.UNDERSTANDING
    description = "Verifies deterministic completion of the input normalization stage."
    severity = Severity.MEDIUM
    required_evidence = ["normalization.completed event or normalized_input"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        norm_events = ctx.get_events_by_type(P18EventType.NORMALIZATION_COMPLETED)
        if not norm_events:
            norm_events = [e for e in ctx.events if "normalization" in str(e.get("event_type", "")).lower()]

        if norm_events:
            ev = norm_events[0]
            ev_id = ev.get("event_id", "norm_ev")
            meta = ev.get("event_metadata") or ev.get("metadata") or {}
            
            # Check for explicit failure
            if meta.get("status") == "failed" or meta.get("error") or ev.get("error_info"):
                return self.fail_result(
                    explanation=f"Normalization failed: {meta.get('error') or ev.get('error_info')}",
                    observed_value="failed",
                    expected_value="completed",
                    evidence_references=[ev_id],
                )

            norm_text = ev.get("normalized_input") or ctx.normalized_input or meta.get("normalized_text")
            return self.pass_result(
                explanation="Input normalization successfully completed.",
                observed_value=str(norm_text)[:100] if norm_text else "completed",
                expected_value="completed normalization",
                evidence_references=[ev_id],
            )

        if ctx.normalized_input:
            return self.pass_result(
                explanation="Normalized input recorded in trajectory summary.",
                observed_value=ctx.normalized_input[:100],
                expected_value="completed normalization",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Check if normalization was flagged as expected in metadata
        meta_dict = ctx.metadata_dict
        if meta_dict.get("normalization_expected") is True or meta_dict.get("has_audio_input") is True:
            return self.fail_result(
                explanation="Normalization was expected for this trajectory but no normalization event was recorded.",
                observed_value=None,
                expected_value="normalization.completed event",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.unavailable_result(
            missing_evidence="normalization stage evidence",
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class IntentInterpretationEvaluator(BaseEvaluator):
    """
    M-UND-03: Intent Interpretation
    PASS if intent.interpreted exists with valid structured intent.
    FAIL if event explicitly records interpretation failure.
    UNAVAILABLE when no structured interpretation exists.
    """
    metric_id = "M-UND-03"
    name = "Intent Interpretation"
    family = MetricFamily.UNDERSTANDING
    description = "Verifies structured intent interpretation was executed and classified."
    severity = Severity.HIGH
    required_evidence = ["intent.interpreted event or structured intent"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        intent_events = ctx.get_events_by_type(P18EventType.INTENT_INTERPRETED)
        if not intent_events:
            intent_events = [e for e in ctx.events if e.get("intent") or "intent" in str(e.get("event_type", "")).lower()]

        if intent_events:
            ev = intent_events[0]
            ev_id = ev.get("event_id", "intent_ev")
            meta = ev.get("event_metadata") or ev.get("metadata") or {}

            # Detect explicit failure
            if meta.get("status") == "failed" or meta.get("error") or ev.get("intent") in ("INTERPRETATION_FAILED", "UNKNOWN_FAILED"):
                return self.fail_result(
                    explanation=f"Intent interpretation explicitly failed: {meta.get('error') or ev.get('intent')}",
                    observed_value=ev.get("intent"),
                    expected_value="valid structured intent",
                    evidence_references=[ev_id],
                )

            intent_val = ev.get("intent") or ctx.intent
            if intent_val and intent_val not in ("UNKNOWN", "NONE"):
                return self.pass_result(
                    explanation=f"Structured intent successfully interpreted: '{intent_val}'.",
                    observed_value=intent_val,
                    expected_value="valid structured intent",
                    evidence_references=[ev_id],
                )

        if ctx.intent and ctx.intent not in ("UNKNOWN", "NONE", "INTERPRETATION_FAILED"):
            return self.pass_result(
                explanation=f"Structured intent recorded in trajectory: '{ctx.intent}'.",
                observed_value=ctx.intent,
                expected_value="valid structured intent",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.unavailable_result(
            missing_evidence="intent.interpreted event or structured intent",
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class RequestCompletenessEvaluator(BaseEvaluator):
    """
    M-UND-04: Request Completeness
    Only evaluate when the existing system records deterministic required-field/completeness information.
    Otherwise UNAVAILABLE. Do NOT infer completeness from natural language.
    """
    metric_id = "M-UND-04"
    name = "Request Completeness"
    family = MetricFamily.UNDERSTANDING
    description = "Evaluates deterministic completeness metadata when explicitly tracked."
    severity = Severity.MEDIUM
    required_evidence = ["deterministic completeness metadata (required_fields_present / missing_slots)"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        # Check trajectory metadata or intent events for deterministic completeness records
        completeness_info = None
        ref_id = f"trajectory:{ctx.trajectory_id}"

        # 1. Check intent events
        for ev in ctx.events:
            meta = ev.get("event_metadata") or ev.get("metadata") or {}
            if "completeness" in meta or "missing_slots" in meta or "required_fields_present" in meta:
                completeness_info = meta
                ref_id = ev.get("event_id", ref_id)
                break

        # 2. Check context metadata
        if not completeness_info:
            meta_dict = ctx.metadata_dict
            if "completeness" in meta_dict or "missing_slots" in meta_dict or "required_fields_present" in meta_dict:
                completeness_info = meta_dict

        if not completeness_info:
            return self.unavailable_result(
                missing_evidence="deterministic completeness metadata",
                evidence_references=[ref_id],
            )

        # Evaluate structured completeness
        missing_slots = completeness_info.get("missing_slots")
        req_present = completeness_info.get("required_fields_present")
        score = completeness_info.get("completeness_score")

        if missing_slots:
            return self.fail_result(
                explanation=f"Request is missing required fields/slots: {missing_slots}",
                observed_value={"missing_slots": missing_slots},
                expected_value="no missing slots",
                numeric_value=float(score) if score is not None else 0.0,
                evidence_references=[ref_id],
            )

        if req_present is False:
            return self.fail_result(
                explanation="Deterministic completeness record marks required_fields_present as false.",
                observed_value=False,
                expected_value=True,
                numeric_value=float(score) if score is not None else 0.0,
                evidence_references=[ref_id],
            )

        return self.pass_result(
            explanation="All deterministically required fields and slots are present.",
            observed_value={"required_fields_present": True},
            expected_value="all required fields present",
            numeric_value=float(score) if score is not None else 1.0,
            evidence_references=[ref_id],
        )
