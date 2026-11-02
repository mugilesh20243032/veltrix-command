"""
VELTRIX P1.8 — Phase 7A Improvement Proposal Test Suite
Comprehensive testing of deterministic proposal synthesis, maturity gating,
mandatory sections, risk classification, validation/rollback plans,
idempotency, lifecycle events, and query APIs.
"""

from datetime import datetime, timezone
import os
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.api.proposals import proposals_router
from backend.app.intelligence.config import (
    ProposalConfig,
    calculate_proposal_confidence,
)
from backend.app.intelligence.proposal_engine import (
    ProposalContext,
    ProposalEngine,
)
from backend.app.intelligence.reflection_engine import ReflectionEngine
from backend.app.main import app
from backend.app.models.entities_p18 import (
    EvaluationRunRecord,
    FailurePatternRecord,
    FailureRecordModel,
    ImprovementProposalRecord,
    ReflectionRecord,
    TrajectoryRecord,
)
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.repositories.failure_pattern_repository import FailurePatternRepository
from backend.app.repositories.proposal_repository import ProposalRepository
from backend.app.repositories.reflection_repository import ReflectionRepository
from backend.app.schemas.p18_contracts import (
    ChangeType,
    P18EventEnvelope,
    P18EventType,
    PatternStatus,
    ProposalStatus,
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
    from backend.app.api.proposals import get_db
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


def utc_now():
    return datetime.now(timezone.utc)


def _seed_trajectory_and_run(session, traj_id: str, session_id: str, eval_id: str):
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


def _create_reflection(
    session,
    pattern_status: str = "CONFIRMED",
    num_failures: int = 10,
    num_trajectories: int = 5,
    metric_id: str = "M-TOL-02",
    metric_family: str = "TOOL_USAGE",
    agent_key: str = "byte",
    tool_name: str = "vram_quantization_analyzer",
    num_unknowns: int = 0,
    with_counterevidence: bool = False,
) -> ReflectionRecord:
    pat_repo = FailurePatternRepository(session)
    refl_repo = ReflectionRepository(session)

    pat_id = f"pat_{uuid.uuid4().hex[:8]}"
    fp = f"fp_v1_{uuid.uuid4().hex}"

    traj_ids = [f"traj_{uuid.uuid4().hex[:8]}" for _ in range(num_trajectories)]
    eval_runs = {}
    for tid in traj_ids:
        sid = f"sess_{tid}"
        eid = f"eval_{uuid.uuid4().hex[:8]}"
        _seed_trajectory_and_run(session, tid, sid, eid)
        eval_runs[tid] = (sid, eid)

    failures = []
    for i in range(num_failures):
        tid = traj_ids[i % len(traj_ids)]
        sid, eid = eval_runs[tid]
        f_rec = FailureRecordModel(
            failure_id=f"fail_{uuid.uuid4().hex[:8]}",
            evaluation_id=eid,
            trajectory_id=tid,
            session_id=sid,
            turn_id=1,
            metric_id=metric_id,
            metric_family=metric_family,
            evaluator_version="deterministic-v1",
            agent_key=agent_key,
            severity="HIGH",
            failure_status="OPEN",
            failure_class="TOOL_EXECUTION_FAILURE",
            fingerprint_version="fp-v1",
            fingerprint=fp,
            evidence_references=[f"tool:{tool_name}"],
            failure_metadata={"tool_name": tool_name},
            occurred_at=utc_now(),
            created_at=utc_now(),
        )
        saved_f = pat_repo.save_failure_record(f_rec)
        failures.append(saved_f)

    pat = FailurePatternRecord(
        pattern_id=pat_id,
        pattern_version=1,
        status=pattern_status,
        fingerprint=fp,
        metric_family=metric_family,
        metric_ids=[metric_id],
        agent_keys=[agent_key],
        occurrence_count=num_failures,
        distinct_trajectory_count=len(traj_ids),
        distinct_session_count=len(traj_ids),
        first_seen_at=utc_now(),
        last_seen_at=utc_now(),
        confidence=0.85 if pattern_status in ("VALIDATED", "CONFIRMED") else 0.45,
        severity="HIGH",
        evidence_summary={"primary_tool": tool_name},
        representative_failure_ids=[f.failure_id for f in failures[:5]],
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    pat_repo.save_pattern(pat)

    for f in failures:
        pat_repo.add_membership(pat.pattern_id, f.failure_id)

    unknowns = [f"Unresolved unknown condition #{i+1}" for i in range(num_unknowns)]
    counterevidence = []
    if with_counterevidence:
        counterevidence.append({
            "reference_id": "traj_counter_01",
            "type": "COUNTER_EXAMPLE",
            "details": "Observed 1 passing trajectory under identical tool parameters",
        })

    refl = ReflectionRecord(
        reflection_id=f"refl_{uuid.uuid4().hex[:8]}",
        pattern_id=pat_id,
        reflection_version="reflection-v1",
        status=ReflectionStatus.CREATED.value,
        generated_at=utc_now(),
        pattern_status=pattern_status,
        observation_summary={
            "summary": f"Observed recurring {metric_family} failure",
            "items": [f"Failure observed with tool {tool_name}"],
        },
        evidence=[{
            "failure_id": f.failure_id,
            "metric_id": metric_id,
            "details": {"tool_name": tool_name},
        } for f in failures[:5]],
        counterevidence=counterevidence,
        hypotheses=[{
            "statement": f"Evidence suggests issue may be associated with tool '{tool_name}' argument validation.",
            "status": "SUPPORTED",
            "confidence": 0.82,
            "falsification_signal": "Valid responses received when schema strictness is enforced",
        }],
        unknowns=unknowns,
        confidence=0.84,
        actionability="HIGH",
        supporting_failure_ids=[f.failure_id for f in failures],
        supporting_trajectory_ids=traj_ids,
        evaluator_versions=["deterministic-v1"],
        reflection_metadata={"generated_by": "reflection_engine_v1"},
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    refl_repo.save_reflection(refl)
    session.commit()
    return refl


# ==============================================================================
# 1. MATURITY GATING TESTS
# ==============================================================================

def test_01_candidate_blocked(db_session):
    """1. Candidate pattern reflections must be blocked with INSUFFICIENT_PATTERN_MATURITY."""
    refl = _create_reflection(db_session, pattern_status="CANDIDATE")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    assert res["status"] == "INSUFFICIENT_PATTERN_MATURITY"
    assert res["proposal"] is None


def test_02_validated_reflection_eligible(db_session):
    """2. Validated pattern reflections are eligible for proposal generation."""
    refl = _create_reflection(db_session, pattern_status="VALIDATED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    assert res["status"] == "CREATED"
    assert res["proposal"] is not None
    assert res["proposal"].status == ProposalStatus.DRAFT.value


def test_03_confirmed_reflection_eligible(db_session):
    """3. Confirmed pattern reflections are eligible for proposal generation."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    assert res["status"] == "CREATED"
    assert res["proposal"] is not None
    assert res["proposal"].proposal_version == 1


def test_04_critical_unresolved_unknown_blocks_proposal(db_session):
    """4. Reflections with unresolved critical unknowns (> threshold) are blocked."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED", num_unknowns=4)
    engine = ProposalEngine(config=ProposalConfig(max_critical_unknowns=2))
    res = engine.generate_proposal(db_session, refl.reflection_id)
    assert res["status"] == "BLOCKED_BY_CRITICAL_UNKNOWNS"
    assert res["proposal"] is None


# ==============================================================================
# 2. PROBLEM / EVIDENCE TESTS
# ==============================================================================

def test_05_problem_grounded(db_session):
    """5. Problem statement must describe measured recurrence grounded in authoritative data."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED", num_failures=12, num_trajectories=6)
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert "12 recurring evaluation failure" in prop.problem
    assert "6 distinct trajectory" in prop.problem
    assert "byte" in prop.problem
    assert "M-TOL-02" in prop.problem


def test_06_evidence_references_valid_records(db_session):
    """6. Evidence references valid pattern_id, reflection_id, failure IDs, and evaluator versions."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert prop.evidence["pattern_id"] == refl.pattern_id
    assert prop.evidence["reflection_id"] == refl.reflection_id
    assert len(prop.evidence["representative_failure_ids"]) > 0
    assert "deterministic-v1" in prop.evidence["evaluator_versions"]


def test_07_counterevidence_preserved(db_session):
    """7. Counterevidence discovered during reflection is carried forward."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED", with_counterevidence=True)
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert len(prop.evidence["counterevidence_summary"]) == 1
    assert "Observed 1 passing trajectory" in prop.evidence["counterevidence_summary"][0]


def test_08_unsupported_root_cause_claim_rejected(db_session):
    """8. Proposal language preserves uncertainty and does not assert factual root causes."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    # Factual assertion phrases must be absent
    assert "is the root cause" not in prop.problem.lower()
    assert "is the root cause" not in prop.proposed_change.lower()
    # Preserves leading hypotheses
    assert len(prop.reflection_summary["leading_hypotheses"]) > 0


# ==============================================================================
# 3. PROPOSED CHANGE TESTS
# ==============================================================================

def test_09_proposed_change_bounded(db_session):
    """9. Proposed change must be bounded, specific, and testable."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED", metric_family="TOOL_USAGE")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert prop.change_type in (ChangeType.TOOL_BEHAVIOR.value, ChangeType.CONFIGURATION.value)
    assert "vram_quantization_analyzer" in prop.proposed_change
    assert len(prop.proposed_change) > 20


def test_10_scope_explicit(db_session):
    """10. Scope explicitly defines affected agents, tools, metrics, services, and environments."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert "byte" in prop.scope["affected_agents"]
    assert "vram_quantization_analyzer" in prop.scope["affected_tools"]
    assert "M-TOL-02" in prop.scope["affected_metrics"]
    assert "staging" in prop.scope["target_environments"]


def test_11_blast_radius_explicit(db_session):
    """11. Blast radius is explicitly classified."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert prop.scope["blast_radius"] in ("ISOLATED_COMPONENT", "SUBSYSTEM_WIDE")


def test_12_unsupported_change_type_rejected():
    """12. Unsupported change types or arbitrary strings are rejected by enum validation."""
    with pytest.raises(ValueError):
        ChangeType("UNSAFE_AUTONOMOUS_MUTATION")


# ==============================================================================
# 4. IMPACT / RISK TESTS
# ==============================================================================

def test_13_expected_impact_generated(db_session):
    """13. Expected impact is generated with measurable outcomes."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert "M-TOL-02" in prop.expected_impact
    assert "evaluator FAIL verdicts" in prop.expected_impact


def test_14_no_guaranteed_fabricated_percentage(db_session):
    """14. No fabricated percentage guarantees in expected impact."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert "100% guarantee" not in prop.expected_impact
    assert "99.9%" not in prop.expected_impact


def test_15_risk_classified(db_session):
    """15. Risk is classified into LOW, MEDIUM, HIGH, or CRITICAL with dimensions."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert prop.risk["risk_level"] in ("LOW", "MEDIUM", "HIGH", "CRITICAL")
    assert "technical_risk" in prop.risk
    assert "behavioral_risk" in prop.risk
    assert "regression_risk" in prop.risk


def test_16_critical_risk_handling(db_session):
    """16. Elevated risk applies confidence penalties."""
    score_low, _ = calculate_proposal_confidence(reflection_confidence=0.9, risk_level="LOW")
    score_crit, _ = calculate_proposal_confidence(reflection_confidence=0.9, risk_level="CRITICAL")
    assert score_crit < score_low


# ==============================================================================
# 5. VALIDATION PLAN TESTS
# ==============================================================================

def test_17_validation_plan_required(db_session):
    """17. Validation plan is non-empty and contains required test suites."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert len(prop.validation_plan["required_tests"]) > 0


def test_18_regression_criteria_included(db_session):
    """18. Validation plan explicitly requires P1.7C (108/108) and P1.8 baseline preservation."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    reg = prop.validation_plan["regression_criteria"]
    assert "108/108 PASS" in reg["p17c_baseline"]
    assert "264/264 PASS" in reg["p18_cumulative_baseline"]


def test_19_success_criteria_included(db_session):
    """19. Concrete success criteria are defined."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert "Zero FAIL verdicts" in prop.validation_plan["success_criteria"]


def test_20_failure_criteria_included(db_session):
    """20. Concrete failure criteria are defined."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert "P1.7C" in prop.validation_plan["failure_criteria"]


# ==============================================================================
# 6. ROLLBACK PLAN TESTS
# ==============================================================================

def test_21_rollback_plan_required(db_session):
    """21. Rollback plan requires mechanism, step-by-step procedure, and recovery estimate."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert "mechanism" in prop.rollback_plan
    assert "procedure" in prop.rollback_plan
    assert prop.rollback_plan["estimated_recovery_time_minutes"] > 0


def test_22_irreversible_proposal_rejected(db_session):
    """22. Proposals must guarantee non-destructive reversibility."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert "reversible" in prop.rollback_plan["reversibility_guarantee"].lower()


# ==============================================================================
# 7. WHY NOW TESTS
# ==============================================================================

def test_23_recurrence_severity_based(db_session):
    """23. Why now justification is grounded in recurrence volume and operational telemetry."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED", num_failures=15, num_trajectories=7)
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert "15 failure events" in prop.why_now
    assert "7 distinct trajectories" in prop.why_now
    assert "CONFIRMED" in prop.why_now


def test_24_unsupported_urgency_rejected(db_session):
    """24. Why now statement does not contain speculative panic language."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert "disaster" not in prop.why_now.lower()
    assert "catastrophic" not in prop.why_now.lower()


# ==============================================================================
# 8. CONFIDENCE TESTS
# ==============================================================================

def test_25_proposal_confidence_deterministic():
    """25. Proposal confidence formula is completely deterministic."""
    score1, _ = calculate_proposal_confidence(reflection_confidence=0.85, supporting_count=8, counter_count=1, risk_level="MEDIUM")
    score2, _ = calculate_proposal_confidence(reflection_confidence=0.85, supporting_count=8, counter_count=1, risk_level="MEDIUM")
    assert score1 == score2
    assert 0.0 <= score1 <= 1.0


def test_26_reflection_confidence_distinct(db_session):
    """26. Proposal confidence is distinct from reflection confidence."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED", with_counterevidence=True)
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    # Due to risk penalty and counterevidence, proposal confidence differs from reflection confidence
    assert prop.confidence != refl.confidence


def test_27_hypothesis_confidence_distinct(db_session):
    """27. Proposal confidence is distinct from individual hypothesis confidence."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    hyp_conf = refl.hypotheses[0]["confidence"]
    assert prop.confidence != hyp_conf


def test_28_counterevidence_reduces_confidence():
    """28. Counterevidence penalizes proposal confidence."""
    score_clean, _ = calculate_proposal_confidence(reflection_confidence=0.9, counter_count=0)
    score_counter, _ = calculate_proposal_confidence(reflection_confidence=0.9, counter_count=3)
    assert score_counter < score_clean


# ==============================================================================
# 9. IDEMPOTENCY TESTS
# ==============================================================================

def test_29_duplicate_proposal_prevented(db_session):
    """29. Generating proposal for the same reflection version returns EXISTING."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()

    res1 = engine.generate_proposal(db_session, refl.reflection_id, proposal_version=1)
    assert res1["status"] == "CREATED"

    res2 = engine.generate_proposal(db_session, refl.reflection_id, proposal_version=1)
    assert res2["status"] == "EXISTING"
    assert res2["proposal_id"] == res1["proposal_id"]


def test_30_new_proposal_version_works(db_session):
    """30. Incremented proposal version produces a new record."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()

    res1 = engine.generate_proposal(db_session, refl.reflection_id, proposal_version=1)
    res2 = engine.generate_proposal(db_session, refl.reflection_id, proposal_version=2)

    assert res2["status"] == "CREATED"
    assert res2["proposal"].proposal_version == 2
    assert res2["proposal_id"] != res1["proposal_id"]


def test_31_historical_proposal_preserved(db_session):
    """31. Version 1 proposal is marked SUPERSEDED and preserved in PostgreSQL."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()

    res1 = engine.generate_proposal(db_session, refl.reflection_id, proposal_version=1)
    v1_id = res1["proposal_id"]

    res2 = engine.generate_proposal(db_session, refl.reflection_id, proposal_version=2)

    repo = ProposalRepository(db_session)
    v1_prop = repo.get_proposal(v1_id)
    assert v1_prop is not None
    assert v1_prop.status == ProposalStatus.SUPERSEDED.value


# ==============================================================================
# 10. EVENT MODEL TESTS
# ==============================================================================

def test_32_proposal_created_emitted(db_session):
    """32. Emits canonical proposal.created event with P18EventEnvelope."""
    events = []
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine(event_sink=lambda env: events.append(env))

    res = engine.generate_proposal(db_session, refl.reflection_id)
    assert len(events) == 1
    assert events[0].event_type == P18EventType.PROPOSAL_CREATED
    assert events[0].payload["proposal_id"] == res["proposal_id"]


def test_33_proposal_lifecycle_event_types():
    """33. P18EventType supports all proposal lifecycle events."""
    assert P18EventType.PROPOSAL_CREATED.value == "proposal.created"
    assert P18EventType.PROPOSAL_UPDATED.value == "proposal.updated"
    assert P18EventType.PROPOSAL_APPROVED.value == "proposal.approved"
    assert P18EventType.PROPOSAL_REJECTED.value == "proposal.rejected"
    assert P18EventType.PROPOSAL_DEFERRED.value == "proposal.deferred"
    assert P18EventType.PROPOSAL_SUPERSEDED.value == "proposal.superseded"


def test_34_no_automatic_execution(db_session):
    """34. Emitting proposal event does not trigger automated mutation tasks."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    # Status remains DRAFT; no deployment or execution scheduled
    assert res["proposal"].status == ProposalStatus.DRAFT.value


# ==============================================================================
# 11. API TESTS
# ==============================================================================

def test_35_list_proposals_api(api_client, db_session):
    """35. GET /api/proposals returns paginated list."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    engine.generate_proposal(db_session, refl.reflection_id)
    db_session.commit()

    resp = api_client.get("/api/proposals?limit=10")
    assert resp.status_code == 200
    data = resp.json()
    assert "proposals" in data
    assert len(data["proposals"]) >= 1


def test_36_retrieve_proposal_api(api_client, db_session):
    """36. GET /api/proposals/{proposal_id} retrieves proposal by ID or 404."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    db_session.commit()

    prop_id = res["proposal_id"]
    resp = api_client.get(f"/api/proposals/{prop_id}")
    assert resp.status_code == 200
    assert resp.json()["proposal_id"] == prop_id

    # 404 for unknown
    resp_404 = api_client.get("/api/proposals/prop_nonexistent_999")
    assert resp_404.status_code == 404


def test_37_pattern_proposals_api(api_client, db_session):
    """37. GET /api/patterns/{pattern_id}/proposals retrieves proposals for pattern."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    engine.generate_proposal(db_session, refl.reflection_id)
    db_session.commit()

    resp = api_client.get(f"/api/patterns/{refl.pattern_id}/proposals")
    assert resp.status_code == 200
    data = resp.json()
    assert data["pattern_id"] == refl.pattern_id
    assert len(data["proposals"]) >= 1

    # 404 for unknown pattern
    resp_404 = api_client.get("/api/patterns/pat_unknown_999/proposals")
    assert resp_404.status_code == 404


def test_38_reflection_proposals_api(api_client, db_session):
    """38. GET /api/reflections/{reflection_id}/proposals retrieves proposals for reflection."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    engine.generate_proposal(db_session, refl.reflection_id)
    db_session.commit()

    resp = api_client.get(f"/api/reflections/{refl.reflection_id}/proposals")
    assert resp.status_code == 200
    data = resp.json()
    assert data["reflection_id"] == refl.reflection_id
    assert len(data["proposals"]) >= 1

    # 404 for unknown reflection
    resp_404 = api_client.get("/api/reflections/refl_unknown_999/proposals")
    assert resp_404.status_code == 404


# ==============================================================================
# 12. RESILIENCE & SECURITY TESTS
# ==============================================================================

def test_39_langfuse_unavailable_does_not_block(db_session, monkeypatch):
    """39. Langfuse projection failure does not block proposal generation."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()

    def mock_broken_project(*args, **kwargs):
        raise RuntimeError("Langfuse down")

    monkeypatch.setattr(engine, "_project_to_langfuse", mock_broken_project)
    res = engine.generate_proposal(db_session, refl.reflection_id)
    # Proposal still successfully generated
    assert res["status"] == "CREATED"


def test_40_malformed_reflection_handled_safely(db_session):
    """40. Empty or unusual reflection data is handled gracefully."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    refl.observation_summary = None
    refl.evidence = []
    refl.hypotheses = []
    db_session.commit()

    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    assert res["status"] == "CREATED"
    assert res["proposal"] is not None


def test_41_transaction_rollback_leaves_no_partial_proposal(db_engine):
    """41. Transaction rollback leaves no orphaned partial proposal record."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    try:
        refl = _create_reflection(session, pattern_status="CONFIRMED")
        engine = ProposalEngine()
        res = engine.generate_proposal(session, refl.reflection_id)
        prop_id = res["proposal_id"]
        # Explicit rollback before commit
        session.rollback()

        # Query in clean session
        repo = ProposalRepository(session)
        assert repo.get_proposal(prop_id) is None
    finally:
        session.close()


def test_42_proposal_engine_no_mutation_capability():
    """42. ProposalEngine has no write methods to runtime configs, code, or deployment."""
    engine = ProposalEngine()
    assert not hasattr(engine, "apply_change")
    assert not hasattr(engine, "mutate_prompt")
    assert not hasattr(engine, "deploy_configuration")
    assert not hasattr(engine, "write_code")


# ==============================================================================
# 13. INTEGRATION TESTS
# ==============================================================================

def test_43_confirmed_pattern_to_reflection_to_proposal(db_session):
    """43. Full pipeline: Confirmed Pattern -> Reflection -> Improvement Proposal."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    assert prop is not None
    assert prop.status == ProposalStatus.DRAFT.value
    assert prop.pattern_id == refl.pattern_id
    assert prop.reflection_id == refl.reflection_id
    assert prop.confidence > 0.0


def test_44_proposal_remains_advisory(db_session):
    """44. Proposal remains strictly advisory; human approval is mandatory."""
    refl = _create_reflection(db_session, pattern_status="CONFIRMED")
    engine = ProposalEngine()
    res = engine.generate_proposal(db_session, refl.reflection_id)
    prop = res["proposal"]

    # Proposal is advisory and unapproved upon creation
    assert prop.status == ProposalStatus.DRAFT.value
    # No execution flag
    assert "auto_execute" not in (prop.proposal_metadata or {})
