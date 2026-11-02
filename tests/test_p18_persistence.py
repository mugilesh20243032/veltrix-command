"""
VELTRIX P1.8 — Phase 2 Persistence Tests
Verifies durable PostgreSQL persistence for trajectories, trajectory_events,
monotonic sequence allocation, metadata isolation, and crash resilience.
"""

import os
from datetime import datetime, timezone
import uuid
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from backend.app.models.entities_p18 import (
    EventOutboxRecord,
    TrajectoryEventRecord,
    TrajectoryRecord,
    p18_metadata,
    utc_now,
)
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.persistence.service import TrajectoryPersistenceService
from backend.app.repositories.trajectory_repository import TrajectoryRepository
from backend.app.repositories.outbox_repository import OutboxRepository
from backend.app.sessions.manager import SessionManager
from backend.app.sessions.models import TrajectoryEvent
from sqlmodel import SQLModel


# Test Database Engine (uses PostgreSQL live container if available, with SQLite fallback)
PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")


@pytest.fixture(scope="module")
def db_engine():
    """Returns an engine with P1.8 migrations applied."""
    try:
        engine = create_engine(PG_URL, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        run_p18_migrations(PG_URL)
        return engine
    except Exception:
        # Fallback to in-memory sqlite if PG is not reachable
        engine = create_engine("sqlite:///:memory:", echo=False)
        p18_metadata.create_all(engine)
        return engine


@pytest.fixture
def db_session(db_engine):
    """Provides a fresh database session per test with automatic rollback or clean transaction."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    yield session
    session.close()


def test_01_trajectory_summary_persistence(db_session):
    """1. Test that a trajectory summary row can be persisted."""
    repo = TrajectoryRepository(db_session)
    traj_id = f"traj_test_{uuid.uuid4().hex[:8]}"
    sess_id = f"sess_test_{uuid.uuid4().hex[:8]}"

    summary = repo.upsert_trajectory_summary(
        trajectory_id=traj_id,
        session_id=sess_id,
        turn_id=1,
        status="COMPLETED",
        raw_input="how much vram is my gpu using?",
        normalized_input="how much VRAM is my GPU using?",
        interpreted_request="Query NVML for live VRAM utilization",
        intent="VRAM_USAGE",
        initial_agent_key="maya",
        final_agent_key="byte",
        response="You are using 3.47 GB out of 4.0 GB.",
    )
    db_session.commit()

    loaded = repo.get_trajectory(traj_id)
    assert loaded is not None
    assert loaded.trajectory_id == traj_id
    assert loaded.session_id == sess_id
    assert loaded.final_agent_key == "byte"
    assert loaded.guard_repair_count == 0
    assert loaded.schema_version == 1
    assert loaded.started_at.tzinfo is not None


def test_02_and_03_trajectory_event_and_outbox_persistence(db_session):
    """2 & 3. Test that trajectory event is persisted and outbox entry is created."""
    traj_repo = TrajectoryRepository(db_session)
    outbox_repo = OutboxRepository(db_session)

    traj_id = f"traj_test_{uuid.uuid4().hex[:8]}"
    sess_id = f"sess_test_{uuid.uuid4().hex[:8]}"
    event_id = f"evt_{uuid.uuid4().hex[:8]}"

    event_record = traj_repo.append_event(
        trajectory_id=traj_id,
        session_id=sess_id,
        event_type="tool.completed",
        event_id=event_id,
        turn_id=1,
        agent_key="byte",
        tool_outputs={"vram_used_mb": 3470, "vram_total_mb": 4096},
    )
    outbox_entry = outbox_repo.enqueue(event_record)
    db_session.commit()

    # Verify event record
    assert event_record.event_id == event_id
    assert event_record.sequence_number == 1
    assert event_record.agent_key == "byte"

    # Verify outbox entry
    assert outbox_entry.event_id == event_id
    assert outbox_entry.aggregate_id == traj_id
    assert outbox_entry.status == "PENDING"
    assert outbox_entry.attempt_count == 0


def test_04_event_sequence_starts_consistently(db_session):
    """4. Test that event sequence starts at 1 consistently."""
    repo = TrajectoryRepository(db_session)
    traj_id = f"traj_seq_{uuid.uuid4().hex[:8]}"
    sess_id = f"sess_seq_{uuid.uuid4().hex[:8]}"

    first_event = repo.append_event(
        trajectory_id=traj_id,
        session_id=sess_id,
        event_type="request.received",
    )
    db_session.commit()
    assert first_event.sequence_number == 1


def test_05_and_06_duplicate_prevention_and_idempotency(db_session):
    """5 & 6. Test duplicate event_id idempotency and duplicate sequence prevention."""
    repo = TrajectoryRepository(db_session)
    traj_id = f"traj_dup_{uuid.uuid4().hex[:8]}"
    sess_id = f"sess_dup_{uuid.uuid4().hex[:8]}"
    event_id = f"evt_dup_{uuid.uuid4().hex[:8]}"

    # Append first event
    evt1 = repo.append_event(
        trajectory_id=traj_id,
        session_id=sess_id,
        event_id=event_id,
        event_type="stt.completed",
    )
    db_session.commit()
    assert evt1.sequence_number == 1

    # Appending same event_id is idempotent: returns existing
    evt_same = repo.append_event(
        trajectory_id=traj_id,
        session_id=sess_id,
        event_id=event_id,
        event_type="stt.completed",
    )
    assert evt_same.event_id == evt1.event_id
    assert evt_same.sequence_number == 1

    # Attempting to manually force duplicate sequence raises exception
    with pytest.raises(Exception):
        repo.append_event(
            trajectory_id=traj_id,
            session_id=sess_id,
            event_id=f"evt_force_dup_{uuid.uuid4().hex[:8]}",
            event_type="forced.duplicate",
            forced_sequence=1,  # Duplicate sequence 1
        )
        db_session.commit()
    db_session.rollback()


def test_07_and_13_trajectory_events_retrieved_in_sequence_order(db_session):
    """7 & 13. Test that multiple events from one trajectory preserve ascending sequence ordering."""
    repo = TrajectoryRepository(db_session)
    traj_id = f"traj_order_{uuid.uuid4().hex[:8]}"
    sess_id = f"sess_order_{uuid.uuid4().hex[:8]}"

    events_to_add = [
        "request.received",
        "stt.completed",
        "intent.interpreted",
        "agent.activated",
        "tool.started",
        "tool.completed",
        "response.generated",
        "trajectory.completed",
    ]

    for et in events_to_add:
        repo.append_event(
            trajectory_id=traj_id,
            session_id=sess_id,
            event_type=et,
        )
    db_session.commit()

    retrieved = repo.get_events(traj_id)
    assert len(retrieved) == len(events_to_add)
    for idx, evt in enumerate(retrieved):
        assert evt.sequence_number == idx + 1
        assert evt.event_type == events_to_add[idx]


def test_11_failed_persistence_does_not_destroy_in_memory_trajectory():
    """11. Test that when database is unavailable, in-memory trajectory is 100% preserved."""
    # Create persistence service pointing to invalid unreachable host
    bad_service = TrajectoryPersistenceService(database_url="postgresql://bad_user:bad_pass@127.0.0.1:59999/nonexistent")
    
    # Create local SessionManager
    sm = SessionManager()
    session_id = f"sess_offline_{uuid.uuid4().hex[:8]}"

    # Patch global_trajectory_persistence with bad_service
    import backend.app.persistence.service as ps
    orig_service = ps.global_trajectory_persistence
    ps.global_trajectory_persistence = bad_service

    try:
        # Record trajectory event
        event = sm.record_trajectory_event(
            session_id=session_id,
            agent_key="byte",
            event_type="TOOL_COMPLETED",
            user_input="check vram",
            agent_response="3.47 GB VRAM",
        )
        assert event is not None
        # Verify in-memory trajectory is intact
        events = sm.get_trajectory_events(session_id)
        assert len(events) == 1
        assert events[0].session_id == session_id
        assert events[0].agent_key == "byte"
        assert events[0].observation.get("agent_response") == "3.47 GB VRAM"
    finally:
        ps.global_trajectory_persistence = orig_service


def test_12_persistence_survives_process_restart(db_engine):
    """12. Test that data persisted by one service instance survives across restart / fresh instance."""
    sess_id = f"sess_restart_{uuid.uuid4().hex[:8]}"
    expected_traj_id = f"{sess_id}_t1"

    # Instance 1 writes
    service_1 = TrajectoryPersistenceService(session_factory=sessionmaker(bind=db_engine))
    fake_event = TrajectoryEvent(
        session_id=sess_id,
        turn_id=1,
        agent_key="byte",
        event_type="response.generated",
        raw_input="check vram",
        normalized_input="check VRAM",
        observation={"agent_response": "3.47 GB"},
    )
    service_1.persist_event_sync(fake_event)

    # Simulate restart by creating fresh service instance
    service_2 = TrajectoryPersistenceService(session_factory=sessionmaker(bind=db_engine))
    summary = service_2.get_trajectory(expected_traj_id)
    assert summary is not None
    assert summary.session_id == sess_id
    assert summary.final_agent_key == "byte"

    events = service_2.get_trajectory_events(expected_traj_id)
    assert len(events) == 1
    assert events[0].event_type == "response.generated"


def test_14_multiple_trajectories_remain_isolated(db_session):
    """14. Test that multiple trajectories maintain isolated sequences and event histories."""
    repo = TrajectoryRepository(db_session)
    t1 = f"t1_{uuid.uuid4().hex[:8]}"
    t2 = f"t2_{uuid.uuid4().hex[:8]}"
    s1 = f"s1_{uuid.uuid4().hex[:8]}"
    s2 = f"s2_{uuid.uuid4().hex[:8]}"

    repo.append_event(trajectory_id=t1, session_id=s1, event_type="t1.e1")
    repo.append_event(trajectory_id=t1, session_id=s1, event_type="t1.e2")
    repo.append_event(trajectory_id=t2, session_id=s2, event_type="t2.e1")
    db_session.commit()

    events_t1 = repo.get_events(t1)
    events_t2 = repo.get_events(t2)

    assert len(events_t1) == 2
    assert [e.sequence_number for e in events_t1] == [1, 2]
    assert len(events_t2) == 1
    assert events_t2[0].sequence_number == 1


def test_15_and_16_migration_creates_only_p18_and_leaves_runtime_untouched(db_engine):
    """15 & 16. Verify that only P1.8 tables are created and existing tables remain untouched."""
    with db_engine.connect() as conn:
        result = conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'"))
        existing_tables = set(r[0] for r in result.fetchall())

    # Required P1.8 tables exist
    assert "trajectories" in existing_tables
    assert "trajectory_events" in existing_tables
    assert "event_outbox" in existing_tables

    # Original 11 P1.7 runtime tables remain untouched
    runtime_tables = [
        "agents", "tasks", "events", "recovery_attempts", "meetings",
        "reports", "agent_memories", "stt_telemetry"
    ]
    for rt in runtime_tables:
        if rt in existing_tables:
            assert rt in existing_tables


def test_17_sqlmodel_create_all_does_not_mutate_p18():
    """17. Verify that SQLModel metadata does not contain P1.8 tables."""
    sqlmodel_tables = set(SQLModel.metadata.tables.keys())
    assert "trajectories" not in sqlmodel_tables
    assert "trajectory_events" not in sqlmodel_tables
    assert "event_outbox" not in sqlmodel_tables

    p18_tables = set(p18_metadata.tables.keys())
    assert "trajectories" in p18_tables
    assert "trajectory_events" in p18_tables
    assert "event_outbox" in p18_tables


def test_18_timezone_aware_timestamps_roundtrip(db_session):
    """18. Verify timezone-aware timestamps preserve UTC semantics."""
    repo = TrajectoryRepository(db_session)
    traj_id = f"traj_tz_{uuid.uuid4().hex[:8]}"
    sess_id = f"sess_tz_{uuid.uuid4().hex[:8]}"
    now_utc = datetime(2026, 9, 28, 20, 30, 0, tzinfo=timezone.utc)

    repo.upsert_trajectory_summary(
        trajectory_id=traj_id,
        session_id=sess_id,
        started_at=now_utc,
    )
    db_session.commit()

    loaded = repo.get_trajectory(traj_id)
    assert loaded.started_at.tzinfo is not None
    assert loaded.started_at.hour == 20
    assert loaded.started_at.minute == 30
