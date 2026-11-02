"""create p18 proposal reviews and governance audit tables

Revision ID: 006_p18_governance
Revises: 005_p18_improvement_proposals
Create Date: 2026-10-08 20:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "006_p18_governance"
down_revision: Union[str, None] = "005_p18_improvement_proposals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_col = sa.JSON().with_variant(JSONB, "postgresql")

    # 1. Create proposal_reviews table
    op.create_table(
        "proposal_reviews",
        sa.Column("review_id", sa.String(length=64), nullable=False),
        sa.Column("proposal_id", sa.String(length=64), nullable=False),
        sa.Column("proposal_version", sa.Integer(), nullable=False),
        sa.Column("reviewer_id", sa.String(length=128), nullable=False),
        sa.Column("reviewer_role", sa.String(length=32), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("decision_reason", sa.Text(), nullable=False),
        sa.Column("risk_assessment", sa.String(length=32), nullable=True),
        sa.Column("evidence_acknowledged", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("validation_plan_acknowledged", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("rollback_plan_acknowledged", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("metadata", json_col, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["proposal_id"], ["improvement_proposals.proposal_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("review_id"),
        sa.UniqueConstraint("idempotency_key", name="uq_proposal_reviews_idempotency_key"),
    )
    op.create_index("ix_reviews_proposal_id", "proposal_reviews", ["proposal_id"])
    op.create_index("ix_reviews_reviewer_id", "proposal_reviews", ["reviewer_id"])
    op.create_index("ix_reviews_decision", "proposal_reviews", ["decision"])
    op.create_index("ix_reviews_created_at", "proposal_reviews", ["created_at"])

    # 2. Create governance_audit_events table
    op.create_table(
        "governance_audit_events",
        sa.Column("audit_id", sa.String(length=64), nullable=False),
        sa.Column("proposal_id", sa.String(length=64), nullable=False),
        sa.Column("proposal_version", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("actor_id", sa.String(length=128), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("before_state", json_col, nullable=True),
        sa.Column("after_state", json_col, nullable=True),
        sa.Column("metadata", json_col, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["proposal_id"], ["improvement_proposals.proposal_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("audit_id"),
    )
    op.create_index("ix_gov_audit_proposal_id", "governance_audit_events", ["proposal_id"])
    op.create_index("ix_gov_audit_event_type", "governance_audit_events", ["event_type"])
    op.create_index("ix_gov_audit_actor_id", "governance_audit_events", ["actor_id"])
    op.create_index("ix_gov_audit_created_at", "governance_audit_events", ["created_at"])


def downgrade() -> None:
    op.drop_table("governance_audit_events")
    op.drop_table("proposal_reviews")
