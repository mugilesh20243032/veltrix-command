"""
VELTRIX P1.8 — Phase 1 Shared Contracts Tests
Verifies Pydantic v2 contract validation, serialization, round-trip,
rejection of invalid enums and naive datetimes, and version defaults.
"""

from datetime import datetime, timezone
import pytest
from pydantic import ValidationError

from backend.app.schemas.p18_contracts import (
    AuditEvent,
    ChangeType,
    EvaluationMode,
    EvaluationStatus,
    EvaluationType,
    FailurePattern,
    FailureRecord,
    GuardCheckId,
    GuardCheckResult,
    GuardRepairAction,
    GuardStatus,
    ImplementationTask,
    ImprovementProposal,
    MetricDefinition,
    MetricFamily,
    MetricResult,
    P18EventEnvelope,
    P18EventType,
    P18ToolExecution,
    P18TrajectorySummary,
    PatternStatus,
    ProposalReview,
    ProposalStatus,
    Reflection,
    ReviewDecision,
    RuntimeGuardResult,
    SemanticEvaluationTrigger,
    Severity,
    TaskStatus,
    TrajectoryStatus,
    utc_now,
)


def test_valid_event_envelope_serialization():
    """1. Test valid event envelope creation and serialization."""
    now = utc_now()
    envelope = P18EventEnvelope(
        event_type=P18EventType.REQUEST_RECEIVED,
        session_id="session-123",
        trajectory_id="traj-456",
        turn_id=1,
        agent_key="maya",
        source="voice_pipeline",
        sequence=0,
        payload={"query": "Check GPU status", "device": "cuda"},
        timestamp=now,
    )
    assert envelope.schema_version == 1
    assert envelope.event_type == "request.received"
    data = envelope.model_dump(mode="json")
    assert data["session_id"] == "session-123"
    assert data["sequence"] == 0
    assert data["payload"]["device"] == "cuda"
    assert "timestamp" in data


def test_invalid_event_envelope_rejection():
    """2. Test invalid event envelope rejection (missing required fields, negative sequence)."""
    with pytest.raises(ValidationError):
        # Missing required session_id, trajectory_id, sequence
        P18EventEnvelope(event_type=P18EventType.REQUEST_RECEIVED)

    with pytest.raises(ValidationError):
        # Negative sequence should fail ge=0 constraint
        P18EventEnvelope(
            event_type=P18EventType.REQUEST_RECEIVED,
            session_id="session-123",
            trajectory_id="traj-456",
            sequence=-1,
        )


def test_schema_version_presence():
    """3. Test schema version defaults to 1 across all versioned contracts."""
    envelope = P18EventEnvelope(
        event_type=P18EventType.AGENT_ACTIVATED,
        session_id="s1",
        trajectory_id="t1",
        sequence=1,
    )
    assert envelope.schema_version == 1

    traj = P18TrajectorySummary(
        trajectory_id="t1",
        session_id="s1",
        started_at=utc_now(),
    )
    assert traj.schema_version == 1

    metric_def = MetricDefinition(
        metric_id="M-01",
        family=MetricFamily.GROUNDING,
        evaluator_type=EvaluationType.DETERMINISTIC,
        description="Verify NVML VRAM grounding",
    )
    assert metric_def.schema_version == 1

    pattern = FailurePattern(
        title="Test pattern",
        description="Desc",
        failure_family=MetricFamily.TOOL_USAGE,
        pattern_confidence=0.85,
    )
    assert pattern.schema_version == 1

    reflection = Reflection(
        pattern_id=pattern.pattern_id,
        pattern_confidence=0.8,
        cause_confidence=0.7,
        actionability=0.9,
    )
    assert reflection.schema_version == 1

    proposal = ImprovementProposal(
        title="Update Byte tool prompt",
        change_type=ChangeType.TOOL_BEHAVIOR,
        problem="Timeout on telemetry",
        evidence_summary="Observed in 5 turns",
        proposed_change="Increase timeout to 5s",
        expected_impact="Eliminates tool timeout",
        risk_description="Minimal risk",
        validation_plan="Run benchmark",
        rollback_plan="Revert prompt",
        why_now="Critical stability",
    )
    assert proposal.schema_version == 1


def test_event_type_validation():
    """4. Test all canonical event types are properly recognized and invalid strings fail."""
    assert P18EventType.STT_COMPLETED == "stt.completed"
    assert P18EventType.EVALUATION_COMPLETED == "evaluation.completed"
    assert P18EventType.FAILURE_PATTERN_CREATED == "failure_pattern.created"
    assert P18EventType.PROPOSAL_APPROVED == "proposal.approved"

    with pytest.raises(ValidationError):
        P18EventEnvelope(
            event_type="nonexistent.event.type",
            session_id="s1",
            trajectory_id="t1",
            sequence=1,
        )


def test_evaluation_result_status_validation():
    """5. Test EvaluationStatus, Severity, EvaluationType and Mode enums."""
    assert EvaluationStatus.PASS == "PASS"
    assert EvaluationStatus.FAIL == "FAIL"
    assert EvaluationStatus.NOT_APPLICABLE == "NOT_APPLICABLE"
    assert EvaluationStatus.ERROR == "ERROR"

    assert Severity.CRITICAL == "CRITICAL"
    assert EvaluationType.SEMANTIC == "SEMANTIC"
    assert EvaluationMode.PRODUCTION == "PRODUCTION"
    assert SemanticEvaluationTrigger.GUARD_REPAIR == "GUARD_REPAIR"


def test_metric_result_serialization():
    """6. Test MetricResult creation and JSON serialization."""
    metric = MetricResult(
        metric_id="M-GROUNDING-01",
        metric_version="1.1.0",
        status=EvaluationStatus.PASS,
        severity=Severity.HIGH,
        numeric_value=1.0,
        expected_value="3.47 GB",
        observed_value="3.47 GB",
        evidence_references=["nvml_query_log_123"],
        details={"vram_used": 3470, "vram_total": 4096},
        evaluator_version="1.0.0",
    )
    dumped = metric.model_dump(mode="json")
    assert dumped["status"] == "PASS"
    assert dumped["severity"] == "HIGH"
    assert dumped["numeric_value"] == 1.0
    assert dumped["expected_value"] == "3.47 GB"


def test_guard_result_serialization():
    """7. Test GuardCheckResult and RuntimeGuardResult serialization."""
    check = GuardCheckResult(
        check_id=GuardCheckId.G_R01,
        status=GuardStatus.REPAIR,
        severity=Severity.HIGH,
        evidence="VRAM telemetry mismatch between tool output and prompt claim",
        action=GuardRepairAction.REGENERATE_GROUNDED_RESPONSE,
        details={"tool_vram_gb": 3.47, "claimed_gb": 2.1},
    )
    guard_res = RuntimeGuardResult(
        status=GuardStatus.REPAIR,
        check_results=[check],
        recommended_action=GuardRepairAction.REGENERATE_GROUNDED_RESPONSE,
        repaired_response="You are currently using 3.47 GB out of 4.0 GB.",
    )
    data = guard_res.model_dump(mode="json")
    assert data["status"] == "REPAIR"
    assert len(data["check_results"]) == 1
    assert data["check_results"][0]["check_id"] == "G-R01"
    assert data["check_results"][0]["action"] == "REGENERATE_GROUNDED_RESPONSE"


def test_failure_pattern_serialization():
    """8. Test FailurePattern serialization."""
    fp = FailurePattern(
        title="Repeated NVML tool query failure on cold start",
        description="Driver handles uninitialized before first query",
        status=PatternStatus.CONFIRMED,
        failure_family=MetricFamily.TOOL_USAGE,
        occurrence_count=4,
        affected_agents=["byte"],
        affected_tools=["vram_quantization_analyzer"],
        pattern_confidence=0.92,
        statistics={"fail_rate": 0.12},
    )
    dumped = fp.model_dump(mode="json")
    assert dumped["status"] == "CONFIRMED"
    assert dumped["failure_family"] == "TOOL_USAGE"
    assert dumped["affected_agents"] == ["byte"]
    assert dumped["pattern_confidence"] == 0.92


def test_reflection_serialization():
    """9. Test Reflection model serialization with distinct analytical fields."""
    refl = Reflection(
        pattern_id="pat-001",
        observations=["NVML driver handle throws error code 999 on turn 1"],
        supporting_evidence=["3 log events show pynvml.nvmlInit() uncalled"],
        counterevidence=["Subsequent turns succeed"],
        hypotheses=["First query does not check initialization status before query"],
        unknowns=["Whether permissions vary by Windows sub-process"],
        pattern_confidence=0.95,
        cause_confidence=0.88,
        actionability=0.90,
        recommendation_candidate="Wrap query in lazy nvmlInit check",
    )
    dumped = refl.model_dump(mode="json")
    assert len(dumped["observations"]) == 1
    assert len(dumped["supporting_evidence"]) == 1
    assert len(dumped["counterevidence"]) == 1
    assert dumped["pattern_confidence"] == 0.95
    assert dumped["actionability"] == 0.90


def test_proposal_serialization():
    """10. Test ImprovementProposal serialization."""
    prop = ImprovementProposal(
        pattern_id="pat-001",
        reflection_id="refl-001",
        version=1,
        title="Lazy initialization for NVML queries",
        status=ProposalStatus.DRAFT,
        change_type=ChangeType.TOOL_BEHAVIOR,
        problem="Cold start failure on NVML",
        evidence_summary="4 verified occurrences",
        proposed_change="Add ensure_initialized guard in tool_executor",
        affected_components=["backend/app/tools/tool_executor.py"],
        expected_impact="100% cold start query success",
        risk_level=Severity.LOW,
        risk_description="No regression on existing warm queries",
        validation_plan="Execute test_gpu_routing.py and test_vad_speech_gating.py",
        rollback_plan="Revert commit",
        why_now="Prevents degraded user experience on first voice command",
    )
    dumped = prop.model_dump(mode="json")
    assert dumped["status"] == "DRAFT"
    assert dumped["change_type"] == "TOOL_BEHAVIOR"
    assert dumped["risk_level"] == "LOW"


def test_proposal_review_serialization():
    """11. Test ProposalReview serialization."""
    rev = ProposalReview(
        proposal_id="prop-001",
        proposal_version=1,
        reviewer_id="human_operator_1",
        decision=ReviewDecision.APPROVE,
        reason="Clear evidence and minimal risk mitigation plan",
    )
    dumped = rev.model_dump(mode="json")
    assert dumped["decision"] == "APPROVE"
    assert dumped["reviewer_id"] == "human_operator_1"


def test_implementation_task_serialization():
    """12. Test ImplementationTask serialization."""
    task = ImplementationTask(
        proposal_id="prop-001",
        target_components=["backend/app/tools/tool_executor.py"],
        implementation_owner="engineering_lead",
        status=TaskStatus.IMPLEMENTING,
        branch_ref="feat/p18-lazy-nvml",
        required_tests=["tests/test_gpu_routing.py"],
    )
    dumped = task.model_dump(mode="json")
    assert dumped["status"] == "IMPLEMENTING"
    assert dumped["branch_ref"] == "feat/p18-lazy-nvml"


def test_audit_event_serialization():
    """13. Test AuditEvent serialization."""
    audit = AuditEvent(
        actor_type="User",
        actor_id="admin_01",
        action="APPROVE_PROPOSAL",
        entity_type="ImprovementProposal",
        entity_id="prop-001",
        before_state={"status": "AWAITING_REVIEW"},
        after_state={"status": "APPROVED"},
        reason="Approved after code review",
        request_id="req-987",
    )
    dumped = audit.model_dump(mode="json")
    assert dumped["actor_type"] == "User"
    assert dumped["action"] == "APPROVE_PROPOSAL"
    assert dumped["before_state"]["status"] == "AWAITING_REVIEW"
    assert dumped["after_state"]["status"] == "APPROVED"


def test_round_trip_serialization_deserialization():
    """14. Test JSON round-trip serialization and deserialization."""
    orig_envelope = P18EventEnvelope(
        event_type=P18EventType.TRAJECTORY_COMPLETED,
        session_id="sess-roundtrip",
        trajectory_id="traj-roundtrip",
        turn_id=3,
        agent_key="byte",
        source="runtime",
        sequence=14,
        payload={"metrics": {"total_ms": 124.5}},
    )
    json_str = orig_envelope.model_dump_json()
    reconstructed = P18EventEnvelope.model_validate_json(json_str)

    assert reconstructed.event_id == orig_envelope.event_id
    assert reconstructed.event_type == orig_envelope.event_type
    assert reconstructed.session_id == orig_envelope.session_id
    assert reconstructed.trajectory_id == orig_envelope.trajectory_id
    assert reconstructed.turn_id == orig_envelope.turn_id
    assert reconstructed.sequence == orig_envelope.sequence
    assert reconstructed.payload == orig_envelope.payload
    assert reconstructed.timestamp.tzinfo is not None

    # Test TrajectorySummary round-trip
    summary = P18TrajectorySummary(
        trajectory_id="traj-1",
        session_id="sess-1",
        turn_id=1,
        status=TrajectoryStatus.COMPLETED,
        started_at=utc_now(),
        raw_input="check gpu",
        normalized_input="check GPU",
        interpreted_request="Inspect GPU VRAM and telemetry",
        intent="GPU_STATUS",
        initial_agent_key="maya",
        final_agent_key="byte",
        response="Byte here. GPU is running smoothly.",
        guard_status=GuardStatus.PASS,
        guard_repair_count=0,
    )
    summary_json = summary.model_dump_json()
    reconstructed_summary = P18TrajectorySummary.model_validate_json(summary_json)
    assert reconstructed_summary.trajectory_id == "traj-1"
    assert reconstructed_summary.final_agent_key == "byte"
    assert reconstructed_summary.guard_status == GuardStatus.PASS


def test_invalid_enum_and_naive_datetime_rejection():
    """15. Test that invalid enum values and timezone-naive datetimes are rejected."""
    # Invalid Enum
    with pytest.raises(ValidationError):
        MetricResult(
            metric_id="M1",
            status="INVALID_STATUS",  # Not in EvaluationStatus
            severity=Severity.INFO,
        )

    with pytest.raises(ValidationError):
        ImprovementProposal(
            title="Invalid",
            status="UNKNOWN_STATUS",  # Not in ProposalStatus
            change_type=ChangeType.OTHER,
            problem="",
            evidence_summary="",
            proposed_change="",
            expected_impact="",
            risk_description="",
            validation_plan="",
            rollback_plan="",
            why_now="",
        )

    # Timezone-naive datetime rejection
    naive_dt = datetime(2026, 9, 28, 12, 0, 0)  # tzinfo=None
    with pytest.raises(ValidationError, match="Datetime must be timezone-aware"):
        P18EventEnvelope(
            event_type=P18EventType.REQUEST_RECEIVED,
            session_id="s1",
            trajectory_id="t1",
            sequence=0,
            timestamp=naive_dt,
        )
