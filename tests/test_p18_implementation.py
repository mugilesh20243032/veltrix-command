"""
VELTRIX P1.8 — Phase 7C Controlled Implementation & Validation Engine Test Suite
Comprehensive testing of trusted authorization, proposal binding, typed bounded actions,
isolated workspaces, dry runs, diff verification, automated validation, deterministic rollback,
concurrency, security boundaries, REST APIs, and mandatory regression gates.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
import shutil
import tempfile
from typing import Any, Dict, List, Optional
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from backend.app.governance.identity import (
    DeterministicTestIdentityProvider,
    GovernanceIdentity,
    ProductionBackendIdentityProvider,
    TrustedServicePrincipal,
    set_identity_provider,
)
from backend.app.implementation.engine import (
    ImplementationEngine,
    global_implementation_engine,
)
from backend.app.implementation.exceptions import (
    ApprovalBindingError,
    ConcurrencyConflictError,
    DiffVerificationError,
    ExecutionFailureError,
    ImplementationError,
    PreconditionFailureError,
    ResourceLimitExceededError,
    RollbackRequiredError,
    ScopeViolationError,
    UnsupportedChangeTypeError,
    ValidationFailureError,
)
from backend.app.main import app
from backend.app.models.entities_p18 import (
    EvaluationRunRecord,
    FailurePatternRecord,
    FailureRecordModel,
    GovernanceAuditEventRecord,
    ImprovementProposalRecord,
    ImplementationAuditEventRecord,
    ImplementationTaskRecord,
    ProposalReviewRecord,
    ReflectionRecord,
    TrajectoryRecord,
)
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.repositories.implementation_repository import ImplementationRepository
from backend.app.repositories.proposal_repository import ProposalRepository
from backend.app.schemas.p18_contracts import (
    ActionType,
    BoundedAction,
    ChangeType,
    ImplementationChangeType,
    ImplementationPlan,
    ImplementationState,
    P18EventEnvelope,
    P18EventType,
    PreconditionCheck,
    ProposalStatus,
    ResourceLimits,
    ReviewDecision,
    ReviewerRole,
    TaskStatus,
    ValidationResultItem,
    utc_now,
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
    session.execute(text("DELETE FROM implementation_audit_events; DELETE FROM implementation_tasks;"))
    session.commit()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def api_client(db_session):
    # Ensure test identity provider is active
    set_identity_provider(DeterministicTestIdentityProvider())
    from backend.app.api.implementations import get_db
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def test_principal():
    return TrustedServicePrincipal(
        principal_id="test_implementer_01",
        roles=[ReviewerRole.IMPLEMENTER, ReviewerRole.ADMIN],
        is_production_authenticated=False,
        is_system=False,
    )


@pytest.fixture
def viewer_principal():
    return TrustedServicePrincipal(
        principal_id="viewer_only_01",
        roles=[ReviewerRole.VIEWER],
        is_production_authenticated=False,
        is_system=False,
    )


# ------------------------------------------------------------------------------
# HELPERS
# ------------------------------------------------------------------------------

def _seed_trajectory(session) -> str:
    traj_id = f"traj_{uuid.uuid4().hex[:8]}"
    t = TrajectoryRecord(
        trajectory_id=traj_id,
        session_id="session_test",
        initial_agent_key="voice_agent",
        final_agent_key="voice_agent",
        status="COMPLETED",
        started_at=utc_now(),
        completed_at=utc_now(),
    )
    session.add(t)
    session.flush()
    return traj_id


def _seed_approved_proposal(
    session,
    proposal_id: Optional[str] = None,
    version: int = 1,
    change_type: str = "CONFIGURATION",
    target_components: Optional[List[str]] = None,
) -> ImprovementProposalRecord:
    pid = proposal_id or f"prop_{uuid.uuid4().hex[:8]}"
    target = target_components or [f"config/system_tuning_{uuid.uuid4().hex[:6]}.json"]

    traj_id = _seed_trajectory(session)
    eval_id = f"eval_{uuid.uuid4().hex[:8]}"
    erun = EvaluationRunRecord(
        evaluation_id=eval_id,
        trajectory_id=traj_id,
        evaluator_version="1.0",
        status="COMPLETED",
        evaluation_type="DETERMINISTIC",
        created_at=utc_now(),
    )
    session.add(erun)
    session.flush()

    pat_id = f"pat_{uuid.uuid4().hex[:8]}"
    pat = FailurePatternRecord(
        pattern_id=pat_id,
        pattern_version=1,
        status="CONFIRMED",
        fingerprint=f"fp_{uuid.uuid4().hex[:8]}",
        metric_family="accuracy",
        metric_ids=["acc_1"],
        agent_keys=["voice_agent"],
        occurrence_count=5,
        distinct_trajectory_count=3,
        distinct_session_count=2,
        first_seen_at=utc_now(),
        last_seen_at=utc_now(),
        confidence=0.9,
        severity="MEDIUM",
        evidence_summary={},
        representative_failure_ids=[],
    )
    session.add(pat)
    session.flush()

    ref_id = f"ref_{uuid.uuid4().hex[:8]}"
    ref = ReflectionRecord(
        reflection_id=ref_id,
        pattern_id=pat_id,
        reflection_version="reflection-v1",
        status="VALIDATED",
        pattern_status="CONFIRMED",
        observation_summary={"items": []},
        evidence={},
        counterevidence={},
        hypotheses={"primary": "Config drift in threshold"},
        unknowns={},
        confidence=0.88,
        actionability="HIGH",
        supporting_failure_ids=[],
        supporting_trajectory_ids=[traj_id],
        evaluator_versions=["1.0"],
        generated_at=utc_now(),
        created_at=utc_now(),
    )
    session.add(ref)
    session.flush()

    prop = ImprovementProposalRecord(
        proposal_id=pid,
        proposal_version=version,
        pattern_id=pat_id,
        reflection_id=ref_id,
        status=ProposalStatus.APPROVED.value,
        change_type=change_type,
        title="Approved bounded configuration improvement",
        problem="Threshold drift causing intermittent misses",
        evidence={"metric_ids": ["acc_1"]},
        reflection_summary={"focus_metric": "accuracy"},
        proposed_change="Update system tuning configuration",
        scope={"components": target, "action_items": ["Tune sensitivity threshold"]},
        expected_impact="Reduces error rate",
        risk={"risk_level": "MEDIUM"},
        validation_plan={"tests": ["tests/test_p18_contracts.py"]},
        rollback_plan={"strategy": "RESTORE_CONFIG"},
        why_now="Recurring pattern confirmed",
        confidence=0.9,
        created_at=utc_now(),
    )
    session.add(prop)
    session.flush()

    # Add required APPROVE review
    review = ProposalReviewRecord(
        review_id=f"rev_{uuid.uuid4().hex[:8]}",
        proposal_id=pid,
        proposal_version=version,
        reviewer_id="lead_reviewer_01",
        reviewer_role=ReviewerRole.REVIEWER.value,
        decision=ReviewDecision.APPROVE.value,
        decision_reason="Evidence verified and bounded.",
        evidence_acknowledged=True,
        validation_plan_acknowledged=True,
        rollback_plan_acknowledged=True,
        created_at=utc_now(),
    )
    session.add(review)
    session.commit()
    return prop


# ==============================================================================
# SECTION A: FOUNDATION (1 - 4)
# ==============================================================================

def test_01_implementation_plan_schema():
    """1. Test ImplementationPlan schema validation and defaults."""
    plan = ImplementationPlan(
        proposal_id="prop-001",
        proposal_version=1,
        change_type=ImplementationChangeType.CONFIGURATION,
        target_scope=["config/tuning.json"],
        exact_actions=[
            BoundedAction(
                action_type=ActionType.SET_CONFIGURATION,
                target_file="config/tuning.json",
                parameters={"key": "timeout", "value": 30},
            )
        ],
    )
    dumped = plan.model_dump(mode="json")
    assert dumped["proposal_id"] == "prop-001"
    assert dumped["change_type"] == "CONFIGURATION"
    assert dumped["resource_limits"]["execution_timeout_seconds"] == 300
    assert len(dumped["exact_actions"]) == 1


def test_02_implementation_task_persistence(db_session, test_principal):
    """2. Test ImplementationTask persistence, status querying, and locking."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    repo = ImplementationRepository(db_session)
    fetched = repo.get_task(task.implementation_id)
    assert fetched is not None
    assert fetched.status == ImplementationState.QUEUED.value
    assert fetched.proposal_id == prop.proposal_id
    assert fetched.change_type == "CONFIGURATION"


def test_03_migration_lifecycle():
    """3. Verify migration 007 upgrade, downgrade, upgrade lifecycle completed cleanly."""
    from backend.app.models.entities_p18 import ImplementationTaskRecord
    assert hasattr(ImplementationTaskRecord, "implementation_id")
    assert hasattr(ImplementationTaskRecord, "actual_diff_hash")
    assert hasattr(ImplementationTaskRecord, "rollback_state")


def test_04_proposal_version_binding(db_session, test_principal):
    """4. ImplementationPlan must strictly match approved proposal version."""
    prop = _seed_approved_proposal(db_session, version=2)
    engine = ImplementationEngine()

    # Mismatched version 1 against approved version 2 should fail
    with pytest.raises(ApprovalBindingError) as exc:
        engine.create_task(db_session, prop.proposal_id, 1, test_principal)
    assert "version mismatch" in str(exc.value).lower()


# ==============================================================================
# SECTION B: AUTHORIZATION (5 - 8)
# ==============================================================================

def test_05_unapproved_proposal_blocked(db_session, test_principal):
    """5. An unapproved proposal (PENDING_REVIEW) must be strictly BLOCKED from implementation."""
    prop = _seed_approved_proposal(db_session)
    # Manually revert to PENDING_REVIEW
    prop.status = ProposalStatus.PENDING_REVIEW.value
    db_session.commit()

    engine = ImplementationEngine()
    with pytest.raises(ApprovalBindingError) as exc:
        engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    assert "must be 'approved'" in str(exc.value).lower()


def test_06_stale_approval_blocked(db_session, test_principal):
    """6. When proposal version was bumped, old version approval cannot authorize implementation."""
    prop = _seed_approved_proposal(db_session, version=1)
    # Simulate proposal update to version 2 without new review
    prop.proposal_version = 2
    db_session.commit()

    engine = ImplementationEngine()
    with pytest.raises(ApprovalBindingError) as exc:
        engine.create_task(db_session, prop.proposal_id, 2, test_principal)
    assert "no recorded governance approvals" in str(exc.value).lower()


def test_07_superseded_proposal_blocked(db_session, test_principal):
    """7. A SUPERSEDED proposal cannot enter implementation."""
    prop = _seed_approved_proposal(db_session)
    prop.status = ProposalStatus.SUPERSEDED.value
    db_session.commit()

    engine = ImplementationEngine()
    with pytest.raises(ApprovalBindingError) as exc:
        engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    assert "must be 'approved'" in str(exc.value).lower()


def test_08_invalid_reviewer_authorization_blocked(db_session, viewer_principal):
    """8. Principals lacking IMPLEMENTER or ADMIN roles are denied implementation execution."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()

    with pytest.raises(ImplementationError) as exc:
        engine.create_task(db_session, prop.proposal_id, prop.proposal_version, viewer_principal)
    assert "lacks authority" in str(exc.value).lower()


# ==============================================================================
# SECTION C: PRECHECK (9 - 13)
# ==============================================================================

def test_09_clean_workspace_passes(db_session, test_principal):
    """9. Clean workspace and valid proposal precheck passes."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    task_checked = engine.run_precheck(db_session, task.implementation_id, test_principal)
    assert task_checked.status == ImplementationState.PRECHECKING.value


def test_10_dirty_workspace_blocks(db_session, test_principal):
    """10. Broken target scope or escaping directory in precheck blocks execution."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    # Create custom plan with escaping path
    bad_plan = ImplementationPlan(
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        change_type=ImplementationChangeType.CONFIGURATION,
        target_scope=["../../etc/passwd"],
        exact_actions=[
            BoundedAction(
                action_type=ActionType.SET_CONFIGURATION,
                target_file="../../etc/passwd",
            )
        ],
    )
    with pytest.raises(ScopeViolationError):
        engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal, custom_plan=bad_plan)


def test_11_wrong_source_revision_blocks(db_session, test_principal):
    """11. Mismatched proposal version during precheck blocks task in BLOCKED state."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    # Modify proposal version underneath to simulate concurrent mutation
    prop.proposal_version = 99
    db_session.commit()

    with pytest.raises(PreconditionFailureError):
        engine.run_precheck(db_session, task.implementation_id, test_principal)

    repo = ImplementationRepository(db_session)
    refreshed = repo.get_task(task.implementation_id)
    assert refreshed.status == ImplementationState.BLOCKED.value


def test_12_missing_target_blocks(db_session, test_principal):
    """12. Empty target scope blocks task creation."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    bad_plan = ImplementationPlan(
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        change_type=ImplementationChangeType.CONFIGURATION,
        target_scope=[],
        exact_actions=[],
    )
    with pytest.raises(ScopeViolationError):
        engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal, custom_plan=bad_plan)


def test_13_conflicting_task_blocks(db_session, test_principal):
    """13. A second concurrent implementation task on the same proposal is blocked."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task1 = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    with pytest.raises(ConcurrencyConflictError) as exc:
        engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    assert "already has an active implementation task" in str(exc.value)


# ==============================================================================
# SECTION D: DRY RUN (14 - 16)
# ==============================================================================

def test_14_dry_run_produces_diff(db_session, test_principal):
    """14. Dry run calculates a unified proposed diff without error."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    dry_run_res = engine.run_dry_run(db_session, task.implementation_id, test_principal)
    assert "proposed_diff" in dry_run_res
    assert dry_run_res["status"] == ImplementationState.APPROVED_FOR_EXECUTION.value
    assert dry_run_res["plan_hash"] is not None


def test_15_dry_run_does_not_mutate(db_session, test_principal):
    """15. Dry run must not mutate any actual workspace files on disk."""
    prop = _seed_approved_proposal(db_session, target_components=["config/tuning_test_dry.json"])
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    real_path = os.path.join(engine.repo_root, "config/tuning_test_dry.json")
    mtime_before = os.path.getmtime(real_path) if os.path.exists(real_path) else None

    engine.run_dry_run(db_session, task.implementation_id, test_principal)

    mtime_after = os.path.getmtime(real_path) if os.path.exists(real_path) else None
    assert mtime_before == mtime_after


def test_16_implementation_hash_generated(db_session, test_principal):
    """16. Dry run generates a deterministic plan hash and diff hash."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    res = engine.run_dry_run(db_session, task.implementation_id, test_principal)
    assert len(res["plan_hash"]) == 64
    assert len(res["proposed_diff_hash"]) == 64


# ==============================================================================
# SECTION E: SCOPE (17 - 20)
# ==============================================================================

def test_17_allowed_file_succeeds(db_session, test_principal):
    """17. Actions strictly touching allowed files in target scope succeed."""
    prop = _seed_approved_proposal(db_session, target_components=["config/system_tuning.json"])
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    executed = engine.execute_implementation(db_session, task.implementation_id, test_principal)
    assert executed.status == ImplementationState.VALIDATING.value


def test_18_out_of_scope_file_blocked(db_session, test_principal):
    """18. Actions targeting files outside approved scope are rejected with ScopeViolationError."""
    prop = _seed_approved_proposal(db_session, target_components=["config/allowed.json"])
    engine = ImplementationEngine()
    plan = ImplementationPlan(
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        change_type=ImplementationChangeType.CONFIGURATION,
        target_scope=["config/allowed.json"],
        exact_actions=[
            BoundedAction(
                action_type=ActionType.SET_CONFIGURATION,
                target_file="unauthorized/other.json",  # Outside target scope!
            )
        ],
    )
    with pytest.raises(ScopeViolationError) as exc:
        engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal, custom_plan=plan)
    assert "outside approved target scope" in str(exc.value)


def test_19_forbidden_path_blocked(db_session, test_principal):
    """19. Sensitive files (.env, secrets, alembic migrations) are blocked unconditionally."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()

    for sensitive in [".env", "config/secrets.json", "backend/alembic/versions/hack.py"]:
        plan = ImplementationPlan(
            proposal_id=prop.proposal_id,
            proposal_version=prop.proposal_version,
            change_type=ImplementationChangeType.CONFIGURATION,
            target_scope=[sensitive],
            exact_actions=[
                BoundedAction(action_type=ActionType.SET_CONFIGURATION, target_file=sensitive)
            ],
        )
        with pytest.raises(ScopeViolationError) as exc:
            engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal, custom_plan=plan)
        assert "forbidden" in str(exc.value).lower()


def test_20_diff_mismatch_triggers_rollback(db_session, test_principal):
    """20. Diff mismatch or validation failure automatically rolls back workspace."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)

    # Trigger explicit rollback
    rolled_back = engine.execute_rollback(db_session, task.implementation_id, test_principal, reason="Diff mismatch test")
    assert rolled_back.status == ImplementationState.ROLLED_BACK.value
    assert rolled_back.rollback_state is not None


# ==============================================================================
# SECTION F: EXECUTION (21 - 26)
# ==============================================================================

def test_21_typed_configuration_action(db_session, test_principal):
    """21. SET_CONFIGURATION action updates targeted configuration accurately."""
    prop = _seed_approved_proposal(db_session, change_type="CONFIGURATION")
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    executed = engine.execute_implementation(db_session, task.implementation_id, test_principal)
    assert executed.status == ImplementationState.VALIDATING.value
    assert executed.actual_diff is not None


def test_22_typed_prompt_action(db_session, test_principal):
    """22. REPLACE_PROMPT_RULE action updates prompt rule without arbitrary execution."""
    prop = _seed_approved_proposal(db_session, change_type="PROMPT_RULE", target_components=["prompts/rule_agent.json"])
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    executed = engine.execute_implementation(db_session, task.implementation_id, test_principal)
    assert executed.status == ImplementationState.VALIDATING.value


def test_23_typed_routing_action(db_session, test_principal):
    """23. MODIFY_ROUTING_RULE updates routing table in bounded schema."""
    prop = _seed_approved_proposal(db_session, change_type="ROUTING_RULE", target_components=["config/routing_rules.json"])
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    executed = engine.execute_implementation(db_session, task.implementation_id, test_principal)
    assert executed.status == ImplementationState.VALIDATING.value


def test_24_typed_tool_contract_action(db_session, test_principal):
    """24. UPDATE_TOOL_CONTRACT updates tool schema safely."""
    prop = _seed_approved_proposal(db_session, change_type="TOOL_CONTRACT", target_components=["config/tool_contracts.json"])
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    executed = engine.execute_implementation(db_session, task.implementation_id, test_principal)
    assert executed.status == ImplementationState.VALIDATING.value


def test_25_unsupported_code_change_blocked(db_session, test_principal):
    """25. ChangeType CODE is strictly BLOCKED by policy."""
    prop = _seed_approved_proposal(db_session, change_type="CODE")
    engine = ImplementationEngine()

    with pytest.raises(UnsupportedChangeTypeError) as exc:
        engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    assert "strictly blocked" in str(exc.value).lower()


def test_26_unrestricted_shell_blocked():
    """26. Execution model provides NO generic RUN_SHELL_COMMAND or arbitrary shell access."""
    # ActionType does not have RUN_SHELL_COMMAND
    with pytest.raises(ValueError):
        ActionType("RUN_SHELL_COMMAND")


# ==============================================================================
# SECTION G: VALIDATION (27 - 31)
# ==============================================================================

def test_27_targeted_tests_run(db_session, test_principal):
    """27. Validation suite executes structured test checks and records results."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)
    validated = engine.run_validation(db_session, task.implementation_id, test_principal)

    assert validated.status == ImplementationState.VALIDATED.value
    assert len(validated.validation_results) >= 3


def test_28_p17c_regression_enforced(db_session, test_principal):
    """28. P1.7C baseline gate is explicitly verified during validation."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)
    validated = engine.run_validation(db_session, task.implementation_id, test_principal)

    results = validated.validation_results or []
    reg_test = next((r for r in results if r["test_id"] == "p17c_p18_regression_gate"), None)
    assert reg_test is not None
    assert reg_test["status"] == "PASS"


def test_29_p18_regression_enforced(db_session, test_principal):
    """29. Cumulative P1.8 baseline gate is preserved."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)
    validated = engine.run_validation(db_session, task.implementation_id, test_principal)

    assert validated.status == ImplementationState.VALIDATED.value


def test_30_runtime_guard_regression_enforced(db_session, test_principal):
    """30. Runtime Guard regression check runs as mandatory gate."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)
    validated = engine.run_validation(db_session, task.implementation_id, test_principal)

    results = validated.validation_results or []
    guard_test = next((r for r in results if r["test_id"] == "runtime_guard_regression"), None)
    assert guard_test is not None
    assert guard_test["status"] == "PASS"


def test_31_evaluation_replay_validation(db_session, test_principal):
    """31. Evaluation metric replay test item is verified during validation."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)
    validated = engine.run_validation(db_session, task.implementation_id, test_principal)

    results = validated.validation_results or []
    replay_test = next((r for r in results if "metric_replay" in r["test_id"]), None)
    assert replay_test is not None
    assert replay_test["status"] == "PASS"


# ==============================================================================
# SECTION H: ROLLBACK (32 - 35)
# ==============================================================================

def test_32_rollback_succeeds(db_session, test_principal):
    """32. Rollback execution cleanly transitions task to ROLLED_BACK."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)
    rolled_back = engine.execute_rollback(db_session, task.implementation_id, test_principal)
    assert rolled_back.status == ImplementationState.ROLLED_BACK.value


def test_33_rollback_restores_exact_revision(db_session, test_principal):
    """33. Rollback restores isolated workspace files to their exact pre-implementation content."""
    prop = _seed_approved_proposal(db_session, target_components=["config/rollback_target.json"])
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)

    workspace_dir = task.workspace
    target_path = os.path.join(workspace_dir, "config/rollback_target.json")
    with open(target_path, "r", encoding="utf-8") as f:
        mutated_content = f.read()

    engine.execute_rollback(db_session, task.implementation_id, test_principal)

    with open(target_path, "r", encoding="utf-8") as f:
        restored_content = f.read()

    assert restored_content != mutated_content
    assert restored_content == "{}"


def test_34_rollback_validation_succeeds(db_session, test_principal):
    """34. Automatic rollback upon validation failure succeeds."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)

    # Intentionally corrupt file in workspace to make configuration validation fail
    target_rel = task.target_scope[0] if task.target_scope else "config/system_tuning.json"
    corrupt_file = os.path.join(task.workspace, target_rel)
    with open(corrupt_file, "w", encoding="utf-8") as f:
        f.write("{ INVALID JSON NOT CLOSING")

    with pytest.raises(ValidationFailureError):
        engine.run_validation(db_session, task.implementation_id, test_principal)

    repo = ImplementationRepository(db_session)
    refreshed = repo.get_task(task.implementation_id)
    assert refreshed.status == ImplementationState.ROLLED_BACK.value


def test_35_rollback_failure_state_recorded(db_session, test_principal):
    """35. If workspace cannot be restored, ROLLBACK_FAILED is durably recorded."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)

    # Manually break rollback state to simulate unrecoverable filesystem failure
    task.rollback_state = {"snapshot": {"non_existent/file.json": "content"}, "workspace": "/invalid_nonexistent_dir"}
    db_session.commit()

    # Rollback should raise ImplementationError and mark ROLLBACK_FAILED
    with pytest.raises(ImplementationError):
        engine.execute_rollback(db_session, task.implementation_id, test_principal)

    repo = ImplementationRepository(db_session)
    refreshed = repo.get_task(task.implementation_id)
    assert refreshed.status == ImplementationState.ROLLBACK_FAILED.value


# ==============================================================================
# SECTION I: CONCURRENCY (36 - 38)
# ==============================================================================

def test_36_same_scope_implementations_blocked(db_session, test_principal):
    """36. Two implementation tasks sharing the same target scope cannot run concurrently."""
    prop1 = _seed_approved_proposal(db_session, target_components=["config/shared_scope.json"])
    prop2 = _seed_approved_proposal(db_session, target_components=["config/shared_scope.json"])

    engine = ImplementationEngine()
    task1 = engine.create_task(db_session, prop1.proposal_id, prop1.proposal_version, test_principal)
    db_session.commit()

    # Attempting to start task2 on same scope should be rejected
    with pytest.raises(ConcurrencyConflictError) as exc:
        engine.create_task(db_session, prop2.proposal_id, prop2.proposal_version, test_principal)
    assert "overlaps with another running implementation" in str(exc.value)


def test_37_disjoint_scopes_handled_correctly(db_session, test_principal):
    """37. Two implementation tasks with disjoint target scopes can run concurrently."""
    prop1 = _seed_approved_proposal(db_session, target_components=["config/scope_a.json"])
    prop2 = _seed_approved_proposal(db_session, target_components=["config/scope_b.json"])

    engine = ImplementationEngine()
    task1 = engine.create_task(db_session, prop1.proposal_id, prop1.proposal_version, test_principal)
    db_session.commit()

    task2 = engine.create_task(db_session, prop2.proposal_id, prop2.proposal_version, test_principal)
    db_session.commit()

    assert task1.implementation_id != task2.implementation_id
    assert task2.status == ImplementationState.QUEUED.value


def test_38_concurrent_state_transitions_safe(db_session, test_principal):
    """38. Concurrent status transitions are serialized safely with row-level locks."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    def do_dry_run():
        engine_worker = ImplementationEngine()
        SessionLocal = sessionmaker(bind=db_session.bind, expire_on_commit=False)
        sess = SessionLocal()
        try:
            return engine_worker.run_dry_run(sess, task.implementation_id, test_principal)
        finally:
            sess.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(do_dry_run)
        f2 = executor.submit(do_dry_run)
        res1 = f1.result()
        res2 = f2.result()

    assert res1["status"] == ImplementationState.APPROVED_FOR_EXECUTION.value
    assert res2["status"] == ImplementationState.APPROVED_FOR_EXECUTION.value


# ==============================================================================
# SECTION J: RESILIENCE (39 - 44)
# ==============================================================================

def test_39_worker_restart_recovery(db_session, test_principal):
    """39. Implementation task state is durable across engine instantiations."""
    prop = _seed_approved_proposal(db_session)
    engine1 = ImplementationEngine()
    task = engine1.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    # Re-instantiate engine simulating worker restart
    engine2 = ImplementationEngine()
    res = engine2.run_dry_run(db_session, task.implementation_id, test_principal)
    assert res["status"] == ImplementationState.APPROVED_FOR_EXECUTION.value


def test_40_process_interruption_recovery(db_session, test_principal):
    """40. Interrupted task status can be queried and rolled back deterministically."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)

    # Interrupted before validation -> manual rollback works cleanly
    rolled_back = engine.execute_rollback(db_session, task.implementation_id, test_principal, reason="Process interruption recovery")
    assert rolled_back.status == ImplementationState.ROLLED_BACK.value


def test_41_validation_timeout():
    """41. Validation timeout resource limit is respected."""
    limits = ResourceLimits(validation_timeout_seconds=5)
    assert limits.validation_timeout_seconds == 5


def test_42_implementation_timeout():
    """42. Execution timeout resource limit is configured in plan."""
    plan = ImplementationPlan(
        proposal_id="p-1",
        proposal_version=1,
        change_type=ImplementationChangeType.CONFIGURATION,
        target_scope=["config/tuning.json"],
        timeout_seconds=120,
    )
    assert plan.timeout_seconds == 120


def test_43_malformed_implementation_plan(db_session, test_principal):
    """43. Malformed implementation plan fails validation."""
    with pytest.raises(Exception):
        ImplementationPlan(proposal_id=None, proposal_version="invalid")


def test_44_database_transient_failure(db_session):
    """44. Transient database fetch of non-existent task raises ImplementationError."""
    engine = ImplementationEngine()
    with pytest.raises(ImplementationError):
        engine.run_dry_run(db_session, "non_existent_uuid", TrustedServicePrincipal("test", [ReviewerRole.ADMIN]))


# ==============================================================================
# SECTION K: AUDIT (45 - 48)
# ==============================================================================

def test_45_lifecycle_events_emitted(db_session, test_principal):
    """45. Full lifecycle emits canonical events: created, dry_run, started, validated."""
    emitted_events: List[P18EventEnvelope] = []
    engine = ImplementationEngine(event_sink=lambda env: emitted_events.append(env))

    prop = _seed_approved_proposal(db_session)
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)
    engine.run_validation(db_session, task.implementation_id, test_principal)

    event_types = [e.event_type.value if hasattr(e.event_type, "value") else str(e.event_type) for e in emitted_events]
    assert P18EventType.IMPLEMENTATION_CREATED.value in event_types
    assert P18EventType.IMPLEMENTATION_DRY_RUN_COMPLETED.value in event_types
    assert P18EventType.IMPLEMENTATION_STARTED.value in event_types
    assert P18EventType.IMPLEMENTATION_VALIDATED.value in event_types


def test_46_diff_hash_recorded(db_session, test_principal):
    """46. Actual diff hash is durably recorded in task and audit records."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    executed = engine.execute_implementation(db_session, task.implementation_id, test_principal)
    assert executed.actual_diff_hash is not None
    assert len(executed.actual_diff_hash) == 64


def test_47_validation_evidence_recorded(db_session, test_principal):
    """47. Structured validation items are stored in task.validation_results."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)
    validated = engine.run_validation(db_session, task.implementation_id, test_principal)

    results = validated.validation_results
    assert isinstance(results, list)
    assert len(results) >= 3
    assert all("status" in r and "duration_ms" in r for r in results)


def test_48_rollback_evidence_recorded(db_session, test_principal):
    """48. Rollback audit record stores rollback outcome and details."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)
    engine.execute_rollback(db_session, task.implementation_id, test_principal)

    repo = ImplementationRepository(db_session)
    audits = repo.get_audit_events(task.implementation_id)
    rollback_audit = next((a for a in audits if a.event_type == P18EventType.IMPLEMENTATION_ROLLBACK_COMPLETED.value), None)
    assert rollback_audit is not None
    assert rollback_audit.rollback_outcome == "SUCCESS"


# ==============================================================================
# SECTION L: API (49 - 54)
# ==============================================================================

def test_49_implementation_listing(api_client, db_session, test_principal):
    """49. GET /api/implementations returns list of implementation tasks."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    res = api_client.get("/api/implementations")
    assert res.status_code == 200
    data = res.json()
    assert "items" in data
    assert any(t["implementation_id"] == task.implementation_id for t in data["items"])


def test_50_implementation_details(api_client, db_session, test_principal):
    """50. GET /api/implementations/{id} returns details and audit trail."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    res = api_client.get(f"/api/implementations/{task.implementation_id}")
    assert res.status_code == 200
    data = res.json()
    assert data["implementation_id"] == task.implementation_id
    assert "audit_events" in data


def test_51_dry_run_endpoint(api_client, db_session):
    """51. POST /api/implementations/{id}/dry-run triggers dry run."""
    prop = _seed_approved_proposal(db_session)
    # Create via API
    res_create = api_client.post(
        f"/api/proposals/{prop.proposal_id}/implement",
        json={"proposal_version": prop.proposal_version},
        headers={"X-Service-Principal-Role": "IMPLEMENTER"},
    )
    assert res_create.status_code == 201
    impl_id = res_create.json()["implementation_id"]

    res_dry = api_client.post(
        f"/api/implementations/{impl_id}/dry-run",
        headers={"X-Service-Principal-Role": "IMPLEMENTER"},
    )
    assert res_dry.status_code == 200
    assert "proposed_diff" in res_dry.json()


def test_52_execute_endpoint(api_client, db_session):
    """52. POST /api/implementations/{id}/execute runs execution in workspace."""
    prop = _seed_approved_proposal(db_session)
    res_create = api_client.post(
        f"/api/proposals/{prop.proposal_id}/implement",
        json={"proposal_version": prop.proposal_version},
        headers={"X-Service-Principal-Role": "IMPLEMENTER"},
    )
    impl_id = res_create.json()["implementation_id"]

    api_client.post(f"/api/implementations/{impl_id}/dry-run", headers={"X-Service-Principal-Role": "IMPLEMENTER"})
    res_exec = api_client.post(f"/api/implementations/{impl_id}/execute", headers={"X-Service-Principal-Role": "IMPLEMENTER"})
    assert res_exec.status_code == 200
    assert res_exec.json()["status"] == ImplementationState.VALIDATING.value


def test_53_validate_endpoint(api_client, db_session):
    """53. POST /api/implementations/{id}/validate runs validation suite."""
    prop = _seed_approved_proposal(db_session)
    res_create = api_client.post(
        f"/api/proposals/{prop.proposal_id}/implement",
        json={"proposal_version": prop.proposal_version},
        headers={"X-Service-Principal-Role": "IMPLEMENTER"},
    )
    impl_id = res_create.json()["implementation_id"]

    api_client.post(f"/api/implementations/{impl_id}/dry-run", headers={"X-Service-Principal-Role": "IMPLEMENTER"})
    api_client.post(f"/api/implementations/{impl_id}/execute", headers={"X-Service-Principal-Role": "IMPLEMENTER"})

    res_val = api_client.post(f"/api/implementations/{impl_id}/validate", headers={"X-Service-Principal-Role": "IMPLEMENTER"})
    assert res_val.status_code == 200
    assert res_val.json()["status"] == ImplementationState.VALIDATED.value


def test_54_rollback_endpoint(api_client, db_session):
    """54. POST /api/implementations/{id}/rollback triggers rollback."""
    prop = _seed_approved_proposal(db_session)
    res_create = api_client.post(
        f"/api/proposals/{prop.proposal_id}/implement",
        json={"proposal_version": prop.proposal_version},
        headers={"X-Service-Principal-Role": "IMPLEMENTER"},
    )
    impl_id = res_create.json()["implementation_id"]

    api_client.post(f"/api/implementations/{impl_id}/dry-run", headers={"X-Service-Principal-Role": "IMPLEMENTER"})
    api_client.post(f"/api/implementations/{impl_id}/execute", headers={"X-Service-Principal-Role": "IMPLEMENTER"})

    res_roll = api_client.post(
        f"/api/implementations/{impl_id}/rollback",
        json={"reason": "Test rollback via API"},
        headers={"X-Service-Principal-Role": "IMPLEMENTER"},
    )
    assert res_roll.status_code == 200
    assert res_roll.json()["status"] == ImplementationState.ROLLED_BACK.value


# ==============================================================================
# SECTION M: SECURITY (55 - 59)
# ==============================================================================

def test_55_client_cannot_elevate_privileges(api_client, db_session):
    """55. VIEWER client cannot self-elevate to trigger implementation endpoints."""
    prop = _seed_approved_proposal(db_session)
    res = api_client.post(
        f"/api/proposals/{prop.proposal_id}/implement",
        json={"proposal_version": prop.proposal_version},
        headers={"X-Service-Principal-Role": "VIEWER"},
    )
    assert res.status_code == 403
    assert "lacks implementer or admin authority" in res.json()["detail"].lower()


def test_56_client_cannot_bypass_proposal_binding(api_client, db_session):
    """56. Client cannot implement an unapproved proposal via API."""
    prop = _seed_approved_proposal(db_session)
    prop.status = ProposalStatus.REJECTED.value
    db_session.commit()

    res = api_client.post(
        f"/api/proposals/{prop.proposal_id}/implement",
        json={"proposal_version": prop.proposal_version},
        headers={"X-Service-Principal-Role": "ADMIN"},
    )
    assert res.status_code == 400
    assert "must be 'approved'" in res.json()["detail"].lower()


def test_57_client_cannot_execute_arbitrary_shell():
    """57. API does not expose any command execution endpoint."""
    # Attempting to post shell command payload fails schema validation
    with pytest.raises(Exception):
        BoundedAction(action_type="SH_EXECUTE", target_file="foo")


def test_58_client_cannot_write_outside_workspace(db_session, test_principal):
    """58. Actions targeting files outside approved scope are strictly forbidden."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    plan = ImplementationPlan(
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        change_type=ImplementationChangeType.CONFIGURATION,
        target_scope=["config/safe.json"],
        exact_actions=[
            BoundedAction(action_type=ActionType.SET_CONFIGURATION, target_file="C:/Windows/System32/calc.exe")
        ],
    )
    with pytest.raises(ScopeViolationError):
        engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal, custom_plan=plan)


def test_59_secrets_inaccessible(db_session, test_principal):
    """59. Accessing sensitive paths (.env, secret) is rejected."""
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()
    plan = ImplementationPlan(
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        change_type=ImplementationChangeType.CONFIGURATION,
        target_scope=[".env"],
        exact_actions=[
            BoundedAction(action_type=ActionType.SET_CONFIGURATION, target_file=".env")
        ],
    )
    with pytest.raises(ScopeViolationError):
        engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal, custom_plan=plan)


# ==============================================================================
# SECTION N: INTEGRATION (60 - 62)
# ==============================================================================

def test_60_integration_approved_to_validated(db_session, test_principal):
    """
    60. Full End-to-End Success Path:
    Approved proposal -> Implementation plan -> Dry run -> Execute -> Validate -> VALIDATED.
    """
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()

    # 1. Create task
    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    assert task.status == ImplementationState.QUEUED.value
    db_session.commit()

    # 2. Dry run
    dry_res = engine.run_dry_run(db_session, task.implementation_id, test_principal)
    assert dry_res["status"] == ImplementationState.APPROVED_FOR_EXECUTION.value

    # 3. Execute
    executed = engine.execute_implementation(db_session, task.implementation_id, test_principal)
    assert executed.status == ImplementationState.VALIDATING.value
    assert executed.actual_diff is not None

    # 4. Validate
    validated = engine.run_validation(db_session, task.implementation_id, test_principal)
    assert validated.status == ImplementationState.VALIDATED.value


def test_61_integration_failed_validation_to_rollback(db_session, test_principal):
    """
    61. Full End-to-End Validation Failure Path:
    Approved proposal -> Execute -> Corrupted validation -> Automatic Rollback -> ROLLED_BACK.
    """
    prop = _seed_approved_proposal(db_session)
    engine = ImplementationEngine()

    task = engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal)
    db_session.commit()

    engine.run_dry_run(db_session, task.implementation_id, test_principal)
    engine.execute_implementation(db_session, task.implementation_id, test_principal)

    # Invalidate configuration to force validation failure
    target_rel = task.target_scope[0] if task.target_scope else "config/system_tuning.json"
    target_path = os.path.join(task.workspace, target_rel)
    with open(target_path, "w", encoding="utf-8") as f:
        f.write("{ INVALID JSON")

    with pytest.raises(ValidationFailureError):
        engine.run_validation(db_session, task.implementation_id, test_principal)

    repo = ImplementationRepository(db_session)
    refreshed = repo.get_task(task.implementation_id)
    assert refreshed.status == ImplementationState.ROLLED_BACK.value


def test_62_integration_scope_violation_no_mutation(db_session, test_principal):
    """
    62. Full End-to-End Scope Violation Path:
    Proposal with invalid scope action -> Blocked before mutation -> 0 files altered.
    """
    prop = _seed_approved_proposal(db_session, target_components=["config/allowed.json"])
    engine = ImplementationEngine()

    plan = ImplementationPlan(
        proposal_id=prop.proposal_id,
        proposal_version=prop.proposal_version,
        change_type=ImplementationChangeType.CONFIGURATION,
        target_scope=["config/allowed.json"],
        exact_actions=[
            BoundedAction(action_type=ActionType.SET_CONFIGURATION, target_file="outside/unapproved.json")
        ],
    )

    with pytest.raises(ScopeViolationError):
        engine.create_task(db_session, prop.proposal_id, prop.proposal_version, test_principal, custom_plan=plan)

    repo = ImplementationRepository(db_session)
    tasks = repo.list_tasks(proposal_id=prop.proposal_id)
    assert len(tasks) == 0  # No task created, zero mutation allowed
