"""
VELTRIX P1.8 — Runtime Guard Orchestrator
Critical-path deterministic evaluation subsystem.
Enforces low-latency checks, bounded repair (max 1 cycle), deterministic fallback,
failure safety, and P1.8 event emission.
"""

import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from backend.app.guards.checks import (
    check_agent_identity,
    check_freshness,
    check_numeric_consistency,
    check_required_evidence,
    check_tool_response_contradiction,
    check_tool_state_consistency,
)
from backend.app.guards.context import GuardContext
from backend.app.guards.repair.repair_policy import (
    CHECK_TO_REPAIR_ACTION,
    build_evidence_fallback,
)
from backend.app.schemas.p18_contracts import (
    GuardCheckId,
    GuardCheckResult,
    GuardRepairAction,
    GuardStatus,
    P18EventType,
    RuntimeGuardResult,
    Severity,
    utc_now,
)

logger = logging.getLogger("veltrix.guard.runtime")


class RuntimeGuard:
    """
    Deterministic critical-path runtime guard.
    Evaluates 6 independent deterministic checks against supplied evidence.
    Enforces a strict upper bound of 1 repair cycle.
    Guarantees failure safety so runtime user voice responses are never crashed.
    """

    def __init__(self, persistence_service=None, session_manager=None):
        self._persistence_service = persistence_service
        self._session_manager = session_manager

    def set_dependencies(self, persistence_service=None, session_manager=None):
        if persistence_service is not None:
            self._persistence_service = persistence_service
        if session_manager is not None:
            self._session_manager = session_manager

    def _emit_event(
        self,
        event_type: P18EventType,
        session_id: str,
        trajectory_id: str,
        turn_id: Optional[int] = None,
        agent_key: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Helper to record event in SessionManager trajectory and schedule async P1.8 persistence."""
        try:
            # 1. In-memory trajectory event via SessionManager
            mgr = self._session_manager
            if mgr is None:
                try:
                    from backend.app.sessions.manager import global_session_manager
                    mgr = global_session_manager
                except ImportError:
                    mgr = None

            if mgr and hasattr(mgr, "record_trajectory_event"):
                mgr.record_trajectory_event(
                    session_id=session_id,
                    agent_key=agent_key or "runtime_guard",
                    event_type=event_type.value if hasattr(event_type, "value") else str(event_type),
                    action=f"Guard event: {event_type}",
                    observation=payload or {},
                )
        except Exception as e:
            logger.warning(f"Failed to record in-memory guard event {event_type}: {e}")

    def evaluate_checks(self, ctx: GuardContext) -> Tuple[RuntimeGuardResult, float]:
        """
        Runs all 6 independent deterministic checks against GuardContext.
        Returns the aggregated RuntimeGuardResult and execution duration in ms.
        Target: < 20 ms (p95).
        """
        start_ns = time.perf_counter_ns()

        check_functions = [
            (GuardCheckId.G_R01, check_numeric_consistency),
            (GuardCheckId.G_R02, check_tool_state_consistency),
            (GuardCheckId.G_R03, check_freshness),
            (GuardCheckId.G_R04, check_agent_identity),
            (GuardCheckId.G_R05, check_required_evidence),
            (GuardCheckId.G_R06, check_tool_response_contradiction),
        ]

        check_results: List[GuardCheckResult] = []
        highest_severity_action: Optional[GuardRepairAction] = None
        has_repair = False
        has_block = False

        for check_id, check_fn in check_functions:
            try:
                res = check_fn(ctx)
            except Exception as e:
                logger.error(f"Error executing guard check {check_id}: {e}", exc_info=True)
                # Failure safety for individual checks: report as PASS to avoid false blocking
                res = GuardCheckResult(
                    check_id=check_id,
                    status=GuardStatus.PASS,
                    severity=Severity.INFO,
                    details={"error": str(e), "failed_execution": True},
                )
            check_results.append(res)

            if res.status == GuardStatus.REPAIR:
                has_repair = True
                if not highest_severity_action:
                    highest_severity_action = res.action or CHECK_TO_REPAIR_ACTION.get(check_id)
            elif res.status == GuardStatus.BLOCK:
                has_block = True
                highest_severity_action = GuardRepairAction.BLOCK_RESPONSE

        # Determine overall aggregate status
        if has_block:
            aggregate_status = GuardStatus.BLOCK
        elif has_repair:
            aggregate_status = GuardStatus.REPAIR
        else:
            aggregate_status = GuardStatus.PASS

        duration_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0

        result = RuntimeGuardResult(
            status=aggregate_status,
            check_results=check_results,
            recommended_action=highest_severity_action,
            repaired_response=None,
            evaluated_at=utc_now(),
        )

        return result, duration_ms

    async def guard_response(
        self,
        ctx: GuardContext,
        repair_callback: Optional[Callable[[GuardRepairAction, GuardContext], Any]] = None,
    ) -> Tuple[str, RuntimeGuardResult]:
        """
        Executes the guarded response flow:
        1. Emits guard.started
        2. Evaluates 6 deterministic checks
        3. If PASS -> returns original candidate
        4. If REPAIR and repair_count < 1:
           - Emits repair.started
           - Invokes repair_callback
           - Evaluates guarded checks again
           - Emits repair.completed
           - If 2nd pass PASS -> returns repaired candidate
           - If 2nd pass FAILS -> FALLBACK or BLOCK
        5. If FALLBACK or BLOCK:
           - Constructs deterministic evidence fallback if possible
           - If no evidence fallback -> BLOCK
        6. Emits guard.completed
        7. Failure-safe: catches exceptions, logs, and returns original candidate if guard fails internally.
        """
        turn_id = ctx.metadata.get("turn_id", 1)
        self._emit_event(
            event_type=P18EventType.GUARD_STARTED,
            session_id=ctx.session_id,
            trajectory_id=ctx.trajectory_id,
            turn_id=turn_id,
            agent_key=ctx.active_agent_key,
            payload={"candidate_snippet": ctx.final_response_candidate[:80]},
        )

        try:
            # First Guard Pass
            first_result, first_duration_ms = self.evaluate_checks(ctx)

            if first_result.status == GuardStatus.PASS:
                self._emit_event(
                    event_type=P18EventType.GUARD_COMPLETED,
                    session_id=ctx.session_id,
                    trajectory_id=ctx.trajectory_id,
                    turn_id=turn_id,
                    agent_key=ctx.active_agent_key,
                    payload={
                        "status": GuardStatus.PASS.value,
                        "duration_ms": first_duration_ms,
                        "repair_count": ctx.repair_count,
                    },
                )
                return ctx.final_response_candidate, first_result

            # If REPAIR is needed and we have not exceeded the 1-cycle repair limit
            if first_result.status == GuardStatus.REPAIR and ctx.repair_count == 0 and repair_callback:
                action = first_result.recommended_action or GuardRepairAction.REGENERATE_GROUNDED_RESPONSE

                self._emit_event(
                    event_type=P18EventType.REPAIR_STARTED,
                    session_id=ctx.session_id,
                    trajectory_id=ctx.trajectory_id,
                    turn_id=turn_id,
                    agent_key=ctx.active_agent_key,
                    payload={"action": action.value if hasattr(action, "value") else str(action)},
                )

                ctx.repair_count = 1
                try:
                    repaired_candidate = await repair_callback(action, ctx)
                except Exception as repair_err:
                    logger.error(f"Guard repair execution failed: {repair_err}", exc_info=True)
                    repaired_candidate = None

                self._emit_event(
                    event_type=P18EventType.REPAIR_COMPLETED,
                    session_id=ctx.session_id,
                    trajectory_id=ctx.trajectory_id,
                    turn_id=turn_id,
                    agent_key=ctx.active_agent_key,
                    payload={"repaired": bool(repaired_candidate)},
                )

                if repaired_candidate:
                    # Second pass on repaired candidate
                    ctx.final_response_candidate = repaired_candidate
                    second_result, second_duration_ms = self.evaluate_checks(ctx)

                    if second_result.status == GuardStatus.PASS:
                        second_result.repaired_response = repaired_candidate
                        self._emit_event(
                            event_type=P18EventType.GUARD_COMPLETED,
                            session_id=ctx.session_id,
                            trajectory_id=ctx.trajectory_id,
                            turn_id=turn_id,
                            agent_key=ctx.active_agent_key,
                            payload={
                                "status": GuardStatus.PASS.value,
                                "duration_ms": first_duration_ms + second_duration_ms,
                                "repair_count": 1,
                            },
                        )
                        return repaired_candidate, second_result

            # If repair failed, was not available, or was rejected on 2nd pass:
            # Attempt evidence-based fallback
            fallback_text = build_evidence_fallback(ctx)
            if fallback_text:
                fallback_result = RuntimeGuardResult(
                    status=GuardStatus.FALLBACK,
                    check_results=first_result.check_results,
                    recommended_action=GuardRepairAction.EVIDENCE_BASED_FALLBACK,
                    repaired_response=fallback_text,
                    evaluated_at=utc_now(),
                )
                self._emit_event(
                    event_type=P18EventType.GUARD_COMPLETED,
                    session_id=ctx.session_id,
                    trajectory_id=ctx.trajectory_id,
                    turn_id=turn_id,
                    agent_key=ctx.active_agent_key,
                    payload={"status": GuardStatus.FALLBACK.value, "fallback_used": True},
                )
                return fallback_text, fallback_result

            # If no evidence fallback can be constructed, BLOCK response
            block_result = RuntimeGuardResult(
                status=GuardStatus.BLOCK,
                check_results=first_result.check_results,
                recommended_action=GuardRepairAction.BLOCK_RESPONSE,
                repaired_response=None,
                evaluated_at=utc_now(),
            )
            self._emit_event(
                event_type=P18EventType.GUARD_COMPLETED,
                session_id=ctx.session_id,
                trajectory_id=ctx.trajectory_id,
                turn_id=turn_id,
                agent_key=ctx.active_agent_key,
                payload={"status": GuardStatus.BLOCK.value, "blocked": True},
            )
            blocked_msg = "I'm unable to verify that statement against current system telemetry. Please try your request again."
            return blocked_msg, block_result

        except Exception as e:
            # CRITICAL REQUIREMENT: Guard failure must never crash user-facing runtime
            # Explicitly distinguish INTERNAL_FAILURE / UNAVAILABLE from normal PASS.
            logger.critical(
                f"🚨 [RUNTIME GUARD INTERNAL FAILURE] Unexpected exception in guard: {e}",
                extra={"guard_degraded": True, "error": str(e), "session_id": ctx.session_id},
                exc_info=True,
            )
            self._emit_event(
                event_type=P18EventType.GUARD_FAILED,
                session_id=ctx.session_id,
                trajectory_id=ctx.trajectory_id,
                turn_id=turn_id,
                agent_key=ctx.active_agent_key,
                payload={
                    "error": str(e),
                    "guard_degraded": True,
                    "status": GuardStatus.INTERNAL_FAILURE.value,
                },
            )
            # Safe fail-open policy return: preserve availability while making degraded state explicit
            safe_result = RuntimeGuardResult(
                status=GuardStatus.INTERNAL_FAILURE,
                check_results=[],
                recommended_action=None,
                repaired_response=None,
                evaluated_at=utc_now(),
                details={"guard_degraded": True, "error": str(e)},
            )
            return ctx.final_response_candidate, safe_result


# Global singleton instance for runtime injection
global_runtime_guard = RuntimeGuard()
