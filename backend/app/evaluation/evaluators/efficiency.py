"""
VELTRIX P1.8 — Phase 4B Efficiency Evaluators
Deterministic evaluators for end-to-end latency, sub-stage latencies,
and invocation / repair / retry counts.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.evaluators.base import BaseEvaluator
from backend.app.schemas.p18_contracts import (
    MetricFamily,
    MetricResult,
    P18EventType,
    Severity,
)


def _calc_duration_ms(start_time: Any, end_time: Any) -> Optional[float]:
    """Helper to compute duration in milliseconds between two timestamps."""
    if not start_time or not end_time:
        return None
    if isinstance(start_time, str):
        try:
            start_time = datetime.fromisoformat(start_time)
        except Exception:
            return None
    if isinstance(end_time, str):
        try:
            end_time = datetime.fromisoformat(end_time)
        except Exception:
            return None
    if isinstance(start_time, datetime) and isinstance(end_time, datetime):
        return round((end_time - start_time).total_seconds() * 1000.0, 2)
    return None


class EndToEndLatencyEvaluator(BaseEvaluator):
    """
    M-EFF-01: End-to-End Latency
    Calculates total trajectory duration from started_at to completed_at.
    UNAVAILABLE when timestamps are absent.
    """
    metric_id = "M-EFF-01"
    name = "End-to-End Latency"
    family = MetricFamily.EFFICIENCY
    description = "Measures total end-to-end trajectory latency in milliseconds."
    severity = Severity.LOW
    required_evidence = ["started_at and completed_at timestamps"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        duration_ms = _calc_duration_ms(ctx.started_at, ctx.completed_at)

        if duration_ms is None and ctx.events:
            first_t = ctx.events[0].get("occurred_at") or ctx.events[0].get("timestamp")
            last_t = ctx.events[-1].get("occurred_at") or ctx.events[-1].get("timestamp")
            duration_ms = _calc_duration_ms(first_t, last_t)

        if duration_ms is None:
            meta_ms = ctx.metadata_dict.get("duration_ms")
            if meta_ms is not None:
                duration_ms = float(meta_ms)

        if duration_ms is None:
            return self.unavailable_result(
                missing_evidence="started_at and completed_at timestamps",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation=f"Trajectory end-to-end latency: {duration_ms} ms.",
            observed_value=duration_ms,
            expected_value=None,
            numeric_value=duration_ms,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class STTLatencyEvaluator(BaseEvaluator):
    """
    M-EFF-02: STT Latency
    Measures speech-to-text processing duration when timestamps exist.
    """
    metric_id = "M-EFF-02"
    name = "STT Latency"
    family = MetricFamily.EFFICIENCY
    description = "Measures speech-to-text processing latency in milliseconds."
    severity = Severity.LOW
    required_evidence = ["stt.started and stt.completed timestamps"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        stt_ms = ctx.metadata_dict.get("stt_duration_ms")

        if stt_ms is None:
            # Check stt.completed event
            stt_events = ctx.get_events_by_type(P18EventType.STT_COMPLETED)
            if stt_events:
                meta = stt_events[0].get("event_metadata") or stt_events[0].get("metadata") or {}
                stt_ms = meta.get("duration_ms")

        if stt_ms is None:
            return self.unavailable_result(
                missing_evidence="STT latency timestamps",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        val = float(stt_ms)
        return self.pass_result(
            explanation=f"STT processing latency: {val} ms.",
            observed_value=val,
            expected_value=None,
            numeric_value=val,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class RoutingLatencyEvaluator(BaseEvaluator):
    """
    M-EFF-03: Routing Latency
    Measures agent routing decision latency in milliseconds.
    """
    metric_id = "M-EFF-03"
    name = "Routing Latency"
    family = MetricFamily.EFFICIENCY
    description = "Measures agent classification and routing decision latency."
    severity = Severity.LOW
    required_evidence = ["routing timing metadata or timestamps"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        routing_ms = ctx.metadata_dict.get("routing_duration_ms")

        if routing_ms is None:
            route_events = ctx.get_events_by_type(P18EventType.ROUTING_DECIDED)
            if route_events:
                meta = route_events[0].get("event_metadata") or route_events[0].get("metadata") or {}
                routing_ms = meta.get("duration_ms")

        if routing_ms is None:
            return self.unavailable_result(
                missing_evidence="routing latency timestamps",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        val = float(routing_ms)
        return self.pass_result(
            explanation=f"Routing latency: {val} ms.",
            observed_value=val,
            expected_value=None,
            numeric_value=val,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class ToolLatencyEvaluator(BaseEvaluator):
    """
    M-EFF-04: Tool Latency
    Measures aggregate execution duration across tools.
    NOT_APPLICABLE when no tools executed.
    """
    metric_id = "M-EFF-04"
    name = "Tool Latency"
    family = MetricFamily.EFFICIENCY
    description = "Measures aggregate tool execution latency in milliseconds."
    severity = Severity.LOW
    required_evidence = ["tool execution durations"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        tools = ctx.tool_executions
        if not tools:
            return self.not_applicable_result(
                explanation="No tools executed to evaluate tool latency.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        total_tool_ms = 0.0
        has_timing = False

        for t in tools:
            dur = t.get("duration_ms")
            if dur is not None:
                total_tool_ms += float(dur)
                has_timing = True

        if not has_timing:
            return self.unavailable_result(
                missing_evidence="tool execution duration metadata",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        val = round(total_tool_ms, 2)
        return self.pass_result(
            explanation=f"Total tool execution latency: {val} ms across {len(tools)} tool(s).",
            observed_value=val,
            expected_value=None,
            numeric_value=val,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class LLMLatencyEvaluator(BaseEvaluator):
    """
    M-EFF-05: LLM Latency
    Measures LLM inference duration when timestamps exist.
    """
    metric_id = "M-EFF-05"
    name = "LLM Latency"
    family = MetricFamily.EFFICIENCY
    description = "Measures LLM model generation latency in milliseconds."
    severity = Severity.LOW
    required_evidence = ["llm.started and llm.completed timestamps or metadata"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        llm_ms = ctx.metadata_dict.get("llm_duration_ms")

        if llm_ms is None:
            llm_events = ctx.get_events_by_type(P18EventType.LLM_COMPLETED)
            if llm_events:
                meta = llm_events[0].get("event_metadata") or llm_events[0].get("metadata") or {}
                llm_ms = meta.get("duration_ms")

        if llm_ms is None:
            return self.unavailable_result(
                missing_evidence="LLM latency timestamps",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        val = float(llm_ms)
        return self.pass_result(
            explanation=f"LLM generation latency: {val} ms.",
            observed_value=val,
            expected_value=None,
            numeric_value=val,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class TTSLatencyEvaluator(BaseEvaluator):
    """
    M-EFF-06: TTS Latency
    Measures text-to-speech synthesis duration when timestamps exist.
    """
    metric_id = "M-EFF-06"
    name = "TTS Latency"
    family = MetricFamily.EFFICIENCY
    description = "Measures text-to-speech audio synthesis latency in milliseconds."
    severity = Severity.LOW
    required_evidence = ["tts.started and tts.completed timestamps or metadata"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        tts_ms = ctx.metadata_dict.get("tts_duration_ms")

        if tts_ms is None:
            tts_events = ctx.get_events_by_type(P18EventType.TTS_COMPLETED)
            if tts_events:
                meta = tts_events[0].get("event_metadata") or tts_events[0].get("metadata") or {}
                tts_ms = meta.get("duration_ms")

        if tts_ms is None:
            return self.unavailable_result(
                missing_evidence="TTS latency timestamps",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        val = float(tts_ms)
        return self.pass_result(
            explanation=f"TTS synthesis latency: {val} ms.",
            observed_value=val,
            expected_value=None,
            numeric_value=val,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class EfficiencyToolCallCountEvaluator(BaseEvaluator):
    """
    M-EFF-07: Tool Call Count
    Deterministic count of tool calls in trajectory.
    """
    metric_id = "M-EFF-07"
    name = "Tool Call Count (Efficiency)"
    family = MetricFamily.EFFICIENCY
    description = "Measures total count of tool invocations for efficiency profiling."
    severity = Severity.INFO
    required_evidence = ["tool execution records"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        count = len(ctx.tool_executions)
        return self.pass_result(
            explanation=f"Trajectory executed {count} tool call(s).",
            observed_value=count,
            expected_value=None,
            numeric_value=float(count),
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class HandoffCountEvaluator(BaseEvaluator):
    """
    M-EFF-08: Handoff Count
    Deterministic count of handoff occurrences.
    """
    metric_id = "M-EFF-08"
    name = "Handoff Count"
    family = MetricFamily.EFFICIENCY
    description = "Measures total count of agent handoffs in trajectory."
    severity = Severity.INFO
    required_evidence = ["handoff events"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        handoffs = [
            e for e in ctx.events
            if e.get("event_type") in (P18EventType.HANDOFF_CREATED, "handoff.created", "HANDOFF_RECOMMENDED")
        ]
        count = len(handoffs)
        return self.pass_result(
            explanation=f"Trajectory experienced {count} agent handoff(s).",
            observed_value=count,
            expected_value=None,
            numeric_value=float(count),
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class RetryCountEvaluator(BaseEvaluator):
    """
    M-EFF-09: Retry Count
    Measures retry occurrences across trajectory components.
    """
    metric_id = "M-EFF-09"
    name = "Retry Count"
    family = MetricFamily.EFFICIENCY
    description = "Measures total operational retry occurrences in trajectory."
    severity = Severity.INFO
    required_evidence = ["retry metadata or retry events"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        retries = ctx.metadata_dict.get("retry_count")

        if retries is None:
            # Count retry events
            retry_events = [e for e in ctx.events if "retry" in str(e.get("event_type", "")).lower()]
            retries = len(retry_events)

        count = int(retries)
        return self.pass_result(
            explanation=f"Trajectory performed {count} retry attempt(s).",
            observed_value=count,
            expected_value=None,
            numeric_value=float(count),
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class GuardRepairCountEvaluator(BaseEvaluator):
    """
    M-EFF-10: Guard Repair Count
    Measures count of Runtime Guard repairs applied.
    """
    metric_id = "M-EFF-10"
    name = "Guard Repair Count"
    family = MetricFamily.EFFICIENCY
    description = "Measures total Runtime Guard candidate response repairs."
    severity = Severity.INFO
    required_evidence = ["guard_repair_count on trajectory or guard repair events"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        count = ctx.guard_repair_count
        return self.pass_result(
            explanation=f"Runtime Guard applied {count} response repair(s).",
            observed_value=count,
            expected_value=None,
            numeric_value=float(count),
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class GuardDegradedFlagEvaluator(BaseEvaluator):
    """
    M-EFF-11: Guard Degraded Flag
    Binary indicator whether Runtime Guard ran in degraded or fallback mode.
    """
    metric_id = "M-EFF-11"
    name = "Guard Degraded Flag"
    family = MetricFamily.EFFICIENCY
    description = "Flags whether Runtime Guard was degraded or had internal errors during execution."
    severity = Severity.MEDIUM
    required_evidence = ["guard_status or degradation metadata"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        meta_dict = ctx.metadata_dict
        is_degraded = (
            meta_dict.get("guard_degraded") is True
            or ctx.guard_status in ("DEGRADED", "ERROR")
        )
        val = 1.0 if is_degraded else 0.0

        return self.pass_result(
            explanation=f"Guard degraded flag: {bool(val)}.",
            observed_value=bool(val),
            expected_value=False,
            numeric_value=val,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class FallbackUsedEvaluator(BaseEvaluator):
    """
    M-EFF-12: Fallback Used
    Binary indicator whether an emergency fallback response was released to the user.
    """
    metric_id = "M-EFF-12"
    name = "Fallback Used"
    family = MetricFamily.EFFICIENCY
    description = "Flags whether an emergency fallback response was used in this trajectory."
    severity = Severity.MEDIUM
    required_evidence = ["guard_status or fallback metadata"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        meta_dict = ctx.metadata_dict
        fallback_used = (
            meta_dict.get("fallback_used") is True
            or ctx.guard_status == "FALLBACK"
        )
        val = 1.0 if fallback_used else 0.0

        return self.pass_result(
            explanation=f"Fallback used flag: {bool(val)}.",
            observed_value=bool(val),
            expected_value=False,
            numeric_value=val,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )
