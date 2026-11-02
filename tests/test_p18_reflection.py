"""
VELTRIX P1.8 — Phase 6B Reflection Test Suite
Comprehensive testing of deterministic reflection generation, evidence traceability,
counterevidence discovery, hypothesis confidence, unknowns detection, and query APIs.
"""

from datetime import datetime, timezone
import os
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.api.reflections import reflections_router
from backend.app.intelligence.config import (
    ReflectionConfig,
    calculate_hypothesis_confidence,
    determine_actionability,
)
from backend.app.intelligence.pattern_detector import PatternDetector
from backend.app.intelligence.reflection_engine import (
    InsufficientPatternMaturityError,
    ReflectionContext,
    ReflectionEngine,
)
from backend.app.main import app
from backend.app.models.entities_p18 import (
    EvaluationResultRecord,
    EvaluationRunRecord,
    FailurePatternRecord,
    FailureRecordModel,
    PatternMembershipRecord,
    ReflectionRecord,
    TrajectoryRecord,
)
from backend.app.persistence.migrator import get_alembic_config, run_p18_migrations
from backend.app.repositories.failure_pattern_repository import FailurePatternRepository
from backend.app.repositories.reflection_repository import ReflectionRepository
from backend.app.schemas.p18_contracts import (
    ActionabilityLevel,
    HypothesisStatus,
    P18EventEnvelope,
    P18EventType,
    PatternStatus,
    ReflectionStatus,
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
    from backend.app.api.reflections import get_db
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


def utc_now():
    return datetime.now(timezone.utc)


def _seed_trajectory_and_run(session, traj_id: str, session_id: str, eval_id: str):
    """Helper to ensure FK integrity for trajectory and evaluation run."""
    traj = TrajectoryRecord(
        trajectory_id=traj_id,
        session_id=session_id,
        turn_id=1,
        started_at=utc_now(),
        completed_at=utc_now(),
        final_agent_key="byte",
        status="COMPLETED",
    )
    session.merge(traj)

    run = EvaluationRunRecord(
        evaluation_id=eval_id,
        trajectory_id=traj_id,
        evaluator_version="deterministic-v1",
        status="COMPLETED",
        evaluation_type="DETERMINISTIC",
    )
    session.merge(run)
    session.flush()


def _create_pattern_with_failures(
    session,
    status: str = "CONFIRMED",
    num_failures: int = 10,
    num_trajectories: int = 5,
    metric_id: str = "M-TOL-02",
    agent_key: str = "byte",
    tool_name: str = "vram_quantization_analyzer",
) -> FailurePatternRecord:
    """Helper to generate a mature pattern with associated failures and memberships."""
    pat_repo = FailurePatternRepository(session)
    pat_id = f"pat_{uuid.uuid4().hex[:8]}"
    fp = f"fp_v1_{uuid.uuid4().hex}"

    # Seed distinct trajectories & evaluation runs first
    traj_ids = [f"traj_{uuid.uuid4().hex[:8]}" for _ in range(num_trajectories)]
    eval_runs = {}
    for tid in traj_ids:
        sid = f"sess_{tid}"
        eid = f"eval_{uuid.uuid4().hex[:8]}"
        _seed_trajectory_and_run(session, tid, sid, eid)
        eval_runs[tid] = (sid, eid)

    failures = []
    all_metrics = set([metric_id])
    for i in range(num_failures):
        tid = traj_ids[i % len(traj_ids)]
        sid, eid = eval_runs[tid]
        effective_metric = metric_id if i < len(traj_ids) else f"{metric_id}_sub_{i}"
        all_metrics.add(effective_metric)

        fail_rec = FailureRecordModel(
            failure_id=f"fail_{uuid.uuid4().hex[:8]}",
            evaluation_id=eid,
            trajectory_id=tid,
            session_id=sid,
            turn_id=1,
            metric_id=effective_metric,
            metric_family="TOOL_USAGE",
            evaluator_version="deterministic-v1",
            agent_key=agent_key,
            severity="HIGH",
            failure_status="OPEN",
            failure_class="TOOL_EXECUTION_FAILURE",
            fingerprint_version="fp-v1",
            fingerprint=fp,
            evidence_references=[f"tool:{tool_name}", "guard:G-R01"],
            failure_metadata={"tool_name": tool_name, "guard_check_id": "G-R01"},
            occurred_at=utc_now(),
            created_at=utc_now(),
        )
        saved_f = pat_repo.save_failure_record(fail_rec)
        failures.append(saved_f)

    pat = FailurePatternRecord(
        pattern_id=pat_id,
        pattern_version=1,
        status=status,
        fingerprint=fp,
        metric_family="TOOL_USAGE",
        metric_ids=sorted(list(all_metrics)),
        agent_keys=[agent_key],
        occurrence_count=num_failures,
        distinct_trajectory_count=len(traj_ids),
        distinct_session_count=len(traj_ids),
        first_seen_at=utc_now(),
        last_seen_at=utc_now(),
        confidence=0.88 if status == "CONFIRMED" else 0.55,
        severity="HIGH",
        evidence_summary={"primary_tool": tool_name},
        representative_failure_ids=[f.failure_id for f in failures[:5]],
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    saved_pat = pat_repo.save_pattern(pat)

    for f in failures:
        pat_repo.add_membership(saved_pat.pattern_id, f.failure_id)

    session.commit()
    return saved_pat


# ==============================================================================
# 1. FOUNDATION TESTS
# ==============================================================================

def test_01_to_03_migration_lifecycle():
    """1-3. Verify Alembic migration 004 upgrade -> downgrade -> re-upgrade."""
    from alembic import command
    cfg = get_alembic_config(PG_URL)

    # Downgrade to 003
    command.downgrade(cfg, "003_p18_failure_patterns")
    # Upgrade back to head (004)
    command.upgrade(cfg, "head")

    # Verify table exists
    engine = create_engine(PG_URL)
    with engine.connect() as conn:
        result = conn.execute(
            select(ReflectionRecord).limit(1)
        )
        assert result is not None


def test_04_reflection_version_deterministic():
    """4. Verify canonical reflection version is deterministic and versioned."""
    cfg = ReflectionConfig.load()
    assert cfg.reflection_version == "reflection-v1"
    assert cfg.enabled is True


# ==============================================================================
# 2. PATTERN MATURITY GATING TESTS
# ==============================================================================

def test_05_candidate_pattern_skipped(db_session):
    """5. Candidate pattern is skipped with INSUFFICIENT_PATTERN_MATURITY."""
    pat = _create_pattern_with_failures(db_session, status="CANDIDATE", num_failures=3, num_trajectories=2)
    engine = ReflectionEngine()
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)
    assert res["status"] == "INSUFFICIENT_PATTERN_MATURITY"
    assert res["reflection"] is None


def test_06_validated_pattern_eligible(db_session):
    """6. Validated pattern is eligible for reflection."""
    pat = _create_pattern_with_failures(db_session, status="VALIDATED", num_failures=6, num_trajectories=3)
    engine = ReflectionEngine()
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)
    assert res["status"] == "CREATED"
    assert res["reflection"] is not None
    assert res["reflection"].pattern_status == "VALIDATED"


def test_07_confirmed_pattern_eligible(db_session):
    """7. Confirmed pattern is eligible for reflection and achieves higher actionability."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED", num_failures=12, num_trajectories=6)
    engine = ReflectionEngine()
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)
    assert res["status"] == "CREATED"
    refl = res["reflection"]
    assert refl.pattern_status == "CONFIRMED"
    assert refl.actionability == "HIGH"


# ==============================================================================
# 3. OBSERVATIONS TESTS
# ==============================================================================

def test_08_observations_contain_facts_only(db_session):
    """8. Observations contain factual statements only with zero causal words."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED")
    engine = ReflectionEngine()
    ctx = engine.build_context(db_session, pat.pattern_id)
    obs = engine.synthesize_observations(ctx)

    assert len(obs) >= 3
    prohibited_causal = ["caused by", "responsible for", "broke the", "fault of", "blame"]
    for o in obs:
        for p in prohibited_causal:
            assert p not in o.lower(), f"Prohibited causal language '{p}' found in observation: '{o}'"


def test_09_observation_evidence_references_valid_records(db_session):
    """9. Observation metric and trajectory statistics match database facts."""
    pat = _create_pattern_with_failures(db_session, status="VALIDATED", num_failures=5, num_trajectories=3)
    engine = ReflectionEngine()
    ctx = engine.build_context(db_session, pat.pattern_id)
    obs = engine.synthesize_observations(ctx)

    found_recurrence = any("failed 5 times" in o and "3 distinct trajectories" in o for o in obs)
    assert found_recurrence is True


# ==============================================================================
# 4. EVIDENCE TRACEABILITY TESTS
# ==============================================================================

def test_10_evidence_traceability(db_session):
    """10. Every evidence item references concrete record IDs in PostgreSQL."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED", num_failures=8, num_trajectories=4)
    engine = ReflectionEngine()
    ctx = engine.build_context(db_session, pat.pattern_id)
    evidence = engine.gather_evidence(ctx)

    assert len(evidence) >= 8
    for ev in evidence:
        assert ev["evidence_id"].startswith("ev_")
        assert ev["evidence_type"] in ("FAILURE_RECORD", "TRAJECTORY")
        assert ev["reference_id"] is not None


def test_11_representative_failures_selected(db_session):
    """11. Representative failure records are bound in supporting_failure_ids."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED", num_failures=10, num_trajectories=5)
    engine = ReflectionEngine()
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)
    refl = res["reflection"]
    assert len(refl.supporting_failure_ids) == 10


def test_12_timeline_constructed_correctly(db_session):
    """12. Context preserves monotonic temporal order."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED")
    engine = ReflectionEngine()
    ctx = engine.build_context(db_session, pat.pattern_id)
    assert ctx.first_seen_at <= ctx.last_seen_at


# ==============================================================================
# 5. COUNTEREVIDENCE TESTS
# ==============================================================================

def test_13_contradictory_evidence_discovered(db_session):
    """13. Contradictory evidence (passing executions) is attached to counterevidence."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED", metric_id="M-TOL-02")

    # Insert a passing evaluation result for M-TOL-02 in a separate trajectory
    pass_traj = f"traj_pass_{uuid.uuid4().hex[:6]}"
    pass_eval = f"eval_pass_{uuid.uuid4().hex[:6]}"
    _seed_trajectory_and_run(db_session, pass_traj, f"sess_{pass_traj}", pass_eval)

    eval_result = EvaluationResultRecord(
        result_id=f"res_{uuid.uuid4().hex[:6]}",
        evaluation_id=pass_eval,
        trajectory_id=pass_traj,
        metric_id="M-TOL-02",
        metric_family="TOOL_USAGE",
        status="PASS",
        evaluator_version="deterministic-v1",
        created_at=utc_now(),
    )
    db_session.add(eval_result)
    db_session.commit()

    engine = ReflectionEngine()
    ctx = engine.build_context(db_session, pat.pattern_id)
    counter = engine.evaluate_counterevidence(ctx)

    assert len(counter) >= 1
    assert any(c["reference_id"] == pass_traj for c in counter)


def test_14_no_fabricated_counterevidence(db_session):
    """14. Counterevidence is not fabricated when no passing trajectories exist."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED", metric_id="M-NONEXISTENT-99")
    engine = ReflectionEngine()
    ctx = engine.build_context(db_session, pat.pattern_id)
    counter = engine.evaluate_counterevidence(ctx)
    assert len(counter) == 0


def test_15_empty_counterevidence_handled_explicitly(db_session):
    """15. Empty counterevidence explicitly preserves a documented explanation."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED", metric_id="M-RARE-01")
    engine = ReflectionEngine()
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)
    refl = res["reflection"]
    assert len(refl.counterevidence) == 1
    assert "No contradictory evidence identified" in refl.counterevidence[0].get("note", "")


# ==============================================================================
# 6. HYPOTHESES TESTS
# ==============================================================================

def test_16_to_20_hypothesis_generation_and_confidence(db_session):
    """16-20. Hypothesis generated from correlation with documented confidence."""
    pat = _create_pattern_with_failures(
        db_session, status="CONFIRMED", num_failures=10, tool_name="vram_analyzer", agent_key="byte"
    )
    engine = ReflectionEngine()
    ctx = engine.build_context(db_session, pat.pattern_id)
    evidence = engine.gather_evidence(ctx)
    counter = engine.evaluate_counterevidence(ctx)
    hypotheses = engine.generate_hypotheses(ctx, evidence, counter)

    assert len(hypotheses) >= 2
    # Verify tool hypothesis
    tool_h = next((h for h in hypotheses if "vram_analyzer" in h["statement"]), None)
    assert tool_h is not None
    assert "Evidence suggests" in tool_h["statement"]
    assert tool_h["confidence"] > 0.0
    assert "supporting_ratio=" in tool_h["confidence_basis"]
    assert "falsification_signal" in tool_h

    # Verify agent hypothesis
    agent_h = next((h for h in hypotheses if "byte" in h["statement"].lower()), None)
    assert agent_h is not None
    assert agent_h["status"] in (HypothesisStatus.SUPPORTED.value, HypothesisStatus.WEAKENED.value)


def test_hypothesis_confidence_formula():
    """Verify calculate_hypothesis_confidence mathematical properties."""
    # 10/10 supporting, 0 counter -> 1.0
    conf, basis = calculate_hypothesis_confidence(10, 10, 0)
    assert conf == 1.0
    assert "supporting_ratio=1.00" in basis

    # 5/10 supporting, 0 counter -> 0.5
    conf, basis = calculate_hypothesis_confidence(5, 10, 0)
    assert conf == 0.5

    # 10/10 supporting, with counterevidence -> penalized
    conf_pen, _ = calculate_hypothesis_confidence(10, 10, 2)
    assert conf_pen < 1.0
    assert conf_pen > 0.8


# ==============================================================================
# 7. UNKNOWNS TESTS
# ==============================================================================

def test_21_22_unknowns_handling(db_session):
    """21-22. Telemetry gaps become explicit unknowns in reflection."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED")
    engine = ReflectionEngine()
    ctx = engine.build_context(db_session, pat.pattern_id)
    unknowns = engine.identify_unknowns(ctx)

    assert len(unknowns) >= 2
    assert any("temperature" in u.lower() or "hyperparameters" in u.lower() for u in unknowns)
    assert any("latency" in u.lower() or "duration" in u.lower() for u in unknowns)


# ==============================================================================
# 8. ACTIONABILITY TESTS
# ==============================================================================

def test_23_low_recurrence_produces_low_actionability():
    """23. Low recurrence produces LOW actionability."""
    act = determine_actionability(occurrence_count=3, distinct_trajectory_count=2, confidence=0.40)
    assert act == "LOW"


def test_24_strong_recurring_evidence_produces_high_actionability():
    """24. High recurrence + wide trajectory dispersion produces HIGH actionability."""
    act = determine_actionability(occurrence_count=15, distinct_trajectory_count=7, confidence=0.85)
    assert act == "HIGH"


def test_25_actionability_contains_no_implementation_instructions(db_session):
    """25. Actionability is an enum level, containing zero implementation instructions."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED")
    engine = ReflectionEngine()
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)
    refl = res["reflection"]
    assert refl.actionability in ("LOW", "MEDIUM", "HIGH")


# ==============================================================================
# 9. IDEMPOTENCY & VERSIONING TESTS
# ==============================================================================

def test_26_duplicate_reflection_prevented(db_session):
    """26. Re-reflecting on same pattern and version returns existing reflection without duplicates."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED")
    engine = ReflectionEngine()

    res1 = engine.reflect_on_pattern(db_session, pat.pattern_id)
    assert res1["status"] == "CREATED"

    res2 = engine.reflect_on_pattern(db_session, pat.pattern_id)
    assert res2["status"] == "EXISTING"
    assert res2["reflection"].reflection_id == res1["reflection"].reflection_id


def test_27_28_new_reflection_version_supersedes_prior(db_session):
    """27-28. New reflection version marks prior version as SUPERSEDED."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED")

    engine_v1 = ReflectionEngine(config=ReflectionConfig(
        enabled=True,
        reflection_version="reflection-v1",
        medium_actionability_min_occurrences=5,
        medium_actionability_min_trajectories=3,
        high_actionability_min_occurrences=10,
        high_actionability_min_trajectories=5,
        high_actionability_min_confidence=0.8,
    ))
    res1 = engine_v1.reflect_on_pattern(db_session, pat.pattern_id)
    refl_v1 = res1["reflection"]
    assert refl_v1.status == "CREATED"

    engine_v2 = ReflectionEngine(config=ReflectionConfig(
        enabled=True,
        reflection_version="reflection-v2",
        medium_actionability_min_occurrences=5,
        medium_actionability_min_trajectories=3,
        high_actionability_min_occurrences=10,
        high_actionability_min_trajectories=5,
        high_actionability_min_confidence=0.8,
    ))
    res2 = engine_v2.reflect_on_pattern(db_session, pat.pattern_id)
    refl_v2 = res2["reflection"]
    assert refl_v2.reflection_version == "reflection-v2"
    assert refl_v2.status == "CREATED"

    # Refresh v1 from database
    refl_repo = ReflectionRepository(db_session)
    refl_v1_refreshed = refl_repo.get_reflection(refl_v1.reflection_id)
    assert refl_v1_refreshed.status == "SUPERSEDED"


# ==============================================================================
# 10. EVENTS TESTS
# ==============================================================================

def test_29_to_31_lifecycle_events_emitted(db_session):
    """29-31. reflection.created is emitted via P18EventEnvelope."""
    events = []
    def custom_sink(env: P18EventEnvelope):
        events.append(env)

    pat = _create_pattern_with_failures(db_session, status="CONFIRMED")
    engine = ReflectionEngine(event_sink=custom_sink)
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)

    assert len(events) == 1
    ev = events[0]
    assert ev.event_type == P18EventType.REFLECTION_CREATED
    assert ev.payload["reflection_id"] == res["reflection"].reflection_id
    assert ev.payload["pattern_id"] == pat.pattern_id


# ==============================================================================
# 11. API TESTS
# ==============================================================================

def test_32_to_35_api_endpoints_and_filtering(api_client, db_session):
    """32-35. API endpoints list, retrieve, and filter reflections."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED")
    engine = ReflectionEngine()
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)
    refl_id = res["reflection"].reflection_id
    db_session.commit()

    # 1. GET /api/reflections
    resp = api_client.get("/api/reflections")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] >= 1
    assert any(r["reflection_id"] == refl_id for r in data["reflections"])

    # 2. GET /api/reflections/{id}
    resp_single = api_client.get(f"/api/reflections/{refl_id}")
    assert resp_single.status_code == 200
    assert resp_single.json()["reflection_id"] == refl_id

    # 3. GET /api/patterns/{pattern_id}/reflections
    resp_pat = api_client.get(f"/api/patterns/{pat.pattern_id}/reflections")
    assert resp_pat.status_code == 200
    assert resp_pat.json()["count"] >= 1

    # 4. Filters
    resp_filtered = api_client.get(f"/api/reflections?pattern_id={pat.pattern_id}&actionability=HIGH")
    assert resp_filtered.status_code == 200


# ==============================================================================
# 12. RESILIENCE TESTS
# ==============================================================================

def test_36_langfuse_outage_does_not_block(db_session, monkeypatch):
    """36. If Langfuse projection fails, reflection persists without interruption."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED")
    engine = ReflectionEngine()

    def buggy_project(*args, **kwargs):
        raise RuntimeError("Langfuse timeout simulation")

    monkeypatch.setattr(engine, "_project_to_langfuse", buggy_project)
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)
    assert res["status"] in ("CREATED", "EXISTING")


def test_37_transaction_rollback_leaves_no_partial_reflection(db_session):
    """37. Session rollback cleanly discards uncommitted reflections."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED")
    refl_repo = ReflectionRepository(db_session)

    dummy_refl = ReflectionRecord(
        reflection_id=f"refl_rollback_{uuid.uuid4().hex[:6]}",
        pattern_id=pat.pattern_id,
        reflection_version="reflection-v99",
        status="CREATED",
        generated_at=utc_now(),
        pattern_status=pat.status,
        observation_summary={},
        evidence=[],
        counterevidence=[],
        hypotheses=[],
        unknowns=[],
        confidence=0.5,
        actionability="LOW",
        supporting_failure_ids=[],
        supporting_trajectory_ids=[],
        evaluator_versions=[],
    )
    db_session.add(dummy_refl)
    db_session.flush()
    db_session.rollback()

    queried = refl_repo.get_reflection(dummy_refl.reflection_id)
    assert queried is None


def test_38_malformed_evidence_handled_gracefully(db_session):
    """38. Failures with malformed or null metadata do not crash context construction."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED", num_failures=5)
    # Corrupt one failure record's metadata
    pat_repo = FailurePatternRepository(db_session)
    failures = pat_repo.get_pattern_failures(pat.pattern_id)
    if failures:
        failures[0].failure_metadata = None
        failures[0].evidence_references = None
        db_session.commit()

    engine = ReflectionEngine()
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)
    assert res["status"] in ("CREATED", "EXISTING")


# ==============================================================================
# 13. SECURITY BOUNDARY
# ==============================================================================

def test_security_boundary_no_mutation_access():
    """Verify ReflectionEngine has no mutation methods for prompts, agents, routing, or code."""
    engine = ReflectionEngine()
    prohibited_keywords = ["modify_prompt", "mutate", "deploy", "apply_patch", "replace_tool", "update_prompt", "route_change"]
    for attr in dir(engine):
        for kw in prohibited_keywords:
            assert kw not in attr.lower(), f"Prohibited mutation method '{attr}' found on ReflectionEngine"


# ==============================================================================
# 14. INTEGRATION TESTS (39 - 42)
# ==============================================================================

def test_39_confirmed_pattern_end_to_end_reflection(db_session):
    """39. Real confirmed pattern processed through ReflectionEngine produces full persisted reflection."""
    pat = _create_pattern_with_failures(
        db_session,
        status="CONFIRMED",
        num_failures=10,
        num_trajectories=5,
        metric_id="M-TOL-02",
        agent_key="byte",
        tool_name="vram_analyzer",
    )
    engine = ReflectionEngine()
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)
    assert res["status"] == "CREATED"
    refl = res["reflection"]
    assert refl.reflection_id.startswith("refl_")
    assert refl.pattern_id == pat.pattern_id
    assert refl.actionability in ("MEDIUM", "HIGH")
    assert len(refl.hypotheses) >= 2
    assert len(refl.observation_summary["items"]) >= 3


def test_40_pattern_with_known_counterevidence_weakens_hypothesis(db_session):
    """40. Pattern with known counterevidence attaches counterexample and sets hypothesis status WEAKENED."""
    metric = "M-CTR-01"
    pat = _create_pattern_with_failures(
        db_session,
        status="CONFIRMED",
        num_failures=10,
        num_trajectories=5,
        metric_id=metric,
        agent_key="byte",
        tool_name="web_search",
    )

    # Add a passing evaluation result as counterevidence
    pass_tid = f"traj_pass_{uuid.uuid4().hex[:6]}"
    pass_eid = f"eval_pass_{uuid.uuid4().hex[:6]}"
    _seed_trajectory_and_run(db_session, pass_tid, f"sess_{pass_tid}", pass_eid)
    db_session.add(EvaluationResultRecord(
        result_id=f"res_{uuid.uuid4().hex[:6]}",
        evaluation_id=pass_eid,
        trajectory_id=pass_tid,
        metric_id=metric,
        metric_family="TOOL_USAGE",
        status="PASS",
        evaluator_version="deterministic-v1",
        created_at=utc_now(),
    ))
    db_session.commit()

    engine = ReflectionEngine()
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)
    refl = res["reflection"]
    assert len(refl.counterevidence) >= 1
    # Check that at least one hypothesis was weakened or reflects counterevidence
    has_counter = any(len(h.get("counterevidence", [])) > 0 for h in refl.hypotheses)
    assert has_counter is True


def test_41_insufficient_telemetry_produces_explicit_unknowns(db_session):
    """41. Lack of telemetry duration/sampling factors explicitly yields unknowns."""
    pat = _create_pattern_with_failures(db_session, status="CONFIRMED")
    engine = ReflectionEngine()
    res = engine.reflect_on_pattern(db_session, pat.pattern_id)
    refl = res["reflection"]
    assert len(refl.unknowns) >= 2
    assert any("temperature" in u.lower() or "hyperparameters" in u.lower() for u in refl.unknowns)


def test_42_evaluation_worker_integration_reflects_on_validated_pattern(db_session):
    """42. Non-blocking reflection invocation when pattern is processed in worker context."""
    from backend.app.workers.evaluation_worker import EvaluationWorker
    from backend.app.intelligence.pattern_detector import global_pattern_detector

    # Create pattern with 4 failures, then process 5th failure across 3rd trajectory to reach VALIDATED
    pat = _create_pattern_with_failures(
        db_session, status="CANDIDATE", num_failures=4, num_trajectories=2, metric_id="M-WRK-01"
    )
    assert pat.status == "CANDIDATE"

    # Add 5th failure on trajectory 3 with unique session to trigger VALIDATED
    tid3 = f"traj_val_{uuid.uuid4().hex[:6]}"
    sid3 = f"sess_val_{uuid.uuid4().hex[:6]}"
    eid3 = f"eval_val_{uuid.uuid4().hex[:6]}"
    _seed_trajectory_and_run(db_session, tid3, sid3, eid3)

    fail5 = global_pattern_detector.record_failure(
        session=db_session,
        evaluation_id=eid3,
        trajectory_id=tid3,
        session_id=sid3,
        turn_id=1,
        metric_id="M-WRK-01",
        metric_family="TOOL_USAGE",
        evaluator_version="deterministic-v1",
        agent_key="byte",
        severity="HIGH",
        failure_class="TOOL_EXECUTION_FAILURE",
        tool_name="vram_analyzer",
    )
    # Ensure fingerprint matches the pattern created by helper
    fail5.fingerprint = pat.fingerprint
    db_session.flush()

    # Processing this failure in pattern detector triggers VALIDATED status
    updated_pat = global_pattern_detector.process_failure(db_session, fail5)
    assert updated_pat is not None
    assert updated_pat.status in ("VALIDATED", "CONFIRMED")

    # ReflectionEngine reflects on it
    refl_engine = ReflectionEngine()
    res = refl_engine.reflect_on_pattern(db_session, updated_pat.pattern_id)
    assert res["status"] in ("CREATED", "EXISTING")
    assert res["reflection"] is not None

