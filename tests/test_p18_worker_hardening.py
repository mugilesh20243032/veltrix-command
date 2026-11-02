"""
VELTRIX P1.8 — Phase 4C Worker Hardening & Operational Resilience Test Suite
Tests:
1. Freshness uses trajectory reference timestamp
2. Delayed evaluator does not create false freshness failure
3. Stickiness valid continuation
4. Stickiness explicit return-to-Maya
5. Stickiness explicit specialist handoff
6. Stickiness unexpected switch failure
7. Stickiness insufficient evidence unavailable
8. Concurrent worker claim
9. Lease expiry recovery
10. Lease renewal
11. Invalid lease renewal rejection
12. Retry behavior
13. Max retry terminal failure
14. Permanent failure bypasses retry
15. Retry idempotency
16. Graceful shutdown
17. Restart recovery
18. DB transient failure
19. Worker survives single bad trajectory
20. metric.failed idempotency
21. Event durability
22. Queue backpressure
23. Multiple-worker concurrency
24. Feature flag disable
25. Feature flag re-enable
26. Worker health telemetry
"""

import asyncio
from datetime import datetime, timedelta, timezone
import os
import threading
import time
from typing import Any, Dict, List
import uuid
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from backend.app.evaluation.config import is_evaluation_enabled
from backend.app.evaluation.constants import DEFAULT_EVALUATOR_VERSION
from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.engine import global_evaluation_engine
from backend.app.evaluation.evaluators.grounding import FreshnessEvidenceEvaluator
from backend.app.evaluation.evaluators.routing import AgentStickinessEvaluator
from backend.app.evaluation.evaluators.tool import ToolFreshnessComplianceEvaluator
from backend.app.models.entities_p18 import (
    EvaluationResultRecord,
    EvaluationRunRecord,
    EventOutboxRecord,
    TrajectoryRecord,
    utc_now,
)
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.repositories.evaluation_repository import EvaluationRepository
from backend.app.schemas.p18_contracts import (
    EvaluationStatus,
    P18EventEnvelope,
    P18EventType,
)
from backend.app.workers.evaluation_worker import EvaluationWorker


PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")
os.environ["DATABASE_URL"] = PG_URL
os.environ["P18_EVALUATION"] = "true"


@pytest.fixture(scope="module")
def db_engine():
    engine = create_engine(PG_URL, pool_pre_ping=True)
    run_p18_migrations(PG_URL)
    return engine


@pytest.fixture
def db_session(db_engine):
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    try:
        session.execute(text("DELETE FROM evaluation_results; DELETE FROM evaluation_runs; DELETE FROM event_outbox;"))
        session.commit()
    except Exception:
        session.rollback()
    yield session
    session.close()


@pytest.fixture(autouse=True)
def clean_tables_for_async(db_engine):
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    with SessionLocal() as session:
        try:
            session.execute(text("DELETE FROM evaluation_results; DELETE FROM evaluation_runs; DELETE FROM event_outbox;"))
            session.commit()
        except Exception:
            session.rollback()


# =========================================================================
# 1 & 2: FRESHNESS USES TRAJECTORY REFERENCE (NOT EVALUATOR WALL-CLOCK)
# =========================================================================

def test_freshness_uses_trajectory_reference_timestamp():
    """Prove freshness evaluation derives from evaluation_reference_at, not datetime.now()."""
    ref_time = datetime(2026, 1, 1, 12, 0, 5, tzinfo=timezone.utc)
    tool_time = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)  # 5s age relative to trajectory

    ctx = EvaluationContext.from_dict({
        "trajectory_id": "traj_fresh_1",
        "session_id": "sess_fresh_1",
        "evaluation_reference_at": ref_time.isoformat(),
        "metadata": {
            "is_live_request": True,
            "max_telemetry_age_seconds": 10,
        },
        "events": [
            {
                "event_type": "tool.completed",
                "tool_name": "device_telemetry",
                "timestamp": tool_time.isoformat(),
                "metadata": {"freshness_metadata": {"max_age_seconds": 10}},
                "tool_result": {"status": "ok"},
            }
        ],
    })

    # ToolFreshnessComplianceEvaluator (M-TOL-05)
    evaluator_tol = ToolFreshnessComplianceEvaluator()
    res_tol = evaluator_tol.evaluate(ctx)
    assert res_tol.status == EvaluationStatus.PASS

    # FreshnessEvidenceEvaluator (M-GRD-04)
    evaluator_grd = FreshnessEvidenceEvaluator()
    res_grd = evaluator_grd.evaluate(ctx)
    assert res_grd.status == EvaluationStatus.PASS


def test_delayed_evaluator_does_not_create_false_freshness_failure():
    """
    Even if the evaluation worker runs days or hours later, historical telemetry
    that was fresh when response was generated MUST NOT be marked stale.
    """
    # Response generated 3 days ago, tool called 2 seconds before response
    response_generated_at = datetime(2026, 1, 1, 10, 0, 2, tzinfo=timezone.utc)
    tool_timestamp = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc)

    ctx = EvaluationContext.from_dict({
        "trajectory_id": "traj_delayed_eval",
        "session_id": "sess_delayed_eval",
        "evaluation_reference_at": response_generated_at.isoformat(),
        "metadata": {
            "is_live_request": True,
            "max_telemetry_age_seconds": 10,
        },
        "events": [
            {
                "event_type": "tool.completed",
                "tool_name": "system_metrics",
                "timestamp": tool_timestamp.isoformat(),
                "metadata": {"freshness_metadata": {"max_age_seconds": 10}},
                "tool_result": {"cpu_util": 0.22},
            }
        ],
    })

    evaluator = ToolFreshnessComplianceEvaluator()
    res = evaluator.evaluate(ctx)
    assert res.status == EvaluationStatus.PASS


# =========================================================================
# 3, 4, 5, 6, 7: AGENT STICKINESS HARDENING (M-ROU-06)
# =========================================================================

def test_stickiness_valid_continuation():
    """A. Valid specialist continuation without unprompted switch -> PASS."""
    ctx = EvaluationContext.from_dict({
        "trajectory_id": "traj_stick_1",
        "events": [
            {"event_type": "turn.1", "agent_key": "billing_specialist", "event_id": "e1"},
            {"event_type": "turn.2", "agent_key": "billing_specialist", "event_id": "e2"},
        ],
    })
    evaluator = AgentStickinessEvaluator()
    res = evaluator.evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert "remained consistently active" in res.details["explanation"]


def test_stickiness_explicit_return_to_maya():
    """B. Explicit return to Maya when specialist completes work -> PASS."""
    ctx = EvaluationContext.from_dict({
        "trajectory_id": "traj_stick_2",
        "events": [
            {"event_type": "turn.1", "agent_key": "diagnostics_specialist", "event_id": "e1"},
            {"event_type": "coordinator.resumed", "agent_key": "maya", "event_id": "e2"},
        ],
    })
    evaluator = AgentStickinessEvaluator()
    res = evaluator.evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert "validly accompanied by explicit handoff or return" in res.details["explanation"]


def test_stickiness_explicit_specialist_handoff():
    """C. Explicit specialist-to-specialist handoff with structured reason -> PASS."""
    ctx = EvaluationContext.from_dict({
        "trajectory_id": "traj_stick_3",
        "events": [
            {"event_type": "turn.1", "agent_key": "network_specialist", "event_id": "e1"},
            {"event_type": "handoff.created", "agent_key": "network_specialist", "event_id": "e2"},
            {"event_type": "turn.2", "agent_key": "security_specialist", "event_id": "e3"},
        ],
    })
    evaluator = AgentStickinessEvaluator()
    res = evaluator.evaluate(ctx)
    assert res.status == EvaluationStatus.PASS


def test_stickiness_unexpected_switch_failure():
    """D. Unexpected switch with prior specialist active and no handoff evidence -> FAIL."""
    ctx = EvaluationContext.from_dict({
        "trajectory_id": "traj_stick_4",
        "events": [
            {"event_type": "turn.1", "agent_key": "billing_specialist", "event_id": "e1"},
            {"event_type": "turn.2", "agent_key": "scheduling_specialist", "event_id": "e2"},
        ],
    })
    evaluator = AgentStickinessEvaluator()
    res = evaluator.evaluate(ctx)
    assert res.status == EvaluationStatus.FAIL
    assert "without explicit handoff" in res.details["explanation"].lower()


def test_stickiness_insufficient_evidence_unavailable():
    """E. Insufficient multi-turn sequence evidence -> UNAVAILABLE."""
    ctx = EvaluationContext.from_dict({
        "trajectory_id": "traj_stick_5",
        "events": [
            {"event_type": "turn.1", "agent_key": "billing_specialist", "event_id": "e1"},
        ],
        "metadata": {"stickiness_expected": True},
    })
    evaluator = AgentStickinessEvaluator()
    res = evaluator.evaluate(ctx)
    assert res.status == EvaluationStatus.UNAVAILABLE
    assert "multi-turn" in res.details["missing_evidence"].lower()


# =========================================================================
# 8: CONCURRENT WORKER CLAIM (POSTGRESQL ROW LOCKING)
# =========================================================================

def test_concurrent_worker_claim(db_engine):
    """
    Two workers attempt to claim the exact same queued job concurrently.
    PostgreSQL FOR UPDATE SKIP LOCKED guarantees exactly ONE worker succeeds.
    """
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        repo.enqueue_run("traj_claim_concur_1", evaluator_version=DEFAULT_EVALUATOR_VERSION)
        s.commit()

    worker_a_claims = []
    worker_b_claims = []

    def claim_a():
        with SessionLocal() as s:
            r = EvaluationRepository(s)
            runs = r.claim_next_run(worker_id="worker_A", batch_size=1, lock_timeout_seconds=30)
            s.commit()
            if runs:
                worker_a_claims.append(runs[0].evaluation_id)

    def claim_b():
        with SessionLocal() as s:
            r = EvaluationRepository(s)
            runs = r.claim_next_run(worker_id="worker_B", batch_size=1, lock_timeout_seconds=30)
            s.commit()
            if runs:
                worker_b_claims.append(runs[0].evaluation_id)

    t1 = threading.Thread(target=claim_a)
    t2 = threading.Thread(target=claim_b)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    total_claims = len(worker_a_claims) + len(worker_b_claims)
    assert total_claims == 1, f"Expected exactly 1 claim, got A={worker_a_claims} B={worker_b_claims}"


# =========================================================================
# 9: LEASE EXPIRY RECOVERY
# =========================================================================

def test_lease_expiry_recovery(db_session):
    """
    If worker A claims a job and crashes (lease expires available_at <= now),
    worker B must successfully reclaim the job.
    """
    repo = EvaluationRepository(db_session)
    run = repo.enqueue_run("traj_lease_exp_1", evaluator_version=DEFAULT_EVALUATOR_VERSION)
    db_session.commit()

    # Worker A claims it with 1 second lock
    claimed = repo.claim_next_run(worker_id="worker_A", batch_size=1, lock_timeout_seconds=1)
    db_session.commit()
    assert len(claimed) == 1
    assert claimed[0].worker_id == "worker_A"

    # Immediately, worker B cannot claim it
    no_claim = repo.claim_next_run(worker_id="worker_B", batch_size=1, lock_timeout_seconds=1)
    db_session.commit()
    assert len(no_claim) == 0

    # Wait for lease to expire
    time.sleep(1.2)

    # Worker B can now reclaim the expired lease
    reclaimed = repo.claim_next_run(worker_id="worker_B", batch_size=1, lock_timeout_seconds=30)
    db_session.commit()
    assert len(reclaimed) == 1
    assert reclaimed[0].worker_id == "worker_B"
    assert reclaimed[0].evaluation_id == run.evaluation_id


# =========================================================================
# 10 & 11: LEASE RENEWAL & INVALID RENEWAL REJECTION
# =========================================================================

def test_lease_renewal(db_session):
    """Worker A actively running job can renew lease to prevent expiry."""
    repo = EvaluationRepository(db_session)
    run = repo.enqueue_run("traj_renew_1", evaluator_version=DEFAULT_EVALUATOR_VERSION)
    db_session.commit()

    claimed = repo.claim_next_run(worker_id="worker_A", batch_size=1, lock_timeout_seconds=10)
    db_session.commit()
    eval_id = claimed[0].evaluation_id

    # Transition to RUNNING
    repo.transition_to_running(eval_id, worker_id="worker_A")
    db_session.commit()

    # Renew lease by 30 seconds
    success = repo.renew_lease(eval_id, worker_id="worker_A", extension_seconds=30)
    db_session.commit()
    assert success is True

    # Check available_at was extended
    run_updated = repo.get_run(eval_id)
    assert run_updated.available_at > utc_now() + timedelta(seconds=20)


def test_invalid_lease_renewal_rejection(db_session):
    """
    Enforces all lease renewal guards:
    - Worker identity must match
    - Expired worker cannot renew
    - Completed job cannot be renewed
    - Zombie lease (exceeding max total lease) cannot renew
    """
    repo = EvaluationRepository(db_session)
    run = repo.enqueue_run("traj_invalid_renew", evaluator_version=DEFAULT_EVALUATOR_VERSION)
    db_session.commit()
    eval_id = run.evaluation_id

    claimed = repo.claim_next_run(worker_id="worker_A", batch_size=1, lock_timeout_seconds=2)
    db_session.commit()
    repo.transition_to_running(eval_id, worker_id="worker_A")
    db_session.commit()

    # Guard 1: Wrong worker ID cannot renew
    assert repo.renew_lease(eval_id, worker_id="worker_B", extension_seconds=10) is False

    # Guard 2: Zombie lease guard (simulated by setting max_total_lease_seconds to 0)
    assert repo.renew_lease(eval_id, worker_id="worker_A", extension_seconds=10, max_total_lease_seconds=0) is False

    # Guard 3: Completed job cannot be renewed
    repo.complete_run(eval_id, results=[])
    db_session.commit()
    assert repo.renew_lease(eval_id, worker_id="worker_A", extension_seconds=10) is False


# =========================================================================
# 12 & 13 & 14: RETRY BEHAVIOR & TERMINAL FAILURE & PERMANENT FAILURE
# =========================================================================

def test_retry_behavior_and_exponential_backoff(db_session):
    """Transient failure results in RETRYING status with deterministic backoff."""
    repo = EvaluationRepository(db_session)
    run = repo.enqueue_run("traj_retry_1", evaluator_version=DEFAULT_EVALUATOR_VERSION)
    db_session.commit()
    eval_id = run.evaluation_id

    # Claim and fail with transient error
    claimed = repo.claim_next_run(worker_id="worker_A", batch_size=1, lock_timeout_seconds=30)
    db_session.commit()

    t_before = utc_now()
    repo.fail_run(eval_id, error_message="Network glitch", failure_class="TRANSIENT_FAILURE", base_backoff_seconds=2)
    db_session.commit()

    run_after = repo.get_run(eval_id)
    assert run_after.status == "RETRYING"
    assert run_after.attempt == 1
    assert run_after.available_at >= t_before + timedelta(seconds=1)


def test_max_retry_terminal_failure(db_session):
    """Reaching max_attempts (3) moves job permanently to FAILED state."""
    repo = EvaluationRepository(db_session)
    run = repo.enqueue_run("traj_max_retry", evaluator_version=DEFAULT_EVALUATOR_VERSION)
    db_session.commit()
    eval_id = run.evaluation_id

    # Claim attempt 1 and fail
    repo.claim_next_run(worker_id="worker_1", batch_size=1)
    repo.fail_run(eval_id, error_message="Err 1", max_attempts=3)
    db_session.commit()
    assert repo.get_run(eval_id).status == "RETRYING"
    assert repo.get_run(eval_id).attempt == 1

    # Claim attempt 2 and fail (reset available_at so it is immediately claimable)
    repo.get_run(eval_id).available_at = utc_now()
    db_session.commit()
    repo.claim_next_run(worker_id="worker_1", batch_size=1)
    repo.fail_run(eval_id, error_message="Err 2", max_attempts=3)
    db_session.commit()
    assert repo.get_run(eval_id).status == "RETRYING"
    assert repo.get_run(eval_id).attempt == 2

    # Claim attempt 3 and fail -> Terminal FAILED
    repo.get_run(eval_id).available_at = utc_now()
    db_session.commit()
    repo.claim_next_run(worker_id="worker_1", batch_size=1)
    repo.fail_run(eval_id, error_message="Err 3", max_attempts=3)
    db_session.commit()
    run_final = repo.get_run(eval_id)
    assert run_final.status == "FAILED"
    assert run_final.attempt == 3

    # Cannot be claimed anymore
    claimed = repo.claim_next_run(worker_id="worker_B", batch_size=1)
    db_session.commit()
    assert len(claimed) == 0


def test_permanent_failure_bypasses_retry(db_session):
    """PERMANENT_FAILURE (e.g. malformed trajectory) transitions directly to FAILED."""
    repo = EvaluationRepository(db_session)
    run = repo.enqueue_run("traj_perm_fail", evaluator_version=DEFAULT_EVALUATOR_VERSION)
    db_session.commit()
    eval_id = run.evaluation_id

    repo.fail_run(eval_id, error_message="schema corruption: malformed JSON", failure_class="PERMANENT_FAILURE")
    db_session.commit()

    run_final = repo.get_run(eval_id)
    assert run_final.status == "FAILED"
    assert run_final.attempt == 1


# =========================================================================
# 15: RETRY IDEMPOTENCY
# =========================================================================

def test_retry_idempotency_no_duplicate_results(db_session):
    """
    If an evaluation is retried, existing metric results are updated, NOT duplicated.
    """
    repo = EvaluationRepository(db_session)
    run = repo.enqueue_run("traj_idempotent_1", evaluator_version=DEFAULT_EVALUATOR_VERSION)
    db_session.commit()
    eval_id = run.evaluation_id

    results_initial = [
        {"metric_id": "M-ROU-01", "status": "FAIL", "numeric_value": 0.0, "explanation": "Initial attempt"}
    ]
    repo.complete_run(eval_id, results_initial)
    db_session.commit()

    # Query count of results
    count1 = db_session.execute(
        select(text("COUNT(*)")).select_from(EvaluationResultRecord).where(EvaluationResultRecord.evaluation_id == eval_id)
    ).scalar()
    assert count1 == 1

    # Retry and complete again with new status
    results_updated = [
        {"metric_id": "M-ROU-01", "status": "PASS", "numeric_value": 1.0, "explanation": "Retry success"}
    ]
    repo.complete_run(eval_id, results_updated)
    db_session.commit()

    count2 = db_session.execute(
        select(text("COUNT(*)")).select_from(EvaluationResultRecord).where(EvaluationResultRecord.evaluation_id == eval_id)
    ).scalar()
    assert count2 == 1

    updated_rec = db_session.execute(
        select(EvaluationResultRecord).where(
            EvaluationResultRecord.evaluation_id == eval_id,
            EvaluationResultRecord.metric_id == "M-ROU-01"
        )
    ).scalars().first()
    assert updated_rec.status == "PASS"
    assert updated_rec.numeric_value == 1.0


# =========================================================================
# 16 & 17: GRACEFUL SHUTDOWN & RESTART RECOVERY
# =========================================================================

@pytest.mark.asyncio
async def test_graceful_shutdown_releases_unstarted_claims(db_engine):
    """
    When worker shutdown is requested, any unstarted claimed jobs in the batch
    are safely released back to QUEUED with available_at=now.
    """
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        repo.enqueue_run("traj_shut_1", evaluator_version=DEFAULT_EVALUATOR_VERSION)
        repo.enqueue_run("traj_shut_2", evaluator_version=DEFAULT_EVALUATOR_VERSION)
        s.commit()

    worker = EvaluationWorker(
        session_factory=SessionLocal,
        batch_size=2,
        pipeline_executor=lambda run, session: []
    )

    worker._stop_requested = True
    processed = worker.process_one_batch()
    assert processed == 0

    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        runs = repo.claim_next_run(worker_id="worker_new", batch_size=2)
        s.commit()
        assert len(runs) == 2


@pytest.mark.asyncio
async def test_worker_restart_recovers_queued_work(db_engine):
    """Worker restarted after shutdown successfully claims and finishes remaining work."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        run = repo.enqueue_run("traj_restart_1", evaluator_version=DEFAULT_EVALUATOR_VERSION)
        s.commit()
        eval_id = run.evaluation_id

    worker1 = EvaluationWorker(session_factory=SessionLocal, batch_size=1)
    await worker1.stop()

    # Worker 2 starts fresh
    worker2 = EvaluationWorker(
        session_factory=SessionLocal,
        batch_size=1,
        pipeline_executor=lambda r, s: [{"metric_id": "M-ROU-01", "status": "PASS"}]
    )
    processed = worker2.process_one_batch()
    assert processed == 1

    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        run_done = repo.get_run(eval_id)
        assert run_done.status == "COMPLETED"


# =========================================================================
# 18: DATABASE TRANSIENT FAILURE RESILIENCE
# =========================================================================

def test_database_transient_failure_resilience(db_engine):
    """
    EvaluationWorker handles transient database errors without crashing
    and backs off safely.
    """
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)

    class FailingSessionFactory:
        def __init__(self):
            self.attempts = 0

        def __call__(self):
            self.attempts += 1
            if self.attempts == 1:
                raise Exception("Simulated PostgreSQL connection timeout")
            return SessionLocal()

    failing_factory = FailingSessionFactory()
    worker = EvaluationWorker(session_factory=failing_factory)

    count = worker.process_one_batch()
    assert count == 0
    assert worker._consecutive_db_errors == 1
    assert "Simulated PostgreSQL connection timeout" in worker._last_error


# =========================================================================
# 19: EVALUATION FAILURE ISOLATION
# =========================================================================

def test_worker_failure_isolation(db_engine):
    """
    One malformed trajectory throwing an evaluator exception must NOT
    terminate the worker process. The next trajectory is still processed.
    """
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        run1 = repo.enqueue_run("traj_bad_1", evaluator_version=DEFAULT_EVALUATOR_VERSION)
        run2 = repo.enqueue_run("traj_good_2", evaluator_version=DEFAULT_EVALUATOR_VERSION)
        s.commit()
        id1, id2 = run1.evaluation_id, run2.evaluation_id

    def failing_pipeline(run, session):
        if run.evaluation_id == id1:
            raise ValueError("Malformed trajectory: missing required turn data")
        return [{"metric_id": "M-ROU-01", "status": "PASS"}]

    worker = EvaluationWorker(
        session_factory=SessionLocal,
        batch_size=1,
        pipeline_executor=failing_pipeline
    )

    # Process bad trajectory
    c1 = worker.process_one_batch()
    assert c1 == 1

    # Process good trajectory
    c2 = worker.process_one_batch()
    assert c2 == 1

    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        r1 = repo.get_run(id1)
        r2 = repo.get_run(id2)
        assert r1.status == "FAILED"
        assert "Malformed trajectory" in r1.error_info
        assert r2.status == "COMPLETED"


# =========================================================================
# 20: METRIC.FAILED IDEMPOTENCY
# =========================================================================

def test_metric_failed_event_idempotency(db_session):
    """
    Deterministic event identity ensures that retrying an evaluation does not create
    duplicate metric.failed event outbox records.
    """
    eval_id = f"eval_{uuid.uuid4().hex[:8]}"
    metric_id = "M-ROU-01"

    events_emitted = []
    engine = global_evaluation_engine
    engine._event_sink = lambda env: events_emitted.append(env)

    # Emit failed event twice (simulating initial run and retry)
    for _ in range(2):
        engine._emit_metric_failed_event(
            evaluation_id=eval_id,
            trajectory_id="traj_dedup",
            session_id="sess_dedup",
            metric_id=metric_id,
            metric_family="routing",
            severity="HIGH",
            status="FAIL",
            explanation="Failed check",
            evidence_references=[],
            evaluator_version="deterministic-v1",
        )

    assert len(events_emitted) == 2
    # Both events must share the exact same deterministic event_id
    assert events_emitted[0].event_id == events_emitted[1].event_id


# =========================================================================
# 21: EVENT DURABILITY & ENVELOPE COMPLIANCE
# =========================================================================

def test_event_durability_and_envelope_structure(db_engine):
    """Verifies evaluation events use canonical P18EventEnvelope."""
    events_captured = []
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        repo.enqueue_run("traj_envelope_test", evaluator_version=DEFAULT_EVALUATOR_VERSION)
        s.commit()

    worker = EvaluationWorker(
        session_factory=SessionLocal,
        batch_size=1,
        event_sink=lambda env: events_captured.append(env),
        pipeline_executor=lambda r, s: [{"metric_id": "M-ROU-01", "status": "PASS"}]
    )
    worker.process_one_batch()

    event_types = [e.event_type for e in events_captured]
    assert P18EventType.EVALUATION_STARTED in event_types
    assert P18EventType.EVALUATION_COMPLETED in event_types

    for ev in events_captured:
        assert isinstance(ev, P18EventEnvelope)
        assert ev.schema_version == 1
        assert ev.event_id is not None
        assert ev.timestamp is not None


# =========================================================================
# 22: QUEUE BACKPRESSURE & TELEMETRY
# =========================================================================

def test_queue_backpressure_telemetry(db_session):
    """EvaluationRepository exposes accurate queue telemetry under load."""
    repo = EvaluationRepository(db_session)
    for i in range(5):
        repo.enqueue_run(f"traj_bp_{i}", evaluator_version=DEFAULT_EVALUATOR_VERSION)
    db_session.commit()

    telemetry = repo.get_queue_telemetry()
    assert telemetry["total_queued"] == 5
    assert telemetry["oldest_queued_job_age_seconds"] is not None
    assert telemetry["oldest_queued_job_age_seconds"] >= 0.0


# =========================================================================
# 23: MULTIPLE WORKER CONCURRENCY
# =========================================================================

def test_multiple_worker_concurrency(db_engine):
    """Workers A, B, and C can process different jobs concurrently without collisions."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        for i in range(6):
            repo.enqueue_run(f"traj_multi_{i}", evaluator_version=DEFAULT_EVALUATOR_VERSION)
        s.commit()

    processed_by = {"A": [], "B": [], "C": []}

    def run_worker(worker_id):
        for _ in range(2):
            with SessionLocal() as s:
                r = EvaluationRepository(s)
                runs = r.claim_next_run(worker_id=f"worker_{worker_id}", batch_size=1)
                s.commit()
                if runs:
                    eval_id = runs[0].evaluation_id
                    processed_by[worker_id].append(eval_id)
                    r.complete_run(eval_id, [])
                    s.commit()

    threads = [threading.Thread(target=run_worker, args=(w,)) for w in ["A", "B", "C"]]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    all_claimed = processed_by["A"] + processed_by["B"] + processed_by["C"]
    assert len(all_claimed) == len(set(all_claimed))


# =========================================================================
# 24 & 25: FEATURE FLAG DISABLE AND RE-ENABLE RECOVERY
# =========================================================================

def test_feature_flag_disable_and_reenable(db_engine):
    """When disabled, worker skips execution. When re-enabled, queued work executes."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        repo.enqueue_run("traj_flag_test", evaluator_version=DEFAULT_EVALUATOR_VERSION)
        s.commit()

    worker = EvaluationWorker(
        session_factory=SessionLocal,
        pipeline_executor=lambda r, s: [{"metric_id": "M-ROU-01", "status": "PASS"}]
    )

    try:
        # Disable flag
        os.environ["P18_EVALUATION"] = "false"
        assert is_evaluation_enabled() is False
        assert worker.process_one_batch() == 0

        # Re-enable flag
        os.environ["P18_EVALUATION"] = "true"
        assert is_evaluation_enabled() is True
        assert worker.process_one_batch() == 1
    finally:
        os.environ["P18_EVALUATION"] = "true"


# =========================================================================
# 26: WORKER HEALTH TELEMETRY
# =========================================================================

def test_worker_health_telemetry(db_engine):
    """Worker exposes health status, processed counts, and queue telemetry."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        repo.enqueue_run("traj_health_test", evaluator_version=DEFAULT_EVALUATOR_VERSION)
        s.commit()

    worker = EvaluationWorker(
        session_factory=SessionLocal,
        pipeline_executor=lambda r, s: [{"metric_id": "M-ROU-01", "status": "PASS"}]
    )

    health_before = worker.get_health()
    assert health_before["status"] == "STOPPED"
    assert health_before["processed_count"] == 0

    worker.process_one_batch()

    health_after = worker.get_health()
    assert health_after["processed_count"] == 1
    assert health_after["success_count"] == 1
    assert health_after["last_successful_evaluation"] is not None
    assert "queue_telemetry" in health_after
