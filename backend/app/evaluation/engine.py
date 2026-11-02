"""
VELTRIX P1.8 — Phase 4B Evaluation Engine
Coordinates deterministic metric execution over immutable trajectory snapshots,
failure event dispatch, and database persistence.
"""

import logging
from typing import Any, Callable, Dict, List, Optional
import uuid

from sqlalchemy.orm import Session

from backend.app.evaluation.constants import DEFAULT_EVALUATOR_VERSION
from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.registry import EvaluatorRegistry, global_evaluator_registry
from backend.app.models.entities_p18 import EvaluationRunRecord
from backend.app.repositories.trajectory_repository import TrajectoryRepository
from backend.app.schemas.p18_contracts import (
    EvaluationStatus,
    P18EventEnvelope,
    P18EventType,
    utc_now,
)

logger = logging.getLogger("backend.app.evaluation.engine")


class EvaluationEngine:
    """
    Deterministic Evaluation Engine for Phase 4B.
    Analyzes completed trajectories exclusively from structured persisted evidence.
    Emits canonical metric.failed events for failures and produces idempotent result sets.
    """

    def __init__(
        self,
        registry: Optional[EvaluatorRegistry] = None,
        event_sink: Optional[Callable[[P18EventEnvelope], Any]] = None,
    ):
        self.registry = registry or global_evaluator_registry
        self._event_sink = event_sink

    def evaluate_context(
        self,
        ctx: EvaluationContext,
        evaluation_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Evaluate an immutable context in memory without requiring database handles.
        Useful for unit tests, isolated simulations, and pipeline execution.
        """
        eval_id = evaluation_id or str(uuid.uuid4())
        results = self.registry.evaluate_all(ctx)
        result_dicts: List[Dict[str, Any]] = []

        for res in results:
            entry = self.registry.get(res.metric_id)
            fam = entry.family.value if (entry and hasattr(entry.family, "value")) else "UNKNOWN"
            status_str = res.status.value if hasattr(res.status, "value") else str(res.status)
            explanation = res.details.get("explanation") if res.details else None

            r_dict = {
                "result_id": str(uuid.uuid4()),
                "evaluation_id": eval_id,
                "trajectory_id": ctx.trajectory_id,
                "metric_id": res.metric_id,
                "metric_family": fam,
                "status": status_str,
                "numeric_value": res.numeric_value,
                "text_value": res.text_value,
                "explanation": explanation,
                "evidence_references": res.evidence_references,
                "evaluator_version": res.evaluator_version,
                "metadata": res.details or {},
            }
            result_dicts.append(r_dict)

            # Emit canonical metric.failed event strictly when metric status is FAIL
            if res.status == EvaluationStatus.FAIL:
                self._emit_metric_failed_event(
                    evaluation_id=eval_id,
                    trajectory_id=ctx.trajectory_id,
                    session_id=ctx.session_id,
                    metric_id=res.metric_id,
                    metric_family=fam,
                    severity=res.severity.value if hasattr(res.severity, "value") else str(res.severity),
                    status=status_str,
                    explanation=explanation or "Deterministic metric check failed.",
                    evidence_references=res.evidence_references,
                    evaluator_version=res.evaluator_version,
                )

        return result_dicts

    def evaluate_trajectory(
        self,
        run: EvaluationRunRecord,
        session: Session,
    ) -> List[Dict[str, Any]]:
        """
        Primary worker pipeline executor:
        1. Loads trajectory summary and events from persistence.
        2. Constructs immutable EvaluationContext snapshot.
        3. Executes all registered deterministic evaluators.
        4. Emits metric.failed events for failures.
        5. Returns structured result rows for atomic persistence.
        """
        trajectory_repo = TrajectoryRepository(session)
        trajectory = trajectory_repo.get_trajectory(run.trajectory_id)
        events = trajectory_repo.get_events(run.trajectory_id)

        # Construct immutable context
        if trajectory is not None:
            ctx = EvaluationContext.from_trajectory_record(
                trajectory=trajectory,
                events=events,
                metadata=run.run_metadata,
            )
        else:
            # Trajectory summary record might be absent if events only exist
            session_id = events[0].session_id if events else "unknown_session"
            ctx = EvaluationContext(
                trajectory_id=run.trajectory_id,
                session_id=session_id,
                events=tuple(
                    {k: v for k, v in ev.__dict__.items() if not k.startswith("_")}
                    for ev in events
                ),
                metadata=tuple((run.run_metadata or {}).items()),
            )

        return self.evaluate_context(ctx, evaluation_id=run.evaluation_id)

    def _emit_metric_failed_event(
        self,
        evaluation_id: str,
        trajectory_id: str,
        session_id: str,
        metric_id: str,
        metric_family: str,
        severity: str,
        status: str,
        explanation: str,
        evidence_references: List[str],
        evaluator_version: str,
    ) -> None:
        """Dispatches canonical P18EventEnvelope for metric.failed event."""
        # Deterministic event_id ensures idempotency on retries (no duplicate outbox records)
        deterministic_event_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"metric_failed:{evaluation_id}:{metric_id}"))
        envelope = P18EventEnvelope(
            event_id=deterministic_event_id,
            event_type=P18EventType.METRIC_FAILED,
            schema_version=1,
            timestamp=utc_now(),
            session_id=session_id,
            trajectory_id=trajectory_id,
            turn_id=None,
            agent_key="evaluation_engine",
            source="evaluation_engine",
            sequence=0,
            payload={
                "evaluation_id": evaluation_id,
                "trajectory_id": trajectory_id,
                "metric_id": metric_id,
                "metric_family": metric_family,
                "severity": severity,
                "status": status,
                "concise_explanation": explanation,
                "evidence_references": evidence_references,
                "evaluator_version": evaluator_version,
            },
        )

        if self._event_sink:
            try:
                self._event_sink(envelope)
            except Exception as e:
                logger.warning(f"Error dispatching metric.failed to custom event sink: {e}")
        else:
            try:
                from backend.app.persistence.service import global_trajectory_persistence
                global_trajectory_persistence.schedule_persist_event(envelope)
            except Exception as e:
                logger.debug(f"Persistence projection for metric.failed event: {e}")

        # --- Phase 5 Langfuse Metric Failure Projection ---
        try:
            from backend.app.observability import is_langfuse_enabled, global_tracer
            if is_langfuse_enabled():
                global_tracer.record_metric_result(
                    evaluation_id=evaluation_id,
                    trajectory_id=trajectory_id,
                    metric_id=metric_id,
                    family=metric_family,
                    status=status,
                    explanation=explanation,
                    severity=severity,
                    evidence_references=evidence_references,
                )
        except Exception as obs_err:
            logger.debug(f"Langfuse metric failure projection notice (ignored): {obs_err}")


# Authoritative global singleton engine instance
global_evaluation_engine = EvaluationEngine()
