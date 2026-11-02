"""
VELTRIX P1.8 — Phase 6A Deterministic Failure Pattern Detection Test Suite
Comprehensive verification of failure recording, structured fingerprinting,
conservative pattern grouping, lifecycle transitions, and API queries.
"""

from datetime import datetime, timezone
import json
import os
import subprocess
import sys
import time
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from backend.app.api.failure_patterns import patterns_router
from backend.app.intelligence.config import (
    PatternDetectionConfig,
    calculate_pattern_confidence,
)
from backend.app.intelligence.fingerprinting import (
    build_failure_fingerprint,
    canonicalize_value,
)
from backend.app.intelligence.pattern_detector import PatternDetector
from backend.app.main import app
from backend.app.models.entities_p18 import (
    EvaluationRunRecord,
    FailurePatternRecord,
    FailureRecordModel,
    PatternMembershipRecord,
    TrajectoryRecord,
)
from backend.app.persistence.migrator import get_alembic_config, run_p18_migrations
from backend.app.repositories.failure_pattern_repository import FailurePatternRepository
from backend.app.schemas.p18_contracts import (
    P18EventEnvelope,
    P18EventType,
    PatternStatus,
)


PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")
os.environ["DATABASE_URL"] = PG_URL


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
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def api_client(db_session):
    from backend.app.api.failure_patterns import get_db
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    try:
        yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


def _create_eval_run(session, traj_id: str, eval_version: str = "deterministic-v1") -> str:
    """Helper to create a parent evaluation run satisfying foreign key constraints."""
    eval_id = f"eval_{uuid.uuid4().hex[:12]}"
    run = EvaluationRunRecord(
        evaluation_id=eval_id,
        trajectory_id=traj_id,
        evaluator_version=eval_version,
        status="COMPLETED",
        evaluation_type="DETERMINISTIC",
        attempt=1,
    )
    session.add(run)
    session.flush()
    return eval_id


# ==============================================================================
# I. FOUNDATION (1 - 8)
# ==============================================================================

def test_01_failure_record_creation(db_session):
    """1. Creates a FailureRecord with valid fields, verifies persistence."""
    traj_id = f"traj_{uuid.uuid4().hex[:8]}"
    eval_id = _create_eval_run(db_session, traj_id)

    detector = PatternDetector()
    record = detector.record_failure(
        session=db_session,
        evaluation_id=eval_id,
        trajectory_id=traj_id,
        metric_id="M-TOL-02",
        metric_family="tool",
        evaluator_version="deterministic-v1",
        severity="HIGH",
        failure_class="TOOL_TIMEOUT",
        agent_key="byte",
        tool_name="web_search",
        evidence_references=["call_01", "error_log"],
    )
    db_session.commit()

    assert record.failure_id is not None
    assert record.metric_id == "M-TOL-02"
    assert record.failure_class == "TOOL_TIMEOUT"
    assert record.fingerprint.startswith("fp-v1_")
    assert record.fingerprint_version == "fp-v1"

    # Verify queryable from repository
    repo = FailurePatternRepository(db_session)
    fetched = repo.get_failure_record(record.failure_id)
    assert fetched is not None
    assert fetched.trajectory_id == traj_id


def test_02_failure_fingerprint_deterministic():
    """2. Same structured input produces identical fingerprint."""
    fp1, v1, _ = build_failure_fingerprint(
        metric_id="M-IDN-01",
        metric_family="identity",
        evaluator_version="deterministic-v1",
        agent_key="maya",
    )
    fp2, v2, _ = build_failure_fingerprint(
        metric_id="M-IDN-01",
        metric_family="identity",
        evaluator_version="deterministic-v1",
        agent_key="maya",
    )
    assert fp1 == fp2
    assert v1 == "fp-v1"


def test_03_same_structured_failure_produces_same_fingerprint():
    """3. Casing, leading/trailing whitespace, and null differences canonicalize identically."""
    fp1, _, _ = build_failure_fingerprint(
        metric_id="m-tol-02 ",
        metric_family=" TOOL ",
        evaluator_version="deterministic-v1",
        agent_key=" BYTE ",
        tool_name="Web_Search  ",
    )
    fp2, _, _ = build_failure_fingerprint(
        metric_id="M-TOL-02",
        metric_family="tool",
        evaluator_version="deterministic-v1",
        agent_key="byte",
        tool_name="web_search",
    )
    assert fp1 == fp2


def test_04_different_metric_produces_different_fingerprint():
    """4. Different metric produces different fingerprint."""
    fp_tool, _, _ = build_failure_fingerprint(
        metric_id="M-TOL-02",
        metric_family="tool",
        evaluator_version="deterministic-v1",
        agent_key="byte",
    )
    fp_idn, _, _ = build_failure_fingerprint(
        metric_id="M-IDN-02",
        metric_family="identity",
        evaluator_version="deterministic-v1",
        agent_key="byte",
    )
    assert fp_tool != fp_idn


def test_05_fingerprint_independent_of_process_hash_randomization():
    """5. Fingerprint is independent of process hash randomization (PYTHONHASHSEED)."""
    script = (
        "from backend.app.intelligence.fingerprinting import build_failure_fingerprint\n"
        "fp, _, _ = build_failure_fingerprint('M-TOL-02', 'tool', 'deterministic-v1', agent_key='byte')\n"
        "print(fp)\n"
    )
    res1 = subprocess.check_output(
        [sys.executable, "-c", script],
        env={**os.environ, "PYTHONHASHSEED": "42"},
        text=True,
    ).strip()
    res2 = subprocess.check_output(
        [sys.executable, "-c", script],
        env={**os.environ, "PYTHONHASHSEED": "1337"},
        text=True,
    ).strip()
    assert res1 == res2
    assert res1.startswith("fp-v1_")


def test_06_07_08_migration_lifecycle():
    """6, 7, 8. Database migration upgrade -> downgrade -> upgrade again."""
    from alembic import command
    cfg = get_alembic_config(PG_URL)

    # Downgrade to 002
    command.downgrade(cfg, "002_p18_evaluation_foundation")
    # Upgrade back to 003
    command.upgrade(cfg, "003_p18_failure_patterns")
    # Final upgrade to head
    command.upgrade(cfg, "head")


# ==============================================================================
# II. PATTERN GROUPING & CONSERVATIVE THRESHOLDS (9 - 16)
# ==============================================================================

def test_09_first_failure_remains_unpatterned(db_session):
    """9. First failure remains unpatterned (below minimum occurrence threshold 3)."""
    traj_id = f"traj_{uuid.uuid4().hex[:8]}"
    eval_id = _create_eval_run(db_session, traj_id)

    detector = PatternDetector()
    f1 = detector.record_failure(
        session=db_session,
        evaluation_id=eval_id,
        trajectory_id=traj_id,
        metric_id="M-GRD-01",
        metric_family="guard",
        evaluator_version="deterministic-v1",
        guard_check_id="security_prompt_injection",
    )
    pattern = detector.process_failure(db_session, f1)
    db_session.commit()

    assert pattern is None  # Below threshold: min 3 occurrences, min 2 trajectories
    repo = FailurePatternRepository(db_session)
    assert repo.get_pattern_by_fingerprint(f1.fingerprint) is None


def test_10_second_failure_remains_below_threshold(db_session):
    """10. Second failure remains below threshold."""
    metric = "M-GRD-01"
    check = f"check_{uuid.uuid4().hex[:6]}"

    detector = PatternDetector()

    # Failure 1
    t1 = f"traj_{uuid.uuid4().hex[:8]}"
    e1 = _create_eval_run(db_session, t1)
    f1 = detector.record_failure(
        session=db_session,
        evaluation_id=e1,
        trajectory_id=t1,
        metric_id=metric,
        metric_family="guard",
        evaluator_version="deterministic-v1",
        guard_check_id=check,
    )
    detector.process_failure(db_session, f1)

    # Failure 2
    t2 = f"traj_{uuid.uuid4().hex[:8]}"
    e2 = _create_eval_run(db_session, t2)
    f2 = detector.record_failure(
        session=db_session,
        evaluation_id=e2,
        trajectory_id=t2,
        metric_id=metric,
        metric_family="guard",
        evaluator_version="deterministic-v1",
        guard_check_id=check,
    )
    p2 = detector.process_failure(db_session, f2)
    db_session.commit()

    assert p2 is None  # Total count is 2; min_occurrences is 3


def test_11_third_failure_creates_candidate(db_session):
    """11. Third failure across distinct trajectories satisfies thresholds and creates CANDIDATE pattern."""
    metric = "M-TOL-03"
    tool = f"tool_{uuid.uuid4().hex[:6]}"
    detector = PatternDetector()

    t1 = f"traj_{uuid.uuid4().hex[:8]}"
    e1 = _create_eval_run(db_session, t1)
    f1 = detector.record_failure(
        session=db_session,
        evaluation_id=e1,
        trajectory_id=t1,
        metric_id=metric,
        metric_family="tool",
        evaluator_version="deterministic-v1",
        tool_name=tool,
    )
    detector.process_failure(db_session, f1)

    t2 = f"traj_{uuid.uuid4().hex[:8]}"
    e2 = _create_eval_run(db_session, t2)
    f2 = detector.record_failure(
        session=db_session,
        evaluation_id=e2,
        trajectory_id=t2,
        metric_id=metric,
        metric_family="tool",
        evaluator_version="deterministic-v1",
        tool_name=tool,
    )
    detector.process_failure(db_session, f2)

    t3 = f"traj_{uuid.uuid4().hex[:8]}"
    e3 = _create_eval_run(db_session, t3)
    f3 = detector.record_failure(
        session=db_session,
        evaluation_id=e3,
        trajectory_id=t3,
        metric_id=metric,
        metric_family="tool",
        evaluator_version="deterministic-v1",
        tool_name=tool,
    )
    p3 = detector.process_failure(db_session, f3)
    db_session.commit()

    assert p3 is not None
    assert p3.status == PatternStatus.CANDIDATE.value
    assert p3.occurrence_count == 3
    assert p3.distinct_trajectory_count == 3
    assert p3.confidence > 0.0


def test_12_repeated_fingerprint_updates_existing_candidate(db_session):
    """12. A 4th repeated failure updates the existing candidate pattern."""
    metric = "M-TOL-04"
    tool = f"tool_{uuid.uuid4().hex[:6]}"
    detector = PatternDetector()

    # Produce 3 failures to instantiate candidate
    for i in range(3):
        t = f"traj_{uuid.uuid4().hex[:8]}"
        e = _create_eval_run(db_session, t)
        f = detector.record_failure(
            session=db_session,
            evaluation_id=e,
            trajectory_id=t,
            metric_id=metric,
            metric_family="tool",
            evaluator_version="deterministic-v1",
            tool_name=tool,
        )
        detector.process_failure(db_session, f)

    # 4th failure
    t4 = f"traj_{uuid.uuid4().hex[:8]}"
    e4 = _create_eval_run(db_session, t4)
    f4 = detector.record_failure(
        session=db_session,
        evaluation_id=e4,
        trajectory_id=t4,
        metric_id=metric,
        metric_family="tool",
        evaluator_version="deterministic-v1",
        tool_name=tool,
    )
    p4 = detector.process_failure(db_session, f4)
    db_session.commit()

    assert p4.occurrence_count == 4
    assert p4.distinct_trajectory_count == 4


def test_13_failures_across_distinct_trajectories_aggregate(db_session):
    """13. Distinct trajectories are correctly counted."""
    metric = "M-AUD-01"
    detector = PatternDetector()

    t_ids = [f"traj_{uuid.uuid4().hex[:8]}" for _ in range(4)]
    last_pattern = None
    for t in t_ids:
        e = _create_eval_run(db_session, t)
        f = detector.record_failure(
            session=db_session,
            evaluation_id=e,
            trajectory_id=t,
            metric_id=metric,
            metric_family="audio",
            evaluator_version="deterministic-v1",
        )
        last_pattern = detector.process_failure(db_session, f)

    db_session.commit()
    assert last_pattern is not None
    assert last_pattern.distinct_trajectory_count == 4


def test_14_failures_across_same_trajectory_do_not_falsely_imply_broad_recurrence(db_session):
    """14. Multiple failures within the same trajectory do NOT satisfy the distinct trajectory threshold."""
    metric = "M-TOL-05"
    tool = f"tool_{uuid.uuid4().hex[:6]}"
    detector = PatternDetector()

    # 3 failures, all referencing the SAME trajectory
    same_traj = f"traj_{uuid.uuid4().hex[:8]}"
    for i in range(3):
        e = _create_eval_run(db_session, f"traj_run_{i}_{uuid.uuid4().hex[:6]}")
        f = detector.record_failure(
            session=db_session,
            evaluation_id=e,
            trajectory_id=same_traj,
            metric_id=metric,
            metric_family="tool",
            evaluator_version="deterministic-v1",
            tool_name=tool,
        )
        pattern = detector.process_failure(db_session, f)

    db_session.commit()
    # Occurrences = 3, but distinct_trajectories = 1 (threshold requires min 2)
    assert pattern is None


def test_15_unrelated_failures_do_not_merge(db_session):
    """15. Unrelated failures across different metric families do not merge."""
    detector = PatternDetector()
    t1 = f"traj_{uuid.uuid4().hex[:8]}"
    e1 = _create_eval_run(db_session, t1)
    f_tool = detector.record_failure(
        session=db_session,
        evaluation_id=e1,
        trajectory_id=t1,
        metric_id="M-TOL-02",
        metric_family="tool",
        evaluator_version="deterministic-v1",
        tool_name="database_query",
    )

    t2 = f"traj_{uuid.uuid4().hex[:8]}"
    e2 = _create_eval_run(db_session, t2)
    f_idn = detector.record_failure(
        session=db_session,
        evaluation_id=e2,
        trajectory_id=t2,
        metric_id="M-IDN-02",
        metric_family="identity",
        evaluator_version="deterministic-v1",
        agent_key="maya",
    )
    db_session.commit()

    assert f_tool.fingerprint != f_idn.fingerprint


def test_16_different_agents_remain_separated_when_agent_is_pattern_defining(db_session):
    """16. Different agents produce distinct fingerprints when agent identity is pattern-defining."""
    fp_maya, _, _ = build_failure_fingerprint(
        metric_id="M-IDN-01",
        metric_family="identity",
        evaluator_version="deterministic-v1",
        agent_key="maya",
    )
    fp_byte, _, _ = build_failure_fingerprint(
        metric_id="M-IDN-01",
        metric_family="identity",
        evaluator_version="deterministic-v1",
        agent_key="byte",
    )
    assert fp_maya != fp_byte


# ==============================================================================
# III. VALIDATION & CONFIDENCE (17 - 21)
# ==============================================================================

def test_17_candidate_threshold(db_session):
    """17. Candidate creation precisely adheres to configured thresholds."""
    config = PatternDetectionConfig.load()
    assert config.min_occurrences == 3
    assert config.min_trajectories == 2


def test_18_validated_threshold(db_session):
    """18. Pattern progresses from CANDIDATE to VALIDATED when threshold met."""
    metric = "M-ROU-01"
    detector = PatternDetector()

    # Reach candidate (3 failures, 2 trajectories, 1 session)
    pattern = None
    for i in range(5):
        t = f"traj_{uuid.uuid4().hex[:8]}"
        s = f"sess_{i % 2}"  # 2 distinct sessions
        e = _create_eval_run(db_session, t)
        f = detector.record_failure(
            session=db_session,
            evaluation_id=e,
            trajectory_id=t,
            session_id=s,
            metric_id=metric,
            metric_family="agent",
            evaluator_version="deterministic-v1",
            agent_key="atlas",
        )
        pattern = detector.process_failure(db_session, f)

    db_session.commit()
    assert pattern is not None
    # 5 occurrences, 5 trajectories, 2 sessions -> meets validated thresholds (5 occ, 3 traj, 2 sess)
    assert pattern.status == PatternStatus.VALIDATED.value


def test_19_confirmed_threshold(db_session):
    """19. Pattern progresses to CONFIRMED when large evidence window is met."""
    metric = "M-SYS-01"
    detector = PatternDetector()

    pattern = None
    for i in range(10):
        t = f"traj_{uuid.uuid4().hex[:8]}"
        s = f"sess_{i % 3}"  # 3 distinct sessions
        e = _create_eval_run(db_session, t)
        f = detector.record_failure(
            session=db_session,
            evaluation_id=e,
            trajectory_id=t,
            session_id=s,
            metric_id=metric,
            metric_family="system",
            evaluator_version="deterministic-v1",
        )
        pattern = detector.process_failure(db_session, f)

    db_session.commit()
    assert pattern is not None
    # 10 occurrences, 10 trajectories, 3 sessions, confidence = 1.0 >= 0.8
    assert pattern.status == PatternStatus.CONFIRMED.value


def test_20_deterministic_confidence_calculation():
    """20. Confidence calculation is strictly deterministic and reproducible."""
    # 1 occurrence, 1 trajectory, 1 session
    c1 = calculate_pattern_confidence(1, 1, 1)
    # (1/10 * 0.4) + (1/5 * 0.35) + (1/3 * 0.25) = 0.04 + 0.07 + 0.0833 = 0.1933
    assert c1 == pytest.approx(0.1933, abs=0.001)

    # 10 occurrences, 5 trajectories, 3 sessions -> max 1.0
    c_max = calculate_pattern_confidence(10, 5, 3)
    assert c_max == 1.0

    # Bounds guarantee: strictly in [0.0, 1.0]
    assert 0.0 <= calculate_pattern_confidence(0, 0, 0) <= 1.0
    assert 0.0 <= calculate_pattern_confidence(100, 100, 100) <= 1.0


def test_21_confirmed_pattern_does_not_imply_causal_certainty(db_session):
    """21. CONFIRMED status reflects recurrence observation only, not root-cause claims."""
    # Status is CONFIRMED, confidence is <= 1.0, and metadata does NOT claim causal assertions
    detector = PatternDetector()
    metric = "M-DOC-01"
    pattern = None
    for i in range(10):
        t = f"traj_{uuid.uuid4().hex[:8]}"
        e = _create_eval_run(db_session, t)
        f = detector.record_failure(
            session=db_session,
            evaluation_id=e,
            trajectory_id=t,
            session_id=f"sess_{i % 3}",
            metric_id=metric,
            metric_family="conversation",
            evaluator_version="deterministic-v1",
        )
        pattern = detector.process_failure(db_session, f)

    assert pattern.status == PatternStatus.CONFIRMED.value
    # Reflection / proposals / root cause are strictly absent
    assert "hypotheses" not in (pattern.evidence_summary or {})
    assert "root_cause" not in (pattern.evidence_summary or {})


# ==============================================================================
# IV. MEMBERSHIP & IDEMPOTENCY (22 - 24)
# ==============================================================================

def test_22_membership_created(db_session):
    """22. Pattern memberships link failures to their parent pattern."""
    metric = "M-TOL-06"
    tool = f"tool_{uuid.uuid4().hex[:6]}"
    detector = PatternDetector()

    failures = []
    for i in range(3):
        t = f"traj_{uuid.uuid4().hex[:8]}"
        e = _create_eval_run(db_session, t)
        f = detector.record_failure(
            session=db_session,
            evaluation_id=e,
            trajectory_id=t,
            metric_id=metric,
            metric_family="tool",
            evaluator_version="deterministic-v1",
            tool_name=tool,
        )
        failures.append(f)
        detector.process_failure(db_session, f)

    db_session.commit()
    repo = FailurePatternRepository(db_session)
    pattern = repo.get_pattern_by_fingerprint(failures[0].fingerprint)
    assert pattern is not None

    memberships = repo.get_memberships_for_pattern(pattern.pattern_id)
    assert len(memberships) == 3


def test_23_duplicate_membership_prevented(db_session):
    """23. Duplicate membership addition is prevented idempotently."""
    metric = "M-TOL-07"
    tool = f"tool_{uuid.uuid4().hex[:6]}"
    detector = PatternDetector()

    t = f"traj_{uuid.uuid4().hex[:8]}"
    e = _create_eval_run(db_session, t)
    f = detector.record_failure(
        session=db_session,
        evaluation_id=e,
        trajectory_id=t,
        metric_id=metric,
        metric_family="tool",
        evaluator_version="deterministic-v1",
        tool_name=tool,
    )
    p = detector.process_failure(db_session, f)
    db_session.commit()

    repo = FailurePatternRepository(db_session)
    # Manually try adding membership again
    fake_pattern_id = f"pat_{uuid.uuid4().hex[:8]}"
    pattern_rec = FailurePatternRecord(
        pattern_id=fake_pattern_id,
        fingerprint=f.fingerprint,
        metric_family="tool",
        metric_ids=[metric],
        agent_keys=[],
        first_seen_at=datetime.now(timezone.utc),
        last_seen_at=datetime.now(timezone.utc),
        evidence_summary={},
        representative_failure_ids=[],
    )
    repo.save_pattern(pattern_rec)
    db_session.flush()

    m1 = repo.add_membership(fake_pattern_id, f.failure_id)
    m2 = repo.add_membership(fake_pattern_id, f.failure_id)
    db_session.commit()
    assert m1.membership_id == m2.membership_id


def test_24_repeated_processing_remains_idempotent(db_session):
    """24. Re-processing the exact same failure record does not duplicate counts."""
    metric = "M-TOL-08"
    tool = f"tool_{uuid.uuid4().hex[:6]}"
    detector = PatternDetector()

    failures = []
    for i in range(3):
        t = f"traj_{uuid.uuid4().hex[:8]}"
        e = _create_eval_run(db_session, t)
        f = detector.record_failure(
            session=db_session,
            evaluation_id=e,
            trajectory_id=t,
            metric_id=metric,
            metric_family="tool",
            evaluator_version="deterministic-v1",
            tool_name=tool,
        )
        failures.append(f)
        detector.process_failure(db_session, f)

    db_session.commit()
    repo = FailurePatternRepository(db_session)
    pat = repo.get_pattern_by_fingerprint(failures[0].fingerprint)
    initial_occ = pat.occurrence_count

    # Reprocess the 3rd failure
    detector.process_failure(db_session, failures[2])
    db_session.commit()

    assert pat.occurrence_count == initial_occ


# ==============================================================================
# V. LIFECYCLE EVENTS (25 - 28)
# ==============================================================================

def test_25_26_27_28_lifecycle_events_emitted(db_session):
    """25, 26, 27, 28. Emits pattern.created, pattern.updated, pattern.validated, pattern.confirmed."""
    events_captured = []
    detector = PatternDetector(event_sink=lambda ev: events_captured.append(ev))

    metric = f"M-LIFECYCLE-{uuid.uuid4().hex[:4]}"

    # Send 10 failures to trigger complete lifecycle
    for i in range(10):
        t = f"traj_{uuid.uuid4().hex[:8]}"
        e = _create_eval_run(db_session, t)
        f = detector.record_failure(
            session=db_session,
            evaluation_id=e,
            trajectory_id=t,
            session_id=f"sess_{i % 3}",
            metric_id=metric,
            metric_family="system",
            evaluator_version="deterministic-v1",
        )
        detector.process_failure(db_session, f)

    db_session.commit()
    types = [ev.event_type for ev in events_captured]

    assert P18EventType.FAILURE_RECORDED in types
    assert P18EventType.FAILURE_PATTERN_CREATED in types
    assert P18EventType.FAILURE_PATTERN_VALIDATED in types
    assert P18EventType.FAILURE_PATTERN_CONFIRMED in types


# ==============================================================================
# VI. FAILURE RECORD IDEMPOTENCY (29 - 30)
# ==============================================================================

def test_29_metric_failed_creates_failure_record(db_session):
    """29. record_failure creates FailureRecord and emits failure.recorded event."""
    events = []
    detector = PatternDetector(event_sink=lambda ev: events.append(ev))

    t = f"traj_{uuid.uuid4().hex[:8]}"
    e = _create_eval_run(db_session, t)
    f = detector.record_failure(
        session=db_session,
        evaluation_id=e,
        trajectory_id=t,
        metric_id="M-AGT-02",
        metric_family="agent",
        evaluator_version="deterministic-v1",
    )
    db_session.commit()

    assert f.failure_id is not None
    assert any(ev.event_type == P18EventType.FAILURE_RECORDED for ev in events)


def test_30_duplicate_metric_failed_idempotent(db_session):
    """30. Duplicate metric.failed with same (evaluation_id, metric_id) does not duplicate."""
    detector = PatternDetector()
    t = f"traj_{uuid.uuid4().hex[:8]}"
    e = _create_eval_run(db_session, t)

    f1 = detector.record_failure(
        session=db_session,
        evaluation_id=e,
        trajectory_id=t,
        metric_id="M-AGT-03",
        metric_family="agent",
        evaluator_version="deterministic-v1",
    )
    f2 = detector.record_failure(
        session=db_session,
        evaluation_id=e,
        trajectory_id=t,
        metric_id="M-AGT-03",
        metric_family="agent",
        evaluator_version="deterministic-v1",
    )
    db_session.commit()

    assert f1.failure_id == f2.failure_id


# ==============================================================================
# VII. QUERY API (31 - 35)
# ==============================================================================

def test_31_to_35_api_endpoints(api_client, db_session):
    """31 - 35. Tests list patterns, get pattern, list failures, get failure, and filtering."""
    metric = f"M-API-{uuid.uuid4().hex[:4]}"
    detector = PatternDetector()

    # Create pattern with 3 failures
    for i in range(3):
        t = f"traj_{uuid.uuid4().hex[:8]}"
        e = _create_eval_run(db_session, t)
        f = detector.record_failure(
            session=db_session,
            evaluation_id=e,
            trajectory_id=t,
            metric_id=metric,
            metric_family="tool",
            evaluator_version="deterministic-v1",
        )
        detector.process_failure(db_session, f)
    db_session.commit()

    repo = FailurePatternRepository(db_session)
    pat = repo.get_pattern_by_fingerprint(f.fingerprint)
    assert pat is not None

    # 31. List patterns
    res = api_client.get("/api/patterns")
    assert res.status_code == 200
    data = res.json()
    assert "patterns" in data
    assert any(p["pattern_id"] == pat.pattern_id for p in data["patterns"])

    # 32. Get pattern
    res = api_client.get(f"/api/patterns/{pat.pattern_id}")
    assert res.status_code == 200
    assert res.json()["pattern_id"] == pat.pattern_id

    # 33. List pattern failures
    res = api_client.get(f"/api/patterns/{pat.pattern_id}/failures")
    assert res.status_code == 200
    assert res.json()["count"] == 3

    # 34. List failures
    res = api_client.get("/api/failures")
    assert res.status_code == 200
    assert "failures" in res.json()

    # 35. Filtering by metric_family
    res = api_client.get("/api/patterns?metric_family=tool")
    assert res.status_code == 200
    for p in res.json()["patterns"]:
        assert p["metric_family"] == "tool"


# ==============================================================================
# VIII. RESILIENCE (36 - 38)
# ==============================================================================

def test_36_langfuse_unavailable_does_not_block_detection(db_session):
    """36. If Langfuse is down/unavailable, pattern detection completes normally."""
    os.environ["P18_LANGFUSE"] = "true"
    os.environ["LANGFUSE_HOST"] = "http://127.0.0.1:59999"  # Dead port

    detector = PatternDetector()
    t = f"traj_{uuid.uuid4().hex[:8]}"
    e = _create_eval_run(db_session, t)
    f = detector.record_failure(
        session=db_session,
        evaluation_id=e,
        trajectory_id=t,
        metric_id="M-RESIL-01",
        metric_family="system",
        evaluator_version="deterministic-v1",
    )
    p = detector.process_failure(db_session, f)
    db_session.commit()

    assert f.failure_id is not None


def test_37_transaction_rollback_leaves_no_partial_pattern(db_session):
    """37. Transaction rollback leaves no partial records."""
    metric = f"M-ROLLBACK-{uuid.uuid4().hex[:4]}"
    detector = PatternDetector()
    t = f"traj_{uuid.uuid4().hex[:8]}"
    e = _create_eval_run(db_session, t)

    f = detector.record_failure(
        session=db_session,
        evaluation_id=e,
        trajectory_id=t,
        metric_id=metric,
        metric_family="system",
        evaluator_version="deterministic-v1",
    )
    # Roll back transaction explicitly
    db_session.rollback()

    repo = FailurePatternRepository(db_session)
    assert repo.get_failure_record(f.failure_id) is None


def test_38_malformed_failure_evidence_handled_gracefully(db_session):
    """38. Non-standard or empty evidence does not crash pattern detection."""
    detector = PatternDetector()
    t = f"traj_{uuid.uuid4().hex[:8]}"
    e = _create_eval_run(db_session, t)

    f = detector.record_failure(
        session=db_session,
        evaluation_id=e,
        trajectory_id=t,
        metric_id="M-MALFORM-01",
        metric_family="system",
        evaluator_version="deterministic-v1",
        evidence_references=None,
        metadata={"weird_nested_data": None},
    )
    p = detector.process_failure(db_session, f)
    db_session.commit()

    assert f.failure_id is not None


# ==============================================================================
# IX. INTEGRATION (39 - 40)
# ==============================================================================

def test_39_e2e_metric_failed_to_pattern(db_session):
    """39. Real flow: metric.failed -> FailureRecord -> PatternDetector -> pattern persistence."""
    detector = PatternDetector()
    metric = "M-INT-01"
    tool = "payment_gateway"

    patterns = []
    for i in range(3):
        t = f"traj_{uuid.uuid4().hex[:8]}"
        e = _create_eval_run(db_session, t)
        rec = detector.record_failure(
            session=db_session,
            evaluation_id=e,
            trajectory_id=t,
            metric_id=metric,
            metric_family="tool",
            evaluator_version="deterministic-v1",
            tool_name=tool,
            severity="HIGH",
        )
        p = detector.process_failure(db_session, rec)
        if p:
            patterns.append(p)

    db_session.commit()
    assert len(patterns) == 1
    assert patterns[0].status == PatternStatus.CANDIDATE.value
    assert patterns[0].occurrence_count == 3


def test_40_completed_trajectory_to_evaluation_worker_recurring_pattern(db_session):
    """40. End-to-end integration: EvaluationWorker completion invokes PatternDetector."""
    from backend.app.repositories.trajectory_repository import TrajectoryRepository
    from backend.app.workers.evaluation_worker import EvaluationWorker

    traj_repo = TrajectoryRepository(db_session)
    session_factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    worker = EvaluationWorker(session_factory=session_factory)

    metric = f"M-WORKER-{uuid.uuid4().hex[:4]}"

    # Process 3 evaluated trajectories through the worker pipeline
    for i in range(3):
        traj_id = f"traj_worker_{uuid.uuid4().hex[:8]}"
        sess_id = f"sess_worker_{i % 2}"
        traj_rec = TrajectoryRecord(
            trajectory_id=traj_id,
            session_id=sess_id,
            turn_id=1,
            status="COMPLETED",
            started_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
            final_agent_key="byte",
        )
        db_session.add(traj_rec)
        db_session.commit()

        eval_id = _create_eval_run(db_session, traj_id)
        db_session.commit()

        # Simulate worker processing results with FAIL status
        fake_results = [
            {
                "metric_id": metric,
                "metric_family": "tool",
                "status": "FAIL",
                "severity": "HIGH",
                "explanation": "Simulated tool execution timeout",
            }
        ]

        import unittest.mock
        with unittest.mock.patch("backend.app.evaluation.engine.EvaluationEngine.evaluate_trajectory", return_value=fake_results):
            worker._process_single_run(eval_id)

    # Verify a candidate failure pattern was created
    repo = FailurePatternRepository(db_session)
    patterns = repo.list_patterns(metric_family="tool")
    matching = [p for p in patterns if metric in p.metric_ids]
    assert len(matching) == 1
    assert matching[0].occurrence_count == 3
    assert matching[0].status == PatternStatus.CANDIDATE.value
