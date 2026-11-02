"""create p18 evaluation foundation tables

Revision ID: 002_p18_evaluation_foundation
Revises: 001_p18_initial_persistence
Create Date: 2026-10-05 18:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "002_p18_evaluation_foundation"
down_revision: Union[str, None] = "001_p18_initial_persistence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create evaluation_runs table
    op.create_table(
        "evaluation_runs",
        sa.Column("evaluation_id", sa.String(length=64), nullable=False),
        sa.Column("trajectory_id", sa.String(length=64), nullable=False),
        sa.Column("evaluator_version", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="QUEUED", nullable=False),
        sa.Column("evaluation_type", sa.String(length=32), server_default="DETERMINISTIC", nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempt", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False),
        sa.Column("worker_id", sa.String(length=64), nullable=True),
        sa.Column("error_info", sa.Text(), nullable=True),
        sa.Column("metadata", sa.JSON().with_variant(JSONB, "postgresql"), nullable=True),
        sa.PrimaryKeyConstraint("evaluation_id"),
        sa.UniqueConstraint("trajectory_id", "evaluator_version", name="uq_evaluation_runs_trajectory_version"),
    )
    op.create_index("ix_evaluation_runs_trajectory_id", "evaluation_runs", ["trajectory_id"])
    op.create_index("ix_evaluation_runs_evaluator_version", "evaluation_runs", ["evaluator_version"])
    op.create_index("ix_evaluation_runs_status", "evaluation_runs", ["status"])
    op.create_index("ix_evaluation_runs_created_at", "evaluation_runs", ["created_at"])
    op.create_index("ix_evaluation_runs_available_at", "evaluation_runs", ["available_at"])
    op.create_index("ix_evaluation_runs_claim", "evaluation_runs", ["status", "available_at"])

    # 2. Create evaluation_results table
    op.create_table(
        "evaluation_results",
        sa.Column("result_id", sa.String(length=64), nullable=False),
        sa.Column("evaluation_id", sa.String(length=64), nullable=False),
        sa.Column("trajectory_id", sa.String(length=64), nullable=False),
        sa.Column("metric_id", sa.String(length=64), nullable=False),
        sa.Column("metric_family", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("numeric_value", sa.Float(), nullable=True),
        sa.Column("text_value", sa.Text(), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("evidence_references", sa.JSON().with_variant(JSONB, "postgresql"), nullable=True),
        sa.Column("evaluator_version", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata", sa.JSON().with_variant(JSONB, "postgresql"), nullable=True),
        sa.ForeignKeyConstraint(["evaluation_id"], ["evaluation_runs.evaluation_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("result_id"),
        sa.UniqueConstraint("evaluation_id", "metric_id", name="uq_evaluation_result_eval_metric"),
    )
    op.create_index("ix_evaluation_results_evaluation_id", "evaluation_results", ["evaluation_id"])
    op.create_index("ix_evaluation_results_trajectory_id", "evaluation_results", ["trajectory_id"])
    op.create_index("ix_evaluation_results_metric_id", "evaluation_results", ["metric_id"])
    op.create_index("ix_evaluation_results_status", "evaluation_results", ["status"])
    op.create_index("ix_evaluation_results_evaluator_version", "evaluation_results", ["evaluator_version"])
    op.create_index("ix_evaluation_results_created_at", "evaluation_results", ["created_at"])
    op.create_index("ix_evaluation_results_traj_metric", "evaluation_results", ["trajectory_id", "metric_id"])


def downgrade() -> None:
    op.drop_table("evaluation_results")
    op.drop_table("evaluation_runs")
