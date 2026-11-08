"""After a restart, a reused session id must continue numbering instead of colliding with stored trajectories."""
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.models.entities_p18 import TrajectoryEventRecord
from backend.app.persistence import service as persistence_service
from backend.app.persistence.service import TrajectoryPersistenceService
from backend.app.sessions.manager import SessionManager


@pytest.fixture
def persistence(monkeypatch):
    """An isolated SQLite-backed persistence service swapped in for the global one."""
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    TrajectoryEventRecord.__table__.create(bind=engine)  # only the table under test (p18_metadata.create_all trips on a duplicate index in SQLite)
    svc = TrajectoryPersistenceService(session_factory=sessionmaker(bind=engine, expire_on_commit=False))
    monkeypatch.setattr(persistence_service, "global_trajectory_persistence", svc)
    return svc


def _store_event(svc, session_id, turn_id, seq=1):
    with svc.get_session() as db:
        db.add(TrajectoryEventRecord(
            event_id=str(uuid.uuid4()), trajectory_id=f"{session_id}_t{turn_id}", session_id=session_id,
            turn_id=turn_id, sequence_number=seq, agent_key="maya", event_type="agent.response",
            occurred_at=datetime.now(timezone.utc), schema_version="1.0",
        ))
        db.commit()


def test_max_turn_is_zero_for_unknown_session(persistence):
    assert persistence.max_turn_for_session("never_seen") == 0


def test_max_turn_reports_highest_stored_turn(persistence):
    sid = f"sess_{uuid.uuid4().hex[:8]}"
    _store_event(persistence, sid, 1)
    _store_event(persistence, sid, 3)
    assert persistence.max_turn_for_session(sid) == 3


def test_restarted_manager_continues_after_the_stored_turn(persistence):
    sid = f"sess_{uuid.uuid4().hex[:8]}"
    _store_event(persistence, sid, 1)     # written by the previous process, which then restarted

    fresh_process = SessionManager()
    event = fresh_process.record_trajectory_event(sid, "maya", "agent.response")

    assert event.turn_id == 2             # not 1: turn 1 is already stored
    assert fresh_process.advance_turn(sid) == 3


def test_new_session_still_starts_at_turn_one(persistence):
    sm = SessionManager()
    event = sm.record_trajectory_event(f"sess_{uuid.uuid4().hex[:8]}", "maya", "agent.response")
    assert event.turn_id == 1


def test_database_failure_does_not_block_recording(persistence, monkeypatch):
    monkeypatch.setattr(persistence, "get_session", lambda: (_ for _ in ()).throw(RuntimeError("db down")))
    sm = SessionManager()
    event = sm.record_trajectory_event("sess_dbdown", "maya", "agent.response")
    assert event.turn_id == 1


def test_reset_session_reseeds_from_storage(persistence):
    sid = f"sess_{uuid.uuid4().hex[:8]}"
    sm = SessionManager()
    sm.record_trajectory_event(sid, "maya", "agent.response")
    _store_event(persistence, sid, 1)
    sm.reset_session(sid)

    assert sm.record_trajectory_event(sid, "maya", "agent.response").turn_id == 2
