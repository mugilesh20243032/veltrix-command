"""create p18 improvement proposals table

Revision ID: 005_p18_improvement_proposals
Revises: 004_p18_reflection
Create Date: 2026-10-08 20:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "005_p18_improvement_proposals"
down_revision: Union[str, None] = "004_p18_reflection"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_col = sa.JSON().with_variant(JSONB, "postgresql")

    op.create_table(
        "improvement_proposals",
        sa.Column("proposal_id", sa.String(length=64), nullable=False),
        sa.Column("proposal_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("pattern_id", sa.String(length=64), nullable=False),
        sa.Column("reflection_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="DRAFT", nullable=False),
        sa.Column("change_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=256), nullable=False),
        sa.Column("problem", sa.Text(), nullable=False),
        sa.Column("evidence", json_col, nullable=False),
        sa.Column("reflection_summary", json_col, nullable=False),
        sa.Column("proposed_change", sa.Text(), nullable=False),
        sa.Column("scope", json_col, nullable=False),
        sa.Column("expected_impact", sa.Text(), nullable=False),
        sa.Column("risk", json_col, nullable=False),
        sa.Column("validation_plan", json_col, nullable=False),
        sa.Column("rollback_plan", json_col, nullable=False),
        sa.Column("why_now", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("metadata", json_col, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["pattern_id"], ["failure_patterns.pattern_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reflection_id"], ["reflections.reflection_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("proposal_id"),
        sa.UniqueConstraint("pattern_id", "reflection_id", "proposal_version", name="uq_proposals_pattern_reflection_version"),
    )
    op.create_index("ix_proposals_pattern_id", "improvement_proposals", ["pattern_id"])
    op.create_index("ix_proposals_reflection_id", "improvement_proposals", ["reflection_id"])
    op.create_index("ix_proposals_status", "improvement_proposals", ["status"])
    op.create_index("ix_proposals_change_type", "improvement_proposals", ["change_type"])
    op.create_index("ix_proposals_created_at", "improvement_proposals", ["created_at"])
    op.create_index("ix_proposals_confidence", "improvement_proposals", ["confidence"])


def downgrade() -> None:
    op.drop_table("improvement_proposals")
