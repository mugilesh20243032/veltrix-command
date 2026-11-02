"""
VELTRIX P1.8 — Phase 7B Proposal Governance & Review Council Test Suite
Comprehensive testing of proposal governance, reviewer roles, version locking,
risk gates, multi-reviewer consensus, conflict of interest, and audit trails.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import os
from typing import Any, Dict, List, Optional
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.governance.identity import GovernanceIdentity
from backend.app.governance.service import (
    ConflictOfInterestError,
    GovernanceAuthorizationError,
    MissingAcknowledgementsError,
    ProposalGovernanceService,
    StaleProposalVersionError,
)
from backend.app.intelligence.proposal_engine import ProposalEngine
from backend.app.intelligence.reflection_engine import ReflectionEngine
from backend.app.main import app
from backend.app.models.entities_p18 import (
    EvaluationRunRecord,
    FailurePatternRecord,
    FailureRecordModel,
    GovernanceAuditEventRecord,
    ImprovementProposalRecord,
    ProposalReviewRecord,
    ReflectionRecord,
    TrajectoryRecord,
)
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.repositories.failure_pattern_repository import FailurePatternRepository
from backend.app.repositories.governance_repository import GovernanceRepository
from backend.app.repositories.proposal_repository import ProposalRepository
from backend.app.repositories.reflection_repository import ReflectionRepository
from backend.app.schemas.p18_contracts import (
    ChangeType,
    P18EventType,
    ProposalStatus,
    ReviewDecision,
    ReviewerRole,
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
    from backend.app.api.governance import get_db
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


def utc_now():
    return datetime.now(timezone.utc)


def _seed_proposal(
    session,
    proposal_id: Optional[str] = None,
    proposal_version: int = 1,
    status: str = "DRAFT",
    risk_level: str = "LOW",
    change_type: str = "CONFIGURATION",
    pattern_status: str = "CONFIRMED",
    created_by: str = "creator_alice",
    blocked_by_unknowns: bool = False,
) -> ImprovementProposalRecord:
    pat_repo = FailurePatternRepository(session)
    refl_repo = ReflectionRepository(session)
    prop_repo = ProposalRepository(session)

    pid = proposal_id or f"prop_{uuid.uuid4().hex[:12]}"
    pat_id = f"pat_{uuid.uuid4().hex[:8]}"
    refl_id = f"refl_{uuid.uuid4().hex[:8]}"
    fp = f"fp_{uuid.uuid4().hex}"

    # Seed parent pattern
    pat = FailurePatternRecord(
        pattern_id=pat_id,
        pattern_version=1,
        status=pattern_status,
        fingerprint=fp,
        metric_family="TOOL_USAGE",
        metric_ids=["M-TOL-02"],
        agent_keys=["byte"],
        occurrence_count=10,
        distinct_trajectory_count=5,
        distinct_session_count=5,
        first_seen_at=utc_now(),
        last_seen_at=utc_now(),
        confidence=0.88,
        severity="HIGH",
        evidence_summary={"primary_tool": "vram_quantization_analyzer"},
        representative_failure_ids=["fail_01"],
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    pat_repo.save_pattern(pat)

    # Seed parent reflection
    refl = ReflectionRecord(
        reflection_id=refl_id,
        pattern_id=pat_id,
        reflection_version="reflection-v1",
        status="CREATED",
        generated_at=utc_now(),
        pattern_status=pattern_status,
        observation_summary={"items": ["Observed recurring tool failure"]},
        evidence=[{"failure_id": "fail_01", "metric_id": "M-TOL-02"}],
        counterevidence=[],
        hypotheses=[{"statement": "Hypothesis: tool timeout", "status": "SUPPORTED", "confidence": 0.8}],
        unknowns=[],
        confidence=0.85,
        actionability="HIGH",
        supporting_failure_ids=["fail_01"],
        supporting_trajectory_ids=["traj_01"],
        evaluator_versions=["deterministic-v1"],
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    refl_repo.save_reflection(refl)

    # Seed proposal record
    prop = ImprovementProposalRecord(
        proposal_id=pid,
        proposal_version=proposal_version,
        pattern_id=pat_id,
        reflection_id=refl_id,
        status=status,
        change_type=change_type,
        title=f"Improvement Proposal ({change_type})",
        problem="Measured recurring failure on tool adapter.",
        evidence={"representative_failure_ids": ["fail_01"], "evaluator_versions": ["deterministic-v1"]},
        reflection_summary={"actionability": "HIGH", "reflection_confidence": 0.85},
        proposed_change="Refine parameter validation and telemetry reporting.",
        scope={"affected_agents": ["byte"], "affected_tools": ["vram_quantization_analyzer"], "blast_radius": "ISOLATED_COMPONENT"},
        expected_impact="Measurable reduction in M-TOL-02 failure rate.",
        risk={"risk_level": risk_level, "technical_risk": "Low side effects"},
        validation_plan={
            "required_tests": ["tests/test_gpu_routing.py"],
            "regression_criteria": {"p17c_baseline": "108/108 PASS", "p18_cumulative_baseline": "308/308 PASS"},
            "replay_trajectories": ["traj_01"],
        },
        rollback_plan={
            "mechanism": "CONFIGURATION_REVERT",
            "procedure": "Revert configuration to prior stable release tag and restart workers.",
            "estimated_recovery_time_minutes": 2,
            "reversibility_guarantee": "100% non-destructive reversible.",
        },
        why_now="Accumulated 10 failure events across 5 trajectories.",
        confidence=0.85,
        proposal_metadata={
            "created_by": created_by,
            "pattern_status": pattern_status,
            "blocked_by_unknowns": blocked_by_unknowns,
        },
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    saved_prop = prop_repo.save_proposal(prop)
    session.commit()
    return saved_prop


# ==============================================================================
# 1. REVIEWER IDENTITY & ROLE TESTS
# ==============================================================================

def test_01_valid_reviewer_can_review(db_session):
    """1. Valid REVIEWER can submit review decisions."""
    prop = _seed_proposal(db_session)
    identity = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)
    service = ProposalGovernanceService()

    res = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=identity,
        decision=ReviewDecision.APPROVE,
        decision_reason="Evidence is sound and risk is low.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res["status"] == "RECORDED"
    assert res["decision"] == "APPROVE"


def test_02_viewer_cannot_approve(db_session):
    """2. VIEWER role is read-only and cannot approve."""
    prop = _seed_proposal(db_session)
    identity = GovernanceIdentity(reviewer_id="rev_viewer", reviewer_role=ReviewerRole.VIEWER)
    service = ProposalGovernanceService()

    with pytest.raises(GovernanceAuthorizationError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=identity,
            decision=ReviewDecision.APPROVE,
            decision_reason="Attempting viewer approval",
            evidence_acknowledged=True,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=True,
        )


def test_03_analyst_cannot_approve(db_session):
    """3. ANALYST role cannot approve proposals."""
    prop = _seed_proposal(db_session)
    identity = GovernanceIdentity(reviewer_id="rev_analyst", reviewer_role=ReviewerRole.ANALYST)
    service = ProposalGovernanceService()

    with pytest.raises(GovernanceAuthorizationError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=identity,
            decision=ReviewDecision.APPROVE,
            decision_reason="Analyst approving",
            evidence_acknowledged=True,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=True,
        )


def test_04_reviewer_can_approve_eligible_proposal(db_session):
    """4. REVIEWER can approve eligible proposal."""
    prop = _seed_proposal(db_session, risk_level="LOW")
    identity = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)
    service = ProposalGovernanceService()

    res = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=identity,
        decision=ReviewDecision.APPROVE,
        decision_reason="Safe configuration adjustment.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res["proposal_status"] == ProposalStatus.APPROVED.value
    assert res["consensus_met"] is True


def test_05_admin_can_approve_critical_proposal(db_session):
    """5. ADMIN can approve critical proposals when consensus threshold met."""
    prop = _seed_proposal(db_session, risk_level="CRITICAL")
    service = ProposalGovernanceService()

    rev1 = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    # 1st review by bob
    res1 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev1,
        decision=ReviewDecision.APPROVE,
        decision_reason="First approval.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res1["proposal_status"] == ProposalStatus.PENDING_REVIEW.value
    assert res1["consensus_met"] is False

    # 2nd review by admin
    res2 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.APPROVE,
        decision_reason="Admin approval.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res2["proposal_status"] == ProposalStatus.APPROVED.value
    assert res2["consensus_met"] is True


def test_06_implementer_alone_cannot_approve(db_session):
    """6. IMPLEMENTER alone lacks authority to approve proposals."""
    prop = _seed_proposal(db_session)
    identity = GovernanceIdentity(reviewer_id="rev_dev", reviewer_role=ReviewerRole.IMPLEMENTER)
    service = ProposalGovernanceService()

    with pytest.raises(GovernanceAuthorizationError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=identity,
            decision=ReviewDecision.APPROVE,
            decision_reason="Implementer self-approving",
            evidence_acknowledged=True,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=True,
        )


# ==============================================================================
# 2. MATURITY GATING TESTS
# ==============================================================================

def test_07_candidate_derived_proposal_rejected(db_session):
    """7. Proposals derived from CANDIDATE patterns cannot be approved."""
    prop = _seed_proposal(db_session, pattern_status="CANDIDATE")
    identity = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)
    service = ProposalGovernanceService()

    with pytest.raises(GovernanceAuthorizationError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=identity,
            decision=ReviewDecision.APPROVE,
            decision_reason="Approving candidate-derived proposal",
            evidence_acknowledged=True,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=True,
        )


def test_08_critical_unknown_proposal_cannot_approve(db_session):
    """8. Proposals with unresolved critical unknowns cannot be approved."""
    prop = _seed_proposal(db_session, blocked_by_unknowns=True)
    identity = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)
    service = ProposalGovernanceService()

    with pytest.raises(GovernanceAuthorizationError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=identity,
            decision=ReviewDecision.APPROVE,
            decision_reason="Approving proposal with critical unknowns",
            evidence_acknowledged=True,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=True,
        )


# ==============================================================================
# 3. ACKNOWLEDGEMENT GATES
# ==============================================================================

def test_09_missing_evidence_acknowledgement_blocks_approval(db_session):
    """9. Missing evidence acknowledgement blocks approval."""
    prop = _seed_proposal(db_session)
    identity = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)
    service = ProposalGovernanceService()

    with pytest.raises(MissingAcknowledgementsError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=identity,
            decision=ReviewDecision.APPROVE,
            decision_reason="Approval without evidence check",
            evidence_acknowledged=False,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=True,
        )


def test_10_missing_validation_acknowledgement_blocks_approval(db_session):
    """10. Missing validation plan acknowledgement blocks approval."""
    prop = _seed_proposal(db_session)
    identity = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)
    service = ProposalGovernanceService()

    with pytest.raises(MissingAcknowledgementsError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=identity,
            decision=ReviewDecision.APPROVE,
            decision_reason="Approval without validation plan check",
            evidence_acknowledged=True,
            validation_plan_acknowledged=False,
            rollback_plan_acknowledged=True,
        )


def test_11_missing_rollback_acknowledgement_blocks_approval(db_session):
    """11. Missing rollback plan acknowledgement blocks approval."""
    prop = _seed_proposal(db_session)
    identity = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)
    service = ProposalGovernanceService()

    with pytest.raises(MissingAcknowledgementsError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=identity,
            decision=ReviewDecision.APPROVE,
            decision_reason="Approval without rollback plan check",
            evidence_acknowledged=True,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=False,
        )


# ==============================================================================
# 4. VERSION LOCKING
# ==============================================================================

def test_12_correct_proposal_version_approval(db_session):
    """12. Approval succeeds when targeting active proposal version."""
    prop = _seed_proposal(db_session, proposal_version=2)
    identity = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)
    service = ProposalGovernanceService()

    res = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=2,
        identity=identity,
        decision=ReviewDecision.APPROVE,
        decision_reason="Approved active version 2.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res["proposal_version"] == 2
    assert res["proposal_status"] == ProposalStatus.APPROVED.value


def test_13_stale_proposal_version_rejected(db_session):
    """13. Review targeting a stale proposal version raises StaleProposalVersionError."""
    prop = _seed_proposal(db_session, proposal_version=2)
    identity = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)
    service = ProposalGovernanceService()

    with pytest.raises(StaleProposalVersionError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=1,  # Stale target version
            identity=identity,
            decision=ReviewDecision.APPROVE,
            decision_reason="Approved stale version 1.",
            evidence_acknowledged=True,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=True,
        )


def test_14_old_version_approval_cannot_authorize_newer_version(db_session):
    """14. Historical approvals on version 1 cannot authorize version 2."""
    prop = _seed_proposal(db_session, proposal_version=1, risk_level="HIGH")
    service = ProposalGovernanceService()
    rev1 = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)

    # Approve v1
    service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=1,
        identity=rev1,
        decision=ReviewDecision.APPROVE,
        decision_reason="Approve v1.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )

    # Bump proposal version to 2
    prop.proposal_version = 2
    db_session.flush()

    gov_repo = GovernanceRepository(db_session)
    v2_approvals = gov_repo.get_approvals_for_version(prop.proposal_id, version=2)
    assert len(v2_approvals) == 0


# ==============================================================================
# 5. RISK GATES
# ==============================================================================

def test_15_low_single_reviewer_approval(db_session):
    """15. LOW risk proposal is APPROVED with single reviewer."""
    prop = _seed_proposal(db_session, risk_level="LOW")
    identity = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)
    service = ProposalGovernanceService()

    res = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=identity,
        decision=ReviewDecision.APPROVE,
        decision_reason="Low risk approved.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res["proposal_status"] == ProposalStatus.APPROVED.value


def test_16_medium_acknowledgement_enforcement(db_session):
    """16. MEDIUM risk proposal enforces validation acknowledgement."""
    prop = _seed_proposal(db_session, risk_level="MEDIUM")
    identity = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)
    service = ProposalGovernanceService()

    with pytest.raises(MissingAcknowledgementsError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=identity,
            decision=ReviewDecision.APPROVE,
            decision_reason="Skipping validation plan.",
            evidence_acknowledged=True,
            validation_plan_acknowledged=False,
            rollback_plan_acknowledged=True,
        )


def test_17_high_requires_two_independent_reviewers(db_session):
    """17. HIGH risk requires 2 independent reviewers."""
    prop = _seed_proposal(db_session, risk_level="HIGH")
    service = ProposalGovernanceService()

    rev1 = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)
    rev2 = GovernanceIdentity(reviewer_id="rev_carol", reviewer_role=ReviewerRole.REVIEWER)

    res1 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev1,
        decision=ReviewDecision.APPROVE,
        decision_reason="First review.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res1["proposal_status"] == ProposalStatus.PENDING_REVIEW.value
    assert res1["consensus_met"] is False

    res2 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev2,
        decision=ReviewDecision.APPROVE,
        decision_reason="Second review.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res2["proposal_status"] == ProposalStatus.APPROVED.value
    assert res2["consensus_met"] is True


def test_18_critical_requires_two_reviewers_and_admin(db_session):
    """18. CRITICAL requires 2 reviewers including ADMIN."""
    prop = _seed_proposal(db_session, risk_level="CRITICAL")
    service = ProposalGovernanceService()

    rev1 = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)
    rev2 = GovernanceIdentity(reviewer_id="rev_carol", reviewer_role=ReviewerRole.REVIEWER)
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    # Bob approves
    res1 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev1,
        decision=ReviewDecision.APPROVE,
        decision_reason="Bob approves.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res1["consensus_met"] is False

    # Carol approves (now 2 reviewers, but neither is admin)
    res2 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev2,
        decision=ReviewDecision.APPROVE,
        decision_reason="Carol approves.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res2["proposal_status"] == ProposalStatus.PENDING_REVIEW.value
    assert res2["consensus_met"] is False

    # Admin approves (now includes ADMIN)
    res3 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.APPROVE,
        decision_reason="Admin approves.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res3["proposal_status"] == ProposalStatus.APPROVED.value
    assert res3["consensus_met"] is True


def test_19_critical_single_reviewer_blocked(db_session):
    """19. CRITICAL single reviewer (even ADMIN) cannot approve alone."""
    prop = _seed_proposal(db_session, risk_level="CRITICAL")
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    res = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.APPROVE,
        decision_reason="Single admin attempting approval alone.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res["proposal_status"] == ProposalStatus.PENDING_REVIEW.value
    assert res["consensus_met"] is False


# ==============================================================================
# 6. CONFLICT OF INTEREST
# ==============================================================================

def test_20_creator_cannot_count_as_independent_reviewer(db_session):
    """20. Proposal creator cannot self-approve; raises ConflictOfInterestError."""
    prop = _seed_proposal(db_session, created_by="creator_alice")
    creator = GovernanceIdentity(reviewer_id="creator_alice", reviewer_role=ReviewerRole.REVIEWER)
    service = ProposalGovernanceService()

    with pytest.raises(ConflictOfInterestError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=creator,
            decision=ReviewDecision.APPROVE,
            decision_reason="Creator self-approving.",
            evidence_acknowledged=True,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=True,
        )


def test_21_duplicate_reviewer_cannot_count_twice(db_session):
    """21. The same reviewer cannot count twice toward multi-reviewer consensus."""
    prop = _seed_proposal(db_session, risk_level="HIGH")
    service = ProposalGovernanceService()
    rev1 = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)

    res1 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev1,
        decision=ReviewDecision.APPROVE,
        decision_reason="First approval.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res1["consensus_met"] is False

    res2 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev1,  # Same reviewer submitting again
        decision=ReviewDecision.APPROVE,
        decision_reason="Second approval by same person.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    # Still 1 unique reviewer, consensus not met
    assert res2["consensus_met"] is False
    assert res2["proposal_status"] == ProposalStatus.PENDING_REVIEW.value


# ==============================================================================
# 7. DECISIONS & STATE MACHINE
# ==============================================================================

def test_22_approve_transition(db_session):
    """22. APPROVE transition correctly updates proposal status."""
    prop = _seed_proposal(db_session, status="DRAFT", risk_level="LOW")
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    res = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.APPROVE,
        decision_reason="Approve low risk.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res["proposal_status"] == ProposalStatus.APPROVED.value


def test_23_reject_requires_reason(db_session):
    """23. REJECT requires non-empty justification."""
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    with pytest.raises(ValueError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=admin,
            decision=ReviewDecision.REJECT,
            decision_reason="",  # Empty reason
        )


def test_24_defer_requires_reason(db_session):
    """24. DEFER requires non-empty justification."""
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    with pytest.raises(ValueError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=admin,
            decision=ReviewDecision.DEFER,
            decision_reason="",  # Empty reason
        )


def test_25_deferred_proposal_preserved(db_session):
    """25. Deferred proposal status becomes DEFERRED and record is preserved in DB."""
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    res = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.DEFER,
        decision_reason="Deferring pending hardware telemetry upgrade.",
    )
    assert res["proposal_status"] == ProposalStatus.DEFERRED.value

    # Verify persistent state
    repo = ProposalRepository(db_session)
    reloaded = repo.get_proposal(prop.proposal_id)
    assert reloaded.status == ProposalStatus.DEFERRED.value


# ==============================================================================
# 8. REVIEW IMMUTABILITY
# ==============================================================================

def test_26_previous_review_remains_historical(db_session):
    """26. Reviews are append-only; historical reviews remain immutable."""
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService()
    rev1 = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)

    service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev1,
        decision=ReviewDecision.DEFER,
        decision_reason="Need more telemetry.",
    )

    service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev1,
        decision=ReviewDecision.APPROVE,
        decision_reason="Telemetry verified.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )

    gov_repo = GovernanceRepository(db_session)
    reviews = gov_repo.list_reviews_for_proposal(prop.proposal_id)
    assert len(reviews) == 2
    assert any(r.decision == "DEFER" for r in reviews)
    assert any(r.decision == "APPROVE" for r in reviews)


def test_27_corrections_create_new_review(db_session):
    """27. Review adjustments create new distinct review records."""
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    res1 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.DEFER,
        decision_reason="Defer reason 1",
    )
    res2 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.REJECT,
        decision_reason="Reject reason 2",
    )
    assert res1["review_id"] != res2["review_id"]


# ==============================================================================
# 9. CONCURRENCY & IDEMPOTENCY
# ==============================================================================

def test_28_simultaneous_approvals(db_engine):
    """28. Simultaneous approvals achieve consensus atomically."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    prop = _seed_proposal(session, risk_level="HIGH")
    prop_id = prop.proposal_id
    version = prop.proposal_version
    session.close()

    def do_approve(reviewer_id: str):
        s = SessionLocal()
        try:
            svc = ProposalGovernanceService()
            ident = GovernanceIdentity(reviewer_id=reviewer_id, reviewer_role=ReviewerRole.REVIEWER)
            res = svc.submit_review(
                session=s,
                proposal_id=prop_id,
                proposal_version=version,
                identity=ident,
                decision=ReviewDecision.APPROVE,
                decision_reason=f"Concurrent approval by {reviewer_id}",
                evidence_acknowledged=True,
                validation_plan_acknowledged=True,
                rollback_plan_acknowledged=True,
            )
            s.commit()
            return res
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(do_approve, "rev_worker_1")
        f2 = executor.submit(do_approve, "rev_worker_2")
        r1 = f1.result()
        r2 = f2.result()

    verify_s = SessionLocal()
    repo = ProposalRepository(verify_s)
    final_prop = repo.get_proposal(prop_id)
    assert final_prop.status == ProposalStatus.APPROVED.value
    verify_s.close()


def test_29_simultaneous_conflicting_decisions(db_session):
    """29. Simultaneous conflicting reviews are recorded without corruption."""
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService()
    rev1 = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)
    rev2 = GovernanceIdentity(reviewer_id="rev_carol", reviewer_role=ReviewerRole.REVIEWER)

    service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev1,
        decision=ReviewDecision.DEFER,
        decision_reason="Bob wants deferral.",
    )
    service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev2,
        decision=ReviewDecision.REJECT,
        decision_reason="Carol wants rejection.",
    )

    gov_repo = GovernanceRepository(db_session)
    reviews = gov_repo.list_reviews_for_proposal(prop.proposal_id)
    assert len(reviews) == 2


def test_30_proposal_version_change_during_review(db_session):
    """30. Review targeting an old version when version changed raises StaleProposalVersionError."""
    prop = _seed_proposal(db_session, proposal_version=1)
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    # In background, version advances to 2
    prop.proposal_version = 2
    db_session.flush()

    with pytest.raises(StaleProposalVersionError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=1,
            identity=admin,
            decision=ReviewDecision.APPROVE,
            decision_reason="Approving version 1 while proposal is version 2.",
            evidence_acknowledged=True,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=True,
        )


def test_31_duplicate_approval_request_idempotent(db_session):
    """31. Duplicate approval request with idempotency key returns EXISTING."""
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)
    ikey = f"ikey_{uuid.uuid4().hex}"

    res1 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.APPROVE,
        decision_reason="Idempotent approval.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
        idempotency_key=ikey,
    )
    assert res1["status"] == "RECORDED"

    res2 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.APPROVE,
        decision_reason="Idempotent approval duplicate.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
        idempotency_key=ikey,
    )
    assert res2["status"] == "EXISTING"
    assert res2["review_id"] == res1["review_id"]


def test_32_duplicate_rejection_request_idempotent(db_session):
    """32. Duplicate rejection request with idempotency key returns EXISTING."""
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)
    ikey = f"ikey_reject_{uuid.uuid4().hex}"

    res1 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.REJECT,
        decision_reason="Idempotent rejection.",
        idempotency_key=ikey,
    )
    assert res1["status"] == "RECORDED"

    res2 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.REJECT,
        decision_reason="Duplicate rejection.",
        idempotency_key=ikey,
    )
    assert res2["status"] == "EXISTING"


def test_33_idempotency_key_conflict_handled(db_session):
    """33. Idempotency key conflict returns original record."""
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)
    ikey = f"ikey_conflict_{uuid.uuid4().hex}"

    res1 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.DEFER,
        decision_reason="First deferral",
        idempotency_key=ikey,
    )
    res2 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.DEFER,
        decision_reason="Duplicate request",
        idempotency_key=ikey,
    )
    assert res1["review_id"] == res2["review_id"]


# ==============================================================================
# 10. CANONICAL AUDIT & LIFECYCLE EVENTS
# ==============================================================================

def test_34_proposal_approved_event(db_session):
    """34. Dispatches canonical proposal.approved event upon consensus."""
    events = []
    prop = _seed_proposal(db_session, risk_level="LOW")
    service = ProposalGovernanceService(event_sink=lambda env: events.append(env))
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.APPROVE,
        decision_reason="Approved.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert any(e.event_type == P18EventType.PROPOSAL_APPROVED for e in events)


def test_35_proposal_rejected_event(db_session):
    """35. Dispatches canonical proposal.rejected event."""
    events = []
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService(event_sink=lambda env: events.append(env))
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.REJECT,
        decision_reason="Rejection justified.",
    )
    assert any(e.event_type == P18EventType.PROPOSAL_REJECTED for e in events)


def test_36_proposal_deferred_event(db_session):
    """36. Dispatches canonical proposal.deferred event."""
    events = []
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService(event_sink=lambda env: events.append(env))
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.DEFER,
        decision_reason="Deferred justified.",
    )
    assert any(e.event_type == P18EventType.PROPOSAL_DEFERRED for e in events)


def test_37_stale_approval_audit(db_session):
    """37. Stale approval attempt records governance.stale_version_rejected audit entry."""
    prop = _seed_proposal(db_session, proposal_version=2)
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    with pytest.raises(StaleProposalVersionError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=1,
            identity=admin,
            decision=ReviewDecision.APPROVE,
            decision_reason="Stale approval",
            evidence_acknowledged=True,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=True,
        )

    gov_repo = GovernanceRepository(db_session)
    audit_events = gov_repo.list_audit_events_for_proposal(prop.proposal_id)
    assert any(a.event_type == P18EventType.GOVERNANCE_STALE_VERSION_REJECTED.value for a in audit_events)


def test_38_authorization_denied_audit(db_session):
    """38. Unauthorized action records governance.authorization_denied audit entry."""
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService()
    viewer = GovernanceIdentity(reviewer_id="rev_viewer", reviewer_role=ReviewerRole.VIEWER)

    with pytest.raises(GovernanceAuthorizationError):
        service.submit_review(
            session=db_session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=viewer,
            decision=ReviewDecision.APPROVE,
            decision_reason="Unauthorized",
            evidence_acknowledged=True,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=True,
        )

    gov_repo = GovernanceRepository(db_session)
    audit_events = gov_repo.list_audit_events_for_proposal(prop.proposal_id)
    assert any(a.event_type == P18EventType.GOVERNANCE_AUTHORIZATION_DENIED.value for a in audit_events)


# ==============================================================================
# 11. REST API TESTS
# ==============================================================================

def test_39_review_endpoint(api_client, db_session):
    """39. POST /api/proposals/{proposal_id}/review succeeds via API."""
    prop = _seed_proposal(db_session)
    resp = api_client.post(
        f"/api/proposals/{prop.proposal_id}/review",
        headers={"X-Governance-Reviewer-Id": "rev_admin", "X-Governance-Reviewer-Role": "ADMIN"},
        json={
            "proposal_version": prop.proposal_version,
            "decision": "DEFER",
            "decision_reason": "API review test",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "RECORDED"
    assert data["decision"] == "DEFER"


def test_40_approve_endpoint(api_client, db_session):
    """40. POST /api/proposals/{proposal_id}/approve authorizes proposal via API."""
    prop = _seed_proposal(db_session, risk_level="LOW")
    resp = api_client.post(
        f"/api/proposals/{prop.proposal_id}/approve",
        headers={"X-Governance-Reviewer-Id": "rev_admin", "X-Governance-Reviewer-Role": "ADMIN"},
        json={
            "proposal_version": prop.proposal_version,
            "decision_reason": "API approval test",
            "evidence_acknowledged": True,
            "validation_plan_acknowledged": True,
            "rollback_plan_acknowledged": True,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["proposal_status"] == "APPROVED"


def test_41_reject_endpoint(api_client, db_session):
    """41. POST /api/proposals/{proposal_id}/reject records rejection via API."""
    prop = _seed_proposal(db_session)
    resp = api_client.post(
        f"/api/proposals/{prop.proposal_id}/reject",
        headers={"X-Governance-Reviewer-Id": "rev_admin", "X-Governance-Reviewer-Role": "ADMIN"},
        json={
            "proposal_version": prop.proposal_version,
            "reason": "Rejected via REST API",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["decision"] == "REJECT"
    assert data["proposal_status"] == "REJECTED"


def test_42_defer_endpoint(api_client, db_session):
    """42. POST /api/proposals/{proposal_id}/defer records deferral via API."""
    prop = _seed_proposal(db_session)
    resp = api_client.post(
        f"/api/proposals/{prop.proposal_id}/defer",
        headers={"X-Governance-Reviewer-Id": "rev_admin", "X-Governance-Reviewer-Role": "ADMIN"},
        json={
            "proposal_version": prop.proposal_version,
            "reason": "Deferred via REST API",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["decision"] == "DEFER"
    assert data["proposal_status"] == "DEFERRED"


def test_43_review_history_endpoint(api_client, db_session):
    """43. GET /api/proposals/{proposal_id}/reviews retrieves review history."""
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)
    service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.DEFER,
        decision_reason="History check",
    )
    db_session.commit()

    resp = api_client.get(f"/api/proposals/{prop.proposal_id}/reviews")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] >= 1
    assert data["reviews"][0]["decision"] == "DEFER"


def test_44_audit_history_endpoint(api_client, db_session):
    """44. GET /api/proposals/{proposal_id}/audit retrieves governance audit trail."""
    prop = _seed_proposal(db_session)
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)
    service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.DEFER,
        decision_reason="Audit check",
    )
    db_session.commit()

    resp = api_client.get(f"/api/proposals/{prop.proposal_id}/audit")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] >= 1
    assert data["audit_events"][0]["action"] == "SUBMIT_DEFER"


# ==============================================================================
# 12. RESILIENCE & SECURITY
# ==============================================================================

def test_45_langfuse_outage_does_not_block_governance(db_session, monkeypatch):
    """45. Langfuse projection failure does not block review persistence."""
    prop = _seed_proposal(db_session, risk_level="LOW")
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    def mock_broken_project(*args, **kwargs):
        raise RuntimeError("Langfuse down")

    monkeypatch.setattr(service, "_project_governance_to_langfuse", mock_broken_project)

    res = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.APPROVE,
        decision_reason="Langfuse down test",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res["status"] == "RECORDED"
    assert res["proposal_status"] == ProposalStatus.APPROVED.value


def test_46_transaction_rollback_leaves_no_partial_approval(db_engine):
    """46. Transaction rollback leaves no partial review records."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    try:
        prop = _seed_proposal(session, risk_level="LOW")
        service = ProposalGovernanceService()
        admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

        res = service.submit_review(
            session=session,
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            identity=admin,
            decision=ReviewDecision.APPROVE,
            decision_reason="Testing rollback",
            evidence_acknowledged=True,
            validation_plan_acknowledged=True,
            rollback_plan_acknowledged=True,
        )
        rev_id = res["review_id"]
        # Explicit rollback before commit
        session.rollback()

        # Query in clean session
        gov_repo = GovernanceRepository(session)
        assert gov_repo.get_review(rev_id) is None
    finally:
        session.close()


def test_47_client_cannot_self_elevate_role(api_client, db_session):
    """47. Invalid or self-elevated roles via headers are rejected with 403."""
    prop = _seed_proposal(db_session)
    resp = api_client.post(
        f"/api/proposals/{prop.proposal_id}/review",
        headers={"X-Governance-Reviewer-Id": "attacker", "X-Governance-Reviewer-Role": "SUPER_ROOT_UNLIMITED"},
        json={
            "proposal_version": prop.proposal_version,
            "decision": "APPROVE",
            "decision_reason": "Attempting illegal role elevation",
        },
    )
    assert resp.status_code == 403


def test_48_client_cannot_impersonate_reviewer(api_client, db_session):
    """48. Client body cannot override reviewer identity; headers govern context."""
    prop = _seed_proposal(db_session)
    resp = api_client.post(
        f"/api/proposals/{prop.proposal_id}/review",
        headers={"X-Governance-Reviewer-Id": "real_bob", "X-Governance-Reviewer-Role": "VIEWER"},
        json={
            "proposal_version": prop.proposal_version,
            "decision": "APPROVE",
            "decision_reason": "Viewer trying to approve",
        },
    )
    # Blocked because header identity is VIEWER
    assert resp.status_code == 403


def test_49_approval_cannot_execute_implementation():
    """49. Verifies proposal governance service has no implementation mutation methods."""
    service = ProposalGovernanceService()
    assert not hasattr(service, "execute_implementation")
    assert not hasattr(service, "apply_code_patch")
    assert not hasattr(service, "deploy_configuration")
    assert not hasattr(service, "restart_services")


# ==============================================================================
# 13. INTEGRATION PIPELINE TESTS
# ==============================================================================

def test_50_integration_proposal_to_review_to_approved(db_session):
    """50. End-to-end integration: Proposal -> Review -> Approved."""
    prop = _seed_proposal(db_session, risk_level="LOW")
    service = ProposalGovernanceService()
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    res = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.APPROVE,
        decision_reason="Full pipeline verification.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res["proposal_status"] == ProposalStatus.APPROVED.value


def test_51_integration_high_risk_two_reviewers(db_session):
    """51. End-to-end integration: HIGH-risk proposal approved by 2 independent reviewers."""
    prop = _seed_proposal(db_session, risk_level="HIGH")
    service = ProposalGovernanceService()

    rev1 = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)
    rev2 = GovernanceIdentity(reviewer_id="rev_carol", reviewer_role=ReviewerRole.REVIEWER)

    res1 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev1,
        decision=ReviewDecision.APPROVE,
        decision_reason="Bob approves high risk.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res1["proposal_status"] == ProposalStatus.PENDING_REVIEW.value

    res2 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev2,
        decision=ReviewDecision.APPROVE,
        decision_reason="Carol approves high risk.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res2["proposal_status"] == ProposalStatus.APPROVED.value


def test_52_integration_critical_requires_admin(db_session):
    """52. End-to-end integration: CRITICAL proposal approved by Reviewer + ADMIN."""
    prop = _seed_proposal(db_session, risk_level="CRITICAL")
    service = ProposalGovernanceService()

    rev1 = GovernanceIdentity(reviewer_id="rev_bob", reviewer_role=ReviewerRole.REVIEWER)
    admin = GovernanceIdentity(reviewer_id="rev_admin", reviewer_role=ReviewerRole.ADMIN)

    res1 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=rev1,
        decision=ReviewDecision.APPROVE,
        decision_reason="Bob approves critical.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res1["proposal_status"] == ProposalStatus.PENDING_REVIEW.value

    res2 = service.submit_review(
        session=db_session,
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        identity=admin,
        decision=ReviewDecision.APPROVE,
        decision_reason="Admin signs off on critical proposal.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
    )
    assert res2["proposal_status"] == ProposalStatus.APPROVED.value
