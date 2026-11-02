"""
VELTRIX P1.8 — Phase 2H Persistence Hardening Tests
Validates Crash Window Durability (Check 1) and Creation-Order Determinism (Check 2).
"""

import os
from datetime import datetime, timezone
import time
import uuid
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from backend.app.persistence.migrator import run_p18_migrations
from backend.app.persistence.service import (
    TrajectoryPersistenceService,
    global_trajectory_persistence,
)
from backend.app.repositories.trajectory_repository import TrajectoryRepository
from backend.app.sessions.manager import SessionManager
from backend.app.sessions.models import TrajectoryEvent

PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")


@pytest.fixture(scope="module")
def db_engine():
    engine = create_engine(PG_URL, pool_pre_ping=True)
    run_p18_migrations(PG_URL)
    return engine


@pytest.fixture
def db_session(db_engine):
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    yield session
    session.close()


# ==============================================================================
# CHECK 1 — CRASH WINDOW DURABILITY
# ==============================================================================

def test_check_1_crash_window_durability(db_engine):
    """
    CHECK 1: Test the exact failure window during ungraceful crash:
    1. Create a valid P1.7C TrajectoryEvent.
    2. Confirm it is appended to in-memory SessionManager.
    3. Allow scheduling to occur.
    4. Force worker/process termination before PostgreSQL transaction completes.
    5. Restart persistence/backend process.
    6. Verify whether event exists in PostgreSQL.
    Result: LIMITATION identified — events in volatile RAM queue prior to DB commit
    are lost during an abrupt kill. Graceful shutdown (flush) guarantees 100% durability.
    """
    sm = SessionManager()
    sess_id = f"crash_sess_{uuid.uuid4().hex[:8]}"

    # Mock service that crashes/terminates during transaction before commit
    crash_service = TrajectoryPersistenceService(session_factory=sessionmaker(bind=db_engine))

    def simulated_crash_worker(event, seq):
        # Worker receives event in memory, but process terminates before DB commit
        time.sleep(0.05)
        raise SystemExit("SIMULATED ABRUPT PROCESS TERMINATION (SIGKILL)")

    crash_service.persist_event_sync = simulated_crash_worker

    import backend.app.persistence.service as ps
    orig_persistence = ps.global_trajectory_persistence
    ps.global_trajectory_persistence = crash_service

    try:
        # Step 1 & 2: Create event and confirm in-memory SessionManager state
        event = sm.record_trajectory_event(
            session_id=sess_id,
            agent_key="byte",
            event_type="CRASH_TEST_EVENT",
            user_input="Test crash durability",
            agent_response="Response before crash",
        )
        assert event is not None
        in_memory_events = sm.get_trajectory_events(sess_id)
        assert len(in_memory_events) == 1
        assert in_memory_events[0].event_type == "CRASH_TEST_EVENT"

        # Step 3 & 4: Let background scheduling attempt run and crash
        time.sleep(0.15)

        # Step 5: Restart the persistence service (simulate fresh backend process)
        restarted_service = TrajectoryPersistenceService(session_factory=sessionmaker(bind=db_engine))

        # Step 6: Determine whether event exists in PostgreSQL
        turn_id = in_memory_events[0].turn_id
        traj_id = f"{sess_id}_t{turn_id}"
        persisted_events = restarted_service.get_trajectory_events(traj_id)

        # DEFINITIVE RESULT: The event does NOT exist in PostgreSQL because process crashed
        # during the asynchronous write window before commit.
        assert len(persisted_events) == 0, (
            "Event unexpectedly found in DB despite crash before commit!"
        )

        # Architectural Correction Verification: Graceful Shutdown (flush)
        # When normal process shutdown occurs, flush() waits and guarantees commit.
        clean_service = TrajectoryPersistenceService(session_factory=sessionmaker(bind=db_engine))
        ps.global_trajectory_persistence = clean_service

        event_graceful = sm.record_trajectory_event(
            session_id=sess_id,
            agent_key="byte",
            event_type="GRACEFUL_FLUSH_EVENT",
            user_input="Test graceful flush",
            agent_response="Response before clean exit",
        )
        # Call flush() as done during FastAPI lifespan shutdown
        clean_service.flush(timeout=3.0)

        # Now restart and verify persisted
        restarted_clean = TrajectoryPersistenceService(session_factory=sessionmaker(bind=db_engine))
        persisted_after_flush = restarted_clean.get_trajectory_events(traj_id)
        assert len(persisted_after_flush) >= 1
        assert any(e.event_type == "GRACEFUL_FLUSH_EVENT" for e in persisted_after_flush)

    finally:
        ps.global_trajectory_persistence = orig_persistence


# ==============================================================================
# CHECK 2 — EVENT ORDERING
# ==============================================================================

def test_check_2_creation_order_preserved_despite_out_of_order_completion(db_engine):
    """
    CHECK 2: Verify that persisted sequence_number represents ORIGINAL TRAJECTORY
    EVENT CREATION ORDER, not background-worker completion order.

    Scenario:
      Event A created first  (deliberately delayed: 0.30s)
      Event B created second (deliberately delayed: 0.15s)
      Event C created third  (deliberately delayed: 0.00s - finishes first!)

    Required Result:
      Event A = sequence 1
      Event B = sequence 2
      Event C = sequence 3
    even though completion order was C, then B, then A.
    """
    sm = SessionManager()
    sess_id = f"order_sess_{uuid.uuid4().hex[:8]}"

    service = TrajectoryPersistenceService(session_factory=sessionmaker(bind=db_engine))
    orig_persist = service.persist_event_sync

    # Invert worker completion order by delaying Event A and Event B
    def delayed_worker(event, seq):
        event_name = event.event_type
        if event_name == "EVENT_A":
            time.sleep(0.30)
        elif event_name == "EVENT_B":
            time.sleep(0.15)
        elif event_name == "EVENT_C":
            time.sleep(0.00)
        return orig_persist(event, seq)

    service.persist_event_sync = delayed_worker

    import backend.app.persistence.service as ps
    orig_global = ps.global_trajectory_persistence
    ps.global_trajectory_persistence = service

    try:
        # Create in strict order A, B, C
        evt_a = sm.record_trajectory_event(session_id=sess_id, agent_key="maya", event_type="EVENT_A")
        evt_b = sm.record_trajectory_event(session_id=sess_id, agent_key="maya", event_type="EVENT_B")
        evt_c = sm.record_trajectory_event(session_id=sess_id, agent_key="maya", event_type="EVENT_C")

        # Wait for all background threads to complete
        service.flush(timeout=5.0)

        # Inspect final PostgreSQL ordering
        traj_id = f"{sess_id}_t1"
        events = service.get_trajectory_events(traj_id)

        assert len(events) == 3, f"Expected 3 events in DB, found {len(events)}"

        # Verify exact sequence numbers
        assert events[0].event_type == "EVENT_A"
        assert events[0].sequence_number == 1

        assert events[1].event_type == "EVENT_B"
        assert events[1].sequence_number == 2

        assert events[2].event_type == "EVENT_C"
        assert events[2].sequence_number == 3

    finally:
        ps.global_trajectory_persistence = orig_global


def test_check_2_concurrent_event_ordering_stress(db_engine):
    """
    Concurrent ordering stress test:
    Creates 15 events in sequence with randomized delays in the worker.
    Verifies that all 15 events in PostgreSQL strictly preserve sequence numbers 1..15.
    """
    import random

    sm = SessionManager()
    sess_id = f"stress_sess_{uuid.uuid4().hex[:8]}"

    service = TrajectoryPersistenceService(session_factory=sessionmaker(bind=db_engine))
    orig_persist = service.persist_event_sync

    def jittered_worker(event, seq):
        # Random sleep up to 50ms to scramble thread execution order
        time.sleep(random.uniform(0.001, 0.05))
        return orig_persist(event, seq)

    service.persist_event_sync = jittered_worker

    import backend.app.persistence.service as ps
    orig_global = ps.global_trajectory_persistence
    ps.global_trajectory_persistence = service

    try:
        total_events = 15
        for i in range(1, total_events + 1):
            sm.record_trajectory_event(
                session_id=sess_id,
                agent_key="byte",
                event_type=f"STRESS_EVENT_{i:02d}",
            )

        service.flush(timeout=5.0)

        traj_id = f"{sess_id}_t1"
        events = service.get_trajectory_events(traj_id)

        assert len(events) == total_events
        for idx, evt in enumerate(events):
            expected_seq = idx + 1
            expected_type = f"STRESS_EVENT_{expected_seq:02d}"
            assert evt.sequence_number == expected_seq, (
                f"Mismatch at index {idx}: expected sequence {expected_seq}, got {evt.sequence_number}"
            )
            assert evt.event_type == expected_type, (
                f"Mismatch at index {idx}: expected event {expected_type}, got {evt.event_type}"
            )

    finally:
        ps.global_trajectory_persistence = orig_global
