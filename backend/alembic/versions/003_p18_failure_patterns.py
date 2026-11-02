"""create p18 failure patterns tables

Revision ID: 003_p18_failure_patterns
Revises: 002_p18_evaluation_foundation
Create Date: 2026-10-07 19:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "003_p18_failure_patterns"
down_revision: Union[str, None] = "002_p18_evaluation_foundation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_col = sa.JSON().with_variant(JSONB, "postgresql")

    # 1. Create failure_records table
    op.create_table(
        "failure_records",
        sa.Column("failure_id", sa.String(length=64), nullable=False),
        sa.Column("evaluation_id", sa.String(length=64), nullable=False),
        sa.Column("trajectory_id", sa.String(length=64), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=True),
        sa.Column("turn_id", sa.Integer(), nullable=True),
        sa.Column("metric_id", sa.String(length=64), nullable=False),
        sa.Column("metric_family", sa.String(length=64), nullable=False),
        sa.Column("evaluator_version", sa.String(length=64), nullable=False),
        sa.Column("agent_key", sa.String(length=64), nullable=True),
        sa.Column("severity", sa.String(length=32), server_default="MEDIUM", nullable=False),
        sa.Column("failure_status", sa.String(length=32), server_default="OPEN", nullable=False),
        sa.Column("failure_class", sa.String(length=64), nullable=False),
        sa.Column("fingerprint_version", sa.String(length=32), server_default="fp-v1", nullable=False),
        sa.Column("fingerprint", sa.String(length=128), nullable=False),
        sa.Column("evidence_references", json_col, nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata", json_col, nullable=True),
        sa.ForeignKeyConstraint(["evaluation_id"], ["evaluation_runs.evaluation_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("failure_id"),
        sa.UniqueConstraint("evaluation_id", "metric_id", name="uq_failure_record_eval_metric"),
    )
    op.create_index("ix_failure_records_eval_id", "failure_records", ["evaluation_id"])
    op.create_index("ix_failure_records_trajectory_id", "failure_records", ["trajectory_id"])
    op.create_index("ix_failure_records_session_id", "failure_records", ["session_id"])
    op.create_index("ix_failure_records_metric_id", "failure_records", ["metric_id"])
    op.create_index("ix_failure_records_metric_family", "failure_records", ["metric_family"])
    op.create_index("ix_failure_records_agent_key", "failure_records", ["agent_key"])
    op.create_index("ix_failure_records_fingerprint", "failure_records", ["fingerprint"])
    op.create_index("ix_failure_records_created_at", "failure_records", ["created_at"])
    op.create_index("ix_failure_records_traj_metric", "failure_records", ["trajectory_id", "metric_id"])
    op.create_index("ix_failure_records_metric_occurred", "failure_records", ["metric_id", "occurred_at"])

    # 2. Create failure_patterns table
    op.create_table(
        "failure_patterns",
        sa.Column("pattern_id", sa.String(length=64), nullable=False),
        sa.Column("pattern_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("status", sa.String(length=32), server_default="CANDIDATE", nullable=False),
        sa.Column("fingerprint", sa.String(length=128), nullable=False),
        sa.Column("metric_family", sa.String(length=64), nullable=False),
        sa.Column("metric_ids", json_col, nullable=False),
        sa.Column("agent_keys", json_col, nullable=False),
        sa.Column("occurrence_count", sa.Integer(), server_default="1", nullable=False),
        sa.Column("distinct_trajectory_count", sa.Integer(), server_default="1", nullable=False),
        sa.Column("distinct_session_count", sa.Integer(), server_default="1", nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confidence", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("severity", sa.String(length=32), server_default="MEDIUM", nullable=False),
        sa.Column("evidence_summary", json_col, nullable=False),
        sa.Column("representative_failure_ids", json_col, nullable=False),
        sa.Column("metadata", json_col, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("pattern_id"),
        sa.UniqueConstraint("fingerprint", "pattern_version", name="uq_failure_patterns_fp_ver"),
    )
    op.create_index("ix_failure_patterns_status", "failure_patterns", ["status"])
    op.create_index("ix_failure_patterns_fingerprint", "failure_patterns", ["fingerprint"])
    op.create_index("ix_failure_patterns_metric_family", "failure_patterns", ["metric_family"])
    op.create_index("ix_failure_patterns_first_seen_at", "failure_patterns", ["first_seen_at"])
    op.create_index("ix_failure_patterns_last_seen_at", "failure_patterns", ["last_seen_at"])
    op.create_index("ix_failure_patterns_family_status", "failure_patterns", ["metric_family", "status"])

    # 3. Create pattern_memberships table
    op.create_table(
        "pattern_memberships",
        sa.Column("membership_id", sa.String(length=64), nullable=False),
        sa.Column("pattern_id", sa.String(length=64), nullable=False),
        sa.Column("failure_id", sa.String(length=64), nullable=False),
        sa.Column("match_method", sa.String(length=32), server_default="EXACT_FINGERPRINT", nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["pattern_id"], ["failure_patterns.pattern_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["failure_id"], ["failure_records.failure_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("membership_id"),
        sa.UniqueConstraint("pattern_id", "failure_id", name="uq_pattern_membership_pattern_failure"),
    )
    op.create_index("ix_pattern_memberships_pattern_id", "pattern_memberships", ["pattern_id"])
    op.create_index("ix_pattern_memberships_failure_id", "pattern_memberships", ["failure_id"])


def downgrade() -> None:
    op.drop_table("pattern_memberships")
    op.drop_table("failure_patterns")
    op.drop_table("failure_records")
