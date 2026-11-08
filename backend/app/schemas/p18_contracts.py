"""
VELTRIX P1.8 — Shared Contracts Module
Canonical Pydantic v2 schemas and enums for VELTRIX P1.8.

FROZEN BASELINE NOTE:
P1.7C is frozen. This module introduces shared data contracts only.
No database entities, outbox workers, runtime guards, or evaluators
are implemented or altered here.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Annotated, Any, Dict, List, Optional, Union
import uuid

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


# ==============================================================================
# TIMEZONE-AWARE DATETIME UTILITIES
# ==============================================================================

def validate_timezone_aware(v: Any) -> datetime:
    """Ensure datetime is timezone-aware and normalized/convertible."""
    if isinstance(v, str):
        # Support ISO 8601 strings. Pydantic writes UTC as "...Z", which Python < 3.11 (our Docker image) cannot parse.
        text = v.strip()
        dt = datetime.fromisoformat(text[:-1] + "+00:00" if text[-1:] in ("Z", "z") else text)
    elif isinstance(v, datetime):
        dt = v
    else:
        raise ValueError("Value must be a datetime or valid ISO datetime string")

    if dt.tzinfo is None or dt.tzinfo.utcoffset(dt) is None:
        raise ValueError("Datetime must be timezone-aware (e.g. UTC)")
    return dt


TzAwareDatetime = Annotated[datetime, BeforeValidator(validate_timezone_aware)]


def utc_now() -> datetime:
    """Return current timestamp in timezone-aware UTC."""
    return datetime.now(timezone.utc)


# ==============================================================================
# ENUMS & CONSTANTS
# ==============================================================================

class P18EventType(str, Enum):
    """Canonical event types for VELTRIX P1.8 lifecycle."""
    # EXECUTION
    REQUEST_RECEIVED = "request.received"
    STT_COMPLETED = "stt.completed"
    NORMALIZATION_COMPLETED = "normalization.completed"
    INTENT_INTERPRETED = "intent.interpreted"
    ROUTING_DECIDED = "routing.decided"
    AGENT_ACTIVATED = "agent.activated"
    HANDOFF_CREATED = "handoff.created"
    HANDOFF_ACCEPTED = "handoff.accepted"
    TOOL_STARTED = "tool.started"
    TOOL_COMPLETED = "tool.completed"
    LLM_STARTED = "llm.started"
    LLM_COMPLETED = "llm.completed"
    GUARD_STARTED = "guard.started"
    GUARD_COMPLETED = "guard.completed"
    GUARD_FAILED = "guard.failed"
    REPAIR_STARTED = "repair.started"
    REPAIR_COMPLETED = "repair.completed"
    RESPONSE_GENERATED = "response.generated"
    RESPONSE_DELIVERED = "response.delivered"
    TTS_STARTED = "tts.started"
    TTS_COMPLETED = "tts.completed"
    TRAJECTORY_COMPLETED = "trajectory.completed"

    # EVALUATION
    EVALUATION_QUEUED = "evaluation.queued"
    EVALUATION_STARTED = "evaluation.started"
    EVALUATION_COMPLETED = "evaluation.completed"
    METRIC_FAILED = "metric.failed"

    # INTELLIGENCE
    FAILURE_RECORDED = "failure.recorded"
    FAILURE_PATTERN_CREATED = "failure_pattern.created"
    FAILURE_PATTERN_UPDATED = "failure_pattern.updated"
    FAILURE_PATTERN_VALIDATED = "failure_pattern.validated"
    FAILURE_PATTERN_CONFIRMED = "failure_pattern.confirmed"
    REFLECTION_CREATED = "reflection.created"
    REFLECTION_UPDATED = "reflection.updated"
    REFLECTION_REVIEWED = "reflection.reviewed"
    REFLECTION_SUPERSEDED = "reflection.superseded"

    # PROPOSALS
    PROPOSAL_CREATED = "proposal.created"
    PROPOSAL_UPDATED = "proposal.updated"
    PROPOSAL_APPROVED = "proposal.approved"
    PROPOSAL_REJECTED = "proposal.rejected"
    PROPOSAL_DEFERRED = "proposal.deferred"
    PROPOSAL_SUPERSEDED = "proposal.superseded"
    PROPOSAL_IMPLEMENTATION_STARTED = "proposal.implementation_started"
    PROPOSAL_VALIDATION_STARTED = "proposal.validation_started"
    PROPOSAL_VALIDATED = "proposal.validated"
    PROPOSAL_VALIDATION_FAILED = "proposal.validation_failed"
    PROPOSAL_ROLLED_BACK = "proposal.rolled_back"
    PROPOSAL_REVIEW_STARTED = "proposal.review_started"

    # GOVERNANCE
    GOVERNANCE_AUTHORIZATION_DENIED = "governance.authorization_denied"
    GOVERNANCE_STALE_VERSION_REJECTED = "governance.stale_version_rejected"
    GOVERNANCE_INSUFFICIENT_APPROVALS = "governance.insufficient_approvals"

    # IMPLEMENTATION (PHASE 7C)
    IMPLEMENTATION_CREATED = "implementation.created"
    IMPLEMENTATION_PRECHECK_STARTED = "implementation.precheck_started"
    IMPLEMENTATION_PRECHECK_FAILED = "implementation.precheck_failed"
    IMPLEMENTATION_DRY_RUN_COMPLETED = "implementation.dry_run_completed"
    IMPLEMENTATION_STARTED = "implementation.started"
    IMPLEMENTATION_SCOPE_VIOLATION = "implementation.scope_violation"
    IMPLEMENTATION_COMPLETED = "implementation.completed"
    IMPLEMENTATION_VALIDATION_STARTED = "implementation.validation_started"
    IMPLEMENTATION_VALIDATED = "implementation.validated"
    IMPLEMENTATION_VALIDATION_FAILED = "implementation.validation_failed"
    IMPLEMENTATION_ROLLBACK_STARTED = "implementation.rollback_started"
    IMPLEMENTATION_ROLLBACK_COMPLETED = "implementation.rollback_completed"
    IMPLEMENTATION_ROLLBACK_FAILED = "implementation.rollback_failed"
    IMPLEMENTATION_BLOCKED = "implementation.blocked"

    # SYSTEM
    WORKER_STATUS_CHANGED = "worker.status_changed"
    EVALUATION_QUEUE_CHANGED = "evaluation.queue_changed"
    SERVICE_HEALTH_CHANGED = "service.health_changed"


class EvaluationStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    NOT_CHECKED = "NOT_CHECKED"
    UNAVAILABLE = "UNAVAILABLE"
    ERROR = "ERROR"


class Severity(str, Enum):
    INFO = "INFO"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class EvaluationType(str, Enum):
    DETERMINISTIC = "DETERMINISTIC"
    REFERENCE_BASED = "REFERENCE_BASED"
    HEURISTIC = "HEURISTIC"
    SEMANTIC = "SEMANTIC"


class EvaluationMode(str, Enum):
    PRODUCTION = "PRODUCTION"
    SEMANTIC = "SEMANTIC"
    OFFLINE = "OFFLINE"
    REGRESSION = "REGRESSION"
    REPLAY = "REPLAY"


class SemanticEvaluationTrigger(str, Enum):
    STANDARD = "STANDARD"
    GUARD_REPAIR = "GUARD_REPAIR"
    TOOL_FAILURE = "TOOL_FAILURE"
    ROUTING_AMBIGUITY = "ROUTING_AMBIGUITY"
    CONTEXT_RESTORATION = "CONTEXT_RESTORATION"
    USER_CORRECTION = "USER_CORRECTION"
    RANDOM_SAMPLE = "RANDOM_SAMPLE"
    VERSION_VALIDATION = "VERSION_VALIDATION"
    MANUAL = "MANUAL"


class MetricFamily(str, Enum):
    UNDERSTANDING = "UNDERSTANDING"
    ROUTING = "ROUTING"
    TOOL_USAGE = "TOOL_USAGE"
    GROUNDING = "GROUNDING"
    CONVERSATION = "CONVERSATION"
    CONTEXT = "CONTEXT"
    IDENTITY = "IDENTITY"
    EFFICIENCY = "EFFICIENCY"


class GuardStatus(str, Enum):
    PASS = "PASS"
    REPAIR = "REPAIR"
    FALLBACK = "FALLBACK"
    BLOCK = "BLOCK"
    INTERNAL_FAILURE = "INTERNAL_FAILURE"
    UNAVAILABLE = "UNAVAILABLE"


class GuardCheckId(str, Enum):
    G_R01 = "G-R01"  # numeric_consistency
    G_R02 = "G-R02"  # tool_state_consistency
    G_R03 = "G-R03"  # freshness_requirement
    G_R04 = "G-R04"  # agent_identity
    G_R05 = "G-R05"  # required_evidence
    G_R06 = "G-R06"  # tool_response_contradiction


class GuardRepairAction(str, Enum):
    REGENERATE_GROUNDED_RESPONSE = "REGENERATE_GROUNDED_RESPONSE"
    REFRESH_TOOL_DATA = "REFRESH_TOOL_DATA"
    EXECUTE_REQUIRED_TOOL = "EXECUTE_REQUIRED_TOOL"
    REGENERATE_WITH_IDENTITY = "REGENERATE_WITH_IDENTITY"
    EVIDENCE_BASED_FALLBACK = "EVIDENCE_BASED_FALLBACK"
    BLOCK_RESPONSE = "BLOCK_RESPONSE"


class PatternStatus(str, Enum):
    DETECTED = "DETECTED"
    CANDIDATE = "CANDIDATE"
    VALIDATED = "VALIDATED"
    CONFIRMED = "CONFIRMED"
    MONITORING = "MONITORING"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class ReflectionStatus(str, Enum):
    CREATED = "CREATED"
    REVIEWED = "REVIEWED"
    SUPERSEDED = "SUPERSEDED"


class ActionabilityLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class HypothesisStatus(str, Enum):
    PROPOSED = "PROPOSED"
    SUPPORTED = "SUPPORTED"
    WEAKENED = "WEAKENED"
    REJECTED = "REJECTED"


class ProposalStatus(str, Enum):
    DRAFT = "DRAFT"
    AWAITING_REVIEW = "AWAITING_REVIEW"
    PENDING_REVIEW = "PENDING_REVIEW"
    DEFERRED = "DEFERRED"
    REJECTED = "REJECTED"
    APPROVED = "APPROVED"
    SUPERSEDED = "SUPERSEDED"
    IMPLEMENTATION_PENDING = "IMPLEMENTATION_PENDING"
    IMPLEMENTING = "IMPLEMENTING"
    VALIDATING = "VALIDATING"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    ROLLED_BACK = "ROLLED_BACK"
    VALIDATED = "VALIDATED"
    COMPLETED = "COMPLETED"


class ChangeType(str, Enum):
    ROUTING_RULE = "ROUTING_RULE"
    TOOL_BEHAVIOR = "TOOL_BEHAVIOR"
    PROMPT_RULE = "PROMPT_RULE"
    CONTEXT_POLICY = "CONTEXT_POLICY"
    EVALUATION_RULE = "EVALUATION_RULE"
    GUARD_RULE = "GUARD_RULE"
    MEMORY_POLICY = "MEMORY_POLICY"
    ORCHESTRATION = "ORCHESTRATION"
    PERFORMANCE = "PERFORMANCE"
    UI = "UI"
    CONFIGURATION = "CONFIGURATION"
    OBSERVABILITY = "OBSERVABILITY"
    TOOL_CONTRACT = "TOOL_CONTRACT"
    CODE = "CODE"
    MODEL = "MODEL"
    PROMPT = "PROMPT"
    ROUTING = "ROUTING"
    EVALUATION = "EVALUATION"
    OTHER = "OTHER"


class ReviewDecision(str, Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    DEFER = "DEFER"


class ReviewerRole(str, Enum):
    VIEWER = "VIEWER"
    ANALYST = "ANALYST"
    REVIEWER = "REVIEWER"
    IMPLEMENTER = "IMPLEMENTER"
    ADMIN = "ADMIN"


class TaskStatus(str, Enum):
    CLAIMED = "CLAIMED"
    IMPLEMENTING = "IMPLEMENTING"
    READY_FOR_VALIDATION = "READY_FOR_VALIDATION"
    FAILED = "FAILED"
    COMPLETED = "COMPLETED"


class ImplementationState(str, Enum):
    """Explicit state machine for controlled implementation tasks (Phase 7C)."""
    QUEUED = "QUEUED"
    PRECHECKING = "PRECHECKING"
    DRY_RUN = "DRY_RUN"
    APPROVED_FOR_EXECUTION = "APPROVED_FOR_EXECUTION"
    EXECUTING = "EXECUTING"
    DIFF_VALIDATING = "DIFF_VALIDATING"
    VALIDATING = "VALIDATING"
    VALIDATED = "VALIDATED"
    # Failure states
    BLOCKED = "BLOCKED"
    EXECUTION_FAILED = "EXECUTION_FAILED"
    SCOPE_VIOLATION = "SCOPE_VIOLATION"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    ROLLBACK_REQUIRED = "ROLLBACK_REQUIRED"
    ROLLED_BACK = "ROLLED_BACK"
    ROLLBACK_FAILED = "ROLLBACK_FAILED"


class ImplementationChangeType(str, Enum):
    """Bounded change types for controlled implementation (Phase 7C)."""
    CONFIGURATION = "CONFIGURATION"
    PROMPT_RULE = "PROMPT_RULE"
    ROUTING_RULE = "ROUTING_RULE"
    TOOL_CONTRACT = "TOOL_CONTRACT"
    OBSERVABILITY = "OBSERVABILITY"
    EVALUATION_RULE = "EVALUATION_RULE"
    # Explicitly forbidden/blocked types
    CODE = "CODE"
    MODEL = "MODEL"
    DEPLOYMENT = "DEPLOYMENT"
    SECRET = "SECRET"
    DATABASE = "DATABASE"


class ActionType(str, Enum):
    """Strict bounded action types for deterministic mutation (no arbitrary code/shell)."""
    SET_CONFIGURATION = "SET_CONFIGURATION"
    REPLACE_PROMPT_RULE = "REPLACE_PROMPT_RULE"
    MODIFY_ROUTING_RULE = "MODIFY_ROUTING_RULE"
    UPDATE_TOOL_CONTRACT = "UPDATE_TOOL_CONTRACT"
    ADD_EVALUATION_RULE = "ADD_EVALUATION_RULE"
    UPDATE_OBSERVABILITY_CONFIG = "UPDATE_OBSERVABILITY_CONFIG"


class TrajectoryStatus(str, Enum):
    STARTED = "STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    GUARD_REPAIRED = "GUARD_REPAIRED"


# ==============================================================================
# CONTRACT MODELS (PYDANTIC V2)
# ==============================================================================

class BaseContractModel(BaseModel):
    """Base Pydantic v2 model configuration for P1.8 contracts."""
    model_config = ConfigDict(
        use_enum_values=True,
        validate_assignment=True,
        arbitrary_types_allowed=True,
        populate_by_name=True,
    )


# ------------------------------------------------------------------------------
# A. COMMON EVENT ENVELOPE
# ------------------------------------------------------------------------------

class P18EventEnvelope(BaseContractModel):
    """
    Standard event envelope for all P1.8 system, execution, evaluation,
    and intelligence events.
    """
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    event_type: P18EventType
    schema_version: int = Field(default=1, description="Event schema version")
    timestamp: TzAwareDatetime = Field(default_factory=utc_now)
    session_id: str
    trajectory_id: str
    turn_id: Optional[int] = None
    agent_key: Optional[str] = None
    source: str = Field(default="runtime", description="Event source component")
    sequence: int = Field(ge=0, description="Monotonically increasing sequence number within trajectory")
    payload: Dict[str, Any] = Field(default_factory=dict, description="Structured event-specific payload")


# ------------------------------------------------------------------------------
# C. TRAJECTORY CONTRACT
# ------------------------------------------------------------------------------

class P18TrajectorySummary(BaseContractModel):
    """
    Normalized P1.8 trajectory summary contract representing the full
    lifecycle and metadata of an interaction turn.
    """
    trajectory_id: str
    session_id: str
    turn_id: Optional[int] = None
    status: TrajectoryStatus = TrajectoryStatus.COMPLETED
    started_at: TzAwareDatetime
    completed_at: Optional[TzAwareDatetime] = None
    raw_input: Optional[str] = None
    normalized_input: Optional[str] = None
    interpreted_request: Optional[str] = None
    intent: Optional[str] = None
    initial_agent_key: Optional[str] = None
    final_agent_key: Optional[str] = None
    response: Optional[str] = None
    guard_status: Optional[GuardStatus] = None
    guard_repair_count: int = Field(default=0, ge=0)
    langfuse_trace_id: Optional[str] = None
    schema_version: int = Field(default=1)


# ------------------------------------------------------------------------------
# D. TOOL EXECUTION CONTRACT
# ------------------------------------------------------------------------------

class P18ToolExecution(BaseContractModel):
    """Normalized tool execution record for P1.8 audit and evaluation."""
    tool_name: str
    parameters: Dict[str, Any] = Field(default_factory=dict)
    status: str = Field(default="success")
    started_at: TzAwareDatetime
    completed_at: Optional[TzAwareDatetime] = None
    duration_ms: Optional[float] = Field(default=None, ge=0.0)
    result: Optional[Any] = None
    error_info: Optional[str] = None
    freshness_metadata: Optional[Dict[str, Any]] = None


# ------------------------------------------------------------------------------
# F. METRIC CONTRACT
# ------------------------------------------------------------------------------

class MetricDefinition(BaseContractModel):
    """Specification of an evaluation metric rule."""
    metric_id: str
    version: str = "1.0.0"
    family: MetricFamily
    evaluator_type: EvaluationType
    description: str
    severity: Severity = Severity.MEDIUM
    applicable_conditions: List[str] = Field(default_factory=list)
    schema_version: int = Field(default=1)


class MetricResult(BaseContractModel):
    """Result of an evaluation metric assessment on a trajectory or turn."""
    metric_id: str
    metric_version: str = "1.0.0"
    status: EvaluationStatus
    severity: Severity = Severity.MEDIUM
    numeric_value: Optional[float] = None
    text_value: Optional[str] = None
    expected_value: Optional[Any] = None
    observed_value: Optional[Any] = None
    evidence_references: List[str] = Field(default_factory=list)
    details: Dict[str, Any] = Field(default_factory=dict)
    evaluated_at: TzAwareDatetime = Field(default_factory=utc_now)
    evaluator_version: str = "1.0.0"


# ------------------------------------------------------------------------------
# G. RUNTIME GUARD CONTRACT
# ------------------------------------------------------------------------------

class GuardCheckResult(BaseContractModel):
    """Individual assertion evaluated by Runtime Guard."""
    check_id: GuardCheckId
    status: GuardStatus
    severity: Severity = Severity.MEDIUM
    evidence: Optional[str] = None
    action: Optional[GuardRepairAction] = None
    details: Dict[str, Any] = Field(default_factory=dict)


class RuntimeGuardResult(BaseContractModel):
    """Aggregate result from Runtime Guard pass."""
    status: GuardStatus
    check_results: List[GuardCheckResult] = Field(default_factory=list)
    recommended_action: Optional[GuardRepairAction] = None
    repaired_response: Optional[str] = None
    evaluated_at: TzAwareDatetime = Field(default_factory=utc_now)
    details: Dict[str, Any] = Field(default_factory=dict)


# ------------------------------------------------------------------------------
# H. FAILURE CONTRACT
# ------------------------------------------------------------------------------

class FailureRecord(BaseContractModel):
    """Identified defect or failure instance linked to a trajectory."""
    failure_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    trajectory_id: str
    evaluation_result_ref: Optional[str] = None
    failure_type: str
    failure_code: str
    agent_key: Optional[str] = None
    tool_name: Optional[str] = None
    intent: Optional[str] = None
    severity: Severity = Severity.MEDIUM
    fingerprint: str
    detected_at: TzAwareDatetime = Field(default_factory=utc_now)


# ------------------------------------------------------------------------------
# I. FAILURE PATTERN CONTRACT
# ------------------------------------------------------------------------------

class FailurePattern(BaseContractModel):
    """Aggregated, recurring cluster of failure instances."""
    pattern_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    title: str
    description: str
    status: PatternStatus = PatternStatus.DETECTED
    failure_family: MetricFamily
    occurrence_count: int = Field(default=1, ge=1)
    affected_agents: List[str] = Field(default_factory=list)
    affected_tools: List[str] = Field(default_factory=list)
    common_intents: List[str] = Field(default_factory=list)
    common_triggers: List[str] = Field(default_factory=list)
    pattern_confidence: float = Field(ge=0.0, le=1.0)
    first_seen: TzAwareDatetime = Field(default_factory=utc_now)
    last_seen: TzAwareDatetime = Field(default_factory=utc_now)
    evidence_refs: List[str] = Field(default_factory=list)
    statistics: Dict[str, Any] = Field(default_factory=dict)
    schema_version: int = Field(default=1)


# ------------------------------------------------------------------------------
# J. REFLECTION CONTRACT
# ------------------------------------------------------------------------------

class Reflection(BaseContractModel):
    """
    Structured analytical reflection decomposing an observed failure pattern
    into verifiable hypotheses and actionability assessments.
    """
    reflection_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    pattern_id: str
    observations: List[str] = Field(default_factory=list)
    supporting_evidence: List[str] = Field(default_factory=list)
    counterevidence: List[str] = Field(default_factory=list)
    hypotheses: List[str] = Field(default_factory=list)
    unknowns: List[str] = Field(default_factory=list)
    pattern_confidence: float = Field(ge=0.0, le=1.0)
    cause_confidence: float = Field(ge=0.0, le=1.0)
    actionability: float = Field(ge=0.0, le=1.0)
    recommendation_candidate: Optional[str] = None
    created_at: TzAwareDatetime = Field(default_factory=utc_now)
    schema_version: int = Field(default=1)


# ------------------------------------------------------------------------------
# K. PROPOSAL CONTRACT
# ------------------------------------------------------------------------------

class ImprovementProposal(BaseContractModel):
    """
    Actionable change proposal generated from validated reflection,
    requiring review prior to implementation.
    """
    proposal_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    pattern_id: Optional[str] = None
    reflection_id: Optional[str] = None
    version: int = Field(default=1, ge=1)
    title: str
    status: ProposalStatus = ProposalStatus.DRAFT
    change_type: ChangeType
    problem: str
    evidence_summary: str
    proposed_change: str
    affected_components: List[str] = Field(default_factory=list)
    expected_impact: str
    risk_level: Severity = Severity.MEDIUM
    risk_description: str
    validation_plan: str
    rollback_plan: str
    why_now: str
    supporting_evidence: List[str] = Field(default_factory=list)
    created_at: TzAwareDatetime = Field(default_factory=utc_now)
    updated_at: TzAwareDatetime = Field(default_factory=utc_now)
    schema_version: int = Field(default=1)


# ------------------------------------------------------------------------------
# L. PROPOSAL REVIEW CONTRACT
# ------------------------------------------------------------------------------

class ProposalReview(BaseContractModel):
    """Explicit human or council review record for an ImprovementProposal."""
    review_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    proposal_id: str
    proposal_version: int = Field(ge=1)
    reviewer_id: str
    reviewer_role: ReviewerRole = ReviewerRole.REVIEWER
    decision: ReviewDecision
    decision_reason: str = Field(default="")
    reason: Optional[str] = None
    risk_assessment: Optional[str] = None
    evidence_acknowledged: bool = False
    validation_plan_acknowledged: bool = False
    rollback_plan_acknowledged: bool = False
    idempotency_key: Optional[str] = None
    review_metadata: Optional[Dict[str, Any]] = None
    created_at: TzAwareDatetime = Field(default_factory=utc_now)

    def model_post_init(self, __context: Any) -> None:
        if not self.decision_reason and self.reason:
            self.decision_reason = self.reason
        elif not self.reason and self.decision_reason:
            self.reason = self.decision_reason


# ------------------------------------------------------------------------------
# M. IMPLEMENTATION CONTRACTS (PHASE 7C)
# ------------------------------------------------------------------------------

class ResourceLimits(BaseContractModel):
    """Resource bounds for bounded implementation and validation execution."""
    execution_timeout_seconds: int = 300
    validation_timeout_seconds: int = 300
    max_changed_files: int = 10
    max_diff_bytes: int = 50000
    max_subprocesses: int = 2
    max_output_bytes: int = 100000


class BoundedAction(BaseContractModel):
    """Strict typed atomic action for implementation. No arbitrary shell execution."""
    action_type: ActionType
    target_file: str
    description: str = ""
    parameters: Dict[str, Any] = Field(default_factory=dict)


class PreconditionCheck(BaseContractModel):
    """Precondition check evaluated prior to any mutation."""
    check_name: str
    expected: str
    actual: Optional[str] = None
    passed: bool = True
    details: Optional[str] = None


class ValidationResultItem(BaseContractModel):
    """Structured result of an individual test or validation check."""
    validation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    test_id: str
    status: str  # PASS / FAIL / ERROR
    duration_ms: float = 0.0
    expected: Optional[str] = None
    observed: Optional[str] = None
    evidence: Optional[Dict[str, Any]] = None
    failure_details: Optional[str] = None


class ImplementationPlan(BaseContractModel):
    """
    Deterministic typed implementation plan derived strictly from an APPROVED proposal.
    Natural language proposal text is NEVER executed as arbitrary code/shell commands.
    """
    implementation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    proposal_id: str
    proposal_version: int
    approved_review_ids: List[str] = Field(default_factory=list)
    change_type: ImplementationChangeType
    target_scope: List[str] = Field(default_factory=list)
    preconditions: List[PreconditionCheck] = Field(default_factory=list)
    exact_actions: List[BoundedAction] = Field(default_factory=list)
    expected_diff: Optional[str] = None
    validation_plan: Dict[str, Any] = Field(default_factory=dict)
    rollback_plan: Dict[str, Any] = Field(default_factory=dict)
    resource_limits: ResourceLimits = Field(default_factory=ResourceLimits)
    timeout_seconds: int = 300
    created_at: TzAwareDatetime = Field(default_factory=utc_now)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ImplementationTask(BaseContractModel):
    """Engineered work item tracking implementation of an approved proposal."""
    task_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    implementation_id: Optional[str] = None
    proposal_id: str
    proposal_version: int = 1
    approved_review_ids: List[str] = Field(default_factory=list)
    change_type: Optional[str] = None
    target_components: List[str] = Field(default_factory=list)
    target_scope: List[str] = Field(default_factory=list)
    implementation_owner: str = "system"
    status: Union[ImplementationState, TaskStatus, str] = TaskStatus.CLAIMED
    source_revision: Optional[str] = None
    workspace: Optional[str] = None
    implementation_plan: Optional[Dict[str, Any]] = None
    actual_diff_hash: Optional[str] = None
    actual_diff: Optional[str] = None
    validation_results: List[Dict[str, Any]] = Field(default_factory=list)
    rollback_state: Optional[Dict[str, Any]] = None
    branch_ref: Optional[str] = None
    commit_ref: Optional[str] = None
    required_tests: List[str] = Field(default_factory=list)
    validation_reference: Optional[str] = None
    error_info: Optional[Dict[str, Any]] = None
    started_at: Optional[TzAwareDatetime] = None
    completed_at: Optional[TzAwareDatetime] = None
    created_at: TzAwareDatetime = Field(default_factory=utc_now)
    updated_at: TzAwareDatetime = Field(default_factory=utc_now)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def model_post_init(self, __context: Any) -> None:
        if not self.implementation_id:
            self.implementation_id = self.task_id
        elif not self.task_id:
            self.task_id = self.implementation_id
        if not self.target_scope and self.target_components:
            self.target_scope = list(self.target_components)
        elif not self.target_components and self.target_scope:
            self.target_components = list(self.target_scope)


# ------------------------------------------------------------------------------
# N. AUDIT CONTRACT
# ------------------------------------------------------------------------------

class AuditEvent(BaseContractModel):
    """Immutable audit record logging actor decisions, state changes, and reviews."""
    audit_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    actor_type: str = Field(description="User, System, Council, or Agent")
    actor_id: str
    action: str
    entity_type: str
    entity_id: str
    before_state: Optional[Dict[str, Any]] = None
    after_state: Optional[Dict[str, Any]] = None
    reason: Optional[str] = None
    request_id: Optional[str] = None
    created_at: TzAwareDatetime = Field(default_factory=utc_now)
