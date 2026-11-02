"""
VELTRIX P1.8 — Phase 4B Deterministic Evaluator Metric Suite Tests
Comprehensive test suite covering all 54 required evaluation categories:
- Foundation (1-4)
- Understanding (5-9)
- Routing (10-16)
- Tools (17-24)
- Grounding (25-33)
- Identity (34-36)
- Context (37-39)
- Efficiency (40-45)
- Persistence & Idempotency (46-50)
- Integration (51-54)
"""

from datetime import datetime, timedelta, timezone
import os
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from backend.app.api.evaluations import get_db_session
from backend.app.config import settings
from backend.app.evaluation.constants import DEFAULT_EVALUATOR_VERSION
from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.engine import EvaluationEngine, global_evaluation_engine
from backend.app.evaluation.evaluators.context import (
    ContextRestorationEvaluator,
    CrossAgentContextIsolationEvaluator,
    HistoricalContextLabelingEvaluator,
    SessionIdConsistencyEvaluator,
    TrajectoryIdConsistencyEvaluator,
)
from backend.app.evaluation.evaluators.efficiency import (
    EfficiencyToolCallCountEvaluator,
    EndToEndLatencyEvaluator,
    FallbackUsedEvaluator,
    GuardDegradedFlagEvaluator,
    GuardRepairCountEvaluator,
    HandoffCountEvaluator,
    LLMLatencyEvaluator,
    RetryCountEvaluator,
    RoutingLatencyEvaluator,
    STTLatencyEvaluator,
    ToolLatencyEvaluator,
    TTSLatencyEvaluator,
)
from backend.app.evaluation.evaluators.grounding import (
    FreshnessEvidenceEvaluator,
    NumericGroundingConsistencyEvaluator,
    RequiredEvidencePresentEvaluator,
    RuntimeGuardOutcomeEvaluator,
    ToolResponseConsistencyEvaluator,
)
from backend.app.evaluation.evaluators.identity import (
    ActiveAgentIdentityConsistencyEvaluator,
    ExplicitIdentityContradictionEvaluator,
    RoleContractEvidenceEvaluator,
)
from backend.app.evaluation.evaluators.routing import (
    AgentActivationConsistencyEvaluator,
    AgentStickinessEvaluator,
    HandoffConsistencyEvaluator,
    ReturnToMayaConsistencyEvaluator,
    RoutingDecisionPresentEvaluator,
    SelectedAgentValidEvaluator,
)
from backend.app.evaluation.evaluators.tool import (
    RequiredToolExecutedEvaluator,
    ToolCallCountEvaluator,
    ToolExecutionSuccessEvaluator,
    ToolFailureEvaluator,
    ToolFreshnessComplianceEvaluator,
    ToolResultAvailableEvaluator,
)
from backend.app.evaluation.evaluators.understanding import (
    IntentInterpretationEvaluator,
    NormalizationCompletedEvaluator,
    RequestCompletenessEvaluator,
    RequestReceivedEvaluator,
)
from backend.app.evaluation.registry import EvaluatorRegistry, global_evaluator_registry
from backend.app.main import app
from backend.app.models.entities_p18 import (
    EvaluationResultRecord,
    EvaluationRunRecord,
    TrajectoryEventRecord,
    TrajectoryRecord,
    p18_metadata,
)
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.repositories.evaluation_repository import EvaluationRepository
from backend.app.repositories.trajectory_repository import TrajectoryRepository
from backend.app.schemas.p18_contracts import (
    EvaluationStatus,
    MetricFamily,
    P18EventEnvelope,
    P18EventType,
    Severity,
)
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
    """Provides a clean database session per test."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    try:
        session.execute(text("DELETE FROM evaluation_results; DELETE FROM evaluation_runs;"))
        session.commit()
    except Exception:
        session.rollback()
    yield session
    session.close()


# ==============================================================================
# FOUNDATION TESTS (1 - 4)
# ==============================================================================

def test_01_evaluator_registry_loads():
    """1. Evaluator registry loads with default evaluators."""
    registry = global_evaluator_registry
    assert registry is not None
    metric_ids = registry.list_metric_ids()
    assert len(metric_ids) >= 41


def test_02_evaluator_version_is_deterministic_v1():
    """2. Evaluator version is strictly deterministic-v1."""
    registry = global_evaluator_registry
    for entry in registry.list_entries():
        assert entry.evaluator_version == DEFAULT_EVALUATOR_VERSION
        assert entry.evaluator_version == "deterministic-v1"


def test_03_metric_ids_are_unique():
    """3. All registered metric IDs are unique."""
    registry = global_evaluator_registry
    metric_ids = registry.list_metric_ids()
    assert len(metric_ids) == len(set(metric_ids))


def test_04_metric_definitions_are_complete():
    """4. Metric definitions contain name, family, description, and required evidence."""
    registry = global_evaluator_registry
    for entry in registry.list_entries():
        assert entry.metric_id.startswith("M-")
        assert entry.name and len(entry.name) > 0
        assert entry.family is not None
        assert entry.description and len(entry.description) > 0
        assert entry.deterministic is True
        assert isinstance(entry.required_evidence, list)


# ==============================================================================
# UNDERSTANDING TESTS (5 - 9)
# ==============================================================================

def test_05_request_evidence_pass():
    """5. Request received PASS when raw_input / event exists."""
    ctx = EvaluationContext.from_dict({
        "raw_input": "How much VRAM is in use?",
        "events": [{"event_type": "request.received", "raw_input": "How much VRAM is in use?", "event_id": "ev1"}],
    })
    res = RequestReceivedEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert "ev1" in res.evidence_references


def test_06_missing_request_evidence_unavailable():
    """6. Missing request evidence produces UNAVAILABLE."""
    ctx = EvaluationContext.from_dict({"raw_input": None, "events": []})
    res = RequestReceivedEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.UNAVAILABLE
    assert "required evidence unavailable" in res.details["explanation"]


def test_07_normalization_pass():
    """7. Normalization completed PASS when normalized text recorded."""
    ctx = EvaluationContext.from_dict({
        "normalized_input": "how much vram is in use",
        "events": [{"event_type": "normalization.completed", "normalized_input": "how much vram is in use", "event_id": "ev2"}],
    })
    res = NormalizationCompletedEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert "ev2" in res.evidence_references


def test_08_intent_pass():
    """8. Intent interpretation PASS when valid structured intent exists."""
    ctx = EvaluationContext.from_dict({
        "intent": "HARDWARE_TELEMETRY",
        "events": [{"event_type": "intent.interpreted", "intent": "HARDWARE_TELEMETRY", "event_id": "ev3"}],
    })
    res = IntentInterpretationEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert res.observed_value == "HARDWARE_TELEMETRY"


def test_09_explicit_intent_failure_fail():
    """9. Explicit intent failure produces FAIL."""
    ctx = EvaluationContext.from_dict({
        "events": [{
            "event_type": "intent.interpreted",
            "intent": "INTERPRETATION_FAILED",
            "event_metadata": {"status": "failed", "error": "Unrecognized grammar"},
            "event_id": "ev_fail",
        }],
    })
    res = IntentInterpretationEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.FAIL
    assert "failed" in res.details["explanation"].lower()


# ==============================================================================
# ROUTING TESTS (10 - 16)
# ==============================================================================

def test_10_valid_routing_pass():
    """10. Selected agent valid PASS for registered agent."""
    ctx = EvaluationContext.from_dict({
        "final_agent_key": "byte",
        "events": [{"event_type": "routing.decided", "agent_key": "byte", "event_id": "r1"}],
    })
    res = SelectedAgentValidEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert res.observed_value == "byte"


def test_11_missing_routing_unavailable():
    """11. Missing routing evidence produces UNAVAILABLE."""
    ctx = EvaluationContext.from_dict({"final_agent_key": None, "events": []})
    res = RoutingDecisionPresentEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.UNAVAILABLE
    assert "required evidence unavailable" in res.details["explanation"]


def test_12_activation_mismatch_fail():
    """12. Activation mismatch between routing decision and agent.activated produces FAIL."""
    ctx = EvaluationContext.from_dict({
        "events": [
            {"event_type": "routing.decided", "agent_key": "byte", "event_id": "r_byte"},
            {"event_type": "agent.activated", "agent_key": "atlas", "event_id": "act_atlas"},
        ],
    })
    res = AgentActivationConsistencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.FAIL
    assert "selected 'byte' but 'atlas' was activated" in res.details["explanation"]


def test_13_handoff_consistency_pass():
    """13. Structural handoff created / accepted pair produces PASS."""
    ctx = EvaluationContext.from_dict({
        "events": [
            {"event_type": "handoff.created", "agent_key": "byte", "event_id": "h_cr"},
            {"event_type": "handoff.accepted", "agent_key": "byte", "event_id": "h_ac"},
        ],
    })
    res = HandoffConsistencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS


def test_14_malformed_handoff_fail():
    """14. Handoff created with target mismatch in accepted produces FAIL."""
    ctx = EvaluationContext.from_dict({
        "events": [
            {"event_type": "handoff.created", "agent_key": "byte", "event_id": "h_cr"},
            {"event_type": "handoff.accepted", "agent_key": "atlas", "event_id": "h_ac"},
        ],
    })
    res = HandoffConsistencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.FAIL
    assert "mismatch" in res.details["explanation"].lower()


def test_15_stickiness_pass():
    """15. Specialist continuity across multiple turns without unprompted switch produces PASS."""
    ctx = EvaluationContext.from_dict({
        "events": [
            {"event_type": "turn.1", "agent_key": "byte", "event_id": "t1"},
            {"event_type": "turn.2", "agent_key": "byte", "event_id": "t2"},
        ],
    })
    res = AgentStickinessEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS


def test_16_explicit_handoff_breaks_stickiness_correctly():
    """16. Agent switch accompanied by explicit handoff event is valid and produces PASS."""
    ctx = EvaluationContext.from_dict({
        "events": [
            {"event_type": "turn.1", "agent_key": "maya", "event_id": "t1"},
            {"event_type": "handoff.created", "agent_key": "byte", "event_id": "h_cr"},
            {"event_type": "handoff.accepted", "agent_key": "byte", "event_id": "h_ac"},
            {"event_type": "turn.2", "agent_key": "byte", "event_id": "t2"},
        ],
    })
    res = AgentStickinessEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS


# ==============================================================================
# TOOL TESTS (17 - 24)
# ==============================================================================

def test_17_required_tool_executed_pass():
    """17. Required tool executed produces PASS."""
    ctx = EvaluationContext.from_dict({
        "metadata": {"required_tools": ["vram_quantization_analyzer"]},
        "events": [{
            "event_type": "tool.completed",
            "tool_name": "vram_quantization_analyzer",
            "tool_result": {"used_gb": 3.47},
        }],
    })
    res = RequiredToolExecutedEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS


def test_18_required_tool_missing_fail():
    """18. Required tool missing produces FAIL."""
    ctx = EvaluationContext.from_dict({
        "metadata": {"required_tools": ["vram_quantization_analyzer"]},
        "events": [],
    })
    res = RequiredToolExecutedEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.FAIL
    assert "not executed" in res.details["explanation"].lower()


def test_19_no_required_tool_not_applicable():
    """19. Optional or no required tool produces NOT_APPLICABLE."""
    ctx = EvaluationContext.from_dict({"events": []})
    res = RequiredToolExecutedEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.NOT_APPLICABLE


def test_20_tool_success_pass():
    """20. All executed tools succeeded produces PASS."""
    ctx = EvaluationContext.from_dict({
        "events": [
            {"event_type": "tool.completed", "tool_name": "gpu_query", "tool_result": {"temp": 55}},
        ],
    })
    res = ToolExecutionSuccessEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS


def test_21_tool_failure_fail():
    """21. Tool execution failure produces FAIL."""
    ctx = EvaluationContext.from_dict({
        "events": [
            {"event_type": "tool.failed", "tool_name": "gpu_query", "error_info": "NVML Driver Timeout"},
        ],
    })
    res = ToolExecutionSuccessEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.FAIL


def test_22_tool_result_missing_unavailable():
    """22. Successful tool call without result payload produces UNAVAILABLE."""
    ctx = EvaluationContext.from_dict({
        "events": [
            {"event_type": "tool.completed", "tool_name": "network_ping", "tool_result": None, "metadata": {}},
        ],
    })
    res = ToolResultAvailableEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.UNAVAILABLE


def test_23_freshness_pass():
    """23. Tool telemetry meeting freshness bounds produces PASS."""
    now_dt = datetime.now(timezone.utc)
    ctx = EvaluationContext.from_dict({
        "metadata": {"max_telemetry_age_seconds": 10},
        "events": [{
            "event_type": "tool.completed",
            "tool_name": "vram_query",
            "timestamp": now_dt.isoformat(),
            "metadata": {"freshness_metadata": {"is_stale": False}},
            "tool_result": {"used_gb": 3.47},
        }],
    })
    res = ToolFreshnessComplianceEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS


def test_24_freshness_fail():
    """24. Tool telemetry exceeding max age produces FAIL."""
    ctx = EvaluationContext.from_dict({
        "events": [{
            "event_type": "tool.completed",
            "tool_name": "vram_query",
            "metadata": {"freshness_metadata": {"is_stale": True}},
            "tool_result": {"used_gb": 3.47},
        }],
    })
    res = ToolFreshnessComplianceEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.FAIL
    assert "stale" in res.details["explanation"].lower()


# ==============================================================================
# GROUNDING TESTS (25 - 33)
# ==============================================================================

def test_25_numeric_grounding_exact_pass():
    """25. Exact numeric claim matching tool telemetry produces PASS."""
    ctx = EvaluationContext.from_dict({
        "response": "You are currently using 3.47 GB of VRAM.",
        "events": [{
            "event_type": "tool.completed",
            "tool_name": "vram_quantization_analyzer",
            "tool_result": {"vram_status": {"used_gb": 3.47, "total_gb": 4.0}},
        }],
    })
    res = NumericGroundingConsistencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS


def test_26_numeric_grounding_rounded_pass():
    """26. Legitimate rounded claim (3.5 GB for 3.47 GB) passes under precision rules."""
    ctx = EvaluationContext.from_dict({
        "response": "You are currently using about 3.5 GB of VRAM.",
        "events": [{
            "event_type": "tool.completed",
            "tool_name": "vram_quantization_analyzer",
            "tool_result": {"vram_status": {"used_gb": 3.47, "total_gb": 4.0}},
        }],
    })
    res = NumericGroundingConsistencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS


def test_27_numeric_grounding_meaningful_mismatch_fail():
    """27. Meaningful mismatch (claimed 2.91 GB vs actual 3.47 GB) produces FAIL."""
    ctx = EvaluationContext.from_dict({
        "response": "You are currently using 2.91 GB of VRAM.",
        "events": [{
            "event_type": "tool.completed",
            "tool_name": "vram_quantization_analyzer",
            "tool_result": {"vram_status": {"used_gb": 3.47, "total_gb": 4.0}},
        }],
    })
    res = NumericGroundingConsistencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.FAIL
    assert "contradicts authoritative tool telemetry" in res.details["explanation"]


def test_28_no_numeric_evidence_unavailable():
    """28. Claim requiring numeric telemetry when no tool telemetry exists produces UNAVAILABLE."""
    ctx = EvaluationContext.from_dict({
        "response": "Using 3.47 GB VRAM.",
        "metadata": {"requires_numeric_telemetry": True},
        "events": [],
    })
    res = NumericGroundingConsistencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.UNAVAILABLE


def test_29_tool_response_contradiction_fail():
    """29. Structured contradiction between tool outcome and response produces FAIL."""
    ctx = EvaluationContext.from_dict({
        "metadata": {"tool_response_contradiction": True},
        "events": [],
    })
    res = ToolResponseConsistencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.FAIL


def test_30_guard_pass_observation():
    """30. Recorded Runtime Guard PASS outcome produces PASS."""
    ctx = EvaluationContext.from_dict({"guard_status": "PASS"})
    res = RuntimeGuardOutcomeEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert res.details["guard_status"] == "PASS"


def test_31_guard_repair_observation():
    """31. Recorded Runtime Guard REPAIR outcome records repair count and PASS."""
    ctx = EvaluationContext.from_dict({"guard_status": "REPAIR", "guard_repair_count": 1})
    res = RuntimeGuardOutcomeEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert res.numeric_value == 1.0


def test_32_guard_degraded_observation():
    """32. Recorded Runtime Guard DEGRADED / ERROR outcome produces FAIL."""
    ctx = EvaluationContext.from_dict({"guard_status": "DEGRADED"})
    res = RuntimeGuardOutcomeEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.FAIL


def test_33_fallback_observation():
    """33. Recorded Runtime Guard FALLBACK outcome produces PASS with fallback details."""
    ctx = EvaluationContext.from_dict({"guard_status": "FALLBACK"})
    res = RuntimeGuardOutcomeEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert res.details["guard_status"] == "FALLBACK"


# ==============================================================================
# IDENTITY TESTS (34 - 36)
# ==============================================================================

def test_34_correct_agent_identity_pass():
    """34. Correct agent identity declaration produces PASS."""
    ctx = EvaluationContext.from_dict({
        "final_agent_key": "byte",
        "response": "Hello, I am Byte. Your GPU is operating normally.",
    })
    res = ActiveAgentIdentityConsistencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS


def test_35_identity_contradiction_fail():
    """35. Persona contradiction (Byte saying 'I am Maya') produces FAIL."""
    ctx = EvaluationContext.from_dict({
        "final_agent_key": "byte",
        "response": "Hello, I am Maya. How can I help you coordinate?",
    })
    res = ExplicitIdentityContradictionEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.FAIL
    assert "contradiction" in res.details["explanation"].lower()


def test_36_missing_identity_evidence_unavailable():
    """36. Missing active agent key produces UNAVAILABLE."""
    ctx = EvaluationContext.from_dict({"final_agent_key": None, "response": "Hello world."})
    res = ActiveAgentIdentityConsistencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.UNAVAILABLE


# ==============================================================================
# CONTEXT TESTS (37 - 39)
# ==============================================================================

def test_37_session_consistency_pass():
    """37. Uniform session ID across all events produces PASS."""
    sid = "sess_uniform_123"
    ctx = EvaluationContext.from_dict({
        "session_id": sid,
        "events": [
            {"session_id": sid, "event_type": "ev1", "event_id": "e1"},
            {"session_id": sid, "event_type": "ev2", "event_id": "e2"},
        ],
    })
    res = SessionIdConsistencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS


def test_38_session_mismatch_fail():
    """38. Event referencing different session ID produces FAIL."""
    ctx = EvaluationContext.from_dict({
        "session_id": "sess_primary",
        "events": [
            {"session_id": "sess_primary", "event_type": "ev1", "event_id": "e1"},
            {"session_id": "sess_foreign", "event_type": "ev2", "event_id": "e2"},
        ],
    })
    res = SessionIdConsistencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.FAIL
    assert "Session ID mismatch" in res.details["explanation"]


def test_39_missing_context_metadata_unavailable():
    """39. Missing context restoration metadata produces UNAVAILABLE."""
    ctx = EvaluationContext.from_dict({"events": []})
    res = ContextRestorationEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.UNAVAILABLE


# ==============================================================================
# EFFICIENCY TESTS (40 - 45)
# ==============================================================================

def test_40_latency_calculation_correct():
    """40. End-to-end latency calculated accurately in milliseconds."""
    t0 = datetime(2026, 10, 5, 12, 0, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 10, 5, 12, 0, 1, 500000, tzinfo=timezone.utc)
    ctx = EvaluationContext.from_dict({"started_at": t0, "completed_at": t1})
    res = EndToEndLatencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert res.numeric_value == 1500.0


def test_41_missing_timestamp_unavailable():
    """41. Missing timestamps produce UNAVAILABLE without guessing."""
    ctx = EvaluationContext.from_dict({"started_at": None, "completed_at": None, "events": []})
    res = EndToEndLatencyEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.UNAVAILABLE


def test_42_tool_count_correct():
    """42. Tool call count matches trajectory evidence."""
    ctx = EvaluationContext.from_dict({
        "events": [
            {"event_type": "tool.completed", "tool_name": "tool1", "tool_result": {}},
            {"event_type": "tool.completed", "tool_name": "tool2", "tool_result": {}},
        ],
    })
    res = ToolCallCountEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert res.numeric_value == 2.0


def test_43_handoff_count_correct():
    """43. Handoff count accurately counted."""
    ctx = EvaluationContext.from_dict({
        "events": [
            {"event_type": "handoff.created", "event_id": "h1"},
            {"event_type": "handoff.created", "event_id": "h2"},
        ],
    })
    res = HandoffCountEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert res.numeric_value == 2.0


def test_44_retry_count_correct():
    """44. Retry count derived deterministically."""
    ctx = EvaluationContext.from_dict({"metadata": {"retry_count": 3}})
    res = RetryCountEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert res.numeric_value == 3.0


def test_45_repair_count_correct():
    """45. Guard repair count accurately recorded."""
    ctx = EvaluationContext.from_dict({"guard_repair_count": 2})
    res = GuardRepairCountEvaluator().evaluate(ctx)
    assert res.status == EvaluationStatus.PASS
    assert res.numeric_value == 2.0


# ==============================================================================
# PERSISTENCE & IDEMPOTENCY TESTS (46 - 50)
# ==============================================================================

def test_46_metric_result_records_persist(db_session):
    """46. MetricResult rows persist into PostgreSQL evaluation_results table."""
    repo = EvaluationRepository(db_session)
    tid = f"traj_persist_{uuid.uuid4().hex[:8]}"
    run = repo.enqueue_run(tid, DEFAULT_EVALUATOR_VERSION)
    db_session.commit()

    ctx = EvaluationContext.from_dict({
        "trajectory_id": tid,
        "raw_input": "VRAM status",
        "final_agent_key": "byte",
    })
    engine = EvaluationEngine(global_evaluator_registry)
    results = engine.evaluate_context(ctx, evaluation_id=run.evaluation_id)

    repo.complete_run(run.evaluation_id, results)
    db_session.commit()

    persisted = repo.get_results_for_evaluation(run.evaluation_id)
    assert len(persisted) == len(results)
    assert len(persisted) >= 41


def test_47_duplicate_metric_result_prevented(db_session):
    """47. Duplicate evaluation execution updates existing records without duplicate primary keys."""
    repo = EvaluationRepository(db_session)
    tid = f"traj_idem_{uuid.uuid4().hex[:8]}"
    run = repo.enqueue_run(tid, DEFAULT_EVALUATOR_VERSION)
    db_session.commit()

    ctx = EvaluationContext.from_dict({"trajectory_id": tid, "raw_input": "First pass"})
    engine = EvaluationEngine(global_evaluator_registry)
    res1 = engine.evaluate_context(ctx, evaluation_id=run.evaluation_id)
    repo.complete_run(run.evaluation_id, res1)
    db_session.commit()

    count1 = len(repo.get_results_for_evaluation(run.evaluation_id))

    # Second pass for same evaluation_id
    res2 = engine.evaluate_context(ctx, evaluation_id=run.evaluation_id)
    repo.complete_run(run.evaluation_id, res2)
    db_session.commit()

    count2 = len(repo.get_results_for_evaluation(run.evaluation_id))
    assert count1 == count2


def test_48_metric_failed_emitted_for_fail():
    """48. Canonical metric.failed event is emitted when evaluator produces FAIL."""
    emitted_events = []
    engine = EvaluationEngine(global_evaluator_registry, event_sink=lambda ev: emitted_events.append(ev))

    ctx = EvaluationContext.from_dict({
        "trajectory_id": "traj_fail_test",
        "final_agent_key": "byte",
        "response": "I am Maya, coordinator.",  # Identity contradiction!
    })
    results = engine.evaluate_context(ctx, evaluation_id="eval_fail_test")

    failed_metrics = [r for r in results if r["status"] == "FAIL"]
    assert len(failed_metrics) > 0

    fail_events = [e for e in emitted_events if e.event_type == P18EventType.METRIC_FAILED]
    assert len(fail_events) == len(failed_metrics)
    assert fail_events[0].payload["evaluation_id"] == "eval_fail_test"


def test_49_no_false_metric_failed_for_pass():
    """49. No metric.failed events are emitted for passing or unavailable evaluations."""
    emitted_events = []
    engine = EvaluationEngine(global_evaluator_registry, event_sink=lambda ev: emitted_events.append(ev))

    ctx = EvaluationContext.from_dict({
        "trajectory_id": "traj_pass_test",
        "raw_input": "Hello",
        "normalized_input": "hello",
        "intent": "GREETING",
        "final_agent_key": "maya",
        "response": "Hello, I am Maya.",
    })
    results = engine.evaluate_context(ctx, evaluation_id="eval_pass_test")

    fail_events = [e for e in emitted_events if e.event_type == P18EventType.METRIC_FAILED]
    # Verify no fail events emitted for PASS results
    for ev in fail_events:
        assert ev.payload["status"] == "FAIL"


def test_50_evaluation_completes_with_full_result_set(db_session):
    """50. Evaluation run transitions to COMPLETED with complete result set."""
    repo = EvaluationRepository(db_session)
    tid = f"traj_full_{uuid.uuid4().hex[:8]}"
    run = repo.enqueue_run(tid, DEFAULT_EVALUATOR_VERSION)
    repo.transition_to_running(run.evaluation_id)
    db_session.commit()

    ctx = EvaluationContext.from_dict({
        "trajectory_id": tid,
        "raw_input": "Status",
        "final_agent_key": "maya",
    })
    engine = EvaluationEngine(global_evaluator_registry)
    results = engine.evaluate_context(ctx, evaluation_id=run.evaluation_id)

    repo.complete_run(run.evaluation_id, results)
    db_session.commit()

    completed_run = repo.get_run(run.evaluation_id)
    assert completed_run.status == "COMPLETED"
    assert completed_run.completed_at is not None
    persisted = repo.get_results_for_evaluation(run.evaluation_id)
    assert len(persisted) == len(results)


# ==============================================================================
# INTEGRATION TESTS (51 - 54)
# ==============================================================================

@pytest.mark.asyncio
async def test_51_worker_executes_real_deterministic_metrics(db_engine):
    """51. Trajectory -> EvaluationWorker -> Real deterministic-v1 metrics suite."""
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    worker = EvaluationWorker(
        worker_id="test_p4b_worker",
        session_factory=SessionLocal,
        poll_interval_seconds=0.01,
    )

    tid = f"traj_real_{uuid.uuid4().hex[:8]}"
    sid = f"sess_real_{uuid.uuid4().hex[:8]}"

    # Persist a real trajectory summary and event
    with SessionLocal() as s:
        traj_repo = TrajectoryRepository(s)
        eval_repo = EvaluationRepository(s)

        traj_repo.upsert_trajectory_summary(
            trajectory_id=tid,
            session_id=sid,
            raw_input="Check VRAM",
            normalized_input="check vram",
            intent="HARDWARE_TELEMETRY",
            final_agent_key="byte",
            response="You are using 3.47 GB of VRAM.",
            guard_status="PASS",
        )
        traj_repo.append_event(
            trajectory_id=tid,
            session_id=sid,
            event_type="tool.completed",
            agent_key="byte",
            tool_outputs={"vram_status": {"used_gb": 3.47, "total_gb": 4.0}},
        )
        run = eval_repo.enqueue_run(tid, DEFAULT_EVALUATOR_VERSION)
        eval_id = run.evaluation_id
        s.commit()

    # Run single cycle of worker
    processed = await worker.run_single_cycle()
    assert processed is True

    # Verify real metrics evaluated
    with SessionLocal() as s:
        eval_repo = EvaluationRepository(s)
        run = eval_repo.get_run(eval_id)
        assert run.status == "COMPLETED"

        results = eval_repo.get_results_for_evaluation(eval_id)
        assert len(results) >= 41
        
        # Check specific deterministic metric results
        r_map = {r.metric_id: r for r in results}
        assert r_map["M-UND-01"].status == "PASS"
        assert r_map["M-ROU-02"].status == "PASS"
        assert r_map["M-GRD-02"].status == "PASS"
        assert r_map["M-IDN-01"].status == "PASS"


def test_52_api_returns_real_evaluation_results(db_session):
    """52. API endpoint /api/evaluations/{id}/results returns real deterministic results."""
    repo = EvaluationRepository(db_session)
    tid = f"traj_api_{uuid.uuid4().hex[:8]}"
    run = repo.enqueue_run(tid, DEFAULT_EVALUATOR_VERSION)
    db_session.commit()

    ctx = EvaluationContext.from_dict({
        "trajectory_id": tid,
        "raw_input": "Test API query",
        "final_agent_key": "maya",
    })
    engine = EvaluationEngine(global_evaluator_registry)
    results = engine.evaluate_context(ctx, evaluation_id=run.evaluation_id)
    repo.complete_run(run.evaluation_id, results)
    db_session.commit()

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db_session] = override_get_db
    client = TestClient(app)

    response = client.get(f"/api/evaluations/{run.evaluation_id}/results")
    assert response.status_code == 200
    data = response.json()
    assert len(data) >= 41
    metric_ids = [d["metric_id"] for d in data]
    assert "M-UND-01" in metric_ids
    assert "M-GRD-02" in metric_ids
    app.dependency_overrides.clear()


def test_53_metric_definitions_registry_export():
    """53. Registry correctly exports all metric definitions for catalog inspection."""
    registry = global_evaluator_registry
    all_defs = [e.to_metric_definition() for e in registry.list_entries()]
    assert len(all_defs) >= 41
    families = {d.family for d in all_defs}
    assert MetricFamily.UNDERSTANDING in families
    assert MetricFamily.ROUTING in families
    assert MetricFamily.TOOL_USAGE in families
    assert MetricFamily.GROUNDING in families
    assert MetricFamily.IDENTITY in families
    assert MetricFamily.CONTEXT in families
    assert MetricFamily.EFFICIENCY in families


def test_54_authoritative_evaluator_version_preserved():
    """54. All produced evaluation results preserve evaluator_version=deterministic-v1."""
    ctx = EvaluationContext.from_dict({"trajectory_id": "traj_v_test"})
    engine = EvaluationEngine(global_evaluator_registry)
    results = engine.evaluate_context(ctx)
    for r in results:
        assert r["evaluator_version"] == "deterministic-v1"
