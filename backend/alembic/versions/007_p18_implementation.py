"""create p18 implementation tasks and audit tables

Revision ID: 007_p18_implementation
Revises: 006_p18_governance
Create Date: 2026-10-08 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "007_p18_implementation"
down_revision: Union[str, None] = "006_p18_governance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_col = sa.JSON().with_variant(JSONB, "postgresql")

    # 1. Create implementation_tasks table
    op.create_table(
        "implementation_tasks",
        sa.Column("implementation_id", sa.String(length=64), nullable=False),
        sa.Column("proposal_id", sa.String(length=64), nullable=False),
        sa.Column("proposal_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("change_type", sa.String(length=64), nullable=False),
        sa.Column("target_scope", json_col, nullable=False),
        sa.Column("approved_review_ids", json_col, nullable=False),
        sa.Column("source_revision", sa.String(length=128), nullable=True),
        sa.Column("workspace", sa.String(length=512), nullable=True),
        sa.Column("implementation_plan", json_col, nullable=False),
        sa.Column("actual_diff_hash", sa.String(length=128), nullable=True),
        sa.Column("actual_diff", sa.Text(), nullable=True),
        sa.Column("validation_results", json_col, nullable=True),
        sa.Column("rollback_state", json_col, nullable=True),
        sa.Column("error_info", json_col, nullable=True),
        sa.Column("metadata", json_col, nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["proposal_id"], ["improvement_proposals.proposal_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("implementation_id"),
    )
    op.create_index("ix_impl_tasks_proposal_id", "implementation_tasks", ["proposal_id"])
    op.create_index("ix_impl_tasks_status", "implementation_tasks", ["status"])
    op.create_index("ix_impl_tasks_change_type", "implementation_tasks", ["change_type"])
    op.create_index("ix_impl_tasks_created_at", "implementation_tasks", ["created_at"])

    # 2. Create implementation_audit_events table
    op.create_table(
        "implementation_audit_events",
        sa.Column("audit_id", sa.String(length=64), nullable=False),
        sa.Column("implementation_id", sa.String(length=64), nullable=False),
        sa.Column("proposal_id", sa.String(length=64), nullable=False),
        sa.Column("proposal_version", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("actor_id", sa.String(length=128), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("previous_state", sa.String(length=64), nullable=True),
        sa.Column("new_state", sa.String(length=64), nullable=False),
        sa.Column("source_revision", sa.String(length=128), nullable=True),
        sa.Column("diff_hash", sa.String(length=128), nullable=True),
        sa.Column("validation_outcome", sa.String(length=32), nullable=True),
        sa.Column("rollback_outcome", sa.String(length=32), nullable=True),
        sa.Column("details", json_col, nullable=True),
        sa.Column("metadata", json_col, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["implementation_id"], ["implementation_tasks.implementation_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("audit_id"),
    )
    op.create_index("ix_impl_audit_implementation_id", "implementation_audit_events", ["implementation_id"])
    op.create_index("ix_impl_audit_proposal_id", "implementation_audit_events", ["proposal_id"])
    op.create_index("ix_impl_audit_event_type", "implementation_audit_events", ["event_type"])
    op.create_index("ix_impl_audit_actor_id", "implementation_audit_events", ["actor_id"])
    op.create_index("ix_impl_audit_created_at", "implementation_audit_events", ["created_at"])


def downgrade() -> None:
    op.drop_table("implementation_audit_events")
    op.drop_table("implementation_tasks")
