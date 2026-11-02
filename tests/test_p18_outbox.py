"""
VELTRIX P1.8 — Phase 2 Outbox Tests
Verifies durable transactional outbox claiming, acknowledgment, retry,
nack backoff, max attempts failure, and idempotency.
"""

import os
from datetime import datetime, timedelta, timezone
import uuid
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from backend.app.models.entities_p18 import (
    EventOutboxRecord,
    TrajectoryEventRecord,
    p18_metadata,
    utc_now,
)
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.repositories.outbox_repository import OutboxRepository
from backend.app.repositories.trajectory_repository import TrajectoryRepository

PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")


@pytest.fixture(scope="module")
def db_engine():
    try:
        engine = create_engine(PG_URL, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        run_p18_migrations(PG_URL)
        return engine
    except Exception:
        engine = create_engine("sqlite:///:memory:", echo=False)
        p18_metadata.create_all(engine)
        return engine


@pytest.fixture
def db_session(db_engine):
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    yield session
    session.close()


def test_outbox_claim_and_ack(db_session):
    """Test claiming available PENDING items and idempotent acking."""
    traj_repo = TrajectoryRepository(db_session)
    outbox_repo = OutboxRepository(db_session)

    traj_id = f"traj_outbox_{uuid.uuid4().hex[:8]}"
    sess_id = f"sess_outbox_{uuid.uuid4().hex[:8]}"
    evt = traj_repo.append_event(
        trajectory_id=traj_id,
        session_id=sess_id,
        event_type="test.claim_ack",
    )
    outbox_entry = outbox_repo.enqueue(evt)
    db_session.commit()

    # Claim items until target item is claimed
    claimed_ids = []
    for _ in range(10):
        batch = outbox_repo.claim(batch_size=500, lock_timeout_seconds=30)
        claimed_ids.extend([c.outbox_id for c in batch])
        if outbox_entry.outbox_id in claimed_ids:
            break
    assert outbox_entry.outbox_id in claimed_ids
    db_session.commit()

    # Acknowledge
    assert outbox_repo.ack(outbox_entry.outbox_id) is True
    db_session.commit()

    reloaded = outbox_repo.get_by_id(outbox_entry.outbox_id)
    assert reloaded.status == "PROCESSED"
    assert reloaded.processed_at is not None

    # Idempotent second ack
    assert outbox_repo.ack(outbox_entry.outbox_id) is True


def test_outbox_nack_and_retry(db_session):
    """Test nack increments attempt_count and sets delayed available_at."""
    traj_repo = TrajectoryRepository(db_session)
    outbox_repo = OutboxRepository(db_session)

    traj_id = f"traj_nack_{uuid.uuid4().hex[:8]}"
    sess_id = f"sess_nack_{uuid.uuid4().hex[:8]}"
    evt = traj_repo.append_event(
        trajectory_id=traj_id,
        session_id=sess_id,
        event_type="test.nack_retry",
    )
    outbox_entry = outbox_repo.enqueue(evt)
    db_session.commit()

    # First nack (retry scheduled in 60s)
    outbox_repo.nack(outbox_entry.outbox_id, error="Transient timeout", retry_delay_seconds=60, max_attempts=3)
    db_session.commit()

    reloaded = outbox_repo.get_by_id(outbox_entry.outbox_id)
    assert reloaded.status == "PENDING"
    assert reloaded.attempt_count == 1
    assert reloaded.last_error == "Transient timeout"
    # Should not be immediately claimable because available_at is in the future
    assert reloaded.available_at > utc_now()


def test_outbox_max_attempts_failure(db_session):
    """Test item transitions to FAILED when max_attempts is reached."""
    traj_repo = TrajectoryRepository(db_session)
    outbox_repo = OutboxRepository(db_session)

    traj_id = f"traj_max_fail_{uuid.uuid4().hex[:8]}"
    sess_id = f"sess_max_fail_{uuid.uuid4().hex[:8]}"
    evt = traj_repo.append_event(
        trajectory_id=traj_id,
        session_id=sess_id,
        event_type="test.max_fail",
    )
    outbox_entry = outbox_repo.enqueue(evt)
    db_session.commit()

    # Nack up to max_attempts = 2
    outbox_repo.nack(outbox_entry.outbox_id, error="Error 1", max_attempts=2)
    db_session.commit()
    assert outbox_repo.get_by_id(outbox_entry.outbox_id).status == "PENDING"

    outbox_repo.nack(outbox_entry.outbox_id, error="Final Error", max_attempts=2)
    db_session.commit()

    final_record = outbox_repo.get_by_id(outbox_entry.outbox_id)
    assert final_record.status == "FAILED"
    assert final_record.attempt_count == 2
    assert final_record.last_error == "Final Error"
    assert final_record.processed_at is not None
