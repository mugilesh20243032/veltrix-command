"""
VELTRIX P1.8 — Evaluation Repository
Data access layer for durable evaluation runs, jobs, and metric results.
"""

from datetime import datetime, timedelta
import logging
from typing import Any, Dict, List, Optional
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.app.evaluation.constants import DEFAULT_EVALUATOR_VERSION
from backend.app.models.entities_p18 import (
    EvaluationResultRecord,
    EvaluationRunRecord,
    generate_uuid,
    utc_now,
)

logger = logging.getLogger(__name__)


class EvaluationRepository:
    """Manages persistent evaluation runs, lifecycle transitions, and metric results."""

    def __init__(self, session: Session):
        self.session = session

    def get_run(self, evaluation_id: str) -> Optional[EvaluationRunRecord]:
        """Fetch evaluation run by its primary key evaluation_id."""
        return self.session.get(EvaluationRunRecord, evaluation_id)

    def get_run_by_trajectory(
        self, trajectory_id: str, evaluator_version: Optional[str] = None
    ) -> Optional[EvaluationRunRecord]:
        """
        Fetch evaluation run for a given trajectory.
        If evaluator_version is supplied, matches exact evaluator_version;
        otherwise returns the latest run for the trajectory.
        """
        stmt = select(EvaluationRunRecord).where(EvaluationRunRecord.trajectory_id == trajectory_id)
        if evaluator_version:
            stmt = stmt.where(EvaluationRunRecord.evaluator_version == evaluator_version)
        stmt = stmt.order_by(EvaluationRunRecord.created_at.desc())
        return self.session.execute(stmt).scalars().first()

    def get_runs_for_trajectory(self, trajectory_id: str) -> List[EvaluationRunRecord]:
        """Fetch all evaluation runs for a given trajectory."""
        stmt = select(EvaluationRunRecord).where(
            EvaluationRunRecord.trajectory_id == trajectory_id
        ).order_by(EvaluationRunRecord.created_at.desc())
        return list(self.session.execute(stmt).scalars().all())

    def enqueue_run(
        self,
        trajectory_id: str,
        evaluator_version: str = DEFAULT_EVALUATOR_VERSION,
        evaluation_type: str = "DETERMINISTIC",
        metadata: Optional[Dict[str, Any]] = None,
        max_attempts: int = 3,
    ) -> EvaluationRunRecord:
        """
        Durable and idempotent evaluation job creation.
        Guarantees that for the same (trajectory_id, evaluator_version),
        only one authoritative evaluation run exists.
        """
        existing = self.get_run_by_trajectory(trajectory_id, evaluator_version)
        if existing is not None:
            logger.info(
                f"Evaluation run already exists for trajectory '{trajectory_id}' "
                f"version '{evaluator_version}' with status '{existing.status}'. Reusing existing run."
            )
            return existing

        now = utc_now()
        run_record = EvaluationRunRecord(
            evaluation_id=generate_uuid(),
            trajectory_id=trajectory_id,
            evaluator_version=evaluator_version,
            status="QUEUED",
            evaluation_type=evaluation_type,
            started_at=None,
            completed_at=None,
            created_at=now,
            available_at=now,
            attempt=0,
            max_attempts=max_attempts,
            worker_id=None,
            error_info=None,
            run_metadata=metadata or {},
        )

        self.session.add(run_record)
        self.session.flush()
        return run_record

    def claim_next_run(
        self,
        worker_id: str,
        batch_size: int = 1,
        lock_timeout_seconds: int = 60,
    ) -> List[EvaluationRunRecord]:
        """
        Safely and atomically claim up to batch_size available evaluation jobs.
        Includes QUEUED or RETRYING items whose available_at <= now,
        or expired CLAIMED/RUNNING items whose lock has timed out (crash recovery).
        Uses row-level locking with SKIP LOCKED on PostgreSQL.
        """
        now = utc_now()

        stmt = (
            select(EvaluationRunRecord)
            .where(
                (EvaluationRunRecord.status.in_(["QUEUED", "RETRYING", "CLAIMED", "RUNNING"]))
                & (EvaluationRunRecord.available_at <= now)
            )
            .order_by(EvaluationRunRecord.created_at.asc())
            .limit(batch_size)
        )

        try:
            stmt = stmt.with_for_update(skip_locked=True)
        except Exception:
            # SQLite does not support SKIP LOCKED; fallback
            pass

        runs = list(self.session.execute(stmt).scalars().all())

        claimed_until = now + timedelta(seconds=lock_timeout_seconds)
        for run in runs:
            run.status = "CLAIMED"
            run.worker_id = worker_id
            run.available_at = claimed_until
            run.attempt += 1

        self.session.flush()
        return runs

    def renew_lease(
        self,
        evaluation_id: str,
        worker_id: str,
        extension_seconds: int = 60,
        max_total_lease_seconds: int = 300,
    ) -> bool:
        """
        Extends the lease for an actively running evaluation job.
        Requirements:
        - Job must exist.
        - Status must be 'CLAIMED' or 'RUNNING' (cannot renew COMPLETED or FAILED).
        - Worker identity must match worker_id.
        - Lease must not have already expired.
        - Total execution time must not exceed max_total_lease_seconds (no zombie leases).
        """
        run = self.get_run(evaluation_id)
        if run is None:
            return False

        if run.status not in ("CLAIMED", "RUNNING"):
            logger.warning(f"Cannot renew lease for run '{evaluation_id}': status is '{run.status}'.")
            return False

        if run.worker_id != worker_id:
            logger.warning(f"Cannot renew lease for run '{evaluation_id}': worker mismatch ('{run.worker_id}' != '{worker_id}').")
            return False

        now = utc_now()
        if run.available_at <= now:
            logger.warning(f"Cannot renew lease for run '{evaluation_id}': lease has already expired at {run.available_at}.")
            return False

        # Zombie lease guard: check total execution time
        start_anchor = run.started_at or run.created_at
        if start_anchor and (now - start_anchor).total_seconds() > max_total_lease_seconds:
            logger.error(f"Cannot renew lease for run '{evaluation_id}': exceeded maximum total lease duration ({max_total_lease_seconds}s).")
            return False

        run.available_at = now + timedelta(seconds=extension_seconds)
        self.session.flush()
        return True

    def release_claim(self, evaluation_id: str, worker_id: str) -> bool:
        """
        Safely releases an unstarted claimed job back to QUEUED status during graceful worker shutdown.
        Sets available_at=now so other workers can immediately claim it without waiting for timeout.
        """
        run = self.get_run(evaluation_id)
        if run is None or run.worker_id != worker_id or run.status != "CLAIMED":
            return False

        run.status = "QUEUED"
        run.worker_id = None
        run.available_at = utc_now()
        self.session.flush()
        return True

    def transition_to_running(self, evaluation_id: str, worker_id: Optional[str] = None) -> bool:
        """Mark an evaluation job as RUNNING when execution starts."""
        run = self.get_run(evaluation_id)
        if run is None:
            return False

        run.status = "RUNNING"
        if worker_id:
            run.worker_id = worker_id
        run.started_at = utc_now()
        self.session.flush()
        return True

    def complete_run(
        self,
        evaluation_id: str,
        results: List[Dict[str, Any]],
        run_metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """
        Mark evaluation run as COMPLETED and persist all evaluation results atomically.
        """
        run = self.get_run(evaluation_id)
        if run is None:
            return False

        now = utc_now()
        run.status = "COMPLETED"
        run.completed_at = now
        run.error_info = None
        if run_metadata:
            meta = dict(run.run_metadata or {})
            meta.update(run_metadata)
            run.run_metadata = meta

        # Persist individual evaluation results
        for r_dict in results:
            res_id = r_dict.get("result_id") or generate_uuid()
            metric_id = r_dict["metric_id"]

            # Idempotency check: check if metric already recorded for this evaluation_id
            existing_res = self.session.execute(
                select(EvaluationResultRecord).where(
                    EvaluationResultRecord.evaluation_id == evaluation_id,
                    EvaluationResultRecord.metric_id == metric_id,
                )
            ).scalars().first()

            if existing_res is not None:
                # Update existing
                existing_res.status = r_dict.get("status", "NOT_CHECKED")
                existing_res.numeric_value = r_dict.get("numeric_value")
                existing_res.text_value = r_dict.get("text_value")
                existing_res.explanation = r_dict.get("explanation")
                existing_res.evidence_references = r_dict.get("evidence_references")
                existing_res.evaluator_version = r_dict.get("evaluator_version", run.evaluator_version)
                existing_res.result_metadata = r_dict.get("metadata")
            else:
                new_res = EvaluationResultRecord(
                    result_id=res_id,
                    evaluation_id=evaluation_id,
                    trajectory_id=run.trajectory_id,
                    metric_id=metric_id,
                    metric_family=r_dict.get("metric_family"),
                    status=r_dict.get("status", "NOT_CHECKED"),
                    numeric_value=r_dict.get("numeric_value"),
                    text_value=r_dict.get("text_value"),
                    explanation=r_dict.get("explanation"),
                    evidence_references=r_dict.get("evidence_references"),
                    evaluator_version=r_dict.get("evaluator_version", run.evaluator_version),
                    created_at=now,
                    result_metadata=r_dict.get("metadata"),
                )
                self.session.add(new_res)

        self.session.flush()
        return True

    def fail_run(
        self,
        evaluation_id: str,
        error_message: str,
        retryable: bool = True,
        backoff_seconds: int = 30,
        base_backoff_seconds: Optional[int] = None,
        failure_class: str = "TRANSIENT_FAILURE",
        max_attempts: Optional[int] = None,
    ) -> bool:
        """
        Handle failure in evaluation execution.
        Differentiates TRANSIENT_FAILURE from PERMANENT_FAILURE.
        Calculates deterministic exponential backoff when retryable.
        Enforces terminal FAILED state when attempt >= max_attempts or PERMANENT_FAILURE.
        """
        run = self.get_run(evaluation_id)
        if run is None:
            return False

        if base_backoff_seconds is not None:
            backoff_seconds = base_backoff_seconds
        if max_attempts is not None:
            run.max_attempts = max_attempts

        if run.attempt == 0:
            run.attempt = 1

        now = utc_now()
        run.error_info = f"[{failure_class}] {error_message}"

        # Update metadata with failure details
        meta = dict(run.run_metadata or {})
        meta["failure_class"] = failure_class
        meta["last_error"] = error_message
        meta["failed_at"] = now.isoformat()
        run.run_metadata = meta

        is_permanent = failure_class == "PERMANENT_FAILURE" or not retryable

        if not is_permanent and run.attempt < run.max_attempts:
            # Deterministic exponential backoff: backoff_seconds * (2 ** (attempt - 1))
            eff_backoff = backoff_seconds * (2 ** max(0, run.attempt - 1))
            run.status = "RETRYING"
            run.available_at = now + timedelta(seconds=eff_backoff)
            logger.warning(
                f"Evaluation run '{evaluation_id}' failed with {failure_class} "
                f"(attempt {run.attempt}/{run.max_attempts}). Scheduled retry in {eff_backoff}s. Error: {error_message}"
            )
        else:
            run.status = "FAILED"
            run.completed_at = now
            logger.error(
                f"Evaluation run '{evaluation_id}' permanently marked FAILED after "
                f"{run.attempt}/{run.max_attempts} attempts ({failure_class}). Error: {error_message}"
            )

        self.session.flush()
        return True

    def get_queue_telemetry(self) -> Dict[str, Any]:
        """
        Returns telemetry regarding the evaluation runs queue for operational monitoring:
        - counts by status: QUEUED, CLAIMED, RUNNING, RETRYING, COMPLETED, FAILED
        - oldest_queued_age_seconds / oldest_queued_job_age_seconds
        """
        now = utc_now()
        statuses = ["QUEUED", "CLAIMED", "RUNNING", "RETRYING", "COMPLETED", "FAILED"]
        counts = {}
        for st in statuses:
            stmt = select(func.count(EvaluationRunRecord.evaluation_id)).where(EvaluationRunRecord.status == st)
            counts[st.lower()] = self.session.execute(stmt).scalar() or 0

        # Oldest queued run age
        oldest_stmt = (
            select(EvaluationRunRecord.created_at)
            .where(EvaluationRunRecord.status.in_(["QUEUED", "RETRYING"]))
            .order_by(EvaluationRunRecord.created_at.asc())
            .limit(1)
        )
        oldest_created = self.session.execute(oldest_stmt).scalar()
        oldest_age_s = (now - oldest_created).total_seconds() if oldest_created else 0.0

        return {
            **counts,
            "total_queued": counts.get("queued", 0),
            "total_active": counts.get("claimed", 0) + counts.get("running", 0),
            "oldest_queued_age_seconds": round(max(0.0, oldest_age_s), 2),
            "oldest_queued_job_age_seconds": round(max(0.0, oldest_age_s), 2),
            "timestamp": now.isoformat(),
        }

    def record_result(
        self,
        evaluation_id: str,
        trajectory_id: str,
        metric_id: str,
        metric_family: Optional[str] = None,
        status: Any = "NOT_CHECKED",
        numeric_value: Optional[float] = None,
        text_value: Optional[str] = None,
        explanation: Optional[str] = None,
        evidence_references: Optional[Any] = None,
        evaluator_version: str = DEFAULT_EVALUATOR_VERSION,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> EvaluationResultRecord:
        """Persist a single evaluation result record."""
        status_str = status.value if hasattr(status, "value") else str(status)
        res = EvaluationResultRecord(
            result_id=generate_uuid(),
            evaluation_id=evaluation_id,
            trajectory_id=trajectory_id,
            metric_id=metric_id,
            metric_family=metric_family,
            status=status_str,
            numeric_value=numeric_value,
            text_value=text_value,
            explanation=explanation,
            evidence_references=evidence_references,
            evaluator_version=evaluator_version,
            created_at=utc_now(),
            result_metadata=metadata,
        )
        self.session.add(res)
        self.session.flush()
        return res

    def get_results_for_evaluation(self, evaluation_id: str) -> List[EvaluationResultRecord]:
        """Fetch all evaluation results for a specific evaluation_id."""
        stmt = select(EvaluationResultRecord).where(
            EvaluationResultRecord.evaluation_id == evaluation_id
        ).order_by(EvaluationResultRecord.metric_id.asc())
        return list(self.session.execute(stmt).scalars().all())

    def get_results_for_trajectory(self, trajectory_id: str) -> List[EvaluationResultRecord]:
        """Fetch all evaluation results for a trajectory."""
        stmt = select(EvaluationResultRecord).where(
            EvaluationResultRecord.trajectory_id == trajectory_id
        ).order_by(EvaluationResultRecord.created_at.desc())
        return list(self.session.execute(stmt).scalars().all())
