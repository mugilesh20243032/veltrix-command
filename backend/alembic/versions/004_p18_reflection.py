"""create p18 reflections table

Revision ID: 004_p18_reflection
Revises: 003_p18_failure_patterns
Create Date: 2026-10-08 19:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "004_p18_reflection"
down_revision: Union[str, None] = "003_p18_failure_patterns"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_col = sa.JSON().with_variant(JSONB, "postgresql")

    op.create_table(
        "reflections",
        sa.Column("reflection_id", sa.String(length=64), nullable=False),
        sa.Column("pattern_id", sa.String(length=64), nullable=False),
        sa.Column("reflection_version", sa.String(length=32), server_default="reflection-v1", nullable=False),
        sa.Column("status", sa.String(length=32), server_default="CREATED", nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("pattern_status", sa.String(length=32), nullable=False),
        sa.Column("observation_summary", json_col, nullable=False),
        sa.Column("evidence", json_col, nullable=False),
        sa.Column("counterevidence", json_col, nullable=False),
        sa.Column("hypotheses", json_col, nullable=False),
        sa.Column("unknowns", json_col, nullable=False),
        sa.Column("confidence", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("actionability", sa.String(length=32), server_default="LOW", nullable=False),
        sa.Column("supporting_failure_ids", json_col, nullable=False),
        sa.Column("supporting_trajectory_ids", json_col, nullable=False),
        sa.Column("evaluator_versions", json_col, nullable=False),
        sa.Column("metadata", json_col, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["pattern_id"], ["failure_patterns.pattern_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("reflection_id"),
        sa.UniqueConstraint("pattern_id", "reflection_version", name="uq_reflections_pattern_version"),
    )
    op.create_index("ix_reflections_pattern_id", "reflections", ["pattern_id"])
    op.create_index("ix_reflections_status", "reflections", ["status"])
    op.create_index("ix_reflections_actionability", "reflections", ["actionability"])
    op.create_index("ix_reflections_generated_at", "reflections", ["generated_at"])
    op.create_index("ix_reflections_version", "reflections", ["reflection_version"])


def downgrade() -> None:
    op.drop_table("reflections")
