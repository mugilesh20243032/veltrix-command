"""
VELTRIX P1.8 — Phase 5 Observability & Langfuse Tracing Engine
Combines local request correlation with asynchronous, non-blocking Langfuse export.
Keeps PostgreSQL as authoritative source of truth.
"""

from datetime import datetime, timezone
import logging
import time
from typing import Any, Dict, List, Optional
import uuid

from backend.app.config import settings
from backend.app.observability.config import LangfuseConfig, is_langfuse_enabled
from backend.app.observability.exporter import LangfuseAsyncExporter
from backend.app.observability.models import (
    LangfuseGenerationPayload,
    LangfuseScorePayload,
    LangfuseSpanPayload,
    LangfuseTracePayload,
    utc_iso,
)
from backend.app.observability.privacy import sanitize_payload

logger = logging.getLogger("backend.app.observability.tracing")


class ObservabilityTracer:
    """
    OpenTelemetry & Langfuse Observability & Request Correlation Engine.
    Tracks trace execution IDs across FastAPI requests, Maya agent routing,
    tool executions, LLM latency, Runtime Guard checks, and evaluation runs.
    """

    def __init__(self, config: Optional[LangfuseConfig] = None, exporter: Optional[LangfuseAsyncExporter] = None):
        self.config = config or LangfuseConfig.load()
        self.enabled = self.config.enabled
        self.langfuse_host = self.config.host
        self._exporter = exporter or LangfuseAsyncExporter(config=self.config)

    @property
    def is_enabled(self) -> bool:
        return self.config.enabled or is_langfuse_enabled()

    # -------------------------------------------------------------------------
    # Backward-Compatible Request Correlation (P1.7C)
    # -------------------------------------------------------------------------

    def start_trace(self, request_id: Optional[str] = None, name: str = "maya_request") -> Dict[str, Any]:
        """Starts a correlation trace context for an incoming user request."""
        corr_id = request_id or str(uuid.uuid4())
        return {
            "trace_id": corr_id,
            "name": name,
            "start_time": time.time(),
            "events": [],
        }

    def record_event(self, trace_context: Dict[str, Any], event_name: str, payload: Dict[str, Any]):
        """Records a correlation event within a request trace."""
        if not trace_context:
            return

        event_entry = {
            "event": event_name,
            "timestamp": time.time(),
            "duration_ms": round((time.time() - trace_context["start_time"]) * 1000, 2),
            "payload": sanitize_payload(payload),
        }
        trace_context["events"].append(event_entry)
        logger.info(f"[TRACE {trace_context['trace_id'][:8]}] {event_name}: {payload.get('summary', '')}")

    def end_trace(self, trace_context: Dict[str, Any]) -> Dict[str, Any]:
        """Finalizes a trace context and logs total execution latency."""
        if not trace_context:
            return {}

        total_duration = round((time.time() - trace_context["start_time"]) * 1000, 2)
        trace_context["total_duration_ms"] = total_duration
        logger.info(
            f"[TRACE COMPLETE {trace_context['trace_id'][:8]}] Total latency: {total_duration}ms across {len(trace_context['events'])} steps."
        )
        return trace_context

    # -------------------------------------------------------------------------
    # Phase 5 Authoritative Langfuse Observability Projections
    # -------------------------------------------------------------------------

    def create_trajectory_trace(
        self,
        trajectory_id: str,
        session_id: str,
        turn_id: Optional[int] = None,
        agent_key: Optional[str] = None,
        raw_input: Optional[str] = None,
        response_text: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        tags: Optional[List[str]] = None,
    ) -> str:
        """
        Creates and asynchronously exports a top-level Langfuse Trace for a trajectory.
        Returns the authoritative trace_id.
        """
        trace_id = f"trace_{trajectory_id}" if not trajectory_id.startswith("trace_") else trajectory_id
        if not self.is_enabled:
            return trace_id

        payload = LangfuseTracePayload(
            id=trace_id,
            name=f"trajectory:{trajectory_id}",
            session_id=session_id,
            trajectory_id=trajectory_id,
            turn_id=turn_id,
            agent_key=agent_key,
            release=self.config.release,
            metadata=metadata or {},
            tags=tags or ["veltrix", "p18"],
            input=raw_input,
            output=response_text,
        )

        self._exporter.enqueue(payload.to_ingestion_dict(), trajectory_id=trajectory_id)
        return trace_id

    def record_tool_span(
        self,
        trajectory_id: str,
        tool_name: str,
        duration_ms: float,
        success: bool,
        parameters: Optional[Dict[str, Any]] = None,
        result: Optional[Any] = None,
        tool_execution_id: Optional[str] = None,
        agent_key: Optional[str] = None,
        error_class: Optional[str] = None,
        parent_span_id: Optional[str] = None,
    ) -> Optional[str]:
        """
        Records a tool execution span under the trajectory trace.
        Data minimization: parameters and results are strictly sanitized.
        """
        if not self.is_enabled:
            return None

        trace_id = f"trace_{trajectory_id}" if not trajectory_id.startswith("trace_") else trajectory_id
        span_id = tool_execution_id or f"span_tool_{uuid.uuid4().hex[:8]}"

        meta = {
            "trajectory_id": trajectory_id,
            "tool_name": tool_name,
            "agent_key": agent_key,
            "duration_ms": duration_ms,
            "tool_execution_id": span_id,
        }
        if error_class:
            meta["error_class"] = error_class

        span = LangfuseSpanPayload(
            id=span_id,
            trace_id=trace_id,
            parent_observation_id=parent_span_id,
            name=f"tool:{tool_name}",
            metadata=meta,
            input=parameters,
            output=result,
            level="DEFAULT" if success else "ERROR",
            status_message=None if success else (error_class or "Tool execution failed"),
        )

        self._exporter.enqueue(span.to_ingestion_dict(), trajectory_id=trajectory_id)
        return span_id

    def record_generation_span(
        self,
        trajectory_id: str,
        model: str,
        prompt: Optional[Any] = None,
        completion: Optional[Any] = None,
        duration_ms: Optional[float] = None,
        usage: Optional[Dict[str, int]] = None,
        agent_key: Optional[str] = None,
        parent_span_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[str]:
        """
        Records an LLM generation observation under the trajectory trace.
        """
        if not self.is_enabled:
            return None

        trace_id = f"trace_{trajectory_id}" if not trajectory_id.startswith("trace_") else trajectory_id
        gen_id = f"gen_{uuid.uuid4().hex[:8]}"

        meta = {
            "trajectory_id": trajectory_id,
            "agent_key": agent_key,
            "duration_ms": duration_ms,
            **(metadata or {}),
        }

        gen = LangfuseGenerationPayload(
            id=gen_id,
            trace_id=trace_id,
            parent_observation_id=parent_span_id,
            name=f"llm:{model}",
            model=model,
            input=prompt,
            output=completion,
            usage=usage or {},
            metadata=meta,
        )

        self._exporter.enqueue(gen.to_ingestion_dict(), trajectory_id=trajectory_id)
        return gen_id

    def record_runtime_guard_span(
        self,
        trajectory_id: str,
        guard_status: str,
        failed_checks: List[str],
        duration_ms: float,
        repair_used: bool = False,
        repair_action: Optional[str] = None,
        fallback_used: bool = False,
        blocked: bool = False,
        parent_span_id: Optional[str] = None,
    ) -> Optional[str]:
        """
        Records Runtime Guard outcome metadata under the trajectory trace.
        """
        if not self.is_enabled:
            return None

        trace_id = f"trace_{trajectory_id}" if not trajectory_id.startswith("trace_") else trajectory_id
        span_id = f"span_guard_{uuid.uuid4().hex[:8]}"

        meta = {
            "trajectory_id": trajectory_id,
            "guard_status": guard_status,
            "failed_checks": failed_checks,
            "duration_ms": duration_ms,
            "repair_used": repair_used,
            "repair_action": repair_action,
            "fallback_used": fallback_used,
            "blocked": blocked,
        }

        level = "ERROR" if (blocked or guard_status == "BLOCKED") else ("WARNING" if repair_used else "DEFAULT")

        span = LangfuseSpanPayload(
            id=span_id,
            trace_id=trace_id,
            parent_observation_id=parent_span_id,
            name="runtime_guard",
            metadata=meta,
            output={"guard_status": guard_status, "failed_checks": failed_checks},
            level=level,
        )

        self._exporter.enqueue(span.to_ingestion_dict(), trajectory_id=trajectory_id)
        return span_id

    def record_evaluation_run_span(
        self,
        evaluation_id: str,
        trajectory_id: str,
        evaluator_version: str,
        status: str,
        duration_ms: float,
        metric_count: int,
        failure_count: int,
    ) -> Optional[str]:
        """
        Records an asynchronous evaluation run span under the trajectory trace.
        """
        if not self.is_enabled:
            return None

        trace_id = f"trace_{trajectory_id}" if not trajectory_id.startswith("trace_") else trajectory_id
        span_id = f"span_eval_{evaluation_id[:8]}"

        meta = {
            "evaluation_id": evaluation_id,
            "trajectory_id": trajectory_id,
            "evaluator_version": evaluator_version,
            "status": status,
            "duration_ms": duration_ms,
            "metric_count": metric_count,
            "failure_count": failure_count,
        }

        span = LangfuseSpanPayload(
            id=span_id,
            trace_id=trace_id,
            name=f"evaluation:{evaluator_version}",
            metadata=meta,
            level="ERROR" if failure_count > 0 else "DEFAULT",
        )

        self._exporter.enqueue(span.to_ingestion_dict(), trajectory_id=trajectory_id)
        return span_id

    def record_metric_result(
        self,
        evaluation_id: str,
        trajectory_id: str,
        metric_id: str,
        family: str,
        status: str,
        numeric_value: Optional[float] = None,
        explanation: Optional[str] = None,
        severity: str = "MEDIUM",
        evidence_references: Optional[List[str]] = None,
    ) -> Optional[str]:
        """
        Exports a metric result as a Langfuse score item.
        """
        if not self.is_enabled:
            return None

        trace_id = f"trace_{trajectory_id}" if not trajectory_id.startswith("trace_") else trajectory_id
        score_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{evaluation_id}:{metric_id}"))

        val = 1.0 if status.upper() == "PASS" else (0.0 if status.upper() == "FAIL" else 0.5)

        meta = {
            "evaluation_id": evaluation_id,
            "trajectory_id": trajectory_id,
            "family": family,
            "severity": severity,
            "evidence_references": evidence_references or [],
        }

        score = LangfuseScorePayload(
            id=score_id,
            trace_id=trace_id,
            name=metric_id,
            value=val,
            comment=explanation,
            string_value=status.upper(),
            data_type="NUMERIC" if numeric_value is not None else "CATEGORICAL",
            metadata=meta,
        )

        self._exporter.enqueue(score.to_ingestion_dict(), trajectory_id=trajectory_id)
        return score_id

    def project_trajectory_events(
        self,
        trajectory_id: str,
        session_id: str,
        events: List[Any],
        turn_id: Optional[int] = None,
        agent_key: Optional[str] = None,
        raw_input: Optional[str] = None,
        response: Optional[str] = None,
        guard_status: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[str]:
        """
        Projects an entire completed trajectory and its ordered events into a Langfuse trace
        with sub-spans for STT, normalization, routing, tool executions, and guard results.
        """
        if not self.is_enabled:
            return None

        trace_id = self.create_trajectory_trace(
            trajectory_id=trajectory_id,
            session_id=session_id,
            turn_id=turn_id,
            agent_key=agent_key,
            raw_input=raw_input,
            response_text=response,
            metadata=metadata,
        )

        for ev in events:
            ev_dict = ev if isinstance(ev, dict) else {k: v for k, v in ev.__dict__.items() if not k.startswith("_")}
            ev_type = str(ev_dict.get("event_type", ""))

            # Tool execution
            tool_outputs = ev_dict.get("tool_outputs")
            if tool_outputs and isinstance(tool_outputs, dict):
                self.record_tool_span(
                    trajectory_id=trajectory_id,
                    tool_name=tool_outputs.get("tool_name", "unknown_tool"),
                    duration_ms=tool_outputs.get("duration_ms", 0.0),
                    success=tool_outputs.get("outcome") != "FAILURE",
                    parameters=tool_outputs.get("arguments"),
                    result=tool_outputs.get("result"),
                    agent_key=ev_dict.get("agent_key"),
                )

            # Routing decided
            if "routing" in ev_type.lower():
                obs = ev_dict.get("observation") or {}
                span_id = f"span_routing_{uuid.uuid4().hex[:8]}"
                span = LangfuseSpanPayload(
                    id=span_id,
                    trace_id=trace_id,
                    name="routing",
                    metadata={"initial_agent": ev_dict.get("agent_key"), **obs},
                )
                self._exporter.enqueue(span.to_ingestion_dict(), trajectory_id=trajectory_id)

        # Runtime guard if recorded
        if guard_status:
            self.record_runtime_guard_span(
                trajectory_id=trajectory_id,
                guard_status=guard_status,
                failed_checks=[],
                duration_ms=0.0,
            )

        return trace_id

    def get_health(self) -> Dict[str, Any]:
        """Returns the health status of the observability bridge."""
        exporter_health = self._exporter.get_health()
        return {
            "status": "HEALTHY" if exporter_health.get("enabled") else "DISABLED",
            **exporter_health,
        }

    def flush(self, timeout: float = 2.0) -> bool:
        """Flushes pending exports synchronously."""
        return self._exporter.flush(timeout=timeout)


# Authoritative global singleton tracer instance
global_tracer = ObservabilityTracer()
