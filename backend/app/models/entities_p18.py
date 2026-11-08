"""
VELTRIX P1.8 — Phase 2 Persistence Entities
SQLAlchemy Declarative Models with isolated metadata for P1.8 tables.

ISOLATION GUARANTEE:
These models use a dedicated MetaData instance (`p18_metadata`) completely
isolated from SQLModel's metadata. This ensures that existing
`SQLModel.metadata.create_all()` in main.py will never touch or mutate
the P1.8 persistent schema.
"""

from datetime import datetime, timezone
import uuid
from typing import Any, Dict, Optional

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Boolean,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import JSON

# Dedicated isolated metadata for P1.8 persistence
p18_metadata = MetaData()


class P18Base(DeclarativeBase):
    """Base class for all P1.8 persistent tables."""
    metadata = p18_metadata


def generate_uuid() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


# JSON column type fallback for PostgreSQL vs SQLite test suites
JSONType = JSON().with_variant(JSONB, "postgresql")


class TrajectoryRecord(P18Base):
    """Persistent summary of a conversational turn / trajectory."""
    __tablename__ = "trajectories"

    trajectory_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    session_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    turn_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="COMPLETED", nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    raw_input: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    normalized_input: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    interpreted_request: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    intent: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    initial_agent_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    final_agent_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    response: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    guard_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    guard_repair_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    langfuse_trace_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    schema_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class TrajectoryEventRecord(P18Base):
    """
    Durable append-only trajectory event trace with monotonic sequence
    ordering per trajectory.
    """
    __tablename__ = "trajectory_events"

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    trajectory_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    session_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    specialist_session_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    turn_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    agent_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    schema_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    raw_input: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    normalized_input: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    interpreted_request: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    intent: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    agent_response: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tool_outputs: Mapped[Optional[Any]] = mapped_column(JSONType, nullable=True)
    event_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column("metadata", JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("trajectory_id", "sequence_number", name="uq_trajectory_sequence"),
        Index("ix_trajectory_events_traj_seq", "trajectory_id", "sequence_number"),
    )


class EventOutboxRecord(P18Base):
    """
    Durable transactional outbox for reliable, asynchronous event processing
    and downstream evaluations.
    """
    __tablename__ = "event_outbox"

    outbox_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    event_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    aggregate_type: Mapped[str] = mapped_column(String(64), default="trajectory", nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSONType, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False, index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class EvaluationRunRecord(P18Base):
    """
    Durable evaluation job and execution run tracking lifecycle:
    QUEUED -> CLAIMED -> RUNNING -> COMPLETED (or FAILED, RETRYING).
    """
    __tablename__ = "evaluation_runs"

    evaluation_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    trajectory_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    evaluator_version: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="QUEUED", nullable=False, index=True)
    evaluation_type: Mapped[str] = mapped_column(String(32), default="DETERMINISTIC", nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    attempt: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    worker_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_info: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    run_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column("metadata", JSONType, nullable=True)

    __table_args__ = (
        UniqueConstraint("trajectory_id", "evaluator_version", name="uq_evaluation_runs_trajectory_version"),
        Index("ix_evaluation_runs_claim", "status", "available_at"),
    )


class EvaluationResultRecord(P18Base):
    """
    Durable record of an individual metric evaluation result for a trajectory.
    """
    __tablename__ = "evaluation_results"

    result_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    evaluation_id: Mapped[str] = mapped_column(String(64), ForeignKey("evaluation_runs.evaluation_id", ondelete="CASCADE"), nullable=False, index=True)
    trajectory_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    metric_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    metric_family: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    numeric_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    text_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_references: Mapped[Optional[Any]] = mapped_column(JSONType, nullable=True)
    evaluator_version: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    result_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column("metadata", JSONType, nullable=True)

    __table_args__ = (
        UniqueConstraint("evaluation_id", "metric_id", name="uq_evaluation_result_eval_metric"),
        Index("ix_evaluation_results_traj_metric", "trajectory_id", "metric_id"),
    )


# ------------------------------------------------------------------------------
# Phase 6A: Failure Pattern Detection Models
# ------------------------------------------------------------------------------

class FailureRecordModel(P18Base):
    """
    Durable record representing ONE concrete evaluation failure.
    Directly derived from a failed evaluation result.
    """
    __tablename__ = "failure_records"

    failure_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    evaluation_id: Mapped[str] = mapped_column(String(64), ForeignKey("evaluation_runs.evaluation_id", ondelete="CASCADE"), nullable=False, index=True)
    trajectory_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    session_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    turn_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    metric_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    metric_family: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    evaluator_version: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    severity: Mapped[str] = mapped_column(String(32), default="MEDIUM", nullable=False)
    failure_status: Mapped[str] = mapped_column(String(32), default="OPEN", nullable=False)
    failure_class: Mapped[str] = mapped_column(String(64), nullable=False)
    fingerprint_version: Mapped[str] = mapped_column(String(32), default="fp-v1", nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    evidence_references: Mapped[Optional[Any]] = mapped_column(JSONType, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    failure_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column("metadata", JSONType, nullable=True)

    __table_args__ = (
        UniqueConstraint("evaluation_id", "metric_id", name="uq_failure_record_eval_metric"),
        Index("ix_failure_records_traj_metric", "trajectory_id", "metric_id"),
        Index("ix_failure_records_fingerprint", "fingerprint"),
        Index("ix_failure_records_metric_occurred", "metric_id", "occurred_at"),
    )


class FailurePatternRecord(P18Base):
    """
    Durable representation of an aggregated recurring failure pattern.
    """
    __tablename__ = "failure_patterns"

    pattern_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    pattern_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="CANDIDATE", nullable=False, index=True)
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    metric_family: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    metric_ids: Mapped[Any] = mapped_column(JSONType, nullable=False)
    agent_keys: Mapped[Any] = mapped_column(JSONType, nullable=False)
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    distinct_trajectory_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    distinct_session_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    severity: Mapped[str] = mapped_column(String(32), default="MEDIUM", nullable=False)
    evidence_summary: Mapped[Any] = mapped_column(JSONType, nullable=False)
    representative_failure_ids: Mapped[Any] = mapped_column(JSONType, nullable=False)
    pattern_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column("metadata", JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("fingerprint", "pattern_version", name="uq_failure_patterns_fp_ver"),
        Index("ix_failure_patterns_status", "status"),
        Index("ix_failure_patterns_family_status", "metric_family", "status"),
    )


class PatternMembershipRecord(P18Base):
    """
    Durable relation mapping a concrete FailureRecord to an aggregate FailurePattern.
    """
    __tablename__ = "pattern_memberships"

    membership_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    pattern_id: Mapped[str] = mapped_column(String(64), ForeignKey("failure_patterns.pattern_id", ondelete="CASCADE"), nullable=False, index=True)
    failure_id: Mapped[str] = mapped_column(String(64), ForeignKey("failure_records.failure_id", ondelete="CASCADE"), nullable=False, index=True)
    match_method: Mapped[str] = mapped_column(String(32), default="EXACT_FINGERPRINT", nullable=False)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("pattern_id", "failure_id", name="uq_pattern_membership_pattern_failure"),
        Index("ix_pattern_memberships_pattern_id", "pattern_id"),
        Index("ix_pattern_memberships_failure_id", "failure_id"),
    )


# ------------------------------------------------------------------------------
# Phase 6B: Reflection & Root Cause Analysis Models
# ------------------------------------------------------------------------------

class ReflectionRecord(P18Base):
    """
    Durable representation of a structured analytical reflection on a
    validated/confirmed recurring failure pattern.
    """
    __tablename__ = "reflections"

    reflection_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    pattern_id: Mapped[str] = mapped_column(String(64), ForeignKey("failure_patterns.pattern_id", ondelete="CASCADE"), nullable=False, index=True)
    reflection_version: Mapped[str] = mapped_column(String(32), default="reflection-v1", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="CREATED", nullable=False, index=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    pattern_status: Mapped[str] = mapped_column(String(32), nullable=False)
    observation_summary: Mapped[Any] = mapped_column(JSONType, nullable=False)
    evidence: Mapped[Any] = mapped_column(JSONType, nullable=False)
    counterevidence: Mapped[Any] = mapped_column(JSONType, nullable=False)
    hypotheses: Mapped[Any] = mapped_column(JSONType, nullable=False)
    unknowns: Mapped[Any] = mapped_column(JSONType, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    actionability: Mapped[str] = mapped_column(String(32), default="LOW", nullable=False, index=True)
    supporting_failure_ids: Mapped[Any] = mapped_column(JSONType, nullable=False)
    supporting_trajectory_ids: Mapped[Any] = mapped_column(JSONType, nullable=False)
    evaluator_versions: Mapped[Any] = mapped_column(JSONType, nullable=False)
    reflection_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column("metadata", JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("pattern_id", "reflection_version", name="uq_reflections_pattern_version"),
        Index("ix_reflections_pattern_id", "pattern_id"),
        Index("ix_reflections_status", "status"),
        Index("ix_reflections_actionability", "actionability"),
        Index("ix_reflections_generated_at", "generated_at"),
        Index("ix_reflections_version", "reflection_version"),
    )


# ------------------------------------------------------------------------------
# Phase 7A: Improvement Proposal Models
# ------------------------------------------------------------------------------

class ImprovementProposalRecord(P18Base):
    """
    Durable representation of an advisory, evidence-backed improvement proposal.
    Generated from validated/confirmed reflections for human or council review.
    """
    __tablename__ = "improvement_proposals"

    proposal_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    proposal_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    pattern_id: Mapped[str] = mapped_column(String(64), ForeignKey("failure_patterns.pattern_id", ondelete="CASCADE"), nullable=False, index=True)
    reflection_id: Mapped[str] = mapped_column(String(64), ForeignKey("reflections.reflection_id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="DRAFT", nullable=False, index=True)
    change_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    problem: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[Any] = mapped_column(JSONType, nullable=False)
    reflection_summary: Mapped[Any] = mapped_column(JSONType, nullable=False)
    proposed_change: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[Any] = mapped_column(JSONType, nullable=False)
    expected_impact: Mapped[str] = mapped_column(Text, nullable=False)
    risk: Mapped[Any] = mapped_column(JSONType, nullable=False)
    validation_plan: Mapped[Any] = mapped_column(JSONType, nullable=False)
    rollback_plan: Mapped[Any] = mapped_column(JSONType, nullable=False)
    why_now: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    proposal_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column("metadata", JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("pattern_id", "reflection_id", "proposal_version", name="uq_proposals_pattern_reflection_version"),
        Index("ix_proposals_pattern_id", "pattern_id"),
        Index("ix_proposals_reflection_id", "reflection_id"),
        Index("ix_proposals_status", "status"),
        Index("ix_proposals_change_type", "change_type"),
        Index("ix_proposals_created_at", "created_at"),
        Index("ix_proposals_confidence", "confidence"),
    )


class ProposalReviewRecord(P18Base):
    """
    Durable append-only representation of human or council review decisions on improvement proposals.
    """
    __tablename__ = "proposal_reviews"

    review_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    proposal_id: Mapped[str] = mapped_column(String(64), ForeignKey("improvement_proposals.proposal_id", ondelete="CASCADE"), nullable=False, index=True)
    proposal_version: Mapped[int] = mapped_column(Integer, nullable=False)
    reviewer_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    reviewer_role: Mapped[str] = mapped_column(String(32), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False)
    risk_assessment: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    evidence_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    validation_plan_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rollback_plan_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(128), unique=True, nullable=True)
    review_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column("metadata", JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        Index("ix_reviews_proposal_id", "proposal_id"),
        Index("ix_reviews_reviewer_id", "reviewer_id"),
        Index("ix_reviews_decision", "decision"),
        Index("ix_reviews_created_at", "created_at"),
    )


class GovernanceAuditEventRecord(P18Base):
    """
    Immutable audit record logging proposal governance decisions, state transitions, and authorization checks.
    """
    __tablename__ = "governance_audit_events"

    audit_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    proposal_id: Mapped[str] = mapped_column(String(64), ForeignKey("improvement_proposals.proposal_id", ondelete="CASCADE"), nullable=False, index=True)
    proposal_version: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    before_state: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONType, nullable=True)
    after_state: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONType, nullable=True)
    audit_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column("metadata", JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        Index("ix_gov_audit_proposal_id", "proposal_id"),
        Index("ix_gov_audit_event_type", "event_type"),
        Index("ix_gov_audit_actor_id", "actor_id"),
        Index("ix_gov_audit_created_at", "created_at"),
    )


# ------------------------------------------------------------------------------
# Phase 7C: Controlled Implementation & Validation Engine Models
# ------------------------------------------------------------------------------

class ImplementationTaskRecord(P18Base):
    """
    Durable representation of a bounded implementation task derived from an approved proposal.
    Tracks workspace, isolated execution, diffs, validation results, and rollback state.
    """
    __tablename__ = "implementation_tasks"

    implementation_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    proposal_id: Mapped[str] = mapped_column(String(64), ForeignKey("improvement_proposals.proposal_id", ondelete="CASCADE"), nullable=False, index=True)
    proposal_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    change_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target_scope: Mapped[Any] = mapped_column(JSONType, nullable=False)
    approved_review_ids: Mapped[Any] = mapped_column(JSONType, nullable=False)
    source_revision: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    workspace: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    implementation_plan: Mapped[Any] = mapped_column(JSONType, nullable=False)
    actual_diff_hash: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    actual_diff: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    validation_results: Mapped[Optional[Any]] = mapped_column(JSONType, nullable=True)
    rollback_state: Mapped[Optional[Any]] = mapped_column(JSONType, nullable=True)
    error_info: Mapped[Optional[Any]] = mapped_column(JSONType, nullable=True)
    task_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column("metadata", JSONType, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        Index("ix_impl_tasks_proposal_id", "proposal_id"),
        Index("ix_impl_tasks_status", "status"),
        Index("ix_impl_tasks_change_type", "change_type"),
        Index("ix_impl_tasks_created_at", "created_at"),
    )


class ImplementationAuditEventRecord(P18Base):
    """
    Immutable audit record logging implementation state transitions, actors, diff hashes,
    and validation/rollback outcomes.
    """
    __tablename__ = "implementation_audit_events"

    audit_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_uuid)
    implementation_id: Mapped[str] = mapped_column(String(64), ForeignKey("implementation_tasks.implementation_id", ondelete="CASCADE"), nullable=False, index=True)
    proposal_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    proposal_version: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_state: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    new_state: Mapped[str] = mapped_column(String(64), nullable=False)
    source_revision: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    diff_hash: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    validation_outcome: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    rollback_outcome: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONType, nullable=True)
    audit_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column("metadata", JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)

    __table_args__ = (
        Index("ix_impl_audit_implementation_id", "implementation_id"),
        Index("ix_impl_audit_proposal_id", "proposal_id"),
        Index("ix_impl_audit_event_type", "event_type"),
        Index("ix_impl_audit_actor_id", "actor_id"),
        Index("ix_impl_audit_created_at", "created_at"),
    )




