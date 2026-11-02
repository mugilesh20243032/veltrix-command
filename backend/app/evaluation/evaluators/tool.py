"""
VELTRIX P1.8 — Phase 4B Tool Evaluators
Deterministic evaluators for required tool execution, tool success, structured result availability,
failure detection, freshness compliance, and call count.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.evaluators.base import BaseEvaluator
from backend.app.schemas.p18_contracts import (
    MetricFamily,
    MetricResult,
    P18EventType,
    Severity,
)


class RequiredToolExecutedEvaluator(BaseEvaluator):
    """
    M-TOL-01: Required Tool Executed
    PASS when explicit tool contract requires a tool and it executed.
    FAIL when required tool was not executed.
    NOT_APPLICABLE when no required tool exists.
    """
    metric_id = "M-TOL-01"
    name = "Required Tool Executed"
    family = MetricFamily.TOOL_USAGE
    description = "Verifies execution of deterministically required tools specified in intent/contract."
    severity = Severity.HIGH
    required_evidence = ["required tool specification in intent/metadata"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        meta_dict = ctx.metadata_dict
        required_tools = meta_dict.get("required_tools")

        # Also inspect intent event metadata
        if not required_tools:
            for ev in ctx.events:
                meta = ev.get("event_metadata") or ev.get("metadata") or {}
                if "required_tools" in meta:
                    required_tools = meta["required_tools"]
                    break

        if not required_tools:
            return self.not_applicable_result(
                explanation="No explicit tool execution was required for this trajectory.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        executed_tools = [
            t.get("tool_name") for t in ctx.tool_executions
            if t.get("tool_name")
        ]

        if not isinstance(required_tools, (list, tuple, set)):
            required_tools = [required_tools]

        missing_tools = [req for req in required_tools if req not in executed_tools]

        if missing_tools:
            return self.fail_result(
                explanation=f"Required tool(s) not executed: {missing_tools}",
                observed_value=executed_tools,
                expected_value=list(required_tools),
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation=f"All required tool(s) successfully executed: {required_tools}",
            observed_value=executed_tools,
            expected_value=list(required_tools),
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class ToolExecutionSuccessEvaluator(BaseEvaluator):
    """
    M-TOL-02: Tool Execution Success
    Evaluates structured tool execution status.
    NOT_APPLICABLE when no tools executed.
    """
    metric_id = "M-TOL-02"
    name = "Tool Execution Success"
    family = MetricFamily.TOOL_USAGE
    description = "Verifies all executed tools completed with success status."
    severity = Severity.HIGH
    required_evidence = ["tool execution records with structured status"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        tools = ctx.tool_executions
        if not tools:
            return self.not_applicable_result(
                explanation="No tools were executed in this trajectory.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        failed_tools = []
        missing_status_tools = []

        for t in tools:
            tool_name = t.get("tool_name", "unknown_tool")
            status = str(t.get("status") or t.get("outcome") or "").lower()
            if not status:
                missing_status_tools.append(tool_name)
            elif status in ("failed", "error", "exception"):
                failed_tools.append((tool_name, t.get("error_info") or t.get("result")))

        if missing_status_tools:
            return self.unavailable_result(
                missing_evidence=f"execution status for tool(s): {missing_status_tools}",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        if failed_tools:
            names = [f[0] for f in failed_tools]
            return self.fail_result(
                explanation=f"One or more tools failed during execution: {names}",
                observed_value=failed_tools,
                expected_value="success",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation=f"All {len(tools)} executed tool(s) completed successfully.",
            observed_value=len(tools),
            expected_value=len(tools),
            numeric_value=1.0,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class ToolResultAvailableEvaluator(BaseEvaluator):
    """
    M-TOL-03: Tool Result Available
    Successful tool calls must have a structured result where the tool contract requires one.
    NOT_APPLICABLE when no tools executed.
    """
    metric_id = "M-TOL-03"
    name = "Tool Result Available"
    family = MetricFamily.TOOL_USAGE
    description = "Verifies structured output payload is present for executed tools."
    severity = Severity.HIGH
    required_evidence = ["tool execution records with result payload"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        tools = ctx.tool_executions
        if not tools:
            return self.not_applicable_result(
                explanation="No tools were executed in this trajectory.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        missing_results = []
        for t in tools:
            tool_name = t.get("tool_name", "unknown_tool")
            # Successful tool call must produce non-None result payload
            status = str(t.get("status") or t.get("outcome") or "success").lower()
            if status == "success":
                result = t.get("result")
                if result is None:
                    # Check if outputs dict is present
                    if "vram_status" not in t and "metrics" not in t:
                        missing_results.append(tool_name)

        if missing_results:
            return self.unavailable_result(
                missing_evidence=f"structured result payload for successful tool(s): {missing_results}",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation="Structured result payloads available for all successful tool executions.",
            observed_value={"tool_count": len(tools)},
            expected_value="structured results present",
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class ToolFailureEvaluator(BaseEvaluator):
    """
    M-TOL-04: Tool Failure
    Detect explicit tool failure events/results.
    PASS when tools ran without failure. FAIL when explicit failure occurred.
    NOT_APPLICABLE when no tools executed.
    """
    metric_id = "M-TOL-04"
    name = "Tool Failure Detection"
    family = MetricFamily.TOOL_USAGE
    description = "Identifies and flags explicit tool failure occurrences."
    severity = Severity.HIGH
    required_evidence = ["tool execution events and status"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        # Check explicit TOOL_FAILED events
        tool_fail_events = ctx.get_events_by_type("tool.failed") or [
            e for e in ctx.events if "failed" in str(e.get("event_type", "")).lower() and "tool" in str(e.get("event_type", "")).lower()
        ]

        tools = ctx.tool_executions
        if not tools and not tool_fail_events:
            return self.not_applicable_result(
                explanation="No tools were executed in this trajectory.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        if tool_fail_events:
            ev = tool_fail_events[0]
            tool_name = ev.get("tool_name") or (ev.get("event_metadata") or {}).get("tool_name")
            return self.fail_result(
                explanation=f"Explicit tool failure event detected for tool '{tool_name}'.",
                observed_value=tool_name,
                expected_value="no tool failures",
                evidence_references=[ev.get("event_id", "tool_fail_ev")],
            )

        for t in tools:
            status = str(t.get("status") or t.get("outcome") or "").lower()
            if status in ("failed", "error"):
                tool_name = t.get("tool_name", "unknown")
                return self.fail_result(
                    explanation=f"Tool '{tool_name}' recorded failure status: {t.get('error_info') or 'error'}",
                    observed_value=tool_name,
                    expected_value="no tool failures",
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )

        return self.pass_result(
            explanation="No tool failures detected across executed tools.",
            observed_value=0,
            expected_value=0,
            numeric_value=0.0,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class ToolFreshnessComplianceEvaluator(BaseEvaluator):
    """
    M-TOL-05: Tool Freshness Compliance
    Compare tool timestamp against the recorded freshness requirement.
    Uses structured timestamps; never infers freshness from prose.
    """
    metric_id = "M-TOL-05"
    name = "Tool Freshness Compliance"
    family = MetricFamily.TOOL_USAGE
    description = "Verifies tool telemetry freshness against explicit freshness bounds."
    severity = Severity.HIGH
    required_evidence = ["tool execution timestamp and freshness requirement metadata"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        tools = ctx.tool_executions
        if not tools:
            return self.not_applicable_result(
                explanation="No tools executed to evaluate freshness compliance.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Check for freshness requirement in metadata
        meta_dict = ctx.metadata_dict
        max_age_seconds = meta_dict.get("max_telemetry_age_seconds")
        
        # Check tool records for freshness metadata
        freshness_records = []
        for t in tools:
            f_meta = t.get("freshness_metadata") or {}
            req_age = f_meta.get("max_age_seconds") or max_age_seconds
            t_time = t.get("occurred_at") or t.get("timestamp")
            is_stale = f_meta.get("is_stale")

            if is_stale is not None:
                freshness_records.append({"tool": t.get("tool_name"), "is_stale": is_stale, "explicit_flag": True})
            elif req_age is not None and t_time:
                # Compare timestamp relative to trajectory reference time, NEVER evaluation worker wall-clock
                ref_t = ctx.reference_time
                if not ref_t:
                    freshness_records.append({"tool": t.get("tool_name"), "missing_reference": True})
                    continue
                if isinstance(t_time, str):
                    try:
                        t_time = datetime.fromisoformat(t_time)
                    except Exception:
                        pass
                if isinstance(ref_t, str):
                    try:
                        ref_t = datetime.fromisoformat(ref_t)
                    except Exception:
                        pass
                if isinstance(t_time, datetime) and isinstance(ref_t, datetime):
                    if t_time.tzinfo is None:
                        t_time = t_time.replace(tzinfo=timezone.utc)
                    if ref_t.tzinfo is None:
                        ref_t = ref_t.replace(tzinfo=timezone.utc)
                    age = max(0.0, (ref_t - t_time).total_seconds())
                    stale = age > float(req_age)
                    freshness_records.append({"tool": t.get("tool_name"), "age_seconds": age, "is_stale": stale})

        if not freshness_records and max_age_seconds is None:
            return self.not_applicable_result(
                explanation="No explicit freshness requirement defined for tools in this trajectory.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        missing_refs = [r["tool"] for r in freshness_records if r.get("missing_reference")]
        if missing_refs:
            return self.unavailable_result(
                missing_evidence=f"trajectory runtime reference timestamp for tool(s): {missing_refs}",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        if not freshness_records:
            return self.unavailable_result(
                missing_evidence="tool execution timestamps or freshness metadata",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        stale_tools = [r["tool"] for r in freshness_records if r.get("is_stale") is True]
        if stale_tools:
            return self.fail_result(
                explanation=f"Tool data is stale, violating freshness requirement: {stale_tools}",
                observed_value=stale_tools,
                expected_value="fresh tool data",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation="Tool telemetry verified fresh and compliant with freshness requirement.",
            observed_value={"compliant_tools": [r["tool"] for r in freshness_records]},
            expected_value="fresh tool data",
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class ToolCallCountEvaluator(BaseEvaluator):
    """
    M-TOL-06: Tool Call Count
    Deterministic count from trajectory evidence.
    """
    metric_id = "M-TOL-06"
    name = "Tool Call Count"
    family = MetricFamily.TOOL_USAGE
    description = "Deterministic count of tool executions in trajectory."
    severity = Severity.INFO
    required_evidence = ["trajectory events or tool execution records"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        count = len(ctx.tool_executions)
        return self.pass_result(
            explanation=f"Deterministic tool call count: {count}.",
            observed_value=count,
            expected_value=None,
            numeric_value=float(count),
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )
