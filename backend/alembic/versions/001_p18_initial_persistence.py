"""create p18 persistence tables

Revision ID: 001_p18_initial_persistence
Revises: None
Create Date: 2026-09-28 20:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "001_p18_initial_persistence"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create trajectories table
    op.create_table(
        "trajectories",
        sa.Column("trajectory_id", sa.String(length=64), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("turn_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="COMPLETED", nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_input", sa.Text(), nullable=True),
        sa.Column("normalized_input", sa.Text(), nullable=True),
        sa.Column("interpreted_request", sa.Text(), nullable=True),
        sa.Column("intent", sa.String(length=64), nullable=True),
        sa.Column("initial_agent_key", sa.String(length=64), nullable=True),
        sa.Column("final_agent_key", sa.String(length=64), nullable=True),
        sa.Column("response", sa.Text(), nullable=True),
        sa.Column("guard_status", sa.String(length=32), nullable=True),
        sa.Column("guard_repair_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("langfuse_trace_id", sa.String(length=128), nullable=True),
        sa.Column("schema_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("trajectory_id"),
    )
    op.create_index("ix_trajectories_session_id", "trajectories", ["session_id"])
    op.create_index("ix_trajectories_started_at", "trajectories", ["started_at"])
    op.create_index("ix_trajectories_final_agent_key", "trajectories", ["final_agent_key"])
    op.create_index("ix_trajectories_intent", "trajectories", ["intent"])
    op.create_index("ix_trajectories_status", "trajectories", ["status"])

    # 2. Create trajectory_events table
    op.create_table(
        "trajectory_events",
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("trajectory_id", sa.String(length=64), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("specialist_session_id", sa.String(length=128), nullable=True),
        sa.Column("turn_id", sa.Integer(), nullable=True),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("agent_key", sa.String(length=64), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("schema_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("raw_input", sa.Text(), nullable=True),
        sa.Column("normalized_input", sa.Text(), nullable=True),
        sa.Column("interpreted_request", sa.Text(), nullable=True),
        sa.Column("intent", sa.String(length=64), nullable=True),
        sa.Column("agent_response", sa.Text(), nullable=True),
        sa.Column("tool_outputs", sa.JSON().with_variant(JSONB, "postgresql"), nullable=True),
        sa.Column("metadata", sa.JSON().with_variant(JSONB, "postgresql"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint("trajectory_id", "sequence_number", name="uq_trajectory_sequence"),
    )
    op.create_index("ix_trajectory_events_trajectory_id", "trajectory_events", ["trajectory_id"])
    op.create_index("ix_trajectory_events_session_id", "trajectory_events", ["session_id"])
    op.create_index("ix_trajectory_events_occurred_at", "trajectory_events", ["occurred_at"])
    op.create_index("ix_trajectory_events_event_type", "trajectory_events", ["event_type"])
    op.create_index("ix_trajectory_events_agent_key", "trajectory_events", ["agent_key"])
    op.create_index("ix_trajectory_events_traj_seq", "trajectory_events", ["trajectory_id", "sequence_number"])

    # 3. Create event_outbox table
    op.create_table(
        "event_outbox",
        sa.Column("outbox_id", sa.String(length=64), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("aggregate_type", sa.String(length=64), server_default="trajectory", nullable=False),
        sa.Column("aggregate_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON().with_variant(JSONB, "postgresql"), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="PENDING", nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("outbox_id"),
        sa.UniqueConstraint("event_id", name="uq_event_outbox_event_id"),
    )
    op.create_index("ix_event_outbox_event_id", "event_outbox", ["event_id"])
    op.create_index("ix_event_outbox_aggregate_id", "event_outbox", ["aggregate_id"])
    op.create_index("ix_event_outbox_event_type", "event_outbox", ["event_type"])
    op.create_index("ix_event_outbox_status", "event_outbox", ["status"])
    op.create_index("ix_event_outbox_available_at", "event_outbox", ["available_at"])


def downgrade() -> None:
    op.drop_table("event_outbox")
    op.drop_table("trajectory_events")
    op.drop_table("trajectories")
