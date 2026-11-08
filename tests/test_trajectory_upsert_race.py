"""Two writers creating the same brand-new trajectory must both succeed (guard.started / guard.completed race)."""
import os
import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.models.entities_p18 import TrajectoryRecord
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.repositories.trajectory_repository import TrajectoryRepository

PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")


@pytest.fixture(scope="module")
def Session():
    run_p18_migrations(PG_URL)
    return sessionmaker(bind=create_engine(PG_URL, pool_pre_ping=True), expire_on_commit=False)


def test_losing_the_insert_race_updates_the_winners_row(Session):
    tid = f"race_{uuid.uuid4().hex[:8]}_t1"

    # Writer B wins: its row is committed first.
    with Session() as b:
        TrajectoryRepository(b).upsert_trajectory_summary(tid, "race_session", turn_id=1, status="RUNNING")
        b.commit()

    # Writer A had already looked, found nothing, and now inserts: it must not raise or lose its update.
    with Session() as a:
        repo = TrajectoryRepository(a)
        real_get, calls = a.get, {"n": 0}

        def stale_first_get(*args, **kwargs):
            calls["n"] += 1
            return None if calls["n"] == 1 else real_get(*args, **kwargs)

        a.get = stale_first_get
        repo.upsert_trajectory_summary(tid, "race_session", turn_id=1, status="COMPLETED", response="done")
        a.commit()

    with Session() as check:
        rows = check.execute(select(TrajectoryRecord).where(TrajectoryRecord.trajectory_id == tid)).scalars().all()
    assert len(rows) == 1
    assert rows[0].status == "COMPLETED" and rows[0].response == "done"


def test_normal_create_then_update_still_works(Session):
    tid = f"race_{uuid.uuid4().hex[:8]}_t1"
    with Session() as s:
        repo = TrajectoryRepository(s)
        repo.upsert_trajectory_summary(tid, "s", turn_id=1, status="RUNNING")
        repo.upsert_trajectory_summary(tid, "s", turn_id=1, status="COMPLETED")
        s.commit()
        assert s.get(TrajectoryRecord, tid).status == "COMPLETED"
