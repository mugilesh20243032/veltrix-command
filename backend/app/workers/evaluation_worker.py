"""
VELTRIX P1.8 — Phase 4C Hardened Evaluation Worker
Asynchronous background worker discovering and processing durable evaluation jobs
with operational resilience, bounded lease renewal, graceful shutdown, and database failure isolation.
"""

import asyncio
from datetime import datetime, timezone
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional
import uuid

from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.evaluation.config import is_evaluation_enabled
from backend.app.evaluation.constants import (
    DEFAULT_EVALUATOR_VERSION,
    PLACEHOLDER_EXPLANATION,
    PLACEHOLDER_METRIC_FAMILY,
    PLACEHOLDER_METRIC_ID,
    PLACEHOLDER_STATUS,
)
from backend.app.models.entities_p18 import EvaluationRunRecord
from backend.app.repositories.evaluation_repository import EvaluationRepository
from backend.app.schemas.p18_contracts import (
    P18EventEnvelope,
    P18EventType,
    utc_now,
)

logger = logging.getLogger("backend.app.workers.evaluation")


class EvaluationWorker:
    """
    Background worker that polls, claims, and processes durable evaluation jobs.
    Ensures safe database locking, idempotent execution, retry recovery, bounded lease renewal,
    and graceful shutdown.
    """

    def __init__(
        self,
        session_factory,
        worker_id: Optional[str] = None,
        batch_size: int = 1,
        poll_interval_seconds: float = 0.5,
        lock_timeout_seconds: int = 60,
        pipeline_executor: Optional[Callable[[EvaluationRunRecord, Session], List[Dict[str, Any]]]] = None,
        event_sink: Optional[Callable[[P18EventEnvelope], Any]] = None,
    ):
        self.session_factory = session_factory
        self.worker_id = worker_id or f"eval_worker_{uuid.uuid4().hex[:8]}"
        self.batch_size = max(1, batch_size)
        self.poll_interval_seconds = poll_interval_seconds
        self.lock_timeout_seconds = lock_timeout_seconds
        self._pipeline_executor = pipeline_executor or self._default_pipeline
        self._event_sink = event_sink
        self._is_running = False
        self._stop_requested = False
        self._loop_task: Optional[asyncio.Task] = None
        self._current_run_in_progress: Optional[str] = None

        # Health & Telemetry State
        self._processed_count: int = 0
        self._success_count: int = 0
        self._error_count: int = 0
        self._last_successful_at: Optional[datetime] = None
        self._last_error: Optional[str] = None
        self._consecutive_db_errors: int = 0

    def _default_pipeline(
        self, run: EvaluationRunRecord, session: Session
    ) -> List[Dict[str, Any]]:
        """
        Phase 4B authoritative deterministic evaluation pipeline.
        Executes the registered deterministic-v1 metric suite over trajectory evidence.
        Falls back to Phase 4A placeholder only for synthetic infrastructure verification runs.
        """
        from backend.app.repositories.trajectory_repository import TrajectoryRepository
        traj_repo = TrajectoryRepository(session)
        traj = traj_repo.get_trajectory(run.trajectory_id)
        events = traj_repo.get_events(run.trajectory_id)

        if (
            traj is None
            and not events
            and (
                run.trajectory_id.startswith("traj_eval_path_")
                or run.evaluation_type == "PLACEHOLDER"
                or (run.run_metadata and run.run_metadata.get("pipeline") == "placeholder")
            )
        ):
            return self._default_placeholder_pipeline(run, session)

        from backend.app.evaluation.engine import global_evaluation_engine
        return global_evaluation_engine.evaluate_trajectory(run, session)

    def _default_placeholder_pipeline(
        self, run: EvaluationRunRecord, session: Session
    ) -> List[Dict[str, Any]]:
        """
        Phase 4A placeholder evaluation pipeline for synthetic infrastructure verification.
        """
        return [
            {
                "result_id": str(uuid.uuid4()),
                "metric_id": PLACEHOLDER_METRIC_ID,
                "metric_family": PLACEHOLDER_METRIC_FAMILY,
                "status": PLACEHOLDER_STATUS.value if hasattr(PLACEHOLDER_STATUS, "value") else str(PLACEHOLDER_STATUS),
                "numeric_value": None,
                "text_value": "NO_EVALUATORS_REGISTERED",
                "explanation": PLACEHOLDER_EXPLANATION,
                "evidence_references": [],
                "evaluator_version": run.evaluator_version,
                "metadata": {
                    "phase": "4A",
                    "infrastructure_verified": True,
                    "pipeline": "placeholder",
                },
            }
        ]

    def _emit_event(
        self,
        event_type: P18EventType,
        trajectory_id: str,
        payload: Dict[str, Any],
        session_id: str = "eval_session",
    ) -> None:
        """Helper to create and dispatch a canonical P18EventEnvelope."""
        # Use deterministic event_id for metric failure or run status lifecycle
        eval_id = payload.get("evaluation_id", "unknown")
        metric_id = payload.get("metric_id")
        if metric_id:
            event_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{event_type.value}:{eval_id}:{metric_id}"))
        else:
            attempt = payload.get("attempt", 0)
            event_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{event_type.value}:{eval_id}:{attempt}"))

        envelope = P18EventEnvelope(
            event_id=event_id,
            event_type=event_type,
            schema_version=1,
            timestamp=utc_now(),
            session_id=session_id,
            trajectory_id=trajectory_id,
            turn_id=None,
            agent_key="evaluation_worker",
            source="evaluation_worker",
            sequence=0,
            payload=payload,
        )

        if self._event_sink:
            try:
                self._event_sink(envelope)
            except Exception as e:
                logger.warning(f"Error in custom event sink: {e}")
        else:
            try:
                from backend.app.persistence.service import global_trajectory_persistence
                global_trajectory_persistence.schedule_persist_event(envelope)
            except Exception as e:
                logger.debug(f"Persistence projection for evaluation event notice: {e}")

    def process_one_batch(self) -> int:
        """
        Synchronously claim and process up to batch_size available evaluation jobs.
        Returns the number of jobs processed.
        Recovers gracefully from transient database outages with bounded backoff.
        """
        if not is_evaluation_enabled():
            logger.debug("Evaluation subsystem disabled via P18_EVALUATION feature flag.")
            return 0

        claimed_runs: List[EvaluationRunRecord] = []
        try:
            with self.session_factory() as session:
                repo = EvaluationRepository(session)
                claimed_runs = repo.claim_next_run(
                    worker_id=self.worker_id,
                    batch_size=self.batch_size,
                    lock_timeout_seconds=self.lock_timeout_seconds,
                )
                session.commit()
                self._consecutive_db_errors = 0
        except (OperationalError, DBAPIError, Exception) as db_exc:
            self._consecutive_db_errors += 1
            self._last_error = f"Database outage during claim: {db_exc}"
            backoff_s = min(2.0, 0.2 * self._consecutive_db_errors)
            logger.warning(
                f"Evaluation worker '{self.worker_id}' encountered database error during claim: {db_exc}. Backing off {backoff_s:.1f}s.",
                extra={
                    "worker_id": self.worker_id,
                    "database_error": str(db_exc),
                    "consecutive_db_errors": self._consecutive_db_errors,
                },
            )
            time.sleep(backoff_s)
            return 0

        if not claimed_runs:
            return 0

        processed = 0
        for idx, run in enumerate(claimed_runs):
            if self._stop_requested:
                logger.info(
                    f"Worker '{self.worker_id}' stop requested. Releasing remaining {len(claimed_runs) - idx} claimed jobs."
                )
                try:
                    with self.session_factory() as session:
                        repo = EvaluationRepository(session)
                        for remaining_run in claimed_runs[idx:]:
                            repo.release_claim(remaining_run.evaluation_id, self.worker_id)
                        session.commit()
                except Exception as rel_exc:
                    logger.warning(f"Error releasing claims during worker shutdown: {rel_exc}")
                break

            self._process_single_run(run.evaluation_id)
            processed += 1

        return processed

    def _process_single_run(self, evaluation_id: str) -> None:
        """
        Execute evaluation run lifecycle with structured logging, lease renewal heartbeat,
        and failure isolation.
        """
        start_t = time.perf_counter()
        self._current_run_in_progress = evaluation_id
        trajectory_id = "unknown"
        evaluator_version = DEFAULT_EVALUATOR_VERSION
        attempt = 1
        queue_age_ms = 0.0

        try:
            with self.session_factory() as session:
                repo = EvaluationRepository(session)
                run = repo.get_run(evaluation_id)
                if not run:
                    self._current_run_in_progress = None
                    return

                trajectory_id = run.trajectory_id
                evaluator_version = run.evaluator_version
                attempt = run.attempt
                if run.created_at:
                    now = utc_now()
                    queue_age_ms = max(0.0, (now - run.created_at).total_seconds() * 1000.0)

                # 1. Transition to RUNNING
                repo.transition_to_running(evaluation_id, worker_id=self.worker_id)
                session.commit()

            # 2. Emit evaluation.started
            self._emit_event(
                event_type=P18EventType.EVALUATION_STARTED,
                trajectory_id=trajectory_id,
                payload={
                    "evaluation_id": evaluation_id,
                    "evaluator_version": evaluator_version,
                    "worker_id": self.worker_id,
                    "attempt": attempt,
                },
            )

            # 3. Setup background lease renewal heartbeat for long-running evaluation
            stop_heartbeat = threading.Event()
            renewal_failed = threading.Event()

            def _heartbeat_worker():
                # Heartbeat runs every 1/3 of the lock timeout, minimum 1 second
                interval = max(1.0, float(self.lock_timeout_seconds) / 3.0)
                while not stop_heartbeat.wait(interval):
                    try:
                        with self.session_factory() as hb_session:
                            hb_repo = EvaluationRepository(hb_session)
                            renewed = hb_repo.renew_lease(
                                evaluation_id=evaluation_id,
                                worker_id=self.worker_id,
                                extension_seconds=self.lock_timeout_seconds,
                            )
                            hb_session.commit()
                            if not renewed:
                                logger.warning(
                                    f"Lease renewal rejected for evaluation '{evaluation_id}' owned by '{self.worker_id}'."
                                )
                                renewal_failed.set()
                                break
                    except Exception as hb_exc:
                        logger.warning(f"Error in lease renewal heartbeat: {hb_exc}")

            hb_thread = threading.Thread(target=_heartbeat_worker, daemon=True, name=f"hb_{evaluation_id[:8]}")
            hb_thread.start()

            # 4. Execute evaluation pipeline
            results: List[Dict[str, Any]] = []
            pipeline_exc: Optional[Exception] = None
            try:
                with self.session_factory() as session:
                    repo = EvaluationRepository(session)
                    run_active = repo.get_run(evaluation_id)
                    results = self._pipeline_executor(run_active, session)
            except Exception as e:
                pipeline_exc = e
            finally:
                stop_heartbeat.set()
                hb_thread.join(timeout=1.0)

            if renewal_failed.is_set():
                raise RuntimeError(
                    f"Evaluation worker '{self.worker_id}' lost lease during execution of '{evaluation_id}'."
                )

            if pipeline_exc:
                raise pipeline_exc

            # 5. Persist completion
            duration_ms = (time.perf_counter() - start_t) * 1000.0
            with self.session_factory() as session:
                repo = EvaluationRepository(session)
                repo.complete_run(evaluation_id, results)
                session.commit()

            # 5b. Phase 6A: Asynchronous Failure Pattern Detection
            try:
                failed_results = [r for r in results if str(r.get("status", "")).upper() == "FAIL"]
                if failed_results:
                    from backend.app.intelligence.pattern_detector import global_pattern_detector
                    from backend.app.repositories.trajectory_repository import TrajectoryRepository
                    with self.session_factory() as session:
                        traj_repo = TrajectoryRepository(session)
                        traj_rec = traj_repo.get_trajectory(trajectory_id)
                        sess_id = traj_rec.session_id if traj_rec else None
                        agent_key = traj_rec.final_agent_key if traj_rec else None
                        turn_id = traj_rec.turn_id if traj_rec else None

                        for f in failed_results:
                            rec = global_pattern_detector.record_failure(
                                session=session,
                                evaluation_id=evaluation_id,
                                trajectory_id=trajectory_id,
                                session_id=sess_id,
                                turn_id=turn_id,
                                metric_id=f.get("metric_id", "UNKNOWN"),
                                metric_family=f.get("metric_family", "system"),
                                evaluator_version=evaluator_version,
                                agent_key=agent_key,
                                severity=str(f.get("severity", "MEDIUM")),
                                evidence_references=f.get("evidence_references"),
                                metadata=f.get("details") or {},
                            )
                            pat = global_pattern_detector.process_failure(session=session, failure_record=rec)
                            if pat and pat.status in ("VALIDATED", "CONFIRMED"):
                                try:
                                    from backend.app.intelligence.reflection_engine import global_reflection_engine
                                    global_reflection_engine.reflect_on_pattern(session=session, pattern_id=pat.pattern_id)
                                except Exception as ref_err:
                                    logger.debug(f"Non-blocking reflection error for pattern {pat.pattern_id}: {ref_err}")
                        session.commit()
            except Exception as pe:
                logger.warning(f"Non-blocking Phase 6A pattern detection error for {evaluation_id}: {pe}")

            # 6. Emit evaluation.completed
            self._emit_event(
                event_type=P18EventType.EVALUATION_COMPLETED,
                trajectory_id=trajectory_id,
                payload={
                    "evaluation_id": evaluation_id,
                    "evaluator_version": evaluator_version,
                    "worker_id": self.worker_id,
                    "status": "COMPLETED",
                    "results_count": len(results),
                    "duration_ms": round(duration_ms, 2),
                },
            )

            self._processed_count += 1
            self._success_count += 1
            self._last_successful_at = utc_now()

            # 7. Phase 5 Langfuse Evaluation Run Projection (asynchronous, non-blocking)
            try:
                from backend.app.observability import is_langfuse_enabled, global_tracer
                if is_langfuse_enabled():
                    failure_count = sum(1 for r in results if str(r.get("status", "")).upper() == "FAIL")
                    global_tracer.record_evaluation_run_span(
                        evaluation_id=evaluation_id,
                        trajectory_id=trajectory_id,
                        evaluator_version=evaluator_version,
                        status="COMPLETED",
                        duration_ms=round(duration_ms, 2),
                        metric_count=len(results),
                        failure_count=failure_count,
                    )
                    for r in results:
                        global_tracer.record_metric_result(
                            evaluation_id=evaluation_id,
                            trajectory_id=trajectory_id,
                            metric_id=r.get("metric_id", "M-UNKNOWN"),
                            family=r.get("metric_family", "UNKNOWN"),
                            status=str(r.get("status", "NOT_CHECKED")),
                            numeric_value=r.get("numeric_value"),
                            explanation=r.get("explanation"),
                        )
            except Exception as obs_e:
                logger.debug(f"Langfuse evaluation run projection notice (ignored): {obs_e}")

            logger.info(
                "Evaluation run completed successfully",
                extra={
                    "worker_id": self.worker_id,
                    "evaluation_id": evaluation_id,
                    "trajectory_id": trajectory_id,
                    "evaluator_version": evaluator_version,
                    "attempt": attempt,
                    "lease_state": "RUNNING",
                    "status": "COMPLETED",
                    "duration_ms": round(duration_ms, 2),
                    "queue_age_ms": round(queue_age_ms, 2),
                    "metric_count": len(results),
                },
            )

        except Exception as exc:
            duration_ms = (time.perf_counter() - start_t) * 1000.0
            err_msg = str(exc)
            self._processed_count += 1
            self._error_count += 1
            self._last_error = err_msg

            # Differentiate transient vs permanent failure
            is_permanent = any(
                term in err_msg.lower()
                for term in ["invalid format", "schema corruption", "malformed", "not found", "valueerror"]
            )
            failure_class = "PERMANENT_FAILURE" if is_permanent else "TRANSIENT_FAILURE"

            logger.error(
                f"Error processing evaluation run '{evaluation_id}': {err_msg}",
                extra={
                    "worker_id": self.worker_id,
                    "evaluation_id": evaluation_id,
                    "trajectory_id": trajectory_id,
                    "evaluator_version": evaluator_version,
                    "attempt": attempt,
                    "lease_state": "RUNNING",
                    "status": "FAILED",
                    "failure_class": failure_class,
                    "duration_ms": round(duration_ms, 2),
                    "queue_age_ms": round(queue_age_ms, 2),
                },
                exc_info=True,
            )

            try:
                with self.session_factory() as session:
                    repo = EvaluationRepository(session)
                    repo.fail_run(
                        evaluation_id=evaluation_id,
                        error_message=err_msg,
                        failure_class=failure_class,
                    )
                    session.commit()
            except Exception as fail_db_exc:
                logger.error(f"Failed to persist failure status for run '{evaluation_id}': {fail_db_exc}")

            # Emit failure notification event
            self._emit_event(
                event_type=P18EventType.METRIC_FAILED,
                trajectory_id=trajectory_id,
                payload={
                    "evaluation_id": evaluation_id,
                    "evaluator_version": evaluator_version,
                    "worker_id": self.worker_id,
                    "attempt": attempt,
                    "error": err_msg,
                    "failure_class": failure_class,
                },
            )

            # Phase 5 Langfuse Evaluation Failure Projection
            try:
                from backend.app.observability import is_langfuse_enabled, global_tracer
                if is_langfuse_enabled():
                    global_tracer.record_evaluation_run_span(
                        evaluation_id=evaluation_id,
                        trajectory_id=trajectory_id,
                        evaluator_version=evaluator_version,
                        status="FAILED",
                        duration_ms=round(duration_ms, 2),
                        metric_count=0,
                        failure_count=1,
                    )
            except Exception as obs_e:
                logger.debug(f"Langfuse evaluation error projection notice (ignored): {obs_e}")
        finally:
            self._current_run_in_progress = None

    async def run_loop(self) -> None:
        """Asynchronous worker polling loop."""
        self._is_running = True
        self._stop_requested = False
        logger.info(f"🚀 Evaluation worker '{self.worker_id}' started.")

        try:
            while not self._stop_requested:
                processed_count = await asyncio.to_thread(self.process_one_batch)
                if processed_count == 0:
                    await asyncio.sleep(self.poll_interval_seconds)
                else:
                    await asyncio.sleep(0.01)
        except asyncio.CancelledError:
            logger.info(f"Evaluation worker '{self.worker_id}' cancelled.")
        finally:
            self._is_running = False
            logger.info(f"🛑 Evaluation worker '{self.worker_id}' stopped.")

    @property
    def is_running(self) -> bool:
        """Indicates whether the worker loop is actively running."""
        return self._is_running

    async def start(self) -> asyncio.Task:
        """Asynchronously start the worker loop."""
        return self.start_in_background()

    async def run_single_cycle(self) -> bool:
        """Executes a single polling and processing cycle for testing or manual triggers."""
        count = await asyncio.to_thread(self.process_one_batch)
        return count > 0

    def start_in_background(self) -> asyncio.Task:
        """Start worker loop as an asyncio background task."""
        self._is_running = True
        self._loop_task = asyncio.create_task(self.run_loop())
        return self._loop_task

    async def stop(self, timeout: float = 5.0) -> None:
        """Request graceful shutdown of the worker loop."""
        self._stop_requested = True
        if self._loop_task and not self._loop_task.done():
            try:
                await asyncio.wait_for(self._loop_task, timeout=timeout)
            except asyncio.TimeoutError:
                logger.warning(f"Evaluation worker '{self.worker_id}' stop timed out; cancelling task.")
                self._loop_task.cancel()
                try:
                    await self._loop_task
                except asyncio.CancelledError:
                    pass

    def get_health(self) -> Dict[str, Any]:
        """
        Exposes internal worker health and queue telemetry for operational observability and Insight.
        """
        queue_telemetry = {}
        try:
            with self.session_factory() as session:
                repo = EvaluationRepository(session)
                queue_telemetry = repo.get_queue_telemetry()
        except Exception as e:
            queue_telemetry = {"error": str(e)}

        return {
            "worker_id": self.worker_id,
            "status": "RUNNING" if self._is_running else "STOPPED",
            "is_running": self._is_running,
            "stop_requested": self._stop_requested,
            "current_run_in_progress": self._current_run_in_progress,
            "processed_count": self._processed_count,
            "success_count": self._success_count,
            "error_count": self._error_count,
            "last_successful_evaluation": (
                self._last_successful_at.isoformat() if self._last_successful_at else None
            ),
            "last_worker_error": self._last_error,
            "queue_telemetry": queue_telemetry,
        }
