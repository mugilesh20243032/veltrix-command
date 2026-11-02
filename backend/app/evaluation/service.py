"""
VELTRIX P1.8 — Evaluation Service
Coordinates asynchronous evaluation job creation, event emission, and trajectory completion hooks.
"""

import logging
from typing import Any, Callable, Dict, List, Optional
import uuid

from sqlalchemy.orm import Session, sessionmaker

from backend.app.config import settings
from backend.app.evaluation.config import is_evaluation_enabled
from backend.app.evaluation.constants import DEFAULT_EVALUATOR_VERSION
from backend.app.models.entities_p18 import EvaluationRunRecord
from backend.app.persistence.service import global_trajectory_persistence
from backend.app.repositories.evaluation_repository import EvaluationRepository
from backend.app.schemas.p18_contracts import (
    P18EventEnvelope,
    P18EventType,
    utc_now,
)

logger = logging.getLogger("backend.app.evaluation.service")


class EvaluationService:
    """Coordinates durable evaluation jobs and lifecycle events."""

    def __init__(self, session_factory=None, event_sink: Optional[Callable[[P18EventEnvelope], Any]] = None):
        self._session_factory = session_factory or global_trajectory_persistence.get_session
        self._event_sink = event_sink

    def get_session(self) -> Session:
        return self._session_factory()

    def enqueue_evaluation(
        self,
        trajectory_id: str,
        evaluator_version: str = DEFAULT_EVALUATOR_VERSION,
        session_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[EvaluationRunRecord]:
        """
        Asynchronously / durably enqueue an evaluation job for a completed trajectory.
        Idempotent: if a job for (trajectory_id, evaluator_version) already exists, returns it.
        Emits evaluation.queued event.
        """
        if not is_evaluation_enabled():
            logger.debug(f"Evaluation disabled; skipping job enqueue for trajectory '{trajectory_id}'.")
            return None

        eff_session_id = session_id or "anon_session"

        try:
            with self.get_session() as session:
                with session.begin():
                    repo = EvaluationRepository(session)
                    run_record = repo.enqueue_run(
                        trajectory_id=trajectory_id,
                        evaluator_version=evaluator_version,
                        evaluation_type="DETERMINISTIC",
                        metadata=metadata,
                    )
                    eval_id = run_record.evaluation_id
                    status = run_record.status

            # Emit evaluation.queued event
            envelope = P18EventEnvelope(
                event_id=str(uuid.uuid4()),
                event_type=P18EventType.EVALUATION_QUEUED,
                schema_version=1,
                timestamp=utc_now(),
                session_id=eff_session_id,
                trajectory_id=trajectory_id,
                turn_id=None,
                agent_key="evaluation_service",
                source="evaluation_service",
                sequence=0,
                payload={
                    "evaluation_id": eval_id,
                    "evaluator_version": evaluator_version,
                    "status": status,
                },
            )

            if self._event_sink:
                self._event_sink(envelope)
            else:
                global_trajectory_persistence.schedule_persist_event(envelope)

            logger.info(
                f"✅ [EVALUATION QUEUED] Trajectory '{trajectory_id}' queued for evaluation "
                f"under version '{evaluator_version}' (run_id: {eval_id})"
            )
            return run_record
        except Exception as e:
            logger.error(f"Failed to enqueue evaluation job for trajectory '{trajectory_id}': {e}", exc_info=True)
            return None

    def get_evaluation_for_trajectory(
        self, trajectory_id: str, evaluator_version: Optional[str] = None
    ) -> Optional[EvaluationRunRecord]:
        """Fetch evaluation run for trajectory."""
        with self.get_session() as session:
            repo = EvaluationRepository(session)
            return repo.get_run_by_trajectory(trajectory_id, evaluator_version)

    def get_evaluation_by_id(self, evaluation_id: str) -> Optional[EvaluationRunRecord]:
        """Fetch evaluation run by evaluation_id."""
        with self.get_session() as session:
            repo = EvaluationRepository(session)
            return repo.get_run(evaluation_id)

    def get_results_for_evaluation(self, evaluation_id: str):
        """Fetch results for evaluation."""
        with self.get_session() as session:
            repo = EvaluationRepository(session)
            return repo.get_results_for_evaluation(evaluation_id)


# Global singleton instance
global_evaluation_service = EvaluationService()
