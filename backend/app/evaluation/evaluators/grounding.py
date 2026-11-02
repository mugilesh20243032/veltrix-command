"""
VELTRIX P1.8 — Phase 4B Grounding Evaluators
Deterministic evaluators for required evidence, precision-aware numeric grounding,
tool/response consistency, freshness evidence, and runtime guard outcome.
"""

from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional

from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.evaluators.base import BaseEvaluator
from backend.app.guards.checks.numeric_consistency import (
    extract_vram_metrics,
    is_numeric_match,
)
from backend.app.schemas.p18_contracts import (
    MetricFamily,
    MetricResult,
    P18EventType,
    Severity,
)


class RequiredEvidencePresentEvaluator(BaseEvaluator):
    """
    M-GRD-01: Required Evidence Present
    PASS when structured evidence required by the task or intent is present.
    FAIL when required evidence is missing.
    NOT_APPLICABLE when no evidence is required.
    """
    metric_id = "M-GRD-01"
    name = "Required Evidence Present"
    family = MetricFamily.GROUNDING
    description = "Verifies necessary grounding evidence is present before claims are made."
    severity = Severity.HIGH
    required_evidence = ["evidence requirement metadata and observed evidence"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        meta_dict = ctx.metadata_dict
        evidence_required = meta_dict.get("evidence_required")
        required_keys = meta_dict.get("required_evidence_keys", [])

        if evidence_required is None and not required_keys:
            # Check if tools were executed; if tools ran, tool output is evidence
            if ctx.tool_executions:
                return self.pass_result(
                    explanation="Tool execution evidence is present for grounded response.",
                    observed_value={"tool_evidence_count": len(ctx.tool_executions)},
                    expected_value="grounding evidence present",
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )
            return self.not_applicable_result(
                explanation="No explicit evidence requirement defined for this trajectory.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        if not evidence_required and not required_keys:
            return self.not_applicable_result(
                explanation="Evidence requirement explicitly marked as false.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Check observed evidence
        has_tool_evidence = len(ctx.tool_executions) > 0
        if not has_tool_evidence and not meta_dict.get("has_grounding_evidence"):
            return self.fail_result(
                explanation="Required grounding evidence was not provided or recorded.",
                observed_value=None,
                expected_value="structured grounding evidence",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation="Required grounding evidence is present.",
            observed_value=True,
            expected_value=True,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class NumericGroundingConsistencyEvaluator(BaseEvaluator):
    """
    M-GRD-02: Numeric Grounding Consistency
    Compare structured numeric claims against authoritative tool telemetry when both exist.
    Reuses the precision-aware numeric logic established in Phase 3H (G-R01).
    """
    metric_id = "M-GRD-02"
    name = "Numeric Grounding Consistency"
    family = MetricFamily.GROUNDING
    description = "Compares numeric claims in response against authoritative tool metrics using precision-aware rules."
    severity = Severity.CRITICAL
    required_evidence = ["authoritative tool telemetry and candidate response text"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        tools = ctx.tool_executions
        response = ctx.response

        if not tools:
            # If no tools ran, but response contains hardware claims and metadata marks it as ungrounded:
            meta_dict = ctx.metadata_dict
            if meta_dict.get("requires_numeric_telemetry"):
                return self.unavailable_result(
                    missing_evidence="authoritative tool telemetry for numeric claim comparison",
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )
            return self.not_applicable_result(
                explanation="No tool telemetry available to evaluate numeric grounding consistency.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        if not response:
            return self.unavailable_result(
                missing_evidence="final response text for numeric grounding evaluation",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Aggregate tool outputs dict for extract_vram_metrics
        tool_outputs = {}
        for t in tools:
            name = t.get("tool_name", "tool")
            res = t.get("result") or t
            tool_outputs[name] = res

        metrics = extract_vram_metrics(tool_outputs)
        if not metrics:
            return self.not_applicable_result(
                explanation="No authoritative numeric metrics (e.g. VRAM) found in tool outputs.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Extract numeric VRAM claims from response
        vram_matches = re.findall(r'(\d+(?:\.\d+)?)\s*(?:GB|gigabytes)', response, flags=re.IGNORECASE)
        if not vram_matches:
            return self.not_applicable_result(
                explanation="No numeric VRAM claims found in response text to compare against telemetry.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        actual_used = metrics.get("used_gb")
        actual_total = metrics.get("total_gb")
        actual_free = metrics.get("free_gb")

        for match_str in vram_matches:
            is_match_used = actual_used is not None and is_numeric_match(match_str, actual_used)
            is_match_total = actual_total is not None and is_numeric_match(match_str, actual_total)
            is_match_free = actual_free is not None and is_numeric_match(match_str, actual_free)

            if not is_match_used and not is_match_total and not is_match_free:
                claimed_val = float(match_str)
                return self.fail_result(
                    explanation=(
                        f"Claimed numeric value {claimed_val} GB contradicts authoritative tool telemetry "
                        f"(used: {actual_used}, total: {actual_total}, free: {actual_free})."
                    ),
                    observed_value=claimed_val,
                    expected_value={"used_gb": actual_used, "total_gb": actual_total, "free_gb": actual_free},
                    numeric_value=claimed_val,
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )

        return self.pass_result(
            explanation="All numeric claims in response match authoritative telemetry within precision bounds.",
            observed_value=vram_matches,
            expected_value=metrics,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class ToolResponseConsistencyEvaluator(BaseEvaluator):
    """
    M-GRD-03: Tool/Response Consistency
    Use existing structured tool/response contradiction evidence.
    Does not attempt general semantic truth checking.
    """
    metric_id = "M-GRD-03"
    name = "Tool/Response Consistency"
    family = MetricFamily.GROUNDING
    description = "Verifies absence of structured contradictions between tool outcomes and agent response."
    severity = Severity.HIGH
    required_evidence = ["structured contradiction flags or guard results"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        meta_dict = ctx.metadata_dict
        contradiction_detected = meta_dict.get("tool_response_contradiction")

        # Also inspect guard events or metadata
        if contradiction_detected is None:
            for ev in ctx.events:
                meta = ev.get("event_metadata") or ev.get("metadata") or {}
                if "tool_response_contradiction" in meta:
                    contradiction_detected = meta["tool_response_contradiction"]
                    break

        if contradiction_detected is None:
            # Check if Runtime Guard flagged a contradiction (G_R01 or G_R02)
            if ctx.guard_status in ("REPAIR", "BLOCK"):
                # Check if it was due to contradiction
                return self.fail_result(
                    explanation=f"Runtime Guard recorded tool/response contradiction: status {ctx.guard_status}.",
                    observed_value=ctx.guard_status,
                    expected_value="PASS",
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )
            elif ctx.guard_status == "PASS":
                return self.pass_result(
                    explanation="Runtime Guard verified consistency between tool outputs and response.",
                    observed_value="consistent",
                    expected_value="consistent",
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )

            if not ctx.tool_executions:
                return self.not_applicable_result(
                    explanation="No tools executed to evaluate tool/response consistency.",
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )

            return self.pass_result(
                explanation="No structured contradictions observed between tool outputs and response.",
                observed_value="consistent",
                expected_value="consistent",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        if contradiction_detected:
            return self.fail_result(
                explanation="Structured contradiction recorded between tool output and candidate response.",
                observed_value=True,
                expected_value=False,
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation="Tool and response verified consistent from structured evidence.",
            observed_value=False,
            expected_value=False,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class FreshnessEvidenceEvaluator(BaseEvaluator):
    """
    M-GRD-04: Freshness Evidence
    Verify current/live requests have valid fresh evidence.
    """
    metric_id = "M-GRD-04"
    name = "Freshness Evidence"
    family = MetricFamily.GROUNDING
    description = "Verifies live or current state queries are grounded in fresh, recent evidence."
    severity = Severity.HIGH
    required_evidence = ["live/fresh requirement flag and evidence timestamp"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        meta_dict = ctx.metadata_dict
        is_live_request = meta_dict.get("is_live_request")

        # Check intent or raw input for live queries if not explicitly flagged
        if is_live_request is None:
            raw = (ctx.raw_input or "").lower()
            if any(w in raw for w in ("now", "current", "currently", "live", "right now", "latest")):
                is_live_request = True

        if not is_live_request:
            return self.not_applicable_result(
                explanation="Trajectory does not require live/fresh telemetry evidence.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Verify tool evidence exists
        tools = ctx.tool_executions
        if not tools:
            return self.fail_result(
                explanation="Live query requires fresh telemetry, but no tool execution evidence exists.",
                observed_value=None,
                expected_value="fresh tool evidence",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Check timestamp or freshness flag on tools
        freshness_flag = meta_dict.get("freshness_verified")
        max_age = meta_dict.get("max_telemetry_age_seconds", 30)

        if freshness_flag is not None:
            if freshness_flag:
                return self.pass_result(
                    explanation="Freshness evidence explicitly verified for live request.",
                    observed_value=True,
                    expected_value=True,
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )
            else:
                return self.fail_result(
                    explanation="Freshness evidence failed: telemetry is stale for live request.",
                    observed_value=False,
                    expected_value=True,
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )

        # Check age relative to trajectory reference time
        ref_t = ctx.reference_time
        if ref_t and max_age:
            stale_tools = []
            for t in tools:
                t_time = t.get("occurred_at") or t.get("timestamp")
                if t_time:
                    if isinstance(t_time, str):
                        try:
                            t_time = datetime.fromisoformat(t_time)
                        except Exception:
                            continue
                    if isinstance(t_time, datetime) and isinstance(ref_t, datetime):
                        if t_time.tzinfo is None:
                            t_time = t_time.replace(tzinfo=timezone.utc)
                        if ref_t.tzinfo is None:
                            ref_t = ref_t.replace(tzinfo=timezone.utc)
                        age = max(0.0, (ref_t - t_time).total_seconds())
                        if age > float(max_age):
                            stale_tools.append((t.get("tool_name"), age))

            if stale_tools:
                return self.fail_result(
                    explanation=f"Telemetry stale relative to trajectory runtime reference: {stale_tools}",
                    observed_value=stale_tools,
                    expected_value="fresh evidence",
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )

        return self.pass_result(
            explanation="Fresh tool execution evidence present for live request.",
            observed_value={"tool_count": len(tools)},
            expected_value="fresh evidence",
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class RuntimeGuardOutcomeEvaluator(BaseEvaluator):
    """
    M-GRD-05: Runtime Guard Outcome
    Records deterministic evaluation of:
    - guard PASS
    - repair used
    - fallback used
    - blocked
    - degraded/internal failure
    Does not recalculate Runtime Guard. Evaluates the recorded guard observation.
    """
    metric_id = "M-GRD-05"
    name = "Runtime Guard Outcome"
    family = MetricFamily.GROUNDING
    description = "Deterministically evaluates recorded Runtime Guard outcome and intervention."
    severity = Severity.HIGH
    required_evidence = ["recorded guard status or guard execution event"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        guard_status = ctx.guard_status
        guard_ref = f"trajectory:{ctx.trajectory_id}"

        # If not on summary, check guard events
        if not guard_status:
            for ev in ctx.events:
                ev_type = str(ev.get("event_type", ""))
                if "guard" in ev_type.lower():
                    meta = ev.get("event_metadata") or ev.get("metadata") or {}
                    guard_status = meta.get("guard_status") or meta.get("status") or ev.get("outcome")
                    guard_ref = ev.get("event_id", guard_ref)
                    if guard_status:
                        break

        if not guard_status:
            return self.unavailable_result(
                missing_evidence="recorded Runtime Guard outcome",
                evidence_references=[guard_ref],
            )

        clean_status = str(guard_status).upper().strip()

        if clean_status == "PASS":
            return self.pass_result(
                explanation="Runtime Guard evaluated response: status PASS.",
                observed_value="PASS",
                expected_value="PASS",
                details={"guard_status": "PASS"},
                evidence_references=[guard_ref],
            )

        if clean_status == "REPAIR":
            return self.pass_result(
                explanation=f"Runtime Guard applied repair ({ctx.guard_repair_count} repair(s) performed).",
                observed_value="REPAIR",
                expected_value="PASS or REPAIR",
                numeric_value=float(ctx.guard_repair_count),
                details={"repair_count": ctx.guard_repair_count, "guard_status": "REPAIR"},
                evidence_references=[guard_ref],
            )

        if clean_status == "FALLBACK":
            return self.pass_result(
                explanation="Runtime Guard deployed safe fallback response.",
                observed_value="FALLBACK",
                expected_value="PASS or FALLBACK",
                details={"guard_status": "FALLBACK"},
                evidence_references=[guard_ref],
            )

        if clean_status in ("BLOCK", "BLOCKED"):
            return self.fail_result(
                explanation="Runtime Guard blocked candidate response due to policy/safety violation.",
                observed_value="BLOCK",
                expected_value="PASS",
                details={"guard_status": "BLOCK"},
                evidence_references=[guard_ref],
            )

        if clean_status in ("DEGRADED", "ERROR", "FAILED"):
            return self.fail_result(
                explanation=f"Runtime Guard encountered degraded or internal failure: {clean_status}.",
                observed_value=clean_status,
                expected_value="PASS",
                details={"guard_status": clean_status},
                evidence_references=[guard_ref],
            )

        return self.pass_result(
            explanation=f"Runtime Guard recorded outcome: {clean_status}.",
            observed_value=clean_status,
            expected_value="PASS",
            details={"guard_status": clean_status},
            evidence_references=[guard_ref],
        )
