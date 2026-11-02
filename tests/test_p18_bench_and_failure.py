"""
VELTRIX P1.8 — Phase 2 Performance Benchmark & Failure Recovery Tests
Measures user-facing scheduling overhead vs background database write latency,
and validates non-blocking resilience when PostgreSQL is temporarily unavailable.
"""

import os
from datetime import datetime
import time
import uuid
import numpy as np
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from backend.app.persistence.service import (
    TrajectoryPersistenceService,
    global_trajectory_persistence,
)
from backend.app.sessions.manager import SessionManager
from backend.app.sessions.models import TrajectoryEvent


PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")


def test_performance_overhead_and_benchmarks():
    """
    Measures:
    1. User-facing latency for record_trajectory_event (scheduling overhead).
    2. Actual PostgreSQL database write duration.
    3. Calculates p50 and p95 metrics.
    """
    sm = SessionManager()
    session_id = f"bench_sess_{uuid.uuid4().hex[:8]}"

    # Benchmark 1: User-facing scheduling latency (50 iterations)
    user_latencies_ms = []
    for i in range(50):
        t0 = time.perf_counter()
        sm.record_trajectory_event(
            session_id=session_id,
            agent_key="byte",
            event_type="TOOL_COMPLETED",
            user_input="check vram status",
            agent_response="3.47 GB VRAM used",
        )
        t1 = time.perf_counter()
        user_latencies_ms.append((t1 - t0) * 1000)

    # Benchmark 2: Synchronous DB write duration (50 iterations)
    db_write_latencies_ms = []
    engine = create_engine(PG_URL, pool_pre_ping=True)
    direct_service = TrajectoryPersistenceService(session_factory=sessionmaker(bind=engine))

    for i in range(50):
        evt = TrajectoryEvent(
            session_id=f"direct_bench_{uuid.uuid4().hex[:8]}",
            turn_id=i + 1,
            agent_key="byte",
            event_type="bench.event",
            observation={"agent_response": f"response {i}"},
        )
        t0 = time.perf_counter()
        direct_service.persist_event_sync(evt)
        t1 = time.perf_counter()
        db_write_latencies_ms.append((t1 - t0) * 1000)

    # Calculations
    user_p50 = float(np.percentile(user_latencies_ms, 50))
    user_p95 = float(np.percentile(user_latencies_ms, 95))
    user_avg = float(np.mean(user_latencies_ms))

    db_p50 = float(np.percentile(db_write_latencies_ms, 50))
    db_p95 = float(np.percentile(db_write_latencies_ms, 95))
    db_avg = float(np.mean(db_write_latencies_ms))

    print("\n" + "=" * 50)
    print("VELTRIX P1.8 PERSISTENCE PERFORMANCE REPORT")
    print("=" * 50)
    print(f"User-facing Scheduling Latency (Async non-blocking):")
    print(f"  Average: {user_avg:.3f} ms")
    print(f"  p50:     {user_p50:.3f} ms")
    print(f"  p95:     {user_p95:.3f} ms")
    print(f"Database Write Duration (Background persistence):")
    print(f"  Average: {db_avg:.3f} ms")
    print(f"  p50:     {db_p50:.3f} ms")
    print(f"  p95:     {db_p95:.3f} ms")
    print("=" * 50)

    # Assert non-blocking scheduling is fast (sub-millisecond or low single-digit ms)
    assert user_p50 < 5.0, f"User-facing scheduling p50 is too slow: {user_p50:.2f} ms"
    assert user_p95 < 15.0, f"User-facing scheduling p95 is too slow: {user_p95:.2f} ms"


def test_failure_and_recovery_flow():
    """
    Intentionally disconnects / breaks PostgreSQL access:
    1. Verifies P1.7C user-facing execution continues uninterrupted.
    2. Verifies in-memory trajectory remains intact.
    3. Verifies failure counter is incremented and error is logged.
    4. Restores healthy database and verifies subsequent events persist smoothly.
    """
    import backend.app.persistence.service as ps
    orig_persistence = ps.global_trajectory_persistence

    # 1. Simulate broken DB connection
    unreachable_service = TrajectoryPersistenceService(
        database_url="postgresql://invalid:invalid@127.0.0.1:59998/ai_org"
    )
    ps.global_trajectory_persistence = unreachable_service

    sm = SessionManager()
    sess_id = f"fail_sess_{uuid.uuid4().hex[:8]}"

    try:
        # User turn happens while DB is down
        event1 = sm.record_trajectory_event(
            session_id=sess_id,
            agent_key="maya",
            event_type="USER_QUERY",
            user_input="Can you connect me with Byte?",
            agent_response="Sure, connecting you to Byte.",
        )

        assert event1 is not None
        # Verify in-memory state is intact
        in_memory_events = sm.get_trajectory_events(sess_id)
        assert len(in_memory_events) == 1
        assert in_memory_events[0].agent_key == "maya"
        assert in_memory_events[0].observation.get("agent_response") == "Sure, connecting you to Byte."

        # Wait briefly for background thread to attempt and record failure
        for _ in range(25):
            if unreachable_service.metrics["failure_count"] >= 1:
                break
            time.sleep(0.1)
        assert unreachable_service.metrics["failure_count"] >= 1

        # 2. Restore healthy database connection
        healthy_service = TrajectoryPersistenceService(database_url=PG_URL)
        ps.global_trajectory_persistence = healthy_service

        event2 = sm.record_trajectory_event(
            session_id=sess_id,
            agent_key="byte",
            event_type="TOOL_COMPLETED",
            user_input="how much vram?",
            agent_response="3.47 GB / 4.0 GB",
        )

        assert event2 is not None
        in_memory_events_updated = sm.get_trajectory_events(sess_id)
        assert len(in_memory_events_updated) == 2
        assert in_memory_events_updated[1].agent_key == "byte"

        # Verify healthy service successfully persists
        for _ in range(25):
            if healthy_service.metrics["success_count"] >= 1:
                break
            time.sleep(0.1)
        assert healthy_service.metrics["success_count"] >= 1

    finally:
        ps.global_trajectory_persistence = orig_persistence
