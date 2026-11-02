"""
VELTRIX P1.8 — Phase 6A Pattern Detection Service
Authoritative, deterministic failure pattern clustering and lifecycle progression.
Transforms concrete evaluation failures into recurring, evidence-backed patterns.
"""

from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
import uuid
from loguru import logger
from sqlalchemy.orm import Session

from backend.app.intelligence.config import (
    PatternDetectionConfig,
    calculate_pattern_confidence,
)
from backend.app.intelligence.fingerprinting import build_failure_fingerprint
from backend.app.models.entities_p18 import (
    FailurePatternRecord,
    FailureRecordModel,
    PatternMembershipRecord,
)
from backend.app.repositories.failure_pattern_repository import FailurePatternRepository
from backend.app.schemas.p18_contracts import (
    P18EventEnvelope,
    P18EventType,
    PatternStatus,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class PatternDetector:
    """
    Deterministic intelligence service for clustering evaluation failures into
    recurring failure patterns.
    """

    def __init__(
        self,
        config: Optional[PatternDetectionConfig] = None,
        event_sink: Optional[Callable[[P18EventEnvelope], Any]] = None,
    ):
        self.config = config or PatternDetectionConfig.load()
        self._event_sink = event_sink

    def _dispatch_event(
        self,
        event_type: P18EventType,
        payload: Dict[str, Any],
        trajectory_id: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> None:
        """Dispatches a canonical P18EventEnvelope for intelligence events."""
        effective_traj = trajectory_id or "traj_system"
        effective_sess = session_id or (f"sess_{effective_traj}" if effective_traj else "sess_system")

        envelope = P18EventEnvelope(
            event_id=str(uuid.uuid4()),
            event_type=event_type,
            schema_version=1,
            timestamp=utc_now(),
            session_id=effective_sess,
            trajectory_id=effective_traj,
            sequence=0,
            agent_key="pattern_detector",
            source="intelligence_engine",
            payload=payload,
        )

        if self._event_sink:
            try:
                self._event_sink(envelope)
            except Exception as e:
                logger.warning(f"Error dispatching intelligence event to custom sink: {e}")
        else:
            try:
                from backend.app.persistence.service import global_trajectory_persistence
                global_trajectory_persistence.schedule_persist_event(envelope)
            except Exception as e:
                logger.debug(f"Persistence projection for intelligence event: {e}")

        # Optional Phase 5 Langfuse Projection (purely non-blocking & failure-isolated)
        try:
            from backend.app.observability import is_langfuse_enabled, global_tracer
            if is_langfuse_enabled() and trajectory_id:
                # Project pattern status as non-authoritative span
                global_tracer.record_event(
                    trace_context={"trace_id": f"trace_{trajectory_id}", "start_time": 0.0, "events": []},
                    event_name=f"intelligence.{event_type.value}",
                    payload=payload,
                )
        except Exception:
            pass

    def record_failure(
        self,
        session: Session,
        evaluation_id: str,
        trajectory_id: str,
        metric_id: str,
        metric_family: str,
        evaluator_version: str,
        severity: str = "MEDIUM",
        failure_class: Optional[str] = None,
        agent_key: Optional[str] = None,
        session_id: Optional[str] = None,
        turn_id: Optional[int] = None,
        tool_name: Optional[str] = None,
        guard_check_id: Optional[str] = None,
        failure_code: Optional[str] = None,
        evidence_references: Optional[List[str]] = None,
        evidence_category: Optional[str] = None,
        occurred_at: Optional[datetime] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> FailureRecordModel:
        """
        Durable, idempotent persistence of an individual evaluation failure.
        Derives structured fingerprint and stores FailureRecord.
        """
        repo = FailurePatternRepository(session)
        
        # Idempotency check: (evaluation_id, metric_id)
        existing = repo.get_failure_record_by_eval_metric(evaluation_id, metric_id)
        if existing:
            return existing

        fingerprint, fp_ver, canonical_dict = build_failure_fingerprint(
            metric_id=metric_id,
            metric_family=metric_family,
            evaluator_version=evaluator_version,
            failure_class=failure_class,
            agent_key=agent_key,
            tool_name=tool_name,
            guard_check_id=guard_check_id,
            failure_code=failure_code,
            evidence_category=evidence_category,
            version=self.config.fingerprint_version,
        )

        record = FailureRecordModel(
            failure_id=str(uuid.uuid4()),
            evaluation_id=evaluation_id,
            trajectory_id=trajectory_id,
            session_id=session_id,
            turn_id=turn_id,
            metric_id=metric_id,
            metric_family=metric_family,
            evaluator_version=evaluator_version,
            agent_key=agent_key,
            severity=severity,
            failure_status="OPEN",
            failure_class=failure_class or f"{metric_family.upper()}_FAILURE",
            fingerprint_version=fp_ver,
            fingerprint=fingerprint,
            evidence_references=evidence_references,
            occurred_at=occurred_at or utc_now(),
            created_at=utc_now(),
            failure_metadata=metadata or {},
        )

        saved = repo.save_failure_record(record)
        session.flush()

        # Emit canonical failure.recorded event
        self._dispatch_event(
            event_type=P18EventType.FAILURE_RECORDED,
            trajectory_id=trajectory_id,
            session_id=session_id,
            payload={
                "failure_id": saved.failure_id,
                "evaluation_id": evaluation_id,
                "trajectory_id": trajectory_id,
                "metric_id": metric_id,
                "metric_family": metric_family,
                "fingerprint": fingerprint,
                "severity": severity,
                "failure_class": saved.failure_class,
            },
        )

        return saved

    def process_failure(
        self,
        session: Session,
        failure_record: FailureRecordModel,
    ) -> Optional[FailurePatternRecord]:
        """
        Deterministic pattern clustering and lifecycle progression.
        Evaluates candidate creation thresholds, progression to VALIDATED and CONFIRMED.
        """
        if not self.config.enabled:
            return None

        repo = FailurePatternRepository(session)
        fingerprint = failure_record.fingerprint
        pattern = repo.get_pattern_by_fingerprint(fingerprint)

        if pattern is not None:
            # Pattern already exists -> Associate membership & update aggregation stats
            repo.add_membership(
                pattern_id=pattern.pattern_id,
                failure_id=failure_record.failure_id,
                match_method="EXACT_FINGERPRINT",
            )
            session.flush()

            all_members = repo.get_pattern_failures(pattern.pattern_id)
            total_occurrences = len(all_members)
            distinct_trajectories = len({f.trajectory_id for f in all_members if f.trajectory_id})
            distinct_sessions = len({f.session_id for f in all_members if f.session_id})

            pattern.occurrence_count = total_occurrences
            pattern.distinct_trajectory_count = distinct_trajectories
            pattern.distinct_session_count = distinct_sessions
            pattern.last_seen_at = max(f.occurred_at for f in all_members)
            pattern.representative_failure_ids = [f.failure_id for f in all_members[:5]]
            pattern.confidence = calculate_pattern_confidence(
                total_occurrences, distinct_trajectories, distinct_sessions
            )

            # Accumulate affected agent keys & metric IDs
            current_agents = set(pattern.agent_keys or [])
            if failure_record.agent_key:
                current_agents.add(failure_record.agent_key)
            pattern.agent_keys = sorted(list(current_agents))

            # Lifecycle Progression Check
            old_status = pattern.status
            new_status = old_status

            if old_status == PatternStatus.CANDIDATE.value:
                if (
                    total_occurrences >= self.config.validated_min_occurrences
                    and distinct_trajectories >= self.config.validated_min_trajectories
                    and distinct_sessions >= self.config.validated_min_sessions
                ):
                    new_status = PatternStatus.VALIDATED.value

            if new_status == PatternStatus.VALIDATED.value:
                if (
                    total_occurrences >= self.config.confirmed_min_occurrences
                    and distinct_trajectories >= self.config.confirmed_min_trajectories
                    and distinct_sessions >= self.config.confirmed_min_sessions
                    and pattern.confidence >= self.config.confirmed_min_confidence
                ):
                    new_status = PatternStatus.CONFIRMED.value

            pattern.status = new_status
            repo.save_pattern(pattern)
            session.flush()

            # Emit appropriate lifecycle event
            event_type = P18EventType.FAILURE_PATTERN_UPDATED
            if old_status != new_status:
                if new_status == PatternStatus.VALIDATED.value:
                    event_type = P18EventType.FAILURE_PATTERN_VALIDATED
                elif new_status == PatternStatus.CONFIRMED.value:
                    event_type = P18EventType.FAILURE_PATTERN_CONFIRMED

            self._dispatch_event(
                event_type=event_type,
                trajectory_id=failure_record.trajectory_id,
                session_id=failure_record.session_id,
                payload={
                    "pattern_id": pattern.pattern_id,
                    "fingerprint": fingerprint,
                    "status": new_status,
                    "previous_status": old_status,
                    "occurrence_count": total_occurrences,
                    "distinct_trajectory_count": distinct_trajectories,
                    "distinct_session_count": distinct_sessions,
                    "confidence": pattern.confidence,
                },
            )
            return pattern

        # No pattern exists yet for this fingerprint.
        # Query ALL matching failures for this fingerprint in the database.
        matching_failures = repo.get_failures_by_fingerprint(fingerprint)
        total_occurrences = len(matching_failures)
        distinct_trajectories = len({f.trajectory_id for f in matching_failures if f.trajectory_id})
        distinct_sessions = len({f.session_id for f in matching_failures if f.session_id})

        # Threshold check: Must meet conservative minimums
        if (
            total_occurrences < self.config.min_occurrences
            or distinct_trajectories < self.config.min_trajectories
        ):
            # Remains an unaggregated FailureRecord; threshold not yet reached
            return None

        # Threshold met: Create initial CANDIDATE FailurePattern
        confidence = calculate_pattern_confidence(
            total_occurrences, distinct_trajectories, distinct_sessions
        )
        agents = sorted(list({f.agent_key for f in matching_failures if f.agent_key}))
        metrics = sorted(list({f.metric_id for f in matching_failures if f.metric_id}))

        new_pattern = FailurePatternRecord(
            pattern_id=str(uuid.uuid4()),
            pattern_version=1,
            status=PatternStatus.CANDIDATE.value,
            fingerprint=fingerprint,
            metric_family=failure_record.metric_family,
            metric_ids=metrics,
            agent_keys=agents,
            occurrence_count=total_occurrences,
            distinct_trajectory_count=distinct_trajectories,
            distinct_session_count=distinct_sessions,
            first_seen_at=min(f.occurred_at for f in matching_failures),
            last_seen_at=max(f.occurred_at for f in matching_failures),
            confidence=confidence,
            severity=failure_record.severity,
            evidence_summary={
                "metric_id": failure_record.metric_id,
                "metric_family": failure_record.metric_family,
                "failure_class": failure_record.failure_class,
                "evaluator_version": failure_record.evaluator_version,
                "fingerprint_version": failure_record.fingerprint_version,
            },
            representative_failure_ids=[f.failure_id for f in matching_failures[:5]],
            pattern_metadata={},
            created_at=utc_now(),
            updated_at=utc_now(),
        )

        saved_pattern = repo.save_pattern(new_pattern)
        session.flush()

        # Idempotently associate all existing matching failures
        for mf in matching_failures:
            repo.add_membership(
                pattern_id=saved_pattern.pattern_id,
                failure_id=mf.failure_id,
                match_method="EXACT_FINGERPRINT",
            )
        session.flush()

        # Emit failure_pattern.created
        self._dispatch_event(
            event_type=P18EventType.FAILURE_PATTERN_CREATED,
            trajectory_id=failure_record.trajectory_id,
            session_id=failure_record.session_id,
            payload={
                "pattern_id": saved_pattern.pattern_id,
                "fingerprint": fingerprint,
                "status": saved_pattern.status,
                "occurrence_count": total_occurrences,
                "distinct_trajectory_count": distinct_trajectories,
                "distinct_session_count": distinct_sessions,
                "confidence": confidence,
            },
        )

        return saved_pattern


# Global singleton instance
global_pattern_detector = PatternDetector()
