"""
VELTRIX P1.8 — Trajectory Persistence Service
Durable projection layer for trajectories, events, and transactional outbox.

DURABILITY & NON-BLOCKING GUARANTEE:
P1.7C in-memory SessionManager remains the authoritative real-time state.
This service projects events asynchronously into PostgreSQL with transactional outbox.
If the database is temporarily unreachable, the failure is logged and observable,
while in-memory runtime execution continues without interruption.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
import logging
import threading
import time
from typing import Any, Dict, List, Optional
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger("backend.app.persistence")

from backend.app.config import settings
from backend.app.models.entities_p18 import (
    EventOutboxRecord,
    TrajectoryEventRecord,
    TrajectoryRecord,
    p18_metadata,
)
from backend.app.repositories.outbox_repository import OutboxRepository
from backend.app.repositories.trajectory_repository import TrajectoryRepository


class TrajectoryPersistenceService:
    """Coordinates durable projection of trajectory events into PostgreSQL and Outbox."""

    def __init__(self, database_url: Optional[str] = None, session_factory=None):
        self._url = database_url or settings.DATABASE_URL
        if self._url.startswith("postgres://"):
            self._url = self._url.replace("postgres://", "postgresql://", 1)

        self._session_factory = session_factory
        if self._session_factory is None:
            connect_args = {"check_same_thread": False} if "sqlite" in self._url else {}
            self.engine = create_engine(self._url, echo=False, connect_args=connect_args, pool_pre_ping=True)
            self._session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        else:
            self.engine = getattr(self._session_factory, "kw", {}).get("bind") or getattr(session_factory, "bind", None)

        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="p18_persistence")
        self._pending_futures = set()
        self._futures_lock = threading.Lock()
        self._failed_persist_count = 0
        self._success_persist_count = 0

    def get_session(self) -> Session:
        return self._session_factory()

    def max_turn_for_session(self, session_id: str) -> int:
        """Highest turn number already persisted for a session (0 if none or the database is unreachable).
        Used to resume turn numbering after a restart instead of colliding with stored trajectories."""
        from sqlalchemy import func, select
        from backend.app.models.entities_p18 import TrajectoryEventRecord
        try:
            with self.get_session() as db:
                value = db.execute(
                    select(func.max(TrajectoryEventRecord.turn_id)).where(TrajectoryEventRecord.session_id == session_id)
                ).scalar()
            return int(value or 0)
        except Exception as exc:
            logger.warning("Could not read persisted turn for session '%s' (%s); numbering starts fresh.", session_id, exc)
            return 0

    def persist_event_sync(self, event: Any, sequence_number: Optional[int] = None) -> Optional[TrajectoryEventRecord]:
        """
        Synchronously persist a TrajectoryEvent and its Outbox entry.
        Safe against database failures: catches error, logs structured warning,
        and never raises to preserve caller's voice/runtime path.
        """
        session_id = getattr(event, "session_id", "unknown_session")
        # Trajectory ID defaults to session_id:turn_id or session_id
        turn_id = getattr(event, "turn_id", 1)
        trajectory_id = getattr(event, "trajectory_id", None) or f"{session_id}_t{turn_id}"

        event_id = getattr(event, "event_id", None)
        event_type = getattr(event, "event_type", "turn.event")
        agent_key = getattr(event, "agent_key", None)
        occurred_at = getattr(event, "timestamp", None)
        raw_input = getattr(event, "raw_input", None) or getattr(event, "input_text", None)
        normalized_input = getattr(event, "normalized_input", None)
        interpreted_request = getattr(event, "interpreted_request", None)
        intent = getattr(event, "intent", None)

        # Extract sequence_number if not passed explicitly
        seq = sequence_number
        if seq is None:
            seq = getattr(event, "sequence_number", None)
            if seq is None:
                seq = (getattr(event, "observation", None) or {}).get("sequence_number")

        # Extract agent_response and tool_outputs if nested in observation
        obs = getattr(event, "observation", {}) or {}
        agent_response = getattr(event, "agent_response", None) or obs.get("agent_response")
        tool_outputs = getattr(event, "tool_outputs", None) or obs.get("tool_outputs")
        if not tool_outputs and getattr(event, "tool_result", None):
            tool_outputs = {
                "tool_name": getattr(event, "tool_name", None),
                "arguments": getattr(event, "tool_arguments", None),
                "result": getattr(event, "tool_result", None),
                "outcome": getattr(event, "outcome", None),
            }

        try:
            with self.get_session() as session:
                with session.begin():
                    traj_repo = TrajectoryRepository(session)
                    outbox_repo = OutboxRepository(session)

                    # 1. Update/upsert trajectory summary
                    traj_repo.upsert_trajectory_summary(
                        trajectory_id=trajectory_id,
                        session_id=session_id,
                        turn_id=turn_id,
                        started_at=occurred_at,
                        raw_input=raw_input,
                        normalized_input=normalized_input,
                        interpreted_request=interpreted_request,
                        intent=intent,
                        final_agent_key=agent_key,
                        response=agent_response,
                    )

                    # 2. Append trajectory event with guaranteed monotonic sequence
                    event_record = traj_repo.append_event(
                        trajectory_id=trajectory_id,
                        session_id=session_id,
                        event_type=event_type,
                        event_id=event_id,
                        turn_id=turn_id,
                        agent_key=agent_key,
                        occurred_at=occurred_at,
                        raw_input=raw_input,
                        normalized_input=normalized_input,
                        interpreted_request=interpreted_request,
                        intent=intent,
                        agent_response=agent_response,
                        tool_outputs=tool_outputs,
                        metadata=obs if obs else None,
                        forced_sequence=seq,
                    )

                    # 3. Create transactional outbox record
                    outbox_repo.enqueue(event_record)

                    # 4. Phase 5 Langfuse Observability Projection (asynchronous, non-blocking)
                    try:
                        from backend.app.observability import is_langfuse_enabled, global_tracer
                        if is_langfuse_enabled():
                            if event_type == "trajectory.completed":
                                global_tracer.create_trajectory_trace(
                                    trajectory_id=trajectory_id,
                                    session_id=session_id,
                                    turn_id=turn_id,
                                    agent_key=agent_key,
                                    raw_input=raw_input,
                                    response_text=agent_response,
                                    metadata=obs,
                                )
                            elif tool_outputs:
                                global_tracer.record_tool_span(
                                    trajectory_id=trajectory_id,
                                    tool_name=tool_outputs.get("tool_name", "tool"),
                                    duration_ms=float(tool_outputs.get("duration_ms") or 0.0),
                                    success=tool_outputs.get("outcome") != "FAILURE",
                                    parameters=tool_outputs.get("arguments"),
                                    result=tool_outputs.get("result"),
                                    agent_key=agent_key,
                                )
                    except Exception as obs_err:
                        logger.debug(f"Langfuse projection notice (ignored): {obs_err}")

                    self._success_persist_count += 1
                    return event_record
        except Exception as e:
            self._failed_persist_count += 1
            logger.error(
                f"🚨 [P1.8 PERSISTENCE FAILURE] Failed to persist event {event_id} for "
                f"session '{session_id}' (in-memory event preserved): {e}"
            )
            return None

    def schedule_persist_event(self, event: Any, sequence_number: Optional[int] = None) -> None:
        """
        Asynchronously project trajectory event to PostgreSQL without blocking
        the calling thread or delaying user voice response.
        """
        seq = sequence_number
        if seq is None:
            seq = getattr(event, "sequence_number", None)
            if seq is None:
                seq = (getattr(event, "observation", None) or {}).get("sequence_number")

        try:
            future = self._executor.submit(self.persist_event_sync, event, seq)
            with self._futures_lock:
                self._pending_futures.add(future)
            future.add_done_callback(lambda f: self._discard_future(f))
        except Exception as e:
            self._failed_persist_count += 1
            logger.warning(f"Could not dispatch P1.8 event persistence to threadpool: {e}")

    def _discard_future(self, future):
        with self._futures_lock:
            self._pending_futures.discard(future)

    def flush(self, timeout: float = 5.0) -> None:
        """
        Wait for all currently pending scheduled persistence tasks to complete.
        Useful for graceful shutdown, tests, and maintenance checkpoints.
        """
        start = time.time()
        while time.time() - start < timeout:
            with self._futures_lock:
                if not self._pending_futures:
                    return
                current_futures = list(self._pending_futures)
            wait(current_futures, timeout=0.05)

    def get_trajectory(self, trajectory_id: str) -> Optional[TrajectoryRecord]:
        """Retrieve persistent trajectory summary."""
        with self.get_session() as session:
            traj_repo = TrajectoryRepository(session)
            return traj_repo.get_trajectory(trajectory_id)

    def get_trajectory_events(self, trajectory_id: str) -> List[TrajectoryEventRecord]:
        """Retrieve all persisted events for a trajectory in sequence order."""
        with self.get_session() as session:
            traj_repo = TrajectoryRepository(session)
            return traj_repo.get_events(trajectory_id)

    def claim_outbox(self, batch_size: int = 50, lock_timeout_seconds: int = 60) -> List[EventOutboxRecord]:
        """Claim a batch of outbox events ready for processing."""
        with self.get_session() as session:
            with session.begin():
                outbox_repo = OutboxRepository(session)
                return outbox_repo.claim(batch_size=batch_size, lock_timeout_seconds=lock_timeout_seconds)

    def ack_outbox(self, outbox_id: str) -> bool:
        """Acknowledge successful outbox processing."""
        with self.get_session() as session:
            with session.begin():
                outbox_repo = OutboxRepository(session)
                return outbox_repo.ack(outbox_id)

    def nack_outbox(self, outbox_id: str, error: str = "", retry_delay_seconds: int = 30) -> bool:
        """Reject outbox processing and trigger retry."""
        with self.get_session() as session:
            with session.begin():
                outbox_repo = OutboxRepository(session)
                return outbox_repo.nack(outbox_id, error=error, retry_delay_seconds=retry_delay_seconds)

    @property
    def metrics(self) -> Dict[str, int]:
        return {
            "success_count": self._success_persist_count,
            "failure_count": self._failed_persist_count,
        }


# Global singleton instance for runtime projection
global_trajectory_persistence = TrajectoryPersistenceService()
