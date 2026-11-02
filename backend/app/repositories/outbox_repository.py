"""
VELTRIX P1.8 — Outbox Repository
Data access layer for durable, transactional event outbox.
"""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.app.models.entities_p18 import (
    EventOutboxRecord,
    TrajectoryEventRecord,
    generate_uuid,
    utc_now,
)


class OutboxRepository:
    """Manages transactional outbox queue, claiming, acknowledgement, and retries."""

    def __init__(self, session: Session):
        self.session = session

    def get_by_id(self, outbox_id: str) -> Optional[EventOutboxRecord]:
        return self.session.get(EventOutboxRecord, outbox_id)

    def get_by_event_id(self, event_id: str) -> Optional[EventOutboxRecord]:
        stmt = select(EventOutboxRecord).where(EventOutboxRecord.event_id == event_id)
        return self.session.execute(stmt).scalars().first()

    def enqueue(
        self,
        event_record: TrajectoryEventRecord,
        payload: Optional[Dict[str, Any]] = None,
        aggregate_type: str = "trajectory",
    ) -> EventOutboxRecord:
        """
        Enqueue a trajectory event into the transactional outbox.
        Idempotent: if an outbox record already exists for event_id, returns it.
        """
        existing = self.get_by_event_id(event_record.event_id)
        if existing is not None:
            return existing

        now = utc_now()
        eff_payload = payload or {
            "event_id": event_record.event_id,
            "trajectory_id": event_record.trajectory_id,
            "session_id": event_record.session_id,
            "turn_id": event_record.turn_id,
            "sequence_number": event_record.sequence_number,
            "agent_key": event_record.agent_key,
            "event_type": event_record.event_type,
            "occurred_at": event_record.occurred_at.isoformat() if event_record.occurred_at else None,
            "raw_input": event_record.raw_input,
            "normalized_input": event_record.normalized_input,
            "interpreted_request": event_record.interpreted_request,
            "intent": event_record.intent,
            "agent_response": event_record.agent_response,
            "tool_outputs": event_record.tool_outputs,
            "metadata": event_record.event_metadata,
        }

        outbox_entry = EventOutboxRecord(
            outbox_id=generate_uuid(),
            event_id=event_record.event_id,
            aggregate_type=aggregate_type,
            aggregate_id=event_record.trajectory_id,
            event_type=event_record.event_type,
            payload=eff_payload,
            status="PENDING",
            attempt_count=0,
            available_at=now,
            created_at=now,
        )

        self.session.add(outbox_entry)
        self.session.flush()
        return outbox_entry

    def claim(
        self,
        batch_size: int = 50,
        lock_timeout_seconds: int = 60,
    ) -> List[EventOutboxRecord]:
        """
        Claim up to batch_size available events for processing.
        Includes PENDING items available now, and expired CLAIMED items whose lock timed out.
        """
        now = utc_now()
        expired_cutoff = now - timedelta(seconds=lock_timeout_seconds)

        # Select items eligible for claim
        stmt = (
            select(EventOutboxRecord)
            .where(
                or_(
                    (EventOutboxRecord.status == "PENDING") & (EventOutboxRecord.available_at <= now),
                    (EventOutboxRecord.status == "CLAIMED") & (EventOutboxRecord.available_at <= expired_cutoff),
                )
            )
            .order_by(EventOutboxRecord.created_at.asc())
            .limit(batch_size)
        )

        # Apply row-level lock if supported by database dialect
        try:
            stmt = stmt.with_for_update(skip_locked=True)
        except Exception:
            pass

        records = list(self.session.execute(stmt).scalars().all())

        # Transition claimed records
        claimed_available_until = now + timedelta(seconds=lock_timeout_seconds)
        for record in records:
            record.status = "CLAIMED"
            record.available_at = claimed_available_until

        self.session.flush()
        return records

    def ack(self, outbox_id: str) -> bool:
        """
        Idempotent acknowledgement of processed outbox item.
        Sets status to PROCESSED.
        """
        record = self.session.get(EventOutboxRecord, outbox_id)
        if record is None:
            return False

        record.status = "PROCESSED"
        record.processed_at = utc_now()
        self.session.flush()
        return True

    def nack(
        self,
        outbox_id: str,
        error: Optional[str] = None,
        retry_delay_seconds: int = 30,
        max_attempts: int = 5,
    ) -> bool:
        """
        Negative acknowledgement: increment attempt count, log error,
        and schedule retry or mark FAILED if max_attempts exceeded.
        """
        record = self.session.get(EventOutboxRecord, outbox_id)
        if record is None:
            return False

        record.attempt_count += 1
        record.last_error = error[:2000] if error else "Unspecified error"
        now = utc_now()

        if record.attempt_count >= max_attempts:
            record.status = "FAILED"
            record.processed_at = now
        else:
            record.status = "PENDING"
            record.available_at = now + timedelta(seconds=retry_delay_seconds)

        self.session.flush()
        return True
