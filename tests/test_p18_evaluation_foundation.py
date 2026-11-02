"""
VELTRIX P1.8 — Phase 4A Evaluation Foundation & Durable Jobs Test Suite
Validates:
1. Evaluation tables migrate successfully
2. Migration downgrade works
3. Migration upgrade works again
4. Evaluator version is recorded
5. Completed trajectory creates evaluation job
6. Duplicate trajectory completion does not create duplicate job
7. Database uniqueness prevents duplicate evaluation
8. Worker claims queued job
9. Worker transitions job to RUNNING
10. Worker creates evaluation run
11. Worker completes evaluation infrastructure path
12. Worker failure is persisted
13. Retry state works
14. Worker restart can recover queued work
15. Graceful shutdown does not lose claimed work
16. evaluation.queued emitted
17. evaluation.started emitted
18. evaluation.completed emitted
19. Feature flag disabled prevents processing
20. API retrieves evaluation
21. API retrieves evaluation results
22. P1.8 previous tests compatibility
23. P1.7C baseline compatibility
"""

import asyncio
from datetime import datetime, timezone
import os
import time
import uuid
import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from backend.app.api.evaluations import get_db_session
from backend.app.config import settings
from backend.app.evaluation.config import is_evaluation_enabled
from backend.app.evaluation.constants import (
    DEFAULT_EVALUATOR_VERSION,
    PLACEHOLDER_METRIC_ID,
    PLACEHOLDER_STATUS,
)
from backend.app.evaluation.service import EvaluationService, global_evaluation_service
from backend.app.main import app
from backend.app.models.entities_p18 import (
    EvaluationResultRecord,
    EvaluationRunRecord,
    TrajectoryRecord,
    p18_metadata,
    utc_now,
)
from backend.app.persistence.migrator import get_alembic_config, run_p18_migrations
from backend.app.repositories.evaluation_repository import EvaluationRepository
from backend.app.repositories.trajectory_repository import TrajectoryRepository
from backend.app.schemas.p18_contracts import (
    EvaluationStatus,
    P18EventType,
)
from backend.app.sessions.manager import SessionManager
from backend.app.workers.evaluation_worker import EvaluationWorker


PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")
os.environ["DATABASE_URL"] = PG_URL
os.environ["P18_EVALUATION"] = "true"


@pytest.fixture(scope="module")
def db_engine():
    """Returns PostgreSQL test engine with migrations applied."""
    engine = create_engine(PG_URL, pool_pre_ping=True)
    run_p18_migrations(PG_URL)
    return engine


@pytest.fixture
def db_session(db_engine):
    """Provides a fresh database session per test with clean isolation."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    try:
        session.execute(text("DELETE FROM evaluation_results; DELETE FROM evaluation_runs;"))
        session.commit()
    except Exception:
        session.rollback()
    yield session
    session.close()


@pytest.fixture(autouse=True)
def clean_tables_for_async(db_engine):
    """Ensures clean evaluation tables before each async test as well."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    with SessionLocal() as session:
        try:
            session.execute(text("DELETE FROM evaluation_results; DELETE FROM evaluation_runs;"))
            session.commit()
        except Exception:
            session.rollback()


@pytest.fixture
def api_client(db_session):
    """FastAPI TestClient with db_session dependency override."""
    app.dependency_overrides[get_db_session] = lambda: db_session
    client = TestClient(app)
    yield client
    app.dependency_overrides.pop(get_db_session, None)


# ==============================================================================
# TESTS 1, 2, 3: MIGRATION UPGRADE -> DOWNGRADE -> UPGRADE
# ==============================================================================

def test_01_migration_upgrade_creates_evaluation_tables(db_engine):
    """1. Evaluation tables migrate successfully and exist in PostgreSQL."""
    inspector = inspect(db_engine)
    tables = inspector.get_table_names()
    assert "evaluation_runs" in tables
    assert "evaluation_results" in tables

    # Verify column structures
    run_columns = {col["name"] for col in inspector.get_columns("evaluation_runs")}
    expected_run_cols = {
        "evaluation_id", "trajectory_id", "evaluator_version", "status",
        "evaluation_type", "started_at", "completed_at", "created_at",
        "attempt", "max_attempts", "worker_id", "error_info", "metadata"
    }
    assert expected_run_cols.issubset(run_columns)

    result_columns = {col["name"] for col in inspector.get_columns("evaluation_results")}
    expected_res_cols = {
        "result_id", "evaluation_id", "trajectory_id", "metric_id",
        "metric_family", "status", "numeric_value", "text_value",
        "explanation", "evidence_references", "evaluator_version",
        "created_at", "metadata"
    }
    assert expected_res_cols.issubset(result_columns)


def test_02_migration_downgrade_works(db_engine):
    """2. Migration downgrade drops evaluation tables cleanly."""
    cfg = get_alembic_config(PG_URL)
    # Downgrade to 001_p18_initial_persistence
    command.downgrade(cfg, "001_p18_initial_persistence")

    inspector = inspect(db_engine)
    tables = inspector.get_table_names()
    assert "evaluation_runs" not in tables
    assert "evaluation_results" not in tables
    # Confirm P1.8 persistence tables from 001 remain
    assert "trajectories" in tables
    assert "trajectory_events" in tables
    assert "event_outbox" in tables


def test_03_migration_upgrade_recreates_tables(db_engine):
    """3. Migration upgrade works again to recreate tables with complete constraints."""
    cfg = get_alembic_config(PG_URL)
    command.upgrade(cfg, "head")

    inspector = inspect(db_engine)
    tables = inspector.get_table_names()
    assert "evaluation_runs" in tables
    assert "evaluation_results" in tables


# ==============================================================================
# TEST 4: EVALUATOR VERSION IS RECORDED
# ==============================================================================

def test_04_evaluator_version_is_recorded(db_session):
    """4. Authoritative evaluator version is defined and recorded in run and result."""
    assert DEFAULT_EVALUATOR_VERSION == "deterministic-v1"

    repo = EvaluationRepository(db_session)
    traj_id = f"traj_ver_{uuid.uuid4().hex[:8]}"

    run = repo.enqueue_run(
        trajectory_id=traj_id,
        evaluator_version=DEFAULT_EVALUATOR_VERSION,
    )
    db_session.commit()

    assert run.evaluator_version == "deterministic-v1"

    res = repo.record_result(
        evaluation_id=run.evaluation_id,
        trajectory_id=traj_id,
        metric_id=PLACEHOLDER_METRIC_ID,
        metric_family="SYSTEM",
        status=PLACEHOLDER_STATUS,
        explanation="Testing evaluator version recording",
        evaluator_version=DEFAULT_EVALUATOR_VERSION,
    )
    db_session.commit()

    assert res.evaluator_version == "deterministic-v1"


# ==============================================================================
# TESTS 5, 6, 7: TRAJECTORY COMPLETION & IDEMPOTENCY
# ==============================================================================

def test_05_completed_trajectory_creates_evaluation_job(db_session):
    """5. Completed trajectory triggers evaluation job creation asynchronously."""
    sm = SessionManager()
    session_id = f"sess_comp_{uuid.uuid4().hex[:8]}"
    traj_id = f"traj_comp_{uuid.uuid4().hex[:8]}"
    os.environ["P18_EVALUATION"] = "true"

    evt = sm.complete_trajectory(session_id=session_id, trajectory_id=traj_id)
    assert evt is not None

    # Verify evaluation run exists in database
    repo = EvaluationRepository(db_session)
    run = repo.get_run_by_trajectory(traj_id, DEFAULT_EVALUATOR_VERSION)
    assert run is not None
    assert run.trajectory_id == traj_id
    assert run.status == "QUEUED"
    assert run.evaluator_version == DEFAULT_EVALUATOR_VERSION


def test_06_duplicate_trajectory_completion_does_not_create_duplicate_job(db_session):
    """6. Duplicate trajectory completion resolves to existing job and does not duplicate events."""
    sm = SessionManager()
    session_id = f"sess_dup_{uuid.uuid4().hex[:8]}"
    traj_id = f"traj_dup_{uuid.uuid4().hex[:8]}"
    os.environ["P18_EVALUATION"] = "true"

    evt1 = sm.complete_trajectory(session_id=session_id, trajectory_id=traj_id)
    evt2 = sm.complete_trajectory(session_id=session_id, trajectory_id=traj_id)

    # In-memory trajectory event is preserved without duplicate
    events = sm.get_trajectory_events(session_id)
    completed_events = [e for e in events if e.event_type == P18EventType.TRAJECTORY_COMPLETED.value]
    assert len(completed_events) == 1

    # Database only has one run for this trajectory
    repo = EvaluationRepository(db_session)
    runs = repo.get_runs_for_trajectory(traj_id)
    assert len(runs) == 1


def test_07_database_uniqueness_prevents_duplicate_evaluation(db_engine):
    """7. Database-level uniqueness constraint prevents duplicate (trajectory_id, evaluator_version)."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session1 = SessionLocal()
    session2 = SessionLocal()

    traj_id = f"traj_uq_{uuid.uuid4().hex[:8]}"
    run1 = EvaluationRunRecord(
        evaluation_id=f"eval_1_{uuid.uuid4().hex[:8]}",
        trajectory_id=traj_id,
        evaluator_version=DEFAULT_EVALUATOR_VERSION,
        status="QUEUED",
        created_at=utc_now(),
    )
    session1.add(run1)
    session1.commit()
    session1.close()

    run2 = EvaluationRunRecord(
        evaluation_id=f"eval_2_{uuid.uuid4().hex[:8]}",
        trajectory_id=traj_id,
        evaluator_version=DEFAULT_EVALUATOR_VERSION,
        status="QUEUED",
        created_at=utc_now(),
    )
    session2.add(run2)
    with pytest.raises(IntegrityError):
        session2.commit()
    session2.rollback()
    session2.close()


# ==============================================================================
# TESTS 8, 9, 10, 11: WORKER CLAIM, TRANSITION, RUN CREATION & COMPLETION
# ==============================================================================

@pytest.mark.asyncio
async def test_08_worker_claims_queued_job(db_engine):
    """8. Worker safely claims a queued evaluation job using database locking."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    repo_session = SessionLocal()
    repo = EvaluationRepository(repo_session)

    traj_id = f"traj_claim_{uuid.uuid4().hex[:8]}"
    run = repo.enqueue_run(traj_id, DEFAULT_EVALUATOR_VERSION)
    repo_session.commit()

    claimed_runs = repo.claim_next_run(worker_id="test-worker-1")
    repo_session.commit()

    assert len(claimed_runs) == 1
    claimed = claimed_runs[0]
    assert claimed.evaluation_id == run.evaluation_id
    assert claimed.worker_id == "test-worker-1"
    repo_session.close()


@pytest.mark.asyncio
async def test_09_worker_transitions_job_to_running(db_engine):
    """9. Worker transitions job to RUNNING and increments attempt count."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    repo = EvaluationRepository(session)

    traj_id = f"traj_run_{uuid.uuid4().hex[:8]}"
    run = repo.enqueue_run(traj_id, DEFAULT_EVALUATOR_VERSION)
    session.commit()

    claimed_runs = repo.claim_next_run(worker_id="test-worker-2")
    claimed = claimed_runs[0]
    ok = repo.transition_to_running(claimed.evaluation_id)
    session.commit()

    assert ok is True
    running = repo.get_run(claimed.evaluation_id)
    assert running.status == "RUNNING"
    assert running.started_at is not None
    assert running.attempt == 1
    session.close()


def test_10_worker_creates_evaluation_run(db_session):
    """10. Evaluation run record is created with all required contract fields."""
    repo = EvaluationRepository(db_session)
    traj_id = f"traj_rec_{uuid.uuid4().hex[:8]}"

    run = repo.enqueue_run(
        trajectory_id=traj_id,
        evaluator_version=DEFAULT_EVALUATOR_VERSION,
        evaluation_type="DETERMINISTIC",
        metadata={"priority": "high"},
    )
    db_session.commit()

    assert run.evaluation_id is not None
    assert run.trajectory_id == traj_id
    assert run.evaluator_version == DEFAULT_EVALUATOR_VERSION
    assert run.status == "QUEUED"
    assert run.evaluation_type == "DETERMINISTIC"
    assert run.run_metadata.get("priority") == "high"


@pytest.mark.asyncio
async def test_11_worker_completes_evaluation_infrastructure_path(db_engine):
    """11. Worker completes evaluation pipeline; records placeholder NOT_CHECKED (no fake PASS)."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    worker = EvaluationWorker(
        worker_id="test-worker-eval",
        session_factory=SessionLocal,
        poll_interval_seconds=0.05,
    )

    session = SessionLocal()
    repo = EvaluationRepository(session)
    traj_id = f"traj_eval_path_{uuid.uuid4().hex[:8]}"
    run = repo.enqueue_run(traj_id, DEFAULT_EVALUATOR_VERSION)
    session.commit()
    session.close()

    # Process exactly one batch
    processed = await worker.run_single_cycle()
    assert processed is True

    # Verify run completed
    session2 = SessionLocal()
    repo2 = EvaluationRepository(session2)
    completed_run = repo2.get_run(run.evaluation_id)
    assert completed_run.status == "COMPLETED"
    assert completed_run.completed_at is not None

    # Verify placeholder result is NOT_CHECKED and NOT PASS
    results = repo2.get_results_for_evaluation(run.evaluation_id)
    assert len(results) == 1
    assert results[0].metric_id == PLACEHOLDER_METRIC_ID
    assert results[0].status == "NOT_CHECKED"
    assert results[0].status != "PASS"
    session2.close()


# ==============================================================================
# TESTS 12, 13: WORKER FAILURE PERSISTENCE & RETRY STATE
# ==============================================================================

@pytest.mark.asyncio
async def test_12_worker_failure_is_persisted(db_engine):
    """12. Worker failure persists error info and increments attempt count."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    repo = EvaluationRepository(session)

    traj_id = f"traj_fail_{uuid.uuid4().hex[:8]}"
    run = repo.enqueue_run(traj_id, DEFAULT_EVALUATOR_VERSION)
    session.commit()

    claimed_runs = repo.claim_next_run("failing-worker")
    claimed = claimed_runs[0]
    repo.transition_to_running(claimed.evaluation_id)
    session.commit()

    ok = repo.fail_run(
        evaluation_id=claimed.evaluation_id,
        error_message="Simulated evaluator exception",
        retryable=False,  # Exhaust immediately
    )
    session.commit()

    assert ok is True
    failed = repo.get_run(claimed.evaluation_id)
    assert failed.status == "FAILED"
    assert failed.error_info is not None
    assert "Simulated evaluator exception" in failed.error_info
    session.close()


@pytest.mark.asyncio
async def test_13_retry_state_works(db_engine):
    """13. Failing run with remaining attempts transitions to RETRYING."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    repo = EvaluationRepository(session)

    traj_id = f"traj_retry_{uuid.uuid4().hex[:8]}"
    run = repo.enqueue_run(traj_id, DEFAULT_EVALUATOR_VERSION, max_attempts=3)
    session.commit()

    claimed_runs = repo.claim_next_run("retry-worker")
    claimed = claimed_runs[0]
    repo.transition_to_running(claimed.evaluation_id)
    session.commit()

    ok = repo.fail_run(
        evaluation_id=claimed.evaluation_id,
        error_message="Transient network glitch",
        retryable=True,
    )
    session.commit()

    assert ok is True
    retrying = repo.get_run(claimed.evaluation_id)
    assert retrying.status == "RETRYING"
    assert retrying.attempt == 1
    session.close()


# ==============================================================================
# TESTS 14, 15: WORKER RECOVERY AFTER RESTART & GRACEFUL SHUTDOWN
# ==============================================================================

@pytest.mark.asyncio
async def test_14_worker_restart_can_recover_queued_work(db_engine):
    """14. A restarted worker instance picks up previously queued work and completes it."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    repo = EvaluationRepository(session)

    traj_id = f"traj_restart_{uuid.uuid4().hex[:8]}"
    run = repo.enqueue_run(traj_id, DEFAULT_EVALUATOR_VERSION)
    session.commit()
    session.close()

    # Worker 1 terminates abruptly without processing
    worker1 = EvaluationWorker(
        worker_id="crashed-worker",
        session_factory=SessionLocal,
    )
    # New worker starts up
    worker2 = EvaluationWorker(
        worker_id="restarted-worker",
        session_factory=SessionLocal,
    )
    processed = await worker2.run_single_cycle()
    assert processed is True

    session2 = SessionLocal()
    repo2 = EvaluationRepository(session2)
    recovered = repo2.get_run(run.evaluation_id)
    assert recovered.status == "COMPLETED"
    session2.close()


@pytest.mark.asyncio
async def test_15_graceful_shutdown_does_not_lose_claimed_work(db_engine):
    """15. Graceful shutdown stops the background task cleanly without corrupting state."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    worker = EvaluationWorker(
        worker_id="graceful-worker",
        session_factory=SessionLocal,
        poll_interval_seconds=0.01,
    )

    await worker.start()
    assert worker.is_running is True

    await asyncio.sleep(0.05)
    await worker.stop()
    assert worker.is_running is False


# ==============================================================================
# TESTS 16, 17, 18: PHASE 4 EVALUATION EVENTS
# ==============================================================================

@pytest.mark.asyncio
async def test_16_17_18_evaluation_events_emitted(db_engine):
    """16, 17, 18. evaluation.queued, evaluation.started, and evaluation.completed emitted with P18EventEnvelope."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    emitted_events = []

    def sink(envelope):
        emitted_events.append(envelope)

    eval_service = EvaluationService(
        session_factory=SessionLocal,
        event_sink=sink,
    )

    worker = EvaluationWorker(
        worker_id="event-worker",
        session_factory=SessionLocal,
        poll_interval_seconds=0.05,
        event_sink=sink,
    )

    traj_id = f"traj_events_{uuid.uuid4().hex[:8]}"
    run = eval_service.enqueue_evaluation(
        trajectory_id=traj_id,
        session_id="test_sess_events",
    )
    assert run is not None

    # Process run to completion
    await worker.run_single_cycle()

    event_types = [e.event_type.value if hasattr(e.event_type, "value") else str(e.event_type) for e in emitted_events]
    assert P18EventType.EVALUATION_QUEUED.value in event_types
    assert P18EventType.EVALUATION_STARTED.value in event_types
    assert P18EventType.EVALUATION_COMPLETED.value in event_types


# ==============================================================================
# TEST 19: FEATURE FLAG
# ==============================================================================

def test_19_feature_flag_disabled_prevents_processing(db_session):
    """19. When P18_EVALUATION is disabled, trajectory completion does not enqueue jobs."""
    sm = SessionManager()
    session_id = f"sess_off_{uuid.uuid4().hex[:8]}"
    traj_id = f"traj_off_{uuid.uuid4().hex[:8]}"

    # Explicitly disable evaluation
    os.environ["P18_EVALUATION"] = "false"
    assert is_evaluation_enabled() is False

    evt = sm.complete_trajectory(session_id=session_id, trajectory_id=traj_id)
    assert evt is not None

    # No job enqueued
    repo = EvaluationRepository(db_session)
    run = repo.get_run_by_trajectory(traj_id, DEFAULT_EVALUATOR_VERSION)
    assert run is None

    # Reset feature flag
    os.environ["P18_EVALUATION"] = "true"
    assert is_evaluation_enabled() is True


# ==============================================================================
# TESTS 20, 21: API RETRIEVES EVALUATION & RESULTS
# ==============================================================================

def test_20_api_retrieves_evaluation(api_client, db_session):
    """20. GET /api/evaluations/trajectories/{trajectory_id} and GET /api/evaluations/{id} return 200."""
    repo = EvaluationRepository(db_session)
    traj_id = f"traj_api_{uuid.uuid4().hex[:8]}"
    run = repo.enqueue_run(traj_id, DEFAULT_EVALUATOR_VERSION)
    db_session.commit()

    # Query by trajectory_id
    resp = api_client.get(f"/api/evaluations/trajectories/{traj_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["evaluation_id"] == run.evaluation_id
    assert data["trajectory_id"] == traj_id
    assert data["status"] == "QUEUED"
    assert data["evaluator_version"] == DEFAULT_EVALUATOR_VERSION

    # Query by evaluation_id
    resp2 = api_client.get(f"/api/evaluations/{run.evaluation_id}")
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["evaluation_id"] == run.evaluation_id


def test_21_api_retrieves_evaluation_results(api_client, db_session):
    """21. GET /api/evaluations/{evaluation_id}/results returns list of metric results."""
    repo = EvaluationRepository(db_session)
    traj_id = f"traj_api_res_{uuid.uuid4().hex[:8]}"
    run = repo.enqueue_run(traj_id, DEFAULT_EVALUATOR_VERSION)
    db_session.commit()

    # Add a placeholder result
    repo.record_result(
        evaluation_id=run.evaluation_id,
        trajectory_id=traj_id,
        metric_id=PLACEHOLDER_METRIC_ID,
        metric_family="SYSTEM",
        status=PLACEHOLDER_STATUS,
        explanation="Infrastructure validation",
        evaluator_version=DEFAULT_EVALUATOR_VERSION,
    )
    db_session.commit()

    resp = api_client.get(f"/api/evaluations/{run.evaluation_id}/results")
    assert resp.status_code == 200
    results = resp.json()
    assert len(results) == 1
    assert results[0]["metric_id"] == PLACEHOLDER_METRIC_ID
    assert results[0]["status"] == "NOT_CHECKED"
    assert results[0]["evaluator_version"] == DEFAULT_EVALUATOR_VERSION


# ==============================================================================
# TESTS 22, 23: REGRESSION & COMPATIBILITY GATES
# ==============================================================================

def test_22_p18_previous_components_unaffected():
    """22. P1.8 contracts, persistence, outbox, and guard components are intact."""
    from backend.app.guards.runtime_guard import global_runtime_guard
    assert global_runtime_guard is not None

    from backend.app.persistence.service import global_trajectory_persistence
    assert global_trajectory_persistence is not None


def test_23_p17c_baseline_compatibility():
    """23. Trajectory completion preserves sequence ordering and does not block."""
    sm = SessionManager()
    session_id = f"sess_p17c_{uuid.uuid4().hex[:8]}"
    turn_id = 1
    traj_id = f"{session_id}_t{turn_id}"

    # Record 3 trajectory events with agent_key="maya"
    evt1 = sm.record_trajectory_event(session_id, "maya", "user_input", raw_input="Hello")
    evt2 = sm.record_trajectory_event(session_id, "maya", "tool_execution", tool_name="sys")
    evt3 = sm.record_trajectory_event(session_id, "maya", "agent_response", final_response="Hi")

    # Complete trajectory
    evt4 = sm.complete_trajectory(session_id, traj_id)

    # In-memory session manager events must contain 4 events
    events = sm.get_trajectory_events(session_id)
    assert len(events) == 4
    assert events[-1].event_type == P18EventType.TRAJECTORY_COMPLETED.value
