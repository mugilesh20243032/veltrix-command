"""
VELTRIX P1.8 — Trajectory Repository
Data access layer for persistent trajectories and trajectory_events.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models.entities_p18 import (
    TrajectoryRecord,
    TrajectoryEventRecord,
    generate_uuid,
    utc_now,
)


class TrajectoryRepository:
    """Handles durable persistence for trajectories and sequence-ordered events."""

    def __init__(self, session: Session):
        self.session = session

    def get_trajectory(self, trajectory_id: str) -> Optional[TrajectoryRecord]:
        """Fetch trajectory summary by ID."""
        return self.session.get(TrajectoryRecord, trajectory_id)

    def upsert_trajectory_summary(
        self,
        trajectory_id: str,
        session_id: str,
        turn_id: Optional[int] = None,
        status: str = "COMPLETED",
        started_at: Optional[datetime] = None,
        completed_at: Optional[datetime] = None,
        raw_input: Optional[str] = None,
        normalized_input: Optional[str] = None,
        interpreted_request: Optional[str] = None,
        intent: Optional[str] = None,
        initial_agent_key: Optional[str] = None,
        final_agent_key: Optional[str] = None,
        response: Optional[str] = None,
        guard_status: Optional[str] = None,
        guard_repair_count: int = 0,
        langfuse_trace_id: Optional[str] = None,
        schema_version: int = 1,
    ) -> TrajectoryRecord:
        """Create or update trajectory summary row."""
        record = self.session.get(TrajectoryRecord, trajectory_id)
        now = utc_now()
        eff_started = started_at or now

        created = False
        if record is None:
            record = TrajectoryRecord(
                trajectory_id=trajectory_id,
                session_id=session_id,
                turn_id=turn_id,
                status=status,
                started_at=eff_started,
                completed_at=completed_at or now,
                raw_input=raw_input,
                normalized_input=normalized_input,
                interpreted_request=interpreted_request,
                intent=intent,
                initial_agent_key=initial_agent_key,
                final_agent_key=final_agent_key,
                response=response,
                guard_status=guard_status,
                guard_repair_count=guard_repair_count,
                langfuse_trace_id=langfuse_trace_id,
                schema_version=schema_version,
                created_at=now,
                updated_at=now,
            )
            try:
                # SAVEPOINT: a lost insert race must not poison the caller's transaction
                with self.session.begin_nested():
                    self.session.add(record)
                    self.session.flush()
                created = True
            except IntegrityError:
                # Another writer created this trajectory between our read and our insert
                # (e.g. guard.started / guard.completed persisted concurrently). Use theirs.
                record = self.session.get(TrajectoryRecord, trajectory_id)
                if record is None:
                    raise
        if not created:
            if status is not None:
                record.status = status
            if completed_at is not None:
                record.completed_at = completed_at
            if response is not None:
                record.response = response
            if final_agent_key is not None:
                record.final_agent_key = final_agent_key
            if guard_status is not None:
                record.guard_status = guard_status
            if guard_repair_count:
                record.guard_repair_count = guard_repair_count
            if raw_input and not record.raw_input:
                record.raw_input = raw_input
            if normalized_input and not record.normalized_input:
                record.normalized_input = normalized_input
            if interpreted_request and not record.interpreted_request:
                record.interpreted_request = interpreted_request
            if intent and not record.intent:
                record.intent = intent
            record.updated_at = now

        self.session.flush()
        return record

    def append_event(
        self,
        trajectory_id: str,
        session_id: str,
        event_type: str,
        event_id: Optional[str] = None,
        turn_id: Optional[int] = None,
        specialist_session_id: Optional[str] = None,
        agent_key: Optional[str] = None,
        occurred_at: Optional[datetime] = None,
        raw_input: Optional[str] = None,
        normalized_input: Optional[str] = None,
        interpreted_request: Optional[str] = None,
        intent: Optional[str] = None,
        agent_response: Optional[str] = None,
        tool_outputs: Optional[Any] = None,
        metadata: Optional[Dict[str, Any]] = None,
        schema_version: int = 1,
        forced_sequence: Optional[int] = None,
    ) -> TrajectoryEventRecord:
        """
        Append a new trajectory event with guaranteed monotonic sequence ordering.
        Canonical ordering key: trajectory_id + sequence_number (1-indexed).
        """
        # Ensure parent trajectory exists so foreign/conceptual integrity holds
        self.upsert_trajectory_summary(
            trajectory_id=trajectory_id,
            session_id=session_id,
            turn_id=turn_id,
            started_at=occurred_at,
            raw_input=raw_input,
            normalized_input=normalized_input,
            interpreted_request=interpreted_request,
            intent=intent,
            final_agent_key=agent_key,
        )

        eff_event_id = event_id or generate_uuid()
        
        # Idempotency check: if event_id already exists, return it
        existing_event = self.session.get(TrajectoryEventRecord, eff_event_id)
        if existing_event is not None:
            return existing_event

        # Determine monotonic sequence number starting at 1
        if forced_sequence is not None:
            seq = forced_sequence
        else:
            # Query max sequence currently in database for this trajectory
            stmt = select(func.coalesce(func.max(TrajectoryEventRecord.sequence_number), 0)).where(
                TrajectoryEventRecord.trajectory_id == trajectory_id
            )
            max_seq = self.session.execute(stmt).scalar() or 0
            seq = max_seq + 1

        now = utc_now()
        event_record = TrajectoryEventRecord(
            event_id=eff_event_id,
            trajectory_id=trajectory_id,
            session_id=session_id,
            specialist_session_id=specialist_session_id,
            turn_id=turn_id,
            sequence_number=seq,
            agent_key=agent_key,
            occurred_at=occurred_at or now,
            event_type=event_type,
            schema_version=schema_version,
            raw_input=raw_input,
            normalized_input=normalized_input,
            interpreted_request=interpreted_request,
            intent=intent,
            agent_response=agent_response,
            tool_outputs=tool_outputs,
            event_metadata=metadata,
            created_at=now,
        )

        self.session.add(event_record)
        self.session.flush()
        return event_record

    def get_events(self, trajectory_id: str) -> List[TrajectoryEventRecord]:
        """Fetch all events for a trajectory in strict ascending sequence order."""
        stmt = (
            select(TrajectoryEventRecord)
            .where(TrajectoryEventRecord.trajectory_id == trajectory_id)
            .order_by(TrajectoryEventRecord.sequence_number.asc())
        )
        return list(self.session.execute(stmt).scalars().all())

    def get_session_trajectories(self, session_id: str) -> List[TrajectoryRecord]:
        """Fetch all trajectory summaries for a session ordered by started_at."""
        stmt = (
            select(TrajectoryRecord)
            .where(TrajectoryRecord.session_id == session_id)
            .order_by(TrajectoryRecord.started_at.asc())
        )
        return list(self.session.execute(stmt).scalars().all())
